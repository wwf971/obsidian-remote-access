# the trash of a vault, and the work a request leaves unfinished.
#
# THE TRASH. removing a node never deletes it: its CONTAIN edge goes to one of the two
# things every vault has for it, and it stays there for the retention of the vault:
#
#   a topic, a note, a relationship   -> the topic Trash
#   an asset                          -> the note Asset trash
#   a note removed                    its assets go to the asset trash too, each remembering the
#                                     note it came from; the note restored takes back those still there
#   an asset in the trash             any note may collect it (asset_collect) and become the note it belongs to
#
# the edge into the trash says when (data.timeMs: the trash is listed and emptied by it),
# where the node lay (fromId, fromName) and what its edge said there (dataBefore: its rank,
# its moment), so a node restored stands where it stood.
#
# WORK LEFT. a transaction holds 100 rows. a change that needs more (a note removed with
# many assets, a note whose text names many nodes, a topic dissolved, a node purged) is
# cut into several writes, each with its own events; from the first one on, a row of the
# vault (pending#{nodeId}#{kind}) says that work is left on that node, and the last one
# takes it away. pending_run does the rest in the same request; what a request could not
# finish, the daily sweep does (sweep).
#
# standalone: the standard library and the modules beside this one.

from note_protocol import (
    CODE_BAD,
    CODE_NOT_READY,
    CODE_REFUSED,
    EVENT_NODE_PURGE,
    KIND_ASSET,
    KIND_NOTE,
    KIND_REL,
    KIND_TOPIC,
    PENDING_ASSET_RESTORE,
    PENDING_ASSET_TRASH,
    PENDING_MOVE_UP,
    PENDING_PURGE,
    PENDING_REFER,
    PENDING_UPLOAD,
    REASON_COLLECT,
    REASON_KIND,
    REASON_MOVE_UP,
    REASON_NOT_LIVE,
    REASON_NOT_TRASHED,
    REASON_PURGE,
    REASON_REL_USED,
    REASON_REMOVE_UNFINISHED,
    REASON_RESTORE,
    REASON_SWEEP,
    REASON_TOPIC_NOT_EMPTY,
    REASON_TRASH,
    REL_BUILTIN_LIST,
    REL_CONTAIN,
    SK_HEAD,
    SK_PENDING_PREFIX,
    STATE_LIVE,
    STATE_TRASHED,
    edge_public,
    gsi_in_pk,
    gsi_out_pk,
    node_public,
    pk_node,
    pk_vault,
    sk_edge,
    sk_edge_prefix,
    sk_pending,
    time_text_key,
)
from note_edit import VaultEdit
from note_vault import ROOM_STEP, NoteError, node_ref

DAY_MS = 86400000
HOUR_MS = 3600000
DELETE_PAGE = 200
TRASH_KEY_LIST = ["timeMs", "fromId", "fromName", "dataBefore", "bindBefore"]


class VaultTrash(VaultEdit):

    # ------------------------------------------------------------ into the trash

    def trash_holder(self, writer, head):
        """where a node of this kind goes when it is removed."""
        role_key = "assetTrashNoteId" if head["kind"] == KIND_ASSET else "trashTopicId"
        return writer.head_need(self.builtin.get(role_key), what="trash")

    def trash_put(self, writer, head, reason=REASON_TRASH):
        """a node moved into the trash -> (head, edge row)."""
        holder = self.trash_holder(writer, head)
        from_head = writer.head(head["containerId"])
        edge_old = writer.edge(head["containerId"], REL_CONTAIN, head["nodeId"])
        trash = {"timeMs": self.env.time_ms, "fromId": head["containerId"], "fromName": (from_head or {}).get("name") or ""}
        # the edge into the trash stands by the moment it was put there, and keeps what the edge before
        # said, and what its ends were pinned to (a note bound to a version of its topic comes back so)
        data = dict(trash, dataBefore=dict((edge_old or {}).get("data") or {}))
        bind_before = {end: int((edge_old or {}).get(f"{end}Bind") or 0) for end in ("src", "dst")}
        if any(bind_before.values()):
            data["bindBefore"] = bind_before
        return self.contain_move(writer, head, holder, data, reason, {"state": STATE_TRASHED, "trash": trash})

    def node_remove(self, node_id, is_child_moved_up=False):
        head = self.head_need(node_id)
        self.builtin_refuse(head, "removed")
        if head.get("state") != STATE_LIVE:
            raise NoteError(CODE_REFUSED, f"\"{head['name']}\" is in the trash already", {"reason": REASON_NOT_LIVE})
        if head["kind"] == KIND_TOPIC:
            return self.topic_remove(node_id, bool(is_child_moved_up))

        def plan(writer):
            head = writer.head_need(node_id)
            if head["kind"] == KIND_REL and int(head.get("edgeCount") or 0) > 0:
                raise NoteError(CODE_REFUSED, f"{head['edgeCount']} edge(s) use the relationship \"{head['name']}\": end them first", {"reason": REASON_REL_USED, "count": int(head["edgeCount"])})
            head, _edge = self.trash_put(writer, head)
            trashed_list = self.note_asset_trash(writer, head) if head["kind"] == KIND_NOTE else []
            return head, trashed_list

        head, trashed_list = self.write(plan)
        if head["kind"] == KIND_NOTE:
            self.pending_run(node_id, PENDING_ASSET_TRASH)
        return {"node": node_public(head), "assetTrashedList": [node_public(one) for one in trashed_list]}

    def note_asset_trash(self, writer, note_head):
        """the assets a removed note still contains, into the asset trash: as many as fit in
        this write -> those moved."""
        note_id = note_head["nodeId"]
        row_list = self.table.query_all(pk_node(self.vault_id, note_id), sk_prefix=sk_edge_prefix(REL_CONTAIN))
        moved, is_left = [], False
        for row in row_list:
            if writer.room() < ROOM_STEP:
                is_left = True
                break
            asset = writer.head(row["dst"])
            if asset is None:
                # an edge to nothing: taken away
                writer.delete(row["pk"], row["sk"])
                continue
            asset, _edge = self.trash_put(writer, asset)
            # it remembers the note it came from, wherever that note is now
            moved.append(asset)
        self.pending_set(writer, note_id, PENDING_ASSET_TRASH, is_left)
        return moved

    def topic_remove(self, topic_id, is_child_moved_up):
        """a topic into the trash. one that holds something is refused, or its things are
        moved to its container first (several writes when they are many)."""

        def plan(writer):
            head = writer.head_need(topic_id, [KIND_TOPIC])
            row_list = self.table.query_all(pk_node(self.vault_id, topic_id), sk_prefix=sk_edge_prefix(REL_CONTAIN))
            if row_list and not is_child_moved_up:
                raise NoteError(CODE_REFUSED, f"the topic \"{head['name']}\" holds {len(row_list)} thing(s): move or remove them first, or have them moved to its container", {"reason": REASON_TOPIC_NOT_EMPTY, "count": len(row_list)})
            container = writer.head_need(head["containerId"], what="container")
            is_left = False
            for row in row_list:
                if writer.room() < ROOM_STEP * 2:
                    is_left = True
                    break
                child = writer.head(row["dst"])
                if child is None:
                    writer.delete(row["pk"], row["sk"])
                    continue
                data = {key: value for key, value in (row.get("data") or {}).items() if key != "rank"}
                self.contain_move(writer, child, container, data, REASON_MOVE_UP)
            self.pending_set(writer, topic_id, PENDING_MOVE_UP, is_left)
            if is_left:
                return head, False
            head, _edge = self.trash_put(writer, head)
            return head, True

        while True:
            head, is_done = self.write(plan)
            if is_done:
                return {"node": node_public(head), "assetTrashedList": []}
            if self.env.is_late():
                raise NoteError(CODE_NOT_READY, f"the topic \"{head['name']}\" holds much: some of it is moved, ask again to go on", {"reason": REASON_REMOVE_UNFINISHED})

    # ---------------------------------------------------------- out of the trash

    def restore_target(self, writer, head, container_id):
        """where a node goes when it comes back: where it is told to, else where it lay, else
        where things of its kind go by default."""
        default_id = self.builtin.get("defaultTopicId") if head["kind"] == KIND_NOTE else self.vault_id
        candidate_list = [container_id] if container_id else [(head.get("trash") or {}).get("fromId"), None if head["kind"] == KIND_ASSET else default_id]
        for candidate in candidate_list:
            target = writer.head(candidate) if candidate else None
            if target is None or target.get("state") != STATE_LIVE or target.get("role") in ("trash", "assetTrash"):
                if container_id:
                    raise NoteError(CODE_REFUSED, "nothing is restored into what is gone or in the trash", {"reason": REASON_NOT_LIVE})
                continue
            self.contain_kind_check(target, head)
            return target
        raise NoteError(CODE_REFUSED, f"the note \"{(head.get('trash') or {}).get('fromName') or ''}\" this asset belonged to is gone: collect it into another note", {"reason": REASON_NOT_LIVE})

    def trash_out(self, writer, head, target, reason):
        """a node taken out of the trash into a container -> (head, edge row)."""
        holder_edge = writer.edge(head["containerId"], REL_CONTAIN, head["nodeId"]) or {}
        before = dict((holder_edge.get("data") or {}).get("dataBefore") or {})
        bind = None
        if target["nodeId"] != (head.get("trash") or {}).get("fromId"):
            # another place: it is put after what is there, bound to it as it is now
            before.pop("rank", None)
        else:
            # where it lay: bound as it was (a pin to a version that is still there)
            bind_before = dict((holder_edge.get("data") or {}).get("bindBefore") or {})
            bind = {end: value for end, value in bind_before.items() if end in ("src", "dst") and isinstance(value, int) and 0 < value <= int((target if end == "src" else head)["version"])} or None
        return self.contain_move(writer, head, target, before, reason, {"state": STATE_LIVE, "trash": None}, bind=bind)

    def node_restore(self, node_id, container_id=None):
        def plan(writer):
            head = writer.head_need(node_id, is_live=False)
            self.builtin_refuse(head, "restored")
            if head.get("state") != STATE_TRASHED:
                raise NoteError(CODE_REFUSED, f"\"{head['name']}\" is not in the trash", {"reason": REASON_NOT_TRASHED})
            target = self.restore_target(writer, head, container_id)
            head, edge = self.trash_out(writer, head, target, REASON_RESTORE)
            if head["kind"] == KIND_NOTE:
                self.note_asset_restore(writer, head)
            return head, edge

        head, edge = self.write(plan)
        if head["kind"] == KIND_NOTE:
            self.pending_run(node_id, PENDING_ASSET_RESTORE)
        return {"node": node_public(head), "edge": edge_public(edge)}

    def note_asset_restore(self, writer, note_head):
        """the assets of a note that are still in the asset trash, taken back: as many as fit."""
        note_id = note_head["nodeId"]
        holder_id = self.builtin.get("assetTrashNoteId")
        row_list = [row for row in self.table.query_all(pk_node(self.vault_id, holder_id), sk_prefix=sk_edge_prefix(REL_CONTAIN)) if (row.get("data") or {}).get("fromId") == note_id]
        is_left = False
        for row in row_list:
            if writer.room() < ROOM_STEP:
                is_left = True
                break
            asset = writer.head(row["dst"])
            if asset is None or asset.get("state") != STATE_TRASHED:
                continue
            self.trash_out(writer, asset, note_head, REASON_RESTORE)
        self.pending_set(writer, note_id, PENDING_ASSET_RESTORE, is_left)

    def asset_collect(self, asset_id, note_id):
        """an asset in the trash taken over by a note, which becomes the note it belongs to."""

        def plan(writer):
            asset = writer.head_need(asset_id, [KIND_ASSET], is_live=False, what="asset")
            if asset.get("state") != STATE_TRASHED:
                raise NoteError(CODE_REFUSED, f"the asset \"{asset['name']}\" is not in the trash: it is moved by nodeMove", {"reason": REASON_NOT_TRASHED})
            note = writer.head_need(note_id, [KIND_NOTE], what="note")
            if note.get("role"):
                raise NoteError(CODE_REFUSED, "the asset trash collects nothing", {"reason": REASON_KIND})
            holder_edge = writer.edge(asset["containerId"], REL_CONTAIN, asset_id) or {}
            before = dict((holder_edge.get("data") or {}).get("dataBefore") or {})
            if note_id != (asset.get("trash") or {}).get("fromId"):
                before.pop("rank", None)
            return self.contain_move(writer, asset, note, before, REASON_COLLECT, {"state": STATE_LIVE, "trash": None})

        head, edge = self.write(plan)
        return {"node": node_public(head), "edge": edge_public(edge)}

    def trash_list(self, cursor=None, limit=None):
        """what is in the trash, the last removed first: the things of the topic Trash and of
        the note Asset trash as one list."""
        limit = self.limit_read(limit)
        if cursor is not None and (not isinstance(cursor, str) or not cursor):
            raise NoteError(CODE_BAD, "cursor is what the page before answered")
        found = []
        for holder_id in (self.builtin.get("trashTopicId"), self.builtin.get("assetTrashNoteId")):
            row_list, _cursor = self.query(gsi_out_pk(self.vault_id, holder_id, REL_CONTAIN), sk_lt=cursor, index="gsi3", limit=limit + 1, is_reverse=True)
            found.extend(row_list)
        found.sort(key=lambda row: row["gsi3sk"], reverse=True)
        page = found[:limit]
        head_by_id = self.head_dict_get([row["dst"] for row in page])
        root = self.head_get(self.vault_id) or {}
        return {
            "itemList": [{"edge": edge_public(row), "node": node_public(head_by_id[row["dst"]])} for row in page if row["dst"] in head_by_id and not head_by_id[row["dst"]].get("role")],
            "cursor": page[-1]["gsi3sk"] if len(found) > limit else None,
            "retainDay": self.retain_day_get(root),
        }

    def retain_day_get(self, root_head):
        setting = ((root_head or {}).get("content") or {}).get("setting") or {}
        return int((setting.get("trash") or {}).get("retainDay") or self.env.config["trash"]["retainDayDefault"])

    # ------------------------------------------------------------------ for good

    def node_purge(self, node_id, reason=REASON_PURGE):
        """a node of the trash removed for good: the edges pointing at it ended, its head and
        its place in the trash taken away with one event, then its rows and its objects."""
        head = self.head_need(node_id)
        self.builtin_refuse(head, "removed for good")
        if head.get("state") != STATE_TRASHED:
            raise NoteError(CODE_REFUSED, f"\"{head['name']}\" is not in the trash: remove it first", {"reason": REASON_NOT_TRASHED})
        if not self.purge_run(node_id, reason):
            raise NoteError(CODE_NOT_READY, f"\"{head['name']}\" is being removed: ask again to go on", {"reason": REASON_REMOVE_UNFINISHED})
        return {}

    def purge_run(self, node_id, reason=REASON_PURGE):
        """-> whether it is done (False: out of time, a row of the vault says that work is left)."""

        def plan(writer):
            head = writer.head(node_id)
            if head is None:
                return True
            # 1. a note that still contains assets: they go to the asset trash first
            if head["kind"] == KIND_NOTE:
                self.note_asset_trash(writer, head)
                if writer.get(pk_vault(self.vault_id), sk_pending(node_id, PENDING_ASSET_TRASH)) is not None:
                    return False
            # 2. the edges of others pointing at it end, and those it holds go with it
            holder_id = head["containerId"]
            for row in self.table.query_all(gsi_in_pk(self.vault_id, node_id), index="gsi1"):
                if row["rel"] == REL_CONTAIN and row["src"] == holder_id:
                    continue
                if writer.room() < ROOM_STEP * 2:
                    return False
                edge = writer.edge(row["src"], row["rel"], row["dst"])
                if edge is None:
                    continue
                self.edge_stop(writer, edge, reason)
                self.rel_count_drop(writer, edge["rel"])
            for row in self.table.query_all(pk_node(self.vault_id, node_id), sk_prefix=sk_edge_prefix()):
                if row["rel"] in REL_BUILTIN_LIST:
                    continue
                if writer.room() < ROOM_STEP * 2:
                    return False
                if writer.edge(row["src"], row["rel"], row["dst"]) is not None:
                    writer.delete(row["pk"], row["sk"])
                    self.rel_count_drop(writer, row["rel"])
            if writer.room() < ROOM_STEP:
                return False
            # 3. the node itself: one event, its head and its place in the trash gone
            writer.event(EVENT_NODE_PURGE, {"node": node_ref(head), "name": head["name"]}, [("node", node_id), ("container", holder_id)], reason)
            writer.delete(pk_node(self.vault_id, node_id), SK_HEAD)
            writer.delete(pk_node(self.vault_id, holder_id), sk_edge(REL_CONTAIN, node_id))
            self.pending_set(writer, node_id, PENDING_PURGE, True, {"nodeKind": head["kind"]})
            writer.touch_set.add(node_id)
            return True

        while True:
            if self.write(plan):
                break
            if self.env.is_late():
                return False
        return self.purge_rest(node_id)

    def rel_count_drop(self, writer, rel_id):
        if rel_id in REL_BUILTIN_LIST:
            return
        rel = writer.head(rel_id)
        if rel is not None:
            self.rel_count_add(writer, rel, -1)

    def purge_rest(self, node_id):
        """what is left of a purged node, which nothing names any more: the rows of its
        partition, its objects, the public links of a note. -> whether it is done."""
        key = (pk_vault(self.vault_id), sk_pending(node_id, PENDING_PURGE))
        pending = self.table.get(*key)
        if pending is None:
            return True
        pk = pk_node(self.vault_id, node_id)
        while True:
            row_list, cursor = self.table.query(pk, limit=DELETE_PAGE)
            if row_list:
                self.table.batch_delete([(row["pk"], row["sk"]) for row in row_list])
            if not cursor and len(row_list) < DELETE_PAGE:
                break
            if self.env.is_late():
                return False
        node_kind = pending.get("nodeKind")
        if node_kind in (KIND_NOTE, KIND_ASSET):
            self.bucket.delete_prefix(f"{node_kind}/{self.vault_id}/{node_id}/")
        if node_kind == KIND_NOTE:
            self.link_forget(node_id)
        self.write(lambda writer: writer.delete(*key))
        return True

    def link_forget(self, note_id):
        """the public links of a note that is gone (note_space.py gives the vault its link book)."""
        forget = getattr(self, "link_remove_all", None)
        if forget is not None:
            forget(note_id)

    # --------------------------------------------------------------- work left

    def pending_run(self, node_id, kind):
        """the work a write left on a node, done: several writes, each as much as fits.
        -> whether there was any. stops when the call runs out of time (the sweep goes on)."""
        key = (pk_vault(self.vault_id), sk_pending(node_id, kind))
        if self.table.get(*key) is None:
            return False
        if kind == PENDING_PURGE:
            self.purge_rest(node_id)
            return True

        def plan(writer):
            if writer.get(*key) is None:
                return True
            head = writer.head(node_id)
            if head is None:
                writer.delete(*key)
                return True
            if kind == PENDING_REFER:
                self.refer_apply(writer, head)
            elif kind == PENDING_ASSET_TRASH:
                self.note_asset_trash(writer, head)
            elif kind == PENDING_ASSET_RESTORE:
                self.note_asset_restore(writer, head)
            else:
                writer.delete(*key)
            return writer.get(*key) is None

        while not self.write(plan):
            if self.env.is_late():
                break
        return True

    def pending_row_list(self):
        return self.table.query_all(pk_vault(self.vault_id), sk_prefix=SK_PENDING_PREFIX)

    # ---------------------------------------------------------------- the sweep

    def sweep(self):
        """what the daily job does for one vault: finishes the work requests left, forgets
        uploads never confirmed, and removes for good what has been in the trash longer than
        the retention of the vault. -> { purgedCount, uploadForgottenCount, pendingCount }"""
        said = {"purgedCount": 0, "uploadForgottenCount": 0, "pendingCount": 0}
        upload_ms = int(self.env.config["trash"]["uploadPendingHour"]) * HOUR_MS
        for row in self.pending_row_list():
            if self.env.is_late():
                return said
            if row["kind"] == PENDING_UPLOAD:
                if self.env.time_ms - int(row.get("timeMs") or 0) > upload_ms:
                    self.bucket.delete(row["objectKey"])
                    self.write(lambda writer, row=row: writer.delete(row["pk"], row["sk"]))
                    said["uploadForgottenCount"] += 1
            elif row["kind"] == PENDING_MOVE_UP:
                try:
                    self.topic_remove(row["nodeId"], True)
                except NoteError as error:
                    self.env.log("warn", f"the topic {row['nodeId']} was not removed by the sweep: {error.message}")
                said["pendingCount"] += 1
            else:
                self.pending_run(row["nodeId"], row["kind"])
                said["pendingCount"] += 1
        cutoff = time_text_key(self.env.time_ms - self.retain_day_get(self.head_get(self.vault_id)) * DAY_MS)
        for holder_id in (self.builtin.get("trashTopicId"), self.builtin.get("assetTrashNoteId")):
            while True:
                row_list, _cursor = self.table.query(gsi_out_pk(self.vault_id, holder_id, REL_CONTAIN), sk_lt=cutoff, index="gsi3", limit=50)
                purged = 0
                for row in row_list:
                    if self.env.is_late():
                        return said
                    head = self.head_get(row["dst"])
                    if head is None or head.get("role") or head.get("state") != STATE_TRASHED:
                        continue
                    if self.purge_run(row["dst"], REASON_SWEEP):
                        said["purgedCount"] += 1
                        purged += 1
                if not purged:
                    break
        return said

    # ---------------------------------------------------- everything of the vault

    def partition_delete(self, pk):
        """every row of a partition -> (how many went, whether none is left). it stops after a
        page when the call is out of time and more may be left."""
        count = 0
        while True:
            row_list, _cursor = self.table.query(pk, limit=DELETE_PAGE)
            if row_list:
                self.table.batch_delete([(row["pk"], row["sk"]) for row in row_list])
                count += len(row_list)
            if len(row_list) < DELETE_PAGE:
                return count, True
            if self.env.is_late():
                return count, False
