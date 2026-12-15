# how the agent reaches the cloud: the table, its queue, the bucket (the interface of
# ../protocol/remote_cloud.py), behind one object the rest of the agent asks.
#
#   CloudMemory(table, queue, bucket)   handed in: the tests, a whole stack on one machine
#   CloudAws(config)                    on aws. THE AGENT HOLDS NO KEY OF AWS: it asks the provider
#                                       (the public api agentConnect, signed with its secret) and is
#                                       answered where its queue, the table and the bucket are, the
#                                       vaults bound to it, and a credential for an hour
#
#   cloud.is_connected      whether table / queue / bucket can be asked now
#   cloud.ensure()          connected when it is not, and again some minutes before the credential
#                           ends -> the answer of agentConnect when it connected just now, else None
#   cloud.connect()         connected again now (OP_CREDENTIAL_REFRESH: its bindings changed)
#   cloud.table, .queue, .bucket
#   cloud.receive_wait_sec  how long one fetch of the queue waits
#
# the answer of agentConnect:
#   { serviceId, agentId, name, region, tableName, bucketName, queueUrl,
#     credential: { accessKeyId, secretAccessKey, sessionToken, expireMs },
#     vaultList: [{ vaultId, name, mode, access, setting }], heartbeatSec, timeMs }

import json
import threading
import time
import urllib.error
import urllib.request

from remote_protocol import connect_build

CONNECT_TIMEOUT_SEC = 30
# connected again this long before the credential ends
REFRESH_BEFORE_MS = 10 * 60 * 1000
# after a connect that failed, the next one waits
RETRY_SEC_LIST = [5, 15, 30, 60]
POOL_SIZE = 64


class CloudError(Exception):
    pass


class CloudMemory:
    is_memory = True
    receive_wait_sec = 1

    def __init__(self, table, queue, bucket):
        self.table = table
        self.queue = queue
        self.bucket = bucket
        self.is_connected = True
        self.message = ""

    def ensure(self):
        return None

    def connect(self):
        return None


class CloudAws:
    is_memory = False
    receive_wait_sec = 20

    def __init__(self, config):
        self.config = config
        self.lock = threading.RLock()
        self.table = None
        self.queue = None
        self.bucket = None
        self.is_connected = False
        self.message = "not connected yet"
        self.expire_ms = 0
        self.fail_count = 0
        self.time_retry = 0

    def connect_ask(self):
        """the public api agentConnect asked -> its data."""
        agent = self.config.value["agent"]
        body = {"serviceId": agent["serviceId"], "api": "agentConnect", "params": connect_build(agent["secret"], agent["agentId"], int(time.time() * 1000))}
        request = urllib.request.Request(
            agent["apiUrl"].rstrip("/") + "/public/api/call", method="POST", data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "obsidian-remote-agent"},
        )
        try:
            with urllib.request.urlopen(request, timeout=CONNECT_TIMEOUT_SEC) as answer:
                text = answer.read().decode("utf-8")
        except urllib.error.HTTPError as error:
            text = error.read().decode("utf-8", errors="replace")
        except OSError as error:
            raise CloudError(f"the backend was not reached: {type(error).__name__}: {error}")
        try:
            found = json.loads(text)
        except ValueError:
            raise CloudError(f"the backend answered no json: {text[:200]}")
        if not isinstance(found, dict) or found.get("code") != 0:
            raise CloudError(f"the backend refused the agent: {found.get('code') if isinstance(found, dict) else ''} {found.get('message') if isinstance(found, dict) else text[:200]}")
        return found.get("data") or {}

    def connect(self):
        """connected now -> the answer of agentConnect. raises CloudError."""
        import boto3
        from botocore.config import Config

        from remote_cloud_aws import BucketS3, QueueSqs, TableDynamo, s3_client_make

        with self.lock:
            if not self.config.is_joined:
                self.is_connected = False
                self.message = "the agent has not joined a space yet (agent_main.py join TOKEN)"
                raise CloudError(self.message)
            try:
                data = self.connect_ask()
                credential = data["credential"]
                region = data["region"]
                session = boto3.Session(
                    aws_access_key_id=credential["accessKeyId"], aws_secret_access_key=credential["secretAccessKey"],
                    aws_session_token=credential["sessionToken"], region_name=region,
                )
                client_config = Config(max_pool_connections=POOL_SIZE, retries={"max_attempts": 6, "mode": "standard"})
                table = TableDynamo(session.resource("dynamodb", config=client_config).meta.client, data["tableName"])
                # a fetch waits 20 s: the read timeout is longer
                queue = QueueSqs(session.client("sqs", config=Config(read_timeout=40, retries={"max_attempts": 3, "mode": "standard"})), data["queueUrl"])
                bucket = BucketS3(s3_client_make(session, region), data["bucketName"])
            except CloudError as error:
                self.failed(str(error))
                raise
            except Exception as error:  # noqa: BLE001  an answer of another shape, a library that refuses
                self.failed(f"{type(error).__name__}: {error}")
                raise CloudError(self.message)
            self.table, self.queue, self.bucket = table, queue, bucket
            self.expire_ms = int(credential.get("expireMs") or 0)
            self.is_connected = True
            self.message = ""
            self.fail_count = 0
            return data

    def failed(self, message):
        self.message = message
        self.fail_count += 1
        self.time_retry = time.time() + RETRY_SEC_LIST[min(self.fail_count, len(RETRY_SEC_LIST)) - 1]
        # a credential that still holds keeps being used; one that ended is no connection
        if self.expire_ms and self.expire_ms <= int(time.time() * 1000):
            self.is_connected = False

    def ensure(self):
        with self.lock:
            now_ms = int(time.time() * 1000)
            if self.is_connected and self.expire_ms - now_ms > REFRESH_BEFORE_MS:
                return None
            if not self.config.is_joined:
                self.is_connected = False
                self.message = "the agent has not joined a space yet (agent_main.py join TOKEN)"
                return None
            if time.time() < self.time_retry:
                return None
            try:
                return self.connect()
            except CloudError:
                return None
