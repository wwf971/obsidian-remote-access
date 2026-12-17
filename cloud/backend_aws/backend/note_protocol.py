# what the rows of web-note are: the keys of the one table, the names of its indexes and
# what they answer, the kinds of node, the built-in relationships, the shapes a page is
# answered, and how the text of a note names other nodes. the design:
# @cloud/doc/web-note.md (the model), @cloud/doc/web-note-data.md (the table, the apis).
#
# standalone: the standard library. nothing here reads or writes: note_vault.py does.

import json
import re
import unicodedata

# ---------------------------------------------------------------- the kinds

KIND_VAULT = "vault"
KIND_TOPIC = "topic"
KIND_NOTE = "note"
KIND_ASSET = "asset"
KIND_REL = "rel"
KIND_LIST = [KIND_VAULT, KIND_TOPIC, KIND_NOTE, KIND_ASSET, KIND_REL]
# the kinds a person looks for by name: what the index holds
KIND_INDEXED_LIST = [KIND_TOPIC, KIND_NOTE]

STATE_LIVE = "live"
STATE_TRASHED = "trashed"
# an asset whose bytes were not confirmed yet: answered by assetCreate, never a row of a node
STATE_PENDING = "pending"
VAULT_STATE_REMOVING = "removing"

ROLE_DEFAULT = "default"
ROLE_TRASH = "trash"
ROLE_ASSET_TRASH = "assetTrash"

NAME_DEFAULT_TOPIC = "Default"
NAME_TRASH_TOPIC = "Trash"
NAME_ASSET_TRASH_NOTE = "Asset trash"

# -------------------------------------------------- the built-in relationships

REL_CONTAIN = "CONTAIN"
REL_COLLECT = "COLLECT"
REL_REFER = "REFER"
REL_BUILTIN_LIST = [REL_CONTAIN, REL_COLLECT, REL_REFER]

# what a container of a kind may contain
CONTAIN_KIND_DICT = {
    KIND_VAULT: [KIND_TOPIC, KIND_REL],
    KIND_TOPIC: [KIND_TOPIC, KIND_NOTE],
    KIND_NOTE: [KIND_ASSET],
}
REL_BUILTIN_DICT = {
    REL_CONTAIN: {
        "name": "contains", "nameInverse": "is in", "says": "the target lives in the source: every node except the vault is contained by exactly one node",
        "srcKindList": [KIND_VAULT, KIND_TOPIC, KIND_NOTE], "dstKindList": [KIND_TOPIC, KIND_NOTE, KIND_ASSET, KIND_REL], "color": "",
    },
    REL_COLLECT: {
        "name": "collects", "nameInverse": "is collected by", "says": "the source also gathers the target, which lives elsewhere",
        "srcKindList": [KIND_TOPIC], "dstKindList": [KIND_TOPIC, KIND_NOTE, KIND_ASSET], "color": "",
    },
    REL_REFER: {
        "name": "refers to", "nameInverse": "is referred to by", "says": "the text of the source names the target; written when a note is saved, never by hand",
        "srcKindList": [KIND_NOTE], "dstKindList": [KIND_TOPIC, KIND_NOTE, KIND_ASSET], "color": "",
    },
}
# the kinds a relationship a person makes joins, when it says none
REL_KIND_DEFAULT_LIST = [KIND_TOPIC, KIND_NOTE]
REL_KIND_ALLOWED_LIST = [KIND_TOPIC, KIND_NOTE, KIND_ASSET]

ORDER_RANK = "rank"
ORDER_TIME = "time"
ORDER_LIST = [ORDER_RANK, ORDER_TIME]

# ------------------------------------------------------------------- events

EVENT_VAULT_CREATE = "vaultCreate"
EVENT_NODE_CREATE = "nodeCreate"
EVENT_NODE_VERSION = "nodeVersion"
# the version a node is at changed in place (a note saved without a new version): its version stays
EVENT_NODE_EDIT = "nodeEdit"
EVENT_EDGE_PUT = "edgePut"
EVENT_EDGE_SET = "edgeSet"
EVENT_EDGE_END = "edgeEnd"
EVENT_EDGE_MOVE = "edgeMove"
EVENT_NODE_PURGE = "nodePurge"

REASON_TRASH = "trash"
REASON_RESTORE = "restore"
REASON_COLLECT = "collect"
REASON_SWEEP = "sweep"
REASON_TEXT = "text"
REASON_MOVE_UP = "moveUp"
REASON_PURGE = "purge"

# work a request left on a node (a row pending#{nodeId} of the vault): what is left to do
PENDING_UPLOAD = "upload"            # an asset whose bytes were not confirmed yet
PENDING_REFER = "refer"              # the REFER edges of a note not all written from its text
PENDING_ASSET_TRASH = "assetTrash"   # the assets of a removed note not all in the asset trash
PENDING_ASSET_RESTORE = "assetRestore"   # the assets of a restored note not all taken back
PENDING_MOVE_UP = "moveUp"           # the things of a removed topic not all moved to its container
PENDING_PURGE = "purge"              # the rows and the objects of a purged node not all removed

# --------------------------------------------------------- codes and reasons

CODE_BAD = -1
CODE_CONFLICT = -2
CODE_NOT_FOUND = -3
CODE_NOT_READY = -4
CODE_REFUSED = -8
CODE_LIMIT = -10

REASON_VERSION_CHANGED = "versionChanged"
REASON_BUSY = "busy"
REASON_EXISTS = "exists"
REASON_BUILTIN = "builtin"
REASON_KIND = "kind"
REASON_LOOP = "loop"
REASON_TOPIC_NOT_EMPTY = "topicNotEmpty"
REASON_NOT_LIVE = "notLive"
REASON_NOT_TRASHED = "notTrashed"
REASON_REL_RESERVED = "relReserved"
REASON_REL_USED = "relUsed"
REASON_NOT_UPLOADED = "notUploaded"
REASON_REMOVE_UNFINISHED = "removeUnfinished"
REASON_VAULT_REMOVING = "vaultRemoving"
REASON_LINK_READ_ONLY = "linkReadOnly"
REASON_LINK_API_NOT_ALLOWED = "linkApiNotAllowed"
REASON_LINK_UNKNOWN = "linkUnknown"
REASON_LINK_UNAVAILABLE = "linkUnavailable"
REASON_LINK_TARGET = "linkTarget"
REASON_INDEX_OFF = "indexOff"
REASON_INDEX_AWAY = "indexAway"
REASON_PACKAGE_GONE = "packageGone"
REASON_HASH_DIFFERS = "hashDiffers"
REASON_SIZE_DIFFERS = "sizeDiffers"

PERMISSION_READ = "read"
PERMISSION_EDIT = "edit"
LINK_PERMISSION_LIST = [
    {"id": PERMISSION_READ, "label": "Read", "says": "read the note: its text, its metadata, the pictures and files it shows"},
    {"id": PERMISSION_EDIT, "label": "Edit", "says": "change the text and the metadata of the note, and add pictures and files to it"},
]

# ------------------------------------------------------------------ the keys

INDEX_LIST = ["gsi1", "gsi2", "gsi3"]
# what an index answers of a row beside its keys (projection INCLUDE): an edge whole, and of a
# head its id alone (a list of nodes by name or by time reads their heads again, by id, so what
# it answers is never older than the head). dynamodb takes at most 20 such attributes in an
# index, and 100 over all the indexes of a table (GSI_INCLUDE_COUNT_MAX)
GSI_INCLUDE_LIST = [
    "nodeId",
    "src", "srcKind", "rel", "dst", "dstKind", "srcBind", "relBind", "dstBind", "srcAt", "relAt", "dstAt",
    "data", "seqFrom", "timeFromMs", "actor",
]
GSI_INCLUDE_COUNT_MAX = 20
GSI_INCLUDE_TABLE_COUNT_MAX = 100

SEQ_WIDTH = 12
VERSION_WIDTH = 8
TIME_WIDTH = 15

SK_SPACE = "space"
SK_VAULT_PREFIX = "vault#"
SK_CLOCK = "clock"
SK_HEAD = "head"
SK_VERSION_PREFIX = "v#"
SK_EDGE_PREFIX = "e#"
SK_ENDED_PREFIX = "x#"
SK_POINTER_PREFIX = "h#"
SK_PENDING_PREFIX = "pending#"
SK_REGISTRY = "registry"
SK_PACKAGE_PREFIX = "pkg#"
PK_SYS_VAULT = "sys#vault"
# after every text a key may hold: the upper bound of a range of keys with a prefix
KEY_END = "￿"

ID_REGEX = re.compile(r"^[0-9a-z]{6,32}$")


def seq_text(seq):
    return str(int(seq)).zfill(SEQ_WIDTH)


def version_text(version):
    return str(int(version)).zfill(VERSION_WIDTH)


def time_text_key(time_ms):
    return str(max(0, int(time_ms))).zfill(TIME_WIDTH)


def pk_space(service_id):
    return f"s#{service_id}"


def sk_vault(vault_id):
    return f"{SK_VAULT_PREFIX}{vault_id}"


def pk_vault(vault_id):
    return f"v#{vault_id}"


def pk_event(vault_id):
    return f"v#{vault_id}#ev"


def pk_node(vault_id, node_id):
    return f"v#{vault_id}#n#{node_id}"


def sk_version(version):
    return f"{SK_VERSION_PREFIX}{version_text(version)}"


def sk_edge(rel_id, dst_id):
    return f"{SK_EDGE_PREFIX}{rel_id}#{dst_id}"


def sk_edge_prefix(rel_id=None):
    return f"{SK_EDGE_PREFIX}{rel_id}#" if rel_id else SK_EDGE_PREFIX


def sk_ended(seq_to, rel_id, dst_id):
    return f"{SK_ENDED_PREFIX}{seq_text(seq_to)}#{rel_id}#{dst_id}"


def sk_pointer(seq):
    return f"{SK_POINTER_PREFIX}{seq_text(seq)}"


def sk_pending(node_id, kind):
    return f"{SK_PENDING_PREFIX}{node_id}#{kind}"


def pk_registry(registry_id):
    return f"r#{registry_id}"


def sk_package(name):
    return f"{SK_PACKAGE_PREFIX}{name}"


def sk_package_version(name, version):
    return f"{SK_PACKAGE_PREFIX}{name}#v#{version}"


def gsi_in_pk(vault_id, dst_id):
    return f"v#{vault_id}#in#{dst_id}"


def gsi_out_pk(vault_id, src_id, rel_id):
    return f"v#{vault_id}#out#{src_id}#{rel_id}"


def gsi_kind_pk(vault_id, kind):
    return f"v#{vault_id}#k#{kind}"


def name_key(name):
    """the key of a name: its NFC form in lowercase, so a name is found whatever its case
    and whichever way its accents were written."""
    return unicodedata.normalize("NFC", str(name or "")).lower()


def name_clean(name):
    """a name as kept: NFC, no line break, no space at either end."""
    return " ".join(unicodedata.normalize("NFC", str(name or "")).split())


# ------------------------------------------------------------- the objects


def note_key(vault_id, note_id, version, edit=""):
    """the object of the text of a version of a note. edit: what a save in place names its text
    by (a part of its hash), so the text a version held stays whole until the save is written,
    and an older version that shares no text loses nothing."""
    return f"note/{vault_id}/{note_id}/{version_text(version)}" + (f"-{edit}" if edit else "")


def note_key_of_version_is(key, vault_id, note_id, version):
    """whether an object of a text was made for this version (by its save, or a save in place of
    it), and so is no older version's too."""
    base = note_key(vault_id, note_id, version)
    return key == base or key.startswith(f"{base}-")


def asset_key(vault_id, asset_id, version):
    return f"asset/{vault_id}/{asset_id}/{version_text(version)}"


def registry_key(registry_id, name, version, file_name):
    return f"registry/{registry_id}/{name}/{version}/{file_name}"


# ------------------------------------------------------------- rows written


def head_index_set(row):
    """the index keys of a head: there while it is live, so what is in the trash is in no list."""
    if row.get("state") == STATE_LIVE:
        row["gsi2pk"] = gsi_kind_pk(row["vaultId"], row["kind"])
        row["gsi2sk"] = f"{row['nameKey']}#{row['nodeId']}"
        row["gsi3pk"] = gsi_kind_pk(row["vaultId"], row["kind"])
        row["gsi3sk"] = f"{time_text_key(row['timeChangedMs'])}#{row['nodeId']}"
    else:
        for key in ("gsi2pk", "gsi2sk", "gsi3pk", "gsi3sk"):
            row.pop(key, None)
    return row


def edge_index_set(row, vault_id):
    """the index keys of an edge: who it points at, and where it stands among the edges
    of its source by its rank and by its moment."""
    data = row.get("data") or {}
    row["gsi1pk"] = gsi_in_pk(vault_id, row["dst"])
    row["gsi1sk"] = f"{row['rel']}#{row['src']}"
    row["gsi2pk"] = gsi_out_pk(vault_id, row["src"], row["rel"])
    row["gsi2sk"] = f"{data.get('rank') or 'z'}#{row['dst']}"
    row["gsi3pk"] = gsi_out_pk(vault_id, row["src"], row["rel"])
    row["gsi3sk"] = f"{time_text_key(data.get('timeMs') or 0)}#{row['dst']}"
    return row


KEY_ATTRIBUTE_LIST = ["pk", "sk"] + [f"{index}{part}" for index in INDEX_LIST for part in ("pk", "sk")]


def row_plain(row):
    """a row without its keys: what an answer is made of."""
    return {key: value for key, value in row.items() if key not in KEY_ATTRIBUTE_LIST}


# seq: the event its version was made at; seqEdit: the event of its last change, a new version or
# a change in place (absent: seq). a save is made on the seqEdit a page read
NODE_PUBLIC_LIST = [
    "vaultId", "nodeId", "kind", "role", "name", "version", "seq", "seqEdit", "containerId", "state", "meta", "content", "trash",
    "timeCreatedMs", "timeChangedMs", "zoneMin", "actor",
]
EDGE_PUBLIC_LIST = [
    "src", "srcKind", "rel", "dst", "dstKind", "srcBind", "relBind", "dstBind", "srcAt", "relAt", "dstAt", "data",
    "seqFrom", "timeFromMs", "actor",
]
EDGE_ENDED_LIST = ["seqTo", "timeToMs", "actorEnd", "reason"]
# editCount, seqEdit, timeEditMs, actorEdit: of the saves in place of the version, after it was made
VERSION_PUBLIC_LIST = ["version", "seq", "timeMs", "zoneMin", "actor", "name", "meta", "content", "changeList", "editCount", "seqEdit", "timeEditMs", "actorEdit"]


def node_public(row):
    if row is None:
        return None
    node = {key: row[key] for key in NODE_PUBLIC_LIST if key in row}
    node.setdefault("role", "")
    node.setdefault("meta", {})
    node.setdefault("content", {})
    # a node last changed before changes in place were kept: its last change made its version
    if "seq" in node:
        node.setdefault("seqEdit", node["seq"])
    return node


def edge_public(row):
    if row is None:
        return None
    edge = {key: row[key] for key in EDGE_PUBLIC_LIST + EDGE_ENDED_LIST if key in row}
    edge.setdefault("data", {})
    return edge


def version_public(row):
    return {key: row[key] for key in VERSION_PUBLIC_LIST if key in row}


def event_public(row):
    return row_plain(row)


def rel_builtin_node(vault_id, rel_id):
    """a built-in relationship as a node: the same in every vault, one version, no row."""
    define = REL_BUILTIN_DICT[rel_id]
    return {
        "vaultId": vault_id, "nodeId": rel_id, "kind": KIND_REL, "role": "", "name": define["name"], "nameKey": name_key(define["name"]),
        "version": 1, "seq": 0, "containerId": vault_id, "state": STATE_LIVE, "meta": {},
        "content": {
            "nameInverse": define["nameInverse"], "says": define["says"], "srcKindList": list(define["srcKindList"]),
            "dstKindList": list(define["dstKindList"]), "color": define["color"], "isBuiltin": True,
        },
        "timeCreatedMs": 0, "timeChangedMs": 0, "zoneMin": 0, "actor": {},
    }


def json_size(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


# ------------------------------------------------- how a note names things

# a node named in the text of a note by its kind and its id: note:{id}, topic:{id},
# asset:{id}, wherever an address stands (a link, a picture, a property of a component)
REFER_REGEX = re.compile(r"(?<![0-9A-Za-z_])(note|topic|asset):([0-9a-z]{6,32})(?![0-9a-z])")
REFER_KIND_LIST = [KIND_NOTE, KIND_TOPIC, KIND_ASSET]


def refer_scan(text):
    """the nodes the text of a note names -> { nodeId: { kind, count } }, in the order
    they are first named (a dict keeps it). an id named under two kinds counts under the
    first."""
    found = {}
    for match in REFER_REGEX.finditer(text or ""):
        kind, node_id = match.group(1), match.group(2)
        if node_id in found:
            if found[node_id]["kind"] == kind:
                found[node_id]["count"] += 1
            continue
        found[node_id] = {"kind": kind, "count": 1}
    return found


def text_brief(text, length=200):
    """the first characters of a text, on one line: what a list shows of a note."""
    return " ".join(str(text or "").split())[:length]
