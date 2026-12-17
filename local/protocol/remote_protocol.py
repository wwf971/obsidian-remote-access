# what the two sides of obsidian-remote agree on: the provider on aws (../backend_aws)
# and the local agent (../agent). the rows of the one table and their keys, a task and
# its signature, the names of the ops of an agent, paths. design: ../doc/obsidian-remote-data.md
# (the table), ../doc/obsidian-remote-agent.md (tasks, ops).
#
# standalone: the standard library only. zipped into the lambda at the top level, and
# sent to the machine of an agent beside its code.
#
# START READING HERE: the table.
#
#   pk                  sk                        what                                    written by
#   s#{serviceId}       space                     the space of an account (one instance)   provider
#   s#{serviceId}       agent#{agentId}           an agent: its name, its secret, its queue provider
#   s#{serviceId}       vault#{vaultId}           a vault: its name, mode, agent, access,  provider
#                                                 setting (hotkeys among them)
#   s#{serviceId}       link#{vaultId}#{linkId}   a public link of a vault (LinkBook)      provider
#   lt#{sha256}         token                     the link of a token (LinkBook)           provider
#   a#{agentId}         state                     what the agent last said of itself       agent
#   a#{agentId}         task#{taskId}             the result of a task, until it expires   agent
#   v#{vaultId}         state                     the scan and the counts of the vault     agent
#   v#{vaultId}         f#{fileId}                a file or a folder of the vault          agent
#   v#{vaultId}         l#{srcFileId}#{seq}       a link written in a note                 agent
#   v#{vaultId}         move#{moveId}             a file moved or renamed, and how its     agent
#                                                 links are being written (a day, expireAt)
#
# the bucket:
#   note/{vaultId}/{fileId}                       the text of a note the vault keeps       agent
#   stage/{vaultId}/{fileId}-{mtimeMs}-{size}     the bytes of a file on their way to a    agent
#                                                 page (a day)
#   stage/{vaultId}/write/{writeId}               the text of a note on its way to the     provider
#                                                 agent that writes it (removed when the
#                                                 write was answered; a day at most)
#
# two indexes, their keys overloaded (projection INCLUDE: GSI_INCLUDE_LIST):
#   gsi1   a file by its path:      gsi1pk v#{vaultId}#p            gsi1sk {path key}
#          the backlinks of a file: gsi1pk v#{vaultId}#b#{dstId}    gsi1sk {srcId}#{seq}
#   gsi2   what a folder holds:     gsi2pk v#{vaultId}#c#{parentId} gsi2sk {0 folder | 1 file}#{name key}
#
# an agent may write the partitions a#{its id} and v#{a vault bound to it}, and nothing else
# (the session policy of its credential).

import base64
import hashlib
import hmac
import json
import secrets
import string
import unicodedata

PROTOCOL_VERSION = 1

ID_CHARS = string.digits + string.ascii_lowercase
ID_LENGTH = 12
SECRET_LENGTH = 40

INDEX_PATH = "gsi1"
INDEX_CHILD = "gsi2"
INDEX_LIST = [INDEX_PATH, INDEX_CHILD]
# what a row answered by an index carries beside its keys (projection INCLUDE)
GSI_INCLUDE_LIST = [
    "fileId", "path", "name", "parentId", "kind", "ext", "size", "mtimeMs", "linkCount", "isKept",
    "src", "seq", "dst", "raw", "alias", "linkKind", "line", "context",
]

SK_SPACE = "space"
SK_STATE = "state"
SK_AGENT_PREFIX = "agent#"
SK_VAULT_PREFIX = "vault#"
SK_TASK_PREFIX = "task#"
SK_FILE_PREFIX = "f#"
SK_LINK_PREFIX = "l#"

KIND_DIR = "dir"
KIND_NOTE = "note"
KIND_FILE = "file"

LINK_KIND_WIKI = "wiki"
LINK_KIND_EMBED = "embed"
LINK_KIND_MARKDOWN = "md"
LINK_KIND_MARKDOWN_IMAGE = "mdImage"
CONTEXT_LENGTH_MAX = 240

MODE_AWS = "aws"        # aws-managed: the table is the truth of what a vault holds, the agent keeps it updated
MODE_AGENT = "agent"    # agent-managed: the agent holds it, and is asked for everything (reserved)
MODE_LIST = [MODE_AWS, MODE_AGENT]

ACCESS_MOUNT = "mount"  # a folder of the machine of the agent
ACCESS_SMB = "smb"      # a folder of a share, asked by smb requests (nothing mounted)
ACCESS_KIND_LIST = [ACCESS_MOUNT, ACCESS_SMB]

SCAN_IDLE = "idle"
SCAN_WALK = "walk"
SCAN_PARSE = "parse"
SCAN_PUSH = "push"
SCAN_INDEX = "index"
SCAN_FAILED = "failed"
SCAN_STATE_LIST = [SCAN_IDLE, SCAN_WALK, SCAN_PARSE, SCAN_PUSH, SCAN_INDEX, SCAN_FAILED]

SEARCH_PATH = "path"
SEARCH_CONTENT = "content"
SEARCH_MODE_LIST = [SEARCH_PATH, SEARCH_CONTENT]
# what a search by path may be narrowed to (fileSearch kind): folders alone, files alone
SEARCH_KIND_LIST = [KIND_DIR, KIND_FILE]

# ---- a file moved or renamed (doc/obsidian-remote-data.md#moving-a-file) ----
SK_MOVE_PREFIX = "move#"
MOVE_KEEP_SEC = 86400
# the move: waiting (for a scan to end) -> moving (the file) -> linking (the links written)
# -> pushing (to the table and the index) -> done | failed
MOVE_WAITING = "waiting"
MOVE_MOVING = "moving"
MOVE_LINKING = "linking"
MOVE_PUSHING = "pushing"
MOVE_DONE = "done"
MOVE_FAILED = "failed"
MOVE_STATE_LIST = [MOVE_WAITING, MOVE_MOVING, MOVE_LINKING, MOVE_PUSHING, MOVE_DONE, MOVE_FAILED]
# a link to the file moved (or a link of the moved note itself), and what becomes of it:
#   unchanged    it still finds the file as written (a name alone, the name kept): nothing written
#   left         it would no longer find the file, and links are not updated: left as written
#   pending -> processing -> done | failed      it is written anew
LINK_PENDING = "pending"
LINK_PROCESSING = "processing"
LINK_DONE = "done"
LINK_FAILED = "failed"
LINK_UNCHANGED = "unchanged"
LINK_LEFT = "left"
LINK_CHANGE_STATE_LIST = [LINK_PENDING, LINK_PROCESSING, LINK_DONE, LINK_FAILED, LINK_UNCHANGED, LINK_LEFT]
# how many link changes the row of a move lists (its counts cover all of them): a row holds 400 KB at most
MOVE_LINK_LIST_MAX = 1000
# what a name of a file or a folder may not hold: what no disk takes, and what breaks a link of obsidian
NAME_CHAR_FORBIDDEN = '/\\:*?"<>|#^[]'

REASON_VAULT_READ_ONLY = "vaultReadOnly"      # the vault is in read-only mode: nothing of it is changed
REASON_ACCESS_READ_ONLY = "accessReadOnly"    # the agent cannot write where the vault lies (a share mounted read only)
REASON_TARGET_EXISTS = "targetExists"
REASON_MOVE_RUNNING = "moveRunning"           # one move at a time in a vault
REASON_LINK_READ_ONLY = "linkReadOnly"        # a public link that gives reading alone (no edit)

# ---- a note written, a note or a folder made (doc/obsidian-remote-data.md#writing-a-note) ----
REASON_NOTE_CHANGED = "noteChanged"           # the note on the disk is not the one the page read (hashBase): not written
REASON_NOTE_NOT_TEXT = "noteNotText"          # the file on the disk is no UTF-8 text: never written from a page
REASON_SCAN_RUNNING = "scanRunning"           # a scan (or a move) holds the vault longer than a write waits
REASON_TEXT_GONE = "textGone"                 # the text of a write is no longer in the bucket: whoever asked gave up
REASON_AGENT_OUTDATED = "agentOutdated"       # the agent runs a version that knows no write: it is sent its new program
# the first version of the agent that writes notes and makes notes and folders
AGENT_VERSION_WRITE = "1.1.0"
# the longest text a page writes, in bytes of UTF-8, unless the config of the provider says otherwise
NOTE_WRITE_SIZE_MAX_DEFAULT = 2 * 1024 * 1024
# how long a write waits for a scan or a move that holds the vault, before it is refused (-4 scanRunning)
WRITE_LOCK_WAIT_SEC = 8

# ---- the ops of an agent: asked by a task of the provider, or at its local api ----
# of the agent itself
OP_AGENT_INFO = "agentInfo"            # {}                                    -> the state the agent says of itself
OP_SETTING_SET = "settingSet"          # { label?, heartbeatSec?, scanIntervalMin?, cache?: { ttlHour?, sizeMaxMb?, itemSizeMaxMb?, cleanIntervalMin? } }
# the asset cache of the agent (agent_cache.py): the bytes of files kept on its disk for a while
OP_CACHE_CLEAR = "cacheClear"          # { vaultId? }                          -> { removedCount, cache }  every entry, or a vault's
OP_CREDENTIAL_REFRESH = "credentialRefresh"   # {}  the bindings changed: connect again
# the network places it knows (smb accounts); a password is given, never answered
OP_LOCATION_LIST = "locationList"      # {}                                    -> { locationList: [{ name, host, share, user }] }
OP_LOCATION_SET = "locationSet"        # { name, host, share, user, password }
OP_LOCATION_REMOVE = "locationRemove"  # { name }
# shares it mounted on its machine
OP_MOUNT_LIST = "mountList"            # {}                                    -> { mountList: [Mount], capability }
OP_MOUNT_ADD = "mountAdd"              # { name, location, isReadOnly? }       -> { mount }
OP_MOUNT_REMOVE = "mountRemove"        # { name }
# looking around before a vault is chosen
OP_DIR_LIST = "dirList"                # { access, path? }                     -> { entryList: [{ name, isDir }], hasObsidian }
# vaults
OP_VAULT_BIND = "vaultBind"            # { vault: { vaultId, name, mode, access, setting } }   bound, or its binding changed
OP_VAULT_UNBIND = "vaultUnbind"        # { vaultId, isPurged? }                its local cache dropped; isPurged: its rows too
OP_VAULT_SCAN = "vaultScan"            # { vaultId, isFull? }                  a scan started (answered at once)
OP_VAULT_SCAN_STOP = "vaultScanStop"   # { vaultId }
# what a page reads through the agent
OP_FILE_SEARCH = "fileSearch"          # { vaultId, query, mode, limit }       -> { hitList: [Hit], isMore }
OP_FILE_STAGE = "fileStage"            # { vaultId, fileIdList, isRefreshed? } -> { stageByFileId: { id: { key, size, isCached } | { code, message } } }
                                       #   isRefreshed: read from the share again, not from the cache of the agent
OP_FILE_REFRESH = "fileRefresh"        # { vaultId, fileId, isForced? }        -> { isChanged, file? }  one file looked at again
# a file moved or renamed in a vault that is editable, the links to it written anew (isLinkUpdated).
# isDryRun: what would be done, nothing done -> { plan }; else -> { moveId, plan } at once, the work goes
# on in the agent and says how it goes in the row move#{moveId} of the vault
OP_FILE_MOVE = "fileMove"              # { vaultId, fileId, pathNew, isLinkUpdated, isDryRun, moveId? }
                                       #   isForced: read again even when its time and size did not change (a note parsed again)
# a note written whole, a note made, a folder made, in a vault that is editable. the text never rides in
# a task (a queue takes 256 KB): the provider puts it in the bucket (write_key), the task names it
# (textKey) and says its sha256 (textHash, signed with the task), and the agent reads it there
OP_NOTE_WRITE = "noteWrite"            # { vaultId, fileId, textKey, textHash, hashBase?, isForced? } -> { isChanged, file }
                                       #   hashBase: the sha1 of the note as the page read it; another one on the disk: -2 noteChanged
OP_NOTE_CREATE = "noteCreate"          # { vaultId, path, textKey?, textHash? }  -> { file, folderNewList: [File] }
OP_FOLDER_CREATE = "folderCreate"      # { vaultId, path }                       -> { file, folderNewList: [File] }

# what changes a vault while whoever asked waits for it: not done when it waited too long in the queue
OP_WRITE_LIST = [OP_NOTE_WRITE, OP_NOTE_CREATE, OP_FOLDER_CREATE]

# what the provider lets a page ask an agent directly (agentCall): management alone
OP_MANAGE_LIST = [
    OP_AGENT_INFO, OP_SETTING_SET, OP_LOCATION_LIST, OP_LOCATION_SET, OP_LOCATION_REMOVE,
    OP_MOUNT_LIST, OP_MOUNT_ADD, OP_MOUNT_REMOVE, OP_DIR_LIST, OP_CACHE_CLEAR,
]
# ops answered at once; the rest are worked on in the background of the agent
OP_LIST = OP_MANAGE_LIST + [
    OP_FILE_MOVE, OP_NOTE_WRITE, OP_NOTE_CREATE, OP_FOLDER_CREATE,
    OP_CREDENTIAL_REFRESH, OP_VAULT_BIND, OP_VAULT_UNBIND, OP_VAULT_SCAN, OP_VAULT_SCAN_STOP,
    OP_FILE_SEARCH, OP_FILE_STAGE, OP_FILE_REFRESH,
]

CODE_OK = 0
CODE_FAILURE = -1
CODE_CONFLICT = -2
CODE_NOT_FOUND = -3
CODE_NOT_READY = -4
CODE_REFUSED = -8

REASON_AGENT_AWAY = "agentAway"
REASON_AGENT_TIMEOUT = "agentTimeout"
REASON_SIGN_WRONG = "signWrong"

# how old the last word of an agent may be before it is away
AGENT_AWAY_SEC = 150
HEARTBEAT_SEC_DEFAULT = 60
# a signed message older or newer than this is refused
SIGN_TIME_SLACK_MS = 5 * 60 * 1000
# how long the result of a task is kept
RESULT_KEEP_SEC = 3600

CONTENT_INDEX_CHAR_MAX_DEFAULT = 20000
NOTE_KEEP_SIZE_MAX_DEFAULT = 2 * 1024 * 1024
EXCLUDE_NAME_DEFAULT_LIST = [".obsidian", ".trash", ".git", "node_modules", ".DS_Store", "Thumbs.db"]
NOTE_SUFFIX_DEFAULT_LIST = [".md", ".markdown"]


# ------------------------------------------------------------------- ids, keys

def id_make(length=ID_LENGTH):
    """an id (id-format.md): random 0-9 a-z, nothing said in it."""
    return "".join(secrets.choice(ID_CHARS) for _ in range(length))


def secret_make():
    return "".join(secrets.choice(ID_CHARS) for _ in range(SECRET_LENGTH))


def pk_space(service_id):
    return f"s#{service_id}"


def pk_agent(agent_id):
    return f"a#{agent_id}"


def pk_vault(vault_id):
    return f"v#{vault_id}"


def sk_agent(agent_id):
    return f"{SK_AGENT_PREFIX}{agent_id}"


def sk_vault(vault_id):
    return f"{SK_VAULT_PREFIX}{vault_id}"


def sk_task(task_id):
    return f"{SK_TASK_PREFIX}{task_id}"


def sk_file(file_id):
    return f"{SK_FILE_PREFIX}{file_id}"


def sk_link(src_id, seq):
    return f"{SK_LINK_PREFIX}{src_id}#{int(seq):04d}"


def sk_move(move_id):
    return f"{SK_MOVE_PREFIX}{move_id}"


def sk_link_prefix(src_id):
    return f"{SK_LINK_PREFIX}{src_id}#"


def gsi_path_pk(vault_id):
    return f"v#{vault_id}#p"


def gsi_backlink_pk(vault_id, dst_id):
    return f"v#{vault_id}#b#{dst_id}"


def gsi_child_pk(vault_id, parent_id):
    return f"v#{vault_id}#c#{parent_id}"


# ---------------------------------------------------------------------- paths
#
# a path of a vault is relative to its root, parts joined by "/", no "/" at either end:
# "folder/note.md"; the root itself is "". a name is compared, sorted and found by its key:
# its NFC form in lowercase (a mac writes names decomposed, obsidian finds them whatever the case).

def text_key(text):
    return unicodedata.normalize("NFC", str(text or "")).lower()


def path_norm(path):
    """a path as it is kept: NFC, "/" between parts, none at either end, no "." or empty part."""
    part_list = [part for part in unicodedata.normalize("NFC", str(path or "")).replace("\\", "/").split("/") if part not in ("", ".")]
    return "/".join(part_list)


def path_key(path):
    return text_key(path_norm(path))


def path_parent(path):
    return path.rsplit("/", 1)[0] if "/" in path else ""


def path_name(path):
    return path.rsplit("/", 1)[-1]


def name_ext(name):
    """".md" of "note.md", "" of a name without one (a name starting with a dot has none)."""
    index = name.rfind(".")
    return name[index:].lower() if index > 0 else ""


def name_why(name):
    """'' when a name may be given to a file or a folder of a vault, else why not."""
    text = str(name or "")
    if not text.strip():
        return "a name is not empty"
    if text != text.strip():
        return "a name does not begin or end with a space"
    if text.startswith("."):
        return "a name does not begin with a dot (such a file is hidden)"
    found = [char for char in NAME_CHAR_FORBIDDEN if char in text]
    if found:
        return f"a name holds none of {' '.join(NAME_CHAR_FORBIDDEN)} (it holds {''.join(found)})"
    if len(text.encode("utf-8")) > 255:
        return "a name is 255 bytes at most"
    return ""


def version_is_before(version, floor):
    """whether a version of the agent (1.0.0) is older than another. a version that is no
    dotted number (a stand-in, an agent that never said one) is not said to be older."""
    try:
        return tuple(int(part) for part in str(version).split(".")) < tuple(int(part) for part in str(floor).split("."))
    except ValueError:
        return False


def path_why(path):
    """'' when a path may be given to a new file or folder of a vault, else why not."""
    if not path or path != path_norm(path):
        return "a path of the vault is its parts joined by /, none empty"
    for part in path.split("/"):
        why = name_why(part)
        if why:
            return f"{part}: {why}"
    return ""


def note_path_get(path, note_suffix_list=None):
    """the path of a new note as it is written: ".md" added (the first suffix of the vault) when its
    name does not end with a suffix of a note already ("a/Note" -> "a/Note.md", "v1.2" -> "v1.2.md")."""
    suffix_list = [str(one).lower() for one in (note_suffix_list or NOTE_SUFFIX_DEFAULT_LIST)] or list(NOTE_SUFFIX_DEFAULT_LIST)
    path = path_norm(path)
    if not path or name_ext(path_name(path)) in suffix_list:
        return path
    return path + suffix_list[0]


def path_new_why(path_old, path_new, kind):
    """'' when a file at path_old may be moved to path_new, else why not (what the disk says is not
    asked here: whether something lies there already)."""
    if not path_new or path_new != path_norm(path_new):
        return "the new path is a path of the vault: parts joined by /, none empty"
    for part in path_new.split("/"):
        why = name_why(part)
        if why:
            return f"{part}: {why}"
    if kind != KIND_DIR and name_ext(path_name(path_new)) != name_ext(path_name(path_old)):
        return f"a file keeps its kind: its name ends with {name_ext(path_name(path_old)) or 'no suffix'}"
    if path_key(path_new) == path_key(path_old) and path_new == path_old:
        return "the new path is the path it has"
    return ""


# ----------------------------------------------------------------------- rows

def file_row_build(vault_id, file_id, path, kind, parent_id, size=0, mtime_ms=0, extra=None):
    """the row of a file or a folder (kind dir | note | file). extra: what a note has more
    (hash, linkCount, isKept: its text is kept in the bucket, title, tagList)."""
    name = path_name(path)
    row = {
        "pk": pk_vault(vault_id), "sk": sk_file(file_id),
        "fileId": file_id, "path": path, "name": name, "parentId": parent_id or "", "kind": kind,
        "ext": "" if kind == KIND_DIR else name_ext(name), "size": int(size), "mtimeMs": int(mtime_ms),
        "gsi1pk": gsi_path_pk(vault_id), "gsi1sk": path_key(path),
        "gsi2pk": gsi_child_pk(vault_id, parent_id or ""), "gsi2sk": f"{'0' if kind == KIND_DIR else '1'}#{text_key(name)}",
    }
    row.update(extra or {})
    return row


def link_row_build(vault_id, src_id, seq, link):
    """the row of a link written in a note. link: { dst ('' while its target is not found), raw (the
    target as written, with its #heading), alias, linkKind, line (from 1), context (its line, cut) }.
    only a link whose target is found is in the index of backlinks."""
    row = {
        "pk": pk_vault(vault_id), "sk": sk_link(src_id, seq), "src": src_id, "seq": int(seq),
        "dst": link.get("dst") or "", "raw": link.get("raw") or "", "alias": link.get("alias") or "",
        "linkKind": link.get("linkKind") or LINK_KIND_WIKI, "line": int(link.get("line") or 0),
        "context": str(link.get("context") or "")[:CONTEXT_LENGTH_MAX],
    }
    if row["dst"]:
        row["gsi1pk"] = gsi_backlink_pk(vault_id, row["dst"])
        row["gsi1sk"] = f"{src_id}#{int(seq):04d}"
    return row


def file_public(row):
    """a file row as a page reads it. hash: the sha1 of the bytes of a note as its agent last read
    them, what a write says it started from (hashBase); '' for what is no note, and where the row was
    answered by an index (a list of a folder, a hit of a search), which does not carry it."""
    return {
        "fileId": row.get("fileId"), "path": row.get("path"), "name": row.get("name"), "parentId": row.get("parentId") or "",
        "kind": row.get("kind"), "ext": row.get("ext") or "", "size": int(row.get("size") or 0), "mtimeMs": int(row.get("mtimeMs") or 0),
        "linkCount": int(row.get("linkCount") or 0), "isKept": bool(row.get("isKept")), "hash": row.get("hash") or "",
    }


def link_public(row):
    return {
        "src": row.get("src"), "seq": int(row.get("seq") or 0), "dst": row.get("dst") or "", "raw": row.get("raw") or "",
        "alias": row.get("alias") or "", "linkKind": row.get("linkKind") or LINK_KIND_WIKI, "line": int(row.get("line") or 0),
        "context": row.get("context") or "",
    }


def note_key(vault_id, file_id):
    """where the text of a note is kept in the bucket (gzip), while the vault keeps note texts."""
    return f"note/{vault_id}/{file_id}"


def stage_key(vault_id, file_id, mtime_ms, size):
    """where the bytes of a file wait for a page (removed by the bucket after some days). the
    key says which state of the file it is, so a file that changed is staged again."""
    return f"stage/{vault_id}/{file_id}-{int(mtime_ms)}-{int(size)}"


def write_key(vault_id, write_id):
    """where the text of a note waits for the agent that writes it (gzip): put by the provider,
    removed by it when the write was answered, and by the bucket after a day like everything below
    stage/. an agent reaches it with the credential it has (stage/ of its vaults)."""
    return f"stage/{vault_id}/write/{write_id}"


def text_hash(text):
    """the sha256 of a text as a write names it (textHash): what the agent compares with what it
    read from the bucket, so it writes the text the provider signed and no other."""
    return hashlib.sha256(str(text).encode("utf-8")).hexdigest()


def setting_default_get():
    """the setting of a new vault."""
    return {
        "excludeNameList": list(EXCLUDE_NAME_DEFAULT_LIST),
        "noteSuffixList": list(NOTE_SUFFIX_DEFAULT_LIST),
        # the text of each note kept in the bucket, so it is read without the agent
        "isNoteKept": True,
        "noteKeepSizeMax": NOTE_KEEP_SIZE_MAX_DEFAULT,
        # the text of the notes indexed char by char at the agent, up to charMax characters a note
        "contentIndex": {"isOn": True, "charMax": CONTENT_INDEX_CHAR_MAX_DEFAULT},
        # how often the agent looks at the vault again by itself, 0 for never
        "scanIntervalMin": 30,
        # read only (false): nothing of the vault is changed from a page. editable: its notes may be
        # written, notes and folders made, its files moved and renamed (the agent must be able to
        # write where the vault lies)
        "isEditable": False,
        "hotkey": {},
    }


# ----------------------------------------------------------------- signatures
#
# a task (provider -> agent) and a connect request (agent -> provider) carry an hmac-sha256 of
# what they say, with the secret only the provider and that agent hold.

def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sign_make(secret, value):
    return hmac.new(str(secret).encode("utf-8"), canonical(value).encode("utf-8"), hashlib.sha256).hexdigest()


def task_build(secret, agent_id, op, params, time_ms, task_id=None):
    """a task as it goes into the queue of an agent."""
    task = {"version": PROTOCOL_VERSION, "taskId": task_id or id_make(16), "agentId": agent_id, "op": op, "params": params or {}, "timeMs": int(time_ms)}
    task["sign"] = sign_make(secret, task)
    return task


def task_verify(secret, task, agent_id):
    """None when the task is one the provider signed for this agent, else what is wrong."""
    if not isinstance(task, dict) or task.get("agentId") != agent_id or not isinstance(task.get("op"), str):
        return "not a task of this agent"
    body = {key: value for key, value in task.items() if key != "sign"}
    if not hmac.compare_digest(sign_make(secret, body), str(task.get("sign") or "")):
        return "its signature is wrong"
    return None


def connect_build(secret, agent_id, time_ms):
    """the parameters of the public api agentConnect."""
    params = {"agentId": agent_id, "timeMs": int(time_ms), "nonce": id_make(16)}
    params["sign"] = sign_make(secret, {"connect": params})
    return params


def connect_verify(secret, params, time_ms):
    body = {key: params.get(key) for key in ("agentId", "timeMs", "nonce")}
    if not hmac.compare_digest(sign_make(secret, {"connect": body}), str(params.get("sign") or "")):
        return "its signature is wrong"
    if abs(int(time_ms) - int(params.get("timeMs") or 0)) > SIGN_TIME_SLACK_MS:
        return "its time is too far from now"
    return None


def result_row_build(agent_id, task_id, code, message, data, time_ms):
    return {
        "pk": pk_agent(agent_id), "sk": sk_task(task_id), "taskId": task_id, "code": int(code), "message": message or "",
        "data": data, "timeMs": int(time_ms), "expireAt": int(time_ms) // 1000 + RESULT_KEEP_SEC,
    }


# ------------------------------------------------------------------ join token
#
# what an agent is installed with: where the backend is asked, which space it is of, who it
# is, its secret. one text, handed by the page that made the agent.

def join_token_build(api_url, service_id, agent_id, secret):
    text = canonical({"apiUrl": api_url, "serviceId": service_id, "agentId": agent_id, "secret": secret})
    return base64.urlsafe_b64encode(text.encode("utf-8")).decode("ascii").rstrip("=")


def join_token_read(token):
    """{ apiUrl, serviceId, agentId, secret }, or None for a text that is no join token."""
    try:
        text = str(token or "").strip()
        found = json.loads(base64.urlsafe_b64decode(text + "=" * (-len(text) % 4)).decode("utf-8"))
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(found, dict) or not all(isinstance(found.get(key), str) and found.get(key) for key in ("apiUrl", "serviceId", "agentId", "secret")):
        return None
    return found
