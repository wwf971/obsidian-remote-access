# the test of the provider of obsidian-remote on this machine, without aws.
#
#   ../../.venv/bin/python test.py            the default: every item
#   python3 test.py script     the script (backend/remote_service.py) behind the frame of a provider,
#                              on a table, a bucket and queues in memory, with a stand-in agent
#                              (remote_store_local.AgentStub): what is declared; a space made; an agent
#                              made, away, online, asked a management op (a password kept in no row);
#                              a vault made, told to the agent and scanned; what a folder holds, a file
#                              by its path, a note with its links, backlinks; search by the agent and,
#                              while it is away, by the table; addresses of files; hotkeys; public
#                              links (issued, used, of another vault, revoked, ended, an api a link
#                              may not ask); an agent connecting (a wrong signature, an old time); a
#                              vault bound to another agent; a vault read only then editable; a file
#                              moved; a note written (its text handed to the agent through the bucket,
#                              a note that changed since it was read, forced), a note and a folder
#                              made; links that give edit; a vault removed, an agent removed, the
#                              space removed, nothing left
#   python3 test.py policy     the session policy of the credential of an agent, and what a provider on
#                              aws hands sts
#   python3 test.py subsystem  the same script registered at the backend service subsystem of this
#                              machine (@aws_oa/_doc_page_service in memory): a space is one per
#                              account, another account reaches nothing of it, a call as a page and as
#                              anybody (a link, an agent), vaultRemove as a job
#   python3 test.py agent      A REAL AGENT (../agent) in this process on the sample vault written
#                              into a temporary folder: bound, scanned, read, searched char by char,
#                              a picture fetched, a note renamed, a note written on the disk and one
#                              made. skipped, saying why, where the agent cannot run
#                              (a python without whoosh: use ../../.venv/bin/python)
#   python3 test.py --clean    nothing to clean: no item makes anything on aws
#
# the deployed backend is checked by check_deploy.py.

import argparse
import gzip
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

DIR_SELF = Path(__file__).resolve().parent
sys.path.insert(0, str(DIR_SELF))
from aws_oa_dir import DIR_AWS_OA  # noqa: E402  the repository of the deployment, on the path of python

from aws_utils import TestFail, check, check_count, step  # noqa: E402
from config_gen import config_load  # noqa: E402
from remote_store_local import AgentStub, agent_real_start, path_local_add, provider_local_make, template_local_build  # noqa: E402
from sample_vault import png_build, vault_tree_scanned_build, vault_write  # noqa: E402

USER_ID = "local0000000user"
USER_ID_OTHER = "local0000other00"
SERVICE_ID = "space0000001"
SERVICE_ID_OTHER = "space0000002"
ROLE_PRODUCT = "product-obsidian-remote"
API_URL = "https://subsystem.invalid"
URL_BASE = "http://bucket.invalid/object"
PASSWORD = "the-password-of-the-nas-4711"
API_NAME_LIST = sorted([
    "spaceGet", "agentCreate", "agentSet", "agentJoinTokenGet", "agentRemove", "agentCall",
    "vaultCreate", "vaultSet", "vaultBind", "vaultScan", "vaultRemove", "vaultGet",
    "dirList", "fileGet", "noteGet", "backlinkList", "fileSearch", "fileUrlGet", "fileRefresh", "fileMove", "moveGet",
    "noteWrite", "noteCreate", "folderCreate",
    "linkList", "linkCreate", "linkSet", "linkRevoke", "linkRemove", "linkCall", "agentConnect",
])


class Clock:
    """the clock of who is away and of when a link ends: the real one, moved on by a test."""

    def __init__(self):
        self.offset_ms = 0

    def get(self):
        return int(time.time() * 1000) + self.offset_ms


class SpaceCase:
    """one instance (a space) as the subsystem hands it to the provider, and the calls on it."""

    def __init__(self, provider, service_id=SERVICE_ID, user_id=USER_ID):
        self.provider = provider
        self.user_id = user_id
        self.service_id = service_id
        self.instance = {
            "serviceId": service_id, "name": "Space", "kind": "app", "isEnabled": True, "config": {},
            "template": {"templateId": "t0", "name": "obsidian-remote"}, "owner": {"userId": user_id, "userName": "ada"},
            "dependencyList": [], "timeCreated": 1796600000000,
        }

    def caller(self, kind="page"):
        user = {"userId": self.user_id, "userName": "ada", "roleList": [ROLE_PRODUCT]} if kind == "page" else None
        return {"kind": kind, "user": user, "serviceId": "", "clientInstanceId": "", "chain": []}

    def event(self, op, **more):
        answer = self.provider.handle(dict({"kind": "service", "op": op, "instance": self.instance, "caller": self.caller(), "timeZone": "+09"}, **more))
        if set(answer) - {"code", "message", "data"}:
            raise TestFail(f"an answer has another key than code, message, data: {sorted(answer)}")
        return answer

    def hook(self, hook):
        return self.event("hook", hook=hook)

    def call(self, api, params=None, caller_kind="page", secret=None):
        more = {"api": api, "params": params or {}, "caller": self.caller(caller_kind)}
        if secret:
            more["secret"] = secret
        return self.event("api", **more)

    def data(self, api, params=None, caller_kind="page", secret=None):
        answer = self.call(api, params, caller_kind, secret)
        if answer["code"] != 0:
            raise TestFail(f"{api} answered {answer['code']}: {answer.get('message')} {answer.get('data') or ''}")
        return answer["data"]

    def link_data(self, token, api, params=None):
        return self.data("linkCall", {"token": token, "api": api, "params": params or {}}, "public")

    def link_call(self, token, api, params=None):
        return self.call("linkCall", {"token": token, "api": api, "params": params or {}}, "public")


def refused(answer, code, reason=None):
    return answer["code"] == code and (reason is None or (answer.get("data") or {}).get("reason") == reason)


def agent_row_get(resource, service_id, agent_id):
    from remote_protocol import pk_space, sk_agent

    return resource["table"].get(pk_space(service_id), sk_agent(agent_id))


def stub_start(resource, service_id, agent_id, vault_tree=None):
    return AgentStub(resource, agent_row_get(resource, service_id, agent_id), vault_tree_scanned_build() if vault_tree is None else vault_tree, heartbeat_sec=0.2, time_ms_get=resource.get("timeMsGet")).start()


def op_list_of(stub, count_before=0):
    """the ops an agent was asked, in order (those after the first count_before tasks it saw)."""
    return [task.get("op") for task in stub.task_seen_list[count_before:] if isinstance(task, dict) and task.get("op")]


# ------------------------------------------------------------------- script


def test_script():
    import remote_protocol as protocol

    clock = Clock()
    provider, resource = provider_local_make(config_load(), api_url=API_URL, bucket_url_base=URL_BASE)
    resource["timeMsGet"] = clock.get
    table, bucket, platform = resource["table"], resource["bucket"], resource["platform"]
    space = SpaceCase(provider)

    step("what the script declares")
    expose = provider.handle({"kind": "service", "op": "expose"})["data"]["expose"]
    api_by_name = {one["name"]: one for one in expose["apiList"]}
    check(expose["instance"]["mode"] == "single", "a space is one per account (instance.mode single)")
    check(sorted(api_by_name) == API_NAME_LIST, f"the {len(API_NAME_LIST)} apis of the data document are declared, and no other")
    check(all(api_by_name[name]["callerKindList"] == ["public"] for name in ("linkCall", "agentConnect")), "linkCall and agentConnect are answered to anybody, and to no page")
    check(all("public" not in api_by_name[name]["callerKindList"] for name in API_NAME_LIST if name not in ("linkCall", "agentConnect")), "no other api is answered to anybody")
    check(api_by_name["vaultRemove"]["execution"] == "async", "vaultRemove is a job")
    check(all(one["linkAccess"] == "none" for one in expose["apiList"]), "no api is opened to account links")

    step("a space made")
    check(space.hook("onCreate")["code"] == 0, "onCreate is answered")
    check(table.get(protocol.pk_space(SERVICE_ID), protocol.SK_SPACE)["ownerId"] == USER_ID, "the row of the space says whose it is")
    found = space.data("spaceGet")
    check(found["agentList"] == [] and found["vaultList"] == [] and isinstance(found["timeMs"], int), "a new space holds no agent and no vault")

    step("an agent made, away, then online")
    made = space.data("agentCreate", {"name": "raspi"})
    agent_id = made["agent"]["agentId"]
    token = protocol.join_token_read(made["joinToken"])
    row = agent_row_get(resource, SERVICE_ID, agent_id)
    check(token == {"apiUrl": API_URL, "serviceId": SERVICE_ID, "agentId": agent_id, "secret": row["secret"]}, "the join token says where the backend is asked, the space, the agent and its secret")
    check(row["queueUrl"] in platform.queue_by_url, "its queue was made")
    check(made["agent"]["isOnline"] is False and made["agent"]["state"] is None and "secret" not in made["agent"], "an agent that never said how it is is away; its secret is in no answer of it")
    check(space.data("agentJoinTokenGet", {"agentId": agent_id})["joinToken"] == made["joinToken"], "the join token is read again")
    check(refused(space.call("agentCall", {"agentId": agent_id, "op": protocol.OP_AGENT_INFO}), -4, protocol.REASON_AGENT_AWAY), "an op asked of an agent that is away is refused at once (-4 agentAway)")
    check(refused(space.call("agentCreate", {"name": " "}), -1), "an agent without a name is refused")
    stub = stub_start(resource, SERVICE_ID, agent_id)
    found = space.data("spaceGet")["agentList"][0]
    check(found["isOnline"] is True and found["state"]["version"] == "stub" and found["timeSeenMs"] > 0, "after its heartbeat the agent is online, with what it said of itself")
    check(space.data("agentSet", {"agentId": agent_id, "name": "raspi 5"})["agent"]["name"] == "raspi 5", "an agent is renamed")

    step("a management op of an agent")
    check(space.data("agentCall", {"agentId": agent_id, "op": protocol.OP_AGENT_INFO})["agentId"] == agent_id, "agentInfo is asked through the queue and answered")
    check(refused(space.call("agentCall", {"agentId": agent_id, "op": protocol.OP_VAULT_SCAN, "params": {}}), -8, "opNotAllowed"), "an op that is no management op is refused (-8 opNotAllowed)")
    check(refused(space.call("agentCall", {"agentId": "nosuchagent0", "op": protocol.OP_AGENT_INFO}), -3), "an agent that is none is not found")
    check(refused(space.call("agentCall", {"agentId": agent_id, "op": protocol.OP_MOUNT_ADD, "params": {"name": "x", "location": "nas"}}), -8), "what the agent refuses is the refusal of the call")
    space.data("agentCall", {"agentId": agent_id, "op": protocol.OP_LOCATION_SET, "params": {"name": "nas", "host": "192.168.1.4", "share": "Data", "user": "ada"}}, secret={"password": PASSWORD})
    check(stub.password_seen == PASSWORD, "a password carried as the secret of the call reaches the agent")
    check(PASSWORD not in json.dumps(list(table.row_by_key.values()), default=str), "the password is in no row of the table")
    check(space.data("agentCall", {"agentId": agent_id, "op": protocol.OP_LOCATION_LIST})["locationList"] == [{"name": "nas", "host": "192.168.1.4", "share": "Data", "user": "ada"}], "the places of the agent are listed without a password")
    task_tampered = dict(protocol.task_build("another-secret", agent_id, protocol.OP_AGENT_INFO, {}, clock.get()))
    platform.queue_get(row["queueUrl"]).send(task_tampered)
    time.sleep(0.5)
    check(any(isinstance(one, dict) and one.get("refused") for one in stub.task_seen_list), "a task not signed with the secret of the agent is not done")

    step("a vault made, told to its agent, scanned")
    check(refused(space.call("vaultCreate", {"name": "Notes", "agentId": agent_id, "access": {"kind": "ftp"}}), -1), "an access of an unknown kind is refused")
    check(refused(space.call("vaultCreate", {"name": "Notes", "agentId": agent_id, "access": {"kind": "smb", "path": "x"}}), -1), "an smb access without a place is refused")
    check(refused(space.call("vaultCreate", {"name": "Notes", "agentId": agent_id, "access": {"kind": "mount", "path": "/x"}, "mode": "agent"}), -8, "modeReserved"), "the mode agent is reserved")
    check(refused(space.call("vaultCreate", {"name": "Notes", "agentId": "nosuchagent0", "access": {"kind": "mount", "path": "/x"}}), -3), "a vault is bound to an agent of the space")
    count_before = len(stub.task_seen_list)
    made = space.data("vaultCreate", {"name": "Notes", "agentId": agent_id, "access": {"kind": "smb", "location": "nas", "path": "data/Note", "password": "never"}})
    vault_id = made["vault"]["vaultId"]
    check(made["isAgentTold"] is True, "the agent was told")
    check(op_list_of(stub, count_before) == [protocol.OP_CREDENTIAL_REFRESH, protocol.OP_VAULT_BIND, protocol.OP_VAULT_SCAN], "it was asked a new credential, then the binding, then a scan")
    check(made["vault"]["access"] == {"kind": "smb", "location": "nas", "path": "data/Note"}, "the access is kept without anything else that was sent (never a password)")
    check(made["vault"]["mode"] == "aws" and made["vault"]["setting"]["contentIndex"] == {"isOn": True, "charMax": protocol.CONTENT_INDEX_CHAR_MAX_DEFAULT}, "a new vault is aws-managed, with the default setting")
    vault = space.data("vaultGet", {"vaultId": vault_id})["vault"]
    check(vault["isAgentOnline"] is True and vault["state"]["scan"]["state"] == "idle" and vault["state"]["count"]["note"] == 36, "vaultGet joins the state the agent wrote: the scan ended, 36 notes")
    check([one["vaultId"] for one in space.data("spaceGet")["vaultList"]] == [vault_id], "the space lists the vault")
    check(refused(space.call("vaultGet", {"vaultId": "nosuchvault0"}), -3), "a vault that is none is not found")
    space.data("vaultScan", {"vaultId": vault_id, "isFull": False})
    check(op_list_of(stub)[-1] == protocol.OP_VAULT_SCAN, "vaultScan asks the agent")

    step("what a folder holds")
    root = space.data("dirList", {"vaultId": vault_id})
    name_list = [one["name"] for one in root["fileList"]]
    kind_list = [one["kind"] for one in root["fileList"]]
    check(kind_list == sorted(kind_list, key=lambda kind: kind != "dir") and root["cursor"] is None, "the root lists folders first, then files, on one page")
    check(name_list[:kind_list.count("dir")] == sorted(name_list[:kind_list.count("dir")], key=protocol.text_key), "folders are in the order of their names")
    check(".obsidian" not in name_list and "Welcome.md" in name_list and "研究" in name_list, "what a scan leaves out is not there; a folder with a Chinese name is")
    folder = next(one for one in root["fileList"] if one["name"] == "研究")
    inside = space.data("dirList", {"vaultId": vault_id, "parentId": folder["fileId"]})["fileList"]
    check([one["name"] for one in inside] == ["深度学习", "人月神话.md", "机器学习笔记.md"], "a folder lists what lies directly in it")
    page_first = space.data("dirList", {"vaultId": vault_id, "limit": 3})
    page_second = space.data("dirList", {"vaultId": vault_id, "limit": 1000, "cursor": page_first["cursor"]})
    check(len(page_first["fileList"]) == 3 and page_first["cursor"] and [one["name"] for one in page_first["fileList"] + page_second["fileList"]] == name_list, "a page at a time: the cursor goes on where the page before ended")
    check(refused(space.call("dirList", {"vaultId": vault_id, "limit": 0}), -1), "a limit out of bounds is refused")

    step("a file, a note with its links, backlinks")
    welcome = space.data("fileGet", {"vaultId": vault_id, "path": "welcome.MD"})["file"]
    check(welcome["path"] == "Welcome.md" and welcome["kind"] == "note" and welcome["isKept"] is True, "a file is found by its path, whatever its case")
    check(space.data("fileGet", {"vaultId": vault_id, "fileId": welcome["fileId"]})["file"] == welcome, "and by its id")
    check(space.data("fileGet", {"vaultId": vault_id, "path": "/日本語/旅行/京都.md"})["file"]["name"] == "京都.md", "a path with Japanese names, with a slash before it")
    check(refused(space.call("fileGet", {"vaultId": vault_id, "path": "Welcome"}), -3), "a path that names no file is not found (the beginning of a path is no path)")
    check(refused(space.call("fileGet", {"vaultId": vault_id}), -1), "a file is named by its id or its path")
    note = space.data("noteGet", {"vaultId": vault_id, "path": "Welcome.md"})
    check(note["text"].startswith("# Welcome") and "textUrl" not in note, "the text of a note is in the answer")
    check([one["seq"] for one in note["linkList"]] == list(range(len(note["linkList"]))) and len(note["linkList"]) == 8, "its links are in the order of the text")
    link_alias = next(one for one in note["linkList"] if one["alias"])
    check(link_alias["alias"] == "the home server project" and link_alias["dstFile"]["path"] == "Projects/Home server.md", "a link with an alias carries the file it names")
    link_none = next(one for one in note["linkList"] if one["raw"] == "Ideas for 2027")
    check(link_none["dst"] == "" and link_none["dstFile"] is None, "a link whose target is not there has no file")
    check(next(one for one in note["linkList"] if one["linkKind"] == "embed")["dstFile"]["kind"] == "file", "an embed names the picture")
    picture = space.data("fileGet", {"vaultId": vault_id, "path": "attachments/diagram.png"})["file"]
    check(space.data("noteGet", {"vaultId": vault_id, "fileId": picture["fileId"]}) == {"file": picture, "linkList": []}, "noteGet of a file that is no note answers the file alone")
    back = space.data("backlinkList", {"vaultId": vault_id, "fileId": welcome["fileId"]})
    check(len(back["linkList"]) == 82 and all(one["dst"] == welcome["fileId"] and one["srcFile"]["kind"] == "note" for one in back["linkList"]), "the backlinks of a note, each with the note it is written in")
    check(any(one["srcFile"]["path"] == "日本語/読書メモ.md" and "Welcome" in one["context"] and one["line"] > 0 for one in back["linkList"]), "a backlink carries its line and the text of the line")
    page_first = space.data("backlinkList", {"vaultId": vault_id, "fileId": welcome["fileId"], "limit": 10})
    page_second = space.data("backlinkList", {"vaultId": vault_id, "fileId": welcome["fileId"], "cursor": page_first["cursor"]})
    check(len(page_first["linkList"]) == 10 and len(page_second["linkList"]) == 72 and page_second["cursor"] is None, "backlinks a page at a time")
    check(space.data("backlinkList", {"vaultId": vault_id, "fileId": picture["fileId"]})["linkList"][0]["linkKind"] == "embed", "a picture has backlinks too: the notes that embed it")

    step("a note whose text is long, or not kept")
    resource["config"]["note"]["textSizeMax"] = 2000
    long_note = space.data("noteGet", {"vaultId": vault_id, "path": "A long note.md"})
    check("text" not in long_note and address_of(long_note["textUrl"]) == f"{URL_BASE}/{protocol.note_key(vault_id, long_note['file']['fileId'])}", "a long text is answered by an address of the bucket")
    resource["config"]["note"]["textSizeMax"] = 1048576
    kept_key = protocol.note_key(vault_id, welcome["fileId"])
    check(gzip.decompress(bucket.get(kept_key)).decode("utf-8").startswith("# Welcome"), "the text of a note is kept in the bucket, gzipped")
    bucket.delete(kept_key)
    count_before = len(stub.task_seen_list)
    check(space.data("noteGet", {"vaultId": vault_id, "fileId": welcome["fileId"]})["text"].startswith("# Welcome") and op_list_of(stub, count_before) == [protocol.OP_FILE_STAGE], "a text the bucket does not hold is uploaded by the agent for the call")

    step("search")
    found = space.data("fileSearch", {"vaultId": vault_id, "query": "ks/the pra"})
    check(found["source"] == "agent" and [one["file"]["path"] for one in found["hitList"]] == ["Books/The Pragmatic Programmer.md"] and found["hitList"][0]["markList"] == [[3, 13]], "a part in the middle of a path is found by the agent, with where it matched")
    found = space.data("fileSearch", {"vaultId": vault_id, "query": "needle-042", "mode": "content"})
    check(found["hitList"][0]["file"]["path"] == "A long note.md" and found["hitList"][0]["lineList"][0]["line"] > 0, "a text inside a note is found by the agent, with its line")
    check(space.data("fileSearch", {"vaultId": vault_id, "query": "zettel", "limit": 5})["isMore"] is True, "more hits than asked for are said")
    check(space.data("fileSearch", {"vaultId": vault_id, "query": "  "}) == {"hitList": [], "source": "agent", "isMore": False}, "an empty query finds nothing, and asks nobody")
    check(refused(space.call("fileSearch", {"vaultId": vault_id, "query": "x", "mode": "fuzzy"}), -1), "an unknown mode is refused")

    step("the address of a file")
    count_before = len(stub.task_seen_list)
    url = space.data("fileUrlGet", {"vaultId": vault_id, "fileIdList": [picture["fileId"], welcome["fileId"], folder["fileId"], "nosuchfile00"]})["urlByFileId"]
    stage = protocol.stage_key(vault_id, picture["fileId"], picture["mtimeMs"], picture["size"])
    check(address_of(url[picture["fileId"]]["url"]) == f"{URL_BASE}/{stage}" and bucket.get(stage) == png_build() and url[picture["fileId"]]["expireMs"] > clock.get(), "a picture is uploaded by the agent and answered by an address")
    check(address_of(url[welcome["fileId"]]["url"]).endswith(stage_key_of(protocol, vault_id, welcome)), "a note whose kept text is gone is staged like any file")
    check(url[folder["fileId"]]["code"] == -1 and url["nosuchfile00"]["code"] == -3, "a folder has no bytes; a file that is none is said per file")
    check(op_list_of(stub, count_before) == [protocol.OP_FILE_STAGE], "the files the bucket lacks are asked of the agent in one task")
    count_before = len(stub.task_seen_list)
    space.data("fileUrlGet", {"vaultId": vault_id, "fileIdList": [picture["fileId"]]})
    check(op_list_of(stub, count_before) == [protocol.OP_FILE_STAGE], "asked again: the agent again (the bucket is a place of transfer, no cache: its own cache answers)")
    count_before = len(stub.task_seen_list)
    space.data("fileUrlGet", {"vaultId": vault_id, "fileIdList": [picture["fileId"]], "isRefreshed": True})
    check(stub.task_seen_list[count_before:][0].get("params", {}).get("isRefreshed") is True, "isRefreshed is handed to the agent: read from the share, not its cache")
    resource["config"]["cache"] = {"isAwsOn": True}
    count_before = len(stub.task_seen_list)
    space.data("fileUrlGet", {"vaultId": vault_id, "fileIdList": [picture["fileId"]]})
    check(len(stub.task_seen_list) == count_before, "with the AWS side cache on (a switch, off by default): what the bucket holds is answered without the agent")
    resource["config"]["cache"] = {"isAwsOn": False}
    count_before = len(stub.task_seen_list)
    space.data("fileRefresh", {"vaultId": vault_id, "fileId": welcome["fileId"]})
    asked = stub.task_seen_list[count_before:][0]
    check(asked.get("op") == protocol.OP_FILE_REFRESH and asked["params"]["isForced"] is True, "fileRefresh: the agent reads the file again by force")
    check(refused(space.call("fileRefresh", {"vaultId": vault_id, "fileId": ""}), -1), "fileRefresh names a file")
    long_file = space.data("fileGet", {"vaultId": vault_id, "path": "A long note.md"})["file"]
    count_before = len(stub.task_seen_list)
    check(space.data("fileUrlGet", {"vaultId": vault_id, "fileIdList": [long_file["fileId"]]})["urlByFileId"][long_file["fileId"]]["url"].split("?")[0].endswith(protocol.note_key(vault_id, long_file["fileId"])) and len(stub.task_seen_list) == count_before, "a note whose text is kept is answered from the bucket, without the agent")
    check(refused(space.call("fileUrlGet", {"vaultId": vault_id, "fileIdList": []}), -1), "no file named is refused")

    step("hotkeys and the setting")
    count_before = len(stub.task_seen_list)
    changed = space.data("vaultSet", {"vaultId": vault_id, "setting": {"hotkey": {"quickSwitcher": ["alt+q"], "search": ["ctrl+shift+f", ""]}}})
    check(changed["vault"]["setting"]["hotkey"]["quickSwitcher"] == ["alt+q"] and changed["vault"]["setting"]["isNoteKept"] is True, "the hotkeys are a key of the setting: set as a patch, the rest kept")
    check(len(stub.task_seen_list) == count_before, "the agent is not told of hotkeys")
    changed = space.data("vaultSet", {"vaultId": vault_id, "name": "Notes of Ada", "setting": {"contentIndex": {"isOn": False, "charMax": 0}}})
    check(changed["vault"]["name"] == "Notes of Ada" and changed["isAgentTold"] and op_list_of(stub)[-1] == protocol.OP_VAULT_BIND, "a name or a setting of the agent's changed: the agent is told the binding again")
    check(stub.vault_by_id[vault_id]["setting"]["contentIndex"]["isOn"] is False and stub.vault_by_id[vault_id]["setting"]["hotkey"]["quickSwitcher"] == ["alt+q"], "with the whole setting")
    check(refused(space.call("vaultSet", {"vaultId": vault_id, "setting": {"color": "red"}}), -1) and refused(space.call("vaultSet", {"vaultId": vault_id, "setting": {"hotkey": {"x": "alt+q"}}}), -1), "a key the setting has not, and hotkeys of another shape, are refused")

    step("public links of a vault")
    described = space.data("linkList", {"vaultId": vault_id})
    check(described["linkList"] == [] and [one["id"] for one in described["describe"]["permissionList"]] == ["read", "edit"], "a vault starts without links; a link gives read, and edit where its owner says so")
    link = space.data("linkCreate", {"vaultId": vault_id, "expire": {"durationSec": 3600}, "note": "for Grace"})["link"]
    check(link["key"] == f"{SERVICE_ID}.{link['token']}" and link["vaultId"] == vault_id and link["permissionList"] == ["read"] and link["state"] == "active" and link["timeExpire"].endswith("+09"), "a link issued: its key carries the space and the token, its time its zone")
    check([one["linkId"] for one in space.data("linkList", {"vaultId": vault_id})["linkList"]] == [link["linkId"]], "the vault lists it")
    seen = space.link_data(link["token"], "vaultGet")
    check(seen["vault"]["name"] == "Notes of Ada" and "access" not in seen["vault"] and "agentId" not in seen["vault"] and "agentId" not in seen["vault"]["state"], "a link reads the vault without where it lies and which agent reaches it")
    check(seen["vault"]["setting"]["hotkey"]["quickSwitcher"] == ["alt+q"] and seen["link"]["permissionList"] == ["read"] and seen["link"]["timeExpire"], "with its hotkeys, what the link gives and until when")
    check(space.link_data(link["token"], "noteGet", {"path": "Welcome.md"})["text"].startswith("# Welcome"), "a link reads a note")
    check(len(space.link_data(link["token"], "dirList", {})["fileList"]) == len(name_list), "what a folder holds")
    check(len(space.link_data(link["token"], "backlinkList", {"fileId": welcome["fileId"]})["linkList"]) == 82, "backlinks")
    check(space.link_data(link["token"], "fileSearch", {"query": "京都"})["hitList"][0]["file"]["name"] == "京都.md", "search")
    check(space.link_data(link["token"], "fileUrlGet", {"fileIdList": [picture["fileId"]]})["urlByFileId"][picture["fileId"]]["url"], "and the address of a file")
    check(space.link_data(link["token"], "fileGet", {"fileId": picture["fileId"]})["file"]["name"] == "diagram.png", "and a file")
    vault_other = space.data("vaultCreate", {"name": "Private", "agentId": agent_id, "access": {"kind": "mount", "path": "/private"}})["vault"]
    check(space.link_data(link["token"], "vaultGet", {"vaultId": vault_other["vaultId"]})["vault"]["vaultId"] == vault_id, "whatever vault its parameters name, a link reads its own vault")
    other_welcome = space.data("fileGet", {"vaultId": vault_other["vaultId"], "path": "Welcome.md"})["file"]
    check(refused(space.link_call(link["token"], "noteGet", {"vaultId": vault_other["vaultId"], "fileId": other_welcome["fileId"]}), -3), "a file of another vault is none to it")
    check(refused(space.link_call(link["token"], "agentCreate", {"name": "x"}), -8, "linkApiNotAllowed") and refused(space.link_call(link["token"], "vaultSet", {"name": "x"}), -8, "linkApiNotAllowed"), "a link asks reading apis alone")
    check(refused(space.link_call("0" * 24, "vaultGet"), -8, "linkUnknown") and refused(space.link_call("short", "vaultGet"), -8, "linkUnknown"), "a token that is none is refused in words")
    space_other = SpaceCase(provider, SERVICE_ID_OTHER, USER_ID_OTHER)
    space_other.hook("onCreate")
    check(refused(space_other.link_call(link["token"], "vaultGet"), -8, "linkUnknown"), "a link asked at another space is none")
    check(refused(space_other.call("vaultGet", {"vaultId": vault_id}), -3) and refused(space_other.call("agentCall", {"agentId": agent_id, "op": protocol.OP_AGENT_INFO}), -3), "another space reaches neither the vault nor the agent")
    link_short = space.data("linkCreate", {"vaultId": vault_id, "expire": {"durationSec": 60}})["link"]
    clock.offset_ms += 61 * 1000
    stub.state_put()
    check(refused(space.link_call(link_short["token"], "vaultGet"), -8, "linkExpired"), "a link whose time has passed is refused (linkExpired)")
    restored = space.data("linkSet", {"vaultId": vault_id, "linkId": link_short["linkId"], "expire": "none", "note": "kept"})["link"]
    check(restored["state"] == "active" and restored["timeExpire"] is None and restored["note"] == "kept" and space.link_call(link_short["token"], "vaultGet")["code"] == 0, "a validity set on it makes it active again")
    check(space.data("linkRevoke", {"vaultId": vault_id, "linkId": link_short["linkId"]})["link"]["state"] == "revoked" and refused(space.link_call(link_short["token"], "vaultGet"), -8, "linkRevoked"), "a revoked link is refused at once (linkRevoked)")
    check(space.data("linkRemove", {"vaultId": vault_id, "linkId": link_short["linkId"]}) == {"linkId": link_short["linkId"]} and refused(space.link_call(link_short["token"], "vaultGet"), -8, "linkUnknown"), "a link forgotten is none")
    check(refused(space.call("linkCreate", {"vaultId": vault_id, "expire": {"durationSec": 5}}), -1) and refused(space.call("linkCreate", {"vaultId": "nosuchvault0", "expire": "none"}), -3), "a validity out of bounds, and a vault that is none, are refused")
    check(refused(space.call("linkSet", {"vaultId": vault_other["vaultId"], "linkId": link["linkId"], "note": "x"}), -3), "a link is changed at its own vault")

    step("folders found by a part of their path")
    found = space.data("fileSearch", {"vaultId": vault_id, "query": "book", "kind": "dir"})
    check([one["file"]["path"] for one in found["hitList"]] == ["Books"], "kind dir: folders alone")
    check(all(one["file"]["kind"] != "dir" for one in space.data("fileSearch", {"vaultId": vault_id, "query": "book", "kind": "file"})["hitList"]), "kind file: files alone")
    check(op_list_of(stub)[-1] == protocol.OP_FILE_SEARCH and stub.task_seen_list[-1]["params"]["kind"] == "file", "the kind is handed to the agent")
    check(refused(space.call("fileSearch", {"vaultId": vault_id, "query": "x", "kind": "box"}), -1) and refused(space.call("fileSearch", {"vaultId": vault_id, "query": "x", "mode": "content", "kind": "dir"}), -1), "a kind that is none, or a kind of a search inside notes, is refused")

    step("a vault read only, or editable; a file moved")
    other_id = vault_other["vaultId"]
    target = space.data("fileGet", {"vaultId": other_id, "path": "Notes on search.md"})["file"]
    check(space.data("vaultGet", {"vaultId": other_id})["vault"]["isEditable"] is False and space.data("vaultGet", {"vaultId": other_id})["vault"]["setting"]["isEditable"] is False, "a vault is read only when it is made")
    check(refused(space.call("fileMove", {"vaultId": other_id, "fileId": target["fileId"], "pathNew": "Search notes.md"}), -8, protocol.REASON_VAULT_READ_ONLY), "nothing of a read-only vault is moved (-8 vaultReadOnly)")
    count_before = len(stub.task_seen_list)
    changed = space.data("vaultSet", {"vaultId": other_id, "setting": {"isEditable": True}})
    check(changed["vault"]["isEditable"] is True and changed["isAgentTold"] and stub.vault_by_id[other_id]["setting"]["isEditable"] is True and op_list_of(stub, count_before) == [protocol.OP_VAULT_BIND], "its owner makes it editable; its agent is told")
    check(refused(space.call("vaultSet", {"vaultId": other_id, "setting": {"isEditable": "yes"}}), -1), "isEditable is true or false")
    check(refused(space.call("fileMove", {"vaultId": other_id, "fileId": target["fileId"], "pathNew": "a/b#c.md"}), -1) and refused(space.call("fileMove", {"vaultId": other_id, "fileId": target["fileId"], "pathNew": "Search notes.png"}), -1), "a name of forbidden characters, or another suffix, is refused (-1)")
    check(refused(space.call("fileMove", {"vaultId": other_id, "fileId": target["fileId"], "pathNew": "welcome.md"}), -8, protocol.REASON_TARGET_EXISTS), "a path another file has is refused (-8 targetExists), whatever its case")
    books = space.data("fileGet", {"vaultId": other_id, "path": "Books"})["file"]
    check(refused(space.call("fileMove", {"vaultId": other_id, "fileId": books["fileId"], "pathNew": "Library"}), -1) and refused(space.call("fileMove", {"vaultId": other_id, "fileId": "nosuchfile00", "pathNew": "x.md"}), -3), "a folder is not moved; a file that is none is not found")
    backlink_before = space.data("backlinkList", {"vaultId": other_id, "fileId": target["fileId"]})["linkList"]
    plan = space.data("fileMove", {"vaultId": other_id, "fileId": target["fileId"], "pathNew": "Archive/Search notes.md", "isDryRun": True})["plan"]
    check(plan["pathOld"] == "Notes on search.md" and plan["pathNew"] == "Archive/Search notes.md" and plan["folderNewList"] == ["Archive"] and op_list_of(stub)[-1] == protocol.OP_FILE_MOVE, "a dry run answers the plan: the folders to make")
    check(len(plan["linkList"]) == len(backlink_before) > 0 and all(one["state"] == protocol.LINK_PENDING and one["rawNew"] == "Search notes" for one in plan["linkList"]), "every link to it, to be written anew (its name changes)")
    check(space.data("fileGet", {"vaultId": other_id, "fileId": target["fileId"]})["file"]["path"] == "Notes on search.md" and not table.query_all(protocol.pk_vault(other_id), protocol.SK_MOVE_PREFIX), "and nothing is done")
    plan_left = space.data("fileMove", {"vaultId": other_id, "fileId": target["fileId"], "pathNew": "Archive/Search notes.md", "isDryRun": True, "isLinkUpdated": False})["plan"]
    check(all(one["state"] == protocol.LINK_LEFT for one in plan_left["linkList"]), "links not updated: each left as written")
    moved = space.data("fileMove", {"vaultId": other_id, "fileId": target["fileId"], "pathNew": "Archive/Search notes.md"})
    check(moved["moveId"] and moved["plan"]["pathNew"] == "Archive/Search notes.md", "a move: its id and its plan")
    move = space.data("moveGet", {"vaultId": other_id, "moveId": moved["moveId"]})["move"]
    check(move["state"] == protocol.MOVE_DONE and move["countByState"] == {protocol.LINK_DONE: len(backlink_before)} and "expireAt" not in move and "pk" not in move, "moveGet: how it went, each link written anew")
    check(space.data("fileGet", {"vaultId": other_id, "fileId": target["fileId"]})["file"]["path"] == "Archive/Search notes.md", "the file lies at its new path, with its id")
    backlink_after = space.data("backlinkList", {"vaultId": other_id, "fileId": target["fileId"]})["linkList"]
    check(len(backlink_after) == len(backlink_before) and all(one["raw"] == "Search notes" for one in backlink_after), "its backlinks are found by its id, written anew")
    check(refused(space.call("moveGet", {"vaultId": other_id, "moveId": "nosuchmove00"}), -3), "a move that is none is not found")

    step("a note written by its agent")
    note = space.data("noteGet", {"vaultId": other_id, "fileId": target["fileId"]})
    check(len(note["file"]["hash"]) == 40 and space.data("dirList", {"vaultId": other_id})["fileList"][0]["hash"] == "", "noteGet answers the hash of the note (what a write starts from); a list of a folder does not carry it")
    text_new = note["text"] + "\nA line from a page, naming [[Welcome]] and [[No such note]].\n"
    count_before = len(stub.task_seen_list)
    written = space.data("noteWrite", {"vaultId": other_id, "fileId": target["fileId"], "text": text_new, "hashBase": note["file"]["hash"]})
    task = stub.task_seen_list[-1]
    check(written["isChanged"] is True and written["file"]["fileId"] == target["fileId"] and written["file"]["hash"] not in ("", note["file"]["hash"]), "noteWrite: written, its file answered with its new hash")
    check(op_list_of(stub, count_before) == [protocol.OP_NOTE_WRITE] and "text" not in task["params"] and task["params"]["textKey"].startswith(f"stage/{other_id}/write/") and task["params"]["textHash"] == protocol.text_hash(text_new) and task["params"]["hashBase"] == note["file"]["hash"] and len(json.dumps(task)) < 1000, "its text does not ride in the task: the task names it in the bucket, with its sha256 (signed)")
    check(not [key for key in bucket.object_by_key if "/write/" in key], "the text that waited in the bucket is removed once the agent answered")
    by_raw = {one["raw"]: one for one in written["linkList"]}
    check(by_raw["Welcome"]["dstFile"]["path"] == "Welcome.md" and by_raw["No such note"]["dst"] == "" and "dstFile" in by_raw["No such note"], "its links are answered as noteGet answers them, read again")
    again = space.data("noteGet", {"vaultId": other_id, "fileId": target["fileId"]})
    check(again["text"] == text_new and again["file"]["hash"] == written["file"]["hash"], "noteGet reads the new text, and the hash the next write starts from")
    answer = space.call("noteWrite", {"vaultId": other_id, "fileId": target["fileId"], "text": "from a page that read it long ago\n", "hashBase": note["file"]["hash"]})
    check(refused(answer, -2, protocol.REASON_NOTE_CHANGED) and answer["data"]["file"]["hash"] == written["file"]["hash"] and space.data("noteGet", {"vaultId": other_id, "fileId": target["fileId"]})["text"] == text_new, "another note than the page read (hashBase): -2 noteChanged with the note as it is now, nothing written")
    check(not [key for key in bucket.object_by_key if "/write/" in key], "the text of a write that was refused is removed too")
    forced = space.data("noteWrite", {"vaultId": other_id, "fileId": target["fileId"], "text": text_new + "forced\n", "hashBase": note["file"]["hash"], "isForced": True})
    check(forced["isChanged"] is True and space.data("noteGet", {"vaultId": other_id, "fileId": target["fileId"]})["text"].endswith("forced\n"), "forced (isForced): written over it")
    check(space.data("noteWrite", {"vaultId": other_id, "fileId": target["fileId"], "text": text_new + "forced\n", "hashBase": forced["file"]["hash"]})["isChanged"] is False, "the text the note has already: isChanged false")
    count_before = len(stub.task_seen_list)
    check(refused(space.call("noteWrite", {"vaultId": other_id, "fileId": target["fileId"], "text": 7}), -1) and refused(space.call("noteWrite", {"vaultId": other_id, "fileId": target["fileId"], "text": "x", "hashBase": 7}), -1), "a text that is none, a hashBase that is none: refused (-1)")
    answer = space.call("noteWrite", {"vaultId": other_id, "fileId": target["fileId"], "text": "x" * (resource["config"]["note"]["writeSizeMax"] + 1)})
    check(refused(answer, -10) and answer["data"]["limit"] == "noteWriteSizeMax", "a text longer than a page writes: refused (-10)")
    check(refused(space.call("noteWrite", {"vaultId": other_id, "fileId": books["fileId"], "text": "x"}), -1) and refused(space.call("noteWrite", {"vaultId": other_id, "fileId": "nosuchfile00", "text": "x"}), -3), "a folder is not written; a file that is none is not found")
    welcome_main = space.data("fileGet", {"vaultId": vault_id, "path": "Welcome.md"})["file"]
    check(all(refused(space.call(name, params), -8, protocol.REASON_VAULT_READ_ONLY) for name, params in (
        ("noteWrite", {"vaultId": vault_id, "fileId": welcome_main["fileId"], "text": "x"}), ("noteCreate", {"vaultId": vault_id, "path": "New"}), ("folderCreate", {"vaultId": vault_id, "path": "New"}),
    )), "nothing of a read-only vault is written or made (-8 vaultReadOnly)")
    check(len(stub.task_seen_list) == count_before and not [key for key in bucket.object_by_key if "/write/" in key], "what the provider refuses asks no agent, and puts no text anywhere")

    stub.version = "1.0.0"
    stub.state_put()
    answer = space.call("noteWrite", {"vaultId": other_id, "fileId": target["fileId"], "text": "x"})
    stub.version = "stub"
    stub.state_put()
    check(refused(answer, -4, protocol.REASON_AGENT_OUTDATED) and answer["data"]["versionNeeded"] == protocol.AGENT_VERSION_WRITE and len(stub.task_seen_list) == count_before and protocol.version_is_before("1.0.9", "1.1.0") and not protocol.version_is_before("1.10.0", "1.9.0") and not protocol.version_is_before("stub", "1.1.0"), "an agent of a version that writes no notes is not asked: -4 agentOutdated, said in words")

    step("a note made, a folder made")
    made = space.data("noteCreate", {"vaultId": other_id, "path": "Journal/2026/Today", "text": "# Today\n\nBack to [[Welcome]].\n"})
    task = stub.task_seen_list[-1]
    check(made["file"]["path"] == "Journal/2026/Today.md" and made["file"]["kind"] == "note" and [one["path"] for one in made["folderNewList"]] == ["Journal", "Journal/2026"], "noteCreate: .md added to its name, the folders of its path made")
    check(task["op"] == protocol.OP_NOTE_CREATE and task["params"]["path"] == "Journal/2026/Today.md" and task["params"]["textHash"] == protocol.text_hash("# Today\n\nBack to [[Welcome]].\n") and not [key for key in bucket.object_by_key if "/write/" in key], "its text goes through the bucket too")
    read = space.data("noteGet", {"vaultId": other_id, "path": "Journal/2026/Today.md"})
    check(read["text"] == "# Today\n\nBack to [[Welcome]].\n" and read["linkList"][0]["dstFile"]["path"] == "Welcome.md" and space.data("dirList", {"vaultId": other_id, "parentId": made["folderNewList"][1]["fileId"]})["fileList"][0]["fileId"] == made["file"]["fileId"], "it is read at once: its text, its links, in its folder")
    empty = space.data("noteCreate", {"vaultId": other_id, "path": "Journal/Empty.md"})
    check(empty["file"]["size"] == 0 and empty["folderNewList"] == [] and "textKey" not in stub.task_seen_list[-1]["params"], "a note made empty names no text")
    count_before = len(stub.task_seen_list)
    answer = space.call("noteCreate", {"vaultId": other_id, "path": "welcome"})
    check(refused(answer, -8, protocol.REASON_TARGET_EXISTS) and answer["data"]["file"]["path"] == "Welcome.md" and len(stub.task_seen_list) == count_before, "a path a note has, whatever its case: -8 targetExists, before any agent is asked")
    check(refused(space.call("noteCreate", {"vaultId": other_id, "path": "a/b#c"}), -1) and refused(space.call("noteCreate", {"vaultId": other_id, "path": ""}), -1) and refused(space.call("noteCreate", {"vaultId": other_id, "path": "x", "text": 7}), -1), "a name of forbidden characters, no path, a text that is none: refused (-1)")
    folder = space.data("folderCreate", {"vaultId": other_id, "path": "Journal/Drafts/Old"})
    check(folder["file"]["path"] == "Journal/Drafts/Old" and folder["file"]["kind"] == "dir" and [one["path"] for one in folder["folderNewList"]] == ["Journal/Drafts", "Journal/Drafts/Old"] and stub.task_seen_list[-1]["op"] == protocol.OP_FOLDER_CREATE, "folderCreate: the folder, and those above it that were missing")
    check(refused(space.call("folderCreate", {"vaultId": other_id, "path": "journal/drafts"}), -8, protocol.REASON_TARGET_EXISTS) and refused(space.call("folderCreate", {"vaultId": other_id, "path": "Welcome.md"}), -8, protocol.REASON_TARGET_EXISTS) and refused(space.call("folderCreate", {"vaultId": other_id, "path": "a/b:c"}), -1), "a folder or a file lying there: -8 targetExists; a name no disk takes: -1")

    step("a public link that gives edit, or reading alone")
    link_read = space.data("linkCreate", {"vaultId": other_id, "expire": "none"})["link"]
    link_edit = space.data("linkCreate", {"vaultId": other_id, "expire": "none", "permissionList": ["edit"]})["link"]
    check(link_edit["permissionList"] == ["read", "edit"] and link_read["permissionList"] == ["read"], "a link gives read always; edit where its owner says so")
    check(space.link_data(link_edit["token"], "vaultGet")["vault"]["isEditable"] is True and space.link_data(link_read["token"], "vaultGet")["vault"]["isEditable"] is False, "a link reads whether it may change the vault")
    check(refused(space.link_call(link_read["token"], "fileMove", {"fileId": target["fileId"], "pathNew": "Search notes.md"}), -8, protocol.REASON_LINK_READ_ONLY), "a link of reading alone moves nothing, the vault editable or not (-8 linkReadOnly)")
    check(refused(space.link_call(link_edit["token"], "fileRefresh", {"fileId": target["fileId"]}), -8, "linkApiNotAllowed"), "no link reads a file again by force")
    by_link = space.link_data(link_edit["token"], "fileMove", {"vaultId": vault_id, "fileId": target["fileId"], "pathNew": "Search notes.md"})
    check(space.link_data(link_edit["token"], "moveGet", {"moveId": by_link["moveId"]})["move"]["state"] == protocol.MOVE_DONE and space.data("fileGet", {"vaultId": other_id, "fileId": target["fileId"]})["file"]["path"] == "Search notes.md", "a link that gives edit moves a file of its vault (whatever vault its parameters name)")
    check(all(refused(space.link_call(link_read["token"], name, params), -8, protocol.REASON_LINK_READ_ONLY) for name, params in (
        ("noteWrite", {"fileId": target["fileId"], "text": "x"}), ("noteCreate", {"path": "By a link"}), ("folderCreate", {"path": "By a link"}),
    )), "a link of reading alone writes no note and makes nothing (-8 linkReadOnly)")
    base = space.link_data(link_edit["token"], "noteGet", {"fileId": target["fileId"]})
    written_by_link = space.link_data(link_edit["token"], "noteWrite", {"vaultId": vault_id, "fileId": target["fileId"], "text": base["text"] + "by a link\n", "hashBase": base["file"]["hash"]})
    check(written_by_link["isChanged"] is True and space.data("noteGet", {"vaultId": other_id, "fileId": target["fileId"]})["text"].endswith("by a link\n"), "a link that gives edit writes a note of its vault (whatever vault its parameters name)")
    made_by_link = space.link_data(link_edit["token"], "noteCreate", {"path": "By a link/Note", "text": "made by a link\n"})
    check(made_by_link["file"]["path"] == "By a link/Note.md" and space.link_data(link_edit["token"], "folderCreate", {"path": "By a link/Sub"})["file"]["kind"] == "dir", "and makes a note and a folder there")
    space.data("vaultSet", {"vaultId": other_id, "setting": {"isEditable": False}})
    check(refused(space.link_call(link_edit["token"], "fileMove", {"fileId": target["fileId"], "pathNew": "Notes on search.md"}), -8, protocol.REASON_VAULT_READ_ONLY) and space.link_data(link_edit["token"], "vaultGet")["vault"]["isEditable"] is False, "nor while the vault is read only again")
    check(refused(space.link_call(link_edit["token"], "noteWrite", {"fileId": target["fileId"], "text": "x"}), -8, protocol.REASON_VAULT_READ_ONLY) and refused(space.link_call(link_edit["token"], "noteCreate", {"path": "x"}), -8, protocol.REASON_VAULT_READ_ONLY), "and no note is written or made by it then")
    narrowed = space.data("linkSet", {"vaultId": other_id, "linkId": link_edit["linkId"], "permissionList": []})["link"]
    check(narrowed["permissionList"] == ["read"], "a link narrowed to reading alone keeps reading")
    check(refused(space_other.call("fileMove", {"vaultId": other_id, "fileId": target["fileId"], "pathNew": "x.md"}), -3) and refused(space_other.call("moveGet", {"vaultId": other_id, "moveId": by_link["moveId"]}), -3), "another account reaches no vault of this space")
    for one in (link_read, link_edit):
        space.data("linkRemove", {"vaultId": other_id, "linkId": one["linkId"]})

    step("an agent connects")
    row = agent_row_get(resource, SERVICE_ID, agent_id)
    connected = space.data("agentConnect", protocol.connect_build(row["secret"], agent_id, clock.get()), "public")
    check(sorted(connected) == sorted(["serviceId", "agentId", "name", "region", "tableName", "bucketName", "queueUrl", "credential", "vaultList", "heartbeatSec", "timeMs"]), "agentConnect answers where everything is")
    check(connected["queueUrl"] == row["queueUrl"] and connected["serviceId"] == SERVICE_ID and connected["heartbeatSec"] == 60 and connected["credential"] is None, "its queue, its space; no credential on this machine")
    check(sorted(one["vaultId"] for one in connected["vaultList"]) == sorted([vault_id, vault_other["vaultId"]]) and set(connected["vaultList"][0]) == {"vaultId", "name", "mode", "access", "setting"}, "and the vaults bound to it, as it is told of a binding")
    check(platform.credential_ask_list[-1] == {"agentId": agent_id, "queueUrl": row["queueUrl"], "vaultIdList": [one["vaultId"] for one in connected["vaultList"]]}, "the credential is asked for this agent, its queue and those vaults")
    check(refused(space.call("agentConnect", protocol.connect_build("another-secret", agent_id, clock.get()), "public"), -8, protocol.REASON_SIGN_WRONG), "a wrong signature is refused")
    check(refused(space.call("agentConnect", protocol.connect_build(row["secret"], agent_id, clock.get() - protocol.SIGN_TIME_SLACK_MS - 1000), "public"), -8, protocol.REASON_SIGN_WRONG), "a signature of long ago is refused")
    check(refused(space.call("agentConnect", protocol.connect_build(row["secret"], "nosuchagent0", clock.get()), "public"), -8, protocol.REASON_SIGN_WRONG), "an agent that is none is refused the same way")
    check(refused(space_other.call("agentConnect", protocol.connect_build(row["secret"], agent_id, clock.get()), "public"), -8, protocol.REASON_SIGN_WRONG), "an agent connects at its own space alone")

    step("an agent that does not answer; the agent away")
    space.data("vaultSet", {"vaultId": vault_other["vaultId"], "setting": {"isEditable": True}})
    stub.stop()
    # it said how it is a moment ago, and takes no task any more: a write waits for it, then gives up
    wait_sec = resource["config"]["wait"]["agentSec"]
    resource["config"]["wait"]["agentSec"] = 0.5
    answer = space.call("noteWrite", {"vaultId": vault_other["vaultId"], "fileId": target["fileId"], "text": "never written\n"})
    resource["config"]["wait"]["agentSec"] = wait_sec
    check(refused(answer, -4, protocol.REASON_AGENT_TIMEOUT) and not [key for key in bucket.object_by_key if "/write/" in key], "a write its agent did not answer in time is given up (-4 agentTimeout): its text leaves the bucket, so an agent that takes the task up later writes nothing")
    clock.offset_ms += (protocol.AGENT_AWAY_SEC + 5) * 1000
    answer = space.call("noteWrite", {"vaultId": vault_other["vaultId"], "fileId": target["fileId"], "text": "never written\n"})
    check(refused(answer, -4, protocol.REASON_AGENT_AWAY) and refused(space.call("noteCreate", {"vaultId": vault_other["vaultId"], "path": "Never"}), -4, protocol.REASON_AGENT_AWAY) and not [key for key in bucket.object_by_key if "/write/" in key], "nothing is written or made while the agent is away (-4 agentAway), and no text is put anywhere")
    check(space.data("vaultGet", {"vaultId": vault_id})["vault"]["isAgentOnline"] is False, "an agent not heard of for a while is away")
    found = space.data("fileSearch", {"vaultId": vault_id, "query": "BOOKS/the"})
    check(found["source"] == "table" and found["reason"] == protocol.REASON_AGENT_AWAY and [one["file"]["path"] for one in found["hitList"]] == ["Books/The Pragmatic Programmer.md"] and found["hitList"][0]["markList"] == [[0, 9]], "paths are then found by their beginning, from the table")
    check(space.data("fileSearch", {"vaultId": vault_id, "query": "the pra"})["hitList"] == [], "a part in the middle is not found by the table")
    check(refused(space.call("fileSearch", {"vaultId": vault_id, "query": "needle", "mode": "content"}), -4, protocol.REASON_AGENT_AWAY), "a text inside notes is not found without the agent (-4 agentAway)")
    manual = space.data("fileGet", {"vaultId": vault_id, "path": "attachments/manual.txt"})["file"]
    check(space.data("fileUrlGet", {"vaultId": vault_id, "fileIdList": [manual["fileId"], picture["fileId"]]})["urlByFileId"][manual["fileId"]]["code"] == -4, "a file never staged has no address while the agent is away; one staged before has")
    check(refused(space.call("vaultScan", {"vaultId": vault_id}), -4, protocol.REASON_AGENT_AWAY), "a scan is not started")
    found = space.data("fileSearch", {"vaultId": vault_id, "query": "boo", "kind": "dir"})
    check(found["source"] == "table" and [one["file"]["path"] for one in found["hitList"]] == ["Books"], "folders by the beginning of their path, from the table")
    space.data("vaultSet", {"vaultId": vault_other["vaultId"], "setting": {"isEditable": True}})
    check(refused(space.call("fileMove", {"vaultId": vault_other["vaultId"], "fileId": target["fileId"], "pathNew": "Notes on search.md"}), -4, protocol.REASON_AGENT_AWAY), "nothing is moved while the agent is away (-4 agentAway)")
    changed = space.data("vaultSet", {"vaultId": vault_id, "name": "Notes"})
    check(changed["vault"]["name"] == "Notes" and changed["isAgentTold"] is False and changed["agentMessage"], "a change is written all the same, and the answer says the agent was not told")
    check(space.data("noteGet", {"vaultId": vault_id, "path": "Reading list.md"})["text"].startswith("---"), "a note is read without the agent")
    health = space.event("health")["data"]
    check(health["health"] == "degraded" and "raspi 5" in health["message"] and {one["kind"] for one in health["resourceList"]} == {"agent", "vault"}, "the health of the space says which agent is away")

    step("a vault bound to another agent")
    agent_second = space.data("agentCreate", {"name": "second"})["agent"]["agentId"]
    stub = stub_start(resource, SERVICE_ID, agent_id)
    stub_second = stub_start(resource, SERVICE_ID, agent_second)
    check(refused(space.call("agentRemove", {"agentId": agent_id}), -8, "vaultBound"), "an agent with vaults bound to it is not removed")
    bound = space.data("vaultBind", {"vaultId": vault_id, "agentId": agent_second, "access": {"kind": "mount", "path": "notes", "mountName": "nas-data"}})
    check(bound["vault"]["agentId"] == agent_second and bound["vault"]["access"] == {"kind": "mount", "path": "notes", "mountName": "nas-data"} and bound["isAgentTold"], "the vault is bound to the second agent, reached another way")
    check(op_list_of(stub)[-2:] == [protocol.OP_VAULT_UNBIND, protocol.OP_CREDENTIAL_REFRESH] and vault_id not in stub.vault_by_id, "the agent it was bound to lets it go")
    check(op_list_of(stub_second) == [protocol.OP_CREDENTIAL_REFRESH, protocol.OP_VAULT_BIND] and vault_id in stub_second.vault_by_id, "the agent it is bound to now takes it up")
    check(space.data("noteGet", {"vaultId": vault_id, "path": "Reading list.md"})["linkList"][0]["dstFile"], "what the table holds of the vault stayed")

    step("a vault removed, an agent removed, the space removed")
    removed = space.data("vaultRemove", {"vaultId": vault_id})
    check(removed["vaultId"] == vault_id and removed["rowRemovedCount"] > 190, "vaultRemove says how many rows went")
    check(table.query_all(protocol.pk_vault(vault_id)) == [] and not [key for key in bucket.object_by_key if f"/{vault_id}/" in key], "nothing of the vault is left in the table or the bucket")
    check(refused(space.link_call(link["token"], "vaultGet"), -8, "linkUnknown") and space.data("spaceGet")["vaultList"][0]["vaultId"] == vault_other["vaultId"], "its links are gone with it; the other vault stays")
    check(op_list_of(stub_second)[-2:] == [protocol.OP_VAULT_UNBIND, protocol.OP_CREDENTIAL_REFRESH], "its agent was told to let it go")

    step("a removal that does not finish in one request goes on when asked again")
    import remote_space

    vault_other_id = vault_other["vaultId"]
    budget_kept = remote_space.REMOVE_BUDGET_JOB_SEC
    remote_space.REMOVE_BUDGET_JOB_SEC = -1
    try:
        answer = space.call("vaultRemove", {"vaultId": vault_other_id})
    finally:
        remote_space.REMOVE_BUDGET_JOB_SEC = budget_kept
    held = table.get(protocol.pk_space(SERVICE_ID), protocol.sk_vault(vault_other_id))
    check(refused(answer, -4, "removeUnfinished") and held is not None and held.get("isRemoving") and held.get("agentId") == "", "out of time it says so; the vault's row stays, marked as being removed and bound to no agent")
    check(space.data("spaceGet")["vaultList"] == [] and refused(space.call("vaultGet", {"vaultId": vault_other_id}), -3), "a vault being removed is no vault any more to a page")
    check(space.data("vaultRemove", {"vaultId": vault_other_id})["vaultId"] == vault_other_id and table.get(protocol.pk_space(SERVICE_ID), protocol.sk_vault(vault_other_id)) is None, "asked again, the removal ends, its row last")

    queue_url = agent_row_get(resource, SERVICE_ID, agent_second)["queueUrl"]
    stub_second.stop()
    check(space.data("agentRemove", {"agentId": agent_second}) == {} and queue_url not in platform.queue_by_url and table.query_all(protocol.pk_agent(agent_second)) == [], "an agent removed: its queue, what it said of itself, its row")
    stub.stop()
    check(space.hook("onDestroy")["code"] == 0 and space_other.hook("onDestroy")["code"] == 0, "onDestroy is answered")
    check(table.row_by_key == {} and bucket.object_by_key == {} and platform.queue_by_url == {}, "nothing is left: no row, no object, no queue")

    step("the template terminated")
    for case in (SpaceCase(provider, "space0000003"), SpaceCase(provider, "space0000004")):
        case.hook("onCreate")
        case.data("agentCreate", {"name": "a"})
    cleared = provider.handle({"kind": "service", "op": "clear"})["data"]
    check(cleared == {"isSupported": True, "removedCount": 2} and table.row_by_key == {} and platform.queue_by_url == {}, "clear removes every space with its queues")


def address_of(url):
    """an address of the bucket without the mark that makes each one differ (as a signature of s3 does)."""
    return str(url).split("?")[0]


def stage_key_of(protocol, vault_id, file):
    return protocol.stage_key(vault_id, file["fileId"], file["mtimeMs"], file["size"])


# ------------------------------------------------------------------- policy


def test_policy():
    path_local_add(config_load())
    import remote_protocol as protocol
    from remote_platform_aws import PlatformAws, queue_arn_of_url, session_policy_build

    step("the session policy of the credential of an agent")
    queue_arn = queue_arn_of_url("https://sqs.us-east-1.amazonaws.com/123456789012/alice-2026-obsidian-remote--agent-agent0000001", "us-east-1", "123456789012")
    check(queue_arn == "arn:aws:sqs:us-east-1:123456789012:alice-2026-obsidian-remote--agent-agent0000001", "the arn of a queue is read from its address")
    policy = session_policy_build("us-east-1", "123456789012", "alice--data", "alice--content", queue_arn, "agent0000001", ["vault0000001", "vault0000002"])
    queue, table, objects, listing = policy["Statement"]
    check(queue == {"Effect": "Allow", "Action": "sqs:*", "Resource": queue_arn}, "its own queue (what it may do with it is said by the role)")
    check(table["Condition"] == {"ForAllValues:StringEquals": {"dynamodb:LeadingKeys": ["a#agent0000001", "v#vault0000001", "v#vault0000002"]}}, "the table by its leading keys: its own partition and those of the two vaults")
    check(table["Resource"] == "arn:aws:dynamodb:us-east-1:123456789012:table/alice--data" and "index" not in json.dumps(table), "the table itself, no index")
    check(objects["Resource"] == ["arn:aws:s3:::alice--content/*/vault0000001/*", "arn:aws:s3:::alice--content/*/vault0000002/*"], "the objects of the two vaults, notes and files on their way")
    check(listing == {"Effect": "Allow", "Action": "s3:ListBucket", "Resource": "arn:aws:s3:::alice--content"}, "the keys of the bucket listed (an object that is not there is answered as missing)")
    check(len(session_policy_build("us-east-1", "123456789012", "t", "b", queue_arn, "agent0000001", [])["Statement"]) == 2, "an agent without a vault reaches no object")
    many = session_policy_build("us-east-1", "123456789012", "wwf971-2026-obsidian-remote--data", "wwf971-2026-obsidian-remote--content", queue_arn, "agent0000001", [protocol.id_make() for _ in range(12)])
    length = len(json.dumps(many, separators=(",", ":")))
    check(length < 2048, f"the policy of an agent with 12 vaults is {length} characters: under the 2048 sts takes")

    step("what a provider on aws hands sts and sqs")

    class Sts:
        def assume_role(self, **params):
            import datetime

            self.params = params
            return {"Credentials": {"AccessKeyId": "ASIA", "SecretAccessKey": "secret", "SessionToken": "token", "Expiration": datetime.datetime.fromtimestamp(2000000000, datetime.timezone.utc)}}

    class Sqs:
        def create_queue(self, **params):
            self.params = params
            return {"QueueUrl": f"https://sqs.us-east-1.amazonaws.com/123456789012/{params['QueueName']}"}

    sts, sqs = Sts(), Sqs()
    platform = PlatformAws(sqs, sts, "us-east-1", "123456789012", "alice--data", "alice--content", "alice--agent-", "arn:aws:iam::123456789012:role/alice--agent-role", "alice", {"retentionSec": 86400, "visibilitySec": 120})
    url = platform.queue_make("agent0000001")
    check(sqs.params["QueueName"] == "alice--agent-agent0000001" and sqs.params["Attributes"]["ReceiveMessageWaitTimeSeconds"] == "20" and sqs.params["tags"]["name-prefix"] == "alice" and not sqs.params["QueueName"].endswith(".fifo"), "the queue of an agent: a standard queue named by the prefix and the agent, read by long polling, tagged")
    credential = platform.credential_issue("agent0000001", url, ["vault0000001"])
    check(credential == {"accessKeyId": "ASIA", "secretAccessKey": "secret", "sessionToken": "token", "expireMs": 2000000000000}, "the credential as an agent reads it")
    check(sts.params["RoleArn"].endswith("alice--agent-role") and sts.params["DurationSeconds"] == 3600 and json.loads(sts.params["Policy"])["Statement"][0]["Resource"].endswith("alice--agent-agent0000001"), "the role of the agents assumed for an hour, narrowed by the session policy")
    check(platform.place_get() == {"region": "us-east-1", "tableName": "alice--data", "bucketName": "alice--content"}, "where the table and the bucket are")


# ---------------------------------------------------------------- subsystem


def test_subsystem():
    from aws_utils.remote_local_util import QueueRunner, claims_local_build, sub_module_load

    import remote_protocol as protocol

    config = config_load()
    provider, resource = provider_local_make(config, api_url=API_URL, bucket_url_base=URL_BASE)
    subsystem_local = sub_module_load(DIR_AWS_OA / "_doc_page_service", "service_store_local")
    runner = QueueRunner()
    subsystem, _db = subsystem_local.subsystem_local_make(runner=runner)
    template_name, template, use = template_local_build(config)
    subsystem_local.template_register_local(subsystem, template_name, provider.handle, template, dict(use, audience="member", roleList=[ROLE_PRODUCT]))
    claims = claims_local_build(USER_ID, [ROLE_PRODUCT])
    claims_other = claims_local_build(USER_ID_OTHER, [ROLE_PRODUCT])
    claims_plain = claims_local_build("local0000plain00", [])

    def ask(method, path, args, who=claims):
        return subsystem.request(method, path, args if method == "GET" else {}, args if method == "POST" else {}, who, {})[1]

    def api(name, params=None, who=claims, target=None):
        return ask("POST", "/api/call", {"target": target or {"templateName": template_name}, "api": name, "params": params or {}}, who)

    def public(service_id, name, params):
        return subsystem.request("POST", "/public/api/call", {}, {"serviceId": service_id, "api": name, "params": params}, None, {})[1]

    step("a space is one per account, for who holds the role of the product")
    check(refused(ask("POST", "/instance/create", {"templateName": template_name}, claims_plain), -8) or refused(ask("POST", "/instance/create", {"templateName": template_name}, claims_plain), -3), "an account without the role makes no space")
    made = ask("POST", "/instance/create", {"templateName": template_name})
    service_id = made["data"]["instance"]["serviceId"]
    check(made["code"] == 0 and made["data"]["instance"]["name"] == "Space", "an account with the role makes its space, named by what the service calls one")
    check(ask("POST", "/instance/create", {"templateName": template_name})["code"] == -10, "a second one is refused: one per account")
    service_id_other = ask("POST", "/instance/create", {"templateName": template_name}, claims_other)["data"]["instance"]["serviceId"]
    check(api("spaceGet")["data"]["vaultList"] == [], "a page names the template, and the subsystem answers the one space of the account")

    step("a call as a page, and another account")
    agent_id = api("agentCreate", {"name": "raspi"})["data"]["agent"]["agentId"]
    stub = stub_start(resource, service_id, agent_id)
    vault_id = api("vaultCreate", {"name": "Notes", "agentId": agent_id, "access": {"kind": "mount", "path": "/vault"}})["data"]["vault"]["vaultId"]
    check(api("noteGet", {"vaultId": vault_id, "path": "Welcome.md"})["data"]["text"].startswith("# Welcome"), "a note is read through the subsystem")
    check(api("spaceGet", who=claims_other)["data"]["agentList"] == [] and refused(api("vaultGet", {"vaultId": vault_id}, claims_other), -3), "another account has its own space, and reaches nothing of this one")
    check(api("vaultGet", {"vaultId": vault_id}, claims_other, {"serviceId": service_id})["code"] == -3, "nor by naming the instance of this account")
    check(refused(api("linkCall", {"token": "0" * 24, "api": "vaultGet"}), -8), "an api answered to anybody is not answered to a page")
    check(api("vaultGet", {})["code"] == -1, "a parameter that is missing is refused by the subsystem, against the declaration")
    call_secret = ask("POST", "/api/call", {"target": {"serviceId": service_id}, "api": "agentCall", "params": {"agentId": agent_id, "op": protocol.OP_LOCATION_SET, "params": {"name": "nas", "host": "h", "share": "s", "user": "u"}}, "secret": {"password": PASSWORD}})
    check(call_secret["code"] == 0 and stub.password_seen == PASSWORD, "the secret of a call reaches the agent through the subsystem")

    step("a call as anybody: a link, an agent")
    link = api("linkCreate", {"vaultId": vault_id, "expire": "none"})["data"]["link"]
    service_of_key, token = link["key"].split(".")
    check(service_of_key == service_id, "the key of a link names the instance to ask")
    check(public(service_id, "linkCall", {"token": token, "api": "noteGet", "params": {"path": "Welcome.md"}})["data"]["file"]["name"] == "Welcome.md", "whoever holds the link reads a note without an account")
    check(refused(public(service_id_other, "linkCall", {"token": token, "api": "vaultGet"}), -8, "linkUnknown"), "asked at the space of another account, the link is none")
    check(refused(public(service_id, "spaceGet", {}), -8), "an api of the account is not answered to anybody")
    row = agent_row_get(resource, service_id, agent_id)
    connected = public(service_id, "agentConnect", protocol.connect_build(row["secret"], agent_id, int(time.time() * 1000)))
    check(connected["code"] == 0 and [one["vaultId"] for one in connected["data"]["vaultList"]] == [vault_id], "an agent connects without an account, by its signature")
    check(refused(public(service_id, "agentConnect", protocol.connect_build("x", agent_id, int(time.time() * 1000))), -8, protocol.REASON_SIGN_WRONG), "and is refused by a wrong one")

    step("vaultRemove as a job")
    answer = api("vaultRemove", {"vaultId": vault_id})
    job_id = answer["data"]["job"]["jobId"]
    check(answer["code"] == 0 and api("vaultGet", {"vaultId": vault_id})["code"] == 0, "vaultRemove answers a job at once; the vault is there until the job runs")
    runner.run_all()
    job = ask("GET", "/job/get", {"serviceId": service_id, "jobId": job_id})["data"]["job"]
    check(job["status"] == "done" and job["result"]["code"] == 0 and job["result"]["data"]["vaultId"] == vault_id, "the job ended with what was removed as its answer")
    check(refused(api("vaultGet", {"vaultId": vault_id}), -3) and resource["table"].query_all(protocol.pk_vault(vault_id)) == [], "the vault and its rows are gone")

    step("the space removed with its instance")
    stub.stop()
    check(ask("POST", "/instance/delete", {"serviceId": service_id})["code"] == 0, "the instance is deleted")
    check(resource["table"].query_all(protocol.pk_space(service_id)) == [] and resource["platform"].queue_by_url == {}, "nothing of the space is left: no row, no queue")


# -------------------------------------------------------------------- agent


def move_real_check(space, protocol, vault_id, dir_vault):
    """a note others link to by its name, renamed by the real agent: their links written anew on the
    disk, its backlinks found by the same id. skipped while the agent has no move."""
    from agent_loop import Agent

    if protocol.OP_FILE_MOVE not in Agent.OP_TABLE:
        print("  [skip] the agent has no move yet: a move by the real agent is not tried")
        return
    step("a note renamed by the real agent, the links to it written anew")
    target = space.data("fileGet", {"vaultId": vault_id, "path": "Notes on search.md"})["file"]
    backlink_before = space.data("backlinkList", {"vaultId": vault_id, "fileId": target["fileId"]})["linkList"]
    check(refused(space.call("fileMove", {"vaultId": vault_id, "fileId": target["fileId"], "pathNew": "Search notes.md"}), -8, protocol.REASON_VAULT_READ_ONLY), "the vault is read only when it is made: nothing is moved")
    space.data("vaultSet", {"vaultId": vault_id, "setting": {"isEditable": True}})
    plan = space.data("fileMove", {"vaultId": vault_id, "fileId": target["fileId"], "pathNew": "Archive/Search notes.md", "isDryRun": True})["plan"]
    pending = [one for one in plan["linkList"] if not one.get("isOwn")]
    check(len(pending) == len(backlink_before) > 0 and all(one["state"] == protocol.LINK_PENDING for one in pending) and plan["folderNewList"] == ["Archive"], "a dry run: every link to it is to be written anew (its name changes), a folder to make")
    moved = space.data("fileMove", {"vaultId": vault_id, "fileId": target["fileId"], "pathNew": "Archive/Search notes.md"})
    time_end = time.time() + 60
    while True:
        move = space.data("moveGet", {"vaultId": vault_id, "moveId": moved["moveId"]})["move"]
        if move["state"] in (protocol.MOVE_DONE, protocol.MOVE_FAILED):
            break
        if time.time() > time_end:
            raise TestFail(f"the move did not end within 60 s: {move['state']}")
        time.sleep(0.2)
    check(move["state"] == protocol.MOVE_DONE and all(one["state"] in (protocol.LINK_DONE, protocol.LINK_UNCHANGED) for one in move["linkList"]), "the move ends, every link written anew: " + json.dumps(move.get("countByState")))
    check((dir_vault / "Archive" / "Search notes.md").is_file() and not (dir_vault / "Notes on search.md").exists(), "the file lies at its new path on the disk")
    check("[[Search notes]]" in (dir_vault / "Books" / "Designing Data-Intensive Applications.md").read_text(encoding="utf-8"), "a note naming it is written anew on the disk")
    check(space.data("fileGet", {"vaultId": vault_id, "fileId": target["fileId"]})["file"]["path"] == "Archive/Search notes.md", "the table has it at its new path, with its id")
    time_end = time.time() + 30
    while True:
        backlink_after = space.data("backlinkList", {"vaultId": vault_id, "fileId": target["fileId"]})["linkList"]
        if len(backlink_after) == len(backlink_before) and all(one["raw"] == "Search notes" for one in backlink_after):
            break
        if time.time() > time_end:
            raise TestFail(f"its backlinks were not written anew within 30 s: {[one['raw'] for one in backlink_after]}")
        time.sleep(0.2)
    check(True, "its backlinks are found by its id, written anew in the table")


def write_real_check(space, protocol, resource, vault_id, dir_vault):
    """a note written and a note made by the real agent: on the disk, in the table, in its index."""
    from agent_loop import Agent

    if protocol.OP_NOTE_WRITE not in Agent.OP_TABLE:
        print("  [skip] the agent writes no note yet: a write by the real agent is not tried")
        return
    step("a note written, and a note made, by the real agent")
    note = space.data("noteGet", {"vaultId": vault_id, "path": "Reading list.md"})
    text_new = note["text"] + "\nA word from a page: kumquat-55, and [[From a page]].\n"
    written = space.data("noteWrite", {"vaultId": vault_id, "fileId": note["file"]["fileId"], "text": text_new, "hashBase": note["file"]["hash"]})
    check(written["isChanged"] is True and (dir_vault / "Reading list.md").read_text(encoding="utf-8") == text_new, "the note is written on the disk")
    again = space.data("noteGet", {"vaultId": vault_id, "fileId": note["file"]["fileId"]})
    check(again["text"] == text_new and again["file"]["hash"] == written["file"]["hash"] != note["file"]["hash"] and any(one["raw"] == "From a page" and one["dst"] == "" for one in written["linkList"]), "noteGet reads it from the bucket with its new hash; its links were parsed again")
    found = space.data("fileSearch", {"vaultId": vault_id, "query": "kumquat-55", "mode": "content"})
    check([one["file"]["path"] for one in found["hitList"]] == ["Reading list.md"], "the index of the agent finds its new text")
    check(not [key for key in resource["bucket"].object_by_key if "/write/" in key], "the text that waited in the bucket is gone")
    (dir_vault / "Reading list.md").write_text(text_new + "A line written at home.\n", encoding="utf-8")
    answer = space.call("noteWrite", {"vaultId": vault_id, "fileId": note["file"]["fileId"], "text": text_new + "A line from the page.\n", "hashBase": written["file"]["hash"]})
    check(refused(answer, -2, protocol.REASON_NOTE_CHANGED) and (dir_vault / "Reading list.md").read_text(encoding="utf-8").endswith("A line written at home.\n"), "the note changed at home since it was read: -2 noteChanged, the disk untouched")
    fresh = space.data("noteGet", {"vaultId": vault_id, "fileId": note["file"]["fileId"]})
    check(fresh["text"].endswith("A line written at home.\n") and fresh["file"]["hash"] == answer["data"]["file"]["hash"], "and the page reads what the disk holds now, with the hash the refusal answered")
    made = space.data("noteCreate", {"vaultId": vault_id, "path": "Inbox/From a page", "text": "# From a page\n\nSee [[Welcome]].\n"})
    check(made["file"]["path"] == "Inbox/From a page.md" and (dir_vault / "Inbox" / "From a page.md").read_text(encoding="utf-8") == "# From a page\n\nSee [[Welcome]].\n" and [one["path"] for one in made["folderNewList"]] == ["Inbox"], "a note made on the disk, with the folder of its path")
    back = space.data("backlinkList", {"vaultId": vault_id, "fileId": made["file"]["fileId"]})["linkList"]
    check([one["srcFile"]["path"] for one in back] == ["Reading list.md"] and space.data("fileSearch", {"vaultId": vault_id, "query": "box/from"})["hitList"][0]["file"]["fileId"] == made["file"]["fileId"], "the link that named it before it was there finds it now; the index finds it by its path")
    folder = space.data("folderCreate", {"vaultId": vault_id, "path": "Inbox/Later"})
    check(folder["file"]["kind"] == "dir" and (dir_vault / "Inbox" / "Later").is_dir() and refused(space.call("folderCreate", {"vaultId": vault_id, "path": "inbox"}), -8, protocol.REASON_TARGET_EXISTS), "a folder made on the disk; one that is there is refused")


def test_agent():
    import urllib.request  # noqa: F401

    import remote_protocol as protocol

    step("a real agent of this process on the sample vault")
    provider, resource = provider_local_make(config_load(), api_url=API_URL, bucket_url_base=URL_BASE)
    space = SpaceCase(provider)
    space.hook("onCreate")
    agent_id = space.data("agentCreate", {"name": "this-machine"})["agent"]["agentId"]
    dir_home = Path(tempfile.mkdtemp(prefix="obsidian-remote-test-"))
    agent = None
    try:
        agent = agent_real_start(resource, agent_row_get(resource, SERVICE_ID, agent_id), dir_home / "agent", label="the agent of test.py")
        if agent is None:
            print("  [skip] the real agent cannot run with this python: the item agent is skipped")
            return
        time_end = time.time() + 20
        while not space.data("spaceGet")["agentList"][0]["isOnline"]:
            if time.time() > time_end:
                raise TestFail("the agent did not say how it is within 20 s")
            time.sleep(0.1)
        state = space.data("spaceGet")["agentList"][0]["state"]
        check(isinstance(state.get("capability"), dict) and isinstance(state.get("vaultList"), list) and state.get("timeMs"), "the agent says how it is: its capabilities, its vaults")
        check(isinstance(space.data("agentCall", {"agentId": agent_id, "op": protocol.OP_AGENT_INFO}), dict), "agentInfo is answered through the queue")
        dir_vault = vault_write(dir_home / "vault")
        listed = space.data("agentCall", {"agentId": agent_id, "op": protocol.OP_DIR_LIST, "params": {"access": {"kind": "mount", "path": str(dir_home)}, "path": "vault"}})
        check({"name": "Welcome.md", "isDir": False} in [{"name": one["name"], "isDir": one["isDir"]} for one in listed["entryList"]] and listed.get("hasObsidian") is True, "dirList looks around a folder of its machine, and says it holds a vault of Obsidian")
        made = space.data("vaultCreate", {"name": "Sample vault", "agentId": agent_id, "access": {"kind": "mount", "path": str(dir_vault)}})
        vault_id = made["vault"]["vaultId"]
        check(made["isAgentTold"] is True, "the agent was told of the vault" + (f" ({made['agentMessage']})" if made.get("agentMessage") else ""))
        time_end = time.time() + 90
        while True:
            vault_state = space.data("vaultGet", {"vaultId": vault_id})["vault"].get("state") or {}
            scan = vault_state.get("scan") or {}
            if scan.get("state") == protocol.SCAN_FAILED:
                raise TestFail(f"the scan failed: {scan.get('message')}")
            if scan.get("state") == protocol.SCAN_IDLE and vault_state.get("timeScanLastMs"):
                break
            if time.time() > time_end:
                raise TestFail(f"the scan did not end within 90 s: {scan}")
            time.sleep(0.2)
        count = vault_state["count"]
        # count.file: every file that is no folder, the notes among them; count.note: the notes
        check(count["note"] == 36 and count["file"] == 39 and count["linkUnresolved"] >= 1, f"the scan ended: {count['file']} files, {count['note']} of them notes, {count['link']} links, {count['linkUnresolved']} not found")
        root = [one["name"] for one in space.data("dirList", {"vaultId": vault_id})["fileList"]]
        check(".obsidian" not in root and ".trash" not in root and {"Welcome.md", "研究", "日本語", "attachments"} <= set(root), "the table lists the root, without what a scan leaves out")
        note = space.data("noteGet", {"vaultId": vault_id, "path": "Welcome.md"})
        check(note["text"].startswith("# Welcome") and note["file"]["isKept"] is True, "the text of a note is read from the bucket")
        by_raw = {one["raw"]: one for one in note["linkList"]}
        check(by_raw["Reading list"]["dstFile"]["path"] == "Reading list.md" and by_raw["Projects/Home server"]["alias"] == "the home server project" and by_raw["研究/机器学习笔记"]["dstFile"]["name"] == "机器学习笔记.md", "its links are found: by name, by path with an alias, with Chinese names")
        check(by_raw["Ideas for 2027"]["dst"] == "" and by_raw["attachments/diagram.png"]["dstFile"]["kind"] == "file", "a link whose target is not there has none; an embed names the picture")
        by_name = space.data("noteGet", {"vaultId": vault_id, "path": "研究/深度学习/反向传播.md"})["linkList"][0]
        check(by_name["dstFile"]["path"] == "研究/机器学习笔记.md", "a link by a name alone is found anywhere in the vault, as Obsidian finds it")
        welcome = note["file"]
        back = space.data("backlinkList", {"vaultId": vault_id, "fileId": welcome["fileId"]})["linkList"]
        check(len(back) >= 23 and any(one["srcFile"]["path"] == "A long note.md" for one in back), f"the backlinks of Welcome ({len(back)})")
        found = space.data("fileSearch", {"vaultId": vault_id, "query": "ks/the pra"})
        check(found["source"] == "agent" and [one["file"]["path"] for one in found["hitList"]] == ["Books/The Pragmatic Programmer.md"], "the whoosh index finds a part in the middle of a path, char by char")
        found = space.data("fileSearch", {"vaultId": vault_id, "query": "习/反"})
        check([one["file"]["path"] for one in found["hitList"]] == ["研究/深度学习/反向传播.md"], "also across a slash of a Chinese path")
        found = space.data("fileSearch", {"vaultId": vault_id, "query": "needle-042", "mode": "content"})
        check(found["hitList"] and found["hitList"][0]["file"]["path"] == "A long note.md" and found["hitList"][0].get("lineList"), "and a text inside a note, with its line")
        picture = space.data("fileGet", {"vaultId": vault_id, "path": "attachments/diagram.png"})["file"]
        url = space.data("fileUrlGet", {"vaultId": vault_id, "fileIdList": [picture["fileId"]]})["urlByFileId"][picture["fileId"]]["url"]
        check(resource["bucket"].get(address_of(url)[len(URL_BASE) + 1:]) == png_build(), "a picture is uploaded by the agent, byte for byte")
        (dir_vault / "New note.md").write_text("# New note\n\nNames [[Ideas for 2027]] and [[Welcome]].\n", encoding="utf-8")
        (dir_vault / "Ideas for 2027.md").write_text("# Ideas for 2027\n", encoding="utf-8")
        space.data("vaultScan", {"vaultId": vault_id})
        time_end = time.time() + 60
        while True:
            try:
                ideas = space.data("fileGet", {"vaultId": vault_id, "path": "Ideas for 2027.md"})["file"]
                if space.data("backlinkList", {"vaultId": vault_id, "fileId": ideas["fileId"]})["linkList"].__len__() == 2:
                    break
            except TestFail:
                pass
            if time.time() > time_end:
                raise TestFail("the new notes were not written to the table within 60 s of a scan")
            time.sleep(0.3)
        check(True, "a second scan writes what is new: the note that appeared, and the link of Welcome that names it now")
        move_real_check(space, protocol, vault_id, dir_vault)
        write_real_check(space, protocol, resource, vault_id, dir_vault)
        removed = space.data("vaultRemove", {"vaultId": vault_id})
        check(removed["rowRemovedCount"] > 190 and resource["table"].query_all(protocol.pk_vault(vault_id)) == [], "the vault removed leaves no row")
    finally:
        if agent is not None:
            agent.stop()
        shutil.rmtree(dir_home, ignore_errors=True)


ITEM_DICT = {"script": test_script, "policy": test_policy, "subsystem": test_subsystem, "agent": test_agent}


def main():
    parser = argparse.ArgumentParser(description="test the provider of obsidian-remote on this machine")
    parser.add_argument("item", nargs="?", choices=sorted(ITEM_DICT), help="one item; absent: every item")
    parser.add_argument("--clean", action="store_true", help="nothing to clean: no item makes anything on aws")
    args = parser.parse_args()
    if args.clean:
        print("nothing to clean: the test makes nothing on aws")
        return 0
    # the modules of the provider and of the protocol, by their top level names
    path_local_add(config_load())
    try:
        for name in ([args.item] if args.item else ["script", "policy", "subsystem", "agent"]):
            ITEM_DICT[name]()
    except TestFail as error:
        print(f"\nFAILED: {error}")
        return 1
    print(f"\nall {check_count()} checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
