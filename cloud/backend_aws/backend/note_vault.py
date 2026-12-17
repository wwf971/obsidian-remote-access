# one vault of web-note: how a change of it is written, and how it is read.
# START READING HERE (then note_edit.py: the changes; note_trash.py: the trash and what a
# request leaves unfinished; note_space.py: the vaults of an account, links, the sweep).
# the design: @cloud/doc/web-note.md, @cloud/doc/web-note-data.md.
#
# A WRITE (Writer, VaultCore.write) is one transaction of the table:
#
#   read the clock of the vault (rev = n), and the rows the change depends on
#   check the rules against them
#   one transaction:  the clock: rev = n + 1, seq = seq + k     only if rev is still n
#                     k events, the rows, a pointer in the partition of each node an event names
#   refused because the clock moved?  everything read again, tried again
#
# every row of a vault is written this way and no other, so whatever a write read is still
# what the table holds when it is applied: the rules (one container, no loop, one edge for a
# source, a relationship and a target) hold without a condition of their own. a write reads
# the rows it decides on from the TABLE (consistent), never from an index.
#
# standalone: the standard library, note_protocol.py, note_cloud.py, note_rank.py.

import gzip
import hashlib
import random
import time

from note_cloud import TRANSACT_ACTION_MAX, TableConflict
from note_protocol import (
    CODE_BAD,
    CODE_CONFLICT,
    CODE_LIMIT,
    CODE_NOT_FOUND,
    CODE_REFUSED,
    EVENT_EDGE_END,
    EVENT_EDGE_MOVE,
    EVENT_EDGE_PUT,
    EVENT_NODE_CREATE,
    EVENT_NODE_EDIT,
    EVENT_NODE_VERSION,
    KEY_END,
    KIND_ASSET,
    KIND_INDEXED_LIST,
    KIND_NOTE,
    KIND_REL,
    KIND_TOPIC,
    KIND_VAULT,
    ORDER_LIST,
    ORDER_RANK,
    ORDER_TIME,
    REASON_BUSY,
    REASON_INDEX_OFF,
    REASON_KIND,
    REASON_NOT_LIVE,
    REASON_VAULT_REMOVING,
    REL_BUILTIN_LIST,
    REL_CONTAIN,
    ROLE_ASSET_TRASH,
    ROLE_TRASH,
    SK_CLOCK,
    SK_EDGE_PREFIX,
    SK_ENDED_PREFIX,
    SK_HEAD,
    SK_POINTER_PREFIX,
    SK_VERSION_PREFIX,
    STATE_LIVE,
    VAULT_STATE_REMOVING,
    edge_index_set,
    edge_public,
    event_public,
    gsi_in_pk,
    gsi_kind_pk,
    gsi_out_pk,
    head_index_set,
    json_size,
    name_clean,
    name_key,
    node_public,
    pk_event,
    pk_node,
    pk_space,
    pk_vault,
    rel_builtin_node,
    row_plain,
    seq_text,
    sk_edge,
    sk_edge_prefix,
    sk_ended,
    sk_pointer,
    sk_vault,
    sk_version,
    version_public,
)
from note_rank import rank_after, rank_is_valid

# how many rows of a transaction a write keeps free when it decides whether one more step fits
ROOM_STEP = 10
BATCH_GET_MAX = 100
SEARCH_LIMIT_DEFAULT = 20


class NoteError(Exception):
    """a refusal: { code, message, data }, answered as it is."""

    def __init__(self, code, message, data=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


class Env:
    """what the logic is handed for one call.

    table, bucket   the Table and the Bucket of note_cloud.py
    config          the limits and the like (config_gen.service_config_build)
    time_ms         the moment of the call; zone_min: the zone of whoever reads the answer
    actor           who makes the change: { userId, clientInstanceId, linkId? }
    id_make()       a new id
    indexer         what follows the names of topics and notes into an index (note_index.py), or None
    deadline        a moment (time.monotonic) after which long work stops and says so, or None
    log(level, message)"""

    def __init__(self, table, bucket, config, time_ms, zone_min=0, actor=None, id_make=None, indexer=None, deadline=None, log=None):
        self.table = table
        self.bucket = bucket
        self.config = config
        self.time_ms = int(time_ms)
        self.zone_min = int(zone_min or 0)
        self.actor = dict(actor or {"userId": "", "clientInstanceId": ""})
        self.id_make = id_make
        self.indexer = indexer
        self.deadline = deadline
        self.log = log or (lambda level, message: None)

    def limit(self, name):
        return int(self.config["limit"][name])

    def is_late(self):
        return self.deadline is not None and time.monotonic() > self.deadline


def node_ref(head, version=None):
    """a node as an event names it: its id, its kind, the version it had, its name then."""
    return {"id": head["nodeId"], "kind": head["kind"], "version": int(version if version is not None else head["version"]), "name": head.get("name") or ""}


def text_pack(text):
    data = str(text or "").encode("utf-8")
    return gzip.compress(data, mtime=0), len(data), hashlib.sha256(data).hexdigest()


def text_unpack(data):
    return gzip.decompress(data).decode("utf-8") if data is not None else None


class Writer:
    """one try of a write: what it read, what it will write, the events it takes numbers
    for. nothing is written before commit()."""

    def __init__(self, vault):
        self.vault = vault
        self.env = vault.env
        self.table = vault.env.table
        self.vault_id = vault.vault_id
        clock = self.table.get(pk_vault(self.vault_id), SK_CLOCK)
        if clock is None:
            raise NoteError(CODE_NOT_FOUND, "no such vault")
        self.rev_read = int(clock.get("rev") or 0)
        self.seq_read = int(clock.get("seq") or 0)
        self.seq = self.seq_read
        # a row as it is, with what this write did to it (None: not there)
        self.state_by_key = {}
        self.op_by_key = {}
        # the nodes whose document in the index follows this write, and what is done once it is applied
        self.touch_set = set()
        self.after_list = []
        self.rank_last_by_key = {}

    # ------------------------------------------------------------- rows

    def get(self, pk, sk):
        key = (pk, sk)
        if key not in self.state_by_key:
            self.state_by_key[key] = self.table.get(pk, sk)
        row = self.state_by_key[key]
        return dict(row) if row is not None else None

    def put(self, row, cond=None):
        key = (row["pk"], row["sk"])
        op = {"op": "put", "row": row}
        # a condition said once for a row stays (a row made by this write must not be there before)
        cond = cond or (self.op_by_key.get(key) or {}).get("cond")
        if cond:
            op["cond"] = cond
        self.op_by_key[key] = op
        self.state_by_key[key] = row

    def delete(self, pk, sk):
        key = (pk, sk)
        made_here = (self.op_by_key.get(key) or {}).get("cond") == [("absent",)]
        if made_here:
            # made and taken away by one write: it never was
            del self.op_by_key[key]
        else:
            self.op_by_key[key] = {"op": "delete", "pk": pk, "sk": sk}
        self.state_by_key[key] = None

    def head(self, node_id):
        if node_id in REL_BUILTIN_LIST:
            return rel_builtin_node(self.vault_id, node_id)
        return self.get(pk_node(self.vault_id, node_id), SK_HEAD) if node_id else None

    def head_need(self, node_id, kind_list=None, is_live=True, what="node"):
        head = self.head(node_id) if isinstance(node_id, str) else None
        if head is None:
            raise NoteError(CODE_NOT_FOUND, f"no such {what}")
        if kind_list is not None and head["kind"] not in kind_list:
            raise NoteError(CODE_REFUSED, f"this is a {head['kind']}, not a {' or a '.join(kind_list)}", {"reason": REASON_KIND})
        if is_live and head.get("state") != STATE_LIVE:
            raise NoteError(CODE_REFUSED, f"the {head['kind']} \"{head['name']}\" is in the trash", {"reason": REASON_NOT_LIVE})
        return head

    def edge(self, src_id, rel_id, dst_id):
        return self.get(pk_node(self.vault_id, src_id), sk_edge(rel_id, dst_id))

    # ----------------------------------------------------------- events

    def event(self, event_type, body, ref_list, reason=None):
        """an event takes the next number -> that number. ref_list: [(role, node id)] the
        nodes it names: each gets a pointer to it (a built-in relationship is no node of the
        vault and gets none)."""
        self.seq += 1
        row = dict(body)
        row.update({
            "pk": pk_event(self.vault_id), "sk": seq_text(self.seq), "seq": self.seq, "type": event_type,
            "timeMs": self.env.time_ms, "zoneMin": self.env.zone_min, "actor": dict(self.env.actor),
        })
        if reason:
            row["reason"] = reason
        self.put(row, cond=[("absent",)])
        seen = set()
        for role, node_id in ref_list:
            if not node_id or node_id in REL_BUILTIN_LIST or node_id in seen:
                continue
            seen.add(node_id)
            self.put({"pk": pk_node(self.vault_id, node_id), "sk": sk_pointer(self.seq), "seq": self.seq, "type": event_type, "role": role})
        return self.seq

    # ------------------------------------------------------------ commit

    def action_count(self):
        return len(self.op_by_key) + 1

    def room(self):
        return TRANSACT_ACTION_MAX - self.action_count()

    def commit(self):
        """everything of this write in one transaction, guarded by the clock -> whether
        anything was written. raises TableConflict when another write came first."""
        if not self.op_by_key:
            return False
        if self.action_count() > TRANSACT_ACTION_MAX:
            raise RuntimeError(f"a write of {self.action_count()} rows: a transaction holds {TRANSACT_ACTION_MAX} (the change must be cut)")
        clock = {
            "op": "update", "pk": pk_vault(self.vault_id), "sk": SK_CLOCK,
            "set": {"rev": self.rev_read + 1, "seq": self.seq, "timeMs": self.env.time_ms},
            "cond": [("exists",), ("eq", "rev", self.rev_read)],
        }
        self.table.transact([clock] + list(self.op_by_key.values()))
        return True


class VaultCore:
    """a vault of a space: the write procedure, and the pieces every change is made of."""

    def __init__(self, env, service_id, vault_id, vault_row=None):
        self.env = env
        self.table = env.table
        self.bucket = env.bucket
        self.service_id = service_id
        self.vault_id = vault_id
        self._vault_row = vault_row
        self._rank_last_by_key = {}

    # ------------------------------------------------------------ the vault

    @property
    def vault_row(self):
        """the row of the vault in its space: what says that the vault is of this account."""
        if self._vault_row is None:
            row = self.table.get(pk_space(self.service_id), sk_vault(self.vault_id)) if isinstance(self.vault_id, str) and self.vault_id else None
            if row is None:
                raise NoteError(CODE_NOT_FOUND, "no such vault")
            self._vault_row = row
        return self._vault_row

    def open(self, is_removing_allowed=False):
        """the vault is there, of this space, and not being removed -> self."""
        if self.vault_row.get("state") == VAULT_STATE_REMOVING and not is_removing_allowed:
            raise NoteError(CODE_NOT_FOUND, "this vault is being removed", {"reason": REASON_VAULT_REMOVING})
        return self

    @property
    def builtin(self):
        return self.vault_row.get("builtin") or {}

    # ------------------------------------------------------------- a write

    def write(self, plan):
        """plan(writer) decides the change on what it reads through the writer, and says it
        to the writer; it is run again from nothing when another write of the vault came
        first. -> what plan answered."""
        try_max = self.env.limit("writeTryMax")
        for attempt in range(try_max):
            writer = Writer(self)
            result = plan(writer)
            try:
                writer.commit()
            except TableConflict:
                # the clock moved (or an id was taken): read again
                time.sleep(random.uniform(0, 0.02 * (attempt + 1)))
                continue
            self._rank_last_by_key.update(writer.rank_last_by_key)
            self.after_commit(writer)
            return result
        raise NoteError(CODE_CONFLICT, "the vault is busy with other changes: try again", {"reason": REASON_BUSY})

    def after_commit(self, writer):
        for after in writer.after_list:
            try:
                after()
            except Exception as error:  # noqa: BLE001  the change is written: what follows it never fails it
                self.env.log("warn", f"something after a write failed: {type(error).__name__}: {error}")
        if self.env.indexer is not None and writer.touch_set:
            self.env.indexer.follow(self, sorted(writer.touch_set), writer.seq)

    # --------------------------------------------------------- what is given

    def name_check(self, name, what="name"):
        if not isinstance(name, str) or not name_clean(name):
            raise NoteError(CODE_BAD, f"{what} is a text, not empty")
        cleaned = name_clean(name)
        if len(cleaned) > self.env.limit("nameLengthMax"):
            raise NoteError(CODE_LIMIT, f"a name holds {self.env.limit('nameLengthMax')} characters at most", {"limit": "nameLengthMax"})
        return cleaned

    def meta_check(self, meta):
        if meta is None:
            return {}
        if not isinstance(meta, dict):
            raise NoteError(CODE_BAD, "meta is an object")
        if json_size(meta) > self.env.limit("metaSizeMax"):
            raise NoteError(CODE_LIMIT, f"the metadata of a node holds {self.env.limit('metaSizeMax')} bytes at most", {"limit": "metaSizeMax"})
        return meta

    def data_check(self, data):
        """the JSON on an edge as given: an object, small; rank a rank, timeMs a moment."""
        if data is None:
            return {}
        if not isinstance(data, dict):
            raise NoteError(CODE_BAD, "data is an object")
        if "rank" in data and data["rank"] is not None and not rank_is_valid(data["rank"]):
            raise NoteError(CODE_BAD, "data.rank is a rank: digits and the letters a-z, not ending with 0")
        if "timeMs" in data and data["timeMs"] is not None and (isinstance(data["timeMs"], bool) or not isinstance(data["timeMs"], int) or data["timeMs"] < 0):
            raise NoteError(CODE_BAD, "data.timeMs is a moment: milliseconds, a whole number")
        if json_size(data) > self.env.limit("edgeDataSizeMax"):
            raise NoteError(CODE_LIMIT, f"the JSON on an edge holds {self.env.limit('edgeDataSizeMax')} bytes at most", {"limit": "edgeDataSizeMax"})
        return dict(data)

    def bind_read(self, bind, src_head, rel_head, dst_head, held=None):
        """binds as given ({ src?, rel?, dst? }: 0 or "head" follows HEAD, a number pins that
        version) over those held -> { srcBind, relBind, dstBind }."""
        answer = {"srcBind": 0, "relBind": 0, "dstBind": 0}
        if held:
            answer.update({key: int(held.get(key) or 0) for key in answer})
        if bind is None:
            return answer
        if not isinstance(bind, dict):
            raise NoteError(CODE_BAD, "bind is { src?, rel?, dst? }: 0 (follows HEAD) or a version")
        for end, head in (("src", src_head), ("rel", rel_head), ("dst", dst_head)):
            if end not in bind or bind[end] is None:
                continue
            value = 0 if bind[end] == "head" else bind[end]
            if isinstance(value, bool) or not isinstance(value, int) or value < 0 or value > int(head["version"]):
                raise NoteError(CODE_BAD, f"bind.{end} is 0 (follows HEAD) or a version \"{head['name']}\" has (1 to {head['version']})")
            answer[f"{end}Bind"] = value
        return answer

    # ------------------------------------------------------ pieces of a write

    def rank_append(self, writer, src_id, rel_id):
        """a rank after the last one of the edges a source holds by a relationship."""
        key = (src_id, rel_id)
        last = writer.rank_last_by_key.get(key) or self._rank_last_by_key.get(key)
        if last is None:
            row_list, _cursor = self.table.query(gsi_out_pk(self.vault_id, src_id, rel_id), index="gsi2", limit=1, is_reverse=True)
            last = ((row_list[0].get("data") or {}).get("rank") or "") if row_list else ""
            if not rank_is_valid(last):
                last = ""
        rank = rank_after(last)
        writer.rank_last_by_key[key] = rank
        return rank

    def edge_row_build(self, writer, src_head, rel_head, dst_head, data, seq, bind=None):
        data = dict(data or {})
        if not rank_is_valid(data.get("rank")):
            data["rank"] = self.rank_append(writer, src_head["nodeId"], rel_head["nodeId"])
        if not isinstance(data.get("timeMs"), int):
            data["timeMs"] = self.env.time_ms
        row = {
            "pk": pk_node(self.vault_id, src_head["nodeId"]), "sk": sk_edge(rel_head["nodeId"], dst_head["nodeId"]),
            "src": src_head["nodeId"], "srcKind": src_head["kind"], "rel": rel_head["nodeId"], "dst": dst_head["nodeId"], "dstKind": dst_head["kind"],
            "srcAt": int(src_head["version"]), "relAt": int(rel_head["version"]), "dstAt": int(dst_head["version"]),
            "data": data, "seqFrom": seq, "timeFromMs": self.env.time_ms, "actor": dict(self.env.actor),
        }
        row.update(self.bind_read(bind, src_head, rel_head, dst_head))
        return edge_index_set(row, self.vault_id)

    def edge_row_end(self, writer, edge_row, seq, reason=None):
        """an edge ended: its row taken away, and kept as it was among the ended ones."""
        writer.delete(edge_row["pk"], edge_row["sk"])
        ended = row_plain(edge_row)
        ended.update({
            "pk": edge_row["pk"], "sk": sk_ended(seq, edge_row["rel"], edge_row["dst"]),
            "seqTo": seq, "timeToMs": self.env.time_ms, "actorEnd": dict(self.env.actor),
        })
        if reason:
            ended["reason"] = reason
        writer.put(ended)

    def node_create(self, writer, kind, name, meta, content, container_head, data=None, role="", reason=None, node_id=None, bind=None):
        """a node made in its container: its head, its first version, the CONTAIN edge, one
        event -> (head, edge row)."""
        node_id = node_id or self.env.id_make()
        head = {
            "pk": pk_node(self.vault_id, node_id), "sk": SK_HEAD,
            "vaultId": self.vault_id, "nodeId": node_id, "kind": kind, "role": role, "name": name, "nameKey": name_key(name),
            "version": 1, "containerId": container_head["nodeId"], "state": STATE_LIVE, "meta": meta or {}, "content": content or {},
            "timeCreatedMs": self.env.time_ms, "timeChangedMs": self.env.time_ms, "zoneMin": self.env.zone_min, "actor": dict(self.env.actor),
        }
        seq = writer.event(
            EVENT_NODE_CREATE, {"node": node_ref(head), "container": node_ref(container_head), "name": name},
            [("node", node_id), ("container", container_head["nodeId"])], reason,
        )
        head["seq"] = head["seqEdit"] = seq
        # an id that is taken is refused by the table: the write is tried again with another
        writer.put(head_index_set(head), cond=[("absent",)])
        writer.put(self.version_row_build(head, ["name", "meta", "content"]))
        edge = self.edge_row_build(writer, container_head, rel_builtin_node(self.vault_id, REL_CONTAIN), head, data, seq, bind)
        writer.put(edge)
        writer.touch_set.add(node_id)
        return head, edge

    def version_row_build(self, head, change_list):
        return {
            "pk": head["pk"], "sk": sk_version(head["version"]), "version": int(head["version"]), "seq": head["seq"],
            "timeMs": self.env.time_ms, "zoneMin": self.env.zone_min, "actor": dict(self.env.actor),
            "name": head["name"], "meta": head.get("meta") or {}, "content": head.get("content") or {}, "changeList": list(change_list),
        }

    def node_version(self, writer, head, name=None, meta=None, content=None):
        """the next version of a node, for what differs of what is given -> the head (as it
        was, when nothing differs)."""
        change_list = []
        if name is not None and name != head["name"]:
            change_list.append("name")
        if meta is not None and meta != (head.get("meta") or {}):
            change_list.append("meta")
        if content is not None and content != (head.get("content") or {}):
            change_list.append("content")
        if not change_list:
            return head
        head = dict(head)
        if "name" in change_list:
            head["name"], head["nameKey"] = name, name_key(name)
        if "meta" in change_list:
            head["meta"] = meta
        if "content" in change_list:
            head["content"] = content
        head["version"] = int(head["version"]) + 1
        head["seq"] = writer.event(EVENT_NODE_VERSION, {"node": node_ref(head), "changeList": change_list}, [("node", head["nodeId"])])
        head["seqEdit"] = head["seq"]
        head.update({"timeChangedMs": self.env.time_ms, "zoneMin": self.env.zone_min, "actor": dict(self.env.actor)})
        writer.put(head_index_set(head))
        writer.put(self.version_row_build(head, change_list))
        writer.touch_set.add(head["nodeId"])
        return head

    def node_edit(self, writer, head, name=None, meta=None, content=None):
        """the version a node is at, changed in place for what differs of what is given: no new
        version, one event (nodeEdit) -> the head (as it was, when nothing differs). the row of
        the version holds what it holds now, and counts its changes; what it held before is said
        by the events alone (what changed, when, by whom), not kept."""
        change_list = []
        if name is not None and name != head["name"]:
            change_list.append("name")
        if meta is not None and meta != (head.get("meta") or {}):
            change_list.append("meta")
        if content is not None and content != (head.get("content") or {}):
            change_list.append("content")
        if not change_list:
            return head
        head = dict(head)
        if "name" in change_list:
            head["name"], head["nameKey"] = name, name_key(name)
        if "meta" in change_list:
            head["meta"] = meta
        if "content" in change_list:
            head["content"] = content
        head["seqEdit"] = writer.event(EVENT_NODE_EDIT, {"node": node_ref(head), "changeList": change_list}, [("node", head["nodeId"])])
        head.update({"timeChangedMs": self.env.time_ms, "zoneMin": self.env.zone_min, "actor": dict(self.env.actor)})
        writer.put(head_index_set(head))
        version_row = writer.get(head["pk"], sk_version(head["version"])) or self.version_row_build(head, [])
        version_row.update({
            "name": head["name"], "meta": head.get("meta") or {}, "content": head.get("content") or {},
            "editCount": int(version_row.get("editCount") or 0) + 1, "seqEdit": head["seqEdit"], "timeEditMs": self.env.time_ms,
            "actorEdit": dict(self.env.actor),
        })
        writer.put(version_row)
        writer.touch_set.add(head["nodeId"])
        return head

    def contain_move(self, writer, head, to_head, data=None, reason=None, head_patch=None, bind=None):
        """the CONTAIN edge of a node ended at its container and stated at another: one
        event -> (head, edge row). head_patch: what else of the head changes with it (its
        state, where it lay before the trash). bind: what the ends of the new edge are pinned
        to (a thing restored where it lay); absent: they follow HEAD."""
        from_head = writer.head(head["containerId"])
        edge_old = writer.edge(head["containerId"], REL_CONTAIN, head["nodeId"])
        rel = rel_builtin_node(self.vault_id, REL_CONTAIN)
        seq = writer.event(
            EVENT_EDGE_MOVE,
            {"rel": node_ref(rel), "dst": node_ref(head), "from": node_ref(from_head) if from_head else None, "to": node_ref(to_head), "data": dict(data or {})},
            [("dst", head["nodeId"]), ("from", head["containerId"]), ("to", to_head["nodeId"])], reason,
        )
        if edge_old is not None:
            self.edge_row_end(writer, edge_old, seq, reason)
        edge = self.edge_row_build(writer, to_head, rel, head, data, seq, bind)
        writer.put(edge)
        head = dict(head, containerId=to_head["nodeId"])
        for key, value in (head_patch or {}).items():
            if value is None:
                head.pop(key, None)
            else:
                head[key] = value
        writer.put(head_index_set(head))
        writer.touch_set.add(head["nodeId"])
        return head, edge

    def edge_state(self, writer, src_head, rel_head, dst_head, data, bind=None, reason=None):
        """an edge stated, with its event -> the edge row."""
        seq = writer.event(
            EVENT_EDGE_PUT,
            {"src": node_ref(src_head), "rel": node_ref(rel_head), "dst": node_ref(dst_head), "bind": None, "data": None},
            [("src", src_head["nodeId"]), ("rel", rel_head["nodeId"]), ("dst", dst_head["nodeId"])], reason,
        )
        edge = self.edge_row_build(writer, src_head, rel_head, dst_head, data, seq, bind)
        event_key = (pk_event(self.vault_id), seq_text(seq))
        event_row = writer.state_by_key[event_key]
        event_row["bind"] = {"src": edge["srcBind"], "rel": edge["relBind"], "dst": edge["dstBind"]}
        event_row["data"] = dict(edge["data"])
        writer.put(edge)
        return edge

    def edge_stop(self, writer, edge_row, reason=None):
        """an edge ended, with its event."""
        src_head, rel_head, dst_head = writer.head(edge_row["src"]), writer.head(edge_row["rel"]), writer.head(edge_row["dst"])
        ref_of = lambda head, node_id, kind: node_ref(head) if head else {"id": node_id, "kind": kind, "version": 0, "name": ""}  # noqa: E731
        seq = writer.event(
            EVENT_EDGE_END,
            {"src": ref_of(src_head, edge_row["src"], edge_row["srcKind"]), "rel": ref_of(rel_head, edge_row["rel"], KIND_REL), "dst": ref_of(dst_head, edge_row["dst"], edge_row["dstKind"])},
            [("src", edge_row["src"]), ("rel", edge_row["rel"]), ("dst", edge_row["dst"])], reason,
        )
        self.edge_row_end(writer, edge_row, seq, reason)
        return seq


class VaultRead(VaultCore):
    """what a page reads of a vault."""

    # ------------------------------------------------------------- nodes

    def head_get(self, node_id):
        if not isinstance(node_id, str) or not node_id:
            return None
        if node_id in REL_BUILTIN_LIST:
            return rel_builtin_node(self.vault_id, node_id)
        return self.table.get(pk_node(self.vault_id, node_id), SK_HEAD)

    def head_need(self, node_id, kind_list=None, what="node"):
        head = self.head_get(node_id)
        if head is None:
            raise NoteError(CODE_NOT_FOUND, f"no such {what}")
        if kind_list is not None and head["kind"] not in kind_list:
            raise NoteError(CODE_REFUSED, f"this is a {head['kind']}, not a {' or a '.join(kind_list)}", {"reason": REASON_KIND})
        return head

    def head_dict_get(self, node_id_list):
        """the heads of nodes by their ids (those that are there)."""
        id_list = [node_id for node_id in dict.fromkeys(node_id_list) if isinstance(node_id, str) and node_id]
        head_by_id = {node_id: rel_builtin_node(self.vault_id, node_id) for node_id in id_list if node_id in REL_BUILTIN_LIST}
        key_list = [(pk_node(self.vault_id, node_id), SK_HEAD) for node_id in id_list if node_id not in REL_BUILTIN_LIST]
        for start in range(0, len(key_list), BATCH_GET_MAX):
            for row in self.table.batch_get(key_list[start:start + BATCH_GET_MAX]).values():
                head_by_id[row["nodeId"]] = row
        return head_by_id

    def limit_read(self, limit):
        if limit is None:
            return self.env.limit("listLimitDefault")
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise NoteError(CODE_BAD, "limit is a whole number, 1 at least")
        return min(limit, self.env.limit("listLimitMax"))

    def query(self, *args, **kwargs):
        try:
            return self.table.query(*args, **kwargs)
        except ValueError as error:
            raise NoteError(CODE_BAD, str(error))

    def version_row_get(self, node_id, version):
        if isinstance(version, bool) or not isinstance(version, int) or version < 1:
            raise NoteError(CODE_BAD, "version is a whole number, 1 at least")
        row = self.table.get(pk_node(self.vault_id, node_id), sk_version(version))
        if row is None:
            raise NoteError(CODE_NOT_FOUND, f"this node has no version {version}")
        return row

    def node_at_version(self, head, version_row):
        """a node as one of its versions was: what the version keeps, over what never changes."""
        node = dict(head)
        node.update({
            "name": version_row["name"], "meta": version_row.get("meta") or {}, "content": version_row.get("content") or {},
            "version": version_row["version"], "seq": version_row["seq"], "timeChangedMs": version_row["timeMs"],
            "zoneMin": version_row.get("zoneMin") or 0, "actor": version_row.get("actor") or {},
        })
        return node

    def note_text_read(self, node):
        """the text of a note (as its version says where) -> { text } | { textUrl } for a long one."""
        content = node.get("content") or {}
        key = content.get("textKey")
        if not key:
            return {"text": ""}
        if int(content.get("size") or 0) > int(self.env.config["note"]["textInlineMax"]):
            return {"textUrl": self.bucket.url_get(key, int(self.env.config["url"]["expireSec"]), "text/markdown; charset=utf-8")}
        data = self.bucket.get(key)
        if data is None:
            raise NoteError(CODE_NOT_FOUND, "the text of this note is not there")
        return {"text": text_unpack(data)}

    def node_get(self, node_id, version=None, is_text_included=False):
        head = self.head_need(node_id)
        node = head if version is None else self.node_at_version(head, self.version_row_get(node_id, version))
        answer = {"node": node_public(node)}
        if is_text_included and head["kind"] == KIND_NOTE:
            answer.update(self.note_text_read(node))
        return answer

    def node_list_get(self, node_id_list):
        if not isinstance(node_id_list, list) or any(not isinstance(one, str) for one in node_id_list):
            raise NoteError(CODE_BAD, "nodeIdList is a list of ids")
        if len(node_id_list) > self.env.limit("nodeListCountMax"):
            raise NoteError(CODE_LIMIT, f"a call names {self.env.limit('nodeListCountMax')} nodes at most", {"limit": "nodeListCountMax"})
        head_by_id = self.head_dict_get(node_id_list)
        return {"nodeList": [node_public(head_by_id[node_id]) for node_id in dict.fromkeys(node_id_list) if node_id in head_by_id]}

    # ------------------------------------------------------- what a node holds

    def order_read(self, order, head):
        """the order asked ({ by, isDescending } or rank | time), else the one the node says."""
        if order is None:
            order = (head.get("content") or {}).get("order") or {}
        if isinstance(order, str):
            order = {"by": order}
        if not isinstance(order, dict) or (order.get("by") or ORDER_RANK) not in ORDER_LIST:
            raise NoteError(CODE_BAD, f"order is {{ by: {' | '.join(ORDER_LIST)}, isDescending }}")
        return {"by": order.get("by") or ORDER_RANK, "isDescending": bool(order.get("isDescending"))}

    def is_trash_holder(self, head):
        return head.get("role") in (ROLE_TRASH, ROLE_ASSET_TRASH)

    def child_list(self, node_id, rel_id=None, order=None, cursor=None, limit=None):
        head = self.head_need(node_id)
        rel_id = rel_id or REL_CONTAIN
        self.head_need(rel_id, [KIND_REL], "relationship")
        order = self.order_read(order, head)
        index = "gsi3" if order["by"] == ORDER_TIME else "gsi2"
        row_list, cursor_next = self.query(gsi_out_pk(self.vault_id, node_id, rel_id), index=index, limit=self.limit_read(limit), cursor=cursor, is_reverse=order["isDescending"])
        head_by_id = self.head_dict_get([row["dst"] for row in row_list])
        # what is in the trash is shown by the trash alone
        is_all_shown = self.is_trash_holder(head)
        item_list = [
            {"edge": edge_public(row), "node": node_public(head_by_id[row["dst"]])}
            for row in row_list if row["dst"] in head_by_id and (is_all_shown or head_by_id[row["dst"]].get("state") == STATE_LIVE)
        ]
        return {"itemList": item_list, "cursor": cursor_next, "order": order}

    def edge_out_row_list(self, node_id, rel_id=None):
        """the edges a node is the source of, from its partition (consistent)."""
        return self.table.query_all(pk_node(self.vault_id, node_id), sk_prefix=sk_edge_prefix(rel_id))

    def edge_in_row_list(self, node_id, rel_id=None):
        """the edges pointing at a node, from the index."""
        return self.table.query_all(gsi_in_pk(self.vault_id, node_id), sk_prefix=f"{rel_id}#" if rel_id else None, index="gsi1")

    def edge_list(self, node_id, direction=None):
        self.head_need(node_id)
        if direction not in (None, "out", "in", "both"):
            raise NoteError(CODE_BAD, "direction is out, in or both")
        out_list = self.edge_out_row_list(node_id) if direction in (None, "out", "both") else []
        in_list = self.edge_in_row_list(node_id) if direction in (None, "in", "both") else []
        head_by_id = self.head_dict_get([row["dst"] for row in out_list] + [row["src"] for row in in_list])
        return {
            "outList": [{"edge": edge_public(row), "node": node_public(head_by_id.get(row["dst"]))} for row in out_list],
            "inList": [{"edge": edge_public(row), "node": node_public(head_by_id.get(row["src"]))} for row in in_list],
        }

    def path_get(self, node_id):
        """from the vault down to a node."""
        head = self.head_need(node_id)
        node_list, seen = [head], {head["nodeId"]}
        while head.get("containerId"):
            head = self.head_get(head["containerId"])
            if head is None or head["nodeId"] in seen:
                break
            seen.add(head["nodeId"])
            node_list.append(head)
        return {"nodeList": [node_public(one) for one in reversed(node_list)]}

    def tree_get(self, node_id=None, depth=None):
        """the topics below a node, as deep as asked: { node, childList: [Tree] }; a topic at
        the depth asked has childList null (not read)."""
        depth_max = self.env.limit("treeDepthMax")
        if depth is None:
            depth = 2
        if isinstance(depth, bool) or not isinstance(depth, int) or depth < 0:
            raise NoteError(CODE_BAD, "depth is a whole number")
        head = self.head_need(node_id or self.vault_id, [KIND_VAULT, KIND_TOPIC])

        def below(head, depth_left):
            if depth_left <= 0:
                return {"node": node_public(head), "childList": None}
            row_list = [row for row in self.table.query_all(gsi_out_pk(self.vault_id, head["nodeId"], REL_CONTAIN), index="gsi2") if row.get("dstKind") == KIND_TOPIC]
            head_by_id = self.head_dict_get([row["dst"] for row in row_list])
            # the topic Trash is no part of the tree: what it holds is read by trashList
            child_list = [
                below(head_by_id[row["dst"]], depth_left - 1) for row in row_list
                if row["dst"] in head_by_id and head_by_id[row["dst"]].get("state") == STATE_LIVE and head_by_id[row["dst"]].get("role") != ROLE_TRASH
            ]
            return {"node": node_public(head), "childList": child_list}

        return below(head, min(depth, depth_max))

    def graph_get(self, center_id=None, depth=None, rel_id_list=None, kind_list=None, limit=None):
        """the nodes around a node and the edges among them, as far as asked."""
        depth = 2 if depth is None else depth
        if isinstance(depth, bool) or not isinstance(depth, int) or depth < 0:
            raise NoteError(CODE_BAD, "depth is a whole number")
        depth = min(depth, self.env.limit("graphDepthMax"))
        node_max = min(int(limit or 200), self.env.limit("graphNodeCountMax"))
        kind_list = kind_list or [KIND_VAULT, KIND_TOPIC]
        if not isinstance(kind_list, list) or (rel_id_list is not None and not isinstance(rel_id_list, list)):
            raise NoteError(CODE_BAD, "kindList and relIdList are lists")
        center = self.head_need(center_id or self.vault_id)
        head_by_id = {center["nodeId"]: center}
        edge_by_key = {}
        frontier, is_more = [center["nodeId"]], False
        for _step in range(depth):
            found = []
            for node_id in frontier:
                row_list = self.edge_out_row_list(node_id) + self.edge_in_row_list(node_id)
                for row in row_list:
                    if rel_id_list is not None and row["rel"] not in rel_id_list:
                        continue
                    if row["srcKind"] not in kind_list or row["dstKind"] not in kind_list:
                        continue
                    found.append(row)
            other_list = [node_id for row in found for node_id in (row["src"], row["dst"]) if node_id not in head_by_id]
            other_by_id = self.head_dict_get(other_list)
            frontier = []
            for row in found:
                other_id = row["dst"] if row["src"] in head_by_id else row["src"]
                other = head_by_id.get(other_id) or other_by_id.get(other_id)
                if other is None or other.get("state") != STATE_LIVE or other.get("role") in (ROLE_TRASH, ROLE_ASSET_TRASH):
                    continue
                if other_id not in head_by_id:
                    if len(head_by_id) >= node_max:
                        is_more = True
                        continue
                    head_by_id[other_id] = other
                    frontier.append(other_id)
                edge_by_key[(row["src"], row["rel"], row["dst"])] = row
            if not frontier:
                break
        return {
            "nodeList": [node_public(head) for head in head_by_id.values()],
            "edgeList": [edge_public(row) for row in edge_by_key.values() if row["src"] in head_by_id and row["dst"] in head_by_id],
            "isMore": is_more,
        }

    # ----------------------------------------------------------- lists by kind

    def rel_list(self):
        """the relationships of the vault: the built-in ones, then those a person made, by name."""
        row_list = self.table.query_all(gsi_kind_pk(self.vault_id, KIND_REL), index="gsi2")
        head_by_id = self.head_dict_get([row["nodeId"] for row in row_list])
        made = [head_by_id[row["nodeId"]] for row in row_list if row["nodeId"] in head_by_id]
        return [rel_builtin_node(self.vault_id, rel_id) for rel_id in REL_BUILTIN_LIST] + made

    def recent_list(self, kind=None, limit=None):
        kind = kind or KIND_NOTE
        if kind not in (KIND_TOPIC, KIND_NOTE, KIND_ASSET, KIND_REL):
            raise NoteError(CODE_BAD, "kind is topic, note, asset or rel")
        row_list, _cursor = self.query(gsi_kind_pk(self.vault_id, kind), index="gsi3", limit=self.limit_read(limit), is_reverse=True)
        head_by_id = self.head_dict_get([row["nodeId"] for row in row_list])
        return {"nodeList": [node_public(head_by_id[row["nodeId"]]) for row in row_list if row["nodeId"] in head_by_id and not head_by_id[row["nodeId"]].get("role")]}

    def name_prefix_list(self, text, kind_list, limit):
        """the nodes of some kinds whose names begin with a text, from the table."""
        key = name_key(text)
        found = []
        for kind in kind_list:
            row_list, _cursor = self.query(gsi_kind_pk(self.vault_id, kind), sk_prefix=key or None, index="gsi2", limit=limit)
            found.extend(row_list)
        head_by_id = self.head_dict_get([row["nodeId"] for row in found])
        hit_list = []
        for row in found:
            head = head_by_id.get(row["nodeId"])
            if head is None or head.get("state") != STATE_LIVE or head.get("role") in (ROLE_TRASH, ROLE_ASSET_TRASH):
                continue
            hit_list.append({"node": node_public(head), "markList": [[0, len(key)]] if key else []})
        return hit_list[:limit]

    def node_search(self, query, kind_list=None, limit=None):
        if not isinstance(query, str) or not query.strip():
            raise NoteError(CODE_BAD, "query is a text, not empty")
        kind_list = kind_list or list(KIND_INDEXED_LIST)
        if not isinstance(kind_list, list) or any(kind not in KIND_INDEXED_LIST for kind in kind_list):
            raise NoteError(CODE_BAD, f"kindList names {' and '.join(KIND_INDEXED_LIST)}")
        if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int) or limit < 1):
            raise NoteError(CODE_BAD, "limit is a whole number, 1 at least")
        limit = min(limit or SEARCH_LIMIT_DEFAULT, self.env.limit("searchLimitMax"))
        reason = None
        if self.env.indexer is None:
            reason = {"reason": REASON_INDEX_OFF, "message": "no index service is configured, or it is not reached: names are found by their beginning"}
        else:
            found = self.env.indexer.search(self, query.strip(), kind_list, limit)
            if found.get("reason") is None:
                return {"hitList": found["hitList"], "source": "index"}
            reason = found
        return {"hitList": self.name_prefix_list(query.strip(), kind_list, limit), "source": "table", "reason": reason["reason"], "message": reason.get("message") or ""}

    # -------------------------------------------------------- history of a node

    def version_list(self, node_id, cursor=None, limit=None):
        self.head_need(node_id)
        if node_id in REL_BUILTIN_LIST:
            return {"versionList": [], "cursor": None}
        row_list, cursor_next = self.query(pk_node(self.vault_id, node_id), sk_prefix=SK_VERSION_PREFIX, limit=self.limit_read(limit), cursor=cursor, is_reverse=True)
        return {"versionList": [version_public(row) for row in row_list], "cursor": cursor_next}

    def seq_get(self):
        clock = self.table.get(pk_vault(self.vault_id), SK_CLOCK)
        return int((clock or {}).get("seq") or 0)

    def event_list(self, node_id=None, seq_after=None, cursor=None, limit=None):
        """the events of the vault (after a number: in their order; else the newest first),
        or of one node (the newest first)."""
        limit = self.limit_read(limit)
        if seq_after is not None and (isinstance(seq_after, bool) or not isinstance(seq_after, int) or seq_after < 0):
            raise NoteError(CODE_BAD, "seqAfter is a whole number")
        if node_id:
            self.head_need(node_id)
            row_list, cursor_next = self.query(pk_node(self.vault_id, node_id), sk_prefix=SK_POINTER_PREFIX, limit=limit, cursor=cursor, is_reverse=True)
            seq_list = [row["seq"] for row in row_list if seq_after is None or row["seq"] > seq_after]
            event_by_key = self.table.batch_get([(pk_event(self.vault_id), seq_text(seq)) for seq in seq_list])
            event_list = [event_by_key[key] for key in [(pk_event(self.vault_id), seq_text(seq)) for seq in seq_list] if key in event_by_key]
        elif seq_after is not None:
            event_list, cursor_next = self.query(pk_event(self.vault_id), sk_gt=seq_text(seq_after), limit=limit, cursor=cursor)
        else:
            event_list, cursor_next = self.query(pk_event(self.vault_id), limit=limit, cursor=cursor, is_reverse=True)
        return {"eventList": [event_public(row) for row in event_list], "cursor": cursor_next, "seq": self.seq_get()}

    def version_row_at(self, node_id, seq):
        """the newest version of a node made at or before an event; None when it was not there yet."""
        cursor = None
        while True:
            row_list, cursor = self.table.query(pk_node(self.vault_id, node_id), sk_prefix=SK_VERSION_PREFIX, limit=50, cursor=cursor, is_reverse=True)
            for row in row_list:
                if int(row["seq"]) <= seq:
                    return row
            if not cursor:
                return None

    def node_at(self, node_id, seq, bind=0):
        """a node as it was at an event (or at a version it is pinned to) -> node | None."""
        if node_id in REL_BUILTIN_LIST:
            return rel_builtin_node(self.vault_id, node_id)
        head = self.head_get(node_id)
        if head is None:
            return None
        if bind:
            row = self.table.get(pk_node(self.vault_id, node_id), sk_version(bind))
        else:
            row = self.version_row_at(node_id, seq)
        return self.node_at_version(head, row) if row is not None else None

    def as_of_get(self, node_id, seq):
        """a node as it was at an event, with the edges it stated then: each as stated, the
        node at its other end as IT was then (or at the version the edge pins)."""
        if isinstance(seq, bool) or not isinstance(seq, int) or seq < 0:
            raise NoteError(CODE_BAD, "seq is the number of an event")
        self.head_need(node_id)
        node = self.node_at(node_id, seq)
        if node is None:
            raise NoteError(CODE_NOT_FOUND, "this node was not there at that event")
        pk = pk_node(self.vault_id, node_id)
        edge_list = [row for row in self.table.query_all(pk, sk_prefix=SK_EDGE_PREFIX) if int(row["seqFrom"]) <= seq]
        ended_list = self.table.query_all(pk, sk_between=(f"{SK_ENDED_PREFIX}{seq_text(seq + 1)}", f"{SK_ENDED_PREFIX}{KEY_END}"))
        edge_list.extend(row for row in ended_list if int(row["seqFrom"]) <= seq)
        edge_list.sort(key=lambda row: (row["rel"], (row.get("data") or {}).get("rank") or "", row["dst"]))
        out_list = []
        for row in edge_list:
            other = self.node_at(row["dst"], seq, int(row.get("dstBind") or 0))
            out_list.append({"edge": edge_public(row), "node": node_public(other)})
        return {"node": node_public(node), "outList": out_list, "seq": seq}
