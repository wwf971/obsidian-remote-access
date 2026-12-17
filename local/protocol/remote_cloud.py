# the three things of the cloud both sides work with, as ONE interface each: the table, a
# queue, the bucket. the provider and the agent are written against these, so they run the
# same on aws (remote_cloud_aws.py) and in memory (this file: tests, a whole stack on one
# machine).
#
#   Table    get(pk, sk) -> row | None            put(row)            delete(pk, sk)
#            update(pk, sk, patch, remove_list)   top level attributes set / removed; the row is made when absent
#            batch_put(row_list)                  batch_delete(key_list)       batch_get(key_list) -> { (pk, sk): row }
#            query(pk, sk_prefix=None, index=None, limit=None, cursor=None, is_reverse=False) -> (row_list, cursor)
#                index: None (the table) | "gsi1" | "gsi2"; then pk and sk_prefix are of the index, and a row
#                carries its keys and the attributes of remote_protocol.GSI_INCLUDE_LIST alone
#                cursor: an opaque text; None when there is nothing after
#            query_all(pk, sk_prefix=None, index=None) -> every row (all pages)
#   Queue    send(body)        receive(wait_sec, count_max) -> [(handle, body)]        delete(handle)
#   Bucket   put(key, data, content_type, content_encoding=None)     get(key) -> bytes | None
#            head(key) -> { size } | None       delete(key)      delete_prefix(prefix) -> count
#            url_get(key, expire_sec, file_name=None, content_type=None) -> an address anyone reads the bytes at
#
# rows are plain python values (text, int, float, bool, None, list, dict). a row has pk and sk.
#
# standalone: the standard library and remote_protocol.py.

import base64
import copy
import json
import threading
import time

from remote_protocol import GSI_INCLUDE_LIST, INDEX_LIST

KEY_NAME_LIST = ["pk", "sk"] + [f"{index}{part}" for index in INDEX_LIST for part in ("pk", "sk")]


def cursor_encode(value):
    return base64.urlsafe_b64encode(json.dumps(value, separators=(",", ":")).encode("utf-8")).decode("ascii")


def cursor_decode(cursor):
    return json.loads(base64.urlsafe_b64decode(str(cursor).encode("ascii")).decode("utf-8"))


def index_project(row):
    """a row as an index answers it: its keys and the attributes the projection includes."""
    return {key: value for key, value in row.items() if key in KEY_NAME_LIST or key in GSI_INCLUDE_LIST}


class TableMemory:
    def __init__(self):
        self.row_by_key = {}
        self.lock = threading.RLock()

    def get(self, pk, sk):
        with self.lock:
            row = self.row_by_key.get((pk, sk))
            return copy.deepcopy(row) if row is not None else None

    def put(self, row):
        with self.lock:
            self.row_by_key[(row["pk"], row["sk"])] = copy.deepcopy(row)

    def update(self, pk, sk, patch, remove_list=()):
        with self.lock:
            row = self.row_by_key.setdefault((pk, sk), {"pk": pk, "sk": sk})
            row.update(copy.deepcopy(patch or {}))
            for name in remove_list or ():
                row.pop(name, None)

    def delete(self, pk, sk):
        with self.lock:
            self.row_by_key.pop((pk, sk), None)

    def batch_put(self, row_list):
        for row in row_list:
            self.put(row)

    def batch_delete(self, key_list):
        for pk, sk in key_list:
            self.delete(pk, sk)

    def batch_get(self, key_list):
        found = {}
        for pk, sk in key_list:
            row = self.get(pk, sk)
            if row is not None:
                found[(pk, sk)] = row
        return found

    def query(self, pk, sk_prefix=None, index=None, limit=None, cursor=None, is_reverse=False):
        pk_name, sk_name = (f"{index}pk", f"{index}sk") if index else ("pk", "sk")
        with self.lock:
            row_list = [row for row in self.row_by_key.values() if row.get(pk_name) == pk and (sk_prefix is None or str(row.get(sk_name) or "").startswith(sk_prefix))]
        # rows of one index key are told apart by their table key, as dynamodb does
        row_list.sort(key=lambda row: (row.get(sk_name) or "", row["pk"], row["sk"]), reverse=is_reverse)
        start = int(cursor_decode(cursor)["offset"]) if cursor else 0
        end = len(row_list) if limit is None else start + int(limit)
        page = [index_project(row) if index else copy.deepcopy(row) for row in row_list[start:end]]
        return page, (cursor_encode({"offset": end}) if end < len(row_list) else None)

    def query_all(self, pk, sk_prefix=None, index=None):
        return self.query(pk, sk_prefix, index)[0]


class QueueMemory:
    def __init__(self):
        self.body_list = []
        self.condition = threading.Condition()

    def send(self, body):
        with self.condition:
            self.body_list.append(json.loads(json.dumps(body)))
            self.condition.notify_all()

    def receive(self, wait_sec=0, count_max=10):
        end = time.time() + float(wait_sec or 0)
        with self.condition:
            while not self.body_list:
                left = end - time.time()
                if left <= 0:
                    return []
                self.condition.wait(left)
            taken, self.body_list = self.body_list[:count_max], self.body_list[count_max:]
        return [(None, body) for body in taken]

    def delete(self, handle):
        return None


class BucketMemory:
    """url_base: where http_get_make of a local server answers the keys (a url of an object is
    {url_base}/{key}); '' for a bucket nobody reads by an address."""

    def __init__(self, url_base=""):
        self.object_by_key = {}
        self.url_base = url_base.rstrip("/")
        self.lock = threading.RLock()

    def put(self, key, data, content_type="application/octet-stream", content_encoding=None):
        with self.lock:
            self.object_by_key[key] = {"data": bytes(data), "contentType": content_type, "contentEncoding": content_encoding}

    def get(self, key):
        with self.lock:
            found = self.object_by_key.get(key)
            return found["data"] if found else None

    def object_get(self, key):
        with self.lock:
            return self.object_by_key.get(key)

    def head(self, key):
        with self.lock:
            found = self.object_by_key.get(key)
            return {"size": len(found["data"])} if found else None

    def delete(self, key):
        with self.lock:
            self.object_by_key.pop(key, None)

    def delete_prefix(self, prefix):
        with self.lock:
            key_list = [key for key in self.object_by_key if key.startswith(prefix)]
            for key in key_list:
                del self.object_by_key[key]
            return len(key_list)

    def url_get(self, key, expire_sec=3600, file_name=None, content_type=None):
        """{url_base}/{key}, and a mark that differs every time, as a signed address of s3 does (a
        page reads bytes uploaded again under the same key, never what its browser kept)."""
        self.url_seq = getattr(self, "url_seq", 0) + 1
        return f"{self.url_base}/{key}?v={self.url_seq}"
