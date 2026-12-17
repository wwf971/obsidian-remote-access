# the logic of a space of obsidian-remote: everything one account has here (its agents,
# its vaults), and what a page asks of it. it knows no platform and no service layer: it
# works on the Table and Bucket interface of remote_cloud.py and on a platform adapter
# for what only a platform has (the queue of an agent, the credential of an agent).
# design: @doc/obsidian-remote-backend.md; the rows and the apis: @doc/obsidian-remote-data.md.
#
# START READING HERE.
#
#   Space(table, bucket, platform, config, service_id, owner_id, time_ms, time_text)
#     one object per call of a page (or of anybody): the space of the instance service_id.
#
#   what the provider answers itself, from the table and the bucket alone (aws-managed vaults):
#     dir_list        gsi2: what a folder holds
#     file_get        the row, or gsi1 by the key of a path
#     note_get        the row, its text from the bucket, its links with their targets
#     backlink_list   gsi1: the links that name a file, with the notes they are written in
#   what it asks the agent of the vault (agent_ask: a signed task into its queue, the row of
#   its result read until it is there):
#     file_search     the whoosh index of the agent (folders alone: kind dir); by the beginning
#                     of a path from gsi1 while the agent is away
#     file_url_get    bytes the bucket does not hold yet, uploaded by the agent (fileStage)
#     agent_call      management: places, mounts, looking around
#     vault_create / vault_set / vault_bind / vault_scan      the agent told what changed
#   what changes a vault (one in editable mode, setting.isEditable; else -8 vaultReadOnly):
#     file_move       a file moved or renamed by its agent, the links to it written anew; a dry
#                     run answers the plan alone. how it goes: move_get (the row move#{moveId}
#                     the agent writes)
#     note_write      a note written whole by its agent (-2 noteChanged when the disk holds another
#                     note than the page read); note_create, folder_create: a note, a folder made.
#                     each is answered when the agent has done it. the text of a write goes to the
#                     agent through the bucket (text_stage), never in a task
#   what anybody asks:
#     link_call       a reading api, by a public link of a vault; the changing apis by a link
#                     that gives edit, of a vault that is editable
#     agent_connect   an agent, signed with its secret: where its queue, the table and the
#                     bucket are, the vaults bound to it, a credential for an hour
#
# a refusal is SpaceError(code, message, data): -1 a bad request, -2 a conflict (data.reason
# noteChanged), -3 not found, -4 not ready (data.reason agentAway | agentTimeout | scanRunning),
# -8 refused, -10 over a limit.
#
# platform (remote_platform_aws.PlatformAws; in memory: ../remote_store_local.py):
#   queue_make(agent_id) -> queue url          queue_remove(queue_url)
#   queue_get(queue_url) -> a Queue (send)
#   credential_issue(agent_id, queue_url, vault_id_list) -> { accessKeyId, secretAccessKey, sessionToken, expireMs } | None
#   place_get() -> { region, tableName, bucketName }

import gzip
import mimetypes
import time
from concurrent.futures import ThreadPoolExecutor

from public_link_util import LinkBook, LinkRefusal
from remote_protocol import (
    ACCESS_KIND_LIST,
    ACCESS_MOUNT,
    ACCESS_SMB,
    AGENT_AWAY_SEC,
    AGENT_VERSION_WRITE,
    CODE_FAILURE,
    CODE_NOT_FOUND,
    CODE_NOT_READY,
    CODE_REFUSED,
    INDEX_CHILD,
    INDEX_PATH,
    KIND_DIR,
    KIND_NOTE,
    MODE_AWS,
    MODE_LIST,
    NOTE_WRITE_SIZE_MAX_DEFAULT,
    OP_CREDENTIAL_REFRESH,
    OP_FILE_MOVE,
    OP_FILE_SEARCH,
    OP_FILE_REFRESH,
    OP_FILE_STAGE,
    OP_FOLDER_CREATE,
    OP_MANAGE_LIST,
    OP_NOTE_CREATE,
    OP_NOTE_WRITE,
    OP_VAULT_BIND,
    OP_VAULT_SCAN,
    OP_VAULT_UNBIND,
    REASON_AGENT_AWAY,
    REASON_AGENT_OUTDATED,
    REASON_AGENT_TIMEOUT,
    REASON_LINK_READ_ONLY,
    REASON_SIGN_WRONG,
    REASON_TARGET_EXISTS,
    REASON_VAULT_READ_ONLY,
    SEARCH_CONTENT,
    SEARCH_KIND_LIST,
    SEARCH_MODE_LIST,
    SEARCH_PATH,
    SK_AGENT_PREFIX,
    SK_SPACE,
    SK_STATE,
    SK_VAULT_PREFIX,
    connect_verify,
    file_public,
    gsi_backlink_pk,
    gsi_child_pk,
    gsi_path_pk,
    id_make,
    join_token_build,
    link_public,
    note_key,
    note_path_get,
    path_key,
    path_new_why,
    path_norm,
    path_why,
    pk_agent,
    pk_space,
    pk_vault,
    secret_make,
    setting_default_get,
    sk_agent,
    sk_file,
    sk_link_prefix,
    sk_move,
    sk_task,
    sk_vault,
    stage_key,
    task_build,
    text_hash,
    version_is_before,
    write_key,
)

CODE_LIMIT = -10
# every space there is, one row each: what clear_all walks (a table is never scanned)
PK_SPACE_LIST = "space-list"

PERMISSION_READ = "read"
PERMISSION_EDIT = "edit"
# what a public link of a vault may give: reading always; edit where its owner says so, and only
# while the vault is editable
LINK_PERMISSION_LIST = [
    {"id": PERMISSION_READ, "label": "Read", "says": "the vault: its folders, its notes and files, the links between them, search"},
    {"id": PERMISSION_EDIT, "label": "Edit", "says": "write its notes, make notes and folders, move and rename its files, while the vault is editable"},
]
# what a public link of a vault asks (link_call): the reading apis; with edit, the changing ones too
LINK_API_LIST = ["vaultGet", "dirList", "fileGet", "noteGet", "backlinkList", "fileSearch", "fileUrlGet"]
LINK_API_EDIT_LIST = ["fileMove", "moveGet", "noteWrite", "noteCreate", "folderCreate"]

REASON_OP_NOT_ALLOWED = "opNotAllowed"
REASON_VAULT_BOUND = "vaultBound"
REASON_LINK_UNKNOWN = "linkUnknown"
REASON_LINK_UNAVAILABLE = "linkUnavailable"
REASON_LINK_API = "linkApiNotAllowed"
REASON_MODE_RESERVED = "modeReserved"

NAME_LENGTH_MAX = 80
PATH_LENGTH_MAX = 1000
QUERY_LENGTH_MAX = 200
HOTKEY_COUNT_MAX = 300
RESULT_POLL_SEC = 0.15
REMOVE_PAGE_SIZE = 2000
REMOVE_BATCH_SIZE = 100
REMOVE_THREAD_COUNT = 32
# how long a removal works before it answers that it is not finished (asked again, it goes on where it
# stopped): a hook of the subsystem waits 25 s; a job runs in the function, whose timeout is 300 s
REMOVE_BUDGET_HOOK_SEC = 20
REMOVE_BUDGET_JOB_SEC = 270
REASON_REMOVE_UNFINISHED = "removeUnfinished"
DIR_LIST_LIMIT_DEFAULT = 500
BACKLINK_LIMIT_DEFAULT = 200
SEARCH_LIMIT_DEFAULT = 50
# a search by path narrowed to a kind, answered by the table (the agent away): pages of gsi1 read
# until the limit is met, at most this many
SEARCH_TABLE_PAGE_MAX = 5
GZIP_MAGIC = b"\x1f\x8b"
NOTE_CONTENT_TYPE = "text/markdown; charset=utf-8"
# the keys of a setting a page may set, with the type each must have
SETTING_TYPE_BY_KEY = {
    "excludeNameList": list, "noteSuffixList": list, "isNoteKept": bool, "noteKeepSizeMax": int,
    "contentIndex": dict, "scanIntervalMin": int, "hotkey": dict, "isEditable": bool,
}
# a setting changed in these keys alone is not the agent's concern: it is not told
SETTING_KEY_PAGE_LIST = ["hotkey"]


class SpaceError(Exception):
    def __init__(self, code, message, data=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


class LinkDb:
    """the table as public_link_util.LinkBook asks it (query answers every row of a prefix)."""

    def __init__(self, table):
        self.table = table

    def get(self, pk, sk):
        return self.table.get(pk, sk)

    def query(self, pk, sk_prefix):
        return self.table.query_all(pk, sk_prefix)

    def batch_put(self, row_list):
        self.table.batch_put(row_list)

    def batch_delete(self, key_list):
        self.table.batch_delete(key_list)


def row_plain(row):
    """a row without its keys: what an answer carries of it."""
    return {key: value for key, value in (row or {}).items() if key not in ("pk", "sk")}


def text_decode(data):
    """the bytes of a note as its text (gzip when they say so)."""
    if data[:2] == GZIP_MAGIC:
        data = gzip.decompress(data)
    return data.decode("utf-8", errors="replace")


class Space:
    def __init__(self, table, bucket, platform, config, service_id, owner_id="", time_ms=None, time_text=None, time_ms_get=None, sleep=None):
        self.table = table
        self.bucket = bucket
        self.platform = platform
        self.config = config
        self.service_id = service_id
        self.owner_id = owner_id
        # the clock of the waits and of who is away: the real one (a call may wait many seconds)
        self.time_ms_get = time_ms_get or (lambda: int(time.time() * 1000))
        self.time_ms = int(time_ms if time_ms is not None else self.time_ms_get())
        self.time_text = time_text or (lambda ms: str(ms or ""))
        self.sleep = sleep or time.sleep
        self.pk = pk_space(service_id)

    # ============================================================== the space

    def create(self, name=""):
        self.table.batch_put([
            {"pk": self.pk, "sk": SK_SPACE, "serviceId": self.service_id, "ownerId": self.owner_id, "name": name or "", "timeCreatedMs": self.time_ms},
            {"pk": PK_SPACE_LIST, "sk": self.service_id, "serviceId": self.service_id, "ownerId": self.owner_id},
        ])

    def remove(self, budget_sec=REMOVE_BUDGET_HOOK_SEC):
        """everything of the space: its vaults (rows, objects, links), its agents (queues,
        rows), itself -> how many vaults and agents went. what does not fit in budget_sec is
        refused as unfinished (-4 removeUnfinished): asked again, it goes on where it stopped."""
        time_end = time.monotonic() + budget_sec
        vault_list = self.vault_row_list(is_removing_included=True)
        agent_list = self.agent_row_list()
        for vault in vault_list:
            self.vault_purge(vault, is_agent_told=True, time_end=time_end)
        for agent in agent_list:
            self.agent_purge(agent)
        self.table.batch_delete([(row["pk"], row["sk"]) for row in self.table.query_all(self.pk)] + [(PK_SPACE_LIST, self.service_id)])
        return len(vault_list) + len(agent_list)

    def space_get(self):
        state_by_agent = {}
        agent_list = []
        for row in self.agent_row_list():
            state = self.agent_state_get(row["agentId"])
            state_by_agent[row["agentId"]] = state
            agent_list.append(self.agent_public(row, state))
        vault_list = [self.vault_public(row, state_by_agent.get(row.get("agentId"))) for row in self.vault_row_list()]
        return {"agentList": agent_list, "vaultList": vault_list, "timeMs": self.time_ms_get()}

    # ================================================================= agents

    def agent_row_list(self):
        return self.table.query_all(self.pk, SK_AGENT_PREFIX)

    def agent_row_get(self, agent_id):
        row = self.table.get(self.pk, sk_agent(agent_id)) if isinstance(agent_id, str) and agent_id else None
        if row is None:
            raise SpaceError(CODE_NOT_FOUND, f"no agent {agent_id}")
        return row

    def agent_state_get(self, agent_id):
        return self.table.get(pk_agent(agent_id), SK_STATE)

    def state_is_online(self, state):
        return bool(state) and self.time_ms_get() - int(state.get("timeMs") or 0) < AGENT_AWAY_SEC * 1000

    def agent_public(self, row, state):
        return {
            "agentId": row["agentId"], "name": row.get("name") or "", "timeCreatedMs": int(row.get("timeCreatedMs") or 0),
            "isOnline": self.state_is_online(state), "timeSeenMs": int((state or {}).get("timeMs") or 0),
            "state": row_plain(state) if state else None,
        }

    def join_token_get(self, row):
        return join_token_build(self.config.get("apiUrl") or "", self.service_id, row["agentId"], row["secret"])

    def agent_create(self, name):
        name = self.name_arg(name, "name")
        if len(self.agent_row_list()) >= int(self.config["limit"]["agentCountMax"]):
            raise SpaceError(CODE_LIMIT, f"the space holds as many agents as it may ({self.config['limit']['agentCountMax']})", {"limit": "agentCountMax"})
        agent_id = id_make()
        # the queue first: an agent that has a row has a queue
        queue_url = self.platform.queue_make(agent_id)
        row = {"pk": self.pk, "sk": sk_agent(agent_id), "agentId": agent_id, "name": name, "secret": secret_make(), "queueUrl": queue_url, "timeCreatedMs": self.time_ms}
        self.table.put(row)
        return {"agent": self.agent_public(row, None), "joinToken": self.join_token_get(row)}

    def agent_set(self, agent_id, name):
        row = self.agent_row_get(agent_id)
        row["name"] = self.name_arg(name, "name")
        self.table.update(self.pk, row["sk"], {"name": row["name"]})
        return {"agent": self.agent_public(row, self.agent_state_get(agent_id))}

    def agent_join_token_get(self, agent_id):
        return {"joinToken": self.join_token_get(self.agent_row_get(agent_id))}

    def agent_remove(self, agent_id):
        row = self.agent_row_get(agent_id)
        bound_list = [vault["name"] for vault in self.vault_row_list() if vault.get("agentId") == agent_id]
        if bound_list:
            raise SpaceError(CODE_REFUSED, f"the agent still has vaults bound to it ({', '.join(bound_list)}): bind them to another agent, or remove them, first", {"reason": REASON_VAULT_BOUND})
        self.agent_purge(row)
        return {}

    def agent_purge(self, row):
        """the queue of an agent, what it said of itself and the results it wrote, its row."""
        if row.get("queueUrl"):
            self.platform.queue_remove(row["queueUrl"])
        self.partition_remove(pk_agent(row["agentId"]))
        self.table.delete(self.pk, row["sk"])

    def agent_call(self, agent_id, op, params, secret=None):
        """a management op of an agent asked by a page. what the call carries that is kept
        nowhere (secret: a password) is laid over its parameters on the way to the queue."""
        if op not in OP_MANAGE_LIST:
            raise SpaceError(CODE_REFUSED, f"a page asks an agent these ops: {', '.join(OP_MANAGE_LIST)}", {"reason": REASON_OP_NOT_ALLOWED})
        if params is not None and not isinstance(params, dict):
            raise SpaceError(CODE_FAILURE, "params is a mapping")
        params = dict(params or {}, **(secret or {}))
        return self.agent_data(self.agent_row_get(agent_id), op, params, self.config["wait"]["agentSec"])

    # ------------------------------------------------------- asking an agent

    def agent_ask(self, agent_row, op, params, wait_sec):
        """one op asked of an agent and waited for -> what it answered { code, message, data }.
        refused at once while the agent is away."""
        agent_id = agent_row["agentId"]
        self.agent_online_check(agent_row)
        task = task_build(agent_row["secret"], agent_id, op, params, self.time_ms_get())
        self.platform.queue_get(agent_row["queueUrl"]).send(task)
        time_end = time.time() + float(wait_sec)
        while True:
            row = self.table.get(pk_agent(agent_id), sk_task(task["taskId"]))
            if row is not None:
                return {"code": int(row.get("code") or 0), "message": row.get("message") or "", "data": row.get("data")}
            if time.time() >= time_end:
                raise SpaceError(CODE_NOT_READY, f"the agent {agent_row.get('name') or agent_id} did not answer in {wait_sec:g} s", {"reason": REASON_AGENT_TIMEOUT, "agentId": agent_id, "op": op})
            self.sleep(RESULT_POLL_SEC)

    def agent_online_check(self, agent_row):
        """an agent that has not said how it is for a while is away: asked nothing (-4 agentAway)."""
        agent_id = agent_row["agentId"]
        if not self.state_is_online(self.agent_state_get(agent_id)):
            raise SpaceError(CODE_NOT_READY, f"the agent {agent_row.get('name') or agent_id} is away: it has not said how it is for a while", {"reason": REASON_AGENT_AWAY, "agentId": agent_id})

    def agent_data(self, agent_row, op, params, wait_sec):
        """as agent_ask, and what the agent refused is the refusal of the call."""
        answer = self.agent_ask(agent_row, op, params, wait_sec)
        if answer["code"] != 0:
            raise SpaceError(answer["code"], answer["message"] or f"the agent refused {op}", answer.get("data"))
        return answer["data"] if isinstance(answer.get("data"), dict) else {}

    def agent_tell(self, agent_id, step_list):
        """an agent told what changed, step after step, each waited for briefly -> (is_told,
        message). an agent that is away, slow or refusing does not stop the call: what was
        written stands, and the agent settles at its next connect."""
        try:
            agent_row = self.agent_row_get(agent_id)
            for op, params in step_list:
                self.agent_data(agent_row, op, params, self.config["wait"]["tellSec"])
        except SpaceError as error:
            return False, error.message
        return True, ""

    # ================================================================= vaults

    def vault_row_list(self, is_removing_included=False):
        """the vaults of the space; a vault being removed (isRemoving) is no vault any more,
        except to what removes it."""
        return [row for row in self.table.query_all(self.pk, SK_VAULT_PREFIX) if is_removing_included or not row.get("isRemoving")]

    def vault_row_get(self, vault_id):
        row = self.table.get(self.pk, sk_vault(vault_id)) if isinstance(vault_id, str) and vault_id else None
        if row is None or row.get("isRemoving"):
            raise SpaceError(CODE_NOT_FOUND, f"no vault {vault_id}")
        return row

    def vault_bind_get(self, row):
        """a vault as an agent is told of it."""
        return {key: row.get(key) for key in ("vaultId", "name", "mode", "access", "setting")}

    def vault_public(self, row, agent_state=None, is_link=False, link_row=None):
        """a vault as a page reads it. is_link: as whoever holds a public link (link_row) reads
        it, without where it lies and which agent reaches it."""
        state = self.table.get(pk_vault(row["vaultId"]), SK_STATE)
        if agent_state is None and row.get("agentId"):
            agent_state = self.agent_state_get(row["agentId"])
        answer = {
            "vaultId": row["vaultId"], "name": row.get("name") or "", "mode": row.get("mode") or MODE_AWS,
            "timeCreatedMs": int(row.get("timeCreatedMs") or 0), "state": row_plain(state) if state else None,
            "isAgentOnline": self.state_is_online(agent_state),
        }
        setting = dict(setting_default_get(), **(row.get("setting") or {}))
        # whether the reader may change the vault: the owner, while it is editable; a link, while it
        # is editable AND the link gives edit
        answer["isEditable"] = bool(setting.get("isEditable")) and (not is_link or PERMISSION_EDIT in (link_row or {}).get("permissionList", []))
        if is_link:
            answer["setting"] = {"hotkey": setting.get("hotkey") or {}, "contentIndex": setting.get("contentIndex") or {}}
            if answer["state"]:
                answer["state"].pop("agentId", None)
        else:
            answer.update(agentId=row.get("agentId") or "", access=row.get("access") or {}, setting=setting)
        return answer

    def vault_create(self, name, agent_id, access, setting=None, is_scan_started=True, mode=MODE_AWS):
        name = self.name_arg(name, "name")
        if mode not in MODE_LIST:
            raise SpaceError(CODE_FAILURE, f"mode is one of {', '.join(MODE_LIST)}")
        if mode != MODE_AWS:
            raise SpaceError(CODE_REFUSED, "a vault is aws-managed for now: the mode agent is reserved", {"reason": REASON_MODE_RESERVED})
        self.agent_row_get(agent_id)
        if len(self.vault_row_list()) >= int(self.config["limit"]["vaultCountMax"]):
            raise SpaceError(CODE_LIMIT, f"the space holds as many vaults as it may ({self.config['limit']['vaultCountMax']})", {"limit": "vaultCountMax"})
        self.agent_room_check(agent_id)
        row = {
            "pk": self.pk, "sk": "", "vaultId": id_make(), "name": name, "mode": mode, "agentId": agent_id,
            "access": self.access_arg(access), "setting": self.setting_patch(setting_default_get(), setting), "timeCreatedMs": self.time_ms,
        }
        row["sk"] = sk_vault(row["vaultId"])
        self.table.put(row)
        step_list = self.bind_step_list(row) + ([(OP_VAULT_SCAN, {"vaultId": row["vaultId"], "isFull": True})] if is_scan_started else [])
        is_told, message = self.agent_tell(agent_id, step_list)
        return {"vault": self.vault_public(row), "isAgentTold": is_told, "agentMessage": message}

    def agent_room_check(self, agent_id):
        """an agent is bound so many vaults at most: its credential names each of them."""
        count_max = int(self.config["limit"]["agentVaultCountMax"])
        if len([vault for vault in self.vault_row_list() if vault.get("agentId") == agent_id]) >= count_max:
            raise SpaceError(CODE_LIMIT, f"the agent has as many vaults bound to it as one agent may ({count_max})", {"limit": "agentVaultCountMax"})

    def bind_step_list(self, row):
        """what an agent is asked when a vault is bound to it: a new credential first (its
        old one does not reach the rows of the vault), then the binding."""
        return [(OP_CREDENTIAL_REFRESH, {}), (OP_VAULT_BIND, {"vault": self.vault_bind_get(row)})]

    def vault_set(self, vault_id, name=None, setting=None):
        row = self.vault_row_get(vault_id)
        patch = {}
        if name is not None:
            patch["name"] = self.name_arg(name, "name")
        if setting is not None:
            patch["setting"] = self.setting_patch(dict(setting_default_get(), **(row.get("setting") or {})), setting)
        if patch:
            self.table.update(self.pk, row["sk"], patch)
            row.update(patch)
        # what a page alone reads (the hotkeys) is not the agent's concern
        is_agent_concerned = name is not None or any(key not in SETTING_KEY_PAGE_LIST for key in (setting or {}))
        is_told, message = self.agent_tell(row["agentId"], [(OP_VAULT_BIND, {"vault": self.vault_bind_get(row)})]) if patch and is_agent_concerned else (True, "")
        return {"vault": self.vault_public(row), "isAgentTold": is_told, "agentMessage": message}

    def vault_bind(self, vault_id, agent_id, access):
        """a vault bound to another agent, or reached another way. what the table holds of
        it stays: the agent it is bound to now takes it up."""
        row = self.vault_row_get(vault_id)
        self.agent_row_get(agent_id)
        agent_id_before = row.get("agentId") or ""
        if agent_id_before != agent_id:
            self.agent_room_check(agent_id)
        patch = {"agentId": agent_id, "access": self.access_arg(access)}
        self.table.update(self.pk, row["sk"], patch)
        row.update(patch)
        if agent_id_before and agent_id_before != agent_id:
            self.agent_tell(agent_id_before, [(OP_VAULT_UNBIND, {"vaultId": vault_id, "isPurged": False}), (OP_CREDENTIAL_REFRESH, {})])
        is_told, message = self.agent_tell(agent_id, self.bind_step_list(row))
        return {"vault": self.vault_public(row), "isAgentTold": is_told, "agentMessage": message}

    def vault_scan(self, vault_id, is_full=False):
        row = self.vault_row_get(vault_id)
        self.agent_data(self.agent_row_get(row["agentId"]), OP_VAULT_SCAN, {"vaultId": vault_id, "isFull": bool(is_full)}, self.config["wait"]["tellSec"])
        return {}

    def vault_get(self, vault_id, is_link=False, link_row=None):
        return {"vault": self.vault_public(self.vault_row_get(vault_id), is_link=is_link, link_row=link_row)}

    @staticmethod
    def vault_is_editable(row):
        return bool((row.get("setting") or {}).get("isEditable"))

    def vault_editable_get(self, vault_id):
        """the row of a vault that may be changed, or -8 vaultReadOnly."""
        row = self.vault_row_get(vault_id)
        if not self.vault_is_editable(row):
            raise SpaceError(CODE_REFUSED, f"the vault {row.get('name') or vault_id} is read only: nothing of it is changed (its owner makes it editable in the portal Manage)", {"reason": REASON_VAULT_READ_ONLY})
        return row

    # ================================================================ changing

    def file_move(self, vault_id, file_id, path_new, is_link_updated=True, is_dry_run=False):
        """a file moved or renamed by the agent of its vault, the links to it written anew
        (is_link_updated). is_dry_run: the plan alone, nothing done -> { plan }; else the agent
        answers at once -> { moveId, plan }, and writes how the move goes in the row
        move#{moveId} (move_get)."""
        vault = self.vault_editable_get(vault_id)
        if not isinstance(file_id, str) or not file_id:
            raise SpaceError(CODE_FAILURE, "fileId is the file moved")
        row = self.table.get(pk_vault(vault_id), sk_file(file_id))
        if row is None:
            raise SpaceError(CODE_NOT_FOUND, "no such file in the vault")
        if row.get("kind") == KIND_DIR:
            raise SpaceError(CODE_FAILURE, "a folder is not moved: a file is (a note, or any other file)")
        if not isinstance(path_new, str) or len(path_new) > PATH_LENGTH_MAX:
            raise SpaceError(CODE_FAILURE, f"pathNew is a path of the vault of at most {PATH_LENGTH_MAX} characters")
        path_new = path_norm(path_new)
        why = path_new_why(row["path"], path_new, row.get("kind"))
        if why:
            raise SpaceError(CODE_FAILURE, why)
        # what the table knows lies there already (the agent asks the disk itself): another file, not this one
        found, _cursor = self.table.query(gsi_path_pk(vault_id), path_key(path_new), INDEX_PATH, limit=2)
        if any(one.get("gsi1sk") == path_key(path_new) and one.get("fileId") != file_id for one in found):
            raise SpaceError(CODE_REFUSED, f"{path_new} is taken: something of the vault lies there already", {"reason": REASON_TARGET_EXISTS, "path": path_new})
        move_id = "" if is_dry_run else id_make()
        params = {"vaultId": vault_id, "fileId": file_id, "pathNew": path_new, "isLinkUpdated": bool(is_link_updated), "isDryRun": bool(is_dry_run)}
        if move_id:
            params["moveId"] = move_id
        data = self.agent_data(self.agent_row_get(vault["agentId"]), OP_FILE_MOVE, params, self.config["wait"]["agentSec"])
        if is_dry_run:
            return {"plan": data.get("plan") or {}}
        return {"moveId": data.get("moveId") or move_id, "plan": data.get("plan") or {}}

    def move_get(self, vault_id, move_id):
        """how a move goes, as its agent last wrote it -> { move }."""
        self.vault_row_get(vault_id)
        row = self.table.get(pk_vault(vault_id), sk_move(move_id)) if isinstance(move_id, str) and move_id else None
        if row is None:
            raise SpaceError(CODE_NOT_FOUND, f"no move {move_id} in the vault (a move is kept a day)")
        move = row_plain(row)
        move.pop("expireAt", None)
        return {"move": move}

    # ------------------------------------------- a note written, a note or a folder made

    @property
    def note_write_size_max(self):
        return int((self.config.get("note") or {}).get("writeSizeMax") or NOTE_WRITE_SIZE_MAX_DEFAULT)

    def text_arg(self, text, is_optional=False):
        """the text of a write, as asked: a text of no more bytes than a page writes."""
        if text is None and is_optional:
            return ""
        if not isinstance(text, str):
            raise SpaceError(CODE_FAILURE, "text is the text of the note")
        size, size_max = len(text.encode("utf-8")), self.note_write_size_max
        if size > size_max:
            raise SpaceError(CODE_LIMIT, f"the text is {size} bytes: a page writes a note of at most {size_max}", {"limit": "noteWriteSizeMax", "size": size, "sizeMax": size_max})
        return text

    def path_arg(self, path, key="path"):
        if not isinstance(path, str) or len(path) > PATH_LENGTH_MAX:
            raise SpaceError(CODE_FAILURE, f"{key} is a path of the vault of at most {PATH_LENGTH_MAX} characters")
        return path

    def target_free_check(self, vault_id, path):
        """nothing of the vault lies at a path, as far as the table knows (the agent asks the disk itself)."""
        key = path_key(path)
        found, _cursor = self.table.query(gsi_path_pk(vault_id), key, INDEX_PATH, limit=2)
        held = next((one for one in found if one.get("gsi1sk") == key), None)
        if held is not None:
            raise SpaceError(CODE_REFUSED, f"{held.get('path') or path} is taken: something of the vault lies there already", {"reason": REASON_TARGET_EXISTS, "path": held.get("path") or path, "file": file_public(held)})

    def write_ask(self, vault, op, params, text=None):
        """a change asked of the agent of a vault and waited for -> what it answered. text: the text
        it writes, put in the bucket for it (a queue takes no long task) and named in the task by its
        key and its sha256. the object is removed as soon as the call ends, however it ends: an agent
        that takes the task up later (it was slow, the page was told it did not answer) finds no text
        and writes nothing."""
        agent_row = self.agent_row_get(vault["agentId"])
        # asked here too: no text is put anywhere for an agent that is away
        self.agent_online_check(agent_row)
        version = (self.agent_state_get(agent_row["agentId"]) or {}).get("version") or ""
        if version_is_before(version, AGENT_VERSION_WRITE):
            raise SpaceError(CODE_NOT_READY, f"the agent {agent_row.get('name') or agent_row['agentId']} runs version {version}, which writes no notes: install its new version on its machine ({AGENT_VERSION_WRITE} or later)", {"reason": REASON_AGENT_OUTDATED, "agentId": agent_row["agentId"], "version": version, "versionNeeded": AGENT_VERSION_WRITE})
        if text is None:
            return self.agent_data(agent_row, op, params, self.config["wait"]["agentSec"])
        key = write_key(vault["vaultId"], id_make(16))
        self.bucket.put(key, gzip.compress(text.encode("utf-8"), 6), NOTE_CONTENT_TYPE, "gzip")
        try:
            return self.agent_data(agent_row, op, dict(params, textKey=key, textHash=text_hash(text)), self.config["wait"]["agentSec"])
        finally:
            self.bucket.delete(key)

    @staticmethod
    def written_answer(data, **more):
        """what a change answers: the file as the agent says it is now (it read the disk), and, when
        the agent said so, that what the table holds of it is behind until the next scan."""
        answer = dict(more, file=data.get("file") or {})
        if data.get("message"):
            answer["message"] = data["message"]
        return answer

    def note_write(self, vault_id, file_id, text, hash_base=None, is_forced=False):
        """a note written whole by the agent of its vault -> { file, linkList, isChanged }.
        hash_base: the hash of the note as the page read it (file.hash of noteGet). the agent
        compares it with the note on the disk now: another one is refused, -2 noteChanged with
        data.file (the note as it is now; the page reads it again), unless is_forced. left out,
        the note is written whatever the disk holds."""
        vault = self.vault_editable_get(vault_id)
        if not isinstance(file_id, str) or not file_id:
            raise SpaceError(CODE_FAILURE, "fileId is the note written")
        row = self.table.get(pk_vault(vault_id), sk_file(file_id))
        if row is None:
            raise SpaceError(CODE_NOT_FOUND, "no such file in the vault")
        if row.get("kind") != KIND_NOTE:
            raise SpaceError(CODE_FAILURE, "a note is written here: this file is none")
        text = self.text_arg(text)
        if hash_base is not None and not isinstance(hash_base, str):
            raise SpaceError(CODE_FAILURE, "hashBase is the hash of the note as it was read (file.hash)")
        params = {"vaultId": vault_id, "fileId": file_id, "isForced": bool(is_forced)}
        if hash_base:
            params["hashBase"] = hash_base
        data = self.write_ask(vault, OP_NOTE_WRITE, params, text)
        return self.written_answer(data, linkList=self.note_link_list(vault_id, file_id), isChanged=bool(data.get("isChanged")))

    def note_create(self, vault_id, path, text=None):
        """a note made at a path of the vault by its agent -> { file, folderNewList }. ".md" is
        added to a name that has no suffix of a note; the folders of the path that are missing
        are made; something lying there already is refused (-8 targetExists)."""
        vault = self.vault_editable_get(vault_id)
        setting = dict(setting_default_get(), **(vault.get("setting") or {}))
        path = note_path_get(self.path_arg(path), setting.get("noteSuffixList"))
        why = path_why(path)
        if why:
            raise SpaceError(CODE_FAILURE, why)
        text = self.text_arg(text, is_optional=True)
        self.target_free_check(vault_id, path)
        data = self.write_ask(vault, OP_NOTE_CREATE, {"vaultId": vault_id, "path": path}, text or None)
        return self.written_answer(data, folderNewList=data.get("folderNewList") or [])

    def folder_create(self, vault_id, path):
        """a folder made at a path of the vault by its agent, with the folders above it that are
        missing -> { file, folderNewList }. a folder or a file lying there is refused (-8 targetExists)."""
        vault = self.vault_editable_get(vault_id)
        path = path_norm(self.path_arg(path))
        why = path_why(path)
        if why:
            raise SpaceError(CODE_FAILURE, why)
        self.target_free_check(vault_id, path)
        data = self.write_ask(vault, OP_FOLDER_CREATE, {"vaultId": vault_id, "path": path})
        return self.written_answer(data, folderNewList=data.get("folderNewList") or [])

    def vault_remove(self, vault_id, progress_set=None):
        """a vault removed with everything of it (a job: a vault has many rows). a removal
        that stopped half way is asked again the same way."""
        row = self.table.get(self.pk, sk_vault(vault_id)) if isinstance(vault_id, str) and vault_id else None
        if row is None:
            raise SpaceError(CODE_NOT_FOUND, f"no vault {vault_id}")
        count = self.vault_purge(row, is_agent_told=True, progress_set=progress_set, time_end=time.monotonic() + REMOVE_BUDGET_JOB_SEC)
        return {"vaultId": vault_id, "rowRemovedCount": count}

    def vault_purge(self, row, is_agent_told, progress_set=None, time_end=None):
        """everything of a vault, its row LAST: the row, marked isRemoving and bound to no agent
        first, is what a removal that stopped half way finds again (nothing is left that no row
        names). the agent is told once, when the mark is set: it drops its cache and stops
        writing, and its next credential no longer reaches the vault."""
        vault_id = row["vaultId"]
        progress = progress_set or (lambda fraction, message="": None)
        agent_id = row.get("agentId") or ""
        if not row.get("isRemoving"):
            self.table.update(self.pk, row["sk"], {"isRemoving": True, "agentId": ""})
            if is_agent_told and agent_id:
                progress(0.05, "telling the agent")
                self.agent_tell(agent_id, [(OP_VAULT_UNBIND, {"vaultId": vault_id, "isPurged": False}), (OP_CREDENTIAL_REFRESH, {})])
        progress(0.1, "removing its rows")
        count = self.partition_remove(pk_vault(vault_id), time_end)
        progress(0.7, "removing its objects")
        for prefix in (f"note/{vault_id}/", f"stage/{vault_id}/"):
            self.bucket.delete_prefix(prefix)
        progress(0.9, "removing its links")
        self.link_book.remove_where(self.pk, vault_id, lambda _row: True)
        self.table.delete(self.pk, row["sk"])
        return count

    def partition_remove(self, pk, time_end=None):
        """every row of a partition, a page at a time, the batches of a page removed side by
        side (a vault has tens of thousands of rows) -> how many. past time_end (monotonic) it
        stops between two pages and refuses as unfinished: asked again, it reads the partition
        from its start, which holds only what is left."""
        count, cursor = 0, None
        with ThreadPoolExecutor(max_workers=REMOVE_THREAD_COUNT) as pool:
            while True:
                if time_end is not None and time.monotonic() > time_end:
                    raise SpaceError(CODE_NOT_READY, f"removing takes longer than one request: {count} rows were removed now; ask again to go on", {"reason": REASON_REMOVE_UNFINISHED, "rowRemovedCount": count})
                row_list, cursor = self.table.query(pk, limit=REMOVE_PAGE_SIZE, cursor=cursor)
                key_list = [(row["pk"], row["sk"]) for row in row_list]
                list(pool.map(self.table.batch_delete, [key_list[index:index + REMOVE_BATCH_SIZE] for index in range(0, len(key_list), REMOVE_BATCH_SIZE)]))
                count += len(row_list)
                if not cursor:
                    return count

    # ================================================================ reading

    def file_row_get(self, vault_id, file_id="", path=""):
        """the row of a file by its id, or by its path (the index of paths, then the row)."""
        if file_id:
            row = self.table.get(pk_vault(vault_id), sk_file(str(file_id)))
        elif isinstance(path, str) and path_norm(path):
            path = path_norm(path)
            key = path_key(path)
            found_list = [one for one in self.table.query(gsi_path_pk(vault_id), key, INDEX_PATH, limit=8)[0] if one.get("gsi1sk") == key]
            # names that differ by their case alone share a key: the one written the same comes first
            found_list.sort(key=lambda one: one.get("path") != path)
            row = self.table.get(found_list[0]["pk"], found_list[0]["sk"]) if found_list else None
        else:
            raise SpaceError(CODE_FAILURE, "a file is named by fileId, or by path")
        if row is None:
            raise SpaceError(CODE_NOT_FOUND, f"no file {file_id or path} in the vault")
        return row

    def dir_list(self, vault_id, parent_id="", cursor=None, limit=None):
        self.vault_row_get(vault_id)
        limit = self.limit_arg(limit, DIR_LIST_LIMIT_DEFAULT)
        row_list, cursor = self.table.query(gsi_child_pk(vault_id, parent_id or ""), None, INDEX_CHILD, limit=limit, cursor=cursor or None)
        return {"fileList": [file_public(row) for row in row_list], "cursor": cursor}

    def file_get(self, vault_id, file_id="", path=""):
        self.vault_row_get(vault_id)
        return {"file": file_public(self.file_row_get(vault_id, file_id, path))}

    def note_get(self, vault_id, file_id="", path=""):
        """a note: its file, its text (in the answer, or by an address when it is long), its
        links in the order of the text, each with the file it names when that is found."""
        vault = self.vault_row_get(vault_id)
        row = self.file_row_get(vault_id, file_id, path)
        answer = {"file": file_public(row), "linkList": []}
        if row.get("kind") != KIND_NOTE:
            return answer
        answer.update(self.note_text_get(vault, row))
        answer["linkList"] = self.note_link_list(vault_id, row["fileId"])
        return answer

    def note_link_list(self, vault_id, file_id):
        """the links of a note in the order of its text, each with the file it names when that is found."""
        link_list = [link_public(one) for one in self.table.query_all(pk_vault(vault_id), sk_link_prefix(file_id))]
        file_by_id = self.file_brief_dict_get(vault_id, [link["dst"] for link in link_list if link["dst"]])
        for link in link_list:
            link["dstFile"] = file_by_id.get(link["dst"])
        return link_list

    def note_text_get(self, vault, row):
        """{ text } or { textUrl }: from the bucket when the text is kept there, else from
        the agent, which uploads it for the call."""
        vault_id, size_max = vault["vaultId"], int(self.config["note"]["textSizeMax"])
        key = note_key(vault_id, row["fileId"]) if row.get("isKept") else ""
        data = self.bucket.get(key) if key else None
        if data is None:
            staged = self.stage_ask(vault, [row]).get(row["fileId"]) or {}
            if not staged.get("key"):
                raise SpaceError(int(staged.get("code") or CODE_NOT_READY), staged.get("message") or "the text of the note was not read", staged.get("data"))
            key = staged["key"]
            if int(staged.get("size") or 0) > size_max:
                return {"textUrl": self.bucket.url_get(key, self.config["url"]["expireSec"], row.get("name"), NOTE_CONTENT_TYPE)}
            data = self.bucket.get(key) or b""
        text = text_decode(data)
        if len(data) > size_max or len(text.encode("utf-8")) > size_max:
            return {"textUrl": self.bucket.url_get(key, self.config["url"]["expireSec"], row.get("name"), NOTE_CONTENT_TYPE)}
        return {"text": text}

    def file_brief_dict_get(self, vault_id, file_id_list):
        """{ fileId: File } of the files named, in one batch; one that is gone is not in it."""
        key_list = [(pk_vault(vault_id), sk_file(file_id)) for file_id in dict.fromkeys(file_id_list)]
        return {row["fileId"]: file_public(row) for row in self.table.batch_get(key_list).values()} if key_list else {}

    def backlink_list(self, vault_id, file_id, cursor=None, limit=None):
        self.vault_row_get(vault_id)
        if not isinstance(file_id, str) or not file_id:
            raise SpaceError(CODE_FAILURE, "fileId is the file whose backlinks are asked")
        limit = self.limit_arg(limit, BACKLINK_LIMIT_DEFAULT)
        row_list, cursor = self.table.query(gsi_backlink_pk(vault_id, file_id), None, INDEX_PATH, limit=limit, cursor=cursor or None)
        link_list = [link_public(row) for row in row_list]
        file_by_id = self.file_brief_dict_get(vault_id, [link["src"] for link in link_list])
        for link in link_list:
            link["srcFile"] = file_by_id.get(link["src"])
        # a link whose note is gone is about to be removed by the agent: not shown
        return {"linkList": [link for link in link_list if link["srcFile"]], "cursor": cursor}

    def file_search(self, vault_id, query, mode=SEARCH_PATH, limit=None, kind=None):
        """the agent searches (its whoosh index, char by char). while it is away, paths are
        found by their beginning from the table; a text inside notes is not. kind (a search by
        path): dir, folders alone; file, files alone (notes among them)."""
        vault = self.vault_row_get(vault_id)
        if mode not in SEARCH_MODE_LIST:
            raise SpaceError(CODE_FAILURE, f"mode is one of {', '.join(SEARCH_MODE_LIST)}")
        if kind is not None and (kind not in SEARCH_KIND_LIST or mode != SEARCH_PATH):
            raise SpaceError(CODE_FAILURE, f"kind narrows a search by path: {' or '.join(SEARCH_KIND_LIST)}")
        if not isinstance(query, str) or len(query) > QUERY_LENGTH_MAX:
            raise SpaceError(CODE_FAILURE, f"query is a text of at most {QUERY_LENGTH_MAX} characters")
        limit = min(self.limit_arg(limit, SEARCH_LIMIT_DEFAULT), int(self.config["limit"]["searchLimitMax"]))
        if not query.strip():
            return {"hitList": [], "source": "agent", "isMore": False}
        try:
            params = {"vaultId": vault_id, "query": query, "mode": mode, "limit": limit}
            if kind:
                params["kind"] = kind
            data = self.agent_data(self.agent_row_get(vault["agentId"]), OP_FILE_SEARCH, params, self.config["wait"]["searchSec"])
            return {"hitList": data.get("hitList") or [], "source": "agent", "isMore": bool(data.get("isMore"))}
        except SpaceError as error:
            if error.code != CODE_NOT_READY or mode == SEARCH_CONTENT:
                raise
            reason = (error.data or {}).get("reason")
        key = path_key(query)
        hit_list, cursor = [], None
        for _page in range(SEARCH_TABLE_PAGE_MAX if key else 0):
            row_list, cursor = self.table.query(gsi_path_pk(vault_id), key, INDEX_PATH, limit=limit, cursor=cursor)
            hit_list += [
                {"file": file_public(row), "markList": [[0, len(key)]]} for row in row_list
                if kind is None or (row.get("kind") == KIND_DIR) == (kind == KIND_DIR)
            ]
            if not cursor or len(hit_list) >= limit:
                break
        return {"hitList": hit_list[:limit], "source": "table", "isMore": bool(cursor) or len(hit_list) > limit, "reason": reason}

    def file_url_get(self, vault_id, file_id_list, is_refreshed=False):
        """a signed address per file. the text of a note that is kept (the data of an
        aws-managed vault) is signed at once; every other file is uploaded by the agent, all in
        one task, from its asset cache or read from the share (is_refreshed: read from the share).
        the bucket is a place of transfer: what it still holds of a file is signed again without
        the agent only where the AWS side cache is on (config cache.isAwsOn, off: not designed yet,
        doc/obsidian-remote-TODO.md)."""
        vault = self.vault_row_get(vault_id)
        count_max = int(self.config["limit"]["fileUrlCountMax"])
        if not isinstance(file_id_list, list) or not file_id_list or len(file_id_list) > count_max or any(not isinstance(one, str) or not one for one in file_id_list):
            raise SpaceError(CODE_FAILURE, f"fileIdList is a list of file ids, 1 to {count_max}")
        file_id_list = list(dict.fromkeys(file_id_list))
        row_by_key = self.table.batch_get([(pk_vault(vault_id), sk_file(file_id)) for file_id in file_id_list])
        answer_by_id, row_missing_list = {}, []
        for file_id in file_id_list:
            row = row_by_key.get((pk_vault(vault_id), sk_file(file_id)))
            if row is None:
                answer_by_id[file_id] = {"code": CODE_NOT_FOUND, "message": "no such file in the vault"}
            elif row.get("kind") == KIND_DIR:
                answer_by_id[file_id] = {"code": CODE_FAILURE, "message": "a folder has no bytes"}
            elif not is_refreshed and row.get("kind") == KIND_NOTE and row.get("isKept") and self.bucket.head(note_key(vault_id, file_id)):
                answer_by_id[file_id] = self.url_answer(note_key(vault_id, file_id), row, NOTE_CONTENT_TYPE)
            elif not is_refreshed and self.is_aws_cache_on and self.bucket.head(stage_key(vault_id, file_id, row.get("mtimeMs") or 0, row.get("size") or 0)):
                answer_by_id[file_id] = self.url_answer(stage_key(vault_id, file_id, row.get("mtimeMs") or 0, row.get("size") or 0), row)
            else:
                row_missing_list.append(row)
        if row_missing_list:
            try:
                staged_by_id = self.stage_ask(vault, row_missing_list, is_refreshed)
                refusal = None
            except SpaceError as error:
                staged_by_id, refusal = {}, {"code": error.code, "message": error.message, **({"data": error.data} if error.data is not None else {})}
            for row in row_missing_list:
                staged = staged_by_id.get(row["fileId"]) or refusal or {"code": CODE_NOT_READY, "message": "the agent did not upload the file"}
                if staged.get("key"):
                    answer_by_id[row["fileId"]] = dict(self.url_answer(staged["key"], row, staged.get("contentType")), isCached=bool(staged.get("isCached")))
                else:
                    answer_by_id[row["fileId"]] = {key: staged[key] for key in ("code", "message", "data") if key in staged}
        return {"urlByFileId": answer_by_id}

    @property
    def is_aws_cache_on(self):
        return bool((self.config.get("cache") or {}).get("isAwsOn"))

    def file_refresh(self, vault_id, file_id):
        """a file read again by the agent of its vault now, by force -> what the agent answered:
        { isChanged, file } (its row as the agent wrote it)."""
        vault = self.vault_row_get(vault_id)
        if not isinstance(file_id, str) or not file_id:
            raise SpaceError(CODE_FAILURE, "fileId is the id of a file")
        return self.agent_data(self.agent_row_get(vault["agentId"]), OP_FILE_REFRESH, {"vaultId": vault_id, "fileId": file_id, "isForced": True}, self.config["wait"]["agentSec"])

    def url_answer(self, key, row, content_type=None):
        content_type = content_type or mimetypes.guess_type(row.get("name") or "")[0] or "application/octet-stream"
        expire_sec = int(self.config["url"]["expireSec"])
        return {"url": self.bucket.url_get(key, expire_sec, row.get("name"), content_type), "expireMs": self.time_ms_get() + expire_sec * 1000}

    def stage_ask(self, vault, row_list, is_refreshed=False):
        """the agent of the vault uploads the bytes of files -> { fileId: { key, size, isCached } | { code, message } }."""
        params = {"vaultId": vault["vaultId"], "fileIdList": [row["fileId"] for row in row_list]}
        if is_refreshed:
            params["isRefreshed"] = True
        data = self.agent_data(self.agent_row_get(vault["agentId"]), OP_FILE_STAGE, params, self.config["wait"]["stageSec"])
        staged_by_id = data.get("stageByFileId")
        return staged_by_id if isinstance(staged_by_id, dict) else {}

    # =========================================================== public links

    @property
    def link_book(self):
        return LinkBook(LinkDb(self.table), LINK_PERMISSION_LIST, id_make, self.time_ms_get, int(self.config["limit"]["linkCountMax"]))

    def link_answer(self, row):
        """a link as its owner reads it: key is what its address carries (the instance and the token)."""
        return dict(self.link_book.link_public(row, self.time_text), key=f"{self.service_id}.{row['token']}", vaultId=(row.get("target") or {}).get("vaultId") or "")

    def link_list(self, vault_id):
        self.vault_row_get(vault_id)
        return {"linkList": [self.link_answer(row) for row in self.link_book.row_list(self.pk, vault_id)], "describe": self.link_book.describe()}

    @staticmethod
    def link_permission_arg(permission_list):
        """what a link gives, as asked: reading is always among it."""
        if permission_list is None:
            return None
        if not isinstance(permission_list, list):
            raise SpaceError(CODE_FAILURE, f"permissionList is a list of {PERMISSION_READ} and {PERMISSION_EDIT}")
        return list(dict.fromkeys([PERMISSION_READ] + permission_list))

    def link_create(self, vault_id, expire, note="", permission_list=None):
        self.vault_row_get(vault_id)
        row = self.link_book.create(self.pk, vault_id, {"vaultId": vault_id}, self.link_permission_arg(permission_list) or [PERMISSION_READ], expire, note or "")
        return {"link": self.link_answer(row)}

    def link_set(self, vault_id, link_id, expire=None, note=None, permission_list=None):
        return {"link": self.link_answer(self.link_book.set(self.pk, vault_id, link_id, self.link_permission_arg(permission_list), expire, note))}

    def link_revoke(self, vault_id, link_id):
        return {"link": self.link_answer(self.link_book.revoke(self.pk, vault_id, link_id))}

    def link_remove(self, vault_id, link_id):
        self.link_book.remove(self.pk, vault_id, link_id)
        return {"linkId": link_id}

    def link_call(self, token, api_name, params):
        """an api asked by whoever holds a public link, for the vault of the link and no other:
        whatever vault the parameters name, the vault of the link is read. the reading apis
        (never isRefreshed, never fileRefresh); fileMove and moveGet when the link gives edit
        and the vault is editable (-8 linkReadOnly, vaultReadOnly); so too the apis that write a
        note and make a note or a folder."""
        book = self.link_book
        row = book.open(token)
        # a link is of the space it was issued in
        if row.get("pk") != self.pk:
            raise LinkRefusal(CODE_REFUSED, "this link is none: it was removed, or its address is mistyped", {"reason": REASON_LINK_UNKNOWN})
        book.permission_check(row, PERMISSION_READ)
        vault_id = (row.get("target") or {}).get("vaultId") or ""
        if self.table.get(self.pk, sk_vault(vault_id)) is None:
            raise LinkRefusal(CODE_REFUSED, "the vault this link opened is removed", {"reason": REASON_LINK_UNAVAILABLE})
        if api_name not in LINK_API_LIST + LINK_API_EDIT_LIST:
            raise SpaceError(CODE_REFUSED, f"a link asks a vault: {', '.join(LINK_API_LIST + LINK_API_EDIT_LIST)}", {"reason": REASON_LINK_API})
        if params is not None and not isinstance(params, dict):
            raise SpaceError(CODE_FAILURE, "params is a mapping")
        params = dict(params or {})
        if api_name in LINK_API_EDIT_LIST:
            if PERMISSION_EDIT not in (row.get("permissionList") or []):
                raise SpaceError(CODE_REFUSED, "this link reads the vault, and changes nothing of it", {"reason": REASON_LINK_READ_ONLY})
            self.vault_editable_get(vault_id)
            if api_name == "fileMove":
                return self.file_move(vault_id, params.get("fileId"), params.get("pathNew"), params.get("isLinkUpdated", True) is not False, bool(params.get("isDryRun")))
            if api_name == "noteWrite":
                return self.note_write(vault_id, params.get("fileId"), params.get("text"), params.get("hashBase"), bool(params.get("isForced")))
            if api_name == "noteCreate":
                return self.note_create(vault_id, params.get("path"), params.get("text"))
            if api_name == "folderCreate":
                return self.folder_create(vault_id, params.get("path"))
            return self.move_get(vault_id, params.get("moveId"))
        if api_name == "vaultGet":
            return dict(self.vault_get(vault_id, is_link=True, link_row=row), link=book.link_visitor(row, self.time_text))
        if api_name == "dirList":
            return self.dir_list(vault_id, params.get("parentId") or "", params.get("cursor"), params.get("limit"))
        if api_name == "fileGet":
            return self.file_get(vault_id, params.get("fileId") or "", params.get("path") or "")
        if api_name == "noteGet":
            return self.note_get(vault_id, params.get("fileId") or "", params.get("path") or "")
        if api_name == "backlinkList":
            return self.backlink_list(vault_id, params.get("fileId"), params.get("cursor"), params.get("limit"))
        if api_name == "fileSearch":
            return self.file_search(vault_id, params.get("query"), params.get("mode") or SEARCH_PATH, params.get("limit"), params.get("kind"))
        return self.file_url_get(vault_id, params.get("fileIdList"))

    # ========================================================= an agent connects

    def agent_connect(self, params):
        """an agent asks where everything is, signed with its secret. an agent that is not
        of this space and a signature that does not hold are one answer."""
        params = params if isinstance(params, dict) else {}
        agent_id = params.get("agentId")
        row = self.table.get(self.pk, sk_agent(agent_id)) if isinstance(agent_id, str) and agent_id else None
        said = connect_verify(row["secret"], params, self.time_ms_get()) if row is not None else "it is no agent of this space"
        if said:
            raise SpaceError(CODE_REFUSED, "the agent is not let in: it is none of this space, its signature is wrong, or its clock is far off", {"reason": REASON_SIGN_WRONG})
        vault_list = [vault for vault in self.vault_row_list() if vault.get("agentId") == agent_id]
        place = self.platform.place_get()
        return {
            "serviceId": self.service_id, "agentId": agent_id, "name": row.get("name") or "",
            "region": place["region"], "tableName": place["tableName"], "bucketName": place["bucketName"], "queueUrl": row["queueUrl"],
            "credential": self.platform.credential_issue(agent_id, row["queueUrl"], [vault["vaultId"] for vault in vault_list]),
            "vaultList": [self.vault_bind_get(vault) for vault in vault_list],
            "heartbeatSec": int(self.config.get("heartbeatSec") or 60), "timeMs": self.time_ms_get(),
        }

    # ================================================================ arguments

    def name_arg(self, value, key):
        if not isinstance(value, str) or not value.strip() or len(value.strip()) > NAME_LENGTH_MAX:
            raise SpaceError(CODE_FAILURE, f"{key} is a text, not empty, of at most {NAME_LENGTH_MAX} characters")
        return value.strip()

    def limit_arg(self, value, default):
        if value is None:
            return default
        limit_max = int(self.config["limit"]["listLimitMax"])
        if not isinstance(value, int) or isinstance(value, bool) or value < 1 or value > limit_max:
            raise SpaceError(CODE_FAILURE, f"limit is a number from 1 to {limit_max}")
        return value

    def access_arg(self, value):
        """how an agent reaches a vault, as a row keeps it: never a password."""
        if not isinstance(value, dict) or value.get("kind") not in ACCESS_KIND_LIST:
            raise SpaceError(CODE_FAILURE, f"access is {{ kind: {ACCESS_MOUNT}, path, mountName? }} or {{ kind: {ACCESS_SMB}, location, path }}")
        path = value.get("path", "")
        if not isinstance(path, str) or len(path) > PATH_LENGTH_MAX:
            raise SpaceError(CODE_FAILURE, f"access.path is a text of at most {PATH_LENGTH_MAX} characters")
        if value["kind"] == ACCESS_SMB:
            if not isinstance(value.get("location"), str) or not value["location"].strip():
                raise SpaceError(CODE_FAILURE, "access.location is the name of a network place of the agent")
            return {"kind": ACCESS_SMB, "location": value["location"].strip(), "path": path}
        mount_name = value.get("mountName") or ""
        if not isinstance(mount_name, str):
            raise SpaceError(CODE_FAILURE, "access.mountName is the name of a mount of the agent")
        if not mount_name and not path.strip():
            raise SpaceError(CODE_FAILURE, "access.path is the folder of the machine of the agent")
        return dict({"kind": ACCESS_MOUNT, "path": path}, **({"mountName": mount_name} if mount_name else {}))

    def setting_patch(self, setting, patch):
        """a setting with the keys of a patch replaced, checked."""
        if patch is None:
            return setting
        if not isinstance(patch, dict):
            raise SpaceError(CODE_FAILURE, "setting is a mapping")
        for key, value in patch.items():
            type_asked = SETTING_TYPE_BY_KEY.get(key)
            if type_asked is None:
                raise SpaceError(CODE_FAILURE, f"setting has no key {key}: {', '.join(SETTING_TYPE_BY_KEY)}")
            if not isinstance(value, type_asked) or (type_asked is int and isinstance(value, bool)):
                raise SpaceError(CODE_FAILURE, f"setting.{key} is of another type")
            if type_asked is list and any(not isinstance(one, str) for one in value):
                raise SpaceError(CODE_FAILURE, f"setting.{key} is a list of texts")
        if "hotkey" in patch:
            hotkey = patch["hotkey"]
            if len(hotkey) > HOTKEY_COUNT_MAX or any(not isinstance(key_list, list) or any(not isinstance(one, str) for one in key_list) for key_list in hotkey.values()):
                raise SpaceError(CODE_FAILURE, f"setting.hotkey is {{ commandId: [key, key] }}, of at most {HOTKEY_COUNT_MAX} commands")
        if "contentIndex" in patch:
            index = patch["contentIndex"]
            if not isinstance(index.get("isOn"), bool) or not isinstance(index.get("charMax"), int) or isinstance(index.get("charMax"), bool) or index["charMax"] < 0:
                raise SpaceError(CODE_FAILURE, "setting.contentIndex is { isOn, charMax }")
        return dict(setting, **patch)


def space_all_remove(table, bucket, platform, config):
    """every space there is, removed (the template is being terminated) -> how many."""
    count = 0
    for row in table.query_all(PK_SPACE_LIST):
        # every agent is asked nothing here: what is left of the deployment is removed, agents or not
        space = Space(table, bucket, platform, config, row["serviceId"], row.get("ownerId") or "")
        space.agent_tell = lambda agent_id, step_list: (False, "")
        space.remove()
        count += 1
    return count
