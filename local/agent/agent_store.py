# the local cache of the agent: sqlite (data/state/cache.sqlite). what the agent last saw of
# every vault bound to it, and what of it the cloud and the index already have. it is made
# again by a scan (for an aws-managed vault: its ids are taken back from the table first), so
# losing it loses nothing.
#
#   file        a file or a folder of a vault, as last seen
#       path          as it is kept everywhere (NFC); path_disk: as the disk names it (a mac writes NFD)
#       hash          sha1 of a note's bytes ('' until it was read)
#       link_count    the links of the note now; link_count_pushed: how many link rows the table has
#       is_pushed, is_link_pushed, is_text_pushed     the table has its row / its link rows; the bucket its text
#       is_indexed, is_text_indexed                   the whoosh index has its path / its text
#       is_gone       it is no longer in the vault, and the cloud was not told yet (the row is
#                     removed once it was)
#   link        a link of a note: src, seq, dst ('' not found), raw, alias, link_kind, line, context
#   note_text   the part of a note's text the content index holds (what a hit is verified in)
#   meta        small facts of a vault: when it was last scanned, what the content index was built with
#
# one connection for all threads behind one lock: a scan writes in few large transactions, a
# search reads a little.

import json
import sqlite3
import threading

FILE_COLUMN_LIST = [
    "vault_id", "file_id", "path", "path_disk", "parent_id", "kind", "size", "mtime_ms", "hash",
    "link_count", "link_count_pushed", "is_kept", "is_pushed", "is_link_pushed", "is_text_pushed",
    "is_indexed", "is_text_indexed", "is_gone",
]
LINK_COLUMN_LIST = ["vault_id", "src", "seq", "dst", "raw", "alias", "link_kind", "line", "context"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS file (
    vault_id TEXT NOT NULL, file_id TEXT NOT NULL, path TEXT NOT NULL, path_disk TEXT NOT NULL, parent_id TEXT NOT NULL,
    kind TEXT NOT NULL, size INTEGER NOT NULL, mtime_ms INTEGER NOT NULL, hash TEXT NOT NULL DEFAULT '',
    link_count INTEGER NOT NULL DEFAULT 0, link_count_pushed INTEGER NOT NULL DEFAULT 0, is_kept INTEGER NOT NULL DEFAULT 0,
    is_pushed INTEGER NOT NULL DEFAULT 0, is_link_pushed INTEGER NOT NULL DEFAULT 1, is_text_pushed INTEGER NOT NULL DEFAULT 1,
    is_indexed INTEGER NOT NULL DEFAULT 0, is_text_indexed INTEGER NOT NULL DEFAULT 0, is_gone INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (vault_id, file_id)
);
CREATE INDEX IF NOT EXISTS file_path ON file (vault_id, path);
CREATE TABLE IF NOT EXISTS link (
    vault_id TEXT NOT NULL, src TEXT NOT NULL, seq INTEGER NOT NULL, dst TEXT NOT NULL, raw TEXT NOT NULL, alias TEXT NOT NULL,
    link_kind TEXT NOT NULL, line INTEGER NOT NULL, context TEXT NOT NULL,
    PRIMARY KEY (vault_id, src, seq)
);
CREATE INDEX IF NOT EXISTS link_dst ON link (vault_id, dst);
CREATE TABLE IF NOT EXISTS note_text (
    vault_id TEXT NOT NULL, file_id TEXT NOT NULL, text TEXT NOT NULL,
    PRIMARY KEY (vault_id, file_id)
);
CREATE TABLE IF NOT EXISTS meta (
    vault_id TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL,
    PRIMARY KEY (vault_id, key)
);
"""

IN_MAX = 500


def chunk_list(item_list, size):
    return [item_list[index:index + size] for index in range(0, len(item_list), size)]


class Store:
    def __init__(self, path):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(SCHEMA)
        # every change of the files of a vault moves its version: what is kept of them in memory is read again
        self.version_by_vault = {}

    def close(self):
        with self.lock:
            self.db.close()

    def version_get(self, vault_id):
        return self.version_by_vault.get(vault_id, 0)

    def _moved(self, vault_id):
        self.version_by_vault[vault_id] = self.version_by_vault.get(vault_id, 0) + 1

    # ------------------------------------------------------------------ file

    def file_list(self, vault_id):
        """every file row of a vault, the gone ones included, as dicts."""
        with self.lock:
            return [dict(row) for row in self.db.execute("SELECT * FROM file WHERE vault_id = ?", (vault_id,))]

    def file_get(self, vault_id, file_id):
        with self.lock:
            row = self.db.execute("SELECT * FROM file WHERE vault_id = ? AND file_id = ?", (vault_id, file_id)).fetchone()
            return dict(row) if row else None

    def file_get_list(self, vault_id, file_id_list):
        found = {}
        with self.lock:
            for chunk in chunk_list(list(file_id_list), IN_MAX):
                marks = ",".join("?" * len(chunk))
                for row in self.db.execute(f"SELECT * FROM file WHERE vault_id = ? AND file_id IN ({marks})", [vault_id] + chunk):
                    found[row["file_id"]] = dict(row)
        return found

    def file_put_list(self, row_list):
        """rows written whole (new ones, changed ones)."""
        if not row_list:
            return
        marks = ",".join("?" * len(FILE_COLUMN_LIST))
        with self.lock:
            self.db.execute("BEGIN")
            self.db.executemany(f"INSERT OR REPLACE INTO file ({','.join(FILE_COLUMN_LIST)}) VALUES ({marks})", [[row[name] for name in FILE_COLUMN_LIST] for row in row_list])
            self.db.execute("COMMIT")
            for vault_id in {row["vault_id"] for row in row_list}:
                self._moved(vault_id)

    def file_flag_set(self, vault_id, file_id_list, flag_dict):
        """some columns of some rows set: what a push or an indexing got done."""
        if not file_id_list or not flag_dict:
            return
        assign = ", ".join(f"{name} = ?" for name in flag_dict)
        with self.lock:
            self.db.execute("BEGIN")
            for chunk in chunk_list(list(file_id_list), IN_MAX):
                marks = ",".join("?" * len(chunk))
                self.db.execute(f"UPDATE file SET {assign} WHERE vault_id = ? AND file_id IN ({marks})", list(flag_dict.values()) + [vault_id] + chunk)
            self.db.execute("COMMIT")

    def file_link_pushed_set(self, vault_id, file_id_list):
        """the link rows of these notes are in the table as the cache has them."""
        with self.lock:
            self.db.execute("BEGIN")
            for chunk in chunk_list(list(file_id_list), IN_MAX):
                marks = ",".join("?" * len(chunk))
                self.db.execute(f"UPDATE file SET is_link_pushed = 1, link_count_pushed = link_count WHERE vault_id = ? AND file_id IN ({marks})", [vault_id] + chunk)
            self.db.execute("COMMIT")

    def file_remove_list(self, vault_id, file_id_list):
        """files forgotten whole: their rows, their links, their texts."""
        if not file_id_list:
            return
        with self.lock:
            self.db.execute("BEGIN")
            for chunk in chunk_list(list(file_id_list), IN_MAX):
                marks = ",".join("?" * len(chunk))
                for table, column in (("file", "file_id"), ("link", "src"), ("note_text", "file_id")):
                    self.db.execute(f"DELETE FROM {table} WHERE vault_id = ? AND {column} IN ({marks})", [vault_id] + chunk)
            self.db.execute("COMMIT")
            self._moved(vault_id)

    def count_get(self, vault_id):
        """{ file (every file, notes among them), note, dir, link, linkUnresolved }."""
        with self.lock:
            by_kind = {"file": 0, "note": 0, "dir": 0}
            for row in self.db.execute("SELECT kind, COUNT(*) AS n FROM file WHERE vault_id = ? AND is_gone = 0 GROUP BY kind", (vault_id,)):
                by_kind[row["kind"]] = row["n"]
            count = {"file": by_kind["file"] + by_kind["note"], "note": by_kind["note"], "dir": by_kind["dir"]}
            link = self.db.execute("SELECT COUNT(*) AS n, SUM(CASE WHEN dst = '' THEN 1 ELSE 0 END) AS u FROM link WHERE vault_id = ?", (vault_id,)).fetchone()
            count["link"] = link["n"] or 0
            count["linkUnresolved"] = link["u"] or 0
            return count

    # ------------------------------------------------------------------ link

    def link_list(self, vault_id, src_list=None):
        """the links of a vault (or of some notes), ordered by src and seq."""
        with self.lock:
            if src_list is None:
                return [dict(row) for row in self.db.execute("SELECT * FROM link WHERE vault_id = ? ORDER BY src, seq", (vault_id,))]
            found = []
            for chunk in chunk_list(list(src_list), IN_MAX):
                marks = ",".join("?" * len(chunk))
                found.extend(dict(row) for row in self.db.execute(f"SELECT * FROM link WHERE vault_id = ? AND src IN ({marks}) ORDER BY src, seq", [vault_id] + chunk))
            return found

    def link_replace(self, vault_id, link_list_by_src):
        """the links of some notes written anew: { src: [link row] }."""
        if not link_list_by_src:
            return
        marks = ",".join("?" * len(LINK_COLUMN_LIST))
        with self.lock:
            self.db.execute("BEGIN")
            for chunk in chunk_list(list(link_list_by_src), IN_MAX):
                self.db.execute(f"DELETE FROM link WHERE vault_id = ? AND src IN ({','.join('?' * len(chunk))})", [vault_id] + chunk)
            self.db.executemany(
                f"INSERT INTO link ({','.join(LINK_COLUMN_LIST)}) VALUES ({marks})",
                [[row[name] for name in LINK_COLUMN_LIST] for row_list in link_list_by_src.values() for row in row_list],
            )
            self.db.execute("COMMIT")

    def link_dst_set(self, vault_id, change_list):
        """the target of some links changed: [(dst, src, seq)]."""
        if not change_list:
            return
        with self.lock:
            self.db.execute("BEGIN")
            self.db.executemany("UPDATE link SET dst = ? WHERE vault_id = ? AND src = ? AND seq = ?", [(dst, vault_id, src, seq) for dst, src, seq in change_list])
            self.db.execute("COMMIT")

    # ------------------------------------------------------------- note text

    def text_put_list(self, vault_id, text_by_file_id):
        if not text_by_file_id:
            return
        with self.lock:
            self.db.execute("BEGIN")
            self.db.executemany("INSERT OR REPLACE INTO note_text (vault_id, file_id, text) VALUES (?, ?, ?)", [(vault_id, file_id, text) for file_id, text in text_by_file_id.items()])
            self.db.execute("COMMIT")

    def text_get_list(self, vault_id, file_id_list):
        found = {}
        with self.lock:
            for chunk in chunk_list(list(file_id_list), IN_MAX):
                marks = ",".join("?" * len(chunk))
                for row in self.db.execute(f"SELECT file_id, text FROM note_text WHERE vault_id = ? AND file_id IN ({marks})", [vault_id] + chunk):
                    found[row["file_id"]] = row["text"]
        return found

    def text_id_set(self, vault_id):
        with self.lock:
            return {row["file_id"] for row in self.db.execute("SELECT file_id FROM note_text WHERE vault_id = ?", (vault_id,))}

    def text_clear(self, vault_id):
        with self.lock:
            self.db.execute("DELETE FROM note_text WHERE vault_id = ?", (vault_id,))
            self.db.execute("UPDATE file SET is_text_indexed = 0 WHERE vault_id = ?", (vault_id,))

    # ------------------------------------------------------------------ meta

    def meta_get(self, vault_id, key, default=None):
        with self.lock:
            row = self.db.execute("SELECT value FROM meta WHERE vault_id = ? AND key = ?", (vault_id, key)).fetchone()
        return json.loads(row["value"]) if row else default

    def meta_set(self, vault_id, key, value):
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO meta (vault_id, key, value) VALUES (?, ?, ?)", (vault_id, key, json.dumps(value)))

    # ----------------------------------------------------------------- vault

    def vault_is_empty(self, vault_id):
        with self.lock:
            return self.db.execute("SELECT 1 FROM file WHERE vault_id = ? LIMIT 1", (vault_id,)).fetchone() is None

    def vault_clear(self, vault_id):
        """everything the cache holds of a vault."""
        with self.lock:
            self.db.execute("BEGIN")
            for table in ("file", "link", "note_text", "meta"):
                self.db.execute(f"DELETE FROM {table} WHERE vault_id = ?", (vault_id,))
            self.db.execute("COMMIT")
            self._moved(vault_id)


def file_row_new(vault_id, file_id, path, path_disk, parent_id, kind, size, mtime_ms):
    """a file row of the cache, as a file seen for the first time."""
    return {
        "vault_id": vault_id, "file_id": file_id, "path": path, "path_disk": path_disk, "parent_id": parent_id, "kind": kind,
        "size": int(size), "mtime_ms": int(mtime_ms), "hash": "", "link_count": 0, "link_count_pushed": 0, "is_kept": 0,
        "is_pushed": 0, "is_link_pushed": 1, "is_text_pushed": 1, "is_indexed": 0, "is_text_indexed": 0, "is_gone": 0,
    }


def file_public_of(row):
    """a file row of the cache as a page reads it (remote_protocol.file_public of its table row)."""
    name = row["path"].rsplit("/", 1)[-1]
    index = name.rfind(".")
    return {
        "fileId": row["file_id"], "path": row["path"], "name": name, "parentId": row["parent_id"] or "", "kind": row["kind"],
        "ext": "" if row["kind"] == "dir" or index <= 0 else name[index:].lower(), "size": int(row["size"]), "mtimeMs": int(row["mtime_ms"]),
        "linkCount": int(row["link_count"]), "isKept": bool(row["is_kept"]), "hash": row["hash"] or "",
    }
