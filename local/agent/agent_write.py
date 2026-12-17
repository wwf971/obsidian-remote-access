# a note of a vault written whole, a note made, a folder made, by the agent. the vault must be
# editable (its setting isEditable), and the agent able to write where it lies. design:
# ../doc/obsidian-remote-agent.md#writing-a-note; the apis and the refusals:
# ../doc/obsidian-remote-data.md#writing-a-note
#
# START READING HERE: note_write(vault, params) (op noteWrite), note_create (op noteCreate),
# folder_create (op folderCreate). each is answered when it is done: whoever asked waits for it.
#
#   change_check    the vault editable (-8 vaultReadOnly), the agent able to write there (-8 accessReadOnly)
#   text_fetch      the text of a write, read from the bucket where the provider put it (the task
#                   names it and says its sha256): a text never rides in a task
#   vault_hold      the vault held while the change is made. a scan or a move holds it too: a write
#                   waits a few seconds for it, then is refused (-4 scanRunning), and is asked again
#   note_write      the note as it is on the disk NOW is what a write starts from: another one than the
#                   page read (hashBase) is refused (-2 noteChanged) unless forced. the file keeps
#                   what a page never sees of it: its byte order mark, and its line endings
#   rows_settle     what the vault keeps of the change, by the tail of a scan (agent_scan.scan_tail):
#                   the note parsed again (its hash, its links), its row and link rows in the table,
#                   its text in the bucket, its entry in the index
#
# also here, shared with a move (agent_move.py): the folders of a path that are to be made
# (folder_plan_get), and made with their rows (folder_make_list).

import contextlib
import gzip
import hashlib
import threading
import time

from agent_error import CODE_BAD, CODE_NOT_FOUND, CODE_NOT_READY, CODE_REFUSED, AgentError
from agent_scan import ReportQuiet, scan_tail
from agent_store import file_public_of, file_row_new
from remote_protocol import (
    CODE_CONFLICT,
    KIND_DIR,
    KIND_NOTE,
    REASON_ACCESS_READ_ONLY,
    REASON_NOTE_CHANGED,
    REASON_NOTE_NOT_TEXT,
    REASON_SCAN_RUNNING,
    REASON_TARGET_EXISTS,
    REASON_TEXT_GONE,
    REASON_VAULT_READ_ONLY,
    WRITE_LOCK_WAIT_SEC,
    id_make,
    note_path_get,
    path_key,
    path_name,
    path_norm,
    path_parent,
    path_why,
    text_hash,
    write_key,
)

BOM = "﻿"
GZIP_MAGIC = b"\x1f\x8b"
LINE_END_UNIX = "\n"
LINE_END_WINDOWS = "\r\n"


def time_ms():
    return int(time.time() * 1000)


# ---------------------------------------------------------------- what every change asks

def change_check(vault):
    """-> the access of a vault that may be changed, or why it may not."""
    if not vault.setting.get("isEditable"):
        raise AgentError(CODE_REFUSED, "the vault is read only: make it editable in Manage to change its notes", {"reason": REASON_VAULT_READ_ONLY})
    access = vault.access_get()
    why = access.writable_why()
    if why:
        raise AgentError(CODE_REFUSED, why, {"reason": REASON_ACCESS_READ_ONLY})
    return access


# how long a change waits for a scan or a move that holds the vault
LOCK_WAIT_SEC = [WRITE_LOCK_WAIT_SEC]


@contextlib.contextmanager
def vault_hold(vault):
    """the vault held for one change. whoever asked waits for the answer, so a scan (or a move) that
    holds the vault is waited for a few seconds only."""
    if not vault.lock.acquire(timeout=LOCK_WAIT_SEC[0]):
        raise AgentError(CODE_NOT_READY, "a scan of the vault runs (or one of its files is being moved): ask again when it has ended", {"reason": REASON_SCAN_RUNNING})
    try:
        yield
    finally:
        vault.lock.release()


def text_fetch(vault, params):
    """the text of a write -> a text, or None when the task names none (a note made empty). it is read
    from the bucket, where the provider put it for this vault; a text that is no longer there (whoever
    asked gave up and the provider removed it) and a text that is not the one the task says are refused."""
    key = params.get("textKey")
    if key is None or key == "":
        return None
    if not isinstance(key, str) or not key.startswith(write_key(vault.vault_id, "")):
        raise AgentError(CODE_BAD, "textKey names the text of a write of this vault")
    data = vault.cloud.bucket.get(key)
    if data is None:
        raise AgentError(CODE_NOT_READY, "the text of this write is no longer in the bucket: whoever asked gave up", {"reason": REASON_TEXT_GONE})
    if data[:2] == GZIP_MAGIC:
        data = gzip.decompress(data)
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise AgentError(CODE_BAD, "the text of a write is UTF-8") from None
    if text_hash(text) != str(params.get("textHash") or ""):
        raise AgentError(CODE_BAD, "the text in the bucket is not the one the task names (textHash)")
    return text


def excluded_check(vault, path):
    excluded = {name.lower() for name in vault.setting.get("excludeNameList") or []}
    for part in path.split("/"):
        if part.lower() in excluded:
            raise AgentError(CODE_BAD, f"{part} is a name the vault leaves out: what lies there is not seen")


def row_live_list(vault):
    return [row for row in vault.store.file_list(vault.vault_id) if not row["is_gone"]]


# ------------------------------------------------------------------------- folders

def folder_plan_get(row_list, folder_path):
    """the folders of a path of the vault: those it has, and those to make ->
    ([(path, path on the disk)] to make, the upper first; the path of folder_path on the disk).
    row_list: the files of the vault that are there. a file standing where a folder would be is refused."""
    row_by_key = {path_key(one["path"]): one for one in row_list}
    folder_new_list = []
    disk_parent, prefix = "", ""
    for part in [part for part in str(folder_path or "").split("/") if part]:
        prefix = f"{prefix}/{part}" if prefix else part
        held = row_by_key.get(path_key(prefix))
        if held is not None and held["kind"] != KIND_DIR:
            raise AgentError(CODE_BAD, f"a file stands at {held['path']}: no folder can be made there")
        if held is not None:
            disk_parent = held["path_disk"]
        else:
            disk_parent = f"{disk_parent}/{part}" if disk_parent else part
            folder_new_list.append((prefix, disk_parent))
    return folder_new_list, disk_parent


def folder_id_get(row_list, path):
    """the id of the folder at a path among rows ('' for the root, and for a path that is none)."""
    if not path:
        return ""
    key = path_key(path)
    return next((one["file_id"] for one in row_list if one["kind"] == KIND_DIR and not one["is_gone"] and path_key(one["path"]) == key), "")


def folder_make_list(vault, access, folder_new_list, row_list):
    """the folders of a plan made on the disk -> (their rows, not written to the cache yet;
    { path: id } of them). row_list: the files of the vault, where the folder above a new one is found."""
    folder_row_list, folder_id_by_path = [], {}
    for path, path_disk in folder_new_list:
        access.mkdir(path_disk)
        found = access.stat(path_disk) or {"mtimeMs": time_ms()}
        parent = path_parent(path)
        parent_id = folder_id_by_path.get(parent) or folder_id_get(row_list, parent)
        folder_row = file_row_new(vault.vault_id, id_make(), path, path_disk, parent_id, KIND_DIR, 0, found["mtimeMs"])
        folder_row_list.append(folder_row)
        folder_id_by_path[path] = folder_row["file_id"]
    return folder_row_list, folder_id_by_path


def target_free_check(row_list, access, path, path_disk):
    """a new file or folder may lie at path: nothing is there, in the cache and on the disk."""
    key = path_key(path)
    held = next((one for one in row_list if path_key(one["path"]) == key), None)
    if held is not None:
        raise AgentError(CODE_REFUSED, f"{held['path']} is there already", {"reason": REASON_TARGET_EXISTS, "path": held["path"], "file": file_public_of(held)})
    if access.stat(path_disk) is not None:
        raise AgentError(CODE_REFUSED, f"{path} is there already on the disk (the next scan shows it)", {"reason": REASON_TARGET_EXISTS, "path": path})


# --------------------------------------------------------------- what the vault keeps

def rows_settle(vault, access, row_list, parse_id_list=(), is_file_set_changed=False):
    """what changed on the disk carried to the cache, the table, the bucket and the index, by the tail
    of a scan -> '' when all of it arrived, else why some of it follows at the next scan (the change
    itself is done: what the disk holds is the truth).
      row_list        the rows that are new or changed (as they are now: their size and time taken)
      parse_id_list   the notes among them that are read and parsed again
      is_file_set_changed   a file came: every link of the vault is looked at again"""
    row_by_id = {one["file_id"]: one for one in vault.store.file_list(vault.vault_id)}
    for row in row_list:
        row_by_id[row["file_id"]] = row
    diff = {
        "rowById": row_by_id, "dirtySet": {row["file_id"] for row in row_list},
        "parseSet": set(parse_id_list), "isFileSetChanged": bool(is_file_set_changed),
    }
    message = ""
    try:
        scan_tail(vault, access, diff, False, ReportQuiet(), threading.Event())
    except AgentError as error:
        # the cache keeps what was not carried flagged: the next scan carries it
        message = error.message
        vault.log(f"a change was made on the disk, and not all of it reached the cloud: {message}")
    vault.state_write()
    return message


def stat_take(access, row):
    """the size and the time of a file on the disk now, into its row; its row is to be pushed again."""
    found = access.stat(row["path_disk"]) or {}
    row.update({"size": int(found.get("size", row["size"])), "mtime_ms": int(found.get("mtimeMs", row["mtime_ms"])), "is_pushed": 0})


def answer_of(vault, file_id, message="", **more):
    answer = dict(more, file=file_public_of(vault.store.file_get(vault.vault_id, file_id)))
    if message:
        # written on the disk, and what the cloud holds of it is behind until the next scan
        answer["message"] = message
    return answer


# -------------------------------------------------------------------- a note written

def line_end_of(text):
    """the line ending a text is written with: the one most of its lines have."""
    count_windows = text.count(LINE_END_WINDOWS)
    return LINE_END_WINDOWS if count_windows > text.count(LINE_END_UNIX) - count_windows else LINE_END_UNIX


def text_written_get(text, line_end):
    """a text as it goes to the disk: every line ending the one of the file."""
    text = text.replace(LINE_END_WINDOWS, LINE_END_UNIX).replace("\r", LINE_END_UNIX)
    return text.replace(LINE_END_UNIX, LINE_END_WINDOWS) if line_end == LINE_END_WINDOWS else text


def note_write(vault, params):
    """the op noteWrite: { fileId, textKey, textHash, hashBase?, isForced? } -> { isChanged, file }.

      the note is read from the disk as it is now          its bytes, their sha1
      what is to be written                                the text, with the byte order mark the file
                                                           had and the line endings most of its lines have
      the same bytes as the disk has                       nothing written -> isChanged false
      hashBase said, and not the sha1 of the disk          -2 noteChanged (data.file: the note as it is
                                                           now, read again), unless isForced
      written whole (a temporary file renamed over it), then what the vault keeps of it settled"""
    access = change_check(vault)
    file_id = params.get("fileId")
    text = text_fetch(vault, params)
    if text is None:
        raise AgentError(CODE_BAD, "a write names its text (textKey)")
    hash_base = str(params.get("hashBase") or "")
    with vault_hold(vault):
        row = vault.store.file_get(vault.vault_id, file_id) if isinstance(file_id, str) and file_id else None
        if row is None or row["is_gone"]:
            raise AgentError(CODE_NOT_FOUND, "the vault has no such note")
        if row["kind"] != KIND_NOTE:
            raise AgentError(CODE_BAD, "a note is written here: this file is none")
        stat = access.stat(row["path_disk"])
        if stat is None or stat["isDir"]:
            raise AgentError(CODE_NOT_FOUND, f"{row['path']} is no longer where it was (the next scan says where it went)", {"reason": "fileGone"})
        data_old = access.read(row["path_disk"])
        hash_old = hashlib.sha1(data_old).hexdigest()
        try:
            text_old = data_old.decode("utf-8")
        except UnicodeDecodeError:
            raise AgentError(CODE_REFUSED, "the note on the disk is no UTF-8 text: it is not written from a page", {"reason": REASON_NOTE_NOT_TEXT}) from None
        bom = BOM if text_old.startswith(BOM) else ""
        data_new = (bom + text_written_get(text[len(BOM):] if text.startswith(BOM) else text, line_end_of(text_old))).encode("utf-8")
        # the disk holds another state than the vault last knew: whatever is answered, the vault takes it up first
        is_stale = hash_old != (row["hash"] or "") or stat["size"] != row["size"] or stat["mtimeMs"] != row["mtime_ms"]
        is_same = data_new == data_old
        is_refused = not is_same and bool(hash_base) and hash_base != hash_old and not params.get("isForced")
        if is_same or is_refused:
            message = ""
            if is_stale:
                stat_take(access, row)
                message = rows_settle(vault, access, [row], parse_id_list=[file_id])
            if is_refused:
                raise AgentError(
                    CODE_CONFLICT, "the note changed on the disk since it was read: it was not written (read it again, or write over it)",
                    dict(answer_of(vault, file_id, message), reason=REASON_NOTE_CHANGED),
                )
            return answer_of(vault, file_id, message, isChanged=False)
        access.write(row["path_disk"], data_new)
        stat_take(access, row)
        # the bytes the agent kept of it for pages are those of before
        vault.agent.cache.drop(vault.vault_id, file_id)
        message = rows_settle(vault, access, [row], parse_id_list=[file_id])
        vault.log(f"written {row['path']} ({len(data_new)} bytes)")
        return answer_of(vault, file_id, message, isChanged=True)


# ------------------------------------------------------------ a note, a folder made

def path_new_read(vault, value, note_suffix_list=None):
    """the path of something to make, as asked -> as it is kept; refused when it may not be given."""
    if not isinstance(value, str):
        raise AgentError(CODE_BAD, "path is a path of the vault")
    path = path_norm(value) if note_suffix_list is None else note_path_get(value, note_suffix_list)
    why = path_why(path)
    if why:
        raise AgentError(CODE_BAD, why)
    excluded_check(vault, path)
    return path


def note_create(vault, params):
    """the op noteCreate: { path, textKey?, textHash? } -> { file, folderNewList }. the folders of its
    path that are missing are made; something lying there already is refused (-8 targetExists). a new
    note is written with unix line endings and no byte order mark. the links of the vault are looked
    at again: one that named this note before it was there finds it now."""
    access = change_check(vault)
    path = path_new_read(vault, params.get("path"), vault.setting.get("noteSuffixList"))
    text = text_fetch(vault, params) or ""
    with vault_hold(vault):
        row_list = row_live_list(vault)
        folder_new_list, disk_folder = folder_plan_get(row_list, path_parent(path))
        path_disk = f"{disk_folder}/{path_name(path)}" if disk_folder else path_name(path)
        target_free_check(row_list, access, path, path_disk)
        folder_row_list, folder_id_by_path = folder_make_list(vault, access, folder_new_list, row_list)
        access.write(path_disk, text_written_get(text[len(BOM):] if text.startswith(BOM) else text, LINE_END_UNIX).encode("utf-8"))
        found = access.stat(path_disk) or {"size": 0, "mtimeMs": time_ms()}
        parent = path_parent(path)
        row = file_row_new(vault.vault_id, id_make(), path, path_disk, folder_id_by_path.get(parent) or folder_id_get(row_list, parent), KIND_NOTE, found["size"], found["mtimeMs"])
        message = rows_settle(vault, access, folder_row_list + [row], parse_id_list=[row["file_id"]], is_file_set_changed=True)
        vault.log(f"made {path}")
        return answer_of(vault, row["file_id"], message, folderNewList=[file_public_of(one) for one in folder_row_list])


def folder_create(vault, params):
    """the op folderCreate: { path } -> { file, folderNewList }: the folder, and those above it that
    were missing. a folder (or a file) lying there already is refused (-8 targetExists)."""
    access = change_check(vault)
    path = path_new_read(vault, params.get("path"))
    with vault_hold(vault):
        row_list = row_live_list(vault)
        held = next((one for one in row_list if path_key(one["path"]) == path_key(path)), None)
        if held is not None:
            raise AgentError(CODE_REFUSED, f"{held['path']} is there already", {"reason": REASON_TARGET_EXISTS, "path": held["path"], "file": file_public_of(held)})
        folder_new_list, _disk_folder = folder_plan_get(row_list, path)
        folder_row_list, folder_id_by_path = folder_make_list(vault, access, folder_new_list, row_list)
        message = rows_settle(vault, access, folder_row_list)
        vault.log(f"made the folder {path}")
        return answer_of(vault, folder_id_by_path[folder_new_list[-1][0]], message, folderNewList=[file_public_of(one) for one in folder_row_list])
