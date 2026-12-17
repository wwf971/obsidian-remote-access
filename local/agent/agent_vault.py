# a vault bound to the agent, while the agent runs: what it is (its spec, as the provider
# said it), its scan, and what is asked of it between scans.
#
# START READING HERE: class Vault.
#   scan_start(is_full) / scan_stop()   a scan in a thread of its own, one at a time (agent_scan.py)
#   search(query, mode, limit)          answered from the index and the cache (agent_search.py)
#   stage(file_id_list, is_refreshed)   the bytes of files put into the bucket for a page: from the asset
#                                       cache of the agent when it holds them in the state the share has
#                                       (agent_cache.py), else read from the share and kept there
#   refresh(file_id, is_forced)         one file looked at again, now
#   move(params)                        a file moved or renamed, the links to it written anew (agent_move.py)
#   note_write(params)                  a note written whole; note_create, folder_create: a note, a folder
#                                       made (agent_write.py)
#   adopt()                             aws-managed, nothing in the cache: the rows the table has are
#                                       taken into the cache, so the ids the table knows are kept
#   drop(is_purged)                     its cache and its index removed; is_purged: its rows and objects too
#   state_write()                       the state row of the vault (v#{vaultId} / state)

import mimetypes
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from agent_access import access_make, access_reach_check
from agent_error import CODE_BAD, CODE_NOT_FOUND, CODE_NOT_READY, AgentError
from agent_index import KIND_CONTENT, KIND_PATH, VaultIndex
from agent_scan import META_SCAN_LAST, ReportQuiet, ScanReport, content_setting_get, scan_run, scan_tail
from agent_search import vault_search
from agent_store import file_public_of, file_row_new
from remote_protocol import (
    KIND_DIR,
    KIND_NOTE,
    MODE_AWS,
    SCAN_FAILED,
    SCAN_IDLE,
    SEARCH_KIND_LIST,
    SEARCH_MODE_LIST,
    SEARCH_PATH,
    SK_FILE_PREFIX,
    SK_LINK_PREFIX,
    SK_STATE,
    note_key,
    pk_vault,
    setting_default_get,
    stage_key,
)

STAGE_COUNT_MAX = 50
# files of one ask read and uploaded side by side
STAGE_WORKER = 8
CONTENT_TYPE_BY_EXT = {".md": "text/markdown; charset=utf-8", ".markdown": "text/markdown; charset=utf-8", ".webp": "image/webp", ".avif": "image/avif", ".svg": "image/svg+xml"}


def time_ms():
    return int(time.time() * 1000)


class Vault:
    def __init__(self, agent, spec):
        self.agent = agent
        self.store = agent.store
        self.cloud = agent.cloud
        self.spec = spec
        self.vault_id = spec["vaultId"]
        # held while a scan, a refresh, a move or a write works on the vault
        self.lock = threading.Lock()
        # held while a scan is being started: whoever asks whether one runs waits for its thread
        self.start_lock = threading.Lock()
        # held while a file of the vault is being moved: one move at a time (agent_move.py)
        self.move_lock = threading.Lock()
        self.stop_event = threading.Event()
        self.thread = None
        self.report = ScanReport(self)
        self.index = VaultIndex(agent.config.dir_state / "index" / self.vault_id)

    # ------------------------------------------------------------------ spec

    @property
    def mode(self):
        return self.spec.get("mode") or MODE_AWS

    @property
    def setting(self):
        """the setting of the vault, what it does not say taken from the default."""
        setting = setting_default_get()
        setting.update(self.spec.get("setting") or {})
        return setting

    def access_get(self):
        return access_make(self.spec.get("access"), self.agent.config)

    def log(self, message):
        self.agent.log(f"vault {self.spec.get('name') or self.vault_id}: {message}")

    # ----------------------------------------------------------------- state

    @property
    def is_scanning(self):
        with self.start_lock:
            return self.thread is not None and self.thread.is_alive()

    def state_build(self):
        """the state row of the vault."""
        content = content_setting_get(self.setting)
        try:
            index = {"pathCount": self.index.count(KIND_PATH), "contentCount": self.index.count(KIND_CONTENT)}
        except Exception:  # noqa: BLE001  an index being written is counted the next time
            index = {"pathCount": 0, "contentCount": 0}
        index.update({"isContentOn": content["isOn"], "contentCharMax": content["charMax"]})
        with self.report.lock:
            scan = dict(self.report.scan)
        return {
            "pk": pk_vault(self.vault_id), "sk": SK_STATE, "agentId": self.agent.config.agent_id, "timeMs": time_ms(), "scan": scan,
            "count": self.store.count_get(self.vault_id), "index": index, "timeScanLastMs": int(self.store.meta_get(self.vault_id, META_SCAN_LAST, 0) or 0),
        }

    def state_write(self):
        if not self.cloud.is_connected:
            return
        try:
            self.cloud.table.put(self.state_build())
        except Exception as error:  # noqa: BLE001  how far a scan is, is said again in a moment
            self.log(f"state not written: {type(error).__name__}: {error}")

    def state_public(self):
        """what the agent says of the vault in its own state."""
        with self.report.lock:
            scan = dict(self.report.scan)
        return {"vaultId": self.vault_id, "state": "scanning" if self.is_scanning else scan["state"], "message": scan["message"]}

    # ------------------------------------------------------------------ scan

    def scan_start(self, is_full=False):
        """-> whether a scan was started (False: one runs already, or a refresh works on the vault)."""
        with self.start_lock:
            if (self.thread is not None and self.thread.is_alive()) or not self.lock.acquire(blocking=False):
                return False
            self.stop_event.clear()

            def run():
                try:
                    scan_run(self, is_full)
                finally:
                    self.lock.release()
                    self.agent.state_changed()

            self.thread = threading.Thread(target=run, name=f"scan-{self.vault_id}", daemon=True)
            self.thread.start()
            return True

    def scan_stop(self, wait_sec=30):
        self.stop_event.set()
        thread = self.thread
        if thread is not None and thread.is_alive():
            thread.join(wait_sec)
        return not self.is_scanning

    # ---------------------------------------------------------------- search

    def search(self, query, mode=SEARCH_PATH, limit=None, kind=None):
        if mode not in SEARCH_MODE_LIST:
            raise AgentError(CODE_BAD, f"mode is one of {', '.join(SEARCH_MODE_LIST)}")
        if kind not in (None, "", *SEARCH_KIND_LIST):
            raise AgentError(CODE_BAD, f"kind is one of {', '.join(SEARCH_KIND_LIST)}, or left out")
        return vault_search(self.store, self.agent.path_cache, self.index, self.vault_id, query, mode, limit, kind or None)

    # ------------------------------------------------------------------ move

    def move(self, params):
        from agent_move import move_start

        return move_start(self, params)

    # ----------------------------------------------------------------- write

    def note_write(self, params):
        from agent_write import note_write

        return note_write(self, params)

    def note_create(self, params):
        from agent_write import note_create

        return note_create(self, params)

    def folder_create(self, params):
        from agent_write import folder_create

        return folder_create(self, params)

    # ----------------------------------------------------------------- stage

    def stage(self, file_id_list, is_refreshed=False):
        """the bytes of files put into the bucket, side by side -> { stageByFileId: { id: { key, size,
        contentType, isCached } | { code, message } } }.

        the bucket is a place of transfer, no cache: every file asked for is uploaded (keeping and
        reusing what lies there is the AWS side cache, not built: ../doc/obsidian-remote-TODO.md).
        the asset cache of the agent spares reading the share again: it answers when it holds the
        file in the state the share has now (its time and size), unless is_refreshed, which reads
        the share again and puts what it read in the cache. a file whose state is not the one the
        vault last knew (changed since the last scan) is looked at again (refresh) after."""
        if not isinstance(file_id_list, list) or len(file_id_list) > STAGE_COUNT_MAX:
            raise AgentError(CODE_BAD, f"fileIdList is a list of at most {STAGE_COUNT_MAX} ids")
        access = self.access_get()
        row_by_id = self.store.file_get_list(self.vault_id, file_id_list)
        with ThreadPoolExecutor(max_workers=STAGE_WORKER, thread_name_prefix="stage") as pool:
            answer_list = list(pool.map(lambda file_id: self.stage_one(access, row_by_id.get(file_id), file_id, is_refreshed), file_id_list))
        found = {file_id: answer for file_id, (answer, _is_stale) in zip(file_id_list, answer_list)}
        for file_id, (_answer, is_stale) in zip(file_id_list, answer_list):
            if is_stale:
                try:
                    self.refresh(file_id)
                except AgentError:
                    # a scan runs (it sees the change itself), or the file went: the next scan says so
                    pass
        return {"stageByFileId": found}

    def stage_one(self, access, row, file_id, is_refreshed):
        """one file uploaded -> (its answer, whether the share has it in another state than the vault knew)."""
        if row is None or row["is_gone"] or row["kind"] == KIND_DIR:
            return {"code": CODE_NOT_FOUND, "message": "the vault has no such file"}, False
        size_max = int((self.agent.config.value.get("limit") or {}).get("stageSizeMax") or 0)
        name = row["path"].rsplit("/", 1)[-1]
        ext = name[name.rfind("."):].lower() if "." in name else ""
        content_type = CONTENT_TYPE_BY_EXT.get(ext) or mimetypes.guess_type(name)[0] or "application/octet-stream"
        try:
            # the state of the file on the share now: what the cache is checked against, and what the key says
            stat = access.stat(row["path_disk"])
            if stat is None or stat["isDir"]:
                return {"code": CODE_NOT_FOUND, "message": "the file is no longer where it was (the next scan says where it went)"}, False
            if size_max and stat["size"] > size_max:
                return {"code": CODE_BAD, "message": f"the file is larger than the agent hands on ({stat['size']} > {size_max} bytes)", "data": {"reason": "fileTooLarge"}}, False
            cache = self.agent.cache
            data = None if is_refreshed else cache.get(self.vault_id, file_id, stat["mtimeMs"], stat["size"])
            is_cached = data is not None
            if data is None:
                data = access.read(row["path_disk"])
                cache.put(self.vault_id, file_id, stat["mtimeMs"], stat["size"], data)
            key = stage_key(self.vault_id, file_id, stat["mtimeMs"], stat["size"])
            self.cloud.bucket.put(key, data, content_type)
            is_stale = stat["mtimeMs"] != row["mtime_ms"] or stat["size"] != row["size"]
            return {"key": key, "size": stat["size"], "contentType": content_type, "isCached": is_cached}, is_stale
        except AgentError as error:
            return {"code": error.code, "message": error.message}, False
        except Exception as error:  # noqa: BLE001
            return {"code": CODE_NOT_READY, "message": f"the file was not handed on: {type(error).__name__}: {error}"}, False

    # --------------------------------------------------------------- refresh

    def refresh(self, file_id, is_forced=False):
        """one file looked at again -> { isChanged, file }; a file that is gone: its rows removed, -3.
        is_forced: what the agent keeps of it is not trusted: its bytes leave the asset cache, and a
        note is read and parsed again (its links, its text in the bucket) even when its time and size
        are those the vault knew."""
        if not self.lock.acquire(blocking=False):
            raise AgentError(CODE_NOT_READY, "a scan of the vault runs: it looks at the file itself", {"reason": "scanRunning"})
        try:
            row_list = self.store.file_list(self.vault_id)
            row = next((one for one in row_list if one["file_id"] == file_id and not one["is_gone"]), None)
            if row is None:
                raise AgentError(CODE_NOT_FOUND, "the vault has no such file")
            if is_forced:
                self.agent.cache.drop(self.vault_id, file_id)
            access = self.access_get()
            stat = access.stat(row["path_disk"])
            is_gone = stat is None or stat["isDir"] != (row["kind"] == KIND_DIR)
            is_same = not is_gone and (row["kind"] == KIND_DIR or (stat["size"] == row["size"] and stat["mtimeMs"] == row["mtime_ms"]))
            if is_same and not (is_forced and row["kind"] == KIND_NOTE):
                return {"isChanged": False, "file": file_public_of(row)}
            hash_before = row.get("hash") or ""
            diff = {"rowById": {one["file_id"]: one for one in row_list}, "dirtySet": {file_id}, "parseSet": set(), "isFileSetChanged": is_gone}
            if is_gone:
                # what lies in a folder that is gone is gone with it
                prefix = row["path"] + "/"
                for one in row_list:
                    if one["file_id"] == file_id or (row["kind"] == KIND_DIR and one["path"].startswith(prefix)):
                        one["is_gone"] = 1
                        diff["dirtySet"].add(one["file_id"])
            else:
                row.update({"size": stat["size"], "mtime_ms": stat["mtimeMs"], "is_pushed": 0})
                if row["kind"] == KIND_NOTE:
                    diff["parseSet"].add(file_id)
            scan_tail(self, access, diff, False, ReportQuiet(), threading.Event())
            self.state_write()
            if is_gone:
                raise AgentError(CODE_NOT_FOUND, "the file is gone: what the vault kept of it was removed", {"reason": "fileGone"})
            row_now = self.store.file_get(self.vault_id, file_id)
            return {"isChanged": not is_same or (row_now.get("hash") or "") != hash_before, "file": file_public_of(row_now)}
        finally:
            self.lock.release()

    # ------------------------------------------------------- adopt and drop

    def adopt(self):
        """the rows the table has of the vault taken into an empty cache -> how many files."""
        if self.mode != MODE_AWS or not self.cloud.is_connected or not self.store.vault_is_empty(self.vault_id):
            return 0
        table = self.cloud.table
        row_list = []
        for row in table.query_all(pk_vault(self.vault_id), SK_FILE_PREFIX):
            held = file_row_new(self.vault_id, row["fileId"], row["path"], row["path"], row.get("parentId") or "", row["kind"], row.get("size") or 0, row.get("mtimeMs") or 0)
            held.update({
                "hash": row.get("hash") or "", "link_count": int(row.get("linkCount") or 0), "link_count_pushed": int(row.get("linkCount") or 0),
                "is_kept": int(bool(row.get("isKept"))), "is_pushed": 1,
            })
            row_list.append(held)
        if not row_list:
            return 0
        link_by_src = {}
        for row in table.query_all(pk_vault(self.vault_id), SK_LINK_PREFIX):
            link_by_src.setdefault(row["src"], []).append({
                "vault_id": self.vault_id, "src": row["src"], "seq": int(row["seq"]), "dst": row.get("dst") or "", "raw": row.get("raw") or "",
                "alias": row.get("alias") or "", "link_kind": row.get("linkKind") or "", "line": int(row.get("line") or 0), "context": row.get("context") or "",
            })
        self.store.file_put_list(row_list)
        self.store.link_replace(self.vault_id, link_by_src)
        self.log(f"adopted {len(row_list)} file(s) the table already had")
        return len(row_list)

    def drop(self, is_purged=False):
        """the vault is no longer bound here: its scan stopped, its cache and its index removed."""
        self.scan_stop()
        if is_purged and self.cloud.is_connected:
            table, bucket = self.cloud.table, self.cloud.bucket
            table.batch_delete([(row["pk"], row["sk"]) for row in table.query_all(pk_vault(self.vault_id))])
            bucket.delete_prefix(f"note/{self.vault_id}/")
            bucket.delete_prefix(f"stage/{self.vault_id}/")
        self.store.vault_clear(self.vault_id)
        self.agent.path_cache.drop(self.vault_id)
        self.agent.cache.drop(self.vault_id)
        self.index.remove()

    def reach_message(self):
        """None when its folder is reached, else why not."""
        try:
            return access_reach_check(self.access_get())
        except AgentError as error:
            return error.message
