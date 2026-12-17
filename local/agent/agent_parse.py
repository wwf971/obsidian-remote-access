# a note parsed, and the target of a link found. no file is read here, nothing is kept:
# text in, links out; names in, a file out.
#
# START READING HERE:
#
#   note_parse(text) -> [{ raw, alias, linkKind, line, context, targetStart, targetEnd }]   the links
#       written in a note, in the order of its text. wiki links [[a|b]], embeds ![[a]], markdown links
#       [t](a) and images ![t](a). not a link: an address of the web (https:, mailto:, //host), a target
#       that is only #heading (the note itself), anything inside a code block or inline code.
#       targetStart, targetEnd: where in its line (as written, characters) the part stands that names
#       the file, what a link written anew replaces (agent_link_edit.py): of a wiki link its target
#       without #heading and |alias; of a markdown link its whole target as written (<…>, %20, #part)
#
#   LinkResolver(file_list).resolve(note_path, raw) -> fileId | ""      as obsidian does:
#       the #heading / #^block of a target is no part of the file's name
#       "/a/b"         from the root of the vault, and nowhere else
#       otherwise      the path from the root  ->  relative to the folder of the note (./ ../)
#                      ->  by its name anywhere in the vault ("b", or "a/b": a path ending so)
#       a name is found whatever its case and its unicode form; a target without a suffix is a
#       note ("b" is b.md). several files of one name: the one in the note's own folder, else the
#       shortest path. a folder is never the target of a link.

import re
from urllib.parse import unquote

from remote_protocol import (
    CONTEXT_LENGTH_MAX,
    KIND_DIR,
    LINK_KIND_EMBED,
    LINK_KIND_MARKDOWN,
    LINK_KIND_MARKDOWN_IMAGE,
    LINK_KIND_WIKI,
    name_ext,
    path_name,
    path_parent,
    text_key,
)

WIKI_RE = re.compile(r"(!?)\[\[([^\[\]\n]+?)\]\]")
MARKDOWN_RE = re.compile(r"(!?)\[([^\[\]\n]*)\]\(([^()\n]*(?:\([^()\n]*\)[^()\n]*)*)\)")
INLINE_CODE_RE = re.compile(r"(`+)(.+?)\1")
FENCE_RE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")
URL_EXTERNAL_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")
TITLE_RE = re.compile(r"""\s+("[^"]*"|'[^']*')\s*$""")
NOTE_SUFFIX = ".md"


def target_is_external(target):
    return target.startswith("//") or URL_EXTERNAL_RE.match(target) is not None


def markdown_target_read(inner):
    """what stands between the brackets of [t](...) -> the target: <a b.md>, a.md "title", a%20b.md."""
    text = inner.strip()
    if text.startswith("<") and ">" in text:
        return text[1:text.index(">")].strip()
    text = TITLE_RE.sub("", text).strip()
    # an address of the web is kept as written; a path of the vault may be percent-encoded
    return text if target_is_external(text) else unquote(text)


def wiki_file_span(inner, inner_start):
    """where the name of the file of a wiki link stands: its target before #heading and |alias (or \\| in
    a table), without the spaces around it -> (start, end) in the line."""
    bar = inner.find("|")
    end = len(inner) if bar < 0 else (bar - 1 if bar > 0 and inner[bar - 1] == "\\" else bar)
    segment = inner[:end]
    hash_index = segment.find("#")
    if hash_index >= 0:
        segment = segment[:hash_index]
    lead = len(segment) - len(segment.lstrip())
    return inner_start + lead, inner_start + len(segment.rstrip())


def markdown_target_span(inner, inner_start):
    """where the target of a markdown link stands as written: <a b.md> with its brackets, or a%20b.md#part
    without the title after it -> (start, end) in the line."""
    lead = len(inner) - len(inner.lstrip())
    text = inner.strip()
    if text.startswith("<") and ">" in text:
        return inner_start + lead, inner_start + lead + text.index(">") + 1
    target = TITLE_RE.sub("", text).strip()
    return inner_start + lead, inner_start + lead + len(target)


def note_parse(text):
    link_list = []
    fence = None
    for line_index, line in enumerate(str(text or "").split("\n")):
        found = FENCE_RE.match(line)
        if found:
            mark = found.group(1)
            if fence is None:
                fence = mark[0]
            elif mark[0] == fence:
                fence = None
            continue
        if fence is not None or "[" not in line:
            continue
        # inline code is blanked, so the places of what is left stay
        masked = INLINE_CODE_RE.sub(lambda one: " " * len(one.group(0)), line) if "`" in line else line
        context = line.strip()[:CONTEXT_LENGTH_MAX]
        found_list = []
        for one in WIKI_RE.finditer(masked):
            inner = one.group(2)
            # in a table the bar between target and alias is written \|
            target, _bar, alias = inner.replace("\\|", "|").partition("|")
            target = target.strip()
            if not target or target.startswith("#") or target.startswith("^"):
                continue
            start, end = wiki_file_span(inner, one.start(2))
            found_list.append((one.start(), {
                "raw": target, "alias": alias.strip(), "linkKind": LINK_KIND_EMBED if one.group(1) else LINK_KIND_WIKI, "targetStart": start, "targetEnd": end,
            }))
        for one in MARKDOWN_RE.finditer(masked):
            target = markdown_target_read(one.group(3))
            if not target or target.startswith("#") or target_is_external(target):
                continue
            start, end = markdown_target_span(one.group(3), one.start(3))
            found_list.append((one.start(), {
                "raw": target, "alias": one.group(2).strip(), "linkKind": LINK_KIND_MARKDOWN_IMAGE if one.group(1) else LINK_KIND_MARKDOWN, "targetStart": start, "targetEnd": end,
            }))
        for _start, link in sorted(found_list, key=lambda pair: pair[0]):
            link["line"] = line_index + 1
            link["context"] = context
            link_list.append(link)
    return link_list


def target_file_part(raw):
    """the target as written -> the part that names a file (without #heading, #^block)."""
    return str(raw or "").split("#", 1)[0].strip()


def path_join(folder, target):
    """a target relative to a folder -> a path from the root, or None when it leaves the vault."""
    part_list = [part for part in folder.split("/") if part]
    for part in target.replace("\\", "/").split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if not part_list:
                return None
            part_list.pop()
            continue
        part_list.append(part)
    return "/".join(part_list)


class LinkResolver:
    """file_list: every file of the vault as (file_id, path, kind). folders are left out."""

    def __init__(self, file_list):
        self.id_by_path_key = {}
        self.list_by_name_key = {}
        for file_id, path, kind in file_list:
            if kind == KIND_DIR:
                continue
            key = text_key(path)
            self.id_by_path_key.setdefault(key, file_id)
            self.list_by_name_key.setdefault(text_key(path_name(path)), []).append((key, file_id))

    def variant_list(self, target):
        """the names a target may mean: a target without a suffix is a note first."""
        if name_ext(path_name(target)) == "":
            return [target + NOTE_SUFFIX, target]
        return [target, target + NOTE_SUFFIX]

    def by_name_find(self, variant_key, folder_key):
        """a file whose path ends with the target: in the note's own folder first, else the shortest path."""
        name_key = variant_key.rsplit("/", 1)[-1]
        found_list = [
            (path_key, file_id) for path_key, file_id in self.list_by_name_key.get(name_key) or ()
            if path_key == variant_key or path_key.endswith("/" + variant_key)
        ]
        if not found_list:
            return ""
        own = (folder_key + "/" if folder_key else "") + variant_key
        return min(found_list, key=lambda pair: (pair[0] != own, pair[0].count("/"), len(pair[0]), pair[0]))[1]

    def resolve(self, note_path, raw):
        target = target_file_part(raw).replace("\\", "/")
        if not target:
            return ""
        folder = path_parent(note_path)
        if target.startswith("/"):
            for variant in self.variant_list(path_join("", target) or ""):
                found = self.id_by_path_key.get(text_key(variant))
                if found:
                    return found
            return ""
        variant_list = self.variant_list(target)
        is_relative = target.startswith("./") or target.startswith("../")
        # from the root (a target with ./ or ../ names a place relative to the note alone)
        for variant in [] if is_relative else variant_list:
            joined = path_join("", variant)
            found = self.id_by_path_key.get(text_key(joined)) if joined else None
            if found:
                return found
        # relative to the folder of the note
        for variant in variant_list:
            joined = path_join(folder, variant)
            found = self.id_by_path_key.get(text_key(joined)) if joined else None
            if found:
                return found
        # by its name anywhere (a target with ./ or ../ names a place, and is found there or not at all)
        if target.startswith("./") or target.startswith("../"):
            return ""
        folder_key = text_key(folder)
        for variant in variant_list:
            found = self.by_name_find(text_key(path_join("", variant) or ""), folder_key)
            if found:
                return found
        return ""
