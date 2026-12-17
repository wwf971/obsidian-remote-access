# a sample vault for the stack of this machine (local_serve.py --seed) and the tests: a
# few dozen notes with what a real vault has. wiki links by name and by path, aliases,
# links to headings, embeds of a picture and of a note, markdown links, an external link,
# a link whose target is not there, folders with Chinese and Japanese names, tags, a
# table, code, math, a long note, files that are no notes, and what a scan leaves out
# (.obsidian, .trash).
#
#   vault_tree_build() -> { path: text | bytes }     paths as remote_protocol keeps them
#   vault_write(folder)                               the same, as files below a folder

import struct
import zlib
from pathlib import Path


def png_build(width=96, height=64, color=(64, 132, 214)):
    """a small png of one color with a lighter band: bytes a browser draws."""
    row_list = []
    for y in range(height):
        pixel = bytes(color if (y // 8) % 2 == 0 else tuple(min(255, part + 60) for part in color))
        row_list.append(b"\x00" + pixel * width)

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(b"".join(row_list))) + chunk(b"IEND", b"")


NOTE_BY_PATH = {
    "Welcome.md": """# Welcome

This vault is a sample: what a real one holds, small enough to read at a glance.

- Start at the [[Reading list]] or at [[Projects/Home server|the home server project]].
- The daily notes are in [[Daily/2026-12-12]] and [[Daily/2026-12-13]].
- Notes in other languages: [[研究/机器学习笔记]], [[日本語/読書メモ]].
- A note that does not exist yet: [[Ideas for 2027]].

![[attachments/diagram.png]]

#index #sample
""",
    "Reading list.md": """---
tags: [reading, list]
---
# Reading list

| title | state | note |
| --- | --- | --- |
| The Pragmatic Programmer | read | [[Books/The Pragmatic Programmer]] |
| Designing Data-Intensive Applications | reading | [[Books/Designing Data-Intensive Applications#Chapter 3]] |
| 人月神话 | read | [[研究/人月神话]] |

See also [[Welcome]] and the [Obsidian help](https://help.obsidian.md/).
""",
    "Books/The Pragmatic Programmer.md": """# The Pragmatic Programmer

> Care about your craft.

- DRY: every piece of knowledge has a single representation. Compare [[Books/Designing Data-Intensive Applications]].
- Tracer bullets, see [[Projects/Home server#First steps]].

Back to the [[Reading list]].
""",
    "Books/Designing Data-Intensive Applications.md": """# Designing Data-Intensive Applications

## Chapter 1

Reliability, scalability, maintainability.

## Chapter 3

Storage and retrieval: log-structured merge trees and B-trees. An index answers a prefix, not a part in the middle: see [[Notes on search]].

```python
def lookup(index, key):
    return index.get(key)
```

Listed in the [[Reading list]].
""",
    "Notes on search.md": """# Notes on search

A table sorted by key finds `a/b...` and never `...a/b...`. For a part in the middle an n-gram index is kept:

$$ |grams(s)| = |s| - n + 1 $$

- path search: `a/b` finds `aa/bb`
- content search: char by char, up to a limit per note

Related: [[Books/Designing Data-Intensive Applications#Chapter 3|DDIA, chapter 3]], [[Projects/Home server]].

==Highlighted==: the agent searches, the table lists.
""",
    "Projects/Home server.md": """# Home server

A small machine at home: a NAS beside it, containers on it.

## First steps

1. [x] install docker
2. [x] mount the share
3. [ ] back up the vault ([[Projects/Backup plan]])

## Notes

- the share is `//nas/Data`
- see [[Notes on search]] for how notes are found
- the plan in pictures: ![[attachments/diagram.png]]
- [the manual](../attachments/manual.txt)
""",
    "Projects/Backup plan.md": """# Backup plan

Weekly: the vault to a second disk. Monthly: off site.

Part of [[Projects/Home server]]. Written on [[Daily/2026-12-12]].
""",
    "Daily/2026-12-12.md": """# 2026-12-12

- wrote the [[Projects/Backup plan]]
- read a chapter of [[Books/Designing Data-Intensive Applications]]
- tomorrow: [[Daily/2026-12-13]]
""",
    "Daily/2026-12-13.md": """# 2026-12-13

- yesterday: [[Daily/2026-12-12]]
- 读了 [[研究/机器学习笔记]]
- 『[[日本語/読書メモ]]』を書いた

#daily
""",
    "研究/机器学习笔记.md": """# 机器学习笔记

## 监督学习

线性回归、逻辑回归、支持向量机。参见 [[研究/深度学习/反向传播]]。

## 强化学习

策略梯度与价值函数。相关阅读：[[Reading list]]。

#研究 #机器学习
""",
    "研究/深度学习/反向传播.md": """# 反向传播

链式法则：$\\frac{\\partial L}{\\partial w} = \\frac{\\partial L}{\\partial y} \\cdot \\frac{\\partial y}{\\partial w}$

回到 [[机器学习笔记]]。
""",
    "研究/人月神话.md": """# 人月神话

向进度落后的项目增加人手，只会使进度更加落后。

来自 [[Reading list]]。
""",
    "日本語/読書メモ.md": """# 読書メモ

## 吾輩は猫である

吾輩は猫である。名前はまだ無い。

- 関連: [[日本語/旅行/京都]]
- 英語のメモ: [[Welcome]]
""",
    "日本語/旅行/京都.md": """# 京都

朝は寺、夕方は川。

![[attachments/diagram.png|200]]

[[読書メモ]] に戻る。
""",
    "Templates/Daily note.md": """# {{date}}

-
""",
}


ZETTEL_COUNT = 20


def note_long_build():
    line_list = ["# A long note", "", "A note long enough to scroll, with a heading every few paragraphs.", ""]
    for index in range(1, 61):
        if index % 10 == 1:
            line_list += [f"## Part {index // 10 + 1}", ""]
        line_list += [f"Paragraph {index}. The quick brown fox jumps over the lazy dog; a needle-{index:03d} hides in this line. See [[Welcome]] when lost.", ""]
    return "\n".join(line_list)


def vault_tree_build():
    tree = dict(NOTE_BY_PATH)
    tree["A long note.md"] = note_long_build()
    # a chain of small notes: each names the one before and the one after
    for index in range(1, ZETTEL_COUNT + 1):
        near_list = [f"[[Zettel/Zettel {one:02d}]]" for one in (index - 1, index + 1) if 1 <= one <= ZETTEL_COUNT]
        tree[f"Zettel/Zettel {index:02d}.md"] = f"# Zettel {index:02d}\n\nA small thought, number {index}.\n\n- near: {', '.join(near_list)}\n- up: [[Welcome]]\n"
    tree["attachments/diagram.png"] = png_build()
    tree["attachments/manual.txt"] = "The manual: plug it in.\n"
    tree["attachments/scan 2026.pdf"] = b"%PDF-1.4\n% a stand-in for a pdf\n"
    # what a scan leaves out
    tree[".obsidian/app.json"] = "{}\n"
    tree[".trash/Old note.md"] = "# Old note\n"
    return tree


def vault_write(folder):
    folder = Path(folder)
    for path, content in vault_tree_build().items():
        target = folder / path
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            target.write_bytes(content)
        else:
            target.write_text(content, encoding="utf-8")
    return folder


def vault_tree_scanned_build():
    """the sample as a scan sees it: without what is left out."""
    return {path: content for path, content in vault_tree_build().items() if not path.startswith((".obsidian/", ".trash/"))}
