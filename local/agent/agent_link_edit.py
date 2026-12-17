# a link written anew when the file it names moves (or the note it is written in moves). pure: no
# file is read here; a link and two places in, its new target out. design:
# ../doc/obsidian-remote-agent.md#moving-a-file, ../doc/obsidian-remote-data.md#moving-a-file
#
# START READING HERE:
#
#   raw_new_get(raw, src_path, dst_id, dst_path, dst_kind, resolver) -> the new target | None
#       raw         the target as written and read (agent_parse: file part, then #heading; decoded)
#       src_path    where the note holding the link lies once the move is done
#       dst_id, dst_path    the file the link names, and where it lies once the move is done
#       resolver    a LinkResolver of the vault once the move is done
#       None: the link still finds the file as it is written (a name alone, the name kept): nothing to write
#
#   written_new_get(written, link_kind, raw_new) -> what replaces the target in its line
#       written     the target as it stands in the line (agent_parse: targetStart, targetEnd)
#
#   text_edit(text, edit_list) -> the text with each edit made, nothing else touched
#
# A LINK KEEPS THE STYLE IT WAS WRITTEN IN (as Obsidian writes a link anew when a file moves):
#
#   style        written          written anew
#   name         Note             the new name; a path from the root where the name alone would find
#                                 another file (Obsidian's "shortest path when possible")
#   path         a/Note           the new path from the root
#   relative     ./x  ../a/Note   the path from the folder of the note, ./ or ../ in front
#   absolute     /a/Note          / and the new path from the root
#
#   a note named without its .md keeps being named so; #heading and #^block are kept as written; a
#   markdown link keeps <…> when it had them, is percent-encoded as it was (a space is %20 where it
#   has no <…>).

import posixpath
import re
from urllib.parse import quote, unquote

from agent_parse import NOTE_SUFFIX, target_file_part
from remote_protocol import KIND_NOTE, LINK_KIND_MARKDOWN, LINK_KIND_MARKDOWN_IMAGE, path_name

STYLE_NAME = "name"
STYLE_PATH = "path"
STYLE_RELATIVE = "relative"
STYLE_ABSOLUTE = "absolute"

# a percent-encoding of a byte that is no ascii: the whole target was encoded (not only its spaces)
ENCODED_WIDE_RE = re.compile(r"%[89A-Fa-f][0-9A-Fa-f]")


def style_of(file_part):
    if file_part.startswith("/"):
        return STYLE_ABSOLUTE
    if file_part.startswith("./") or file_part.startswith("../"):
        return STYLE_RELATIVE
    if "/" in file_part:
        return STYLE_PATH
    return STYLE_NAME


def fragment_of(raw):
    """the #heading or #^block part of a target as written ('' for none), with its #."""
    text = str(raw or "")
    index = text.find("#")
    return text[index:] if index >= 0 else ""


def suffix_drop(path, is_suffix_written, dst_kind):
    """a note named without its .md keeps being named so."""
    if dst_kind == KIND_NOTE and not is_suffix_written and path.lower().endswith(NOTE_SUFFIX):
        return path[:-len(NOTE_SUFFIX)]
    return path


def relative_of(src_path, dst_path):
    """the path from the folder of the note to the file: ./b, ../a/b."""
    folder = posixpath.dirname(src_path)
    found = posixpath.relpath(dst_path, folder or ".")
    return found if found.startswith("../") else "./" + found


def file_part_new_get(file_part, src_path, dst_id, dst_path, dst_kind, resolver):
    """the part of the target that names the file, written anew in its style."""
    is_suffix_written = file_part.lower().endswith(NOTE_SUFFIX)
    style = style_of(file_part)
    if style == STYLE_ABSOLUTE:
        return "/" + suffix_drop(dst_path, is_suffix_written, dst_kind)
    if style == STYLE_RELATIVE:
        return suffix_drop(relative_of(src_path, dst_path), is_suffix_written, dst_kind)
    if style == STYLE_NAME:
        name = suffix_drop(path_name(dst_path), is_suffix_written, dst_kind)
        if resolver.resolve(src_path, name) == dst_id:
            return name
    # a path from the root: written so, or a name that would find another file
    return suffix_drop(dst_path, is_suffix_written, dst_kind)


def raw_new_get(raw, src_path, dst_id, dst_path, dst_kind, resolver):
    if resolver.resolve(src_path, raw) == dst_id:
        return None
    file_part = target_file_part(raw).replace("\\", "/")
    return file_part_new_get(file_part, src_path, dst_id, dst_path, dst_kind, resolver) + fragment_of(raw)


def written_new_get(written, link_kind, raw_new):
    """what replaces the target in its line. a wiki link: its file part (its #heading and |alias stand
    outside what is replaced). a markdown link: its whole target, written as it was written."""
    file_new = target_file_part(raw_new)
    if link_kind not in (LINK_KIND_MARKDOWN, LINK_KIND_MARKDOWN_IMAGE):
        return file_new
    text = str(written or "")
    is_bracketed = text.startswith("<") and text.endswith(">")
    inner = text[1:-1] if is_bracketed else text
    index = inner.find("#")
    fragment = inner[index:] if index >= 0 else ""
    file_written = inner[:index] if index >= 0 else inner
    if is_bracketed:
        return f"<{file_new}{fragment}>"
    if ENCODED_WIDE_RE.search(file_written):
        encoded = quote(file_new, safe="/")
    elif file_written != unquote(file_written) or " " in file_new:
        # spaces were encoded (or must be: a markdown target without <…> holds no space)
        encoded = file_new.replace("%", "%25").replace(" ", "%20")
    else:
        encoded = file_new
    return encoded + fragment


def text_edit(text, edit_list):
    """-> (the text with the edits made, the edits not made). an edit: { line (from 1), start, end,
    written (what must stand there now), new }. a line keeps its \\r; an edit whose place no longer
    holds what it expects is not made."""
    line_list = str(text).split("\n")
    edit_by_line = {}
    for edit in edit_list:
        edit_by_line.setdefault(int(edit["line"]), []).append(edit)
    failed_list = []
    for line_number, edit_line_list in edit_by_line.items():
        index = line_number - 1
        if index < 0 or index >= len(line_list):
            failed_list.extend(edit_line_list)
            continue
        line = line_list[index]
        # from the right, so the places of the edits to the left stay
        for edit in sorted(edit_line_list, key=lambda one: one["start"], reverse=True):
            if line[edit["start"]:edit["end"]] != edit["written"]:
                failed_list.append(edit)
                continue
            line = line[:edit["start"]] + edit["new"] + line[edit["end"]:]
        line_list[index] = line
    return "\n".join(line_list), failed_list
