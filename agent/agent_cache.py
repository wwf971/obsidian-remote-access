# the asset cache of the agent: the bytes of files of vaults (pictures, pdfs, any file a page asks
# for) kept on the disk of the agent for a while, so a file asked for again is not read from the
# share again. design: ../doc/obsidian-remote-agent.md#the-asset-cache
#
# standalone: the standard library alone. it knows a file by two ids and the state it was read in,
# nothing of vaults, scans, the cloud or the ops that use it (agent_vault.py: stage).
#
# START READING HERE: class AssetCache.
#
#   an entry     the bytes of ONE file in ONE state: (vaultId, fileId) read when it had mtimeMs and
#                size. a file has one entry at most: bytes of a newer state replace the older
#   get(...)     the bytes when the entry is of that state and has not expired, else None (a miss)
#   put(...)     kept: written to a temporary file and renamed, so an entry is never half written; a
#                file larger than itemSizeMax is not kept
#   drop(vault_id, file_id=None)    one file or a whole vault forgotten (read again by force, unbound)
#   clean()      what expired removed, then the least lately used until at most sizeMax bytes are
#                kept. a thread of its own runs it every cleanIntervalMin (cleaner_start), and a put
#                that passes sizeMax runs it at once
#   clear()      everything
#   stat()       what the agent says of its cache (its state row, the portal Manage)
#
# an entry expires ttl after it was PUT (read from the share), however much it was used since: a
# file changed on the share without its time or size changing is read again at the latest then.
#
# on its disk, below the folder it is given ({agent}/data/cache/asset/):
#   index.sqlite          an entry a row: vault_id, file_id, mtime_ms, size, byte_count, time_put_ms, time_used_ms
#   {vaultId}/{fileId}    the bytes

import os
import shutil
import sqlite3
import threading
import time
from pathlib import Path

TTL_HOUR_DEFAULT = 168
SIZE_MAX_MB_DEFAULT = 2048
ITEM_SIZE_MAX_MB_DEFAULT = 100
CLEAN_INTERVAL_MIN_DEFAULT = 60
# what a setting may be: (least, most)
SETTING_RANGE = {"ttlHour": (1, 24 * 365), "sizeMaxMb": (16, 1024 * 1024), "itemSizeMaxMb": (1, 4096), "cleanIntervalMin": (1, 24 * 60)}
MB = 1024 * 1024


def setting_default_get():
    return {"ttlHour": TTL_HOUR_DEFAULT, "sizeMaxMb": SIZE_MAX_MB_DEFAULT, "itemSizeMaxMb": ITEM_SIZE_MAX_MB_DEFAULT, "cleanIntervalMin": CLEAN_INTERVAL_MIN_DEFAULT}


def setting_read(value):
    """a setting of the cache, every key in its range -> a mapping, or ValueError saying what is wrong."""
    setting = setting_default_get()
    for key, found in (value or {}).items():
        if key not in SETTING_RANGE:
            raise ValueError(f"the cache has no setting {key}: {', '.join(SETTING_RANGE)}")
        low, high = SETTING_RANGE[key]
        try:
            number = int(found)
        except (TypeError, ValueError):
            raise ValueError(f"{key} is a whole number") from None
        if not low <= number <= high:
            raise ValueError(f"{key} is from {low} to {high}")
        setting[key] = number
    return setting


def time_ms():
    return int(time.time() * 1000)


class AssetCache:
    def __init__(self, dir_cache, setting=None, time_ms_get=time_ms):
        self.dir = Path(dir_cache)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.time_ms_get = time_ms_get
        self.setting = setting_read(setting)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(str(self.dir / "index.sqlite"), check_same_thread=False, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS entry (vault_id TEXT NOT NULL, file_id TEXT NOT NULL, mtime_ms INTEGER NOT NULL, size INTEGER NOT NULL,"
            " byte_count INTEGER NOT NULL, time_put_ms INTEGER NOT NULL, time_used_ms INTEGER NOT NULL, PRIMARY KEY (vault_id, file_id))"
        )
        self.db.execute("CREATE INDEX IF NOT EXISTS entry_used ON entry (time_used_ms)")
        self.hit_count = 0
        self.miss_count = 0
        self.time_clean_last_ms = 0
        self.clean_last = {"removedCount": 0, "byteRemoved": 0}
        self.thread = None

    # ---------------------------------------------------------------- what it holds

    def path_of(self, vault_id, file_id):
        if not vault_id or not file_id or "/" in vault_id + file_id or vault_id.startswith(".") or file_id.startswith("."):
            raise ValueError("an entry is named by two plain ids")
        return self.dir / vault_id / file_id

    @property
    def ttl_ms(self):
        return self.setting["ttlHour"] * 3600 * 1000

    def get(self, vault_id, file_id, mtime_ms, size):
        """the bytes of the file in that state, or None."""
        now = self.time_ms_get()
        with self.lock:
            row = self.db.execute("SELECT mtime_ms, size, time_put_ms FROM entry WHERE vault_id = ? AND file_id = ?", (vault_id, file_id)).fetchone()
            if row is None or row[0] != int(mtime_ms) or row[1] != int(size) or now - row[2] > self.ttl_ms:
                self.miss_count += 1
                return None
            try:
                data = self.path_of(vault_id, file_id).read_bytes()
            except OSError:
                # the bytes went (removed by hand): no entry any more
                self.db.execute("DELETE FROM entry WHERE vault_id = ? AND file_id = ?", (vault_id, file_id))
                self.miss_count += 1
                return None
            self.db.execute("UPDATE entry SET time_used_ms = ? WHERE vault_id = ? AND file_id = ?", (now, vault_id, file_id))
            self.hit_count += 1
            return data

    def put(self, vault_id, file_id, mtime_ms, size, data):
        """the bytes kept as the entry of the file -> whether they were (too large: not)."""
        if len(data) > self.setting["itemSizeMaxMb"] * MB:
            return False
        path = self.path_of(vault_id, file_id)
        now = self.time_ms_get()
        with self.lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            path_temp = path.with_name(f".{file_id}.{os.getpid()}.{threading.get_ident()}")
            path_temp.write_bytes(data)
            os.replace(path_temp, path)
            self.db.execute(
                "INSERT OR REPLACE INTO entry (vault_id, file_id, mtime_ms, size, byte_count, time_put_ms, time_used_ms) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (vault_id, file_id, int(mtime_ms), int(size), len(data), now, now),
            )
            if self.byte_count_get() > self.setting["sizeMaxMb"] * MB:
                self.clean()
        return True

    def drop(self, vault_id, file_id=None):
        """one file, or every file of a vault, forgotten -> how many entries."""
        with self.lock:
            if file_id is None:
                count = self.db.execute("DELETE FROM entry WHERE vault_id = ?", (vault_id,)).rowcount
                if vault_id and "/" not in vault_id and not vault_id.startswith("."):
                    shutil.rmtree(self.dir / vault_id, ignore_errors=True)
                return count
            count = self.db.execute("DELETE FROM entry WHERE vault_id = ? AND file_id = ?", (vault_id, file_id)).rowcount
            try:
                self.path_of(vault_id, file_id).unlink()
            except (OSError, ValueError):
                pass
            return count

    # ---------------------------------------------------------------- keeping it small

    def byte_count_get(self):
        return int(self.db.execute("SELECT COALESCE(SUM(byte_count), 0) FROM entry").fetchone()[0])

    def entry_remove(self, key_list):
        removed, byte_removed = 0, 0
        for vault_id, file_id, byte_count in key_list:
            self.db.execute("DELETE FROM entry WHERE vault_id = ? AND file_id = ?", (vault_id, file_id))
            try:
                self.path_of(vault_id, file_id).unlink()
            except (OSError, ValueError):
                pass
            removed += 1
            byte_removed += int(byte_count)
        return removed, byte_removed

    def clean(self):
        """what expired, then the least lately used beyond sizeMax -> { removedCount, byteRemoved }."""
        now = self.time_ms_get()
        with self.lock:
            expired = self.db.execute("SELECT vault_id, file_id, byte_count FROM entry WHERE time_put_ms < ?", (now - self.ttl_ms,)).fetchall()
            removed, byte_removed = self.entry_remove(expired)
            over = self.byte_count_get() - self.setting["sizeMaxMb"] * MB
            if over > 0:
                lru_list, freed = [], 0
                for vault_id, file_id, byte_count in self.db.execute("SELECT vault_id, file_id, byte_count FROM entry ORDER BY time_used_ms"):
                    if freed >= over:
                        break
                    lru_list.append((vault_id, file_id, byte_count))
                    freed += int(byte_count)
                count, byte_count_removed = self.entry_remove(lru_list)
                removed += count
                byte_removed += byte_count_removed
            self.time_clean_last_ms = now
            self.clean_last = {"removedCount": removed, "byteRemoved": byte_removed}
            return dict(self.clean_last)

    def clear(self):
        """everything -> how many entries went."""
        with self.lock:
            count = self.db.execute("DELETE FROM entry").rowcount
            for child in self.dir.iterdir():
                if child.is_dir():
                    shutil.rmtree(child, ignore_errors=True)
            return count

    def setting_set(self, patch):
        """a part of the setting changed (ValueError: what is wrong) -> the whole setting."""
        with self.lock:
            self.setting = setting_read(dict(self.setting, **(patch or {})))
            return dict(self.setting)

    def stat(self):
        with self.lock:
            count, byte_count = self.db.execute("SELECT COUNT(*), COALESCE(SUM(byte_count), 0) FROM entry").fetchone()
            return {
                "entryCount": int(count), "byteCount": int(byte_count), "setting": dict(self.setting),
                "hitCount": self.hit_count, "missCount": self.miss_count,
                "timeCleanLastMs": self.time_clean_last_ms, "cleanLast": dict(self.clean_last),
            }

    # ---------------------------------------------------------------- its cleaner

    def cleaner_start(self, stop_event, on_clean=None, interval_sec=None):
        """a thread cleaning the cache every cleanIntervalMin (interval_sec: another pace, for tests)
        until stop_event is set. on_clean(result): told after each round that removed something."""

        def loop():
            while not stop_event.wait(interval_sec if interval_sec is not None else self.setting["cleanIntervalMin"] * 60):
                try:
                    result = self.clean()
                    if on_clean and result["removedCount"]:
                        on_clean(result)
                except Exception:  # noqa: BLE001  the next round tries again
                    pass

        self.thread = threading.Thread(target=loop, name="cache-clean", daemon=True)
        self.thread.start()
        return self.thread

    def close(self):
        with self.lock:
            self.db.close()
