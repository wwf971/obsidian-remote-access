from __future__ import annotations

import re
from typing import Any
from urllib.parse import unquote


WIKI_LINK_RE = re.compile(r"(?<!!)\[\[([^\]]+)\]\]")
WIKI_EMBED_RE = re.compile(r"!\[\[([^\]]+)\]\]")
MARKDOWN_LINK_RE = re.compile(r"(?<!!)\[([^\]]*)\]\(([^)]+)\)")
MARKDOWN_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")
URL_EXTERNAL_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")


def _to_text(value: Any):
    return str(value or "").strip()


def wiki_link_text_parse(inner: str):
    text = _to_text(inner)
    if not text:
        return ""
    if "|" in text:
        text = text.split("|", 1)[0].strip()
    return text


def markdown_target_normalize(target: str):
    text = unquote(_to_text(target))
    if not text:
        return ""
    if text.startswith("<") and text.endswith(">"):
        text = text[1:-1].strip()
    return text


def is_target_external(target: str):
    text = _to_text(target)
    if not text:
        return False
    if text.startswith("#"):
        return False
    if text.startswith("//"):
        return True
    return URL_EXTERNAL_RE.match(text) is not None


def file_part_for_lookup(link_target: str):
    text = _to_text(link_target)
    if not text:
        return ""
    return re.split(r"[#^]", text, maxsplit=1)[0].strip()


def parse_markdown_note(vault_id: str, note_vault_path: str, text: str):
    from note_parse.link_external import build_links_external
    from note_parse.link_internal import build_links_vault

    vault_id_text = _to_text(vault_id)
    if not vault_id_text:
        raise RuntimeError("vaultId is required")

    return {
        "linksVault": build_links_vault(vault_id_text, note_vault_path, text),
        "linksExternal": build_links_external(text),
    }
