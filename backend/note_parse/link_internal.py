from __future__ import annotations

from note_parse.md_parse import (
    MARKDOWN_IMAGE_RE,
    MARKDOWN_LINK_RE,
    WIKI_EMBED_RE,
    WIKI_LINK_RE,
    file_part_for_lookup,
    is_target_external,
    markdown_target_normalize,
    wiki_link_text_parse,
)
from path_service import find_obj_id_by_vault_path, format_vault_path, parse_vault_path_for_lookup


def build_links_vault(vault_id: str, note_vault_path: str, text: str):
    links_vault = []

    for link_item in extract_vault_targets(text):
        link_text = link_item["linkText"]
        target_path = link_item["targetPath"]
        resolved_path = resolve_link_target_to_vault_path(note_vault_path, target_path)
        obj_id = lookup_obj_id_for_vault_path(vault_id, resolved_path)
        path_for_link = resolve_markdown_note_path(vault_id, resolved_path)
        if not obj_id:
            continue
        links_vault.append(
            {
                "linkText": link_text,
                "targetPath": path_for_link or resolved_path,
                "objId": obj_id,
                "lineNo": link_item["lineNo"],
                "lineText": link_item["lineText"],
            }
        )

    return links_vault


def extract_vault_targets(text: str):
    for line_no, line_text in enumerate(str(text or "").splitlines(), start=1):
        for match in WIKI_LINK_RE.finditer(line_text):
            link_text = wiki_link_text_parse(match.group(1))
            if link_text:
                yield build_link_item(link_text, link_text, line_no, line_text)

        for match in WIKI_EMBED_RE.finditer(line_text):
            link_text = wiki_link_text_parse(match.group(1))
            if link_text:
                yield build_link_item(link_text, link_text, line_no, line_text)

        for match in MARKDOWN_LINK_RE.finditer(line_text):
            target_text = markdown_target_normalize(match.group(2))
            if not target_text or is_target_external(target_text):
                continue
            yield build_link_item(target_text, target_text, line_no, line_text)

        for match in MARKDOWN_IMAGE_RE.finditer(line_text):
            target_text = markdown_target_normalize(match.group(2))
            if not target_text or is_target_external(target_text):
                continue
            yield build_link_item(target_text, target_text, line_no, line_text)


def build_link_item(link_text: str, target_path: str, line_no: int, line_text: str):
    return {
        "linkText": link_text,
        "targetPath": target_path,
        "lineNo": line_no,
        "lineText": line_text,
    }


def lookup_obj_id_for_vault_path(vault_id: str, vault_path: str):
    if not vault_path:
        return None

    obj_id = find_obj_id_by_vault_path(vault_id, vault_path)
    if obj_id:
        return obj_id

    leaf_name = vault_path.rstrip("/").split("/")[-1] if vault_path != "/" else ""
    if leaf_name and "." not in leaf_name:
        obj_id = find_obj_id_by_vault_path(vault_id, f"{vault_path.rstrip('/')}.md")
        if obj_id:
            return obj_id

    return None


def resolve_markdown_note_path(vault_id: str, vault_path: str):
    if not vault_path:
        return ""
    obj_id = find_obj_id_by_vault_path(vault_id, vault_path)
    if obj_id:
        return vault_path
    leaf_name = vault_path.rstrip("/").split("/")[-1] if vault_path != "/" else ""
    if leaf_name and "." not in leaf_name:
        path_with_suffix = f"{vault_path.rstrip('/')}.md"
        obj_id = find_obj_id_by_vault_path(vault_id, path_with_suffix)
        if obj_id:
            return path_with_suffix
    return vault_path


def resolve_link_target_to_vault_path(note_vault_path: str, link_target: str):
    target = file_part_for_lookup(link_target)
    if not target:
        return ""

    target = target.replace("\\", "/")
    if target.startswith("/"):
        segments = [part for part in target.strip("/").split("/") if part]
        return format_vault_path(segments, False)

    note_segments, is_note_dir = parse_vault_path_for_lookup(note_vault_path)
    if is_note_dir:
        folder_segments = note_segments
    else:
        folder_segments = note_segments[:-1] if note_segments else []

    segments_base = list(folder_segments)
    for part in target.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if segments_base:
                segments_base.pop()
            continue
        segments_base.append(part)

    if not segments_base:
        return ""
    return format_vault_path(segments_base, False)
