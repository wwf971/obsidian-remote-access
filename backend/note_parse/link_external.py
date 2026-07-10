from __future__ import annotations

from note_parse.md_parse import (
    MARKDOWN_IMAGE_RE,
    MARKDOWN_LINK_RE,
    _to_text,
    is_target_external,
    markdown_target_normalize,
)


def build_links_external(text: str):
    links_external = []
    keys_seen = set()

    for link_text, url in extract_external_targets(text):
        key = (link_text, url)
        if key in keys_seen:
            continue
        keys_seen.add(key)
        links_external.append({"linkText": link_text, "url": url})

    return links_external


def extract_external_targets(text: str):
    for label, target in MARKDOWN_LINK_RE.findall(text or ""):
        target_text = markdown_target_normalize(target)
        if not target_text or not is_target_external(target_text):
            continue
        link_text = _to_text(label) or target_text
        yield link_text, target_text

    for label, target in MARKDOWN_IMAGE_RE.findall(text or ""):
        target_text = markdown_target_normalize(target)
        if not target_text or not is_target_external(target_text):
            continue
        link_text = _to_text(label) or target_text
        yield link_text, target_text
