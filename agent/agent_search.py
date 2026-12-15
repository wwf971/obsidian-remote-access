# a search of a vault answered: the whoosh index names the candidates (agent_index.py), and
# every candidate is looked at here, so what is answered holds the words exactly.
#
# START READING HERE: vault_search(store, index, vault_id, query, mode, limit)
#
#   the query         split at spaces into words; every word must be found; case and unicode form
#                     do not matter ("a/b" finds "AA/Bb")
#   mode path         a word is found anywhere in the path of a file or a folder.
#                     ranked: every word in the name -> a word in the name -> only in the folders;
#                     then the shorter path
#   kind              of a search by path: dir (folders alone) | file (files alone) | None (both)
#   mode content      a word is found anywhere in the indexed part of a note's text. the notes
#                     changed last come first; each hit says up to LINE_MAX lines holding a word
#   -> { hitList: [{ file, markList, lineList? }], isMore }
#        markList: [from, to) ranges of the path that are words of the query

import threading

from agent_index import KIND_CONTENT, KIND_PATH
from agent_store import file_public_of
from remote_protocol import KIND_DIR, KIND_NOTE, SEARCH_CONTENT, text_key

LIMIT_DEFAULT = 50
LIMIT_MAX = 200
LINE_MAX = 3
LINE_TEXT_MAX = 240
TEXT_BATCH = 200
QUERY_LENGTH_MAX = 200


def word_list_of(query):
    return [word for word in text_key(str(query or "")[:QUERY_LENGTH_MAX]).split() if word]


def range_list_find(key, word_list):
    """where the words stand in a key: [from, to) ranges, merged, in order."""
    found = []
    for word in word_list:
        start = key.find(word)
        while start >= 0:
            found.append([start, start + len(word)])
            start = key.find(word, start + len(word))
    found.sort()
    merged = []
    for one in found:
        if merged and one[0] <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], one[1])
        else:
            merged.append(one)
    return merged


class PathCache:
    """the paths of a vault in memory, read again when its cache changed: what a path search
    checks its candidates in, without a query of the cache per search."""

    def __init__(self, store):
        self.store = store
        self.lock = threading.Lock()
        self.held_by_vault = {}

    def get(self, vault_id):
        """-> { file_id: (path key, row) } of the files that are there."""
        with self.lock:
            version = self.store.version_get(vault_id)
            held = self.held_by_vault.get(vault_id)
            if held is None or held[0] != version:
                held = (version, {row["file_id"]: (text_key(row["path"]), row) for row in self.store.file_list(vault_id) if not row["is_gone"]})
                self.held_by_vault[vault_id] = held
            return held[1]

    def drop(self, vault_id):
        with self.lock:
            self.held_by_vault.pop(vault_id, None)


def path_search(path_cache, index, vault_id, word_list, limit, kind=None):
    entry_by_id = path_cache.get(vault_id)
    candidate_list = index.candidate_list(KIND_PATH, word_list)
    # too many candidates to read from the index (a query of one common character): every path is looked at
    entry_list = entry_by_id.values() if candidate_list is None else [entry_by_id[file_id] for file_id in candidate_list if file_id in entry_by_id]
    hit_list = []
    for key, row in entry_list:
        if kind is not None and (row["kind"] == KIND_DIR) != (kind == KIND_DIR):
            continue
        if not all(word in key for word in word_list):
            continue
        name_key = key.rsplit("/", 1)[-1]
        count_in_name = sum(1 for word in word_list if word in name_key)
        rank = 0 if count_in_name == len(word_list) else (1 if count_in_name else 2)
        hit_list.append((rank, len(key), key, row))
    hit_list.sort(key=lambda hit: hit[:3])
    return [
        {"file": file_public_of(row), "markList": range_list_find(key, word_list) if len(key) == len(row["path"]) else []}
        for _rank, _length, key, row in hit_list[:limit]
    ], len(hit_list) > limit


def line_list_find(text, word_list):
    """up to LINE_MAX lines of a text that hold a word: { line, text, markList }."""
    found = []
    for line_index, line in enumerate(text.split("\n")):
        key = line.lower()
        if not any(word in key for word in word_list):
            continue
        range_list = range_list_find(key, word_list) if len(key) == len(line) else []
        start = 0
        if range_list and range_list[0][0] > LINE_TEXT_MAX - 40:
            # a long line is cut so its first word is in sight
            start = max(0, range_list[0][0] - 40)
        shown = line[start:start + LINE_TEXT_MAX]
        found.append({
            "line": line_index + 1, "text": shown,
            "markList": [[max(0, one[0] - start), min(len(shown), one[1] - start)] for one in range_list if one[1] > start and one[0] < start + len(shown)],
        })
        if len(found) >= LINE_MAX:
            break
    return found


def content_search(store, path_cache, index, vault_id, word_list, limit):
    entry_by_id = path_cache.get(vault_id)
    candidate_list = index.candidate_list(KIND_CONTENT, word_list)
    if candidate_list is None:
        candidate_list = [file_id for file_id, (_key, row) in entry_by_id.items() if row["kind"] == KIND_NOTE and row["is_text_indexed"]]
    row_list = sorted((entry_by_id[file_id][1] for file_id in candidate_list if file_id in entry_by_id), key=lambda row: (-row["mtime_ms"], row["path"]))
    hit_list = []
    is_more = False
    for start in range(0, len(row_list), TEXT_BATCH):
        batch = row_list[start:start + TEXT_BATCH]
        text_by_id = store.text_get_list(vault_id, [row["file_id"] for row in batch])
        for row in batch:
            text = text_by_id.get(row["file_id"])
            if text is None:
                continue
            key = text.lower()
            if not all(word in key for word in word_list):
                continue
            if len(hit_list) >= limit:
                is_more = True
                break
            hit_list.append({"file": file_public_of(row), "markList": [], "lineList": line_list_find(text, word_list)})
        if is_more:
            break
    return hit_list, is_more


def vault_search(store, path_cache, index, vault_id, query, mode, limit, kind=None):
    word_list = word_list_of(query)
    limit = max(1, min(int(limit or LIMIT_DEFAULT), LIMIT_MAX))
    if not word_list:
        return {"hitList": [], "isMore": False}
    if mode == SEARCH_CONTENT:
        hit_list, is_more = content_search(store, path_cache, index, vault_id, word_list, limit)
    else:
        hit_list, is_more = path_search(path_cache, index, vault_id, word_list, limit, kind)
    return {"hitList": hit_list, "isMore": is_more}
