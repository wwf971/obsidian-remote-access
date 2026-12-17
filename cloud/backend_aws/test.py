# the test of the provider of web-note on this machine, without aws.
#
#   ../../.venv/bin/python test.py    the default: every item (the conda python of the deployment scripts does too)
#   python3 test.py protocol   ranks as a page computes them, the keys, how the text of a note names nodes
#   python3 test.py cloud      the table and the bucket in memory (conditions, ranges, indexes, pages), and
#                              what the adapter of aws would send dynamodb and s3: a whole vault worked
#                              through it against a stand-in client that reads its requests
#   python3 test.py script     the script (backend/note_service.py) behind the frame of a provider: what is
#                              declared; a space, a vault and what every vault has; topics, notes, versions,
#                              a save on an old version; the rules (one container, kinds, no loop, one edge
#                              for a triple, what is built in); order by rank and by time; binds; edges and
#                              relationships; the tree, the graph, paths; events and pointers; assets
#   python3 test.py history    a recorded history read back as it was at every event (as-of)
#   python3 test.py race       two writers racing on the clock of a vault: no number twice, none missing
#   python3 test.py trash      the trash: a note with its assets, restore, collect, purge; a note with more
#                              assets than one transaction holds; a text naming more nodes than one holds;
#                              a topic dissolved; the sweep with the clock moved forward
#   python3 test.py resume     where a restored node goes; what a call out of time leaves unfinished and the
#                              sweep finishes (assets of a removed note, the REFER edges of a long text, the
#                              removal of a vault); limits, health, everything cleared
#   python3 test.py link       public links of a note: reading, editing, another note, revoked, ended
#   python3 test.py registry   the registry of components: published, picked, latest, withdrawn, refused
#   python3 test.py subsystem  the script registered at the backend service subsystem of this machine
#                              (@aws_oa/_doc_page_service in memory) with the index service beside it:
#                              one space per account, another account reaches nothing, a call as anybody,
#                              search by a part of a name, the index away, vaultRemove as a job
#   python3 test.py --clean    nothing to clean: no item makes anything on aws
#
# the deployed backend is checked by check_deploy.py.

import argparse
import copy
import hashlib
import json
import sys
import tempfile
import time
from decimal import Decimal
from pathlib import Path

DIR_SELF = Path(__file__).resolve().parent
sys.path.insert(0, str(DIR_SELF))
from aws_oa_dir import DIR_AWS_OA  # noqa: E402  the repository of the deployment, on the path of python

from aws_utils import TestFail, check, check_count, step  # noqa: E402
from config_gen import config_load  # noqa: E402
from note_store_local import manage_local, package_publish_local, path_local_add, provider_local_make, template_local_build  # noqa: E402

USER_ID = "local0000000user"
USER_ID_OTHER = "local0000other00"
SERVICE_ID = "space0000001"
SERVICE_ID_OTHER = "space0000002"
ROLE_PRODUCT = "product-web-note"
URL_BASE = "http://bucket.invalid/__object"
TIME_START_MS = 1797465600000   # 2026-12-17
DAY_MS = 86400000
API_NAME_LIST = sorted([
    "spaceGet", "vaultCreate", "vaultGet", "vaultSet", "vaultRemove",
    "nodeGet", "nodeListGet", "childList", "edgeList", "pathGet", "treeGet", "graphGet", "nodeSearch", "recentList", "versionList", "eventList", "asOfGet",
    "topicCreate", "noteCreate", "noteSave", "nodeSet", "nodeMove", "nodeRemove", "nodeRestore", "nodePurge", "trashList",
    "relCreate", "edgePut", "edgeSet", "edgeEnd", "assetCreate", "assetCommit", "assetUrlGet", "assetCollect",
    "registryList", "registryPackageList", "vaultCompGet", "indexSync",
    "linkList", "linkCreate", "linkSet", "linkRevoke", "linkRemove", "linkCall",
])


class Clock:
    """the clock of the provider: a fixed start, moved on by a test (a tick a call, so no two moments are one)."""

    def __init__(self):
        self.time_ms = TIME_START_MS

    def get(self):
        self.time_ms += 1
        return self.time_ms

    def move(self, ms):
        self.time_ms += ms


class Case:
    """one instance (a space) as the subsystem hands it to the provider, and the calls on it."""

    def __init__(self, provider, service_id=SERVICE_ID, user_id=USER_ID):
        self.provider = provider
        self.user_id = user_id
        self.service_id = service_id
        self.instance = {
            "serviceId": service_id, "name": "Space", "kind": "app", "isEnabled": True, "config": {},
            "template": {"templateId": "t0", "name": "web-note"}, "owner": {"userId": user_id, "userName": "ada"},
            "dependencyList": [], "timeCreated": TIME_START_MS,
        }

    def caller(self, kind="page"):
        user = {"userId": self.user_id, "userName": "ada", "roleList": [ROLE_PRODUCT]} if kind == "page" else None
        return {"kind": kind, "user": user, "serviceId": "", "clientInstanceId": "page0000instance", "chain": []}

    def event(self, op, **more):
        answer = self.provider.handle(dict({"kind": "service", "op": op, "instance": self.instance, "caller": self.caller(), "timeZone": "+09"}, **more))
        if set(answer) - {"code", "message", "data"}:
            raise TestFail(f"an answer has another key than code, message, data: {sorted(answer)}")
        return answer

    def hook(self, hook):
        return self.event("hook", hook=hook)

    def call(self, api, params=None, caller_kind="page"):
        return self.event("api", api=api, params=params or {}, caller=self.caller(caller_kind))

    def data(self, api, params=None, caller_kind="page"):
        answer = self.call(api, params, caller_kind)
        if answer["code"] != 0:
            raise TestFail(f"{api} answered {answer['code']}: {answer.get('message')} {answer.get('data') or ''}")
        return answer["data"]

    def link_call(self, token, api, params=None):
        return self.call("linkCall", {"token": token, "api": api, "params": params or {}}, "public")

    def link_data(self, token, api, params=None):
        return self.data("linkCall", {"token": token, "api": api, "params": params or {}}, "public")


def refused(answer, code, reason=None):
    return answer["code"] == code and (reason is None or (answer.get("data") or {}).get("reason") == reason)


class Bench:
    """a provider on a table and a bucket in memory, a space, and a vault of it."""

    def __init__(self, config_patch=None, is_vault_made=True):
        self.clock = Clock()
        self.provider, self.resource = provider_local_make(config_load(), config_patch, bucket_url_base=URL_BASE, time_ms_get=self.clock.get)
        self.table, self.bucket = self.resource["table"], self.resource["bucket"]
        self.space = Case(self.provider)
        answer = self.space.hook("onCreate")
        if answer["code"] != 0:
            raise TestFail(f"the space was not made: {answer}")
        self.vault = None
        self.vault_id = ""
        if is_vault_made:
            self.vault = self.space.data("vaultCreate", {"name": "Notes"})["vault"]
            self.vault_id = self.vault["vaultId"]

    def api(self, api_name, **params):
        return self.space.data(api_name, dict({"vaultId": self.vault_id}, **params))

    def ask(self, api_name, **params):
        return self.space.call(api_name, dict({"vaultId": self.vault_id}, **params))

    def topic(self, name, container_id=None, **more):
        return self.api("topicCreate", name=name, containerId=container_id, **more)["node"]["nodeId"]

    def note(self, name, topic_id=None, text="", **more):
        return self.api("noteCreate", name=name, topicId=topic_id, text=text, **more)["node"]["nodeId"]

    def asset(self, note_id, name="picture.png", data=b"\x89PNG-bytes", mime="image/png"):
        """an asset uploaded as a page does it: announced, its bytes PUT to the address, confirmed."""
        made = self.api("assetCreate", noteId=note_id, name=name, mime=mime, size=len(data))
        key = made["node"]["content"]["objectKey"]
        if self.bucket.put_signed(key, data, made["upload"]["headerByName"]["Content-Type"]) != 200:
            raise TestFail("the bucket refused an upload to the address assetCreate answered")
        return self.api("assetCommit", assetId=made["node"]["nodeId"], hash=hashlib.sha256(data).hexdigest())["node"]["nodeId"]

    def head(self, node_id):
        import note_protocol as protocol

        return self.table.get(protocol.pk_node(self.vault_id, node_id), protocol.SK_HEAD)

    def child_name_list(self, node_id, **more):
        return [item["node"]["name"] for item in self.api("childList", nodeId=node_id, **more)["itemList"]]

    def event_all(self):
        return self.api("eventList", seqAfter=0, limit=500)["eventList"]

    def seq(self):
        return self.api("vaultGet")["seq"]


# ----------------------------------------------------------------- protocol


def test_protocol():
    path_local_add(config_load())
    import note_protocol as protocol
    from note_rank import RankError, rank_between, rank_is_valid, rank_list_between

    step("the indexes, as dynamodb takes them")
    check(len(protocol.GSI_INCLUDE_LIST) <= protocol.GSI_INCLUDE_COUNT_MAX and len(set(protocol.GSI_INCLUDE_LIST)) == len(protocol.GSI_INCLUDE_LIST),
          f"an index answers at most {protocol.GSI_INCLUDE_COUNT_MAX} attributes beside its keys, each once ({len(protocol.GSI_INCLUDE_LIST)})")
    check(len(protocol.GSI_INCLUDE_LIST) * len(protocol.INDEX_LIST) <= protocol.GSI_INCLUDE_TABLE_COUNT_MAX,
          f"the indexes of the table answer at most {protocol.GSI_INCLUDE_TABLE_COUNT_MAX} attributes in all")

    step("ranks, as a page computes them")
    # the answers of @react-comp-misc/mui/rank.js (rankBetween, rankListBetween) for the same questions
    expected = [["", "", "i"], ["i", "", "r"], ["", "i", "9"], ["c", "d", "ci"], ["c", "ci", "c9"], ["zz", "", "zzi"], ["", "1", "0i"], ["a", "a1", "a0i"], ["hz", "i", "hzi"], ["i", "r", "n"], ["r", "", "w"], ["z", "", "zi"], ["", "01", "00i"]]
    check(all(rank_between(before, after) == rank for before, after, rank in expected), "a rank between two is the one the page's rank module answers")
    check(rank_list_between("", "", 3) == ["9", "i", "r"] and rank_list_between("c", "d", 4) == ["c7", "ce", "cl", "cs"] and rank_list_between("i", "", 40)[:5] == ["if", "iu", "j9", "jo", "k3"], "several ranks between two are spread as the page spreads them")
    walk = [[0, "i"], [0, "9"], [1, "e"], [3, "r"], [3, "n"], [3, "l"], [6, "w"], [7, "y"], [0, "5"], [9, "z"], [2, "c"], [2, "b"], [12, "zi"], [0, "3"], [5, "d"], [0, "2"], [1, "2i"], [12, "p"], [17, "z9"], [16, "yi"], [15, "x"], [1, "29"], [14, "q"], [11, "k"]]
    held = []
    for at, rank in walk:
        made = rank_between(held[at - 1] if at > 0 else "", held[at] if at < len(held) else "")
        held.insert(at, made)
        if made != rank:
            raise TestFail(f"a rank inserted at {at} is {made}, the page answers {rank}")
    check(held == sorted(held) and all(rank_is_valid(rank) for rank in held), "ranks inserted anywhere keep one order, each a rank")
    check(not rank_is_valid("c0") and not rank_is_valid("") and not rank_is_valid("C") and rank_is_valid("0i"), "a rank never ends with 0, is not empty, holds digits and small letters")
    try:
        rank_between("d", "c")
        check(False, "a range backwards is refused")
    except RankError:
        check(True, "a range backwards is refused")

    step("keys")
    check(protocol.seq_text(41) == "000000000041" and protocol.version_text(3) == "00000003" and protocol.time_text_key(TIME_START_MS) == "001797465600000", "numbers in keys are written with leading zeros")
    check(protocol.sk_edge("CONTAIN", "abc") == "e#CONTAIN#abc" and protocol.sk_ended(41, "CONTAIN", "abc") == "x#000000000041#CONTAIN#abc" and protocol.sk_pointer(7) == "h#000000000007", "an edge, an ended edge and a pointer are in the partition of their node")
    check(protocol.pk_node("v1", "n1") == "v#v1#n#n1" and protocol.pk_event("v1") == "v#v1#ev" and protocol.gsi_out_pk("v1", "n1", "CONTAIN") == "v#v1#out#n1#CONTAIN" and protocol.gsi_in_pk("v1", "n1") == "v#v1#in#n1", "partitions and index partitions are named by the vault")
    check(protocol.name_key("École") == protocol.name_key("ÉCOLE") == "école", "the key of a name is its NFC form in lowercase")
    check(protocol.name_clean("  a\n b  ") == "a b", "a name is kept on one line, trimmed")

    step("how the text of a note names nodes")
    text = "see [Maxwell](note:w7q3k1x9d2a) and ![curl](asset:w7q3k2b6c5n), again note:w7q3k1x9d2a.\n<Video src=\"asset:w7q3k2f0h1j\" /> [t](topic:w7q3k0p4m8z) footnote:xxxxxxx keynote:w7q3k1x9d2a note:ab"
    found = protocol.refer_scan(text)
    check(found == {"w7q3k1x9d2a": {"kind": "note", "count": 2}, "w7q3k2b6c5n": {"kind": "asset", "count": 1}, "w7q3k2f0h1j": {"kind": "asset", "count": 1}, "w7q3k0p4m8z": {"kind": "topic", "count": 1}}, "note:, topic: and asset: followed by an id are read wherever they stand, counted; a word ending in note is not one")
    check(list(found) == ["w7q3k1x9d2a", "w7q3k2b6c5n", "w7q3k2f0h1j", "w7q3k0p4m8z"], "in the order they are first named")
    row = protocol.edge_index_set({"src": "a", "rel": "CONTAIN", "dst": "b", "data": {"rank": "i", "timeMs": 5}}, "v1")
    check(row["gsi1pk"] == "v#v1#in#b" and row["gsi1sk"] == "CONTAIN#a" and row["gsi2sk"] == "i#b" and row["gsi3sk"] == "000000000000005#b", "an edge is in three indexes: who points at its target, its rank, its moment")
    head = {"vaultId": "v1", "nodeId": "n1", "kind": "note", "nameKey": "a", "state": "live", "timeChangedMs": 5}
    check("gsi2pk" in protocol.head_index_set(dict(head)) and "gsi2pk" not in protocol.head_index_set(dict(head, state="trashed", gsi2pk="x", gsi2sk="y")), "a head is in the lists by kind only while it is live")


# -------------------------------------------------------------------- cloud


class DynamoStandIn:
    """a stand-in for the client of a boto3 dynamodb resource: it READS the requests
    note_cloud_aws.py builds (key conditions, conditions, update expressions, names and
    values) and answers them from a table in memory, so the adapter of aws is worked
    without aws. it knows exactly what the adapter sends, and raises for anything else."""

    class Cancelled(Exception):
        def __init__(self, reason_list):
            super().__init__("cancelled")
            self.response = {"Error": {"Code": "TransactionCanceledException"}, "CancellationReasons": reason_list}

    def __init__(self):
        self.item_by_key = {}
        self.request_list = []

    def _item_check(self, item):
        def walk(value):
            if isinstance(value, float):
                raise TestFail("a float reached dynamodb: it takes decimal numbers")
            if isinstance(value, dict):
                for one in value.values():
                    walk(one)
            elif isinstance(value, list):
                for one in value:
                    walk(one)
        walk(item)
        for name in ("pk", "sk", "gsi1pk", "gsi1sk", "gsi2pk", "gsi2sk", "gsi3pk", "gsi3sk"):
            if name in item and (not isinstance(item[name], str) or not item[name]):
                raise TestFail(f"the key attribute {name} is empty")

    def _cond_holds(self, item, spec):
        expression = spec.get("ConditionExpression")
        if not expression:
            return True
        name_dict, value_dict = spec.get("ExpressionAttributeNames") or {}, spec.get("ExpressionAttributeValues") or {}
        for part in expression.split(" AND "):
            if part.startswith("attribute_not_exists("):
                if item is not None and name_dict[part[len("attribute_not_exists("):-1]] in item:
                    return False
            elif part.startswith("attribute_exists("):
                if item is None or name_dict[part[len("attribute_exists("):-1]] not in item:
                    return False
            else:
                name, _eq, value = part.partition(" = ")
                if item is None or item.get(name_dict[name]) != value_dict[value]:
                    return False
        return True

    def get_item(self, TableName, Key, ConsistentRead=False):
        if not ConsistentRead:
            raise TestFail("a read of the table is consistent")
        item = self.item_by_key.get((Key["pk"], Key["sk"]))
        return {"Item": copy.deepcopy(item)} if item is not None else {}

    def batch_get_item(self, RequestItems):
        (table_name, spec), = RequestItems.items()
        if len(spec["Keys"]) > 100:
            raise TestFail("a batch reads 100 rows at most")
        return {"Responses": {table_name: [copy.deepcopy(self.item_by_key[(key["pk"], key["sk"])]) for key in spec["Keys"] if (key["pk"], key["sk"]) in self.item_by_key]}}

    def put_item(self, TableName, Item):
        self._item_check(Item)
        self.item_by_key[(Item["pk"], Item["sk"])] = copy.deepcopy(Item)

    def delete_item(self, TableName, Key):
        self.item_by_key.pop((Key["pk"], Key["sk"]), None)

    def batch_write_item(self, RequestItems):
        (_table_name, request_list), = RequestItems.items()
        if len(request_list) > 25:
            raise TestFail("a batch writes 25 rows at most")
        for request in request_list:
            if "PutRequest" in request:
                self.put_item("", request["PutRequest"]["Item"])
            else:
                self.delete_item("", request["DeleteRequest"]["Key"])
        return {}

    def query(self, **params):
        self.request_list.append(params)
        name_dict, value_dict = params["ExpressionAttributeNames"], params["ExpressionAttributeValues"]
        part_list = params["KeyConditionExpression"].split(" AND ", 1)
        if part_list[0] != "#pk = :pk":
            raise TestFail(f"a key condition starts with the partition: {params['KeyConditionExpression']}")
        key_pk = name_dict["#pk"]
        key_sk = name_dict.get("#sk") or ("sk" if key_pk == "pk" else f"{key_pk[:-2]}sk")
        if ("IndexName" in params) != (key_pk != "pk") or (key_pk == "pk" and not params.get("ConsistentRead")):
            raise TestFail("a query of the table is consistent, a query of an index names it")
        found = [item for item in self.item_by_key.values() if item.get(key_pk) == value_dict[":pk"] and isinstance(item.get(key_sk), str)]
        if len(part_list) > 1:
            part = part_list[1]
            if part == "begins_with(#sk, :sk)":
                found = [item for item in found if item[key_sk].startswith(value_dict[":sk"])]
            elif part == "#sk > :sk":
                found = [item for item in found if item[key_sk] > value_dict[":sk"]]
            elif part == "#sk < :sk":
                found = [item for item in found if item[key_sk] < value_dict[":sk"]]
            elif part == "#sk BETWEEN :low AND :high":
                found = [item for item in found if value_dict[":low"] <= item[key_sk] <= value_dict[":high"]]
            else:
                raise TestFail(f"a condition on the sort key the stand-in does not know: {part}")
        is_forward = params.get("ScanIndexForward", True)
        order = lambda item: (item[key_sk], item["pk"], item["sk"])  # noqa: E731
        found.sort(key=order, reverse=not is_forward)
        start = params.get("ExclusiveStartKey")
        if start:
            last = (start[key_sk], start["pk"], start["sk"])
            found = [item for item in found if (order(item) > last if is_forward else order(item) < last)]
        answer = {}
        if params.get("Limit") and len(found) > params["Limit"]:
            found = found[:params["Limit"]]
            answer["LastEvaluatedKey"] = {name: found[-1][name] for name in {"pk", "sk", key_pk, key_sk}}
        if key_pk != "pk":
            import note_protocol as protocol

            found = [{key: value for key, value in item.items() if key in ("pk", "sk", key_pk, key_sk) or key in protocol.GSI_INCLUDE_LIST} for item in found]
        answer["Items"] = copy.deepcopy(found)
        return answer

    def scan(self, **params):
        return {"Items": [{"pk": pk, "sk": sk} for pk, sk in sorted(self.item_by_key)]}

    def transact_write_items(self, TransactItems):
        self.request_list.append({"TransactItems": TransactItems})
        if len(TransactItems) > 100:
            raise TestFail("a transaction holds 100 actions at most")
        plan = []
        for one in TransactItems:
            (verb, spec), = one.items()
            key = (spec["Item"]["pk"], spec["Item"]["sk"]) if verb == "Put" else (spec["Key"]["pk"], spec["Key"]["sk"])
            plan.append((verb, spec, key))
        if len({key for _verb, _spec, key in plan}) != len(plan):
            raise TestFail("a transaction names a row once")
        reason_list = [{"Code": "None"} if self._cond_holds(self.item_by_key.get(key), spec) else {"Code": "ConditionalCheckFailed"} for _verb, spec, key in plan]
        if any(reason["Code"] != "None" for reason in reason_list):
            raise self.Cancelled(reason_list)
        for verb, spec, key in plan:
            if verb == "Put":
                self.put_item("", spec["Item"])
            elif verb == "Delete":
                self.item_by_key.pop(key, None)
            elif verb == "Update":
                item = self.item_by_key.setdefault(key, {"pk": key[0], "sk": key[1]})
                name_dict, value_dict = spec.get("ExpressionAttributeNames") or {}, spec.get("ExpressionAttributeValues") or {}
                expression = spec["UpdateExpression"]
                set_text, _sep, remove_text = expression.partition(" REMOVE ") if expression.startswith("SET ") else ("", "", expression[len("REMOVE "):])
                for part in (set_text[len("SET "):].split(", ") if set_text else []):
                    name, _eq, value = part.partition(" = ")
                    item[name_dict[name]] = copy.deepcopy(value_dict[value])
                for name in (remove_text.split(", ") if remove_text else []):
                    item.pop(name_dict[name], None)
            elif verb != "ConditionCheck":
                raise TestFail(f"a verb of a transaction the stand-in does not know: {verb}")
        return {}


class S3StandIn:
    def __init__(self):
        self.asked_list = []

    def generate_presigned_url(self, method, Params, ExpiresIn):
        self.asked_list.append((method, Params, ExpiresIn))
        return f"https://s3.invalid/{Params['Bucket']}/{Params['Key']}?signed"


def vault_walk(bench):
    """a small life of a vault: what both tables must answer alike."""
    physics = bench.topic("Physics")
    optics = bench.topic("Optics", physics)
    note = bench.note("Maxwell", physics, f"see [Optics](topic:{optics})", meta={"status": "draft"})
    for index in range(7):
        bench.note(f"Entry {index}", optics)
    bench.api("noteSave", isNewVersion=True, noteId=note, versionBase=1, text="rewritten", name="Maxwell's equations")
    bench.api("nodeMove", nodeId=note, containerId=optics)
    removed = bench.note("Scratch", physics)
    bench.api("nodeRemove", nodeId=removed)
    page = bench.api("childList", nodeId=optics, limit=3)
    page_next = bench.api("childList", nodeId=optics, limit=3, cursor=page["cursor"])
    return {
        "children": bench.child_name_list(optics), "page": [item["node"]["name"] for item in page["itemList"] + page_next["itemList"]],
        "byTime": bench.child_name_list(optics, order={"by": "time", "isDescending": True})[:3],
        "tree": [(one["node"]["name"], [child["node"]["name"] for child in one["childList"] or []]) for one in bench.api("treeGet", depth=2)["childList"]],
        "events": [event["type"] for event in bench.event_all()], "trash": [item["node"]["name"] for item in bench.api("trashList")["itemList"]],
        "versions": [one["version"] for one in bench.api("versionList", nodeId=note)["versionList"]],
        "asOf": [item["node"]["name"] for item in bench.api("asOfGet", nodeId=physics, seq=bench.seq() - 4)["outList"]],
        "search": [hit["node"]["name"] for hit in bench.api("nodeSearch", query="ent")["hitList"]],
    }


def test_cloud():
    path_local_add(config_load())
    import note_cloud as cloud
    import note_cloud_aws as cloud_aws

    step("the table in memory")
    table = cloud.TableMemory()
    table.batch_put([{"pk": "p", "sk": f"a#{index:02d}", "n": index, "gsi1pk": "g", "gsi1sk": f"{9 - index}", "nodeId": f"n{index}", "secret": "s"} for index in range(10)])
    check([row["n"] for row in table.query_all("p", sk_prefix="a#0")] == list(range(10)) and [row["n"] for row in table.query_all("p", sk_gt="a#07")] == [8, 9], "rows of a partition by the beginning of their key, or after a key")
    check([row["n"] for row in table.query_all("p", sk_between=("a#03", "a#05"))] == [3, 4, 5] and [row["n"] for row in table.query_all("p", sk_lt="a#02", is_reverse=True)] == [1, 0], "between two keys (both included), before a key, backwards")
    page, cursor = table.query("p", limit=4)
    page_next, cursor_next = table.query("p", limit=4, cursor=cursor)
    page_last, cursor_last = table.query("p", limit=4, cursor=cursor_next)
    check([row["n"] for row in page + page_next + page_last] == list(range(10)) and cursor_last is None, "a page at a time, the cursor of one leading to the next, none after the last")
    by_index = table.query_all("g", index="gsi1")
    check([row["nodeId"] for row in by_index] == [f"n{9 - index}" for index in range(10)] and "n" not in by_index[0] and "secret" not in by_index[0], "an index orders by its own key and answers the included attributes alone")
    try:
        table.query("p", sk_prefix="a", sk_gt="b")
        check(False, "two conditions on the sort key are refused")
    except ValueError:
        check(True, "two conditions on the sort key are refused")

    step("a transaction: all of it, or none")
    try:
        table.transact([{"op": "put", "row": {"pk": "t", "sk": "1", "v": 1}}, {"op": "put", "row": {"pk": "p", "sk": "a#00"}, "cond": [("absent",)]}, {"op": "update", "pk": "p", "sk": "a#01", "set": {"n": 99}, "cond": [("eq", "n", 5)]}])
        check(False, "a transaction with a condition that does not hold is refused")
    except cloud.TableConflict as conflict:
        check(conflict.index_list == [1, 2] and table.get("t", "1") is None, "a transaction with conditions that do not hold is refused whole, saying which")
    table.transact([{"op": "put", "row": {"pk": "t", "sk": "1", "v": 1}, "cond": [("absent",)]}, {"op": "update", "pk": "p", "sk": "a#01", "set": {"n": 99}, "remove": ["secret"], "cond": [("exists",), ("eq", "n", 1)]}, {"op": "delete", "pk": "p", "sk": "a#02"}, {"op": "check", "pk": "p", "sk": "a#03", "cond": [("exists",)]}])
    check(table.get("t", "1")["v"] == 1 and table.get("p", "a#01")["n"] == 99 and "secret" not in table.get("p", "a#01") and table.get("p", "a#02") is None, "put, update, delete and check apply together")
    for bad, why in (([{"op": "put", "row": {"pk": "t", "sk": "2"}}, {"op": "delete", "pk": "t", "sk": "2"}], "a row twice"), ([{"op": "put", "row": {"pk": "t", "sk": str(index)}} for index in range(101)], "more than 100 actions"), ([{"op": "put", "row": {"pk": "t", "sk": "3", "gsi1pk": ""}}], "an empty key attribute")):
        try:
            table.transact(bad)
            check(False, f"{why} is refused as dynamodb refuses it")
        except ValueError:
            check(True, f"{why} is refused as dynamodb refuses it")

    step("what the adapter of aws sends")
    check(cloud_aws.query_params_build("T", "p", sk_prefix="e#", limit=5) == {"TableName": "T", "KeyConditionExpression": "#pk = :pk AND begins_with(#sk, :sk)", "ExpressionAttributeNames": {"#pk": "pk", "#sk": "sk"}, "ExpressionAttributeValues": {":pk": "p", ":sk": "e#"}, "ScanIndexForward": True, "ConsistentRead": True, "Limit": 5}, "a query of the table: consistent, its key condition by names")
    built = cloud_aws.query_params_build("T", "g", sk_between=("a", "b"), index="gsi3", is_reverse=True)
    check(built["IndexName"] == "gsi3" and built["KeyConditionExpression"] == "#pk = :pk AND #sk BETWEEN :low AND :high" and built["ExpressionAttributeNames"] == {"#pk": "gsi3pk", "#sk": "gsi3sk"} and built["ScanIndexForward"] is False and "ConsistentRead" not in built, "a query of an index: its own keys, backwards, not consistent")
    item_list = cloud_aws.transact_items_build("T", [
        {"op": "update", "pk": "v#1", "sk": "clock", "set": {"rev": 2, "seq": 5}, "cond": [("exists",), ("eq", "rev", 1)]},
        {"op": "put", "row": {"pk": "a", "sk": "b", "ratio": 0.5}, "cond": [("absent",)]}, {"op": "delete", "pk": "a", "sk": "c"}, {"op": "check", "pk": "a", "sk": "d", "cond": [("exists",)]},
    ])
    check(item_list[0] == {"Update": {"TableName": "T", "Key": {"pk": "v#1", "sk": "clock"}, "UpdateExpression": "SET #s0 = :s0, #s1 = :s1", "ConditionExpression": "attribute_exists(#pk) AND #c0 = :c0", "ExpressionAttributeNames": {"#pk": "pk", "#c0": "rev", "#s0": "rev", "#s1": "seq"}, "ExpressionAttributeValues": {":c0": 1, ":s0": 2, ":s1": 5}}}, "the clock of a vault moves only if it still has the value that was read")
    check(item_list[1]["Put"]["ConditionExpression"] == "attribute_not_exists(#pk)" and item_list[1]["Put"]["Item"]["ratio"] == Decimal("0.5") and set(item_list[2]) == {"Delete"} and item_list[3]["ConditionCheck"]["ConditionExpression"] == "attribute_exists(#pk)", "a row is put only if absent, a float as a decimal number; a delete; a check")
    cancelled = DynamoStandIn.Cancelled([{"Code": "None"}, {"Code": "ConditionalCheckFailed"}, {"Code": "TransactionConflict"}])
    check(cloud_aws.conflict_of(cancelled).index_list == [1] and cloud_aws.conflict_of(ValueError("x")) is None, "a transaction dynamodb cancels is a conflict saying which conditions failed; anything else is raised")
    s3 = S3StandIn()
    bucket = cloud_aws.BucketS3(s3, "B")
    bucket.url_put("asset/v/a/00000001", 900, 1234, "image/png")
    bucket.url_get("asset/v/a/00000001", 3600, "image/png", "café.png")
    check(s3.asked_list[0] == ("put_object", {"Bucket": "B", "Key": "asset/v/a/00000001", "ContentLength": 1234, "ContentType": "image/png"}, 900), "an address to upload fixes the size and the type of its body")
    check(s3.asked_list[1][1]["ResponseContentType"] == "image/png" and "filename*=UTF-8''caf%C3%A9.png" in s3.asked_list[1][1]["ResponseContentDisposition"], "an address to read says the type and the name of the file")

    step("a whole vault through the adapter of aws, against a client that reads its requests")
    memory = vault_walk(Bench())
    bench = Bench(is_vault_made=False)
    client = DynamoStandIn()
    bench.resource["table"] = bench.table = cloud_aws.TableDynamo(client, "T")
    check(bench.space.hook("onCreate")["code"] == 0, "a space is made on it")
    bench.vault = bench.space.data("vaultCreate", {"name": "Notes"})["vault"]
    bench.vault_id = bench.vault["vaultId"]
    check(vault_walk(bench) == memory, "topics, notes, versions, a move, the trash, pages, orders, the tree, events, as-of and search answer as on the table in memory")
    write_list = [request["TransactItems"] for request in client.request_list if "TransactItems" in request]
    check(len(write_list) > 15 and all("Update" in items[0] and items[0]["Update"]["Key"]["sk"] == "clock" for items in write_list[1:]), "every write of the vault is a transaction whose first action is its clock")
    check(any(request.get("IndexName") == "gsi3" for request in client.request_list) and any(request.get("ExclusiveStartKey") for request in client.request_list), "the indexes and the cursors of dynamodb were used")


# ------------------------------------------------------------------- script


def test_script():
    import note_protocol as protocol

    step("what the script declares")
    bench = Bench(is_vault_made=False)
    space = bench.space
    exposed = space.event("expose")["data"]["expose"]
    api_by_name = {one["name"]: one for one in exposed["apiList"]}
    check(sorted(api_by_name) == API_NAME_LIST, "every api of the contract is declared, and no other")
    check(exposed["instance"]["mode"] == "single" and exposed["dependencyList"] == [], "an account holds one space; without a way to other services the script names no index service")
    check(api_by_name["vaultRemove"]["execution"] == "async" and api_by_name["linkCall"]["callerKindList"] == ["public"] and api_by_name["registryList"]["scope"] == "account" and api_by_name["registryPackageList"]["scope"] == "account", "vaultRemove is a job, linkCall is answered to anybody, the registry apis are of the account")
    check(api_by_name["nodeGet"]["linkAccess"] == "read" and api_by_name["noteSave"]["linkAccess"] == "edit" and all(not api_by_name[name].get("linkAccess") or api_by_name[name]["linkAccess"] == "none" for name in ("linkCreate", "linkList", "linkRevoke", "vaultRemove")), "what an account link may ask is said: reading read, changing edit, the links themselves nothing")

    step("a space, a vault and what every vault has")
    check(space.data("spaceGet")["vaultList"] == [] and space.data("spaceGet")["describe"]["link"]["permissionList"][1]["id"] == "edit", "a space starts with no vault, and says what a link may give")
    vault = space.data("vaultCreate", {"name": "  My   notes ", "says": "everything"})["vault"]
    bench.vault, bench.vault_id = vault, vault["vaultId"]
    builtin = vault["builtin"]
    check(vault["name"] == "My notes" and vault["node"]["kind"] == "vault" and vault["node"]["nodeId"] == vault["vaultId"] and vault["node"]["content"]["setting"] == {"trash": {"retainDay": 30}, "index": {"isOn": True}, "compPickList": []}, "a vault is its own root node, with its settings")
    check(bench.child_name_list(vault["vaultId"]) == ["Default", "Trash"] and bench.head(builtin["defaultTopicId"])["role"] == "default" and bench.head(builtin["assetTrashNoteId"])["containerId"] == builtin["trashTopicId"], "it has the topic Default, the topic Trash, and in it the note Asset trash")
    got = bench.api("vaultGet")
    check([one["nodeId"] for one in got["relList"]] == ["CONTAIN", "COLLECT", "REFER"] and got["relList"][0]["content"]["isBuiltin"] and got["seq"] == 4, "the three built-in relationships are there; four events made it")
    event_list = bench.event_all()
    check([event["type"] for event in event_list] == ["vaultCreate", "nodeCreate", "nodeCreate", "nodeCreate"] and [event["seq"] for event in event_list] == [1, 2, 3, 4], "its events count up from 1 without a gap")
    check(event_list[1]["node"] == {"id": builtin["defaultTopicId"], "kind": "topic", "version": 1, "name": "Default"} and event_list[1]["container"]["kind"] == "vault" and event_list[1]["actor"] == {"userId": USER_ID, "clientInstanceId": "page0000instance"} and event_list[1]["zoneMin"] == 540, "an event names its nodes with kind, version and name, and says who and when")
    check(refused(space.call("vaultCreate", {"name": ""}), -1) and refused(space.call("vaultGet", {"vaultId": "nosuchvault"}), -3), "a vault needs a name; a vault that is not there is not found")

    step("topics and notes")
    physics = bench.topic("Physics", says="everything that moves")
    em = bench.topic("Electromagnetism", physics)
    reading = bench.topic("Reading list")
    made = bench.api("noteCreate", name="Maxwell's equations", topicId=em, text=f"About [the field](topic:{em}).", meta={"status": "draft"})
    maxwell = made["node"]["nodeId"]
    check(made["node"]["version"] == 1 and made["node"]["containerId"] == em and made["node"]["content"]["format"] == "mdx" and made["node"]["content"]["brief"].startswith("About") and made["node"]["meta"] == {"status": "draft"}, "a note is made in its topic at version 1, with its metadata and a brief of its text")
    check(made["edge"]["rel"] == "CONTAIN" and made["edge"]["src"] == em and made["edge"]["data"]["rank"] == "i" and made["edge"]["data"]["timeMs"] > TIME_START_MS, "its CONTAIN edge is given a rank and a moment")
    check( (made["edge"]["srcAt"], made["edge"]["relAt"], made["edge"]["dstAt"]) == (1, 1, 1) and (made["edge"]["srcBind"], made["edge"]["dstBind"]) == (0, 0), "the edge writes down the versions of that moment, and follows HEAD at both ends")
    check([edge["dst"] for edge in made["referList"]] == [em] and made["referList"][0]["data"]["count"] == 1, "the text of the note names a topic: a REFER edge says so")
    loose = bench.api("noteCreate", name="Loose thought")["node"]
    check(loose["containerId"] == builtin["defaultTopicId"], "a note with no topic named goes to Default")
    got = bench.api("nodeGet", nodeId=maxwell, isTextIncluded=True)
    check(got["text"] == f"About [the field](topic:{em})." and bench.bucket.object_get(got["node"]["content"]["textKey"])["contentEncoding"] == "gzip", "its text is read back; it lies gzip in the bucket, under the number of its version")
    check(got["node"]["content"]["textKey"] == f"note/{bench.vault_id}/{maxwell}/00000001", "at note/{vault}/{note}/{version}")

    step("versions")
    saved = bench.api("noteSave", isNewVersion=True, noteId=maxwell, versionBase=1, text="Second text.", name="Maxwell's equations")
    check(saved["node"]["version"] == 2 and saved["referList"] == [] and bench.api("nodeGet", nodeId=maxwell, isTextIncluded=True)["text"] == "Second text.", "a save makes the next version; the text no longer names the topic, so the REFER edge ended")
    stale = bench.ask("noteSave", isNewVersion=True, noteId=maxwell, versionBase=1, text="from an old page")
    check(refused(stale, -2, "versionChanged") and stale["data"]["node"]["version"] == 2, "a save made on an old version is refused, with the note as it is now")
    same = bench.api("noteSave", isNewVersion=True, noteId=maxwell, versionBase=2, text="Second text.")
    check(same["node"]["version"] == 2, "a save that changes nothing makes no version")
    bench.api("noteSave", isNewVersion=True, noteId=maxwell, versionBase=2, meta={"status": "done"})
    version_list = bench.api("versionList", nodeId=maxwell)["versionList"]
    check([(one["version"], one["changeList"]) for one in version_list] == [(3, ["meta"]), (2, ["content"]), (1, ["name", "meta", "content"])], "every version says what changed in it, the newest first")
    old = bench.api("nodeGet", nodeId=maxwell, version=1, isTextIncluded=True)
    check(old["text"].startswith("About") and old["node"]["version"] == 1 and old["node"]["meta"] == {"status": "draft"}, "an old version is read as it was: its text, its metadata")
    renamed = bench.api("nodeSet", nodeId=physics, name="Physics!", content={"says": "bodies", "order": {"by": "time", "isDescending": True}})["node"]
    check(renamed["version"] == 2 and renamed["content"]["order"] == {"by": "time", "isDescending": True} and bench.api("edgeList", nodeId=physics)["outList"][0]["edge"]["srcAt"] == 1, "a topic gets a new version without any of its edges being written")
    check(refused(bench.ask("nodeSet", nodeId=maxwell, content={"textKey": "x"}), -1) and refused(bench.ask("nodeSet", nodeId="CONTAIN", name="holds"), -8, "builtin") and refused(bench.ask("nodeSet", nodeId=builtin["trashTopicId"], name="Bin"), -8, "builtin"), "the text of a note is not set here; what is built in is not changed")
    check(refused(bench.ask("nodeSet", nodeId=physics, name="x" * 201), -10) and refused(bench.ask("nodeSet", nodeId=physics, meta={"big": "x" * 20000}), -10) and refused(bench.ask("nodeSet", nodeId=physics, versionBase=1, name="Old"), -2, "versionChanged"), "a name and a metadata object have a size; a change on an old version is refused")
    set_vault = bench.api("vaultSet", name="Notes", setting={"trash": {"retainDay": 7}})["vault"]
    check(set_vault["name"] == "Notes" and set_vault["node"]["version"] == 2 and set_vault["node"]["content"]["setting"]["trash"] == {"retainDay": 7} and space.data("spaceGet")["vaultList"][0]["name"] == "Notes", "the settings of the vault are a version of the vault; its new name is in the list of the space")
    check(refused(bench.ask("vaultSet", setting={"trash": {"retainDay": 0}}), -1) and refused(bench.ask("vaultSet", setting={"compPickList": [{"registryId": "system", "name": "Bad Name"}]}), -1), "a setting that does not read is refused")

    step("a save in place: the version a note is at, changed")
    draft = bench.api("noteCreate", name="Draft of a thought", text="A thought.")["node"]
    draft_id = draft["nodeId"]
    key_first = draft["content"]["textKey"]
    edited = bench.api("noteSave", noteId=draft_id, versionBase=1, editBase=draft["seqEdit"], text="A thought, written out.")["node"]
    check(edited["version"] == 1 and edited["seqEdit"] > draft["seqEdit"] and edited["seq"] == draft["seq"], "saved in place by default: the version stays, the event of its last change moves on")
    check(bench.api("nodeGet", nodeId=draft_id, isTextIncluded=True)["text"] == "A thought, written out." and edited["content"]["textKey"].startswith(f"{key_first}-") and bench.bucket.get(key_first) is None, "its text is the new one, in an object of its own; the text the version held before is gone")
    edit_event = bench.api("eventList", nodeId=draft_id)["eventList"][0]
    check(edit_event["type"] == "nodeEdit" and edit_event["node"]["version"] == 1 and edit_event["changeList"] == ["content"], "an event says the version was changed in place, and what changed")
    stale_edit = bench.ask("noteSave", noteId=draft_id, versionBase=1, editBase=draft["seqEdit"], text="from a page that read it before")
    check(refused(stale_edit, -2, "versionChanged") and stale_edit["data"]["node"]["seqEdit"] == edited["seqEdit"], "a save in place made on what was read before another one is refused, with the note as it is now")
    renamed_note = bench.api("noteSave", noteId=draft_id, versionBase=1, editBase=edited["seqEdit"], name="A thought")["node"]
    draft_version_list = bench.api("versionList", nodeId=draft_id)["versionList"]
    check(renamed_note["version"] == 1 and renamed_note["name"] == "A thought" and len(draft_version_list) == 1 and draft_version_list[0]["editCount"] == 2 and draft_version_list[0]["name"] == "A thought", "the row of the version holds what it holds now, and counts its changes in place")
    check(bench.api("noteSave", noteId=draft_id, versionBase=1, editBase=renamed_note["seqEdit"], name="A thought")["node"]["seqEdit"] == renamed_note["seqEdit"], "a save in place that changes nothing makes no event")
    # a version made by a change of its metadata alone holds the text of the version before it
    shared = bench.api("noteCreate", name="Shared text", text="First text.")["node"]
    meta_only = bench.api("noteSave", isNewVersion=True, noteId=shared["nodeId"], versionBase=1, meta={"status": "draft"})["node"]
    key_of_one = shared["content"]["textKey"]
    in_place = bench.api("noteSave", noteId=shared["nodeId"], versionBase=2, editBase=meta_only["seqEdit"], text="Second text, in place.")["node"]
    check(meta_only["content"]["textKey"] == key_of_one and in_place["version"] == 2 and bench.bucket.get(key_of_one) is not None and bench.api("nodeGet", nodeId=shared["nodeId"], version=1, isTextIncluded=True)["text"] == "First text.", "a text shared with an older version is left to it: version 1 reads as it was")
    next_version = bench.api("noteSave", isNewVersion=True, noteId=shared["nodeId"], versionBase=2, editBase=in_place["seqEdit"], text="Third text.")["node"]
    check(next_version["version"] == 3 and next_version["seqEdit"] == next_version["seq"] and bench.api("nodeGet", nodeId=shared["nodeId"], version=2, isTextIncluded=True)["text"] == "Second text, in place.", "saved as a new version: version 2 keeps the text it was last saved with")
    check(refused(bench.ask("noteSave", noteId=shared["nodeId"], versionBase=3, isNewVersion="yes"), -1), "isNewVersion is true or false")
    for node_id in (draft_id, shared["nodeId"]):
        bench.api("nodeRemove", nodeId=node_id)
        bench.api("nodePurge", nodeId=node_id)

    step("the rules")
    check(refused(bench.ask("nodeMove", nodeId=physics, containerId=em), -8, "loop"), "a topic does not go into what it contains")
    check(refused(bench.ask("nodeMove", nodeId=maxwell, containerId=bench.vault_id), -8, "kind") and refused(bench.ask("nodeMove", nodeId=physics, containerId=maxwell), -8, "kind"), "a vault contains no note, a note no topic")
    check(refused(bench.ask("nodeMove", nodeId=maxwell, containerId=builtin["trashTopicId"]), -8, "notLive") and refused(bench.ask("noteCreate", name="x", topicId=builtin["trashTopicId"]), -8, "notLive"), "nothing is made in, or moved into, the trash")
    check(refused(bench.ask("nodeMove", nodeId=builtin["defaultTopicId"], containerId=physics), -8, "builtin") and refused(bench.ask("nodeRemove", nodeId=builtin["defaultTopicId"]), -8, "builtin") and refused(bench.ask("nodeRemove", nodeId=bench.vault_id), -8, "builtin"), "what every vault has is neither moved nor removed")
    moved = bench.api("nodeMove", nodeId=maxwell, containerId=reading, data={"note": "for the weekend"})
    check(moved["node"]["containerId"] == reading and moved["edge"]["src"] == reading and moved["edge"]["data"]["note"] == "for the weekend" and moved["edge"]["dstAt"] == 3, "a note moved: its CONTAIN edge is stated at the other topic, with the JSON given")
    check(bench.child_name_list(em) == [] and bench.child_name_list(reading) == ["Maxwell's equations"], "it is in one topic, and only there")
    ended = bench.table.query_all(protocol.pk_node(bench.vault_id, em), sk_prefix="x#") + bench.table.query_all(protocol.pk_node(bench.vault_id, maxwell), sk_prefix="x#")
    check([(row["src"], row["rel"], row["dst"]) for row in ended] == [(em, "CONTAIN", maxwell), (maxwell, "REFER", em)] and all(row["seqTo"] > row["seqFrom"] for row in ended), "an edge that ended is kept with its source (the CONTAIN at the topic, the REFER at the note), with the event it ended at")
    last = bench.event_all()[-1]
    check(last["type"] == "edgeMove" and last["dst"]["version"] == 3 and last["from"]["name"] == "Electromagnetism" and last["to"]["id"] == reading and last["rel"]["id"] == "CONTAIN", "one event says the move: the note at its version, from where, to where")

    step("side topics, relationships and the JSON on an edge")
    collected = bench.api("edgePut", srcId=physics, relId="COLLECT", dstId=maxwell, data={"why": "it is physics too"})["edge"]
    check(collected["data"]["why"] == "it is physics too" and "rank" in collected["data"] and bench.child_name_list(physics, relId="COLLECT") == ["Maxwell's equations"], "a topic collects a note that lives elsewhere: its side topic")
    check(refused(bench.ask("edgePut", srcId=physics, relId="COLLECT", dstId=maxwell), -2, "exists"), "one edge for a source, a relationship and a target")
    check(refused(bench.ask("edgePut", srcId=physics, relId="CONTAIN", dstId=maxwell), -8, "relReserved") and refused(bench.ask("edgePut", srcId=maxwell, relId="REFER", dstId=physics), -8, "relReserved") and refused(bench.ask("edgeEnd", srcId=reading, relId="CONTAIN", dstId=maxwell), -8, "relReserved"), "CONTAIN and REFER are not stated or ended by hand")
    check(refused(bench.ask("edgePut", srcId=maxwell, relId="COLLECT", dstId=physics), -8, "kind") and refused(bench.ask("edgePut", srcId=physics, relId="COLLECT", dstId=physics), -8), "a note collects nothing; an edge joins two nodes")
    part_of = bench.api("relCreate", name="is part of", nameInverse="has part", says="a whole and its parts", srcKindList=["topic"], dstKindList=["topic"], color="#3f6f8f")["node"]
    check(part_of["kind"] == "rel" and part_of["containerId"] == bench.vault_id and part_of["content"]["nameInverse"] == "has part" and [one["name"] for one in bench.api("vaultGet")["relList"]][-1] == "is part of", "a relationship a person makes is a node of the vault, with the name of its other direction")
    stated = bench.api("edgePut", srcId=em, relId=part_of["nodeId"], dstId=physics, data={"since": 1865, "rank": "c"})["edge"]
    check(stated["data"] == dict(stated["data"], since=1865, rank="c") and stated["relAt"] == 1 and stated["dstAt"] == 2, "an edge of it carries its JSON, and the versions the three had")
    check(refused(bench.ask("edgePut", srcId=maxwell, relId=part_of["nodeId"], dstId=physics), -8, "kind"), "a relationship joins only the kinds it says")
    bench.api("nodeSet", nodeId=part_of["nodeId"], name="belongs to")
    listed = bench.api("edgeList", nodeId=em)
    check([(item["edge"]["rel"], item["node"]["name"]) for item in listed["outList"]] == [(part_of["nodeId"], "Physics!")] and [(item["edge"]["rel"], item["node"]["name"]) for item in listed["inList"]] == [("CONTAIN", "Physics!")], "the edges of a node: those it states, those pointing at it, each with the node at the other end")
    patched = bench.api("edgeSet", srcId=em, relId=part_of["nodeId"], dstId=physics, data={"since": None, "certain": True}, bind={"dst": 1, "rel": 1})["edge"]
    check("since" not in patched["data"] and patched["data"]["certain"] is True and patched["data"]["rank"] == "c" and (patched["dstBind"], patched["relBind"], patched["srcBind"]) == (1, 1, 0), "the JSON of an edge is patched (null removes a key), an end pinned to a version; its rank stays")
    set_event = bench.event_all()[-1]
    check(set_event["type"] == "edgeSet" and set_event["before"]["data"]["since"] == 1865 and set_event["after"]["bind"] == {"src": 0, "rel": 1, "dst": 1} and set_event["rel"]["name"] == "belongs to", "the change of an edge is an event with what it was and what it is")
    check(refused(bench.ask("edgeSet", srcId=em, relId=part_of["nodeId"], dstId=physics, bind={"dst": 9}), -1) and refused(bench.ask("edgeSet", srcId=em, relId=part_of["nodeId"], dstId=physics, data={"rank": "c0"}), -1) and refused(bench.ask("edgeSet", srcId=em, relId="COLLECT", dstId=physics), -3), "a bind to a version that is not there, a rank that is none, an edge that is not there")
    pinned = bench.api("edgeSet", srcId=reading, relId="CONTAIN", dstId=maxwell, bind={"src": 1})["edge"]
    check(pinned["srcBind"] == 1 and pinned["dstBind"] == 0, "a note is bound to a version of its topic by pinning the source of its CONTAIN edge")
    check(refused(bench.ask("nodeRemove", nodeId=part_of["nodeId"]), -8, "relUsed"), "a relationship that an edge uses is not removed")
    bench.api("edgeEnd", srcId=em, relId=part_of["nodeId"], dstId=physics)
    check(bench.api("edgeList", nodeId=em)["outList"] == [] and bench.head(part_of["nodeId"])["edgeCount"] == 0 and bench.api("nodeRemove", nodeId=part_of["nodeId"])["node"]["state"] == "trashed", "the edge ended; the relationship, used by none, goes to the trash")

    step("order inside a topic: by rank, and by time")
    diary = bench.topic("Diary", order={"by": "time", "isDescending": True})
    for name, time_ms in (("Monday", 1000), ("Wednesday", 3000), ("Tuesday", 2000)):
        bench.api("noteCreate", name=name, topicId=diary, data={"timeMs": time_ms})
    check(bench.child_name_list(diary) == ["Wednesday", "Tuesday", "Monday"] and bench.api("childList", nodeId=diary)["order"] == {"by": "time", "isDescending": True}, "a timeline orders its entries by the moment on each edge, as the topic says")
    check(bench.child_name_list(diary, order="rank") == ["Monday", "Wednesday", "Tuesday"] and bench.child_name_list(diary, order={"by": "time"}) == ["Monday", "Tuesday", "Wednesday"], "asked by rank, they stand as they were made: both were kept all along")
    item_list = bench.api("childList", nodeId=diary, order="rank")["itemList"]
    from note_rank import rank_between

    rank = rank_between("", item_list[0]["edge"]["data"]["rank"])
    bench.api("edgeSet", srcId=diary, relId="CONTAIN", dstId=item_list[2]["node"]["nodeId"], data={"rank": rank})
    check(bench.child_name_list(diary, order="rank") == ["Tuesday", "Monday", "Wednesday"], "an entry dragged to the top: one rank written, nothing else")
    bench.api("edgeSet", srcId=diary, relId="CONTAIN", dstId=item_list[0]["node"]["nodeId"], data={"timeMs": 9000})
    check(bench.child_name_list(diary) == ["Monday", "Wednesday", "Tuesday"], "the moment of an entry set to another: it stands elsewhere on the timeline")
    check(refused(bench.ask("childList", nodeId=diary, order="size"), -1) and refused(bench.ask("childList", nodeId=diary, limit=0), -1) and refused(bench.ask("childList", nodeId=diary, cursor="!!"), -1), "an order, a limit or a cursor that is none is refused")

    step("the tree, paths, the graph, lists")
    tree = bench.api("treeGet", depth=2)
    check([(one["node"]["name"], [child["node"]["name"] for child in one["childList"]]) for one in tree["childList"]] == [("Default", []), ("Physics!", ["Electromagnetism"]), ("Reading list", []), ("Diary", [])], "the tree of topics, in their order, without the trash and without notes")
    check(bench.api("treeGet", depth=1)["childList"][1]["childList"] is None, "a topic at the depth asked says that what it holds was not read")
    check([one["name"] for one in bench.api("pathGet", nodeId=maxwell)["nodeList"]] == ["Notes", "Reading list", "Maxwell's equations"], "the path of a note: from the vault down to it")
    graph = bench.api("graphGet", depth=3, kindList=["vault", "topic", "note"])
    name_set = {node["name"] for node in graph["nodeList"]}
    check({"Notes", "Physics!", "Electromagnetism", "Maxwell's equations", "Diary"} <= name_set and "Trash" not in name_set and any(edge["rel"] == "COLLECT" for edge in graph["edgeList"]) and not graph["isMore"], "the graph around the vault: topics and notes, the edges among them, the trash left out")
    check({node["name"] for node in bench.api("graphGet", centerId=physics, depth=1)["nodeList"]} == {"Physics!", "Electromagnetism", "Notes"} and bench.api("graphGet", depth=3, kindList=["vault", "topic", "note"], limit=3)["isMore"], "around a topic, a step away, topics alone; cut at a number of nodes, it says so")
    check([node["name"] for node in bench.api("recentList", limit=2)["nodeList"]] == ["Tuesday", "Wednesday"] and [node["name"] for node in bench.api("nodeListGet", nodeIdList=[physics, "nosuchnode", maxwell])["nodeList"]] == ["Physics!", "Maxwell's equations"], "the notes changed lately; nodes by their ids, those that are there")
    found = bench.api("nodeSearch", query="ELEC")
    check(found["source"] == "table" and found["reason"] == "indexOff" and [hit["node"]["name"] for hit in found["hitList"]] == ["Electromagnetism"] and found["hitList"][0]["markList"] == [[0, 4]], "with no index service, a name is found by its beginning, whatever its case, and the answer says so")
    check(bench.api("nodeSearch", query="magnet")["hitList"] == [] and refused(bench.ask("nodeSearch", query="  "), -1), "a part in the middle of a name is not found from the table; an empty query is refused")

    step("the history of a node")
    history = bench.api("eventList", nodeId=maxwell)
    check([event["type"] for event in history["eventList"]] == ["edgeSet", "edgePut", "edgeMove", "nodeVersion", "edgeEnd", "nodeVersion", "edgePut", "nodeCreate"] and history["seq"] == bench.seq(), "the events a node took part in, the newest first, whichever end of them it was")
    page = bench.api("eventList", seqAfter=4, limit=3)
    check([event["seq"] for event in page["eventList"]] == [5, 6, 7] and [event["seq"] for event in bench.api("eventList", seqAfter=4, limit=3, cursor=page["cursor"])["eventList"]] == [8, 9, 10], "the events of the vault after a number, in their order, a page at a time")
    check(bench.api("eventList", limit=2)["eventList"][0]["seq"] == bench.seq(), "with no number given, the newest first")
    pointer_list = bench.table.query_all(protocol.pk_node(bench.vault_id, maxwell), sk_prefix="h#")
    check([row["role"] for row in pointer_list] == ["node", "src", "node", "src", "node", "dst", "dst", "dst"] and bench.table.query_all(protocol.pk_node(bench.vault_id, "CONTAIN")) == [], "a pointer in the partition of the node per event, saying which end it was; a built-in relationship has no partition")

    step("assets")
    made = bench.api("assetCreate", noteId=maxwell, name="curl.png", mime="image/png", size=9)
    asset_id = made["node"]["nodeId"]
    check(made["node"]["state"] == "pending" and made["upload"]["url"].endswith(f"/content/asset/{bench.vault_id}/{asset_id}/00000001") and made["upload"]["headerByName"] == {"Content-Type": "image/png"} and bench.head(asset_id) is None, "an asset announced answers where its bytes go; nothing of the vault changed yet")
    seq_before = bench.seq()
    check(refused(bench.ask("assetCommit", assetId=asset_id), -4, "notUploaded") and bench.bucket.put_signed(made["node"]["content"]["objectKey"], b"12345", "image/png") == 403, "confirmed before its bytes are there: not ready; the bucket refuses a body of another size")
    check(bench.bucket.put_signed(made["node"]["content"]["objectKey"], b"123456789", "image/png") == 200, "the bytes are PUT to the address")
    committed = bench.api("assetCommit", assetId=asset_id, width=640, height=480)["node"]
    check(committed["state"] == "live" and committed["containerId"] == maxwell and committed["content"]["width"] == 640 and committed["content"]["mime"] == "image/png" and bench.seq() == seq_before + 1, "confirmed, the asset is made in its note: one event")
    check(bench.api("assetCommit", assetId=asset_id)["node"]["nodeId"] == asset_id and bench.seq() == seq_before + 1, "confirmed twice, it is made once")
    urls = bench.api("assetUrlGet", assetIdList=[asset_id, "nosuchasset"])["urlById"]
    check(urls[asset_id]["url"].endswith(f"/content/asset/{bench.vault_id}/{asset_id}/00000001") and urls[asset_id]["node"]["name"] == "curl.png" and urls["nosuchasset"]["code"] == -3, "an address of its bytes; an asset that is not there says so, alone")
    second = bench.note("Another note", reading, f"![curl](asset:{asset_id}) and ![curl](asset:{asset_id})")
    refer = bench.api("edgeList", nodeId=asset_id)["inList"]
    check(sorted((item["edge"]["rel"], item["node"]["name"]) for item in refer) == [("CONTAIN", "Maxwell's equations"), ("REFER", "Another note")] and [item["edge"]["data"].get("count") for item in refer if item["edge"]["rel"] == "REFER"] == [2], "one note contains the asset; another shows it twice: a REFER edge with its count")
    check(refused(bench.ask("assetCreate", noteId=maxwell, name="x", mime="nonsense", size=5), -1) and refused(bench.ask("assetCreate", noteId=maxwell, name="x", mime="image/png", size=10 ** 12), -10) and refused(bench.ask("assetCreate", noteId=physics, name="x", mime="image/png", size=5), -8, "kind"), "a type that is none, a file too large, a topic as its note: refused")
    check(bench.api("nodeMove", nodeId=asset_id, containerId=second)["node"]["containerId"] == second and refused(bench.ask("nodeMove", nodeId=asset_id, containerId=physics), -8, "kind"), "an asset moves to another note, never into a topic")

    step("everything removed")
    answer = space.data("vaultRemove", {"vaultId": bench.vault_id})
    check(answer["vaultId"] == bench.vault_id and answer["rowRemovedCount"] > 100 and space.data("spaceGet")["vaultList"] == [], "a vault removed says how many rows went")
    left = [key for key in bench.table.key_scan()[0] if key != (protocol.pk_space(SERVICE_ID), "space")]
    check(left == [] and bench.bucket.key_list() == [], "no row and no object of it is left")
    bench.api = None
    other = space.data("vaultCreate", {"name": "Second"})["vault"]
    check(space.hook("onDestroy")["code"] == 0 and bench.table.key_scan()[0] == [] and other["vaultId"] != vault["vaultId"], "the space removed leaves nothing")


# ------------------------------------------------------------------ history


def test_history():
    step("a recorded history, read back as it was at every event")
    bench = Bench()
    recorded = {}

    def record(label, topic_id):
        """what a topic holds now, by the names its things have now."""
        recorded[bench.seq()] = (label, topic_id, sorted((item["node"]["name"], item["node"]["version"]) for item in bench.api("childList", nodeId=topic_id)["itemList"]))

    a = bench.topic("A")
    b = bench.topic("B")
    record("two empty topics", a)
    one = bench.note("one", a, "first")
    record("a note made in A", a)
    two = bench.note("two", a)
    record("a second note", a)
    bench.api("noteSave", isNewVersion=True, noteId=one, versionBase=1, text="second", name="one!")
    record("the first note renamed", a)
    bench.api("nodeMove", nodeId=two, containerId=b)
    record("the second note moved to B", a)
    seq_moved = bench.seq()
    bench.api("nodeSet", nodeId=a, name="A2")
    bench.api("noteSave", isNewVersion=True, noteId=one, versionBase=2, text="third")
    record("the first note saved again", a)
    bench.api("nodeRemove", nodeId=one)
    record("the first note removed", a)
    for seq, (label, topic_id, expected) in sorted(recorded.items()):
        found = bench.api("asOfGet", nodeId=topic_id, seq=seq)
        got = sorted((item["node"]["name"], item["node"]["version"]) for item in found["outList"])
        check(got == expected, f"at event {seq} ({label}): the topic holds {expected or 'nothing'}")
    early = bench.api("asOfGet", nodeId=a, seq=seq_moved)
    check(early["node"]["name"] == "A" and early["node"]["version"] == 1 and bench.api("asOfGet", nodeId=a, seq=bench.seq())["node"]["name"] == "A2", "the topic itself is read at the version it had then")
    check(sorted(item["node"]["name"] for item in bench.api("asOfGet", nodeId=b, seq=seq_moved)["outList"]) == ["two"] and bench.api("asOfGet", nodeId=b, seq=seq_moved - 1)["outList"] == [], "the other topic holds the note from the event of the move on, not before")
    check(refused(bench.ask("asOfGet", nodeId=one, seq=5), -3) and refused(bench.ask("asOfGet", nodeId=a, seq=-1), -1), "a node asked at an event before it was made was not there")
    step("an end pinned to a version stays at it")
    bench.api("edgePut", srcId=b, relId="COLLECT", dstId=a, bind={"dst": 1})
    bench.api("nodeSet", nodeId=a, name="A3")
    held = bench.api("asOfGet", nodeId=b, seq=bench.seq())["outList"]
    check(sorted((item["edge"]["rel"], item["node"]["name"]) for item in held) == [("COLLECT", "A"), ("CONTAIN", "two")], "an edge whose target is pinned to version 1 shows the target as version 1 was, whatever came after")


# --------------------------------------------------------------------- race


def test_race():
    import note_cloud as cloud

    step("two writers racing on the clock of a vault")
    bench = Bench()
    topic = bench.topic("T")
    seq_before = bench.seq()
    raced = {"count": 0}

    def other_writer(_action_list):
        # another write of the vault comes first, between what this one read and what it writes
        raced["count"] += 1
        bench.note("made by the other writer", topic)

    bench.table.before_transact = other_writer
    mine = bench.api("noteCreate", name="made by this writer", topicId=topic)
    event_list = bench.event_all()
    check(raced["count"] == 1 and [event["seq"] for event in event_list] == list(range(1, len(event_list) + 1)) and bench.seq() == seq_before + 2, "both notes are made: the numbers of the events go on without a gap, none twice")
    check([event["name"] for event in event_list[-2:]] == ["made by the other writer", "made by this writer"] and mine["node"]["seq"] == seq_before + 2, "the writer that lost the race read again and took the next number")
    rank_list = [item["edge"]["data"]["rank"] for item in bench.api("childList", nodeId=topic)["itemList"]]
    check(len(set(rank_list)) == 2 and rank_list == sorted(rank_list), "each has a rank of its own, in the order they were made")

    step("a clock that keeps moving")
    def always(_action_list):
        bench.table.before_transact = always
        clock = bench.table.get(f"v#{bench.vault_id}", "clock")
        bench.table.put(dict(clock, rev=clock["rev"] + 1))

    bench.table.before_transact = always
    answer = bench.ask("noteCreate", name="never made", topicId=topic)
    bench.table.before_transact = None
    check(refused(answer, -2, "busy") and bench.seq() == seq_before + 2, "a write that loses every time gives up saying the vault is busy, and writes nothing")
    check(bench.table.action_count_max <= cloud.TRANSACT_ACTION_MAX, "no transaction held more than a transaction may")


# -------------------------------------------------------------------- trash


def test_trash():
    import note_protocol as protocol

    step("a note removed goes to the trash, its assets to the asset trash")
    bench = Bench()
    builtin = bench.vault["builtin"]
    topic = bench.topic("Trips")
    note = bench.note("Kyoto", topic, "a trip")
    asset_a, asset_b = bench.asset(note, "temple.png"), bench.asset(note, "garden.png")
    other = bench.note("Album", topic, f"![temple](asset:{asset_a})")
    bench.api("edgePut", srcId=bench.topic("Japan"), relId="COLLECT", dstId=note)
    removed = bench.api("nodeRemove", nodeId=note)
    check(removed["node"]["state"] == "trashed" and removed["node"]["containerId"] == builtin["trashTopicId"] and removed["node"]["trash"]["fromId"] == topic and removed["node"]["trash"]["fromName"] == "Trips", "the note is in the topic Trash, remembering where it lay")
    check(sorted(one["name"] for one in removed["assetTrashedList"]) == ["garden.png", "temple.png"] and all(one["containerId"] == builtin["assetTrashNoteId"] and one["trash"]["fromId"] == note for one in removed["assetTrashedList"]), "its assets are in the note Asset trash, each remembering the note it came from")
    listed = bench.api("trashList")
    check(sorted(item["node"]["name"] for item in listed["itemList"]) == ["Kyoto", "garden.png", "temple.png"] and listed["retainDay"] == 30 and listed["itemList"][0]["edge"]["data"]["fromName"] in ("Trips", "Kyoto"), "the trash lists them as one list, with how long the vault keeps them")
    check(bench.child_name_list(topic) == ["Album"] and [node["name"] for node in bench.api("recentList")["nodeList"]] == ["Album"] and refused(bench.ask("noteSave", isNewVersion=True, noteId=note, versionBase=1, text="x"), -8, "notLive"), "what is in the trash is in no list, and is not written")
    shown = bench.api("edgeList", nodeId=other, direction="out")["outList"]
    check([(item["edge"]["rel"], item["node"]["state"]) for item in shown] == [("REFER", "trashed")] and bench.api("assetUrlGet", assetIdList=[asset_a])["urlById"][asset_a]["node"]["state"] == "trashed", "a note that still shows the picture sees that it is in the trash, and still reads it")

    step("an asset collected, a note restored")
    collected = bench.api("assetCollect", assetId=asset_a, noteId=other)
    check(collected["node"]["state"] == "live" and collected["node"]["containerId"] == other and "trash" not in collected["node"] and bench.event_all()[-1]["reason"] == "collect", "the note that shows it collects it: it belongs to that note now")
    check(refused(bench.ask("assetCollect", assetId=asset_a, noteId=other), -8, "notTrashed") and refused(bench.ask("nodeRestore", nodeId=other), -8, "notTrashed"), "what is not in the trash is neither collected nor restored")
    restored = bench.api("nodeRestore", nodeId=note)
    check(restored["node"]["state"] == "live" and restored["node"]["containerId"] == topic and bench.child_name_list(topic) == ["Kyoto", "Album"], "the note restored is where it lay, at the place it had")
    # a note bound to a version of its topic comes back bound so, when it comes back where it lay
    bench.api("edgeSet", srcId=topic, relId="CONTAIN", dstId=note, bind={"src": 1})
    bench.api("nodeRemove", nodeId=note)
    check(bench.api("nodeRestore", nodeId=note)["edge"]["srcBind"] == 1, "a note pinned to a version of its topic is pinned to it again once restored there")
    bench.api("edgeSet", srcId=topic, relId="CONTAIN", dstId=note, bind={"src": 0})
    check([item["node"]["name"] for item in bench.api("childList", nodeId=note)["itemList"]] == ["garden.png"] and bench.head(asset_a)["containerId"] == other, "it takes back the asset still in the trash; the one another note collected stays there")
    check([item["node"]["name"] for item in bench.api("trashList")["itemList"]] == [] and bench.child_name_list(bench.api("nodeSearch", query="Japan")["hitList"][0]["node"]["nodeId"], relId="COLLECT") == ["Kyoto"], "the trash is empty; the topic that collected the note has it again")

    step("taking an asset out of its note when the note is saved")
    saved = bench.api("noteSave", isNewVersion=True, noteId=note, versionBase=1, text="without the garden", assetTrashList=[asset_b])
    check([one["nodeId"] for one in saved["assetTrashedList"]] == [asset_b] and saved["assetTrashedList"][0]["state"] == "trashed", "a save moves the assets it names to the trash")
    check(refused(bench.ask("noteSave", isNewVersion=True, noteId=note, versionBase=2, text="x", assetTrashList=[asset_a]), -8, "kind") and refused(bench.ask("noteSave", isNewVersion=True, noteId=note, versionBase=2, assetTrashList=["a"] * 9), -10), "an asset of another note is not taken out by it; a save takes out a few at a time")

    step("removed for good")
    check(refused(bench.ask("nodePurge", nodeId=note), -8, "notTrashed") and refused(bench.ask("nodePurge", nodeId=builtin["assetTrashNoteId"]), -8, "builtin"), "only what is in the trash is removed for good; never the trash itself")
    key = bench.head(asset_b)["content"]["objectKey"]
    bench.api("nodePurge", nodeId=asset_b)
    check(bench.head(asset_b) is None and bench.bucket.get(key) is None and bench.table.query_all(protocol.pk_node(bench.vault_id, asset_b)) == [] and bench.event_all()[-1]["type"] == "nodePurge" and bench.event_all()[-1]["name"] == "garden.png", "the asset is gone: its rows, its bytes; one event says so, with its name")
    check(bench.api("trashList")["itemList"] == [] and refused(bench.ask("nodeGet", nodeId=asset_b), -3) and bench.table.query_all(f"v#{bench.vault_id}", sk_prefix="pending#") == [], "nothing of it is left in the trash, and no work is left")

    step("a note with more assets than one transaction holds")
    big = bench.note("Gallery", topic)
    asset_list = [bench.asset(big, f"p{index:02d}.png") for index in range(34)]
    transact_before = bench.table.transact_count
    removed = bench.api("nodeRemove", nodeId=big)
    check(bench.table.transact_count - transact_before >= 3 and bench.table.action_count_max <= 100, f"removing it took {bench.table.transact_count - transact_before} transactions, none above 100 rows")
    check(len(removed["assetTrashedList"]) < 34 and all(bench.head(asset_id)["containerId"] == builtin["assetTrashNoteId"] for asset_id in asset_list) and bench.table.query_all(f"v#{bench.vault_id}", sk_prefix="pending#") == [], "the first answered some of them; all 34 are in the asset trash when the call ends, and the row saying work is left is gone")
    event_list = bench.event_all()
    check([event["seq"] for event in event_list] == list(range(1, len(event_list) + 1)) and len([event for event in event_list if event["type"] == "edgeMove" and event.get("reason") == "trash"]) >= 35, "each move is an event of its own, the numbers without a gap")
    restored = bench.api("nodeRestore", nodeId=big)
    check(len(bench.api("childList", nodeId=big)["itemList"]) == 34 and restored["node"]["state"] == "live", "restored, the note takes all 34 back, in several writes")

    step("a text naming more nodes than one transaction holds")
    target_list = [bench.note(f"target {index:02d}", topic) for index in range(40)]
    hub = bench.api("noteCreate", name="Hub", topicId=topic, text=" ".join(f"[t](note:{node_id})" for node_id in target_list))
    refer_list = bench.api("edgeList", nodeId=hub["node"]["nodeId"], direction="out")["outList"]
    check(len(refer_list) == 40 and len(hub["referList"]) < 40 and bench.table.action_count_max <= 100, "all 40 REFER edges are written by the time the call ends, the first write holding as many as fit")
    saved = bench.api("noteSave", isNewVersion=True, noteId=hub["node"]["nodeId"], versionBase=1, text=f"only [one](note:{target_list[0]}) and [one](note:{target_list[0]})")
    check([(edge["dst"], edge["data"]["count"]) for edge in saved["referList"]] == [(target_list[0], 2)] and len(bench.api("edgeList", nodeId=hub["node"]["nodeId"], direction="out")["outList"]) == 1, "saved with one name left, 39 edges end, in several writes; the one left counts twice")

    step("a topic that holds something")
    parent = bench.topic("Parent")
    child = bench.topic("Child", parent)
    inner = [bench.note(f"inner {index}", child) for index in range(14)] + [bench.topic("Grandchild", child)]
    check(refused(bench.ask("nodeRemove", nodeId=child), -8, "topicNotEmpty") and bench.ask("nodeRemove", nodeId=child)["data"]["count"] == 15, "a topic that holds something is not removed")
    dissolved = bench.api("nodeRemove", nodeId=child, isChildMovedUp=True)
    check(dissolved["node"]["state"] == "trashed" and len(bench.child_name_list(parent)) == 15 and all(bench.head(node_id)["containerId"] == parent for node_id in inner), "told to, its things go to its container first (several writes), then it goes to the trash")
    check(bench.api("nodeRestore", nodeId=child)["node"]["containerId"] == parent and bench.child_name_list(child) == [], "restored, it is back, empty")

    step("the sweep, with the clock moved forward")
    bench.api("vaultSet", setting={"trash": {"retainDay": 7}})
    old = bench.note("Old", topic, "to be forgotten")
    old_asset = bench.asset(old)
    link = bench.api("linkCreate", noteId=old, expire="none")["link"]
    bench.api("edgePut", srcId=parent, relId="COLLECT", dstId=old)
    bench.api("nodeRemove", nodeId=old)
    never = bench.api("assetCreate", noteId=big, name="never.png", mime="image/png", size=4)["node"]
    bench.bucket.put_signed(never["content"]["objectKey"], b"abcd", "image/png")
    bench.clock.move(5 * DAY_MS)
    young = bench.note("Young", topic)
    bench.api("nodeRemove", nodeId=young)
    said = manage_local(bench.provider, op="sweep")
    check(said["code"] == 0 and said["data"]["purgedCount"] == 0 and said["data"]["uploadForgottenCount"] == 1 and bench.bucket.get(never["content"]["objectKey"]) is None, "after 5 days: nothing in the trash is old enough; an upload never confirmed is forgotten with its bytes")
    bench.clock.move(3 * DAY_MS)
    said = manage_local(bench.provider, op="sweep")["data"]
    check(said["purgedCount"] == 2 and said["isFinished"] and bench.head(old) is None and bench.head(old_asset) is None and bench.head(young)["state"] == "trashed", "after 8 days: the note and its asset, older than the 7 days of the vault, are removed for good; the younger one stays")
    check(bench.bucket.key_list(f"note/{bench.vault_id}/{old}/") == [] and [item for item in bench.api("edgeList", nodeId=parent, direction="out")["outList"] if item["edge"]["rel"] == "COLLECT"] == [] and refused(bench.space.link_call(link["token"], "nodeGet"), -8, "linkUnknown"), "its text is gone, the edge that collected it ended, its public link is forgotten")
    purge_event_list = [event for event in bench.event_all() if event["type"] == "nodePurge" and event.get("reason") == "sweep"]
    check(sorted(event["name"] for event in purge_event_list) == ["Old", "picture.png"] and purge_event_list[0]["actor"].get("system") == "sweep", "the events say the sweep removed them")
    check(manage_local(bench.provider, op="sweep")["data"]["purgedCount"] == 0, "swept again, nothing is left to do")


# --------------------------------------------------------------------- link


def test_link():
    step("a public link of a note")
    bench = Bench()
    space = bench.space
    topic = bench.topic("Shared things")
    note = bench.note("Minutes", topic, "the minutes")
    asset = bench.asset(note, "board.png")
    other = bench.note("Private", topic, "not shared")
    other_asset = bench.asset(other, "secret.png")
    bench.api("noteSave", isNewVersion=True, noteId=note, versionBase=1, text=f"the minutes ![board](asset:{asset}) see [Private](note:{other})")
    describe = bench.api("linkList", noteId=note)
    check(describe["linkList"] == [] and [one["id"] for one in describe["describe"]["permissionList"]] == ["read", "edit"], "a note starts with no link; a link gives read, and edit")
    link = bench.api("linkCreate", noteId=note, expire={"durationSec": 3600}, note="for the team")["link"]
    service_of_key, token = link["key"].split(".")
    check(service_of_key == SERVICE_ID and link["permissionList"] == ["read"] and link["noteId"] == note and link["state"] == "active" and link["timeExpire"], "a link issued for an hour gives read; its key names the instance to ask")
    got = space.link_data(token, "nodeGet", {"isTextIncluded": True, "nodeId": other, "vaultId": "another"})
    check(got["node"]["nodeId"] == note and got["text"].startswith("the minutes") and got["access"] == dict(got["access"], isEditable=False, permissionList=["read"]), "whoever holds it reads THE note of the link, whatever it names, and is told what the link gives")
    urls = space.link_data(token, "assetUrlGet", {"assetIdList": [asset, other_asset]})["urlById"]
    check("url" in urls[asset] and urls[other_asset]["code"] == -8, "the pictures of that note are read, those of another are not")
    names = space.link_data(token, "nodeListGet", {"nodeIdList": [other, topic, asset, bench.vault_id]})["nodeList"]
    check(sorted(one["name"] for one in names) == ["Private", "Shared things", "board.png"] and set(names[0]) == {"nodeId", "kind", "name", "state"}, "of the nodes it names, and of its topic, a link reads the names alone")
    check(space.link_data(token, "vaultCompGet")["packageList"] == [], "it reads the components the vault picked")
    check(refused(space.link_call(token, "noteSave", {"isNewVersion": True, "versionBase": 2, "text": "x"}), -8, "linkReadOnly") and refused(space.link_call(token, "assetCreate", {"name": "x.png", "mime": "image/png", "size": 3}), -8, "linkReadOnly"), "a link of reading changes nothing")
    check(refused(space.link_call(token, "childList", {"nodeId": topic}), -8, "linkApiNotAllowed") and refused(space.link_call(token, "vaultRemove"), -8, "linkApiNotAllowed") and refused(space.link_call(token, "linkCreate", {"expire": "none"}), -8, "linkApiNotAllowed"), "a link asks nothing else: no list, no removal, no link of its own")

    step("a link that gives edit")
    edit = bench.api("linkCreate", noteId=note, expire="none", permissionList=["edit"])["link"]
    edit_token = edit["key"].split(".")[1]
    check(edit["permissionList"] == ["read", "edit"] and edit["timeExpire"] is None and space.link_data(edit_token, "nodeGet")["access"]["isEditable"], "a link without end that gives edit gives read too")
    saved = space.link_data(edit_token, "noteSave", {"isNewVersion": True, "versionBase": 2, "text": "edited by a visitor", "noteId": other})
    check(saved["node"]["nodeId"] == note and saved["node"]["version"] == 3 and saved["node"]["actor"] == {"userId": "", "clientInstanceId": "page0000instance", "linkId": edit["linkId"]} and bench.api("nodeGet", nodeId=other, isTextIncluded=True)["text"] == "not shared", "it saves THE note of the link; the version says a link made it, which one")
    made = space.link_data(edit_token, "assetCreate", {"name": "added.png", "mime": "image/png", "size": 3})
    bench.bucket.put_signed(made["node"]["content"]["objectKey"], b"abc", "image/png")
    check(space.link_data(edit_token, "assetCommit", {"assetId": made["node"]["nodeId"]})["node"]["containerId"] == note, "it adds a picture to the note")
    foreign = bench.api("assetCreate", noteId=other, name="f.png", mime="image/png", size=3)["node"]
    bench.bucket.put_signed(foreign["content"]["objectKey"], b"abc", "image/png")
    check(refused(space.link_call(edit_token, "assetCommit", {"assetId": foreign["nodeId"]}), -8, "linkTarget") and refused(space.link_call(edit_token, "noteSave", {"isNewVersion": True, "versionBase": 1, "text": "stale"}), -2, "versionChanged"), "an upload of another note is not its to confirm; a save on an old version is refused as for anyone")

    step("links changed, revoked, ended, of another space")
    changed = bench.api("linkSet", noteId=note, linkId=link["linkId"], permissionList=["read", "edit"], note="now editing")["link"]
    check(changed["permissionList"] == ["read", "edit"] and changed["note"] == "now editing" and len(bench.api("linkList", noteId=note)["linkList"]) == 2 and bench.api("linkList", noteId=other)["linkList"] == [], "a link is changed; the links of a note are its own")
    bench.clock.move(3601 * 1000)
    check(refused(space.link_call(token, "nodeGet"), -8, "linkExpired") and space.link_call(edit_token, "nodeGet")["code"] == 0, "after its hour the first link has ended; the one without end goes on")
    check(bench.api("linkRevoke", noteId=note, linkId=edit["linkId"])["link"]["state"] == "revoked" and refused(space.link_call(edit_token, "nodeGet"), -8, "linkRevoked"), "a link revoked opens nothing any more, at once")
    fresh = bench.api("linkCreate", noteId=note, expire="none")["link"]["key"].split(".")[1]
    other_space = Case(bench.provider, SERVICE_ID_OTHER, USER_ID_OTHER)
    other_space.hook("onCreate")
    check(refused(other_space.link_call(fresh, "nodeGet"), -8, "linkUnknown") and refused(space.link_call("0" * 24, "nodeGet"), -8, "linkUnknown") and refused(other_space.call("nodeGet", {"vaultId": bench.vault_id, "nodeId": note}), -3), "asked at the space of another account, a link is none; that account reaches nothing of the vault")
    bench.api("nodeRemove", nodeId=note)
    check(refused(space.link_call(fresh, "nodeGet"), -8, "linkUnavailable") and refused(bench.ask("linkCreate", noteId=note, expire="none"), -8), "a note in the trash is opened by no link, and shared by no new one")
    bench.api("linkRemove", noteId=note, linkId=link["linkId"])
    check(len(bench.api("linkList", noteId=note)["linkList"]) == 2 and refused(bench.ask("linkCreate", noteId=topic, expire="none"), -8, "kind"), "a link is forgotten; only a note is shared")


# ----------------------------------------------------------------- registry


def package_build(dir_root, name="callout", version="1.0.0", module_text="export default { compByName: {} };\n", style_text=".callout { color: red; }\n", **more):
    """a built package of components in a folder, as @Yamd builds one: its files and its manifest."""
    dir_package = Path(dir_root) / f"{name}-{version}"
    dir_package.mkdir(parents=True)
    file_list = []
    for file_name, role, text in (("index.js", "module", module_text), ("index.css", "style", style_text)):
        data = text.encode("utf-8")
        (dir_package / file_name).write_bytes(data)
        file_list.append({"name": file_name, "role": role, "size": len(data), "hash": hashlib.sha256(data).hexdigest()})
    manifest = dict({
        "formatVersion": 1, "name": name, "version": version, "label": name.capitalize(), "says": f"the package {name}", "hostApiVersion": 1,
        "compList": [{"name": "Callout", "label": "Callout", "says": "a framed note", "layout": "block", "viewList": [{"name": "full", "label": "Full"}, {"name": "icon", "label": "Icon"}], "editModeList": [{"name": "source", "label": "Source"}], "propDefineList": [], "slashName": "callout"}],
        "fileList": file_list,
    }, **more)
    (dir_package / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return dir_package


def test_registry():
    step("the registry of the deployment")
    bench = Bench()
    space = bench.space
    listed = space.data("registryList")["registryList"]
    check([one["registryId"] for one in listed] == ["system"] and listed[0]["packageCount"] == 0 and not listed[0]["isWritable"] and space.data("registryPackageList", {"registryId": "system"})["packageList"] == [], "one registry, of the deployment, empty, which no account writes")
    check(refused(space.call("registryPackageList", {"registryId": "nosuch"}), -3), "a registry that is not there is not found")
    with tempfile.TemporaryDirectory() as dir_root:
        dir_v1 = package_build(dir_root)
        published = package_publish_local(bench.provider, dir_v1)
        check(published["state"] == "listed" and published["compList"][0]["viewList"][1]["name"] == "icon" and bench.bucket.get("registry/system/callout/1.0.0/index.js").startswith(b"export default"), "a built package is published: announced, its files uploaded, compared with their sha256, listed")
        check(package_publish_local(bench.provider, dir_v1) is None, "published again, the same version is left as it is: a version does not change")
        check(refused(manage_local(bench.provider, op="registryPackagePut", registryId="system", manifest=json.loads((dir_v1 / "manifest.json").read_text())), -2, "exists"), "announcing a listed version is refused")
        package_publish_local(bench.provider, package_build(dir_root, version="1.2.0", module_text="export default { compByName: {}, version: 2 };\n"))
        package_publish_local(bench.provider, package_build(dir_root, name="media"))
        package_list = space.data("registryPackageList", {"registryId": "system"})["packageList"]
        check([(one["name"], one["version"], one["versionList"]) for one in package_list] == [("callout", "1.2.0", ["1.2.0", "1.0.0"]), ("media", "1.0.0", ["1.0.0"])] and space.data("registryList")["registryList"][0]["packageCount"] == 2, "the packages of the registry: each at its newest version, with the versions it has")

        step("what is refused")
        manifest = json.loads((dir_v1 / "manifest.json").read_text())
        for patch, why in (({"formatVersion": 2}, "a manifest of another format"), ({"name": "Bad Name"}, "a name that is none"), ({"version": "1.0"}, "a version that is none"), ({"compList": []}, "no component"), ({"fileList": [dict(manifest["fileList"][1])]}, "no module"), ({"fileList": [dict(manifest["fileList"][0], hash="xyz")]}, "a hash that is none")):
            check(refused(manage_local(bench.provider, op="registryPackagePut", registryId="system", manifest=dict(dict(manifest, version="9.9.9"), **patch)), -1), f"{why} is refused")
        dir_bad = package_build(dir_root, name="broken")
        manifest_bad = json.loads((dir_bad / "manifest.json").read_text())
        upload = manage_local(bench.provider, op="registryPackagePut", registryId="system", manifest=manifest_bad)["data"]["uploadByName"]
        check(refused(manage_local(bench.provider, op="registryPackageCommit", registryId="system", name="broken", version="1.0.0"), -4, "notUploaded"), "confirmed before its files are there: not ready")
        bench.bucket.put(upload["index.css"]["key"], (dir_bad / "index.css").read_bytes(), "text/css")
        bench.bucket.put(upload["index.js"]["key"], b"x" * manifest_bad["fileList"][0]["size"], "text/javascript")
        check(refused(manage_local(bench.provider, op="registryPackageCommit", registryId="system", name="broken", version="1.0.0"), -1, "hashDiffers"), "a file that is not the one its manifest says is refused: the package is not listed")
        bench.bucket.put(upload["index.js"]["key"], b"short", "text/javascript")
        check(refused(manage_local(bench.provider, op="registryPackageCommit", registryId="system", name="broken", version="1.0.0"), -1, "sizeDiffers") and len(space.data("registryPackageList", {"registryId": "system"})["packageList"]) == 2, "nor one of another size")

        step("a vault picks packages")
        bench.api("vaultSet", setting={"compPickList": [{"registryId": "system", "name": "callout", "version": "latest"}, {"registryId": "system", "name": "media", "version": "1.0.0"}, {"registryId": "system", "name": "gone"}]})
        picked = bench.api("vaultCompGet")["packageList"]
        check([(one["pick"]["name"], (one["package"] or {}).get("version")) for one in picked] == [("callout", "1.2.0"), ("media", "1.0.0"), ("gone", None)], "latest follows the registry, a number stays at that version")
        check(picked[0]["fileUrlByName"]["index.js"].endswith("/content/registry/system/callout/1.2.0/index.js") and set(picked[0]["fileUrlByName"]) == {"index.js", "index.css"} and picked[0]["package"]["fileList"][0]["hash"], "each with its manifest and an address of each of its files")
        check(picked[2]["problem"]["reason"] == "packageGone" and picked[2]["fileUrlByName"] == {}, "a pick whose package is not there says so, and the others are answered")
        check(bench.event_all()[-1]["type"] == "nodeVersion" and bench.event_all()[-1]["node"]["kind"] == "vault", "picking is a version of the vault, logged like every change of it")
        withdrawn = manage_local(bench.provider, op="registryPackageWithdraw", registryId="system", name="callout", version="1.2.0")
        picked = bench.api("vaultCompGet")["packageList"]
        check(withdrawn["data"]["package"]["state"] == "withdrawn" and picked[0]["package"]["version"] == "1.0.0" and bench.bucket.get("registry/system/callout/1.2.0/index.js") is None, "a version withdrawn: latest is the one before; its files are gone")
        bench.api("vaultSet", setting={"compPickList": [{"registryId": "system", "name": "callout", "version": "1.2.0"}]})
        check(bench.api("vaultCompGet")["packageList"][0]["problem"]["message"].endswith("was withdrawn") and refused(manage_local(bench.provider, op="registryPackagePut", registryId="system", manifest=dict(manifest, version="1.2.0")), -2, "exists"), "a vault that picked the withdrawn version is told so; its number is never used again")
        check(manage_local(bench.provider, op="nosuchop")["code"] == -1 and manage_local(bench.provider, op="vaultList")["data"]["vaultList"] == [{"vaultId": bench.vault_id, "serviceId": SERVICE_ID}], "an op that is none is refused; the vaults of the deployment are listed for whoever runs it")


# ---------------------------------------------------------------- subsystem


def test_subsystem():
    from aws_utils.remote_local_util import QueueRunner, claims_local_build, sub_module_load

    step("the script registered at the backend service subsystem, the index service beside it")
    config = config_load()
    clock = Clock()
    subsystem_local = sub_module_load(DIR_AWS_OA / "_doc_page_service", "service_store_local")
    runner = QueueRunner()
    subsystem, _db = subsystem_local.subsystem_local_make(runner=runner, time_ms_get=clock.get)
    index_local = sub_module_load(DIR_AWS_OA / "_doc_page_index", "index_store_local")
    index_provider, index_resource = index_local.provider_local_make(time_ms_get=clock.get)
    from index_engine_memory import EngineMemory  # importable once the index service was made

    index_name, index_template, index_use = index_local.template_local_build()
    subsystem_local.template_register_local(subsystem, index_name, index_provider.handle, index_template, index_use)
    engine = EngineMemory()
    index_local.engine_register_local(index_resource, "memory", engine)
    provider, resource = provider_local_make(config, bucket_url_base=URL_BASE, time_ms_get=clock.get, subsystem_call=subsystem_local.subsystem_call_local_make(subsystem), index_infra=index_name, is_index_required=True)
    template_name, template, use = template_local_build(config)
    subsystem_local.template_register_local(subsystem, template_name, provider.handle, template, dict(use, audience="member", roleList=[ROLE_PRODUCT]))
    claims = claims_local_build(USER_ID, [ROLE_PRODUCT])
    claims_other = claims_local_build(USER_ID_OTHER, [ROLE_PRODUCT])
    claims_plain = claims_local_build("local0000plain00", [])

    def ask(method, path, args, who=claims):
        return subsystem.request(method, path, args if method == "GET" else {}, args if method == "POST" else {}, who, {})[1]

    def api(name, params=None, who=claims, target=None):
        return ask("POST", "/api/call", {"target": target or {"templateName": template_name}, "api": name, "params": params or {}}, who)

    def data(name, params=None, who=claims):
        answer = api(name, params, who)
        if answer["code"] != 0:
            raise TestFail(f"{name} answered {answer['code']}: {answer.get('message')} {answer.get('data') or ''}")
        return answer["data"]

    def public(service_id, name, params):
        return subsystem.request("POST", "/public/api/call", {}, {"serviceId": service_id, "api": name, "params": params}, None, {})[1]

    template_held = ask("GET", "/template/get", {"templateName": template_name})["data"]["template"]
    check(template_held["expose"]["dependencyList"] == [{"name": index_name, "isRequired": True, "onUnavailable": "report"}] and template_held["expose"]["instance"]["mode"] == "single", "the template is registered; it names the index service the script relies on, as its config says")
    check(refused(ask("POST", "/instance/create", {"templateName": template_name}, claims_plain), -8) or refused(ask("POST", "/instance/create", {"templateName": template_name}, claims_plain), -3), "an account without the role makes no space")
    made = ask("POST", "/instance/create", {"templateName": template_name})
    service_id = made["data"]["instance"]["serviceId"]
    check(made["code"] == 0 and made["data"]["instance"]["name"] == "Space" and ask("POST", "/instance/create", {"templateName": template_name})["code"] == -10, "an account with the role makes its space, one and no second")
    service_id_other = ask("POST", "/instance/create", {"templateName": template_name}, claims_other)["data"]["instance"]["serviceId"]
    check(data("spaceGet")["vaultList"] == [] and data("spaceGet")["describe"]["index"] == {"infra": index_name, "isOn": True}, "a page names the template, and the subsystem answers the one space of the account; it says names are indexed")
    check(data("registryList")["registryList"][0]["registryId"] == "system" and refused(api("registryList", who=claims_plain), -8, "audience"), "an api of the account is answered without naming an instance, to an account that may use the service")

    step("a call as a page, another account, anybody")
    vault_id = data("vaultCreate", {"name": "Notes"})["vault"]["vaultId"]
    topic = data("topicCreate", {"vaultId": vault_id, "name": "Electromagnetism", "says": "fields and waves"})["node"]["nodeId"]
    note = data("noteCreate", {"vaultId": vault_id, "topicId": topic, "name": "Maxwell's equations", "text": "four of them"})["node"]["nodeId"]
    check(data("nodeGet", {"vaultId": vault_id, "nodeId": note, "isTextIncluded": True})["text"] == "four of them", "a note is written and read through the subsystem")
    check(data("spaceGet", who=claims_other)["vaultList"] == [] and refused(api("vaultGet", {"vaultId": vault_id}, claims_other), -3) and api("nodeGet", {"vaultId": vault_id, "nodeId": note}, claims_other, {"serviceId": service_id})["code"] in (-3, -8), "another account has its own space, and reaches nothing of this one, nor by naming its instance")
    check(api("nodeGet", {"vaultId": vault_id})["code"] == -1 and refused(public(service_id, "spaceGet", {}), -8) and refused(api("linkCall", {"token": "0" * 24, "api": "nodeGet"}), -8), "a parameter that is missing is refused against the declaration; an api of the account is not answered to anybody, nor linkCall to a page")
    link = data("linkCreate", {"vaultId": vault_id, "noteId": note, "expire": "none"})["link"]
    token = link["key"].split(".")[1]
    check(public(service_id, "linkCall", {"token": token, "api": "nodeGet", "params": {"isTextIncluded": True}})["data"]["text"] == "four of them" and refused(public(service_id_other, "linkCall", {"token": token, "api": "nodeGet"}), -8, "linkUnknown"), "whoever holds a link reads the note without an account; asked at another space, the link is none")

    step("search by any part of a name")
    found = data("nodeSearch", {"vaultId": vault_id, "query": "magnet"})
    check(found["source"] == "index" and [hit["node"]["name"] for hit in found["hitList"]] == ["Electromagnetism"] and found["hitList"][0]["markList"] == [[7, 13]], "a part in the middle of a name finds it, with where it matched")
    check([hit["node"]["name"] for hit in data("nodeSearch", {"vaultId": vault_id, "query": "XWELL"})["hitList"]] == ["Maxwell's equations"] and data("nodeSearch", {"vaultId": vault_id, "query": "xwell", "kindList": ["topic"]})["hitList"] == [], "whatever its case; narrowed to a kind")
    check([hit["node"]["name"] for hit in data("nodeSearch", {"vaultId": vault_id, "query": "waves"})["hitList"]] == ["Electromagnetism"], "the line about a topic is searched too")
    data("nodeSet", {"vaultId": vault_id, "nodeId": topic, "name": "Electrodynamics"})
    check(data("nodeSearch", {"vaultId": vault_id, "query": "magnet"})["hitList"] == [] and len(data("nodeSearch", {"vaultId": vault_id, "query": "dynam"})["hitList"]) == 1, "the index follows a rename")
    data("nodeRemove", {"vaultId": vault_id, "nodeId": note})
    check(data("nodeSearch", {"vaultId": vault_id, "query": "xwell"})["hitList"] == [], "what goes to the trash leaves the index")
    data("nodeRestore", {"vaultId": vault_id, "nodeId": note})
    check(len(data("nodeSearch", {"vaultId": vault_id, "query": "xwell"})["hitList"]) == 1 and data("nodeSearch", {"vaultId": vault_id, "query": "Trash"})["hitList"] == [], "what comes back is found again; the trash itself is never found")

    step("the index away, switched off, made again")
    engine.is_away = True
    away = data("nodeSearch", {"vaultId": vault_id, "query": "Electro"})
    check(away["source"] == "table" and away["reason"] == "indexAway" and [hit["node"]["name"] for hit in away["hitList"]] == ["Electrodynamics"], "while the index does not answer, names are found by their beginning, and the answer says why")
    late = data("topicCreate", {"vaultId": vault_id, "name": "Thermodynamics"})["node"]["nodeId"]
    check(data("nodeGet", {"vaultId": vault_id, "nodeId": late})["node"]["name"] == "Thermodynamics", "a write does not fail because the index is away")
    engine.is_away = False
    check(data("nodeSearch", {"vaultId": vault_id, "query": "hermo"})["hitList"] == [], "the document of what was written meanwhile is missing")
    synced, cursor = 0, None
    while True:
        answer = data("indexSync", {"vaultId": vault_id, "cursor": cursor})
        synced += answer["count"]
        cursor = answer["cursor"]
        if not cursor:
            break
    check(synced == 4 and len(data("nodeSearch", {"vaultId": vault_id, "query": "hermo"})["hitList"]) == 1, "indexSync writes every topic and note again: it is found")
    data("vaultSet", {"vaultId": vault_id, "setting": {"index": {"isOn": False}}})
    off = data("nodeSearch", {"vaultId": vault_id, "query": "hermo"})
    check(off["source"] == "table" and off["reason"] == "indexOff" and off["hitList"] == [], "a vault that switches its index off is searched from the table")
    data("vaultSet", {"vaultId": vault_id, "setting": {"index": {"isOn": True}}})

    step("an instance that does not rely on the index service")
    bare = Case(provider, "space0bare001", "local0000bare000")
    check(bare.hook("onCreate")["code"] == 0, "a space made before the script named the index service has no index space")
    bare_vault = bare.data("vaultCreate", {"name": "Bare"})["vault"]["vaultId"]
    bare.data("topicCreate", {"vaultId": bare_vault, "name": "Thermodynamics"})
    found = bare.data("nodeSearch", {"vaultId": bare_vault, "query": "thermo"})
    check(found["source"] == "table" and found["reason"] == "indexOff" and len(found["hitList"]) == 1 and bare.data("spaceGet")["describe"]["index"]["isOn"] is False, "it is written and read all the same, its names found from the table")
    check(bare.hook("onDestroy")["code"] == 0, "and removed")

    step("vaultRemove as a job")

    def index_name_list():
        answer = subsystem.request_peer(USER_ID, "POST", "/api/call", {"target": {"infra": index_name}, "api": "indexList", "params": {}, "caller": {"serviceId": service_id, "chain": [], "user": {"userId": USER_ID}}})[1]
        return [one["name"] for one in answer["data"]["indexList"]]

    check(index_name_list() == [f"vault-{vault_id}"], "the account has an index space of its own, with the index of the vault in it")
    answer = api("vaultRemove", {"vaultId": vault_id})
    job_id = answer["data"]["job"]["jobId"]
    check(answer["code"] == 0 and api("vaultGet", {"vaultId": vault_id})["code"] == 0, "vaultRemove answers a job at once; the vault is there until the job runs")
    runner.run_all()
    job = ask("GET", "/job/get", {"serviceId": service_id, "jobId": job_id})["data"]["job"]
    check(job["status"] == "done" and job["result"]["code"] == 0 and job["result"]["data"]["vaultId"] == vault_id, "the job ended with what was removed as its answer")
    check(refused(api("vaultGet", {"vaultId": vault_id}), -3) and refused(public(service_id, "linkCall", {"token": token, "api": "nodeGet"}), -8, "linkUnknown") and [key for key in resource["table"].key_scan()[0] if key[0].startswith("v#")] == [], "the vault, its rows and its links are gone")
    check(index_name_list() == [], "its index is removed with it")

    step("the space removed with its instance")
    data("vaultCreate", {"name": "Another"})
    check(ask("POST", "/instance/delete", {"serviceId": service_id})["code"] == 0 and [key for key in resource["table"].key_scan()[0] if key[0] in (f"s#{service_id}",) or key[0].startswith("v#")] == [], "the instance deleted, nothing of the space is left")


# ------------------------------------------------------------------- resume


def test_resume():
    import note_protocol as protocol
    from note_space import Space, Vault
    from note_vault import Env, NoteError

    def env_late(bench):
        """the Env of a call that is out of time at once: long work stops after its first write."""
        from id_util import id_ms48_generate

        return Env(bench.table, bench.bucket, bench.resource["config"], bench.clock.get(), 540, {"userId": USER_ID, "clientInstanceId": ""}, id_ms48_generate, None, time.monotonic() - 1)

    step("where a restored node goes")
    bench = Bench()
    builtin = bench.vault["builtin"]
    topic = bench.topic("Short-lived")
    other = bench.topic("Other")
    note = bench.note("Survivor", topic)
    asset = bench.asset(note)
    bench.api("nodeRemove", nodeId=note)
    bench.api("nodeRemove", nodeId=topic)
    check(refused(bench.ask("nodeRestore", nodeId=asset), -8, "notLive"), "an asset whose note is in the trash is not restored by itself: it is collected")
    check(bench.api("nodeRestore", nodeId=note)["node"]["containerId"] == builtin["defaultTopicId"], "a note whose topic is gone comes back in Default")
    bench.api("nodeRemove", nodeId=note)
    check(bench.api("nodeRestore", nodeId=note, containerId=other)["node"]["containerId"] == other and refused(bench.ask("nodeRestore", nodeId=topic, containerId=note), -8, "kind"), "told where, it goes there; a topic is not restored into a note")
    check(refused(bench.ask("nodeRestore", nodeId=topic, containerId=builtin["trashTopicId"]), -8, "notLive") and bench.api("nodeRestore", nodeId=topic)["node"]["containerId"] == bench.vault_id, "nothing is restored into the trash; the topic comes back in the vault")

    step("what a request leaves unfinished, the sweep finishes")
    gallery = bench.note("Gallery", other)
    asset_list = [bench.asset(gallery, f"p{index:02d}.png") for index in range(30)]
    vault = Vault(env_late(bench), SERVICE_ID, bench.vault_id).open()
    vault.node_remove(gallery)
    pending = bench.table.query_all(f"v#{bench.vault_id}", sk_prefix="pending#")
    in_trash = len([asset_id for asset_id in asset_list if bench.head(asset_id)["state"] == "trashed"])
    check([row["kind"] for row in pending] == ["assetTrash"] and 0 < in_trash < 30 and bench.head(gallery)["state"] == "trashed", f"a call out of time moved the note and {in_trash} of its 30 assets, and left a row saying work is left")
    said = manage_local(bench.provider, op="sweep")["data"]
    check(said["pendingCount"] == 1 and all(bench.head(asset_id)["state"] == "trashed" for asset_id in asset_list) and bench.table.query_all(f"v#{bench.vault_id}", sk_prefix="pending#") == [], "the sweep moved the rest, and the row is gone")
    hub = bench.note("Hub", other)
    target_list = [bench.note(f"t{index:02d}", other) for index in range(70)]
    Vault(env_late(bench), SERVICE_ID, bench.vault_id).open().note_save(hub, 1, " ".join(f"note:{node_id}" for node_id in target_list))
    written = len(bench.api("edgeList", nodeId=hub, direction="out")["outList"])
    check(0 < written < 70 and manage_local(bench.provider, op="sweep")["data"]["pendingCount"] == 1 and len(bench.api("edgeList", nodeId=hub, direction="out")["outList"]) == 70, f"a save out of time wrote {written} of 70 REFER edges; the sweep wrote the rest")

    step("a removal of a vault cut short goes on")
    try:
        Space(env_late(bench), SERVICE_ID).vault_remove(bench.vault_id)
        check(False, "a removal out of time says it is unfinished")
    except NoteError as error:
        check(error.code == -4 and error.data["reason"] == "removeUnfinished" and error.data["rowRemovedCount"] > 0, "a removal out of time says it is unfinished, with how far it came")
    check(bench.space.data("spaceGet")["vaultList"] == [] and refused(bench.ask("vaultGet"), -3, "vaultRemoving") and refused(bench.ask("noteCreate", name="x"), -3), "the vault is no longer listed, read or written")
    second = bench.space.data("vaultCreate", {"name": "Second"})["vault"]
    said = manage_local(bench.provider, op="sweep")["data"]
    left = [key for key in bench.table.key_scan()[0] if bench.vault_id in key[0] or bench.vault_id in key[1]]
    check(said["vaultRemovedCount"] == 1 and left == [] and bench.bucket.key_list(f"note/{bench.vault_id}/") + bench.bucket.key_list(f"asset/{bench.vault_id}/") == [], "the sweep finished it: no row and no object of it is left")
    check([one["vaultId"] for one in bench.space.data("spaceGet")["vaultList"]] == [second["vaultId"]], "the other vault of the space is as it was")

    step("limits, health, everything cleared")
    small = Bench({"limit": {"vaultCountMax": 1, "nodeListCountMax": 2}})
    check(refused(small.space.call("vaultCreate", {"name": "one too many"}), -10) and refused(small.ask("nodeListGet", nodeIdList=["a", "b", "c"]), -10), "a space holds so many vaults, a call names so many nodes")
    check(refused(small.ask("indexSync"), -4, "indexOff") and refused(small.ask("noteCreate", name="big", text="x" * (2 * 1024 * 1024 + 1)), -10), "with no index service there is nothing to write again; a text has a size")
    health = small.space.event("health")
    check(health["code"] == 0 and health["data"]["health"] == "healthy" and [one["label"] for one in health["data"]["resourceList"]] == ["Notes"], "the space says how it is: its vaults")
    package_dir = tempfile.mkdtemp()
    package_publish_local(small.provider, package_build(package_dir))
    cleared = small.provider.handle({"kind": "service", "op": "clear"})
    left = small.table.key_scan()[0]
    check(cleared["code"] == 0 and cleared["data"]["removedCount"] > 20 and left and all(key[0] == protocol.pk_registry("system") for key in left) and small.bucket.key_list("registry/") != [], "the template terminated: every row of every space is cleared; the registry of the deployment stays")


def test_seed():
    """the vault local_serve.py --seed makes, made through the apis as the stack makes it: what it
    shows (several versions of a note, a note saved in place, the trash) is still made."""
    from note_seed import seed

    bench = Bench(is_vault_made=False)

    def api(api_name, **params):
        return bench.space.data(api_name, {key: value for key, value in params.items() if value is not None})

    def upload(url, header_by_name, data):
        key = url.split("/__object/", 1)[1].split("?", 1)[0].split("/", 1)[1]
        if bench.bucket.put_signed(key, data, header_by_name["Content-Type"]) != 200:
            raise TestFail(f"the bucket refused the upload of {key}")

    step("the sample vault of the local stack")
    made = seed(api, upload, [], TIME_START_MS)
    check(made["vaultId"] and made["seq"] > 40, f"the sample vault is made, every write of it answered ({made['seq']} events)")
    bench.vault_id = made["vaultId"]
    found = bench.api("nodeSearch", query="Maxwell")["hitList"]
    maxwell_versions = bench.api("versionList", nodeId=found[0]["node"]["nodeId"])["versionList"] if found else []
    check(len(maxwell_versions) >= 3, "a note of it has several versions")


ITEM_DICT = {
    "protocol": test_protocol, "cloud": test_cloud, "script": test_script, "history": test_history, "race": test_race,
    "trash": test_trash, "resume": test_resume, "link": test_link, "registry": test_registry, "subsystem": test_subsystem,
    "seed": test_seed,
}


def main():
    parser = argparse.ArgumentParser(description="test the provider of web-note on this machine (no aws)")
    parser.add_argument("item", nargs="*", help=f"what to run: {', '.join(ITEM_DICT)}; absent: all of them")
    parser.add_argument("--clean", action="store_true", help="nothing to clean: no item makes anything on aws")
    args = parser.parse_args()
    if args.clean:
        print("nothing to clean: this test makes nothing on aws")
        return 0
    unknown = [item for item in args.item if item not in ITEM_DICT]
    if unknown:
        raise SystemExit(f"no such item: {', '.join(unknown)} (items: {', '.join(ITEM_DICT)})")
    path_local_add(config_load())
    time_start = time.time()
    try:
        for item in args.item or list(ITEM_DICT):
            ITEM_DICT[item]()
    except TestFail as error:
        print(f"\nFAILED: {error}")
        return 1
    print(f"\nall {check_count()} checks passed ({time.time() - time_start:.1f} s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
