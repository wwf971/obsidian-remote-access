# the two things of the cloud the provider works with, as ONE interface each: the table
# and the bucket. the logic is written against these, so it runs the same on aws
# (note_cloud_aws.py) and in memory (this file: the tests, a whole stack on one machine).
#
#   Table    get(pk, sk) -> row | None                     a consistent read
#            batch_get(key_list) -> { (pk, sk): row }
#            query(pk, sk_prefix=None, sk_gt=None, sk_lt=None, sk_between=None, index=None,
#                  limit=None, cursor=None, is_reverse=False) -> (row_list, cursor)
#                one condition on the sort key at most: its beginning, a bound that is left out
#                (sk_gt, sk_lt), or both bounds included (sk_between: (low, high)).
#                index: None (the table: consistent) | "gsi1" | "gsi2" | "gsi3"; then pk and the
#                condition are of the index, and a row carries its keys and the attributes of
#                note_protocol.GSI_INCLUDE_LIST alone. cursor: an opaque text; None when nothing follows
#            query_all(...) -> every row (all pages)
#            transact(action_list)                         all of them, or none: TableConflict
#                { op: "put", row, cond? }                 the row written whole
#                { op: "update", pk, sk, set?: { name: value }, remove?: [name], cond? }
#                { op: "delete", pk, sk, cond? }
#                { op: "check", pk, sk, cond }             nothing written: the condition alone
#                cond: a list, all must hold: ("absent",) | ("exists",) | ("eq", name, value)
#            put(row)  delete(pk, sk)  batch_put(row_list)  batch_delete(key_list)
#                writes outside a transaction: rows nothing else depends on at that moment
#            key_scan(limit=None, cursor=None) -> (key_list, cursor)     every key of the table
#   Bucket   put(key, data, content_type, content_encoding=None)     get(key) -> bytes | None
#            head(key) -> { size, contentType } | None      delete(key)      delete_prefix(prefix) -> count
#            url_get(key, expire_sec, content_type=None, file_name=None)  an address anyone reads the bytes at
#            url_put(key, expire_sec, size, content_type)   an address the bytes are PUT to: a body of
#                                                           exactly that size and that type
#
# rows are plain python values (text, int, float, bool, None, list, dict). a row has pk and sk.
# a transaction holds TRANSACT_ACTION_MAX actions at most and writes a row once, as dynamodb asks.
#
# standalone: the standard library and note_protocol.py.

import base64
import copy
import json
import threading

from note_protocol import GSI_INCLUDE_LIST, INDEX_LIST

TRANSACT_ACTION_MAX = 100
ROW_SIZE_MAX = 400 * 1024
KEY_NAME_LIST = ["pk", "sk"] + [f"{index}{part}" for index in INDEX_LIST for part in ("pk", "sk")]


class TableConflict(Exception):
    """a transaction was not applied. index_list: the actions whose condition did not
    hold (empty when the rows were only busy with another transaction)."""

    def __init__(self, index_list):
        super().__init__(f"transaction not applied, conditions refused: {index_list}")
        self.index_list = list(index_list)


def cursor_encode(value):
    return base64.urlsafe_b64encode(json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).decode("ascii")


def cursor_decode(cursor):
    try:
        return json.loads(base64.urlsafe_b64decode(str(cursor).encode("ascii")).decode("utf-8"))
    except (ValueError, TypeError):
        raise ValueError("this cursor is none of this list")


def index_project(row, index):
    """a row as an index answers it: its keys and the included attributes alone."""
    name_list = ["pk", "sk", f"{index}pk", f"{index}sk"] + list(GSI_INCLUDE_LIST)
    return {key: copy.deepcopy(row[key]) for key in name_list if key in row}


def cond_holds(row, cond_list):
    for cond in cond_list or []:
        kind = cond[0]
        if kind == "absent":
            if row is not None:
                return False
        elif kind == "exists":
            if row is None:
                return False
        elif kind == "eq":
            if row is None or row.get(cond[1]) != cond[2]:
                return False
        else:
            raise ValueError(f"no such condition: {kind}")
    return True


def sk_condition_check(sk_prefix, sk_gt, sk_lt, sk_between):
    given = [one for one in (sk_prefix, sk_gt, sk_lt, sk_between) if one is not None]
    if len(given) > 1:
        raise ValueError("a query takes one condition on the sort key")
    if any(one == "" for one in (sk_prefix, sk_gt, sk_lt)) or (sk_between is not None and "" in sk_between):
        # dynamodb refuses an empty text in a key condition
        raise ValueError("a condition on the sort key holds no empty text")


class TableMemory:
    def __init__(self):
        self.row_by_key = {}
        self.lock = threading.RLock()
        # a test may set it: called with the actions of a transaction before they are checked
        # (another writer that comes first)
        self.before_transact = None
        self.transact_count = 0
        self.action_count_max = 0

    # ------------------------------------------------------------- reads

    def get(self, pk, sk):
        with self.lock:
            row = self.row_by_key.get((pk, sk))
            return copy.deepcopy(row) if row is not None else None

    def batch_get(self, key_list):
        with self.lock:
            return {tuple(key): copy.deepcopy(self.row_by_key[tuple(key)]) for key in key_list if tuple(key) in self.row_by_key}

    def query(self, pk, sk_prefix=None, sk_gt=None, sk_lt=None, sk_between=None, index=None, limit=None, cursor=None, is_reverse=False):
        sk_condition_check(sk_prefix, sk_gt, sk_lt, sk_between)
        key_pk, key_sk = (f"{index}pk", f"{index}sk") if index else ("pk", "sk")
        with self.lock:
            found = []
            for row in self.row_by_key.values():
                if row.get(key_pk) != pk:
                    continue
                sk = row.get(key_sk)
                if not isinstance(sk, str):
                    continue
                if sk_prefix is not None and not sk.startswith(sk_prefix):
                    continue
                if sk_gt is not None and not sk > sk_gt:
                    continue
                if sk_lt is not None and not sk < sk_lt:
                    continue
                if sk_between is not None and not (sk_between[0] <= sk <= sk_between[1]):
                    continue
                found.append(row)
            # an index holds rows of one sort key in the order of their own keys
            found.sort(key=lambda row: (row[key_sk], row["pk"], row["sk"]), reverse=bool(is_reverse))
            if cursor:
                last = tuple(cursor_decode(cursor))
                found = [row for row in found if ((row[key_sk], row["pk"], row["sk"]) < last if is_reverse else (row[key_sk], row["pk"], row["sk"]) > last)]
            cursor_next = None
            if limit is not None and len(found) > int(limit):
                found = found[:int(limit)]
                cursor_next = cursor_encode([found[-1][key_sk], found[-1]["pk"], found[-1]["sk"]])
            return [index_project(row, index) if index else copy.deepcopy(row) for row in found], cursor_next

    def query_all(self, pk, sk_prefix=None, sk_gt=None, sk_lt=None, sk_between=None, index=None, is_reverse=False):
        return self.query(pk, sk_prefix, sk_gt, sk_lt, sk_between, index, None, None, is_reverse)[0]

    def key_scan(self, limit=None, cursor=None):
        with self.lock:
            key_list = sorted(self.row_by_key)
        if cursor:
            last = tuple(cursor_decode(cursor))
            key_list = [key for key in key_list if key > last]
        if limit is not None and len(key_list) > int(limit):
            key_list = key_list[:int(limit)]
            return key_list, cursor_encode(list(key_list[-1]))
        return key_list, None

    # ------------------------------------------------------------ writes

    def _row_check(self, row):
        for name in KEY_NAME_LIST:
            if name in row and (not isinstance(row[name], str) or row[name] == ""):
                raise ValueError(f"the key attribute {name} of a row is a text, not empty: {row.get('pk')} {row.get('sk')}")
        if "pk" not in row or "sk" not in row:
            raise ValueError("a row has pk and sk")
        if len(json.dumps(row, ensure_ascii=False, default=str).encode("utf-8")) > ROW_SIZE_MAX:
            raise ValueError(f"a row holds {ROW_SIZE_MAX} bytes at most: {row['pk']} {row['sk']}")

    def put(self, row):
        self._row_check(row)
        with self.lock:
            self.row_by_key[(row["pk"], row["sk"])] = copy.deepcopy(row)

    def delete(self, pk, sk):
        with self.lock:
            self.row_by_key.pop((pk, sk), None)

    def batch_put(self, row_list):
        for row in row_list:
            self.put(row)

    def batch_delete(self, key_list):
        with self.lock:
            for key in key_list:
                self.row_by_key.pop(tuple(key), None)

    def transact(self, action_list):
        if self.before_transact is not None:
            hook, self.before_transact = self.before_transact, None
            hook(action_list)
        if len(action_list) > TRANSACT_ACTION_MAX:
            raise ValueError(f"a transaction holds {TRANSACT_ACTION_MAX} actions at most: {len(action_list)}")
        key_list = [(action["row"]["pk"], action["row"]["sk"]) if action["op"] == "put" else (action["pk"], action["sk"]) for action in action_list]
        if len(set(key_list)) != len(key_list):
            raise ValueError(f"a transaction writes a row once: {sorted(key for key in set(key_list) if key_list.count(key) > 1)}")
        for action in action_list:
            if action["op"] == "put":
                self._row_check(action["row"])
        with self.lock:
            refused_list = [index for index, (action, key) in enumerate(zip(action_list, key_list)) if not cond_holds(self.row_by_key.get(key), action.get("cond"))]
            if refused_list:
                raise TableConflict(refused_list)
            for action, key in zip(action_list, key_list):
                op = action["op"]
                if op == "put":
                    self.row_by_key[key] = copy.deepcopy(action["row"])
                elif op == "delete":
                    self.row_by_key.pop(key, None)
                elif op == "update":
                    row = self.row_by_key.setdefault(key, {"pk": key[0], "sk": key[1]})
                    row.update(copy.deepcopy(action.get("set") or {}))
                    for name in action.get("remove") or []:
                        row.pop(name, None)
                    self._row_check(row)
                elif op != "check":
                    raise ValueError(f"no such action: {op}")
            self.transact_count += 1
            self.action_count_max = max(self.action_count_max, len(action_list))


class BucketMemory:
    """a bucket in memory. url_base: where local_serve.py answers its objects ('' in a
    test: an address is then only a name). name: its name in such an address."""

    def __init__(self, url_base="", name="content"):
        self.object_by_key = {}
        self.put_by_key = {}
        self.lock = threading.Lock()
        self.url_base = str(url_base or "").rstrip("/")
        self.name = name

    def put(self, key, data, content_type="application/octet-stream", content_encoding=None):
        with self.lock:
            self.object_by_key[key] = {"data": bytes(data), "contentType": content_type, "contentEncoding": content_encoding}

    def get(self, key):
        with self.lock:
            found = self.object_by_key.get(key)
            return found["data"] if found else None

    def object_get(self, key):
        with self.lock:
            found = self.object_by_key.get(key)
            return dict(found) if found else None

    def head(self, key):
        with self.lock:
            found = self.object_by_key.get(key)
            return {"size": len(found["data"]), "contentType": found.get("contentType") or ""} if found else None

    def delete(self, key):
        with self.lock:
            self.object_by_key.pop(key, None)
            self.put_by_key.pop(key, None)

    def delete_prefix(self, prefix):
        with self.lock:
            key_list = [key for key in self.object_by_key if key.startswith(prefix)]
            for key in key_list:
                del self.object_by_key[key]
            return len(key_list)

    def key_list(self, prefix=""):
        with self.lock:
            return sorted(key for key in self.object_by_key if key.startswith(prefix))

    def url_object(self, key):
        return f"{self.url_base}/{self.name}/{key}" if self.url_base else f"memory://{self.name}/{key}"

    def url_get(self, key, expire_sec=3600, content_type=None, file_name=None):
        return self.url_object(key)

    def url_put(self, key, expire_sec, size, content_type):
        with self.lock:
            self.put_by_key[key] = {"size": int(size), "contentType": content_type}
        return self.url_object(key)

    def put_signed(self, key, data, content_type):
        """a PUT to the address url_put answered -> http status: 403 for a body of another
        size or type than the address was made for, as s3 does."""
        signed = self.put_by_key.get(key)
        if signed is None or signed["size"] != len(data) or signed["contentType"] != content_type:
            return 403
        self.put(key, data, content_type)
        return 200
