# the check of the deployed backend of obsidian-remote: the provider function asked on aws,
# with a space of its own and a stand-in agent of this process that reaches aws with the
# credential the provider issued it; everything made is removed again.
#
#   python3 check_deploy.py            the function asked as the subsystem asks it (invoked directly,
#                                      by the deploy user): what it exposes; a space made; an agent
#                                      made (its queue) and connected (a credential for an hour); a
#                                      stand-in agent (remote_store_local.AgentStub) on that credential
#                                      writes a sample vault to the real table and bucket, and answers
#                                      tasks from its real queue; what the credential may NOT reach
#                                      (the rows of the space, another vault, another agent's queue);
#                                      a folder, a file by its path, a note with its links, backlinks,
#                                      search, signed addresses read over https; a public link used and
#                                      revoked; a file moved (the vault made editable, the links to it
#                                      written anew; a link that gives edit, one of reading alone);
#                                      the vault, the agents and the space removed with every
#                                      row, object and queue
#   python3 check_deploy.py --keep     the space is left (its id is printed), to look at
#   python3 check_deploy.py flow       the way a page goes: a throwaway account of the user pool (role
#                                      product-obsidian-remote) signs in, makes its space at the backend
#                                      service subsystem (https, its session), makes an agent; the
#                                      agent connects at the public door of the subsystem; then the space
#                                      and the account are removed
#   python3 check_deploy.py orphan [--remove]
#                                      what the table and the bucket hold of a vault or an agent that no
#                                      space names any more (a removal cut short before it was
#                                      resumable): listed; with --remove, removed (asks confirm-YYYYMMDD)
#
# the first form asks no session of an account: the events are those the subsystem sends
# (kind service), with an owner that is no account (CHECK_USER_ID), so what it makes is
# never listed to anybody. run after ensure_architect.py and service_register.py.

import argparse
import gzip
import json
import sys
import time
from pathlib import Path
from urllib.request import urlopen

DIR_SELF = Path(__file__).resolve().parent
sys.path.insert(0, str(DIR_SELF))
from aws_oa_dir import DIR_AWS_OA  # noqa: E402,F401  the repository of the deployment, on the path of python

from aws_utils import TestFail, check, check_count, step  # noqa: E402
from config_gen import CONFIG_KEY, aws_client_make, config_gen_load, config_load, subsystem_gen_load  # noqa: E402
from remote_store_local import AgentStub, path_local_add  # noqa: E402
from sample_vault import png_build, vault_tree_scanned_build  # noqa: E402

CHECK_USER_ID = "check0obsidianre"
ROLE_PRODUCT = "product-obsidian-remote"
WAIT_SEC = 60


class Remote:
    """the provider function, asked as the subsystem asks it, for one space of the check."""

    def __init__(self, config, function_name, service_id):
        self.client = aws_client_make(config, "lambda")
        self.function_name = function_name
        self.service_id = service_id
        self.instance = {"serviceId": service_id, "name": "check_deploy", "owner": {"userId": CHECK_USER_ID, "userName": "check"}, "config": {}}

    def invoke(self, event):
        answer = self.client.invoke(FunctionName=self.function_name, InvocationType="RequestResponse", Payload=json.dumps(event).encode("utf-8"))
        payload = json.loads(answer["Payload"].read().decode("utf-8"))
        if answer.get("FunctionError"):
            raise TestFail(f"the function failed: {payload}")
        return payload

    def hook(self, hook):
        return self.invoke({"kind": "service", "op": "hook", "hook": hook, "instance": self.instance, "caller": {"kind": "kernel"}, "timeZone": "+09"})

    def api(self, api_name, caller_kind="page", **params):
        user = {"userId": CHECK_USER_ID, "userName": "check", "roleList": [ROLE_PRODUCT]} if caller_kind == "page" else None
        return self.invoke({"kind": "service", "op": "api", "api": api_name, "params": params, "instance": self.instance, "caller": {"kind": caller_kind, "user": user}, "timeZone": "+09"})

    def data(self, api_name, caller_kind="page", **params):
        answer = self.api(api_name, caller_kind, **params)
        if answer.get("code") != 0:
            raise TestFail(f"{api_name} answered {answer.get('code')}: {answer.get('message')} {answer.get('data') or ''}")
        return answer["data"]


def agent_cloud_make(connected):
    """the table, the bucket and the queue as an agent reaches them: with the credential
    agentConnect answered, and nothing else."""
    import boto3

    from remote_cloud_aws import BucketS3, QueueSqs, TableDynamo, s3_client_make

    credential = connected["credential"]
    session = boto3.Session(
        aws_access_key_id=credential["accessKeyId"], aws_secret_access_key=credential["secretAccessKey"],
        aws_session_token=credential["sessionToken"], region_name=connected["region"],
    )

    class QueueSecond(QueueSqs):
        # the stand-in asks its queue every 0.2 s: a wait of a second, so it is not asked many times a second
        def receive(self, wait_sec=20, count_max=10):
            return super().receive(1, count_max)

    sqs = session.client("sqs")

    class Platform:
        def queue_get(self, queue_url):
            return QueueSecond(sqs, queue_url)

    return {
        "table": TableDynamo(session.resource("dynamodb").meta.client, connected["tableName"]),
        "bucket": BucketS3(s3_client_make(session, connected["region"]), connected["bucketName"]),
        "platform": Platform(), "sqs": sqs,
    }


def is_denied(run):
    """True when aws refused what the credential asked (AccessDenied of any service)."""
    try:
        run()
    except Exception as error:  # noqa: BLE001
        code = getattr(error, "response", {}).get("Error", {}).get("Code", "")
        if "AccessDenied" in code or code in ("AccessDenied", "403"):
            return True
        raise
    return False


def until(read, is_done, text):
    """read() asked again until is_done(what it read), up to WAIT_SEC (an index of dynamodb
    follows its table within a second or so) -> what was read last."""
    time_end = time.time() + WAIT_SEC
    while True:
        value = read()
        if is_done(value):
            return value
        if time.time() > time_end:
            raise TestFail(f"{text}: not within {WAIT_SEC} s ({str(value)[:300]})")
        time.sleep(1)


def direct(args):
    config = config_load()
    path_local_add(config)
    import remote_protocol as protocol

    gen = config_gen_load().get(CONFIG_KEY) or {}
    if not gen.get("provider_function_arn"):
        raise SystemExit("config_gen.yaml has no provider function: run ensure_architect.py first")
    remote = Remote(config, gen["provider_function"], f"check{protocol.id_make(11)}")
    dynamodb = aws_client_make(config, "dynamodb")
    s3 = aws_client_make(config, "s3")
    sqs_deploy = aws_client_make(config, "sqs")

    def partition_count(pk):
        return dynamodb.query(TableName=gen["table_data"], KeyConditionExpression="pk = :pk", ExpressionAttributeValues={":pk": {"S": pk}}, Select="COUNT")["Count"]

    def object_count(prefix):
        return s3.list_objects_v2(Bucket=gen["bucket_content"], Prefix=prefix).get("KeyCount", 0)

    step("expose: what the function says it is")
    exposed = remote.invoke({"kind": "service", "op": "expose"})
    api_name_list = [one["name"] for one in exposed["data"]["expose"]["apiList"]]
    from test import API_NAME_LIST

    check(exposed["code"] == 0 and exposed["data"]["expose"]["instance"]["mode"] == "single" and sorted(api_name_list) == API_NAME_LIST, f"the function exposes the template, one instance per account ({len(api_name_list)} apis, those of the data document)")

    step("a space, an agent and its credential")
    check(remote.hook("onCreate")["code"] == 0, f"a space is made ({remote.service_id})")
    stub, agent_id, agent_id_other, vault_id = None, "", "", ""
    try:
        made = remote.data("agentCreate", name="check agent")
        agent_id = made["agent"]["agentId"]
        token = protocol.join_token_read(made["joinToken"])
        check(token and token["agentId"] == agent_id and token["apiUrl"].startswith("https://") and token["serviceId"] == remote.service_id, "an agent is made: its join token names the public door of the subsystem, the space, the agent")
        queue_url = sqs_deploy.get_queue_url(QueueName=f"{gen['queue_prefix']}{agent_id}")["QueueUrl"]
        check(queue_url.endswith(f"{gen['queue_prefix']}{agent_id}"), "its queue is there")
        agent_id_other = remote.data("agentCreate", name="check agent 2")["agent"]["agentId"]
        refused = remote.api("agentConnect", "public", **dict(protocol.connect_build("0" * 40, agent_id, int(time.time() * 1000))))
        check(refused["code"] == -8 and refused["data"]["reason"] == protocol.REASON_SIGN_WRONG, "an agent signing with another secret is not let in")
        made_vault = remote.data("vaultCreate", name="Check vault", agentId=agent_id, access={"kind": "mount", "path": "/nowhere"}, isScanStarted=False)
        vault_id = made_vault["vault"]["vaultId"]
        check(made_vault["isAgentTold"] is False, "a vault is made while its agent is away: written all the same, the agent takes it up when it connects")
        connected = remote.data("agentConnect", "public", **protocol.connect_build(token["secret"], agent_id, int(time.time() * 1000)))
        credential = connected["credential"] or {}
        check(
            credential.get("sessionToken") and credential.get("expireMs", 0) > time.time() * 1000 + 50 * 60 * 1000 and connected["queueUrl"] == queue_url
            and [one["vaultId"] for one in connected["vaultList"]] == [vault_id] and connected["tableName"] == gen["table_data"],
            "the agent connects: its queue, the table, the bucket, its vault, a credential for an hour",
        )

        step("what the credential of the agent reaches, and what it does not")
        cloud = agent_cloud_make(connected)
        table, bucket = cloud["table"], cloud["bucket"]
        check(is_denied(lambda: table.get(protocol.pk_space(remote.service_id), protocol.sk_agent(agent_id))), "it cannot read the rows of the space (where the secrets of agents are)")
        check(is_denied(lambda: table.put({"pk": protocol.pk_vault("othervault001"), "sk": "x"})), "it cannot write a vault not bound to it")
        check(is_denied(lambda: bucket.put("note/othervault001/x", b"x", "text/plain")), "it cannot write the objects of another vault")
        queue_url_other = sqs_deploy.get_queue_url(QueueName=f"{gen['queue_prefix']}{agent_id_other}")["QueueUrl"]
        check(is_denied(lambda: cloud["sqs"].receive_message(QueueUrl=queue_url_other, WaitTimeSeconds=0)), "it cannot read the queue of another agent")

        step("a stand-in agent on that credential: a vault scanned into the real table and bucket")
        stub = AgentStub(cloud, {"agentId": agent_id, "secret": token["secret"], "queueUrl": queue_url}, vault_tree_scanned_build(), heartbeat_sec=5).start()
        stub.op_run(protocol.OP_VAULT_BIND, {"vault": connected["vaultList"][0]})
        until(lambda: remote.data("spaceGet")["agentList"], lambda agent_list: next(one for one in agent_list if one["agentId"] == agent_id)["isOnline"], "the agent is online")
        scan_asked = remote.api("vaultScan", vaultId=vault_id)
        check(scan_asked["code"] == 0 or (scan_asked["code"] == -4 and scan_asked["data"]["reason"] == protocol.REASON_AGENT_TIMEOUT), "a scan is asked through the queue of the agent")
        vault = until(lambda: remote.data("vaultGet", vaultId=vault_id)["vault"], lambda one: ((one.get("state") or {}).get("scan") or {}).get("state") == protocol.SCAN_IDLE, "the scan ended")
        check(vault["state"]["count"]["note"] == 36 and vault["isAgentOnline"], f"the vault is written: {vault['state']['count']}")

        step("reading, as a page reads")
        root = until(lambda: [one["name"] for one in remote.data("dirList", vaultId=vault_id)["fileList"]], lambda name_list: "Welcome.md" in name_list, "the root listed by its index")
        check({"研究", "日本語", "attachments"} <= set(root), "what a folder holds, folders first")
        welcome = until(lambda: remote.api("fileGet", vaultId=vault_id, path="welcome.MD"), lambda answer: answer["code"] == 0, "a file by its path")["data"]["file"]
        note = remote.data("noteGet", vaultId=vault_id, fileId=welcome["fileId"])
        check(note["text"].startswith("# Welcome") and any(one.get("dstFile") for one in note["linkList"]), "a note: its text from the bucket, its links with their targets")
        back = until(lambda: remote.data("backlinkList", vaultId=vault_id, fileId=welcome["fileId"])["linkList"], lambda link_list: len(link_list) > 0, "the backlinks of Welcome")
        check(all(one["srcFile"] for one in back), f"its backlinks, each with its note ({len(back)})")
        found = remote.data("fileSearch", vaultId=vault_id, query="习/反")
        check(found["source"] == "agent" and [one["file"]["path"] for one in found["hitList"]] == ["研究/深度学习/反向传播.md"], "search is answered by the agent through its queue")
        picture = remote.data("fileGet", vaultId=vault_id, path="attachments/diagram.png")["file"]
        url_by_id = remote.data("fileUrlGet", vaultId=vault_id, fileIdList=[picture["fileId"], welcome["fileId"]])["urlByFileId"]
        with urlopen(url_by_id[picture["fileId"]]["url"], timeout=30) as response:
            check(response.read() == png_build() and response.headers.get("Content-Type") == "image/png", "a picture is uploaded by the agent and read by its signed address")
        with urlopen(url_by_id[welcome["fileId"]]["url"], timeout=30) as response:
            body = response.read()
            check(gzip.decompress(body).decode("utf-8").startswith("# Welcome") if body[:2] == b"\x1f\x8b" else body.decode("utf-8").startswith("# Welcome"), "a note kept in the bucket is read by its signed address")

        step("a public link of the vault")
        link = remote.data("linkCreate", vaultId=vault_id, expire={"durationSec": 3600})["link"]
        read = remote.data("linkCall", "public", token=link["token"], api="noteGet", params={"vaultId": "another", "path": "Welcome.md"})
        check(read["file"]["fileId"] == welcome["fileId"], "whoever holds it reads the vault of the link")
        remote.data("linkRevoke", vaultId=vault_id, linkId=link["linkId"])
        refused = remote.api("linkCall", "public", token=link["token"], api="noteGet", params={"path": "Welcome.md"})
        check(refused["code"] == -8 and refused["data"]["reason"] == "linkRevoked", "a revoked link is refused at once")

        step("a file moved: the vault editable, the links to it written anew")
        target = remote.data("fileGet", vaultId=vault_id, path="Notes on search.md")["file"]
        refused = remote.api("fileMove", vaultId=vault_id, fileId=target["fileId"], pathNew="Search notes.md")
        check(refused["code"] == -8 and refused["data"]["reason"] == protocol.REASON_VAULT_READ_ONLY, "nothing of a read-only vault is moved")
        remote.data("vaultSet", vaultId=vault_id, setting={"isEditable": True})
        plan = remote.data("fileMove", vaultId=vault_id, fileId=target["fileId"], pathNew="Archive/Search notes.md", isDryRun=True)["plan"]
        check(plan["folderNewList"] == ["Archive"] and plan["linkList"] and all(one["state"] == protocol.LINK_PENDING for one in plan["linkList"]), f"a dry run answers the plan ({len(plan['linkList'])} links to write anew)")
        moved = remote.data("fileMove", vaultId=vault_id, fileId=target["fileId"], pathNew="Archive/Search notes.md")
        move = until(lambda: remote.data("moveGet", vaultId=vault_id, moveId=moved["moveId"])["move"], lambda one: one["state"] in (protocol.MOVE_DONE, protocol.MOVE_FAILED), "the move ended")
        check(move["state"] == protocol.MOVE_DONE and remote.data("fileGet", vaultId=vault_id, fileId=target["fileId"])["file"]["path"] == "Archive/Search notes.md", "the agent wrote how it went in its row; the file lies at its new path with its id")
        back = until(lambda: remote.data("backlinkList", vaultId=vault_id, fileId=target["fileId"])["linkList"], lambda link_list: link_list and all(one["raw"] == "Search notes" for one in link_list), "its backlinks written anew")
        check(len(back) == len(plan["linkList"]), f"its backlinks are found by its id, written anew ({len(back)})")
        link_edit = remote.data("linkCreate", vaultId=vault_id, expire={"durationSec": 3600}, permissionList=["edit"])["link"]
        link_read = remote.data("linkCreate", vaultId=vault_id, expire={"durationSec": 3600})["link"]
        by_link = remote.data("linkCall", "public", token=link_edit["token"], api="fileMove", params={"fileId": target["fileId"], "pathNew": "Notes on search.md", "isDryRun": True})
        refused = remote.api("linkCall", "public", token=link_read["token"], api="fileMove", params={"fileId": target["fileId"], "pathNew": "Notes on search.md", "isDryRun": True})
        check(by_link["plan"]["pathNew"] == "Notes on search.md" and refused["code"] == -8 and refused["data"]["reason"] == protocol.REASON_LINK_READ_ONLY, "a link that gives edit asks a move; a link of reading alone is refused")

        step("a note written and a note made: the text handed to the agent through the bucket")
        note = remote.data("noteGet", vaultId=vault_id, path="Welcome.md")
        written = remote.data("noteWrite", vaultId=vault_id, fileId=note["file"]["fileId"], text=note["text"] + "\nA line from the check.\n", hashBase=note["file"]["hash"])
        check(written["isChanged"] is True and written["file"]["hash"] not in ("", note["file"]["hash"]), "noteWrite: the agent read the text from the bucket with its credential, and wrote the note")
        check(remote.data("noteGet", vaultId=vault_id, fileId=note["file"]["fileId"])["text"].endswith("A line from the check.\n"), "noteGet reads the new text")
        refused = remote.api("noteWrite", vaultId=vault_id, fileId=note["file"]["fileId"], text="from a page that read it long ago\n", hashBase=note["file"]["hash"])
        check(refused["code"] == -2 and refused["data"]["reason"] == protocol.REASON_NOTE_CHANGED and refused["data"]["file"]["hash"] == written["file"]["hash"], "another note than the page read: -2 noteChanged, with the note as it is now")
        made = remote.data("noteCreate", vaultId=vault_id, path="Inbox/From the check", text="# From the check\n")
        check(made["file"]["path"] == "Inbox/From the check.md" and [one["path"] for one in made["folderNewList"]] == ["Inbox"] and remote.data("folderCreate", vaultId=vault_id, path="Inbox/Later")["file"]["kind"] == "dir", "a note and a folder made")
        check(object_count(f"stage/{vault_id}/write/") == 0, "no text is left waiting in the bucket")
        refused = remote.api("linkCall", "public", token=link_read["token"], api="noteWrite", params={"fileId": note["file"]["fileId"], "text": "x"})
        check(refused["code"] == -8 and refused["data"]["reason"] == protocol.REASON_LINK_READ_ONLY, "a link of reading alone writes no note")

        step("removed: the vault, the agents, the space")
        refused = remote.api("agentRemove", agentId=agent_id)
        check(refused["code"] == -8 and refused["data"]["reason"] == "vaultBound", "an agent with a vault bound to it is not removed")
        stub.stop()
        stub = None
        removed = remote.data("vaultRemove", vaultId=vault_id)
        check(removed["rowRemovedCount"] > 190 and partition_count(protocol.pk_vault(vault_id)) == 0 and object_count(f"note/{vault_id}/") == 0 and object_count(f"stage/{vault_id}/") == 0, "the vault removed leaves no row and no object")
        vault_id = ""
    finally:
        if stub is not None:
            stub.stop()
        if args.keep:
            print(f"\nthe space of the check is kept: {remote.service_id} (owner {CHECK_USER_ID})")
        else:
            gone = remote.hook("onDestroy")
            queue_left = sqs_deploy.list_queues(QueueNamePrefix=f"{gen['queue_prefix']}{agent_id}").get("QueueUrls") or [] if agent_id else []
            check(
                gone["code"] == 0 and partition_count(protocol.pk_space(remote.service_id)) == 0 and all(partition_count(protocol.pk_agent(one)) == 0 for one in (agent_id, agent_id_other) if one)
                and queue_left == [] and (not vault_id or partition_count(protocol.pk_vault(vault_id)) == 0),
                "the space is removed with its agents, their queues and every row",
            )
    print(f"\nall passed ({check_count()} checks)")
    return 0


def flow():
    """the way a page goes: an account, its session, the subsystem over https; the public door."""
    import yaml

    from aws_utils import session_start
    from aws_utils.service_check_util import ServicePage, account_make, account_remove, check_context_make, http_call
    from config_gen import SUB_NAME_AUTH

    config = config_load()
    path_local_add(config)
    import remote_protocol as protocol
    subsystem_gen = subsystem_gen_load()
    with open(DIR_AWS_OA / SUB_NAME_AUTH / "config_gen.yaml") as f:
        cognito_gen = yaml.safe_load(f) or {}
    ctx = check_context_make(config, subsystem_gen.get("api_endpoint"), subsystem_gen["access"], cognito_gen)
    template_name = config[CONFIG_KEY]["template_name"]

    def data_remove(page, overview):
        for instance in overview["instanceList"]:
            page.call("POST", "/instance/delete", {"serviceId": instance["serviceId"]})

    step("an account, and its space")
    user = account_make(ctx, [ROLE_PRODUCT])
    page = ServicePage(ctx, user)
    try:
        session_start(ctx, user)
        instance = page.data("POST", "/instance/create", {"templateName": template_name})["instance"]

        def data(api_name, **params):
            answer = page.call("POST", "/api/call", {"target": {"templateName": template_name}, "api": api_name, "params": params})
            if answer["code"] != 0:
                raise TestFail(f"{api_name} answered {answer['code']}: {answer.get('message')} {answer.get('data') or ''}")
            return answer["data"]

        check(instance["template"]["name"] == template_name and data("spaceGet") ["agentList"] == [], "an account signed in holding the role of the product makes its space: the one instance of the template")
        second = page.call("POST", "/instance/create", {"templateName": template_name})
        check(second["code"] != 0, "a second space is not made: one per account")
        made = data("agentCreate", name="flow agent")
        token = protocol.join_token_read(made["joinToken"])
        check(token["apiUrl"].rstrip("/") == subsystem_gen["api_endpoint"].rstrip("/"), "the join token names the public door of this subsystem")

        step("the agent at the public door")
        status, _headers, payload = http_call("POST", f"{token['apiUrl']}/public/api/call", body={"serviceId": token["serviceId"], "api": "agentConnect", "params": protocol.connect_build(token["secret"], token["agentId"], int(time.time() * 1000))})
        check(status == 200 and payload["code"] == 0 and payload["data"]["credential"]["sessionToken"], "the agent connects over https without an account, by its signature")
        status, _headers, payload = http_call("POST", f"{token['apiUrl']}/public/api/call", body={"serviceId": token["serviceId"], "api": "spaceGet", "params": {}})
        check(payload["code"] != 0, "an api of the page is not answered at the public door")

        step("the space removed")
        page.data("POST", "/instance/delete", {"serviceId": instance["serviceId"]})
        gen = config_gen_load().get(CONFIG_KEY) or {}
        left = aws_client_make(config, "dynamodb").query(TableName=gen["table_data"], KeyConditionExpression="pk = :pk", ExpressionAttributeValues={":pk": {"S": protocol.pk_space(instance["serviceId"])}}, Limit=5)["Items"]
        queue_left = aws_client_make(config, "sqs").list_queues(QueueNamePrefix=f"{gen['queue_prefix']}{token['agentId']}").get("QueueUrls") or []
        check(left == [] and queue_left == [], "nothing of the space is left: no row, no queue")
    finally:
        account_remove(ctx, user, data_remove)
    check(True, "the account is removed")
    print(f"\nall passed ({check_count()} checks)")
    return 0


def orphan(is_removed):
    """the partitions of the table and the prefixes of the bucket of vaults and agents no row of a
    space names. the table is scanned (keys only): a maintenance read, not something a service does."""
    config = config_load()
    path_local_add(config)
    import remote_protocol as protocol
    from aws_utils import delete_confirm

    gen = config_gen_load().get(CONFIG_KEY) or {}
    dynamodb, s3 = aws_client_make(config, "dynamodb"), aws_client_make(config, "s3")
    table, bucket = gen["table_data"], gen["bucket_content"]
    vault_named, agent_named, count_by_pk = set(), set(), {}
    start_key = None
    while True:
        params = {"TableName": table, "ProjectionExpression": "pk, sk"}
        if start_key:
            params["ExclusiveStartKey"] = start_key
        page = dynamodb.scan(**params)
        for item in page.get("Items", []):
            pk, sk = item["pk"]["S"], item["sk"]["S"]
            if sk.startswith(protocol.SK_VAULT_PREFIX):
                vault_named.add(sk[len(protocol.SK_VAULT_PREFIX):])
            elif sk.startswith(protocol.SK_AGENT_PREFIX):
                agent_named.add(sk[len(protocol.SK_AGENT_PREFIX):])
            if pk.startswith(("v#", "a#")):
                count_by_pk[pk] = count_by_pk.get(pk, 0) + 1
        start_key = page.get("LastEvaluatedKey")
        if not start_key:
            break
    pk_orphan_list = sorted(pk for pk in count_by_pk if (pk.startswith("v#") and pk[2:] not in vault_named) or (pk.startswith("a#") and pk[2:] not in agent_named))
    prefix_orphan_list = []
    for top in ("note/", "stage/"):
        for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=top, Delimiter="/"):
            for one in page.get("CommonPrefixes") or []:
                if one["Prefix"][len(top):].rstrip("/") not in vault_named:
                    prefix_orphan_list.append(one["Prefix"])
    for pk in pk_orphan_list:
        print(f"table  {pk}: {count_by_pk[pk]} row(s) no space names")
    for prefix in prefix_orphan_list:
        print(f"bucket {prefix}: objects of a vault no space names")
    if not pk_orphan_list and not prefix_orphan_list:
        print("nothing is left that no space names")
        return 0
    if not is_removed:
        print("run again with --remove to remove them")
        return 0
    delete_confirm(f"{len(pk_orphan_list)} partition(s) of the table and {len(prefix_orphan_list)} prefix(es) of the bucket that no space names will be removed.")
    from remote_cloud_aws import BucketS3

    bucket_content = BucketS3(s3, bucket)
    for pk in pk_orphan_list:
        # the client of the deploy user is the low level one: keys and values typed ({"S": ...})
        key_list, start_key = [], None
        while True:
            params = {"TableName": table, "KeyConditionExpression": "pk = :pk", "ExpressionAttributeValues": {":pk": {"S": pk}}, "ProjectionExpression": "pk, sk"}
            if start_key:
                params["ExclusiveStartKey"] = start_key
            page = dynamodb.query(**params)
            key_list += [{"pk": item["pk"], "sk": item["sk"]} for item in page.get("Items", [])]
            start_key = page.get("LastEvaluatedKey")
            if not start_key:
                break
        for index in range(0, len(key_list), 25):
            request = {table: [{"DeleteRequest": {"Key": key}} for key in key_list[index:index + 25]]}
            while request:
                request = dynamodb.batch_write_item(RequestItems=request).get("UnprocessedItems") or None
        print(f"table  {pk}: {len(key_list)} row(s) removed")
    for prefix in prefix_orphan_list:
        print(f"bucket {prefix}: {bucket_content.delete_prefix(prefix)} object(s) removed")
    return 0


def main():
    parser = argparse.ArgumentParser(description="check the deployed backend of obsidian-remote")
    parser.add_argument("item", nargs="?", default="direct", choices=["direct", "flow", "orphan"])
    parser.add_argument("--keep", action="store_true", help="leave the space of the check")
    parser.add_argument("--remove", action="store_true", help="orphan: remove what is found")
    args = parser.parse_args()
    if args.item == "flow":
        return flow()
    if args.item == "orphan":
        return orphan(args.remove)
    return direct(args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except TestFail as error:
        print(f"\nFAILED after {check_count()} checks: {error}")
        sys.exit(1)
