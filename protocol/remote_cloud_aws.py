# the table, a queue and the bucket on aws: the interface of remote_cloud.py over boto3.
# used by the provider (in lambda, with the role of its function) and by the agent (at
# home, with the temporary credential agentConnect answers).
#
#   session = boto3.Session(...)          the credential of whoever asks
#   TableDynamo(session.resource("dynamodb").meta.client, table_name)
#   QueueSqs(session.client("sqs"), queue_url)
#   BucketS3(session.client("s3", ...), bucket_name)       s3_client_make(session, region) signs addresses that work
#
# a write that dynamodb did not take (throttled) is sent again, a little later each time.

import json
import time
from decimal import Decimal
from urllib.parse import quote

from remote_cloud import cursor_decode, cursor_encode

BATCH_WRITE_MAX = 25
BATCH_GET_MAX = 100
RETRY_MAX = 12


def value_plain(value):
    """a value as dynamodb answers it -> plain python."""
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {key: value_plain(one) for key, one in value.items()}
    if isinstance(value, (list, tuple)):
        return [value_plain(one) for one in value]
    if isinstance(value, set):
        return sorted(value_plain(one) for one in value)
    return value


def value_dynamo(value):
    """a plain python value -> what dynamodb takes (no float, no empty key)."""
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {str(key): value_dynamo(one) for key, one in value.items()}
    if isinstance(value, (list, tuple)):
        return [value_dynamo(one) for one in value]
    return value


def s3_client_make(session, region):
    """an s3 client whose signed addresses are answered (sigv4, the regional endpoint)."""
    from botocore.config import Config

    return session.client("s3", region_name=region, endpoint_url=f"https://s3.{region}.amazonaws.com", config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}, max_pool_connections=64))


class TableDynamo:
    def __init__(self, client, table_name):
        self.client = client
        self.table_name = table_name

    def get(self, pk, sk):
        row = self.client.get_item(TableName=self.table_name, Key={"pk": pk, "sk": sk}, ConsistentRead=True).get("Item")
        return value_plain(row) if row else None

    def put(self, row):
        self.client.put_item(TableName=self.table_name, Item=value_dynamo(row))

    def update(self, pk, sk, patch, remove_list=()):
        name_dict, value_dict, set_list, remove_text_list = {}, {}, [], []
        for index, (name, value) in enumerate((patch or {}).items()):
            name_dict[f"#s{index}"] = name
            value_dict[f":s{index}"] = value_dynamo(value)
            set_list.append(f"#s{index} = :s{index}")
        for index, name in enumerate(remove_list or ()):
            name_dict[f"#r{index}"] = name
            remove_text_list.append(f"#r{index}")
        if not set_list and not remove_text_list:
            return
        expression = (f"SET {', '.join(set_list)}" if set_list else "") + (f" REMOVE {', '.join(remove_text_list)}" if remove_text_list else "")
        params = {"TableName": self.table_name, "Key": {"pk": pk, "sk": sk}, "UpdateExpression": expression.strip(), "ExpressionAttributeNames": name_dict}
        if value_dict:
            params["ExpressionAttributeValues"] = value_dict
        self.client.update_item(**params)

    def delete(self, pk, sk):
        self.client.delete_item(TableName=self.table_name, Key={"pk": pk, "sk": sk})

    def _batch_write(self, request_list):
        for index in range(0, len(request_list), BATCH_WRITE_MAX):
            request = {self.table_name: request_list[index:index + BATCH_WRITE_MAX]}
            attempt = 0
            while request:
                try:
                    answer = self.client.batch_write_item(RequestItems=request)
                    request = answer.get("UnprocessedItems") or None
                except self.client.exceptions.ProvisionedThroughputExceededException:
                    pass
                except Exception as error:  # noqa: BLE001
                    code = getattr(error, "response", {}).get("Error", {}).get("Code", "")
                    if code not in ("ThrottlingException", "RequestLimitExceeded", "InternalServerError"):
                        raise
                if request:
                    attempt += 1
                    if attempt > RETRY_MAX:
                        raise RuntimeError(f"the table {self.table_name} did not take a batch after {RETRY_MAX} tries")
                    time.sleep(min(0.05 * (2 ** attempt), 3.0))

    def batch_put(self, row_list):
        # a batch never holds one key twice: the last one of a key is what is written
        row_by_key = {(row["pk"], row["sk"]): row for row in row_list}
        self._batch_write([{"PutRequest": {"Item": value_dynamo(row)}} for row in row_by_key.values()])

    def batch_delete(self, key_list):
        self._batch_write([{"DeleteRequest": {"Key": {"pk": pk, "sk": sk}}} for pk, sk in dict.fromkeys(key_list)])

    def batch_get(self, key_list):
        row_by_key = {}
        key_unique_list = list(dict.fromkeys(key_list))
        for index in range(0, len(key_unique_list), BATCH_GET_MAX):
            request = {self.table_name: {"Keys": [{"pk": pk, "sk": sk} for pk, sk in key_unique_list[index:index + BATCH_GET_MAX]], "ConsistentRead": True}}
            while request:
                answer = self.client.batch_get_item(RequestItems=request)
                for row in answer.get("Responses", {}).get(self.table_name, []):
                    row = value_plain(row)
                    row_by_key[(row["pk"], row["sk"])] = row
                request = answer.get("UnprocessedKeys") or None
        return row_by_key

    def query(self, pk, sk_prefix=None, index=None, limit=None, cursor=None, is_reverse=False):
        pk_name, sk_name = (f"{index}pk", f"{index}sk") if index else ("pk", "sk")
        condition, value_dict = "#pk = :pk", {":pk": pk}
        name_dict = {"#pk": pk_name}
        if sk_prefix:
            condition += " AND begins_with(#sk, :prefix)"
            value_dict[":prefix"] = sk_prefix
            name_dict["#sk"] = sk_name
        params = {
            "TableName": self.table_name, "KeyConditionExpression": condition, "ExpressionAttributeNames": name_dict,
            "ExpressionAttributeValues": value_dict, "ScanIndexForward": not is_reverse,
        }
        if index:
            params["IndexName"] = index
        else:
            params["ConsistentRead"] = True
        start_key = cursor_decode(cursor) if cursor else None
        row_list = []
        while True:
            if start_key:
                params["ExclusiveStartKey"] = start_key
            if limit is not None:
                params["Limit"] = int(limit) - len(row_list)
            page = self.client.query(**params)
            row_list.extend(value_plain(row) for row in page.get("Items", []))
            start_key = value_plain(page.get("LastEvaluatedKey")) if page.get("LastEvaluatedKey") else None
            if not start_key or (limit is not None and len(row_list) >= int(limit)):
                break
        return row_list, (cursor_encode(start_key) if start_key else None)

    def query_all(self, pk, sk_prefix=None, index=None):
        return self.query(pk, sk_prefix, index)[0]


class QueueSqs:
    def __init__(self, client, queue_url):
        self.client = client
        self.queue_url = queue_url

    def send(self, body):
        self.client.send_message(QueueUrl=self.queue_url, MessageBody=json.dumps(body, separators=(",", ":"), ensure_ascii=False))

    def receive(self, wait_sec=20, count_max=10):
        answer = self.client.receive_message(QueueUrl=self.queue_url, WaitTimeSeconds=int(wait_sec), MaxNumberOfMessages=int(count_max))
        found = []
        for message in answer.get("Messages") or []:
            try:
                body = json.loads(message["Body"])
            except ValueError:
                body = None
            found.append((message["ReceiptHandle"], body))
        return found

    def delete(self, handle):
        if handle:
            self.client.delete_message(QueueUrl=self.queue_url, ReceiptHandle=handle)


class BucketS3:
    def __init__(self, client, bucket_name):
        self.client = client
        self.bucket_name = bucket_name

    def put(self, key, data, content_type="application/octet-stream", content_encoding=None):
        params = {"Bucket": self.bucket_name, "Key": key, "Body": data, "ContentType": content_type}
        if content_encoding:
            params["ContentEncoding"] = content_encoding
        self.client.put_object(**params)

    def _is_missing(self, error):
        return getattr(error, "response", {}).get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound")

    def get(self, key):
        try:
            return self.client.get_object(Bucket=self.bucket_name, Key=key)["Body"].read()
        except Exception as error:  # noqa: BLE001
            if self._is_missing(error):
                return None
            raise

    def head(self, key):
        try:
            found = self.client.head_object(Bucket=self.bucket_name, Key=key)
        except Exception as error:  # noqa: BLE001
            if self._is_missing(error):
                return None
            raise
        return {"size": int(found["ContentLength"])}

    def delete(self, key):
        self.client.delete_object(Bucket=self.bucket_name, Key=key)

    def delete_prefix(self, prefix):
        count, token = 0, None
        while True:
            params = {"Bucket": self.bucket_name, "Prefix": prefix}
            if token:
                params["ContinuationToken"] = token
            page = self.client.list_objects_v2(**params)
            key_list = [{"Key": one["Key"]} for one in page.get("Contents") or []]
            if key_list:
                self.client.delete_objects(Bucket=self.bucket_name, Delete={"Objects": key_list, "Quiet": True})
                count += len(key_list)
            token = page.get("NextContinuationToken")
            if not token:
                return count

    def url_get(self, key, expire_sec=3600, file_name=None, content_type=None):
        params = {"Bucket": self.bucket_name, "Key": key}
        if file_name:
            params["ResponseContentDisposition"] = f"inline; filename*=UTF-8''{quote(file_name)}"
        if content_type:
            params["ResponseContentType"] = content_type
        return self.client.generate_presigned_url("get_object", Params=params, ExpiresIn=int(expire_sec))
