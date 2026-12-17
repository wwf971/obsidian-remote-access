# a scan of a vault: what is on the disk compared with what the agent last saw, and what
# changed carried to the cloud and to the index. design: ../doc/obsidian-remote-agent.md#a-scan
#
# START READING HERE: scan_run(vault, is_full). its stages, in the words of the state row:
#
#   walk     every folder listed, a pool of threads over the folders   -> seen { path: entry }
#   (diff)   seen against the cache: new, changed (size or change time), moved (the same name,
#            size and change time somewhere else: it keeps its id), gone
#            the new ids are written to the cache BEFORE anything is pushed
#   parse    new and changed notes read in a pool of threads: sha1, links (agent_parse.py); the
#            text of a note the vault keeps goes to the bucket from the same thread
#            the target of every link found; when files came or went, of every link of the vault
#   push     aws-managed: file rows, link rows, removals, in a pool of threads. ONLY what
#            changed: the cache says of every file what the table has (is_pushed, is_link_pushed)
#   index    whoosh: the paths that are new or moved, the texts that changed
#
# all along, the state row of the vault (v#{vaultId} / state) says how far it is.
#
# a failure never loses what was done: whatever was not pushed or indexed is still flagged
# so in the cache, and the next scan carries it.
#
# scan_tail(...) is everything after the diff. one file looked at again (Vault.refresh) is a
# diff of one file handed to it.

import gzip
import hashlib
import threading
import time
import traceback
import unicodedata
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from agent_access import access_reach_check
from agent_error import CODE_NOT_READY, AgentError
from agent_index import KIND_CONTENT, KIND_PATH
from agent_parse import LinkResolver, note_parse
from agent_store import file_row_new
from remote_protocol import (
    ACCESS_SMB,
    KIND_DIR,
    KIND_FILE,
    KIND_NOTE,
    MODE_AWS,
    SCAN_FAILED,
    SCAN_IDLE,
    SCAN_INDEX,
    SCAN_PARSE,
    SCAN_PUSH,
    SCAN_WALK,
    SK_STATE,
    file_row_build,
    id_make,
    link_row_build,
    name_ext,
    note_key,
    path_name,
    path_norm,
    path_parent,
    pk_vault,
    sk_file,
    sk_link,
    text_key,
)

WALK_WORKER_MOUNT = 16
WALK_WORKER_SMB = 8
PARSE_WORKER = 64
PUSH_WORKER = 16
REPORT_INTERVAL_SEC = 2.0
FILE_CHUNK = 100
LINK_ROW_CHUNK = 100
GONE_CHUNK = 50
PARSE_FLUSH = 500
INDEX_PATH_CHUNK = 12000
INDEX_CONTENT_CHUNK = 1500
META_CONTENT_INDEX = "contentIndex"
META_SCAN_LAST = "timeScanLastMs"
NOTE_CONTENT_TYPE = "text/markdown; charset=utf-8"


class ScanStop(Exception):
    pass


def time_ms():
    return int(time.time() * 1000)


class ScanReport:
    """how far a scan is: kept in memory, written to the state row of the vault every
    REPORT_INTERVAL_SEC while it runs and whenever a stage begins or ends. stageMs: how long
    each stage took (walk, parse, push, index), so where a scan spends its time is seen."""

    def __init__(self, vault):
        self.vault = vault
        self.lock = threading.Lock()
        self.time_written = 0.0
        self.time_stage_ms = 0
        self.scan = {"state": SCAN_IDLE, "isFull": False, "timeStartMs": 0, "timeEndMs": 0, "fileSeen": 0, "noteParsed": 0, "rowPushed": 0, "rowTotal": 0, "message": "", "stageMs": {}}

    def stage_close(self, now_ms):
        """the stage that runs gets its time (under the lock)."""
        state = self.scan["state"]
        if state in (SCAN_WALK, SCAN_PARSE, SCAN_PUSH, SCAN_INDEX) and self.time_stage_ms:
            self.scan["stageMs"] = dict(self.scan["stageMs"], **{state: now_ms - self.time_stage_ms})
        self.time_stage_ms = now_ms

    def begin(self, is_full):
        now_ms = time_ms()
        with self.lock:
            self.scan.update({"state": SCAN_WALK, "isFull": bool(is_full), "timeStartMs": now_ms, "timeEndMs": 0, "fileSeen": 0, "noteParsed": 0, "rowPushed": 0, "rowTotal": 0, "message": "", "stageMs": {}})
            self.time_stage_ms = now_ms
        self.write(is_forced=True)

    def stage(self, state):
        with self.lock:
            self.stage_close(time_ms())
            self.scan["state"] = state
        self.write(is_forced=True)

    def set(self, name, value):
        with self.lock:
            self.scan[name] = value
        self.write()

    def add(self, name, count=1):
        with self.lock:
            self.scan[name] += count
        self.write()

    def end(self, state, message=""):
        now_ms = time_ms()
        with self.lock:
            self.stage_close(now_ms)
            self.scan.update({"state": state, "timeEndMs": now_ms, "message": message})
        self.write(is_forced=True)

    def write(self, is_forced=False):
        now = time.time()
        with self.lock:
            if not is_forced and now - self.time_written < REPORT_INTERVAL_SEC:
                return
            self.time_written = now
        self.vault.state_write()


class ReportQuiet:
    """one file looked at again says nothing of a scan."""

    def stage(self, state):
        pass

    def set(self, name, value):
        pass

    def add(self, name, count=1):
        pass


# ----------------------------------------------------------------------- walk

def walk(access, exclude_name_set, is_dot_skipped, report, stop_event):
    """-> (seen { path: (path on the disk, is_dir, size, mtime_ms) }, the folders that were not listed)."""
    seen = {}
    failed_list = []
    worker = WALK_WORKER_SMB if access.kind == ACCESS_SMB else WALK_WORKER_MOUNT
    with ThreadPoolExecutor(max_workers=worker, thread_name_prefix="walk") as pool:
        pending = {pool.submit(access.list, ""): ("", "")}
        while pending:
            done, _rest = wait(pending, return_when=FIRST_COMPLETED)
            if stop_event.is_set():
                for future in pending:
                    future.cancel()
                raise ScanStop()
            for future in done:
                path, path_disk = pending.pop(future)
                try:
                    entry_list = future.result()
                except Exception as error:  # noqa: BLE001
                    if path == "":
                        raise AgentError(CODE_NOT_READY, f"the root of the vault was not listed: {type(error).__name__}: {error}", {"reason": "vaultUnreachable"})
                    # what lies below a folder that was not listed is not gone: it is left as it was
                    failed_list.append(path)
                    continue
                for entry in entry_list:
                    name = entry["name"]
                    if name in exclude_name_set or (is_dot_skipped and name.startswith(".")):
                        continue
                    child_disk = f"{path_disk}/{name}" if path_disk else name
                    child = path_norm(child_disk)
                    # two names of the disk that are one name in NFC: the first is the file
                    if not child or child in seen:
                        continue
                    seen[child] = (child_disk, bool(entry["isDir"]), int(entry["size"]), int(entry["mtimeMs"]))
                    if entry["isDir"]:
                        pending[pool.submit(access.list, child_disk)] = (child, child_disk)
            report.set("fileSeen", len(seen))
    return seen, failed_list


# ----------------------------------------------------------------------- diff

def kind_of(name, is_dir, note_suffix_set):
    if is_dir:
        return KIND_DIR
    return KIND_NOTE if name_ext(name) in note_suffix_set else KIND_FILE


def diff_make(vault_id, seen, failed_list, row_list, note_suffix_set):
    """the cache rows brought to what was seen (in place) -> { rowById, dirtySet, parseSet, goneList, isFileSetChanged }.
    a row that is new, changed or gone is in dirtySet; a note whose bytes may have changed in parseSet."""
    row_by_id = {row["file_id"]: row for row in row_list}
    row_by_path = {row["path"]: row for row in row_list if not row["is_gone"]}
    dirty_set, parse_set = set(), set()
    failed_prefix_list = [path + "/" for path in failed_list]

    def is_below_failed(path):
        return path in failed_list or any(path.startswith(prefix) for prefix in failed_prefix_list)

    gone_list = [row for path, row in row_by_path.items() if path not in seen and not is_below_failed(path)]
    # a file that is gone here and new there with the same name, size and change time was moved: it keeps its id
    moved_by_key = {}
    for row in gone_list:
        if row["kind"] != KIND_DIR:
            moved_by_key.setdefault((text_key(path_name(row["path"])), row["size"], row["mtime_ms"]), []).append(row)
    gone_id_set = {row["file_id"] for row in gone_list}
    for row in gone_list:
        del row_by_path[row["path"]]
    is_file_set_changed = bool(gone_list)

    # parents before what they hold, so a new folder has its id when its files ask for it
    for path in sorted(seen):
        path_disk, is_dir, size, mtime_ms = seen[path]
        kind = kind_of(path_name(path), is_dir, note_suffix_set)
        row = row_by_path.get(path)
        if row is None:
            is_file_set_changed = True
            parent = row_by_path.get(path_parent(path))
            parent_id = parent["file_id"] if parent else ""
            candidate_list = moved_by_key.get((text_key(path_name(path)), size, mtime_ms)) if kind != KIND_DIR else None
            if candidate_list and len(candidate_list) == 1 and candidate_list[0]["kind"] == kind and candidate_list[0]["file_id"] in gone_id_set:
                row = candidate_list[0]
                gone_id_set.discard(row["file_id"])
                row.update({"path": path, "path_disk": path_disk, "parent_id": parent_id, "is_pushed": 0, "is_indexed": 0})
            else:
                row = file_row_new(vault_id, id_make(), path, path_disk, parent_id, kind, size, mtime_ms)
                row_by_id[row["file_id"]] = row
                if kind == KIND_NOTE:
                    parse_set.add(row["file_id"])
            row_by_path[path] = row
            dirty_set.add(row["file_id"])
            continue
        if row["path_disk"] != path_disk:
            row["path_disk"] = path_disk
            dirty_set.add(row["file_id"])
        if row["kind"] != kind or (kind != KIND_DIR and (row["size"] != size or row["mtime_ms"] != mtime_ms)):
            if row["kind"] == KIND_NOTE and kind != KIND_NOTE:
                # no longer a note: its links and its kept text go
                row.update({"link_count": 0, "is_link_pushed": 0, "hash": "", "is_text_indexed": 0})
            row.update({"kind": kind, "size": size, "mtime_ms": mtime_ms, "is_pushed": 0})
            if kind == KIND_NOTE:
                parse_set.add(row["file_id"])
            dirty_set.add(row["file_id"])

    gone_list = [row for row in gone_list if row["file_id"] in gone_id_set]
    for row in gone_list:
        row["is_gone"] = 1
        dirty_set.add(row["file_id"])
    return {"rowById": row_by_id, "dirtySet": dirty_set, "parseSet": parse_set, "isFileSetChanged": is_file_set_changed}


# ---------------------------------------------------------------------- parse

def note_work(vault, access, row, setting, is_content_on, char_max):
    """one note read, parsed, and its text kept in the bucket (in a thread of the pool)."""
    data = access.read(row["path_disk"])
    digest = hashlib.sha1(data).hexdigest()
    text = data.decode("utf-8", errors="replace")
    if text.startswith("﻿"):
        text = text[1:]
    is_same = bool(row["hash"]) and digest == row["hash"]
    is_kept = bool(vault.mode == MODE_AWS and setting["isNoteKept"] and len(data) <= int(setting["noteKeepSizeMax"]))
    if is_kept and not (is_same and row["is_kept"] and row["is_text_pushed"]):
        vault.cloud.bucket.put(note_key(vault.vault_id, row["file_id"]), gzip.compress(text.encode("utf-8"), 6), NOTE_CONTENT_TYPE, "gzip")
    return {
        "hash": digest, "isSame": is_same, "isKept": is_kept,
        # bytes that did not change have the links they had
        "linkList": None if is_same else note_parse(text),
        "textIndex": unicodedata.normalize("NFC", text[:char_max]) if is_content_on else None,
    }


def parse_stage(vault, access, row_by_id, parse_id_list, resolver, setting, is_content_on, char_max, report, stop_event, dirty_set):
    """-> (the ids of the notes whose links were written anew, the ids whose kept text is to be removed)."""
    store = vault.store
    vault_id = vault.vault_id
    link_fresh_set, text_gone_list = set(), []
    link_by_src, text_by_id, row_flush_list = {}, {}, []

    def flush():
        store.link_replace(vault_id, link_by_src)
        store.text_put_list(vault_id, text_by_id)
        store.file_put_list(row_flush_list)
        link_by_src.clear()
        text_by_id.clear()
        row_flush_list.clear()

    with ThreadPoolExecutor(max_workers=PARSE_WORKER, thread_name_prefix="parse") as pool:
        future_by_id = {}
        index = 0
        # no more than a few hundred notes are held in memory at once
        while index < len(parse_id_list) or future_by_id:
            while index < len(parse_id_list) and len(future_by_id) < PARSE_WORKER * 4:
                file_id = parse_id_list[index]
                future_by_id[pool.submit(note_work, vault, access, row_by_id[file_id], setting, is_content_on, char_max)] = file_id
                index += 1
            done, _rest = wait(future_by_id, return_when=FIRST_COMPLETED)
            if stop_event.is_set():
                for future in future_by_id:
                    future.cancel()
                flush()
                raise ScanStop()
            for future in done:
                file_id = future_by_id.pop(future)
                row = row_by_id[file_id]
                report.add("noteParsed")
                dirty_set.discard(file_id)
                row_flush_list.append(row)
                try:
                    found = future.result()
                except Exception as error:  # noqa: BLE001  a note that was not read is read again at the next scan
                    vault.log(f"note not read: {row['path']}: {type(error).__name__}: {error}")
                    row["hash"] = ""
                    continue
                if found["linkList"] is not None:
                    link_by_src[file_id] = [
                        {
                            "vault_id": vault_id, "src": file_id, "seq": seq, "dst": resolver.resolve(row["path"], link["raw"]), "raw": link["raw"],
                            "alias": link["alias"], "link_kind": link["linkKind"], "line": link["line"], "context": link["context"],
                        }
                        for seq, link in enumerate(found["linkList"])
                    ]
                    link_fresh_set.add(file_id)
                    # a note that has no link and had none has nothing to carry
                    row.update({"link_count": len(found["linkList"]), "is_link_pushed": 0 if (found["linkList"] or row["link_count_pushed"]) else 1})
                if row["is_kept"] and not found["isKept"]:
                    text_gone_list.append(file_id)
                if not found["isSame"] or bool(row["is_kept"]) != found["isKept"]:
                    row["is_pushed"] = 0
                row.update({"hash": found["hash"], "is_kept": int(found["isKept"]), "is_text_pushed": 1})
                if found["textIndex"] is not None:
                    text_by_id[file_id] = found["textIndex"]
                    row["is_text_indexed"] = 0
            if len(row_flush_list) >= PARSE_FLUSH:
                flush()
    flush()
    return link_fresh_set, text_gone_list


def link_resolve_all(vault, row_by_id, resolver, link_fresh_set, dirty_set):
    """files came or went: the target of every other link of the vault found again."""
    change_list = []
    for link in vault.store.link_list(vault.vault_id):
        if link["src"] in link_fresh_set:
            continue
        row = row_by_id.get(link["src"])
        if row is None or row["is_gone"]:
            continue
        dst = resolver.resolve(row["path"], link["raw"])
        if dst != link["dst"]:
            change_list.append((dst, link["src"], link["seq"]))
            if row["is_link_pushed"]:
                row["is_link_pushed"] = 0
                dirty_set.add(row["file_id"])
    vault.store.link_dst_set(vault.vault_id, change_list)


# ----------------------------------------------------------------------- push

def table_row_of(vault_id, row):
    extra = {"hash": row["hash"], "linkCount": int(row["link_count"]), "isKept": bool(row["is_kept"])} if row["kind"] == KIND_NOTE else None
    return file_row_build(vault_id, row["file_id"], row["path"], row["kind"], row["parent_id"], row["size"], row["mtime_ms"], extra)


def chunk_list(item_list, size):
    return [item_list[index:index + size] for index in range(0, len(item_list), size)]


def push_stage(vault, row_by_id, text_gone_list, report, stop_event):
    """what changed carried to the table and the bucket. the cache is told of every chunk that arrived."""
    store, vault_id = vault.store, vault.vault_id
    live_list = [row for row in row_by_id.values() if not row["is_gone"]]
    gone_list = [row for row in row_by_id.values() if row["is_gone"]]
    file_push_list = [row for row in live_list if not row["is_pushed"]]
    link_push_list = [row for row in live_list if not row["is_link_pushed"]]
    if vault.mode != MODE_AWS:
        # agent-managed: nothing is carried anywhere, the cache is the truth
        store.file_flag_set(vault_id, [row["file_id"] for row in file_push_list], {"is_pushed": 1})
        store.file_link_pushed_set(vault_id, [row["file_id"] for row in link_push_list])
        store.file_remove_list(vault_id, [row["file_id"] for row in gone_list])
        return
    table, bucket = vault.cloud.table, vault.cloud.bucket
    report.set("rowTotal", len(file_push_list) + sum(row["link_count"] for row in link_push_list) + len(gone_list))

    def file_task(chunk):
        table.batch_put([table_row_of(vault_id, row) for row in chunk])
        store.file_flag_set(vault_id, [row["file_id"] for row in chunk], {"is_pushed": 1})
        return len(chunk)

    def link_task(chunk):
        link_list = store.link_list(vault_id, [row["file_id"] for row in chunk])
        table.batch_put([link_row_build(vault_id, link["src"], link["seq"], {
            "dst": link["dst"], "raw": link["raw"], "alias": link["alias"], "linkKind": link["link_kind"], "line": link["line"], "context": link["context"],
        }) for link in link_list])
        # a note that has fewer links than it had: the rows beyond are removed
        key_list = [(pk_vault(vault_id), sk_link(row["file_id"], seq)) for row in chunk for seq in range(row["link_count"], row["link_count_pushed"])]
        if key_list:
            table.batch_delete(key_list)
        store.file_link_pushed_set(vault_id, [row["file_id"] for row in chunk])
        return len(link_list)

    def gone_task(chunk):
        key_list = [(pk_vault(vault_id), sk_file(row["file_id"])) for row in chunk]
        key_list += [(pk_vault(vault_id), sk_link(row["file_id"], seq)) for row in chunk for seq in range(max(row["link_count"], row["link_count_pushed"]))]
        table.batch_delete(key_list)
        for row in chunk:
            if row["is_kept"]:
                bucket.delete(note_key(vault_id, row["file_id"]))
        store.file_remove_list(vault_id, [row["file_id"] for row in chunk])
        return len(chunk)

    def text_gone_task(chunk):
        for file_id in chunk:
            bucket.delete(note_key(vault_id, file_id))
        return 0

    # the notes of a chunk hold about LINK_ROW_CHUNK link rows together
    link_chunk_list, chunk, count = [], [], 0
    for row in link_push_list:
        chunk.append(row)
        count += max(row["link_count"], 1)
        if count >= LINK_ROW_CHUNK:
            link_chunk_list.append(chunk)
            chunk, count = [], 0
    if chunk:
        link_chunk_list.append(chunk)

    error_list = []
    with ThreadPoolExecutor(max_workers=PUSH_WORKER, thread_name_prefix="push") as pool:
        future_list = [pool.submit(file_task, one) for one in chunk_list(file_push_list, FILE_CHUNK)]
        future_list += [pool.submit(link_task, one) for one in link_chunk_list]
        future_list += [pool.submit(gone_task, one) for one in chunk_list(gone_list, GONE_CHUNK)]
        future_list += [pool.submit(text_gone_task, one) for one in chunk_list(text_gone_list, GONE_CHUNK)]
        pending = set(future_list)
        while pending:
            done, pending = wait(pending, return_when=FIRST_COMPLETED)
            if stop_event.is_set():
                for future in pending:
                    future.cancel()
                raise ScanStop()
            for future in done:
                try:
                    report.add("rowPushed", future.result())
                except Exception as error:  # noqa: BLE001
                    error_list.append(f"{type(error).__name__}: {error}")
    if error_list:
        raise AgentError(CODE_NOT_READY, f"{len(error_list)} batch(es) did not reach the cloud (they are sent again at the next scan): {error_list[0]}", {"reason": "pushFailed"})


# ---------------------------------------------------------------------- index

def index_stage(vault, row_by_id, is_content_on, stop_event):
    store, vault_id, index = vault.store, vault.vault_id, vault.index
    gone_id_list = [row["file_id"] for row in row_by_id.values() if row["is_gone"]]
    path_list = [row for row in row_by_id.values() if not row["is_gone"] and not row["is_indexed"]]
    if path_list or gone_id_list:
        for position, chunk in enumerate(chunk_list(path_list, INDEX_PATH_CHUNK) or [[]]):
            if stop_event.is_set():
                raise ScanStop()
            index.update(KIND_PATH, [(row["file_id"], text_key(row["path"])) for row in chunk], gone_id_list if position == 0 else ())
            store.file_flag_set(vault_id, [row["file_id"] for row in chunk], {"is_indexed": 1})
    if not is_content_on:
        return
    text_list = [row for row in row_by_id.values() if not row["is_gone"] and row["kind"] == KIND_NOTE and not row["is_text_indexed"] and row["hash"]]
    if text_list or gone_id_list:
        for position, chunk in enumerate(chunk_list(text_list, INDEX_CONTENT_CHUNK) or [[]]):
            if stop_event.is_set():
                raise ScanStop()
            text_by_id = store.text_get_list(vault_id, [row["file_id"] for row in chunk])
            index.update(KIND_CONTENT, [(file_id, text.lower()) for file_id, text in text_by_id.items()], gone_id_list if position == 0 else ())
            store.file_flag_set(vault_id, list(text_by_id), {"is_text_indexed": 1})


# ----------------------------------------------------------------------- scan

def content_setting_get(setting):
    content = setting.get("contentIndex") or {}
    return {"isOn": bool(content.get("isOn")), "charMax": int(content.get("charMax") or 0)}


def content_settle(vault, setting):
    """the content index brought to what the vault asks: off -> removed; another limit -> every text indexed again."""
    content = content_setting_get(setting)
    is_content_on = content["isOn"] and content["charMax"] > 0
    if vault.store.meta_get(vault.vault_id, META_CONTENT_INDEX) != content:
        vault.index.clear(KIND_CONTENT)
        vault.store.text_clear(vault.vault_id)
        vault.store.meta_set(vault.vault_id, META_CONTENT_INDEX, content)
    return is_content_on, content["charMax"]


def scan_tail(vault, access, diff, is_full, report, stop_event):
    """everything after the diff: parse, the targets of links, push, index."""
    store, vault_id, setting = vault.store, vault.vault_id, vault.setting
    row_by_id, dirty_set = diff["rowById"], diff["dirtySet"]
    is_content_on, char_max = content_settle(vault, setting)
    if not is_content_on:
        text_id_set = set()
    else:
        text_id_set = store.text_id_set(vault_id)
    # the ids of what is new are in the cache before the cloud hears of them
    store.file_put_list([row_by_id[file_id] for file_id in dirty_set])

    report.stage(SCAN_PARSE)
    # a note is read when it may have changed, when the content index lacks its text, and when
    # whether its text is kept in the bucket is no longer what the setting says (the setting changed)
    is_keep_on = vault.mode == MODE_AWS and bool(setting["isNoteKept"])
    keep_size_max = int(setting["noteKeepSizeMax"])
    parse_id_list = [
        row["file_id"] for row in row_by_id.values()
        if row["kind"] == KIND_NOTE and not row["is_gone"]
        and (
            is_full or row["file_id"] in diff["parseSet"] or not row["hash"] or (is_content_on and row["file_id"] not in text_id_set)
            or bool(row["is_kept"]) != (is_keep_on and row["size"] <= keep_size_max)
        )
    ]
    resolver = LinkResolver([(row["file_id"], row["path"], row["kind"]) for row in row_by_id.values() if not row["is_gone"]])
    link_fresh_set, text_gone_list = parse_stage(vault, access, row_by_id, parse_id_list, resolver, setting, is_content_on, char_max, report, stop_event, dirty_set)
    # a file that is no longer a note: its links leave the cache, its kept text the bucket
    former_note_list = [row for row in row_by_id.values() if row["kind"] != KIND_NOTE and not row["is_gone"] and (row["is_kept"] or (not row["is_link_pushed"] and row["link_count"] == 0))]
    if former_note_list:
        store.link_replace(vault_id, {row["file_id"]: [] for row in former_note_list})
        for row in former_note_list:
            if row["is_kept"]:
                text_gone_list.append(row["file_id"])
                row["is_kept"] = 0
                dirty_set.add(row["file_id"])
    if diff["isFileSetChanged"]:
        link_resolve_all(vault, row_by_id, resolver, link_fresh_set, dirty_set)
    store.file_put_list([row_by_id[file_id] for file_id in dirty_set])

    report.stage(SCAN_PUSH)
    push_stage(vault, row_by_id, text_gone_list, report, stop_event)

    report.stage(SCAN_INDEX)
    index_stage(vault, row_by_id, is_content_on, stop_event)


def scan_run(vault, is_full=False):
    """one scan of a vault, start to end. never raises: how it ended is in the state row."""
    report, stop_event = vault.report, vault.stop_event
    report.begin(is_full)
    try:
        if not vault.cloud.is_connected and vault.mode == MODE_AWS:
            raise AgentError(CODE_NOT_READY, f"the cloud is not reached: {vault.cloud.message}", {"reason": "cloudAway"})
        access = vault.access_get()
        why = access_reach_check(access)
        if why:
            raise AgentError(CODE_NOT_READY, f"the folder of the vault is not reached: {why}", {"reason": "vaultUnreachable"})
        setting = vault.setting
        seen, failed_list = walk(access, set(setting["excludeNameList"]), bool(setting.get("isDotSkipped", True)), report, stop_event)
        diff = diff_make(vault.vault_id, seen, failed_list, vault.store.file_list(vault.vault_id), {suffix.lower() for suffix in setting["noteSuffixList"]})
        scan_tail(vault, access, diff, is_full, report, stop_event)
        vault.store.meta_set(vault.vault_id, META_SCAN_LAST, time_ms())
        message = f"{len(failed_list)} folder(s) were not listed and left as they were: {failed_list[0]}" if failed_list else ""
        report.end(SCAN_IDLE, message)
    except ScanStop:
        report.end(SCAN_IDLE, "stopped before its end: the next scan goes on")
    except AgentError as error:
        report.end(SCAN_FAILED, error.message)
    except Exception as error:  # noqa: BLE001
        traceback.print_exc()
        report.end(SCAN_FAILED, f"{type(error).__name__}: {error}")
