# the check of the deployed backend of web-note: the provider function asked on aws, with a
# space of its own; everything made is removed again.
#
#   python3 check_deploy.py            the function asked as the subsystem asks it (invoked directly, by
#                                      the deploy user): what it exposes; a space and a vault made; topics,
#                                      a note written, saved and read (a long text by a signed address,
#                                      over https); an old version refused; the order of a topic; events
#                                      without a gap; as-of; an asset uploaded to the signed address the
#                                      function answered and read back over https; a note removed with
#                                      its asset, restored; a public link used, read only, revoked; the
#                                      registry read; then the vault and the space removed with every
#                                      row and object
#   python3 check_deploy.py --keep     the space is left (its id is printed), to look at
#   python3 check_deploy.py flow       the way a page goes: a throwaway account of the user pool (the role
#                                      of the product, and the role the index service asks) signs in,
#                                      makes its space at the backend service subsystem (https, its
#                                      session), a vault and a note; the note is found by a part of its
#                                      name (the index service); whoever holds a link reads it at the
#                                      public door; then the space and the account are removed
#   python3 check_deploy.py orphan [--remove]
#                                      the vaults the table still lists that no space names any more (a
#                                      removal cut short): listed; with --remove, removed (asks
#                                      confirm-YYYYMMDD)
#
# the first form asks no session of an account: the events are those the subsystem sends
# (kind service), with an owner that is no account (CHECK_USER_ID), so what it makes is
# never listed to anybody, and the index service is not reached (names are then found by
# their beginning). run after ensure_architect.py and service_register.py. it changes
# nothing but what it makes itself.

import argparse
import gzip
import hashlib
import json
import sys
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

DIR_SELF = Path(__file__).resolve().parent
sys.path.insert(0, str(DIR_SELF))
from aws_oa_dir import DIR_AWS_OA  # noqa: E402,F401  the repository of the deployment, on the path of python

from aws_utils import TestFail, check, check_count, delete_confirm, step  # noqa: E402
from config_gen import CONFIG_KEY, aws_client_make, config_gen_load, config_load, subsystem_gen_load  # noqa: E402
from note_seed import png_build  # noqa: E402
from note_store_local import path_local_add  # noqa: E402

CHECK_USER_ID = "check0webnote000"
ROLE_PRODUCT = "product-web-note"
# the role the index service of the deployment asks of an account (@aws_oa/_doc_page_index: its audience)
ROLE_INDEX_DEFAULT = "doc-storage"
SEARCH_WAIT_SEC = 40


class Remote:
    """the provider function, asked as the subsystem asks it, for one space of the check."""

    def __init__(self, config, function_name, service_id):
        self.client = aws_client_make(config, "lambda")
        self.function_name = function_name
        self.service_id = service_id
        self.instance = {"serviceId": service_id, "name": "check_deploy", "owner": {"userId": CHECK_USER_ID, "userName": "check"}, "config": {}, "dependencyList": []}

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
        return self.invoke({
            "kind": "service", "op": "api", "api": api_name, "params": params, "instance": self.instance,
            "caller": {"kind": caller_kind, "user": user, "serviceId": "", "clientInstanceId": "check0deploy0000", "chain": []}, "timeZone": "+09",
        })

    def data(self, api_name, caller_kind="page", **params):
        answer = self.api(api_name, caller_kind, **params)
        if answer.get("code") != 0:
            raise TestFail(f"{api_name} answered {answer.get('code')}: {answer.get('message')} {answer.get('data') or ''}")
        return answer["data"]

    def link(self, token, api_name, **params):
        return self.api("linkCall", "public", token=token, api=api_name, params=params)


def refused(answer, code, reason=None):
    return answer.get("code") == code and (reason is None or (answer.get("data") or {}).get("reason") == reason)


def url_read(url):
    """the bytes a signed address answers over https, read as a page reads them -> (status, bytes, type)."""
    try:
        with urlopen(url, timeout=30) as answer:
            data = answer.read()
            if answer.headers.get("Content-Encoding") == "gzip":
                data = gzip.decompress(data)
            return answer.status, data, answer.headers.get("Content-Type") or ""
    except HTTPError as error:
        return error.code, b"", ""


def url_put(url, header_by_name, data):
    """the bytes of an asset PUT to a signed address, as a page does -> the http status."""
    try:
        with urlopen(Request(url, data=data, headers=dict(header_by_name), method="PUT"), timeout=60) as answer:
            return answer.status
    except HTTPError as error:
        return error.code


def direct(args):
    config = config_load()
    path_local_add(config)
    import note_protocol as protocol

    gen = config_gen_load().get(CONFIG_KEY) or {}
    if not gen.get("provider_function_arn"):
        raise SystemExit("config_gen.yaml has no provider function: run ensure_architect.py first")
    remote = Remote(config, gen["provider_function"], f"check{int(time.time() * 1000):013d}")
    dynamodb = aws_client_make(config, "dynamodb")
    s3 = aws_client_make(config, "s3")

    def partition_count(pk):
        return dynamodb.query(TableName=gen["table_data"], KeyConditionExpression="pk = :pk", ExpressionAttributeValues={":pk": {"S": pk}}, Select="COUNT")["Count"]

    def object_count(prefix):
        return s3.list_objects_v2(Bucket=gen["bucket_content"], Prefix=prefix).get("KeyCount", 0)

    step("expose: what the function says it is")
    exposed = remote.invoke({"kind": "service", "op": "expose"})
    api_name_set = {one["name"] for one in (exposed.get("data") or {}).get("expose", {}).get("apiList") or []}
    check(exposed.get("code") == 0 and {"vaultCreate", "noteSave", "childList", "asOfGet", "linkCall", "registryList"} <= api_name_set, f"the function exposes the apis of web-note ({len(api_name_set)})")
    check(exposed["data"]["expose"]["instance"]["mode"] == "single" and [one["name"] for one in exposed["data"]["expose"]["dependencyList"]] == ([gen["index_infra"]] if gen.get("index_infra") else []), "one space per account; it names the index service of its config")

    step("a space, a vault")
    check(remote.hook("onCreate").get("code") == 0, "a space is made")
    vault_id = ""
    try:
        vault = remote.data("vaultCreate", name="check_deploy")["vault"]
        vault_id = vault["vaultId"]
        print(f"  the space {remote.service_id}, the vault {vault_id}")
        check([item["node"]["name"] for item in remote.data("childList", vaultId=vault_id, nodeId=vault_id)["itemList"]] == ["Default", "Trash"] and remote.data("vaultGet", vaultId=vault_id)["seq"] == 4, "it has the topic Default and the topic Trash; four events made it")

        step("topics, a note, versions")
        topic = remote.data("topicCreate", vaultId=vault_id, name="Check topic")["node"]["nodeId"]
        diary = remote.data("topicCreate", vaultId=vault_id, name="Check diary", order={"by": "time", "isDescending": True})["node"]["nodeId"]
        note = remote.data("noteCreate", vaultId=vault_id, topicId=topic, name="Check note", text=f"a note about [the topic](topic:{topic})", meta={"made": "by check_deploy"})
        note_id = note["node"]["nodeId"]
        check(note["node"]["version"] == 1 and [edge["dst"] for edge in note["referList"]] == [topic], "a note is made, its REFER edge written from its text")
        check(remote.data("nodeGet", vaultId=vault_id, nodeId=note_id, isTextIncluded=True)["text"].startswith("a note about"), "its text is read back from the bucket")
        long_text = "a long text, answered by an address. " * 12000
        saved = remote.data("noteSave", isNewVersion=True, vaultId=vault_id, noteId=note_id, versionBase=1, text=long_text)
        got = remote.data("nodeGet", vaultId=vault_id, nodeId=note_id, isTextIncluded=True)
        status, data, _type = url_read(got.get("textUrl") or "")
        check(saved["node"]["version"] == 2 and saved["referList"] == [] and status == 200 and data.decode("utf-8") == long_text, "saved with a long text: version 2; the text is read over https by a signed address, gzip")
        check(refused(remote.api("noteSave", isNewVersion=True, vaultId=vault_id, noteId=note_id, versionBase=1, text="stale"), -2, "versionChanged"), "a save made on the old version is refused")
        check(remote.data("nodeGet", vaultId=vault_id, nodeId=note_id, version=1, isTextIncluded=True)["text"].startswith("a note about"), "version 1 is read as it was")
        edited = remote.data("noteSave", vaultId=vault_id, noteId=note_id, versionBase=2, editBase=saved["node"]["seqEdit"], text="edited in place")["node"]
        check(edited["version"] == 2 and edited["seqEdit"] > saved["node"]["seqEdit"] and remote.data("nodeGet", vaultId=vault_id, nodeId=note_id, isTextIncluded=True)["text"] == "edited in place", "saved in place: version 2 holds the new text, no version is made")
        check(refused(remote.api("noteSave", vaultId=vault_id, noteId=note_id, versionBase=2, editBase=saved["node"]["seqEdit"], text="stale"), -2, "versionChanged"), "a save in place over another one made since is refused")
        for name, time_ms in (("first", 1000), ("third", 3000), ("second", 2000)):
            remote.data("noteCreate", vaultId=vault_id, topicId=diary, name=name, data={"timeMs": time_ms})
        check([item["node"]["name"] for item in remote.data("childList", vaultId=vault_id, nodeId=diary)["itemList"]] == ["third", "second", "first"] and [item["node"]["name"] for item in remote.data("childList", vaultId=vault_id, nodeId=diary, order="rank", limit=2)["itemList"]] == ["first", "third"], "a timeline orders by the moment on its edges (an index of the table); by rank it stands as made, a page at a time")
        seq_before_move = remote.data("vaultGet", vaultId=vault_id)["seq"]
        remote.data("nodeMove", vaultId=vault_id, nodeId=note_id, containerId=diary)
        event_list = remote.data("eventList", vaultId=vault_id, seqAfter=0, limit=200)["eventList"]
        check([event["seq"] for event in event_list] == list(range(1, len(event_list) + 1)) and event_list[-1]["type"] == "edgeMove", "the events of the vault count up without a gap; the move is one of them")
        check([item["node"]["name"] for item in remote.data("asOfGet", vaultId=vault_id, nodeId=topic, seq=seq_before_move)["outList"]] == ["Check note"] and remote.data("asOfGet", vaultId=vault_id, nodeId=topic, seq=seq_before_move + 1)["outList"] == [], "the topic as it was before the move holds the note; after it, nothing")
        found = remote.data("nodeSearch", vaultId=vault_id, query="Check n")
        check([hit["node"]["name"] for hit in found["hitList"]] == ["Check note"], f"the note is found by the beginning of its name (answered from the {found['source']})")

        step("an asset: uploaded to the signed address, read back")
        picture = png_build(64, 32)
        made = remote.data("assetCreate", vaultId=vault_id, noteId=note_id, name="check.png", mime="image/png", size=len(picture))
        asset_id = made["node"]["nodeId"]
        check(url_put(made["upload"]["url"], made["upload"]["headerByName"], picture[:-1]) in (400, 403), "the bucket refuses a body of another size than the address was made for")
        check(refused(remote.api("assetCommit", vaultId=vault_id, assetId=asset_id), -4, "notUploaded"), "confirmed before its bytes are there: not ready")
        check(url_put(made["upload"]["url"], made["upload"]["headerByName"], picture) == 200, "the bytes are PUT to the signed address")
        committed = remote.data("assetCommit", vaultId=vault_id, assetId=asset_id, hash=hashlib.sha256(picture).hexdigest(), width=64, height=32)["node"]
        url = remote.data("assetUrlGet", vaultId=vault_id, assetIdList=[asset_id])["urlById"][asset_id]["url"]
        status, data, content_type = url_read(url)
        check(committed["state"] == "live" and committed["containerId"] == note_id and status == 200 and data == picture and content_type == "image/png", "confirmed, the asset is in its note; its bytes are read over https, with their type")

        step("the trash")
        removed = remote.data("nodeRemove", vaultId=vault_id, nodeId=note_id)
        check(removed["node"]["state"] == "trashed" and [one["nodeId"] for one in removed["assetTrashedList"]] == [asset_id] and sorted(item["node"]["name"] for item in remote.data("trashList", vaultId=vault_id)["itemList"]) == ["Check note", "check.png"], "the note removed is in the trash, its asset in the asset trash")
        restored = remote.data("nodeRestore", vaultId=vault_id, nodeId=note_id)
        check(restored["node"]["containerId"] == diary and [item["node"]["name"] for item in remote.data("childList", vaultId=vault_id, nodeId=note_id)["itemList"]] == ["check.png"] and remote.data("trashList", vaultId=vault_id)["itemList"] == [], "restored, it is where it lay, with its asset")

        step("a public link")
        link = remote.data("linkCreate", vaultId=vault_id, noteId=note_id, expire={"durationSec": 600})["link"]
        token = link["key"].split(".")[1]
        opened = remote.link(token, "nodeGet", isTextIncluded=True)
        check(opened.get("code") == 0 and opened["data"]["node"]["nodeId"] == note_id and opened["data"]["access"]["isEditable"] is False, "whoever holds the link reads the note, and is told it only reads")
        check("url" in remote.link(token, "assetUrlGet", assetIdList=[asset_id])["data"]["urlById"][asset_id] and refused(remote.link(token, "noteSave", isNewVersion=True, versionBase=2, text="x"), -8, "linkReadOnly") and refused(remote.link(token, "childList", nodeId=diary), -8, "linkApiNotAllowed"), "it reads the picture of the note, changes nothing, asks nothing else")
        remote.data("linkRevoke", vaultId=vault_id, noteId=note_id, linkId=link["linkId"])
        check(refused(remote.link(token, "nodeGet"), -8, "linkRevoked"), "revoked, it opens nothing")

        step("the registry")
        check([one["registryId"] for one in remote.data("registryList")["registryList"]] == ["system"] and isinstance(remote.data("registryPackageList", registryId="system")["packageList"], list) and remote.data("vaultCompGet", vaultId=vault_id)["packageList"] == [], "the registry of the deployment is read; a new vault picks nothing")
    finally:
        if args.keep:
            print(f"\nkept: the space {remote.service_id} (owner {CHECK_USER_ID}), the vault {vault_id}; remove it with: python3 check_deploy.py orphan --remove after its space row is gone, or ask the function onDestroy")
        else:
            step("everything removed")
            answer = remote.hook("onDestroy")
            for _attempt in range(6):
                if not refused(answer, -4):
                    break
                answer = remote.hook("onDestroy")
            left = partition_count(protocol.pk_space(remote.service_id)) + (partition_count(protocol.pk_vault(vault_id)) + partition_count(protocol.pk_event(vault_id)) + partition_count(protocol.pk_node(vault_id, vault_id)) if vault_id else 0)
            check(answer.get("code") == 0 and left == 0 and (not vault_id or object_count(f"note/{vault_id}/") + object_count(f"asset/{vault_id}/") == 0), "the space removed: no row and no object of it is left")
    print(f"\nall passed ({check_count()} checks)")
    return 0


def flow(args):
    """the way a page goes: an account, its session, the subsystem over https; the index; the public door."""
    import yaml

    from aws_utils import session_start
    from aws_utils.service_check_util import ServicePage, account_make, account_me_read, account_remove, check_context_make, http_call
    from config_gen import SUB_NAME_AUTH

    config = config_load()
    subsystem_gen = subsystem_gen_load()
    with open(DIR_AWS_OA / SUB_NAME_AUTH / "config_gen.yaml") as f:
        cognito_gen = yaml.safe_load(f) or {}
    ctx = check_context_make(config, subsystem_gen.get("api_endpoint"), subsystem_gen["access"], cognito_gen)
    template_name = config[CONFIG_KEY]["template_name"]
    is_indexed = bool((config[CONFIG_KEY].get("index") or {}).get("infra"))

    def data_remove(page, overview):
        for instance in overview["instanceList"]:
            page.call("POST", "/instance/delete", {"serviceId": instance["serviceId"]})

    step("an account, and its space")
    user = account_make(ctx, [ROLE_PRODUCT] + ([args.index_role] if is_indexed and args.index_role else []))
    page = ServicePage(ctx, user)
    try:
        session_start(ctx, user)
        instance = page.data("POST", "/instance/create", {"templateName": template_name})["instance"]

        def data(api_name, **params):
            answer = page.call("POST", "/api/call", {"target": {"templateName": template_name}, "api": api_name, "params": params})
            if answer["code"] != 0:
                raise TestFail(f"{api_name} answered {answer['code']}: {answer.get('message')} {answer.get('data') or ''}")
            return answer["data"]

        check(instance["template"]["name"] == template_name and data("spaceGet")["vaultList"] == [], "an account signed in holding the role of the product makes its space: the one instance of the template")
        check(page.call("POST", "/instance/create", {"templateName": template_name})["code"] != 0, "a second space is not made: one per account")
        vault_id = data("vaultCreate", name="flow vault")["vault"]["vaultId"]
        topic = data("topicCreate", vaultId=vault_id, name="Electromagnetism")["node"]["nodeId"]
        note = data("noteCreate", vaultId=vault_id, topicId=topic, name="Maxwell's equations", text="four of them")["node"]
        # the id of the account as every service knows it (the account service's own answer; the
        # throwaway account of the pool carries its sub and name alone)
        user_id = account_me_read(ctx, user)["userId"]
        check(data("nodeGet", vaultId=vault_id, nodeId=note["nodeId"], isTextIncluded=True)["text"] == "four of them" and note["actor"]["userId"] == user_id, "a note is written and read through the subsystem, as the account signed in")

        if is_indexed:
            step("found by a part of its name")
            time_end = time.time() + SEARCH_WAIT_SEC
            while True:
                found = data("nodeSearch", vaultId=vault_id, query="magnet")
                if found["source"] == "index" and found["hitList"]:
                    break
                if time.time() > time_end:
                    raise TestFail(f"the topic was not found by a part of its name within {SEARCH_WAIT_SEC} s: {found}")
                time.sleep(2)
            check([hit["node"]["name"] for hit in found["hitList"]] == ["Electromagnetism"] and found["hitList"][0]["markList"] == [[7, 13]], "the index service finds the topic by a part in the middle of its name, with where it matched")

        step("a link at the public door")
        link = data("linkCreate", vaultId=vault_id, noteId=note["nodeId"], expire={"durationSec": 600})["link"]
        service_id, token = link["key"].split(".")
        status, _headers, payload = http_call("POST", f"{ctx['api']}/public/api/call", body={"serviceId": service_id, "api": "linkCall", "params": {"token": token, "api": "nodeGet", "params": {"isTextIncluded": True}}})
        check(status == 200 and payload["code"] == 0 and payload["data"]["text"] == "four of them", "whoever holds the link reads the note over https without an account")
        status, _headers, payload = http_call("POST", f"{ctx['api']}/public/api/call", body={"serviceId": service_id, "api": "spaceGet", "params": {}})
        check(payload["code"] != 0, "an api of the page is not answered at the public door")

        step("the space removed")
        page.data("POST", "/instance/delete", {"serviceId": instance["serviceId"]})
        gen = config_gen_load().get(CONFIG_KEY) or {}
        left = aws_client_make(config, "dynamodb").query(TableName=gen["table_data"], KeyConditionExpression="pk = :pk", ExpressionAttributeValues={":pk": {"S": f"s#{instance['serviceId']}"}}, Limit=5)["Items"]
        check(left == [], "nothing of the space is left")
    finally:
        account_remove(ctx, user, data_remove)
    check(True, "the account is removed")
    print(f"\nall passed ({check_count()} checks)")
    return 0


def orphan(is_removed):
    """the vaults the table lists (sys#vault) whose space names them no more."""
    config = config_load()
    gen = config_gen_load().get(CONFIG_KEY) or {}
    if not gen.get("provider_function_arn"):
        raise SystemExit("config_gen.yaml has no provider function: run ensure_architect.py first")
    lambda_client = aws_client_make(config, "lambda")
    dynamodb = aws_client_make(config, "dynamodb")

    def manage(op, **more):
        answer = lambda_client.invoke(FunctionName=gen["provider_function"], InvocationType="RequestResponse", Payload=json.dumps(dict({"kind": "web-note", "op": op}, **more)).encode("utf-8"))
        return json.loads(answer["Payload"].read().decode("utf-8"))

    listed = manage("vaultList")
    if listed.get("code") != 0:
        raise SystemExit(f"the function did not list its vaults: {listed}")
    orphan_list = []
    for one in listed["data"]["vaultList"]:
        row = dynamodb.get_item(TableName=gen["table_data"], Key={"pk": {"S": f"s#{one['serviceId']}"}, "sk": {"S": f"vault#{one['vaultId']}"}}, ConsistentRead=True).get("Item")
        if row is None:
            orphan_list.append(one)
    print(f"{len(listed['data']['vaultList'])} vault(s) listed, {len(orphan_list)} of them named by no space")
    for one in orphan_list:
        print(f"  the vault {one['vaultId']} (of the space {one['serviceId']})")
    if not orphan_list or not is_removed:
        return 0
    delete_confirm(f"The rows of {len(orphan_list)} vault(s) no space names will be deleted from {gen['table_data']}, and their objects from {gen['bucket_content']}.")
    s3 = aws_client_make(config, "s3")
    for one in orphan_list:
        vault_id = one["vaultId"]
        count = 0
        # every partition of the vault begins with v#{vaultId}: its clock, its events, its nodes
        params = {"TableName": gen["table_data"], "FilterExpression": "begins_with(pk, :pk)", "ExpressionAttributeValues": {":pk": {"S": f"v#{vault_id}"}}, "ProjectionExpression": "pk, sk"}
        while True:
            page = dynamodb.scan(**params)
            for item in page.get("Items") or []:
                if item["pk"]["S"] == f"v#{vault_id}" or item["pk"]["S"].startswith(f"v#{vault_id}#"):
                    dynamodb.delete_item(TableName=gen["table_data"], Key={"pk": item["pk"], "sk": item["sk"]})
                    count += 1
            if not page.get("LastEvaluatedKey"):
                break
            params["ExclusiveStartKey"] = page["LastEvaluatedKey"]
        dynamodb.delete_item(TableName=gen["table_data"], Key={"pk": {"S": "sys#vault"}, "sk": {"S": vault_id}})
        for prefix in (f"note/{vault_id}/", f"asset/{vault_id}/"):
            while True:
                listed_objects = s3.list_objects_v2(Bucket=gen["bucket_content"], Prefix=prefix)
                key_list = [{"Key": item["Key"]} for item in listed_objects.get("Contents") or []]
                if not key_list:
                    break
                s3.delete_objects(Bucket=gen["bucket_content"], Delete={"Objects": key_list, "Quiet": True})
        print(f"  the vault {vault_id}: {count} rows removed, its objects removed")
    return 0


def main():
    parser = argparse.ArgumentParser(description="check the deployed backend of web-note")
    parser.add_argument("item", nargs="?", default="direct", choices=["direct", "flow", "orphan"])
    parser.add_argument("--keep", action="store_true", help="leave the space of the check")
    parser.add_argument("--remove", action="store_true", help="orphan: remove what is found")
    parser.add_argument("--index-role", default=ROLE_INDEX_DEFAULT, help=f"flow: the role the index service asks of an account ({ROLE_INDEX_DEFAULT}); '' for none")
    args = parser.parse_args()
    if args.item == "flow":
        return flow(args)
    if args.item == "orphan":
        return orphan(args.remove)
    return direct(args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except TestFail as error:
        print(f"\nFAILED after {check_count()} checks: {error}")
        sys.exit(1)
