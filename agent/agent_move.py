# a file of a vault moved or renamed by the agent, and the links to it written anew. the vault must
# be editable (its setting isEditable), and the agent able to write where it lies. design:
# ../doc/obsidian-remote-agent.md#moving-a-file; the rows and the states: ../doc/obsidian-remote-data.md#moving-a-file
#
# START READING HERE: move_start(vault, params) (op fileMove), then move_run.
#
#   plan_make      what a move would do, from the cache of the agent: the folders to make; every link
#                  to the file (its backlinks) and, for a note, its own links, each looked at as
#                  Obsidian would find it once the file has moved (agent_link_edit.py):
#                    still found as written   unchanged
#                    not                      pending (written anew) | left (links not updated)
#   move_start     the checks; a dry run answers the plan; else { moveId, plan } at once, and
#                  move_run goes on in a thread of its own (one move at a time in a vault)
#   move_run       waiting (a scan holds the vault) -> moving (folders made, the file renamed on the
#                  disk, its row in the cache moved: it keeps its id, and so its backlinks) -> linking
#                  (note by note: read again from the disk, parsed, each link written anew, the note
#                  written whole) -> pushing (scan_tail: the rows of the table, the link rows, the
#                  index) -> done | failed
#
# the row v#{vaultId} / move#{moveId} (MoveReport) says how it goes, at every step and as links are
# written (no more often than every MOVE_WRITE_SEC, the end always).
#
# what is decided at each note is decided on the note as it is on the disk then, not as the last scan
# saw it: its links are found again by parsing it, and an edit is made only where the line still holds
# what the parse found.

import collections
import threading
import time
import traceback

from agent_error import CODE_BAD, CODE_NOT_FOUND, CODE_NOT_READY, CODE_REFUSED, AgentError
from agent_link_edit import raw_new_get, text_edit, written_new_get
from agent_parse import LinkResolver, note_parse
from agent_scan import ReportQuiet, scan_tail
from agent_store import file_row_new
from remote_protocol import (
    KIND_DIR,
    KIND_NOTE,
    LINK_DONE,
    LINK_FAILED,
    LINK_LEFT,
    LINK_PENDING,
    LINK_PROCESSING,
    LINK_UNCHANGED,
    MOVE_DONE,
    MOVE_FAILED,
    MOVE_KEEP_SEC,
    MOVE_LINK_LIST_MAX,
    MOVE_LINKING,
    MOVE_MOVING,
    MOVE_PUSHING,
    MOVE_WAITING,
    REASON_ACCESS_READ_ONLY,
    REASON_MOVE_RUNNING,
    REASON_TARGET_EXISTS,
    REASON_VAULT_READ_ONLY,
    id_make,
    path_key,
    path_name,
    path_new_why,
    path_norm,
    path_parent,
    pk_vault,
    sk_move,
)

MOVE_WRITE_SEC = 0.3
BOM = "﻿"


def time_ms():
    return int(time.time() * 1000)


# ------------------------------------------------------------------------ the plan

def change_make(link, src_path, is_own, raw_new, is_link_updated):
    """a LinkChange of the plan: what becomes of one link."""
    if raw_new is None:
        state = LINK_UNCHANGED
    else:
        state = LINK_PENDING if is_link_updated else LINK_LEFT
    return {
        "src": link["src"], "srcPath": src_path, "isOwn": is_own, "seq": int(link["seq"]), "line": int(link["line"]),
        "raw": link["raw"], "rawNew": link["raw"] if raw_new is None else raw_new, "linkKind": link["link_kind"],
        "state": state, "message": "",
    }


def count_by_state_of(change_list):
    return dict(collections.Counter(change["state"] for change in change_list))


class Plan:
    """what a move does: the public plan, and what its run needs beside it."""

    def __init__(self, row, path_new, path_new_disk, folder_new_list, change_list, dst_by_own_seq, resolver_before, resolver_after, path_after_by_id, kind_by_id, is_link_updated):
        self.row = row
        self.path_old = row["path"]
        self.path_new = path_new
        self.path_new_disk = path_new_disk
        # [(path, path on the disk)]: the folders to make, the upper first
        self.folder_new_list = folder_new_list
        self.change_list = change_list
        self.dst_by_own_seq = dst_by_own_seq
        self.resolver_before = resolver_before
        self.resolver_after = resolver_after
        self.path_after_by_id = path_after_by_id
        self.kind_by_id = kind_by_id
        self.is_link_updated = is_link_updated

    def public(self):
        return {
            "fileId": self.row["file_id"], "kind": self.row["kind"], "pathOld": self.path_old, "pathNew": self.path_new,
            "folderNewList": [path for path, _disk in self.folder_new_list], "isLinkUpdated": self.is_link_updated,
            "linkList": self.change_list[:MOVE_LINK_LIST_MAX], "countByState": count_by_state_of(self.change_list),
        }


def plan_make(vault, access, file_id, path_new_input, is_link_updated):
    """-> Plan, or AgentError saying why the move is refused."""
    store, vault_id = vault.store, vault.vault_id
    row_list = [row for row in store.file_list(vault_id) if not row["is_gone"]]
    row_by_id = {row["file_id"]: row for row in row_list}
    row = row_by_id.get(file_id) if isinstance(file_id, str) else None
    if row is None:
        raise AgentError(CODE_NOT_FOUND, "the vault has no such file")
    if row["kind"] == KIND_DIR:
        raise AgentError(CODE_BAD, "a folder is not moved here: a file is")
    if not isinstance(path_new_input, str):
        raise AgentError(CODE_BAD, "pathNew is a path of the vault")
    path_new = path_norm(path_new_input)
    why = path_new_why(row["path"], path_new, row["kind"])
    if why:
        raise AgentError(CODE_BAD, why)
    excluded = {name.lower() for name in vault.setting.get("excludeNameList") or []}
    for part in path_new.split("/"):
        if part.lower() in excluded:
            raise AgentError(CODE_BAD, f"{part} is a name the vault leaves out: a file there is not seen")

    # the folders of the new path: those the vault has, and those to make
    row_by_key = {path_key(one["path"]): one for one in row_list}
    folder_new_list = []
    disk_parent, prefix = "", ""
    for part in [part for part in path_parent(path_new).split("/") if part]:
        prefix = f"{prefix}/{part}" if prefix else part
        held = row_by_key.get(path_key(prefix))
        if held is not None and held["kind"] != KIND_DIR:
            raise AgentError(CODE_BAD, f"a file stands at {held['path']}: no folder can be made there")
        if held is not None:
            disk_parent = held["path_disk"]
        else:
            disk_parent = f"{disk_parent}/{part}" if disk_parent else part
            folder_new_list.append((prefix, disk_parent))
    path_new_disk = f"{disk_parent}/{path_name(path_new)}" if disk_parent else path_name(path_new)

    # the new path is free: in the cache, and on the disk (a file the last scan did not see)
    is_same_key = path_key(path_new) == path_key(row["path"])
    held = row_by_key.get(path_key(path_new))
    if held is not None and held["file_id"] != file_id:
        raise AgentError(CODE_REFUSED, f"{held['path']} is there already", {"reason": REASON_TARGET_EXISTS})
    if not is_same_key and access.stat(path_new_disk) is not None:
        raise AgentError(CODE_REFUSED, f"{path_new} is there already on the disk (the next scan shows it)", {"reason": REASON_TARGET_EXISTS})

    # the vault as it is, and as it will be
    resolver_before = LinkResolver([(one["file_id"], one["path"], one["kind"]) for one in row_list])
    path_after_by_id = {one["file_id"]: (path_new if one["file_id"] == file_id else one["path"]) for one in row_list}
    kind_by_id = {one["file_id"]: one["kind"] for one in row_list}
    resolver_after = LinkResolver([(one["file_id"], path_after_by_id[one["file_id"]], one["kind"]) for one in row_list])

    change_list, dst_by_own_seq = [], {}
    link_list = store.link_list(vault_id)
    # the links to the file, from other notes
    for link in link_list:
        if link["dst"] != file_id or link["src"] == file_id or link["src"] not in row_by_id:
            continue
        src_path = row_by_id[link["src"]]["path"]
        raw_new = raw_new_get(link["raw"], src_path, file_id, path_new, row["kind"], resolver_after)
        change_list.append(change_make(link, src_path, False, raw_new, is_link_updated))
    # a note that moves: its own links, from its new folder (a link to itself among them)
    if row["kind"] == KIND_NOTE:
        for link in link_list:
            if link["src"] != file_id or not link["dst"] or link["dst"] not in row_by_id:
                continue
            raw_new = raw_new_get(link["raw"], path_new, link["dst"], path_after_by_id[link["dst"]], kind_by_id[link["dst"]], resolver_after)
            change_list.append(change_make(link, path_new, True, raw_new, is_link_updated))
            dst_by_own_seq[int(link["seq"])] = link["dst"]
    change_list.sort(key=lambda change: (change["isOwn"], change["srcPath"], change["seq"]))
    return Plan(row, path_new, path_new_disk, folder_new_list, change_list, dst_by_own_seq, resolver_before, resolver_after, path_after_by_id, kind_by_id, is_link_updated)


# ------------------------------------------------------------------------ the row

class MoveReport:
    """the move as its row says it: kept here, written to v#{vaultId} / move#{moveId}."""

    def __init__(self, vault, move_id, plan):
        self.vault = vault
        self.lock = threading.Lock()
        self.time_written = 0.0
        now = time_ms()
        self.change_list = list(plan.change_list)
        self.move = dict(plan.public(), moveId=move_id, state=MOVE_WAITING, message="", timeStartMs=now, timeEndMs=0)

    def plan_set(self, plan):
        """the plan made again once the vault is held (a scan may have changed the cache meanwhile)."""
        with self.lock:
            self.change_list = list(plan.change_list)
            self.move.update({key: value for key, value in plan.public().items() if key not in ("linkList", "countByState")})
        self.write(is_forced=True)

    def state(self, state, message=None):
        with self.lock:
            self.move["state"] = state
            if message is not None:
                self.move["message"] = message
            if state in (MOVE_DONE, MOVE_FAILED):
                self.move["timeEndMs"] = time_ms()
        self.write(is_forced=True)

    def change_set(self, change, state, message=None, raw_new=None):
        """a link changes its state; its message is kept unless another is said."""
        with self.lock:
            change["state"] = state
            if message is not None:
                change["message"] = message
            if raw_new is not None:
                change["rawNew"] = raw_new
        self.write()

    def change_add(self, change):
        with self.lock:
            self.change_list.append(change)
        self.write()

    def row_build(self):
        with self.lock:
            move = dict(self.move, linkList=[dict(change) for change in self.change_list[:MOVE_LINK_LIST_MAX]], countByState=count_by_state_of(self.change_list))
        return dict(move, pk=pk_vault(self.vault.vault_id), sk=sk_move(move["moveId"]), expireAt=time_ms() // 1000 + MOVE_KEEP_SEC)

    def write(self, is_forced=False):
        now = time.time()
        with self.lock:
            if not is_forced and now - self.time_written < MOVE_WRITE_SEC:
                return
            self.time_written = now
        if not self.vault.cloud.is_connected:
            return
        try:
            self.vault.cloud.table.put(self.row_build())
        except Exception as error:  # noqa: BLE001  said again at its next step
            self.vault.log(f"the row of a move not written: {type(error).__name__}: {error}")


# ------------------------------------------------------------------------ the run

def move_start(vault, params):
    """the op fileMove of one vault."""
    if not vault.setting.get("isEditable"):
        raise AgentError(CODE_REFUSED, "the vault is read only: make it editable in Manage to move its files", {"reason": REASON_VAULT_READ_ONLY})
    access = vault.access_get()
    why = access.writable_why()
    if why:
        raise AgentError(CODE_REFUSED, why, {"reason": REASON_ACCESS_READ_ONLY})
    is_link_updated = params.get("isLinkUpdated") is not False
    plan = plan_make(vault, access, params.get("fileId"), params.get("pathNew"), is_link_updated)
    if params.get("isDryRun"):
        return {"plan": plan.public()}
    if not vault.move_lock.acquire(blocking=False):
        raise AgentError(CODE_NOT_READY, "another file of the vault is being moved: try again when it is done", {"reason": REASON_MOVE_RUNNING})
    try:
        move_id = str(params.get("moveId") or "") or id_make()
        report = MoveReport(vault, move_id, plan)
        report.write(is_forced=True)
        thread = threading.Thread(target=move_run, args=(vault, access, params, report), name=f"move-{move_id}", daemon=True)
        thread.start()
    except BaseException:
        vault.move_lock.release()
        raise
    return {"moveId": move_id, "plan": plan.public()}


def move_run(vault, access, params, report):
    """one move, start to end, in a thread. never raises: how it ended is in its row."""
    try:
        if not vault.lock.acquire(blocking=False):
            report.state(MOVE_WAITING, "a scan of the vault runs: the move waits for its end")
            vault.lock.acquire()
        try:
            move_do(vault, access, params, report)
        finally:
            vault.lock.release()
    except AgentError as error:
        report.state(MOVE_FAILED, error.message)
    except Exception as error:  # noqa: BLE001
        traceback.print_exc()
        report.state(MOVE_FAILED, f"{type(error).__name__}: {error}")
    finally:
        vault.move_lock.release()
        vault.state_write()
        vault.agent.state_changed()


def move_do(vault, access, params, report):
    store, vault_id = vault.store, vault.vault_id
    # the plan made again: the vault is held now, and a scan may have changed the cache meanwhile
    plan = plan_make(vault, access, params.get("fileId"), params.get("pathNew"), params.get("isLinkUpdated") is not False)
    report.plan_set(plan)
    row = plan.row
    file_id = row["file_id"]

    report.state(MOVE_MOVING, "")
    folder_row_list = []
    parent_id = ""
    folder_id_by_path = {}
    for path, path_disk in plan.folder_new_list:
        access.mkdir(path_disk)
        found = access.stat(path_disk) or {"mtimeMs": time_ms()}
        parent = path_parent(path)
        parent_id = folder_id_by_path.get(parent) or folder_parent_id(store, vault_id, parent)
        folder_row = file_row_new(vault_id, id_make(), path, path_disk, parent_id, KIND_DIR, 0, found["mtimeMs"])
        folder_row_list.append(folder_row)
        folder_id_by_path[path] = folder_row["file_id"]
    parent_path = path_parent(plan.path_new)
    parent_id = folder_id_by_path.get(parent_path) or folder_parent_id(store, vault_id, parent_path)
    if access.stat(row["path_disk"]) is None:
        raise AgentError(CODE_NOT_FOUND, f"{row['path']} is no longer where it was (the next scan says where it went)")
    access.rename(row["path_disk"], plan.path_new_disk)
    found = access.stat(plan.path_new_disk) or {}
    row.update({
        "path": plan.path_new, "path_disk": plan.path_new_disk, "parent_id": parent_id, "is_pushed": 0, "is_indexed": 0,
        "size": int(found.get("size", row["size"])), "mtime_ms": int(found.get("mtimeMs", row["mtime_ms"])),
    })
    store.file_put_list(folder_row_list + [row])
    vault.log(f"moved {plan.path_old} -> {plan.path_new}")

    report.state(MOVE_LINKING)
    written_id_set = set()
    failed_count = 0
    change_by_src = collections.OrderedDict()
    for change in report.change_list:
        if change["state"] == LINK_PENDING:
            change_by_src.setdefault(change["src"], []).append(change)
    for src, change_list in change_by_src.items():
        for change in change_list:
            report.change_set(change, LINK_PROCESSING)
        try:
            is_written = note_links_write(vault, access, plan, src, change_list, report)
            if is_written:
                written_id_set.add(src)
        except Exception as error:  # noqa: BLE001  the links of this note are said failed; the others go on
            message = error.message if isinstance(error, AgentError) else f"{type(error).__name__}: {error}"
            for change in change_list:
                if change["state"] == LINK_PROCESSING:
                    report.change_set(change, LINK_FAILED, message)
        failed_count += sum(1 for change in change_list if change["state"] == LINK_FAILED)

    report.state(MOVE_PUSHING)
    row_by_id = {one["file_id"]: one for one in store.file_list(vault_id)}
    dirty_set = {file_id} | {one["file_id"] for one in folder_row_list} | written_id_set
    parse_set = set(written_id_set) | ({file_id} if row["kind"] == KIND_NOTE else set())
    diff = {"rowById": row_by_id, "dirtySet": dirty_set, "parseSet": parse_set, "isFileSetChanged": True}
    scan_tail(vault, access, diff, False, ReportQuiet(), threading.Event())
    message = f"{failed_count} link(s) were not written: each says why" if failed_count else ""
    report.state(MOVE_DONE, message)


def folder_parent_id(store, vault_id, path):
    """the id of the folder at a path the cache has ('' for the root)."""
    if not path:
        return ""
    key = path_key(path)
    for one in store.file_list(vault_id):
        if one["kind"] == KIND_DIR and not one["is_gone"] and path_key(one["path"]) == key:
            return one["file_id"]
    return ""


def note_links_write(vault, access, plan, src, change_list, report):
    """the pending links of one note written anew, on the note as the disk has it now -> whether it was
    written. its links are found again by parsing it: those that name the file (or, of the moved note
    itself, the files they named) are matched to the changes of the plan in their order."""
    store = vault.store
    note_row = store.file_get(vault.vault_id, src)
    if note_row is None or note_row["is_gone"]:
        raise AgentError(CODE_NOT_FOUND, "the note is no longer in the vault")
    data = access.read(note_row["path_disk"])
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise AgentError(CODE_BAD, "the note is no UTF-8 text: it is left as it was") from None
    bom = BOM if text.startswith(BOM) else ""
    text = text[len(bom):]
    file_id = plan.row["file_id"]
    is_own = src == file_id
    src_path_before = plan.path_old if is_own else note_row["path"]
    src_path_after = note_row["path"]

    # the links of the note now that need writing, in the order of its text
    occurrence_list = []
    for fresh in note_parse(text):
        dst = plan.resolver_before.resolve(src_path_before, fresh["raw"])
        if not dst or (not is_own and dst != file_id):
            continue
        raw_new = raw_new_get(fresh["raw"], src_path_after, dst, plan.path_after_by_id.get(dst, ""), plan.kind_by_id.get(dst, ""), plan.resolver_after)
        occurrence_list.append((fresh, raw_new))

    line_list = text.split("\n")
    edit_list, edit_by_change = [], {}
    used = set()
    for change in change_list:
        match = next((index for index, (fresh, _raw_new) in enumerate(occurrence_list) if index not in used and fresh["raw"] == change["raw"]), None)
        if match is None:
            report.change_set(change, LINK_UNCHANGED, "no longer written in the note (it changed since the last scan)")
            continue
        used.add(match)
        fresh, raw_new = occurrence_list[match]
        if raw_new is None:
            report.change_set(change, LINK_UNCHANGED, "it finds the file as it is written")
            continue
        written = line_list[fresh["line"] - 1][fresh["targetStart"]:fresh["targetEnd"]]
        edit = {"line": fresh["line"], "start": fresh["targetStart"], "end": fresh["targetEnd"], "written": written, "new": written_new_get(written, fresh["linkKind"], raw_new)}
        edit_list.append(edit)
        edit_by_change[id(change)] = (change, edit, raw_new)
    # links written into the note since the last scan, that need writing too
    for index, (fresh, raw_new) in enumerate(occurrence_list):
        if index in used or raw_new is None:
            continue
        written = line_list[fresh["line"] - 1][fresh["targetStart"]:fresh["targetEnd"]]
        edit = {"line": fresh["line"], "start": fresh["targetStart"], "end": fresh["targetEnd"], "written": written, "new": written_new_get(written, fresh["linkKind"], raw_new)}
        edit_list.append(edit)
        change = {
            "src": src, "srcPath": src_path_after, "isOwn": is_own, "seq": -1, "line": fresh["line"], "raw": fresh["raw"], "rawNew": raw_new,
            "linkKind": fresh["linkKind"], "state": LINK_PROCESSING, "message": "written into the note since the last scan",
        }
        report.change_add(change)
        edit_by_change[id(change)] = (change, edit, raw_new)

    if not edit_list:
        return False
    text_new, failed_list = text_edit(text, edit_list)
    failed_id_set = {id(edit) for edit in failed_list}
    if text_new != text:
        access.write(note_row["path_disk"], (bom + text_new).encode("utf-8"))
        found = access.stat(note_row["path_disk"]) or {}
        note_row.update({"size": int(found.get("size", note_row["size"])), "mtime_ms": int(found.get("mtimeMs", note_row["mtime_ms"])), "is_pushed": 0})
        store.file_put_list([note_row])
    for change, edit, raw_new in edit_by_change.values():
        if id(edit) in failed_id_set:
            report.change_set(change, LINK_FAILED, "its line no longer holds it as it was read")
        else:
            report.change_set(change, LINK_DONE, raw_new=raw_new)
    return text_new != text
