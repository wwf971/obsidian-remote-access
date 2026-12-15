# the whoosh index of a vault, char by char: any part of a path or of a note's text is
# found, "a/b" finds "aa/bb", in any script. design: ../doc/obsidian-remote-agent.md#the-index
#
# HOW A PART IN THE MIDDLE IS FOUND
#   every text is indexed as its n-grams of 1 and 2 characters (whoosh NGRAM, on the key of
#   the text: NFC, lowercase). a word of a query is the AND of its 2-grams (itself when it is
#   one character): that names the CANDIDATES, every text holding those pairs somewhere. the
#   caller then looks for the word itself in each candidate (agent_search.py), so an answer
#   is exact at any length. 1..2 and not 1..3: measured on real notes the index is 4 times
#   smaller and built 2.5 times faster, and what is answered is the same after the check.
#
# TWO KINDS of index per vault, each in shards (a file belongs to the shard its id hashes to):
#   data/state/index/{vaultId}/path-{k}/      a doc a file or folder: its path
#   data/state/index/{vaultId}/content-{k}/   a doc a note: the part of its text the vault indexes
#   shards exist for the first scan: whoosh is pure python, one writer fills one index, so a
#   large batch is written by one python process per shard at the same time (this file run as
#   a program: `agent_index.py shard-write`, the batch on its standard input). a small batch
#   is written in this process.
#
# START READING HERE: VaultIndex.
#   update(kind, doc_list, delete_list)   docs [(file_id, text)] written (replacing those of their ids), ids removed
#   candidate_list(kind, word_list)       -> file ids that may hold every word, or None when they
#                                            are too many to be worth reading from the index
#   count(kind), clear(kind), remove()

import json
import os
import pickle
import shutil
import subprocess
import sys
import threading
import zlib
from pathlib import Path

KIND_PATH = "path"
KIND_CONTENT = "content"
KIND_LIST = [KIND_PATH, KIND_CONTENT]
FIELD_ID = "fileId"
FIELD_KEY = "key"
NGRAM_MIN = 1
NGRAM_MAX = 2
SHARD_COUNT_MAX = 4
# a batch of at least this many docs is written by a process per shard
BULK_DOC_MIN = {KIND_PATH: 3000, KIND_CONTENT: 200}
WRITER_LIMIT_MB = 128
# more candidates than this: the index answers "most of the vault", reading them from it costs more than looking
CANDIDATE_MAX = 6000
PATH_SELF = Path(__file__).resolve()


def schema_make():
    from whoosh.fields import ID, NGRAM, Schema

    return Schema(**{FIELD_ID: ID(stored=True, unique=True), FIELD_KEY: NGRAM(minsize=NGRAM_MIN, maxsize=NGRAM_MAX, phrase=False)})


def gram_list(word):
    """the n-grams whose AND names the candidates of a word (already a key: NFC, lowercase)."""
    if len(word) <= NGRAM_MAX:
        return [word]
    return sorted({word[index:index + NGRAM_MAX] for index in range(len(word) - NGRAM_MAX + 1)})


def shard_write(dir_shard, doc_list, delete_list):
    """one shard written: ids removed, docs written in the place of those of their ids."""
    from whoosh import index

    dir_shard = str(dir_shard)
    os.makedirs(dir_shard, exist_ok=True)
    is_new = not index.exists_in(dir_shard)
    ix = index.create_in(dir_shard, schema_make()) if is_new else index.open_dir(dir_shard)
    is_empty = is_new or ix.doc_count_all() == 0
    writer = ix.writer(limitmb=WRITER_LIMIT_MB)
    try:
        for file_id in delete_list:
            writer.delete_by_term(FIELD_ID, file_id)
        for file_id, text in doc_list:
            if not is_empty:
                writer.delete_by_term(FIELD_ID, file_id)
            writer.add_document(**{FIELD_ID: file_id, FIELD_KEY: text})
        writer.commit()
    except BaseException:
        writer.cancel()
        raise
    finally:
        ix.close()


class VaultIndex:
    def __init__(self, dir_index, shard_count=None):
        self.dir = Path(dir_index)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        path_meta = self.dir / "index.json"
        if path_meta.is_file():
            self.shard_count = int(json.loads(path_meta.read_text())["shardCount"])
        else:
            # how many shards an index has is fixed when it is made: a file is found in the shard its id hashes to
            self.shard_count = int(shard_count or max(1, min(SHARD_COUNT_MAX, os.cpu_count() or 1)))
            path_meta.write_text(json.dumps({"shardCount": self.shard_count, "ngram": [NGRAM_MIN, NGRAM_MAX]}))

    def shard_of(self, file_id):
        return zlib.crc32(file_id.encode("utf-8")) % self.shard_count

    def shard_dir(self, kind, shard):
        return self.dir / f"{kind}-{shard}"

    # ----------------------------------------------------------------- write

    def update(self, kind, doc_list, delete_list=()):
        """docs [(file_id, text of the key)] written, ids removed. one writer at a time per vault."""
        if not doc_list and not delete_list:
            return
        doc_by_shard = {shard: [] for shard in range(self.shard_count)}
        delete_by_shard = {shard: [] for shard in range(self.shard_count)}
        for file_id, text in doc_list:
            doc_by_shard[self.shard_of(file_id)].append((file_id, text))
        for file_id in delete_list:
            delete_by_shard[self.shard_of(file_id)].append(file_id)
        shard_list = [shard for shard in range(self.shard_count) if doc_by_shard[shard] or delete_by_shard[shard]]
        with self.lock:
            if len(doc_list) >= BULK_DOC_MIN[kind] and len(shard_list) > 1:
                self.update_by_process(kind, shard_list, doc_by_shard, delete_by_shard)
            else:
                for shard in shard_list:
                    shard_write(self.shard_dir(kind, shard), doc_by_shard[shard], delete_by_shard[shard])

    def update_by_process(self, kind, shard_list, doc_by_shard, delete_by_shard):
        """a process per shard, all at once; a shard whose process failed is written here."""
        process_list = []
        for shard in shard_list:
            batch = pickle.dumps({"dir": str(self.shard_dir(kind, shard)), "docList": doc_by_shard[shard], "deleteList": delete_by_shard[shard]})
            try:
                process = subprocess.Popen([sys.executable, str(PATH_SELF), "shard-write"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            except OSError:
                process = None
            process_list.append((shard, process, batch))
        thread_list = []
        result_by_shard = {}

        def feed(shard, process, batch):
            _out, error = process.communicate(batch)
            result_by_shard[shard] = (process.returncode, error.decode("utf-8", errors="replace")[-400:])

        for shard, process, batch in process_list:
            if process is not None:
                thread = threading.Thread(target=feed, args=(shard, process, batch), daemon=True)
                thread.start()
                thread_list.append(thread)
        for thread in thread_list:
            thread.join()
        for shard, process, _batch in process_list:
            if process is None or result_by_shard.get(shard, (1, ""))[0] != 0:
                shard_write(self.shard_dir(kind, shard), doc_by_shard[shard], delete_by_shard[shard])

    def clear(self, kind):
        with self.lock:
            for shard in range(self.shard_count):
                shutil.rmtree(self.shard_dir(kind, shard), ignore_errors=True)

    def remove(self):
        with self.lock:
            shutil.rmtree(self.dir, ignore_errors=True)

    # ------------------------------------------------------------------ read

    def shard_open(self, kind, shard):
        from whoosh import index

        dir_shard = str(self.shard_dir(kind, shard))
        return index.open_dir(dir_shard) if os.path.isdir(dir_shard) and index.exists_in(dir_shard) else None

    def count(self, kind):
        total = 0
        for shard in range(self.shard_count):
            ix = self.shard_open(kind, shard)
            if ix is not None:
                total += ix.doc_count()
                ix.close()
        return total

    def candidate_list(self, kind, word_list):
        """the ids of the docs holding every n-gram of every word; None when there are more than CANDIDATE_MAX."""
        from whoosh.query import And, Term

        term_list = sorted({gram for word in word_list for gram in gram_list(word)})
        if not term_list:
            return []
        query = And([Term(FIELD_KEY, gram) for gram in term_list])
        found = []
        for shard in range(self.shard_count):
            ix = self.shard_open(kind, shard)
            if ix is None:
                continue
            try:
                with ix.searcher() as searcher:
                    # no doc holds more than the rarest of the grams: what the shard answers at most
                    if min(searcher.doc_frequency(FIELD_KEY, gram) for gram in term_list) * self.shard_count > CANDIDATE_MAX:
                        return None
                    for docnum in query.docs(searcher):
                        found.append(searcher.stored_fields(docnum)[FIELD_ID])
                        if len(found) > CANDIDATE_MAX:
                            return None
            finally:
                ix.close()
        return found


def main():
    """`agent_index.py shard-write`: one batch of one shard, read from the standard input."""
    if len(sys.argv) < 2 or sys.argv[1] != "shard-write":
        print("usage: agent_index.py shard-write   (a pickled { dir, docList, deleteList } on the standard input)", file=sys.stderr)
        return 2
    batch = pickle.loads(sys.stdin.buffer.read())
    shard_write(batch["dir"], batch["docList"], batch["deleteList"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
