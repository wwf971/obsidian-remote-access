# the local agent of obsidian-remote, alone: a home in a temporary folder, a real Agent on a
# table, a queue and a bucket in memory. no AWS, no network. design: ../doc/obsidian-remote-agent.md#tests
#
#   .venv/bin/python local/agent/test.py                 every item but those that need docker
#   .venv/bin/python local/agent/test.py ITEM...         some: parse scan rescan search stage refresh cache link-edit move write adopt task api place clean
#   .venv/bin/python local/agent/test.py container       the image built, the items above run in it (python 3.12, linux),
#                                                  and agent-clean.sh run on a real mount (needs docker)
#   .venv/bin/python local/agent/test.py speed [N]       a vault of N files (30000) scanned, scanned again, searched:
#                                                  how long each stage takes (not a check)
#
# the python must have whoosh (Whoosh-Reloaded): the .venv of the project has it.

import gzip
import json
import os
import random
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path

DIR_SELF = Path(__file__).resolve().parent
DIR_PROJECT = DIR_SELF.parent
for folder in (DIR_SELF, DIR_PROJECT / "protocol"):
    sys.path.insert(0, str(folder))

import remote_protocol as protocol  # noqa: E402
from remote_cloud import BucketMemory, QueueMemory, TableMemory  # noqa: E402

AGENT_ID = "agenttest0001"
SECRET = "s" * 40
VAULT_ID = "vaulttest0001"
PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000" "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082")
CHECK_COUNT = [0]


class TestFail(Exception):
    pass


def step(text):
    print(f"\n== {text}")


def check(is_ok, text):
    if not is_ok:
        print(f"  [FAIL] {text}")
        raise TestFail(text)
    CHECK_COUNT[0] += 1
    print(f"  [pass] {text}")


# ------------------------------------------------------------------ a home

def nfd(text):
    return unicodedata.normalize("NFD", text)


def vault_write(dir_vault):
    """a sample vault: folders, notes in English, Chinese and Japanese (a name written decomposed,
    as a mac writes it), links of every kind, a picture, what a scan leaves out."""
    file_by_path = {
        "Welcome.md": (
            "# Welcome\n\n"
            "Start with [[Reading list]] and [[Projects/Home server|the home server]].\n"
            "Notes in Chinese: [[研究/机器学习笔记#概要]]. In Japanese: [[がくしゅう]].\n"
            "![[diagram.png]]\n"
            "A markdown link: [the book](Books/The%20Pragmatic%20Programmer.md), and the web: [Obsidian](https://obsidian.md).\n"
            "Not there yet: [[Ideas for 2027]]. Case does not matter: [[reading LIST]].\n"
            "Inline code is no link: `[[Not a link]]`.\n"
            "```\n[[Inside code]]\n```\n"
            "Same name twice: [[Same]].\n"
        ),
        "Reading list.md": "# Reading list\n\n- [[Books/The Pragmatic Programmer]]\n- back to [[Welcome]]\n",
        "Books/The Pragmatic Programmer.md": "# The Pragmatic Programmer\n\nSee [[Welcome#Start]].\n",
        "Projects/Home server.md": "# Home server\n\n[[./Plan]] and [back](../Welcome.md).\n",
        "Projects/Plan.md": "# Plan\n\nNothing yet.\n",
        "研究/机器学习笔记.md": "# 机器学习笔记\n\n## 概要\n\n监督学习与无监督学习。\n",
        "研究/深度学习/反向传播.md": "# 反向传播\n\n见 [[机器学习笔记]]。\n",
        nfd("日本語/がくしゅう.md"): "# がくしゅう\n\n[[Welcome]] に戻る。\n",
        "a/Same.md": "# Same (a)\n",
        "b/c/Same.md": "# Same (b/c)\n",
        "b/c/Near.md": "The one beside me: [[Same]].\n",
        "A long note.md": "# A long note\n\n" + "".join(
            f"line {index}: filler words about [[Welcome]]\n" if index % 20 == 0 else (f"line {index}: needle-042 is here\n" if index == 42 else f"line {index}: nothing much here\n")
            for index in range(1, 200)
        ),
        ".obsidian/app.json": "{}",
        ".trash/Old.md": "[[Welcome]]\n",
    }
    for rel, text in file_by_path.items():
        path = dir_vault / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    (dir_vault / "attachments").mkdir(parents=True, exist_ok=True)
    (dir_vault / "attachments" / "diagram.png").write_bytes(PNG)
    return dir_vault


def home_make(name):
    return Path(tempfile.mkdtemp(prefix=f"obsidian-agent-{name}-"))


class TableCounting(TableMemory):
    """a table that counts the rows written to it."""

    def __init__(self):
        super().__init__()
        self.count_put = 0
        self.count_delete = 0

    def put(self, row):
        if row.get("sk") != protocol.SK_STATE:
            self.count_put += 1
        super().put(row)

    def batch_put(self, row_list):
        self.count_put += len(row_list)
        for row in row_list:
            TableMemory.put(self, row)

    def batch_delete(self, key_list):
        self.count_delete += len(key_list)
        super().batch_delete(key_list)


class Home:
    """a table, a queue, a bucket, and an agent on them."""

    def __init__(self, name, table=None, bucket=None):
        from agent_loop import agent_memory_start

        self.dir = home_make(name)
        self.table = table if table is not None else TableCounting()
        self.queue = QueueMemory()
        self.bucket = bucket if bucket is not None else BucketMemory()
        self.agent = agent_memory_start(self.dir / "agent-data", AGENT_ID, SECRET, self.table, self.queue, self.bucket, label=f"the agent of test {name}")
        self.dir_vault = self.dir / "vault"

    def op(self, op, params=None):
        return self.agent.op_run(op, params or {})

    def data(self, op, params=None):
        answer = self.op(op, params)
        if answer["code"] != 0:
            raise TestFail(f"{op} answered {answer['code']}: {answer.get('message')}")
        return answer["data"]

    def bind(self, setting=None):
        spec = {"vaultId": VAULT_ID, "name": "Sample", "mode": protocol.MODE_AWS, "access": {"kind": "mount", "path": str(self.dir_vault)}, "setting": dict(protocol.setting_default_get(), **(setting or {}))}
        return self.data(protocol.OP_VAULT_BIND, {"vault": spec})

    def scan(self, is_full=False):
        """a scan asked and waited for -> the state row of the vault."""
        vault = self.agent.vault_get(VAULT_ID)
        time_end = time.time() + 120
        while vault.is_scanning:
            vault.thread.join(1)
            if time.time() > time_end:
                raise TestFail("a scan did not end in 120 s")
        self.data(protocol.OP_VAULT_SCAN, {"vaultId": VAULT_ID, "isFull": is_full})
        while vault.is_scanning:
            vault.thread.join(1)
            if time.time() > time_end:
                raise TestFail("a scan did not end in 120 s")
        state = self.table.get(protocol.pk_vault(VAULT_ID), protocol.SK_STATE)
        if state["scan"]["state"] != protocol.SCAN_IDLE:
            raise TestFail(f"the scan ended {state['scan']['state']}: {state['scan']['message']}")
        return state

    def file(self, path):
        found = self.table.query(protocol.gsi_path_pk(VAULT_ID), protocol.path_key(path), index=protocol.INDEX_PATH)[0]
        found = [row for row in found if row["gsi1sk"] == protocol.path_key(path)]
        return self.table.get(protocol.pk_vault(VAULT_ID), protocol.sk_file(found[0]["fileId"])) if found else None

    def link_list(self, path):
        row = self.file(path)
        return self.table.query_all(protocol.pk_vault(VAULT_ID), protocol.sk_link_prefix(row["fileId"]))

    def backlink_list(self, path):
        return self.table.query_all(protocol.gsi_backlink_pk(VAULT_ID, self.file(path)["fileId"]), index=protocol.INDEX_PATH)

    def close(self):
        self.agent.stop()
        shutil.rmtree(self.dir, ignore_errors=True)


# ---------------------------------------------------------------------- items

def item_parse():
    from agent_parse import LinkResolver, note_parse

    step("a note parsed: links in the order of its text, what is no link left out")
    link_list = note_parse(
        "# T\n[[a]] ![[b.png|200]] [x](c%20d.md \"title\") ![i](<e f.png>) [w](https://x.org) [[#h]] [[g\\|alias]]\n"
        "`[[code]]` text\n```js\n[[fenced]]\n```\n~~~\n[[tilde]]\n~~~\n[[h#heading|shown]]\n"
    )
    check([(one["raw"], one["linkKind"], one["line"]) for one in link_list] == [
        ("a", "wiki", 2), ("b.png", "embed", 2), ("c d.md", "md", 2), ("e f.png", "mdImage", 2), ("g", "wiki", 2), ("h#heading", "wiki", 10),
    ], "wiki links, embeds, markdown links and images; never the web, a heading of the note itself, or code")
    check(link_list[0]["context"].startswith("[[a]]") and link_list[-1]["alias"] == "shown" and link_list[1]["alias"] == "200", "each link says its line, its alias")

    step("the target of a link found as Obsidian finds it")
    resolver = LinkResolver([
        ("w", "Welcome.md", "note"), ("p", "Projects/Plan.md", "note"), ("h", "Projects/Home.md", "note"), ("s1", "a/Same.md", "note"),
        ("s2", "b/c/Same.md", "note"), ("img", "attachments/diagram.png", "file"), ("dir", "Projects", "dir"), ("jp", "日本語/がくしゅう.md", "note"),
    ])
    check(resolver.resolve("x.md", "Welcome") == "w" and resolver.resolve("x.md", "welcome#Start") == "w", "by name, whatever its case, without its heading")
    check(resolver.resolve("Projects/Home.md", "./Plan") == "p" and resolver.resolve("Projects/Home.md", "../Welcome.md") == "w", "relative to the folder of the note")
    check(resolver.resolve("x.md", "Projects/Plan") == "p" and resolver.resolve("x.md", "/Projects/Plan.md") == "p" and resolver.resolve("x.md", "/Plan") == "", "a path from the root; a path starting with / from the root alone")
    check(resolver.resolve("b/c/Near.md", "Same") == "s2" and resolver.resolve("Welcome.md", "Same") == "s1", "two of one name: the one in the note's own folder, else the shortest path")
    check(resolver.resolve("x.md", "diagram.png") == "img" and resolver.resolve("x.md", "Projects") == "" and resolver.resolve("x.md", "Nothing") == "", "a picture by its name; never a folder; nothing for what is not there")
    check(resolver.resolve("x.md", nfd("がくしゅう")) == "jp", "a name written decomposed finds the note")
    check(resolver.resolve("Projects/Home.md", "./Welcome") == "", "a target with ./ names a place: found there or not at all")


def item_scan():
    step("a vault bound and scanned: the rows of the table")
    home = Home("scan")
    try:
        vault_write(home.dir_vault)
        listed = home.data(protocol.OP_DIR_LIST, {"access": {"kind": "mount", "path": str(home.dir)}, "path": "vault"})
        check(listed["hasObsidian"] is True and {"name": "Welcome.md", "isDir": False} in listed["entryList"] and not any(one["name"].startswith(".") for one in listed["entryList"]), "dirList: a folder of the machine, it holds a vault of Obsidian, what starts with a dot unshown")
        home.bind()
        state = home.scan()
        count = state["count"]
        check(count["file"] == 13 and count["note"] == 12 and count["dir"] == 9 and count["linkUnresolved"] == 1, f"files (notes among them), notes, folders, links not found: {count}")
        check(set(state["scan"]["stageMs"]) == {"walk", "parse", "push", "index"} and state["timeScanLastMs"] > 0, f"the state row says how long each stage took: {state['scan']['stageMs']}")
        file_row_list = home.table.query_all(protocol.pk_vault(VAULT_ID), protocol.SK_FILE_PREFIX)
        path_set = {row["path"] for row in file_row_list}
        check(not any(path.startswith(".obsidian") or path.startswith(".trash") for path in path_set), "what a scan leaves out is not in the table")
        check("日本語/がくしゅう.md" in path_set and nfd("日本語/がくしゅう.md") not in path_set, "a name the disk wrote decomposed is kept composed (NFC)")
        welcome = home.file("Welcome.md")
        check(welcome["kind"] == "note" and welcome["gsi1pk"] == protocol.gsi_path_pk(VAULT_ID) and welcome["gsi1sk"] == "welcome.md" and welcome["gsi2pk"] == protocol.gsi_child_pk(VAULT_ID, "") and welcome["gsi2sk"] == "1#welcome.md", "a file row: its keys of the two indexes")
        folder = home.file("研究")
        check(folder["kind"] == "dir" and folder["gsi2sk"] == "0#研究" and home.file("研究/机器学习笔记.md")["parentId"] == folder["fileId"], "a folder is a row; what it holds names it as parent")
        check(welcome["isKept"] is True and gzip.decompress(home.bucket.get(protocol.note_key(VAULT_ID, welcome["fileId"]))).decode("utf-8").startswith("# Welcome"), "the text of a note is kept in the bucket (gzip)")
        link_list = home.link_list("Welcome.md")
        by_raw = {row["raw"]: row for row in link_list}
        target = {raw: (home.table.get(protocol.pk_vault(VAULT_ID), protocol.sk_file(row["dst"])) or {}).get("path") if row["dst"] else "" for raw, row in by_raw.items()}
        check([row["seq"] for row in link_list] == list(range(len(link_list))) and len(link_list) == 9, f"the links of Welcome in the order of its text ({len(link_list)})")
        check(target["Reading list"] == "Reading list.md" and target["Projects/Home server"] == "Projects/Home server.md" and by_raw["Projects/Home server"]["alias"] == "the home server", "by name; by path with an alias")
        check(target["研究/机器学习笔记#概要"] == "研究/机器学习笔记.md" and target["がくしゅう"] == "日本語/がくしゅう.md" and target["reading LIST"] == "Reading list.md", "Chinese and Japanese names; another case")
        check(target["diagram.png"] == "attachments/diagram.png" and by_raw["diagram.png"]["linkKind"] == "embed" and target["Books/The Pragmatic Programmer.md"] == "Books/The Pragmatic Programmer.md", "an embed of a picture, a markdown link written with %20")
        check(by_raw["Ideas for 2027"]["dst"] == "" and "gsi1pk" not in by_raw["Ideas for 2027"] and "Not a link" not in by_raw and "Inside code" not in by_raw, "a link not found has no target and no backlink key; code holds no link")
        check(target["Same"] == "a/Same.md" and home.link_list("b/c/Near.md")[0]["dst"] == home.file("b/c/Same.md")["fileId"], "two notes of one name: as Obsidian chooses")
        back = {home.table.get(protocol.pk_vault(VAULT_ID), protocol.sk_file(row["src"]))["path"] for row in home.backlink_list("Welcome.md")}
        check(back == {"Reading list.md", "Books/The Pragmatic Programmer.md", "Projects/Home server.md", "日本語/がくしゅう.md", "A long note.md"}, f"the backlinks of Welcome, through the index of the table: {sorted(back)}")
        check(len(home.backlink_list("A long note.md")) == 0 and len([row for row in home.table.query_all(protocol.gsi_backlink_pk(VAULT_ID, welcome["fileId"]), index=protocol.INDEX_PATH) if row["src"] == home.file("A long note.md")["fileId"]]) == 9, "a note naming Welcome nine times is nine backlinks, each its own line")
        put_first = home.table.count_put
        state = home.scan()
        check(home.table.count_put == put_first and state["scan"]["rowTotal"] == 0, f"a scan of a vault that did not change writes no row ({home.table.count_put - put_first})")
    finally:
        home.close()


def item_rescan():
    step("a scan after changes writes what changed, and only that")
    home = Home("rescan")
    try:
        vault_write(home.dir_vault)
        home.bind()
        home.scan()
        plan_id = home.file("Projects/Plan.md")["fileId"]
        jp_id = home.file("日本語/がくしゅう.md")["fileId"]
        put_before, delete_before = home.table.count_put, home.table.count_delete
        time.sleep(0.02)
        (home.dir_vault / "Ideas for 2027.md").write_text("# Ideas for 2027\n\n[[Welcome]]\n", encoding="utf-8")
        (home.dir_vault / "Archive").mkdir()
        os.rename(home.dir_vault / "Projects" / "Plan.md", home.dir_vault / "Archive" / "Plan.md")
        os.remove(home.dir_vault / nfd("日本語/がくしゅう.md"))
        (home.dir_vault / "Reading list.md").write_text("# Reading list\n\n- [[Books/The Pragmatic Programmer]]\n", encoding="utf-8")
        state = home.scan()
        written, deleted = home.table.count_put - put_before, home.table.count_delete - delete_before
        check(written <= 20, f"rows written: the new note and folder, its link, the moved file, the changed note, the links whose target changed ({written})")
        check(home.file("Archive/Plan.md")["fileId"] == plan_id and home.file("Projects/Plan.md") is None, "a file moved keeps its id: links to it still hold")
        check(home.file("日本語/がくしゅう.md") is None and home.table.query_all(protocol.pk_vault(VAULT_ID), protocol.sk_link_prefix(jp_id)) == [] and home.bucket.get(protocol.note_key(VAULT_ID, jp_id)) is None, f"a note deleted: its row, its links, its text gone ({deleted} rows deleted)")
        by_raw = {row["raw"]: row for row in home.link_list("Welcome.md")}
        check(by_raw["Ideas for 2027"]["dst"] == home.file("Ideas for 2027.md")["fileId"] and by_raw["がくしゅう"]["dst"] == "", "a link whose target appeared is found; one whose target is gone is not")
        check(home.link_list("Projects/Home server.md")[0]["dst"] == "", "a relative link to a file moved away is not found any more")
        check(len(home.link_list("Reading list.md")) == 1 and state["count"]["note"] == 12, "a note with fewer links: the rows beyond are removed")
        check({home.table.get(protocol.pk_vault(VAULT_ID), protocol.sk_file(row["src"]))["path"] for row in home.backlink_list("Welcome.md")} >= {"Ideas for 2027.md"} and "Reading list.md" not in {home.table.get(protocol.pk_vault(VAULT_ID), protocol.sk_file(row["src"]))["path"] for row in home.backlink_list("Welcome.md")}, "backlinks follow")
        step("the content index turned off and on, the note texts no longer kept")
        home.bind({"contentIndex": {"isOn": False, "charMax": 20000}, "isNoteKept": False})
        state = home.scan()
        check(state["index"]["contentCount"] == 0 and state["index"]["isContentOn"] is False, "off: the texts leave the index")
        check(home.file("Welcome.md")["isKept"] is False and home.bucket.get(protocol.note_key(VAULT_ID, home.file("Welcome.md")["fileId"])) is None, "not kept: the texts leave the bucket")
        check(home.data(protocol.OP_FILE_SEARCH, {"vaultId": VAULT_ID, "query": "needle", "mode": "content"})["hitList"] == [], "and nothing is found in texts")
        home.bind({"contentIndex": {"isOn": True, "charMax": 30}})
        state = home.scan()
        check(state["index"]["contentCount"] == 12, "on again with 30 characters a note: every note indexed again")
        check(home.data(protocol.OP_FILE_SEARCH, {"vaultId": VAULT_ID, "query": "needle", "mode": "content"})["hitList"] == [] and home.data(protocol.OP_FILE_SEARCH, {"vaultId": VAULT_ID, "query": "long", "mode": "content"})["hitList"], "only the first characters of a note are found")
    finally:
        home.close()


def item_search():
    step("the whoosh index: a part anywhere in a path or a text")
    home = Home("search")
    try:
        vault_write(home.dir_vault)
        for index in range(120):
            (home.dir_vault / "bulk" / f"n{index:03d}.md").parent.mkdir(exist_ok=True)
            (home.dir_vault / "bulk" / f"n{index:03d}.md").write_text(f"bulk note {index}\n", encoding="utf-8")
        home.bind()
        home.scan()

        def path_list(query, mode="path", limit=None):
            return [hit["file"]["path"] for hit in home.data(protocol.OP_FILE_SEARCH, {"vaultId": VAULT_ID, "query": query, "mode": mode, "limit": limit})["hitList"]]

        found_list = path_list("ks/the pra")
        check(found_list == ["Books/The Pragmatic Programmer.md"], f"{found_list}: \"ks/the pra\" finds Books/The Pragmatic Programmer.md: across a slash, whatever the case")
        check(path_list("习/反") == ["研究/深度学习/反向传播.md"] and path_list(nfd("がくしゅ")) == ["日本語/がくしゅう.md"], "Chinese across a slash; Japanese typed decomposed")
        check(path_list("proj plan") == ["Projects/Plan.md"] and path_list("plan proj") == ["Projects/Plan.md"], "several words: every word, in any order")
        check(path_list("same")[:2] == ["a/Same.md", "b/c/Same.md"], "a hit in the name before one in the folders; the shorter path first")
        found = home.data(protocol.OP_FILE_SEARCH, {"vaultId": VAULT_ID, "query": "PRAG", "mode": "path"})["hitList"][0]
        check([found["file"]["path"][start:end] for start, end in found["markList"]] == ["Prag"], "markList says where the words stand in the path")
        found = home.data(protocol.OP_FILE_SEARCH, {"vaultId": VAULT_ID, "query": "n", "limit": 10})
        check(len(found["hitList"]) == 10 and found["isMore"] is True, "one letter: the first answers, and that there are more")
        check(path_list("zzz-nothing") == [], "nothing for what is nowhere")
        found = home.data(protocol.OP_FILE_SEARCH, {"vaultId": VAULT_ID, "query": "needle-042", "mode": "content"})["hitList"]
        check([hit["file"]["path"] for hit in found] == ["A long note.md"] and found[0]["lineList"][0]["line"] == 44 and "needle-042" in found[0]["lineList"][0]["text"], "a text inside a note, with its line")
        line = found[0]["lineList"][0]
        check([line["text"][start:end] for start, end in line["markList"]] == ["needle-042"], "and where it stands in the line")
        check(path_list("无监督", "content") == ["研究/机器学习笔记.md"] and path_list("監督", "content") == [], "Chinese inside a note, exactly (a Japanese form of the word is another word)")
    finally:
        home.close()


def item_stage():
    step("the bytes of files handed to the bucket for a page")
    home = Home("stage")
    try:
        vault_write(home.dir_vault)
        home.bind()
        home.scan()
        picture = home.file("attachments/diagram.png")
        folder = home.file("Books")
        found = home.data(protocol.OP_FILE_STAGE, {"vaultId": VAULT_ID, "fileIdList": [picture["fileId"], folder["fileId"], "nosuchfile"]})["stageByFileId"]
        staged = found[picture["fileId"]]
        check(staged["key"] == protocol.stage_key(VAULT_ID, picture["fileId"], picture["mtimeMs"], picture["size"]) and home.bucket.get(staged["key"]) == PNG and staged["contentType"] == "image/png", "a picture staged byte for byte, under the key of its state")
        check(found[folder["fileId"]]["code"] == -3 and found["nosuchfile"]["code"] == -3, "a folder or an unknown id: -3 each, the rest answered")
        check(staged["isCached"] is False, "read from the share the first time")
        again = home.data(protocol.OP_FILE_STAGE, {"vaultId": VAULT_ID, "fileIdList": [picture["fileId"]]})["stageByFileId"][picture["fileId"]]
        check(again["key"] == staged["key"] and again["isCached"] is True and home.bucket.get(again["key"]) == PNG, "asked again: the same key, its bytes from the asset cache of the agent")
        check(home.op(protocol.OP_FILE_STAGE, {"vaultId": VAULT_ID, "fileIdList": ["x"] * 51})["code"] == -1, "at most 50 files at once")
        # the picture changed on the share without its time or size changing: the cache still answers
        # the old bytes, until it is read again by force
        path_picture = home.dir_vault / "attachments" / "diagram.png"
        stat_before = path_picture.stat()
        changed = PNG[:-1] + b"\x00"
        path_picture.write_bytes(changed)
        os.utime(path_picture, ns=(stat_before.st_atime_ns, stat_before.st_mtime_ns))
        cached = home.data(protocol.OP_FILE_STAGE, {"vaultId": VAULT_ID, "fileIdList": [picture["fileId"]]})["stageByFileId"][picture["fileId"]]
        check(cached["isCached"] is True and home.bucket.get(cached["key"]) == PNG, "a change the share's time and size do not show: the cache answers what it holds")
        fresh = home.data(protocol.OP_FILE_STAGE, {"vaultId": VAULT_ID, "fileIdList": [picture["fileId"]], "isRefreshed": True})["stageByFileId"][picture["fileId"]]
        check(fresh["isCached"] is False and home.bucket.get(fresh["key"]) == changed, "read again by force (isRefreshed): the share's bytes, uploaded and kept")
        check(home.data(protocol.OP_FILE_STAGE, {"vaultId": VAULT_ID, "fileIdList": [picture["fileId"]]})["stageByFileId"][picture["fileId"]]["isCached"] is True, "and the cache holds them now")
        # a picture changed in time and size since the last scan: its key is of the new state, and its row follows
        path_picture.write_bytes(PNG + b"more")
        newer = home.data(protocol.OP_FILE_STAGE, {"vaultId": VAULT_ID, "fileIdList": [picture["fileId"]]})["stageByFileId"][picture["fileId"]]
        check(newer["isCached"] is False and newer["size"] == len(PNG) + 4 and home.file("attachments/diagram.png")["size"] == len(PNG) + 4, "changed since the scan: read from the share, its key of the new state, its row written")
        many = [home.file(f"Zettel/Zettel {index:02d}.md") for index in (1, 2, 3)] if home.file("Zettel/Zettel 01.md") else []
        if many:
            found = home.data(protocol.OP_FILE_STAGE, {"vaultId": VAULT_ID, "fileIdList": [one["fileId"] for one in many]})["stageByFileId"]
            check(all(found[one["fileId"]].get("key") for one in many), "several files of one ask, side by side")
    finally:
        home.close()


def item_refresh():
    step("one file looked at again, now")
    home = Home("refresh")
    try:
        vault_write(home.dir_vault)
        home.bind()
        home.scan()
        plan = home.file("Projects/Plan.md")
        check(home.data(protocol.OP_FILE_REFRESH, {"vaultId": VAULT_ID, "fileId": plan["fileId"]})["isChanged"] is False, "unchanged: nothing written")
        (home.dir_vault / "Projects" / "Plan.md").write_text("# Plan\n\nNow it names [[Welcome]] and [[Reading list]].\n", encoding="utf-8")
        found = home.data(protocol.OP_FILE_REFRESH, {"vaultId": VAULT_ID, "fileId": plan["fileId"]})
        check(found["isChanged"] is True and found["file"]["linkCount"] == 2 and len(home.link_list("Projects/Plan.md")) == 2, "changed: its row and its links written at once")
        check(gzip.decompress(home.bucket.get(protocol.note_key(VAULT_ID, plan["fileId"]))).decode("utf-8").startswith("# Plan\n\nNow"), "its kept text too")
        # changed without its time or size changing: only a forced look sees it
        path_plan = home.dir_vault / "Projects" / "Plan.md"
        stat_before = path_plan.stat()
        text = path_plan.read_text(encoding="utf-8")
        # the same length: a link that no longer finds its note
        path_plan.write_text(text.replace("[[Welcome]]", "[[Welcomx]]"), encoding="utf-8")
        os.utime(path_plan, ns=(stat_before.st_atime_ns, stat_before.st_mtime_ns))
        check(home.data(protocol.OP_FILE_REFRESH, {"vaultId": VAULT_ID, "fileId": plan["fileId"]})["isChanged"] is False, "a change the share's time and size do not show: not seen")
        forced = home.data(protocol.OP_FILE_REFRESH, {"vaultId": VAULT_ID, "fileId": plan["fileId"], "isForced": True})
        check(forced["isChanged"] is True and [one["dst"] == "" for one in home.link_list("Projects/Plan.md")] == [True, False], "looked at by force (isForced): read and parsed again, its links written")
        check(home.data(protocol.OP_FILE_REFRESH, {"vaultId": VAULT_ID, "fileId": plan["fileId"], "isForced": True})["isChanged"] is False, "by force again, nothing changed: said so")
        os.remove(home.dir_vault / "Projects" / "Plan.md")
        answer = home.op(protocol.OP_FILE_REFRESH, {"vaultId": VAULT_ID, "fileId": plan["fileId"]})
        check(answer["code"] == -3 and home.file("Projects/Plan.md") is None and home.link_list("Projects/Home server.md")[0]["dst"] == "", "gone: -3, its rows removed, links to it no longer found")
    finally:
        home.close()


def item_cache():
    step("the asset cache: entries of a state, expired, kept under a size, cleared")
    from agent_cache import MB, AssetCache

    clock = [1_000_000]
    folder = home_make("cache")
    cache = AssetCache(folder / "asset", {"ttlHour": 1, "sizeMaxMb": 16, "itemSizeMaxMb": 2}, time_ms_get=lambda: clock[0])
    try:
        check(cache.get("v1", "f1", 10, 3) is None and cache.put("v1", "f1", 10, 3, b"abc") and cache.get("v1", "f1", 10, 3) == b"abc", "kept, and answered in the state it was read in")
        check(cache.get("v1", "f1", 11, 3) is None and cache.get("v1", "f1", 10, 4) is None, "another time or size: a miss")
        cache.put("v1", "f1", 11, 4, b"abcd")
        check(cache.get("v1", "f1", 10, 3) is None and cache.get("v1", "f1", 11, 4) == b"abcd" and cache.stat()["entryCount"] == 1, "a newer state replaces the older: one entry a file")
        check(cache.put("v1", "big", 1, 3 * MB, b"x" * (3 * MB)) is False and cache.get("v1", "big", 1, 3 * MB) is None, "a file larger than itemSizeMax is not kept")
        clock[0] += 3600 * 1000 + 1
        check(cache.get("v1", "f1", 11, 4) is None, "an hour after it was read (ttlHour 1): expired, a miss")
        check(cache.clean()["removedCount"] == 1 and cache.stat()["entryCount"] == 0 and not (folder / "asset" / "v1" / "f1").exists(), "clean removes what expired, its bytes too")
        for index in range(16):
            clock[0] += 1
            cache.put("v2", f"f{index:02d}", 1, MB, b"y" * MB)
        clock[0] += 1
        cache.get("v2", "f00", 1, MB)
        for index in range(16, 18):
            clock[0] += 1
            cache.put("v2", f"f{index:02d}", 1, MB, b"y" * MB)
        stat = cache.stat()
        check(stat["byteCount"] <= 16 * MB and cache.get("v2", "f00", 1, MB) is not None and cache.get("v2", "f01", 1, MB) is None, "past sizeMax: the least lately used go first (one used just now stays)")
        check(cache.drop("v2", "f00") == 1 and cache.get("v2", "f00", 1, MB) is None, "one file dropped")
        check(cache.drop("v2") > 0 and cache.stat()["entryCount"] == 0, "a whole vault dropped")
        check(cache.setting_set({"ttlHour": 2})["ttlHour"] == 2, "a setting changed")
        try:
            cache.setting_set({"ttlHour": 0})
            check(False, "a setting out of its range is refused")
        except ValueError:
            check(True, "a setting out of its range is refused")
        stop = threading.Event()
        cache.put("v3", "f", 1, 1, b"z")
        clock[0] += 3 * 3600 * 1000
        told = []
        thread = cache.cleaner_start(stop, told.append, interval_sec=0.05)
        time_end = time.time() + 5
        while not told and time.time() < time_end:
            time.sleep(0.05)
        check(told and told[0]["removedCount"] == 1 and cache.stat()["entryCount"] == 0, "its cleaner removes what expired by itself, and says so")
        stop.set()
        thread.join(5)
        check(not thread.is_alive(), "its cleaner thread ends when the agent stops")
    finally:
        cache.close()
        shutil.rmtree(folder, ignore_errors=True)

    home = Home("cache")
    try:
        vault_write(home.dir_vault)
        home.bind()
        home.scan()
        picture = home.file("attachments/diagram.png")
        home.data(protocol.OP_FILE_STAGE, {"vaultId": VAULT_ID, "fileIdList": [picture["fileId"]]})
        state = home.data(protocol.OP_AGENT_INFO)
        check(state["cache"]["entryCount"] == 1 and state["cache"]["setting"]["ttlHour"] == 168, "the agent says what its cache holds, and its setting")
        changed = home.data(protocol.OP_SETTING_SET, {"cache": {"ttlHour": 24, "sizeMaxMb": 512}})
        check(changed["cache"]["setting"]["ttlHour"] == 24 and home.agent.config.value["cache"]["sizeMaxMb"] == 512, "its setting changed by settingSet, and kept in its config")
        check(home.op(protocol.OP_SETTING_SET, {"cache": {"ttlHour": -1}})["code"] == -1, "a setting out of range refused")
        cleared = home.data(protocol.OP_CACHE_CLEAR, {})
        check(cleared["removedCount"] == 1 and cleared["cache"]["entryCount"] == 0, "cacheClear: everything it held")
        check(protocol.OP_CACHE_CLEAR in protocol.OP_MANAGE_LIST, "a page may ask it (the portal Manage)")
    finally:
        home.close()


def item_link_edit():
    from agent_link_edit import raw_new_get, text_edit, written_new_get
    from agent_parse import LinkResolver, note_parse

    step("a link written anew in the style it was written (agent_link_edit.py)")
    file_list = [("n", "Moved/Note.md", "note"), ("s", "Target/Sibling.md", "note"), ("a", "A/Same.md", "note"), ("m", "Moved/Same.md", "note"), ("p", "Moved/pic.png", "file"), ("x", "Src/X.md", "note")]
    resolver = LinkResolver(file_list)
    case_list = [
        ("Note", "Src/X.md", "n", "Moved/Note.md", "note", None, "a name alone that still finds the file: nothing written"),
        ("Note#Head", "Src/X.md", "n", "Moved/Note.md", "note", None, "its heading too"),
        ("Target/Note", "Src/X.md", "n", "Moved/Note.md", "note", "Moved/Note", "a path from the root: the new path, without .md as it was"),
        ("Target/Note.md#Head", "Src/X.md", "n", "Moved/Note.md", "note", "Moved/Note.md#Head", "with .md and a heading, kept"),
        ("../Target/Note", "Src/X.md", "n", "Moved/Note.md", "note", "../Moved/Note", "relative to the note: relative"),
        ("/Target/Note", "Src/X.md", "n", "Moved/Note.md", "note", "/Moved/Note", "absolute: absolute"),
        ("Old", "Src/X.md", "n", "Moved/Note.md", "note", "Note", "a name whose file was renamed: the new name"),
        ("Old", "Src/X.md", "m", "Moved/Same.md", "note", "Moved/Same", "a new name another file has: a path from the root"),
        ("./Sibling", "Moved/Note.md", "s", "Target/Sibling.md", "note", "../Target/Sibling", "a note that moved: its own relative link, from its new folder"),
        ("old.png", "Src/X.md", "p", "Moved/pic.png", "file", "pic.png", "a file is named with its suffix"),
    ]
    for raw, src, dst_id, dst_path, kind, expected, text in case_list:
        found = raw_new_get(raw, src, dst_id, dst_path, kind, resolver)
        check(found == expected, f"{text}: {raw} -> {found}")
    check(written_new_get("Target/Note", "wiki", "Moved/Note#Head") == "Moved/Note", "a wiki link: its file part replaced (its heading and alias stand outside)")
    check(written_new_get("<Target/Note.md>", "md", "Moved/New Note.md") == "<Moved/New Note.md>", "markdown in <…>: kept so, no encoding")
    check(written_new_get("Target/Note.md#Head", "md", "Moved/New Note.md#Head") == "Moved/New%20Note.md#Head", "markdown: a space encoded, the heading kept as written")
    check(written_new_get("Target/My%20Note.md", "md", "Moved/My Note.md") == "Moved/My%20Note.md", "markdown encoded as it was")
    check(written_new_get("%E7%A0%94%E7%A9%B6/a.md", "md", "研究2/a.md") == "%E7%A0%94%E7%A9%B62/a.md", "markdown encoded whole stays encoded whole")
    line = 'See [[Target/Note#Head|alias]], [t](<Target/Note.md> "title") and `[[Target/Note]]`'
    link_list = note_parse(line)
    check([line[one["targetStart"]:one["targetEnd"]] for one in link_list] == ["Target/Note", "<Target/Note.md>"], "the parser says where each target stands in its line (not inside code)")
    edited, failed = text_edit("a\r\n[[Target/Note]] x [[Target/Note]]\r\nb", [
        {"line": 2, "start": 2, "end": 13, "written": "Target/Note", "new": "Moved/Note"},
        {"line": 2, "start": 20, "end": 31, "written": "Target/Note", "new": "Moved/Note"},
        {"line": 3, "start": 0, "end": 1, "written": "z", "new": "q"},
    ])
    check(edited == "a\r\n[[Moved/Note]] x [[Moved/Note]]\r\nb" and len(failed) == 1, "edits made from the right of a line, its \\r kept; an edit whose place changed is not made")


def move_wait(home, move_id):
    """the row of a move read until it ends -> the row."""
    time_end = time.time() + 60
    while time.time() < time_end:
        row = home.table.get(protocol.pk_vault(VAULT_ID), protocol.sk_move(move_id))
        if row and row["state"] in (protocol.MOVE_DONE, protocol.MOVE_FAILED):
            return row
        time.sleep(0.05)
    raise TestFail(f"the move {move_id} did not end in 60 s")


def change_of(move, src_path, raw):
    return next((one for one in move["linkList"] if one["srcPath"] == src_path and one["raw"] == raw), None)


def item_move():
    step("a file moved or renamed in an editable vault, the links to it written anew")
    home = Home("move")
    try:
        file_by_path = {
            "Target/Note.md": "# Note\n\n## Head\n\nNear: [[./Sibling]], back: [[../Src/ByName]].\n",
            "Target/Sibling.md": "# Sibling\n",
            "Target/pic.png": None,
            "A/Same.md": "# Same\n",
            "Src/ByName.md": "[[Note]] and [[Note#Head|alias]] and ![[pic.png|200]]\n",
            "Src/ByPath.md": "[[Target/Note]] and [[Target/Note.md]]\n",
            "Src/Relative.md": "[[../Target/Note]] and [md](../Target/Note.md)\n",
            "Src/Absolute.md": "[[/Target/Note]]\n",
            "Src/Md.md": '[a](Target/Note.md) [b](<Target/Note.md>) [c](Target/Note.md#Head "title")\n',
            "Src/Crlf.md": "line\r\n[[Target/Note]]\r\n",
        }
        for rel, text in file_by_path.items():
            path = home.dir_vault / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(PNG if text is None else text.encode("utf-8"))
        home.bind()
        home.scan()
        note = home.file("Target/Note.md")
        backlink_before = len(home.backlink_list("Target/Note.md"))

        answer = home.op(protocol.OP_FILE_MOVE, {"vaultId": VAULT_ID, "fileId": note["fileId"], "pathNew": "Moved/Note.md", "isDryRun": True})
        check(answer["code"] == -8 and answer["data"]["reason"] == protocol.REASON_VAULT_READ_ONLY, "a read-only vault (the default): refused")
        home.bind({"isEditable": True})
        if hasattr(os, "geteuid") and os.geteuid() != 0:
            os.chmod(home.dir_vault, 0o555)
            try:
                answer = home.op(protocol.OP_FILE_MOVE, {"vaultId": VAULT_ID, "fileId": note["fileId"], "pathNew": "Moved/Note.md", "isDryRun": True})
                check(answer["code"] == -8 and answer["data"]["reason"] == protocol.REASON_ACCESS_READ_ONLY, f"a folder the agent may not write: refused ({answer['message']})")
            finally:
                os.chmod(home.dir_vault, 0o755)
        from agent_access import MountAccess

        check(MountAccess(str(home.dir_vault), read_only_why="the share nas-data is mounted read only: mount it read and write in Manage").writable_why().startswith("the share nas-data is mounted read only"), "a share the agent mounted read only says so")
        for path_new, code, text in (
            ("Target/No#te.md", -1, "a name holding #"), ("Target/Note.png", -1, "another suffix"), ("Src/ByName.md", -8, "a file is there"),
            (".obsidian/Note.md", -1, "a dot name"), ("Target/Note.md", -1, "the path it has"),
        ):
            answer = home.op(protocol.OP_FILE_MOVE, {"vaultId": VAULT_ID, "fileId": note["fileId"], "pathNew": path_new, "isDryRun": True})
            check(answer["code"] == code, f"refused: {text} ({answer.get('message')})")

        plan = home.data(protocol.OP_FILE_MOVE, {"vaultId": VAULT_ID, "fileId": note["fileId"], "pathNew": "Moved/Note.md", "isDryRun": True})["plan"]
        check(plan["folderNewList"] == ["Moved"] and plan["pathOld"] == "Target/Note.md" and plan["pathNew"] == "Moved/Note.md", "a dry run: the folders to make")
        check(change_of(plan, "Src/ByName.md", "Note")["state"] == protocol.LINK_UNCHANGED and change_of(plan, "Src/ByName.md", "Note#Head")["state"] == protocol.LINK_UNCHANGED, "a name alone still finds a note moved to another folder: unchanged")
        check(change_of(plan, "Src/ByPath.md", "Target/Note")["state"] == protocol.LINK_PENDING and change_of(plan, "Src/ByPath.md", "Target/Note")["rawNew"] == "Moved/Note", "a path: pending, with what it becomes")
        own = change_of(plan, "Moved/Note.md", "./Sibling")
        check(own and own["isOwn"] and own["rawNew"] == "../Target/Sibling" and change_of(plan, "Moved/Note.md", "../Src/ByName")["state"] == protocol.LINK_UNCHANGED, "the note's own links, from its new folder")
        check(plan["countByState"] == {"unchanged": 3, "pending": 10}, f"every link counted by its state: {plan['countByState']}")
        check((home.dir_vault / "Target" / "Note.md").exists() and not (home.dir_vault / "Moved").exists(), "a dry run does nothing")

        # a move waits while a scan holds the vault, and a second is refused meanwhile
        vault = home.agent.vault_get(VAULT_ID)
        vault.lock.acquire()
        started = home.data(protocol.OP_FILE_MOVE, {"vaultId": VAULT_ID, "fileId": note["fileId"], "pathNew": "Moved/Note.md"})
        move_id = started["moveId"]
        time.sleep(0.4)
        row = home.table.get(protocol.pk_vault(VAULT_ID), protocol.sk_move(move_id))
        check(row["state"] == protocol.MOVE_WAITING and row["expireAt"] > time.time() + 80000, "while a scan holds the vault: waiting, the row ends a day after")
        answer = home.op(protocol.OP_FILE_MOVE, {"vaultId": VAULT_ID, "fileId": home.file("Src/Md.md")["fileId"], "pathNew": "Src/Md2.md"})
        check(answer["code"] == -4 and answer["data"]["reason"] == protocol.REASON_MOVE_RUNNING, "a second move meanwhile: refused")
        vault.lock.release()
        move = move_wait(home, move_id)
        check(move["state"] == protocol.MOVE_DONE and move["countByState"] == {"unchanged": 3, "done": 10}, f"done: every pending link written ({move['countByState']}, {move['message']})")
        read = lambda rel: (home.dir_vault / rel).read_bytes().decode("utf-8")  # noqa: E731
        check(not (home.dir_vault / "Target" / "Note.md").exists() and read("Moved/Note.md").startswith("# Note") and "[[../Target/Sibling]]" in read("Moved/Note.md") and "[[../Src/ByName]]" in read("Moved/Note.md"), "the note moved on the disk, its own relative link written from there")
        check(read("Src/ByName.md") == file_by_path["Src/ByName.md"], "a note linking by name alone: not written")
        check(read("Src/ByPath.md") == "[[Moved/Note]] and [[Moved/Note.md]]\n", "a path from the root: the new path, .md as it was")
        check(read("Src/Relative.md") == "[[../Moved/Note]] and [md](../Moved/Note.md)\n", "relative stays relative")
        check(read("Src/Absolute.md") == "[[/Moved/Note]]\n", "absolute stays absolute")
        check(read("Src/Md.md") == '[a](Moved/Note.md) [b](<Moved/Note.md>) [c](Moved/Note.md#Head "title")\n', "markdown links: <…>, heading and title kept")
        check(read("Src/Crlf.md") == "line\r\n[[Moved/Note]]\r\n", "a note of \\r\\n lines keeps them")
        moved = home.file("Moved/Note.md")
        check(moved and moved["fileId"] == note["fileId"] and home.file("Target/Note.md") is None and moved["gsi1sk"] == protocol.path_key("Moved/Note.md"), "its row: the new path, the same id")
        check(len(home.backlink_list("Moved/Note.md")) == backlink_before, "its backlinks found by the same id")
        check([one["raw"] for one in home.link_list("Src/ByPath.md")] == ["Moved/Note", "Moved/Note.md"], "the link rows of a note written: their new targets")
        check(home.file("Moved") is not None and home.file("Moved")["kind"] == "dir", "the new folder is a row too")
        found = home.data(protocol.OP_FILE_SEARCH, {"vaultId": VAULT_ID, "query": "moved/note", "kind": "file"})["hitList"]
        check([one["file"]["path"] for one in found] == ["Moved/Note.md"] and not home.data(protocol.OP_FILE_SEARCH, {"vaultId": VAULT_ID, "query": "target/note", "kind": "file"})["hitList"], "the index finds it at its new path, not the old")
        found = home.data(protocol.OP_FILE_SEARCH, {"vaultId": VAULT_ID, "query": "ved", "kind": "dir"})["hitList"]
        check([one["file"]["path"] for one in found] == ["Moved"], "a search of folders alone (kind dir)")

        # a rename: links by name written anew; a note changed on the disk since the last scan, edited as it is now
        (home.dir_vault / "Src" / "ByName.md").write_text("A new first line, and [[Note]] again.\n[[Note]] and [[Note#Head|alias]] and ![[pic.png|200]]\n", encoding="utf-8")
        move = move_wait(home, home.data(protocol.OP_FILE_MOVE, {"vaultId": VAULT_ID, "fileId": note["fileId"], "pathNew": "Moved/Renamed.md"})["moveId"])
        check(read("Src/ByName.md") == "A new first line, and [[Renamed]] again.\n[[Renamed]] and [[Renamed#Head|alias]] and ![[pic.png|200]]\n", "a rename: names written anew, heading and alias kept, a link written since the last scan too")
        check(any(one["message"] == "written into the note since the last scan" and one["state"] == protocol.LINK_DONE for one in move["linkList"]), "and it is listed")
        check(read("Src/ByPath.md") == "[[Moved/Renamed]] and [[Moved/Renamed.md]]\n", "paths too")

        # a new name another file has: the path is written where the name would find the other one
        move = move_wait(home, home.data(protocol.OP_FILE_MOVE, {"vaultId": VAULT_ID, "fileId": note["fileId"], "pathNew": "Moved/Same.md"})["moveId"])
        check(move["state"] == protocol.MOVE_DONE and read("Src/ByName.md").startswith("A new first line, and [[Moved/Same]] again."), "a name that would find another file: a path written")

        # a rename that changes only the case of the name
        move = move_wait(home, home.data(protocol.OP_FILE_MOVE, {"vaultId": VAULT_ID, "fileId": note["fileId"], "pathNew": "Moved/same.md"})["moveId"])
        check(move["state"] == protocol.MOVE_DONE and "same.md" in os.listdir(home.dir_vault / "Moved") and "Same.md" not in os.listdir(home.dir_vault / "Moved"), "the case of a name changed, on a disk that may ignore case")
        check(home.file("Moved/same.md")["path"] == "Moved/same.md" and move["countByState"].get("done", 0) == 0, "its row says so; links found whatever the case are not written")

        # a name with a space: markdown links encode it
        move = move_wait(home, home.data(protocol.OP_FILE_MOVE, {"vaultId": VAULT_ID, "fileId": note["fileId"], "pathNew": "Moved/New Note.md"})["moveId"])
        check(read("Src/Md.md") == '[a](Moved/New%20Note.md) [b](<Moved/New Note.md>) [c](Moved/New%20Note.md#Head "title")\n', "a space: %20 in a markdown link, as is in <…>")

        # links not updated: left as they are, and no longer found
        move = move_wait(home, home.data(protocol.OP_FILE_MOVE, {"vaultId": VAULT_ID, "fileId": note["fileId"], "pathNew": "Elsewhere/New Note.md", "isLinkUpdated": False})["moveId"])
        check(move["state"] == protocol.MOVE_DONE and move["countByState"].get("left", 0) > 0 and "done" not in move["countByState"], "links not updated: left")
        check(read("Src/ByPath.md") == "[[Moved/New Note]] and [[Moved/New Note.md]]\n" and all(one["dst"] == "" for one in home.link_list("Src/ByPath.md")), "the notes untouched, their links lead nowhere now")

        # an asset: a picture renamed, its embed by name written anew
        picture = home.file("Target/pic.png")
        move = move_wait(home, home.data(protocol.OP_FILE_MOVE, {"vaultId": VAULT_ID, "fileId": picture["fileId"], "pathNew": "Target/photo.png"})["moveId"])
        check(move["state"] == protocol.MOVE_DONE and "![[photo.png|200]]" in read("Src/ByName.md"), "a picture renamed: its embed written anew, its size kept")
        state = home.table.get(protocol.pk_vault(VAULT_ID), protocol.SK_STATE)
        check(state["count"]["note"] == 9 and state["count"]["linkUnresolved"] >= 2, "the state of the vault counted again")
        home.scan()
        check(home.file("Elsewhere/New Note.md")["fileId"] == note["fileId"], "a scan after the moves finds nothing new: the same ids")
    finally:
        home.close()


def write_params(home, text, **more):
    """the parameters of a write as the provider hands them: the text put in the bucket, named and hashed."""
    key = protocol.write_key(VAULT_ID, protocol.id_make(16))
    home.bucket.put(key, gzip.compress(text.encode("utf-8")), "text/markdown; charset=utf-8", "gzip")
    return dict({"vaultId": VAULT_ID, "textKey": key, "textHash": protocol.text_hash(text)}, **more)


def item_write():
    step("a note written, a note and a folder made, in an editable vault")
    import hashlib

    import agent_write
    from agent_loop import TASK_WRITE_STALE_MS

    home = Home("write")
    try:
        vault_write(home.dir_vault)
        (home.dir_vault / "Windows.md").write_bytes("﻿# Windows\r\n\r\nSee [[Welcome]].\r\n".encode("utf-8"))
        (home.dir_vault / "Latin.md").write_bytes("caf\xe9 au lait\n".encode("latin-1"))
        home.bind()
        home.scan()
        read = lambda rel: (home.dir_vault / rel).read_bytes()  # noqa: E731
        sha1 = lambda data: hashlib.sha1(data).hexdigest()  # noqa: E731
        kept = lambda file_id: gzip.decompress(home.bucket.get(protocol.note_key(VAULT_ID, file_id))).decode("utf-8")  # noqa: E731
        plan = home.file("Projects/Plan.md")
        check(plan["hash"] == sha1(read("Projects/Plan.md")), "the row of a note says the sha1 of its bytes: what a write starts from")
        text_new = "# Plan\n\nA disk named zanzibar-77, see [[Reading list]] and [[Ideas for 2027]].\n"

        # ---- who may write
        for op, params in (
            (protocol.OP_NOTE_WRITE, write_params(home, text_new, fileId=plan["fileId"])), (protocol.OP_NOTE_CREATE, {"vaultId": VAULT_ID, "path": "New"}),
            (protocol.OP_FOLDER_CREATE, {"vaultId": VAULT_ID, "path": "Area"}),
        ):
            answer = home.op(op, params)
            check(answer["code"] == -8 and answer["data"]["reason"] == protocol.REASON_VAULT_READ_ONLY, f"a read-only vault (the default): {op} refused")
        home.bind({"isEditable": True})
        if hasattr(os, "geteuid") and os.geteuid() != 0:
            os.chmod(home.dir_vault, 0o555)
            try:
                answer = home.op(protocol.OP_NOTE_WRITE, write_params(home, text_new, fileId=plan["fileId"]))
                check(answer["code"] == -8 and answer["data"]["reason"] == protocol.REASON_ACCESS_READ_ONLY and read("Projects/Plan.md") == b"# Plan\n\nNothing yet.\n", f"a folder the agent may not write: refused ({answer['message']})")
            finally:
                os.chmod(home.dir_vault, 0o755)

        # ---- a note written
        backlink_before = len(home.backlink_list("Reading list.md"))
        written = home.data(protocol.OP_NOTE_WRITE, write_params(home, text_new, fileId=plan["fileId"], hashBase=plan["hash"]))
        check(written["isChanged"] is True and read("Projects/Plan.md") == text_new.encode("utf-8"), "written whole on the disk")
        check(not [name for name in os.listdir(home.dir_vault / "Projects") if name.endswith(".tmp")], "through a temporary file that is gone")
        row = home.file("Projects/Plan.md")
        check(written["file"]["hash"] == sha1(text_new.encode("utf-8")) == row["hash"] and row["size"] == len(text_new.encode("utf-8")) and row["fileId"] == plan["fileId"], "its row: the new hash and size, the same id")
        check([(one["raw"], bool(one["dst"])) for one in home.link_list("Projects/Plan.md")] == [("Reading list", True), ("Ideas for 2027", False)] and row["linkCount"] == 2, "its links parsed again: one found, one that leads nowhere yet")
        check(len(home.backlink_list("Reading list.md")) == backlink_before + 1, "the note it names now has it among its backlinks")
        check(kept(plan["fileId"]) == text_new, "its kept text in the bucket is the new one")
        found = home.data(protocol.OP_FILE_SEARCH, {"vaultId": VAULT_ID, "query": "zanzibar-77", "mode": "content"})["hitList"]
        check([one["file"]["path"] for one in found] == ["Projects/Plan.md"] and not home.data(protocol.OP_FILE_SEARCH, {"vaultId": VAULT_ID, "query": "Nothing yet", "mode": "content"})["hitList"], "the index finds its new text, not the old")
        mtime_before = (home.dir_vault / "Projects" / "Plan.md").stat().st_mtime_ns
        again = home.data(protocol.OP_NOTE_WRITE, write_params(home, text_new, fileId=plan["fileId"], hashBase=plan["hash"]))
        check(again["isChanged"] is False and (home.dir_vault / "Projects" / "Plan.md").stat().st_mtime_ns == mtime_before, "the text the disk has already (a write asked twice): nothing written, answered as done")
        shorter = home.data(protocol.OP_NOTE_WRITE, write_params(home, "# Plan\n\nNo link any more.\n", fileId=plan["fileId"], hashBase=row["hash"]))
        check(shorter["file"]["linkCount"] == 0 and home.link_list("Projects/Plan.md") == [] and len(home.backlink_list("Reading list.md")) == backlink_before, "links taken out of the text leave the table, and the backlinks of what they named")

        # ---- the note changed on the disk since it was read
        (home.dir_vault / "Projects" / "Plan.md").write_text("# Plan\n\nEdited at home, with [[Welcome]].\n", encoding="utf-8")
        answer = home.op(protocol.OP_NOTE_WRITE, write_params(home, "# Plan\n\nFrom the page.\n", fileId=plan["fileId"], hashBase=shorter["file"]["hash"]))
        on_disk = read("Projects/Plan.md")
        check(answer["code"] == -2 and answer["data"]["reason"] == protocol.REASON_NOTE_CHANGED and on_disk == "# Plan\n\nEdited at home, with [[Welcome]].\n".encode("utf-8"), "another note on the disk than the page read (hashBase): -2 noteChanged, nothing written")
        check(answer["data"]["file"]["hash"] == sha1(on_disk) == home.file("Projects/Plan.md")["hash"] and len(home.link_list("Projects/Plan.md")) == 1 and "Edited at home" in kept(plan["fileId"]), "and the vault took up what the disk has: its row, its links, its kept text (the page reads it again)")
        forced = home.data(protocol.OP_NOTE_WRITE, write_params(home, "# Plan\n\nFrom the page.\n", fileId=plan["fileId"], hashBase=shorter["file"]["hash"], isForced=True))
        check(forced["isChanged"] is True and read("Projects/Plan.md") == b"# Plan\n\nFrom the page.\n", "forced (isForced): written over it")
        free = home.data(protocol.OP_NOTE_WRITE, write_params(home, "# Plan\n\nNo base said.\n", fileId=plan["fileId"]))
        check(free["isChanged"] is True and read("Projects/Plan.md") == b"# Plan\n\nNo base said.\n", "no hashBase: written whatever the disk holds")

        # ---- what a page never sees of a file is kept
        windows = home.file("Windows.md")
        check(kept(windows["fileId"]).startswith("# Windows\r\n"), "a note of \\r\\n lines and a byte order mark: its kept text has no mark")
        home.data(protocol.OP_NOTE_WRITE, write_params(home, "# Windows\n\nSee [[Welcome]] and [[Reading list]].\n", fileId=windows["fileId"], hashBase=windows["hash"]))
        check(read("Windows.md") == "﻿# Windows\r\n\r\nSee [[Welcome]] and [[Reading list]].\r\n".encode("utf-8"), "written with the line endings and the byte order mark the file had")
        same = home.data(protocol.OP_NOTE_WRITE, write_params(home, "﻿# Windows\r\n\r\nSee [[Welcome]] and [[Reading list]].\r\n", fileId=windows["fileId"]))
        check(same["isChanged"] is False and read("Windows.md").count(b"\xef\xbb\xbf") == 1, "a text that carries them itself: neither doubled")
        latin = home.file("Latin.md")
        answer = home.op(protocol.OP_NOTE_WRITE, write_params(home, "cafe au lait\n", fileId=latin["fileId"]))
        check(answer["code"] == -8 and answer["data"]["reason"] == protocol.REASON_NOTE_NOT_TEXT and read("Latin.md") == b"caf\xe9 au lait\n", "a note that is no UTF-8 text is never written from a page (-8 noteNotText)")

        # ---- refusals
        params = write_params(home, "x\n", fileId=plan["fileId"])
        home.bucket.delete(params["textKey"])
        answer = home.op(protocol.OP_NOTE_WRITE, params)
        check(answer["code"] == -4 and answer["data"]["reason"] == protocol.REASON_TEXT_GONE, "a text that is no longer in the bucket (whoever asked gave up): not written (-4 textGone)")
        answer = home.op(protocol.OP_NOTE_WRITE, dict(write_params(home, "x\n", fileId=plan["fileId"]), textHash=protocol.text_hash("y\n")))
        check(answer["code"] == -1 and read("Projects/Plan.md") == b"# Plan\n\nNo base said.\n", "a text that is not the one the task names: not written")
        answer = home.op(protocol.OP_NOTE_WRITE, dict(write_params(home, "x\n", fileId=plan["fileId"]), textKey=protocol.write_key("anothervault1", "w")))
        check(answer["code"] == -1, "a text of another vault is not read")
        check(home.op(protocol.OP_NOTE_WRITE, write_params(home, "x\n", fileId=home.file("attachments/diagram.png")["fileId"]))["code"] == -1 and home.op(protocol.OP_NOTE_WRITE, write_params(home, "x\n", fileId="nosuchfile00"))["code"] == -3 and home.op(protocol.OP_NOTE_WRITE, write_params(home, "x\n", fileId=home.file("Projects")["fileId"]))["code"] == -1, "a file that is no note, a folder, a file that is none: refused")
        os.remove(home.dir_vault / "a" / "Same.md")
        check(home.op(protocol.OP_NOTE_WRITE, write_params(home, "x\n", fileId=home.file("a/Same.md")["fileId"]))["code"] == -3 and not (home.dir_vault / "a" / "Same.md").exists(), "a note that is gone from the disk is not made again by a write (-3)")

        # ---- a scan holds the vault
        vault = home.agent.vault_get(VAULT_ID)
        agent_write.LOCK_WAIT_SEC[0] = 0.3
        vault.lock.acquire()
        answer = home.op(protocol.OP_NOTE_WRITE, write_params(home, "# Plan\n\nWhile a scan runs.\n", fileId=plan["fileId"]))
        check(answer["code"] == -4 and answer["data"]["reason"] == protocol.REASON_SCAN_RUNNING and read("Projects/Plan.md") == b"# Plan\n\nNo base said.\n", "a scan that holds the vault longer than a write waits: -4 scanRunning, nothing written")
        agent_write.LOCK_WAIT_SEC[0] = 8
        threading.Timer(0.3, vault.lock.release).start()
        waited = home.data(protocol.OP_NOTE_WRITE, write_params(home, "# Plan\n\nAfter the scan.\n", fileId=plan["fileId"]))
        check(waited["isChanged"] is True and read("Projects/Plan.md") == b"# Plan\n\nAfter the scan.\n", "one that ends meanwhile is waited for: written")

        # ---- a note made
        welcome_link_before = {one["raw"]: one["dst"] for one in home.link_list("Welcome.md")}
        check(welcome_link_before["Ideas for 2027"] == "", "a link to a note that is not there yet leads nowhere")
        made = home.data(protocol.OP_NOTE_CREATE, write_params(home, "# Ideas for 2027\n\nA word: quokka-19. Back to [[Welcome]].\n", path="Plans/Later/Ideas for 2027"))
        idea = home.file("Plans/Later/Ideas for 2027.md")
        check(made["file"]["path"] == "Plans/Later/Ideas for 2027.md" and made["file"]["kind"] == "note" and idea and idea["fileId"] == made["file"]["fileId"], "a note made: .md added to its name, read at once by its path")
        check(read("Plans/Later/Ideas for 2027.md") == "# Ideas for 2027\n\nA word: quokka-19. Back to [[Welcome]].\n".encode("utf-8") and idea["hash"] == sha1(read("Plans/Later/Ideas for 2027.md")) and idea["linkCount"] == 1, "on the disk with its text; its hash and its links in its row")
        check([one["path"] for one in made["folderNewList"]] == ["Plans", "Plans/Later"] and home.file("Plans")["kind"] == "dir" and home.file("Plans/Later")["parentId"] == home.file("Plans")["fileId"] and idea["parentId"] == home.file("Plans/Later")["fileId"], "the folders of its path made, each a row below the other")
        check({one["raw"]: one["dst"] for one in home.link_list("Welcome.md")}["Ideas for 2027"] == idea["fileId"] and [one["src"] for one in home.backlink_list("Plans/Later/Ideas for 2027.md")] == [home.file("Welcome.md")["fileId"]], "a link that named it before it was there finds it now: it has that backlink")
        check([one["file"]["path"] for one in home.data(protocol.OP_FILE_SEARCH, {"vaultId": VAULT_ID, "query": "later/ideas"})["hitList"]] == ["Plans/Later/Ideas for 2027.md"] and [one["file"]["path"] for one in home.data(protocol.OP_FILE_SEARCH, {"vaultId": VAULT_ID, "query": "quokka-19", "mode": "content"})["hitList"]] == ["Plans/Later/Ideas for 2027.md"], "the index finds it by its path and by its text")
        empty = home.data(protocol.OP_NOTE_CREATE, {"vaultId": VAULT_ID, "path": "Plans/Empty.markdown"})
        check(empty["file"]["path"] == "Plans/Empty.markdown" and empty["file"]["size"] == 0 and empty["folderNewList"] == [] and read("Plans/Empty.markdown") == b"", "a note made empty, with a suffix of a note it names itself, in a folder that is there")
        for path, code, text in (
            ("plans/later/IDEAS for 2027", -8, "a note is there, whatever its case"), ("Welcome.md/Below", -1, "a file stands where a folder would be"), ("Plans/Wh#at", -1, "a name holding #"),
            (".obsidian/Hidden", -1, "a name the vault leaves out"), ("", -1, "no path"), ("Plans/ ", -1, "a name that is spaces"),
        ):
            answer = home.op(protocol.OP_NOTE_CREATE, {"vaultId": VAULT_ID, "path": path})
            check(answer["code"] == code, f"refused: {text} ({answer.get('message')})")
        (home.dir_vault / "Plans" / "Unseen.md").write_text("made at home\n", encoding="utf-8")
        answer = home.op(protocol.OP_NOTE_CREATE, write_params(home, "from the page\n", path="Plans/Unseen"))
        check(answer["code"] == -8 and answer["data"]["reason"] == protocol.REASON_TARGET_EXISTS and read("Plans/Unseen.md") == b"made at home\n", "a file the last scan did not see is not written over (-8 targetExists)")

        # ---- a folder made
        folder = home.data(protocol.OP_FOLDER_CREATE, {"vaultId": VAULT_ID, "path": "Area/Sub/Deep"})
        check(folder["file"]["path"] == "Area/Sub/Deep" and folder["file"]["kind"] == "dir" and [one["path"] for one in folder["folderNewList"]] == ["Area", "Area/Sub", "Area/Sub/Deep"] and (home.dir_vault / "Area" / "Sub" / "Deep").is_dir(), "a folder made, with those above it that were missing")
        check(home.file("Area/Sub/Deep")["parentId"] == home.file("Area/Sub")["fileId"] and [one["file"]["path"] for one in home.data(protocol.OP_FILE_SEARCH, {"vaultId": VAULT_ID, "query": "sub/de", "kind": "dir"})["hitList"]] == ["Area/Sub/Deep"], "their rows, and the index of paths")
        answer = home.op(protocol.OP_FOLDER_CREATE, {"vaultId": VAULT_ID, "path": "area/SUB"})
        check(answer["code"] == -8 and answer["data"]["reason"] == protocol.REASON_TARGET_EXISTS and answer["data"]["file"]["path"] == "Area/Sub", "a folder that is there, whatever its case: -8 targetExists, with the folder it is")
        check(home.op(protocol.OP_FOLDER_CREATE, {"vaultId": VAULT_ID, "path": "Welcome.md"})["code"] == -8 and home.op(protocol.OP_FOLDER_CREATE, {"vaultId": VAULT_ID, "path": "Welcome.md/x"})["code"] == -1 and home.op(protocol.OP_FOLDER_CREATE, {"vaultId": VAULT_ID, "path": "Area/a:b"})["code"] == -1, "a file lying there, a file above it, a name no disk takes: refused")
        state = home.table.get(protocol.pk_vault(VAULT_ID), protocol.SK_STATE)
        check(state["count"]["dir"] >= 5 and state["count"]["note"] == home.agent.store.count_get(VAULT_ID)["note"], "the state of the vault counted again")

        # ---- a write that waited too long in the queue is not done
        def result_wait(task_id, wait_sec):
            time_end = time.time() + wait_sec
            while time.time() < time_end:
                row = home.table.get(protocol.pk_agent(AGENT_ID), protocol.sk_task(task_id))
                if row is not None:
                    return row
                time.sleep(0.05)
            return None

        now_ms = int(time.time() * 1000)
        fresh = protocol.task_build(SECRET, AGENT_ID, protocol.OP_NOTE_WRITE, write_params(home, "# Plan\n\nBy a task.\n", fileId=plan["fileId"]), now_ms)
        home.queue.send(fresh)
        row = result_wait(fresh["taskId"], 8)
        check(row is not None and row["code"] == 0 and row["data"]["isChanged"] is True and read("Projects/Plan.md") == b"# Plan\n\nBy a task.\n", "a write through the queue: done, its result a row")
        late = protocol.task_build(SECRET, AGENT_ID, protocol.OP_NOTE_WRITE, write_params(home, "# Plan\n\nMinutes late.\n", fileId=plan["fileId"]), now_ms - TASK_WRITE_STALE_MS - 1000)
        home.queue.send(late)
        check(result_wait(late["taskId"], 1.5) is None and read("Projects/Plan.md") == b"# Plan\n\nBy a task.\n", "a write that waited minutes in the queue is not done: whoever asked was told long ago")

        home.scan()
        check(home.file("Plans/Later/Ideas for 2027.md")["fileId"] == idea["fileId"] and home.file("Area/Sub/Deep")["fileId"] == folder["file"]["fileId"] and home.file("Plans/Unseen.md") is not None, "a scan after it finds what was made with the same ids, and the file made at home")
    finally:
        agent_write.LOCK_WAIT_SEC[0] = protocol.WRITE_LOCK_WAIT_SEC
        home.close()


def item_adopt():
    step("a vault bound to another agent keeps its ids (aws-managed: the table is the truth)")
    first = Home("adopt-1")
    second = None
    try:
        vault_write(first.dir_vault)
        first.bind()
        first.scan()
        id_by_path = {row["path"]: row["fileId"] for row in first.table.query_all(protocol.pk_vault(VAULT_ID), protocol.SK_FILE_PREFIX)}
        first.agent.stop()
        # the first agent is gone with its cache; the vault is reached by the second the same way
        second = Home("adopt-2", table=first.table, bucket=first.bucket)
        shutil.move(str(first.dir_vault), str(second.dir_vault))
        put_before = second.table.count_put
        second.bind()
        check(second.agent.store.count_get(VAULT_ID)["file"] == 13, "bound: the rows of the table taken into its empty cache")
        state = second.scan()
        check({row["path"]: row["fileId"] for row in second.table.query_all(protocol.pk_vault(VAULT_ID), protocol.SK_FILE_PREFIX)} == id_by_path, "after its scan every file has the id it had")
        check(second.table.count_put - put_before == 0, f"and nothing was written again ({second.table.count_put - put_before} rows)")
        check(state["index"]["pathCount"] == 22 and state["index"]["contentCount"] == 12, "its own index was made: the paths, the texts")
        check(second.data(protocol.OP_FILE_SEARCH, {"vaultId": VAULT_ID, "query": "ks/the pra"})["hitList"][0]["file"]["fileId"] == id_by_path["Books/The Pragmatic Programmer.md"], "and it finds by the ids of the table")

        step("a vault unbound: its cache dropped; purged: its rows and objects too")
        dir_index = second.agent.config.dir_state / "index" / VAULT_ID
        second.data(protocol.OP_VAULT_UNBIND, {"vaultId": VAULT_ID, "isPurged": True})
        check(second.table.query_all(protocol.pk_vault(VAULT_ID)) == [] and not [key for key in second.bucket.object_by_key if f"/{VAULT_ID}/" in key], "no row, no object of the vault left")
        check(not dir_index.exists() and second.agent.store.vault_is_empty(VAULT_ID) and second.op(protocol.OP_FILE_SEARCH, {"vaultId": VAULT_ID, "query": "a"})["code"] == -3, "its index and cache gone; it is no longer asked")
    finally:
        first.close()
        if second is not None:
            second.close()


def item_task():
    step("tasks through the queue: signed for this agent, or refused")
    home = Home("task")
    try:
        def result_wait(task_id, wait_sec=8):
            time_end = time.time() + wait_sec
            while time.time() < time_end:
                row = home.table.get(protocol.pk_agent(AGENT_ID), protocol.sk_task(task_id))
                if row is not None:
                    return row
                time.sleep(0.05)
            return None

        now_ms = int(time.time() * 1000)
        task = protocol.task_build(SECRET, AGENT_ID, protocol.OP_AGENT_INFO, {}, now_ms)
        home.queue.send(task)
        row = result_wait(task["taskId"])
        check(row is not None and row["code"] == 0 and row["data"]["agentId"] == AGENT_ID and row["expireAt"] > now_ms // 1000, "a task signed for it is done, its result a row that ends by itself")
        forged = protocol.task_build("wrong-secret", AGENT_ID, protocol.OP_AGENT_INFO, {}, now_ms)
        other = protocol.task_build(SECRET, "anotheragent", protocol.OP_AGENT_INFO, {}, now_ms)
        changed = dict(protocol.task_build(SECRET, AGENT_ID, protocol.OP_AGENT_INFO, {}, now_ms), op=protocol.OP_VAULT_UNBIND)
        for one in (forged, other, changed):
            home.queue.send(one)
        check(all(result_wait(one["taskId"], 2) is None for one in (forged, other, changed)), "forged, of another agent, changed after it was signed: never done, never answered")
        stale = protocol.task_build(SECRET, AGENT_ID, protocol.OP_AGENT_INFO, {}, now_ms - 10 * 60 * 1000)
        home.queue.send(stale)
        check(result_wait(stale["taskId"], 2) is None, "a question that waited ten minutes is not answered: whoever asked is gone")
        state = home.table.get(protocol.pk_agent(AGENT_ID), protocol.SK_STATE)
        check(state is not None and state["version"] and state["capability"]["mount"]["isSupported"] in (True, False) and "password" not in json.dumps(state), "the agent says how it is in its state row")
    finally:
        home.close()


def port_free():
    with socket.socket() as one:
        one.bind(("127.0.0.1", 0))
        return one.getsockname()[1]


def http_ask(port, method, path, body=None, token=""):
    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method, data=json.dumps(body).encode("utf-8") if body is not None else None, headers={"Authorization": f"Bearer {token}"} if token else {})
    try:
        with urllib.request.urlopen(request, timeout=20) as answer:
            return answer.status, json.loads(answer.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read().decode("utf-8"))


def item_api():
    step("the local api: on the loopback address, with the token of the agent")
    port = port_free()
    os.environ["OBSIDIAN_AGENT_API_PORT"] = str(port)
    home = Home("api")
    server = None
    try:
        from agent_http import http_start

        server = http_start(home.agent)
        token = home.agent.config.token_get()
        check(http_ask(port, "GET", "/ping")[1]["data"]["agentId"] == AGENT_ID, "/ping answers anybody")
        check(http_ask(port, "GET", "/status")[0] == 401 and http_ask(port, "POST", "/op", {"op": "agentInfo"}, "wrong")[0] == 401, "anything else asks the token")
        check(http_ask(port, "GET", "/status", token=token)[1]["data"]["agentId"] == AGENT_ID, "/status: what it says of itself")
        status, answer = http_ask(port, "POST", "/op", {"op": "vaultList", "params": {}}, token)
        check(status == 200 and answer["code"] == 0 and answer["data"]["vaultList"] == [], "/op: an op of the agent")
        check(http_ask(port, "POST", "/op", {"op": "noSuchOp"}, token)[1]["code"] == -1, "an op it has not: -1, said")
        check(oct(os.stat(home.agent.config.path_token).st_mode & 0o777) == "0o600" and oct(os.stat(home.agent.config.path).st_mode & 0o777) == "0o600", "its token and its config are readable by its owner alone")
        answer = subprocess.run([sys.executable, str(DIR_SELF / "agent_main.py"), "op", "agentInfo", "-"], input="{}", capture_output=True, text=True, env=dict(os.environ, OBSIDIAN_AGENT_DATA=str(home.dir / "agent-data")))
        check(json.loads(answer.stdout)["data"]["agentId"] == AGENT_ID, "agent_main.py op: the same, from the command line of its machine")
    finally:
        if server is not None:
            server.shutdown()
        home.close()
        os.environ.pop("OBSIDIAN_AGENT_API_PORT", None)


def item_place():
    step("network places and mounts")
    home = Home("place")
    try:
        home.data(protocol.OP_LOCATION_SET, {"name": "nas", "host": "192.0.2.4", "share": "Data", "user": "me", "password": "secret-word"})
        listed = home.data(protocol.OP_LOCATION_LIST)["locationList"]
        check(listed == [{"name": "nas", "host": "192.0.2.4", "share": "Data", "user": "me"}] and "secret-word" not in json.dumps(home.data(protocol.OP_AGENT_INFO)), "a place is answered without its password, anywhere")
        home.data(protocol.OP_LOCATION_SET, {"name": "nas", "host": "192.0.2.4", "share": "Data", "user": "me2"})
        check(home.agent.config.location_get("nas")["password"] == "secret-word", "set again without a password: it keeps the one it had")
        capability = home.data(protocol.OP_MOUNT_LIST)["capability"]
        answer = home.op(protocol.OP_MOUNT_ADD, {"name": "nas-data", "location": "nas"})
        if capability["isSupported"]:
            check(answer["code"] != 0, f"a mount of a place that is not there fails, saying what mount answered: {answer.get('message', '')[:100]}")
        else:
            check(answer["code"] == -4 and answer["data"]["reason"] == "mountUnsupported" and answer["message"] == capability["why"], f"mounting where it cannot: refused, saying why ({capability['why']})")
        check(home.op(protocol.OP_MOUNT_ADD, {"name": "../x", "location": "nas"})["code"] == -1, "the name of a mount is the name of a folder: nothing else")
        check(home.op(protocol.OP_VAULT_BIND, {"vault": {"vaultId": "v2", "name": "x", "access": {"kind": "smb", "location": "nowhere", "path": ""}}})["code"] == -3, "a vault on a place the agent does not know is refused when it is bound")
        check(home.op(protocol.OP_DIR_LIST, {"access": {"kind": "mount", "path": str(home.dir)}, "path": "../.."})["code"] == -1, "a path never leaves the folder it is of")
        home.data(protocol.OP_LOCATION_REMOVE, {"name": "nas"})
        check(home.data(protocol.OP_LOCATION_LIST)["locationList"] == [], "a place removed")
    finally:
        home.close()


def clean_run(dir_agent, *args, env_extra=None):
    return subprocess.run(["bash", str(DIR_SELF / "script-host" / "agent-clean.sh"), "--dir", str(dir_agent)] + list(args), capture_output=True, text=True, env=dict(os.environ, **(env_extra or {})))


def agent_folder_make(name):
    """a folder as an agent leaves it on its machine (process mode)."""
    dir_agent = Path(os.path.realpath(home_make(name))) / "obsidian-remote-agent"
    (dir_agent / "data" / "state").mkdir(parents=True)
    (dir_agent / "mnt" / "nas-data").mkdir(parents=True)
    (dir_agent / "agent.env").write_text("RUN_MODE=process\nNAME=obsidian-remote-agent-test-clean\nPORT=45999\nMOUNT_ALLOWED=0\n")
    (dir_agent / "data" / "agent.yaml").write_text("agent: {}\n")
    (dir_agent / "data" / "state" / "cache.sqlite").write_bytes(b"x" * 1000)
    return dir_agent


def item_clean():
    step("agent-clean.sh: the agent removed whole, never what is mounted in it")
    dir_agent = agent_folder_make("clean")
    try:
        answer = clean_run(dir_agent, "--dry-run")
        check(answer.returncode == 0 and "dry run" in answer.stdout and (dir_agent / "data" / "agent.yaml").exists(), "--dry-run says what it would remove and removes nothing")
        point = str(dir_agent / "mnt" / "nas-data")
        answer = clean_run(dir_agent, "--yes", env_extra={"OBSIDIAN_AGENT_CLEAN_TEST_MOUNTED": point})
        check(answer.returncode == 3 and "NOTHING WAS DELETED" in answer.stderr and (dir_agent / "data" / "agent.yaml").exists(), "something still mounted in its folder: it stops, deleting nothing")
        answer = clean_run(dir_agent.parent, "--yes")
        check(answer.returncode == 1 and "holds no agent" in answer.stderr and dir_agent.exists(), "a folder that holds no agent is refused")
        answer = clean_run(dir_agent, "--yes")
        check(answer.returncode == 0 and not dir_agent.exists(), f"otherwise its folder is deleted whole ({answer.stdout.strip().splitlines()[-1] if answer.stdout.strip() else answer.stderr.strip()})")
    finally:
        shutil.rmtree(dir_agent.parent, ignore_errors=True)


# ------------------------------------------------------------------ container

def item_container():
    """the image built, the items run in it on python 3.12; agent-clean.sh on a real mount of linux."""
    step("the image of the agent built (python 3.12, linux)")
    sys.path.insert(0, str(DIR_SELF))
    from agent_send import bundle_write

    image = "obsidian-remote-agent-test"
    folder = bundle_write("test-image", {"host": {"run_mode": "container", "container_name": image, "is_mount_allowed": True}, "api_port": 45999})
    answer = subprocess.run(["docker", "build", "--quiet", "-t", image, "-f", str(folder / "Dockerfile"), str(folder)], capture_output=True, text=True)
    check(answer.returncode == 0, f"docker build: {answer.stderr.strip()[-300:] or 'built'}")
    shutil.rmtree(folder, ignore_errors=True)
    try:
        step("the items of this test, run in the image")
        answer = subprocess.run(["docker", "run", "--rm", "-v", f"{DIR_PROJECT}:/p:ro", "-w", "/p", image, "sh", "-c",
                                 "cp -r /p/agent /p/protocol /tmp/ && cd /tmp && PYTHONDONTWRITEBYTECODE=1 python3 agent/test.py parse scan rescan search stage refresh adopt task api place clean"], capture_output=True, text=True)
        last = (answer.stdout.strip().splitlines() or [""])[-1]
        check(answer.returncode == 0, f"in python 3.12 on linux: {last}" + ("" if answer.returncode == 0 else "\n" + answer.stdout[-2000:] + answer.stderr[-1500:]))
        check(subprocess.run(["docker", "run", "--rm", image, "sh", "-c", "command -v mount.cifs && python3 -c 'import whoosh, boto3, yaml, smbclient'"], capture_output=True).returncode == 0, "the image has mount.cifs, whoosh, boto3, yaml and smbprotocol")

        step("agent-clean.sh on linux, with a share really mounted in the folder of the agent")
        script = r"""
set -e
mkdir -p /nas/Note && echo '# a note of the vault' > /nas/Note/keep.md
A=/home/u/project/.cache/obsidian-remote-agent
mkdir -p $A/data/state $A/mnt/nas-data && cp /src/agent-clean.sh $A/
printf 'RUN_MODE=process\nNAME=obsidian-remote-agent-x\nPORT=1\n' > $A/agent.env
echo 'agent: {}' > $A/data/agent.yaml
mount --bind /nas $A/mnt/nas-data
ls $A/mnt/nas-data/Note/keep.md >/dev/null
set +e
OBSIDIAN_AGENT_CLEAN_TEST_MOUNTED=$A/mnt/nas-data/x $A/agent-clean.sh --yes >/dev/null 2>&1; echo "held=$?"
[ -f /nas/Note/keep.md ] && [ -f $A/data/agent.yaml ] && echo "kept-while-held=yes"
mountpoint -q $A/mnt/nas-data || mount --bind /nas $A/mnt/nas-data
$A/agent-clean.sh --yes > /tmp/out 2>&1; echo "clean=$?"
grep -q "unmounted: $A/mnt/nas-data" /tmp/out && echo "unmounted-first=yes"
[ -f /nas/Note/keep.md ] && echo "note-kept=yes"
[ -e $A ] || echo "agent-gone=yes"
"""
        answer = subprocess.run(["docker", "run", "--rm", "--privileged", "-v", f"{DIR_SELF / 'script-host'}:/src:ro", image, "bash", "-c", script], capture_output=True, text=True)
        out = answer.stdout
        check("held=3" in out and "kept-while-held=yes" in out, "a mount it cannot take off: it stops, nothing deleted")
        check("clean=0" in out and "unmounted-first=yes" in out and "agent-gone=yes" in out, "otherwise the share is unmounted first, then the folder deleted")
        check("note-kept=yes" in out, f"THE NOTES ON THE SHARE ARE UNTOUCHED ({out.strip()})")
    finally:
        subprocess.run(["docker", "image", "rm", image], capture_output=True)


# ---------------------------------------------------------------------- speed

WORD_LIST = ["notes", "plan", "reading", "server", "idea", "draft", "meeting", "研究", "学习", "笔记", "数学", "物理", "がくしゅう", "メモ", "設計", "log", "project", "music"]


def speed_vault_write(dir_vault, count):
    """count files: about seven in ten notes of 1-3 KB with links to other notes, the rest
    pictures and pdfs; folders of about fifteen, three deep; names in three scripts."""
    rng = random.Random(7)
    folder_list = [""]
    while len(folder_list) * 15 < count:
        parent = rng.choice(folder_list)
        if parent.count("/") >= 3:
            continue
        folder_list.append(f"{parent}/{rng.choice(WORD_LIST)}-{len(folder_list)}".lstrip("/"))
    name_list = []
    for index in range(count):
        folder = folder_list[index % len(folder_list)]
        stem = f"{rng.choice(WORD_LIST)} {rng.choice(WORD_LIST)} {index}"
        name_list.append((folder, stem, "note" if rng.random() < 0.7 else rng.choice(["png", "pdf"])))
    note_stem_list = [stem for _folder, stem, kind in name_list if kind == "note"]
    for folder, stem, kind in name_list:
        path = dir_vault / folder / (f"{stem}.md" if kind == "note" else f"{stem}.{kind}")
        path.parent.mkdir(parents=True, exist_ok=True)
        if kind != "note":
            path.write_bytes(PNG)
            continue
        line_list = [f"# {stem}", ""]
        for _ in range(rng.randint(15, 45)):
            words = " ".join(rng.choice(WORD_LIST) for _ in range(rng.randint(6, 14)))
            if rng.random() < 0.15:
                words += f" [[{rng.choice(note_stem_list)}]]"
            line_list.append(words)
        path.write_text("\n".join(line_list) + "\n", encoding="utf-8")


class TableSlow(TableCounting):
    """a table that answers as slowly as dynamodb from home: about 25 ms a call."""

    def batch_put(self, row_list):
        time.sleep(0.025)
        super().batch_put(row_list)

    def batch_delete(self, key_list):
        time.sleep(0.025)
        super().batch_delete(key_list)


class BucketSlow(BucketMemory):
    def put(self, key, data, content_type="application/octet-stream", content_encoding=None):
        time.sleep(0.03)
        super().put(key, data, content_type, content_encoding)


def item_speed(count):
    from agent_index import KIND_PATH, VaultIndex
    from remote_protocol import text_key

    step(f"a vault of {count} files, on a table and a bucket as slow as AWS from home (25 / 30 ms a call)")
    home = Home("speed", table=TableSlow(), bucket=BucketSlow())
    try:
        time_start = time.time()
        speed_vault_write(home.dir_vault, count)
        print(f"  the vault written in {time.time() - time_start:.1f} s")
        home.bind({"scanIntervalMin": 0})
        time_start = time.time()
        state = home.scan(is_full=True)
        total = time.time() - time_start
        scan, count_found = state["scan"], state["count"]
        print(f"  first scan:  {total:.1f} s  {count_found['file']} files ({count_found['note']} notes), {count_found['dir']} folders, {count_found['link']} links, {scan['rowTotal']} rows")
        print(f"               stages (ms): {json.dumps(scan['stageMs'])}")
        time_start = time.time()
        state = home.scan()
        print(f"  second scan, nothing changed: {time.time() - time_start:.1f} s  stages (ms): {json.dumps(state['scan']['stageMs'])}")
        for query, mode in (("ab", "path"), ("学习 1", "path"), ("ing/draft", "path"), ("meeting music", "content"), ("数学 物理 设计", "content")):
            time_start = time.time()
            found = home.data(protocol.OP_FILE_SEARCH, {"vaultId": VAULT_ID, "query": query, "mode": mode, "limit": 50})
            print(f"  search {mode:<7} {query!r:<20} {(time.time() - time_start) * 1000:6.0f} ms  {len(found['hitList'])} hit(s){' and more' if found['isMore'] else ''}")
        step("the index of paths written by one process, and by a process per shard")
        doc_list = [(row["file_id"], text_key(row["path"])) for row in home.agent.store.file_list(VAULT_ID)]
        for shard_count in (1, 4):
            dir_index = home.dir / f"index-{shard_count}"
            index = VaultIndex(dir_index, shard_count=shard_count)
            time_start = time.time()
            index.update(KIND_PATH, doc_list)
            print(f"  {shard_count} shard(s): {len(doc_list)} paths in {time.time() - time_start:.1f} s")
    finally:
        home.close()


# ----------------------------------------------------------------------- main

ITEM_BY_NAME = {
    "parse": item_parse, "scan": item_scan, "rescan": item_rescan, "search": item_search, "stage": item_stage, "refresh": item_refresh, "cache": item_cache,
    "link-edit": item_link_edit, "move": item_move, "write": item_write,
    "adopt": item_adopt, "task": item_task, "api": item_api, "place": item_place, "clean": item_clean,
}


def main():
    args = sys.argv[1:]
    try:
        import whoosh  # noqa: F401
    except ImportError:
        print("this python has no whoosh: run with the .venv of the project (.venv/bin/python local/agent/test.py)", file=sys.stderr)
        return 2
    if args and args[0] == "speed":
        item_speed(int(args[1]) if len(args) > 1 else 30000)
        return 0
    name_list = args or list(ITEM_BY_NAME)
    try:
        for name in name_list:
            if name == "container":
                item_container()
            elif name in ITEM_BY_NAME:
                ITEM_BY_NAME[name]()
            else:
                print(f"no item {name}: {', '.join(list(ITEM_BY_NAME) + ['container', 'speed'])}", file=sys.stderr)
                return 2
    except TestFail as error:
        print(f"\nFAILED: {error}")
        return 1
    print(f"\nall {CHECK_COUNT[0]} checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
