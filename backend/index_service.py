from __future__ import annotations

from contextlib import closing
from typing import Any

from db import require_random_id, run_in_transaction
from es_service import delete_es_doc, ensure_index, upsert_es_doc
from note_parse.md_parse import parse_markdown_note
from obj_service import get_obj, mark_index_done, mark_index_failed
from path_service import compute_vault_path_from_obj_id


def _to_text(value: Any):
    return str(value or "").strip()


def _attach_note_links(obj: dict[str, Any], text: str, vault_path: str, index_mode: str = "full"):
    is_dir = obj.get("isDir") is True
    is_binary = obj.get("isBinary") is True
    is_path_only = _to_text(index_mode) == "pathOnly"
    if is_dir or is_binary or is_path_only or not text:
        return {**obj, "linksVault": [], "linksExternal": []}
    links = parse_markdown_note(_to_text(obj.get("vaultId")), vault_path, text)
    return {**obj, **links}


def process_obj_index(body: dict[str, Any]):
    obj_id = require_random_id(body.get("objId"), "objId")
    obj = get_obj(obj_id, is_attach_path=False)
    if not obj:
        raise RuntimeError("obj not found")

    claim_version_raw = body.get("claimVersion")
    claim_version = int(claim_version_raw) if claim_version_raw is not None else None
    text = str(body.get("text") or "")
    vault_path = _to_text(body.get("vaultPath")) or compute_vault_path_from_obj_id(obj_id)
    index_mode = "pathOnly" if _to_text(body.get("indexMode")) == "pathOnly" else "full"

    try:
        ensure_index()
        obj_version = int(obj.get("objVersion") or 0)
        if obj.get("isDeleted") is True:
            result = delete_es_doc(obj_id, obj_version)
        else:
            obj_for_es = _attach_note_links(obj, text, vault_path, index_mode)
            result = upsert_es_doc(obj_for_es, obj.get("tagsId") or [], text, vault_path, index_mode)

        def action(db):
            with closing(db.cursor()) as cursor:
                mark_index_done(cursor, obj_id, obj_version, claim_version)
            return result

        return run_in_transaction(action)
    except Exception as error:
        mark_index_failed(obj_id, str(error))
        raise
