from __future__ import annotations

from contextlib import closing
from typing import Any

from db import run_read


def _to_text(value: Any):
    return str(value or "").strip()


def normalize_smb_path(path_value: Any):
    text = _to_text(path_value).replace("\\", "/")
    while "//" in text:
        text = text.replace("//", "/")
    if not text.startswith("/"):
        text = f"/{text}"
    text = text.rstrip("/")
    return text or "/"


def format_vault_path(name_segments: list[str], is_dir: bool):
    segments = [_to_text(item).strip("/") for item in name_segments if _to_text(item).strip("/")]
    if not segments:
        return "/"
    path = "/" + "/".join(segments)
    if is_dir:
        return path.rstrip("/") + "/"
    return path


def vault_path_to_smb(path_root: str, vault_path: str):
    root = normalize_smb_path(path_root)
    text = _to_text(vault_path)
    if not text or text == "/":
        return root
    relative = text.strip("/")
    return normalize_smb_path(f"{root}/{relative}")


def smb_path_to_vault_path(path_root: str, smb_path: str, is_dir: bool):
    root = normalize_smb_path(path_root)
    full = normalize_smb_path(smb_path)
    if full == root:
        return "/"
    root_prefix = root.rstrip("/") + "/"
    if not full.startswith(root_prefix):
        raise RuntimeError(f"smb path {full} is not under vault pathRoot {root}")
    relative = full[len(root_prefix) :]
    segments = [part for part in relative.split("/") if part]
    return format_vault_path(segments, is_dir)


def parse_vault_path_for_lookup(vault_path: str):
    text = _to_text(vault_path)
    if not text or text == "/":
        return [], True
    is_dir = text.endswith("/")
    segments = [part for part in text.strip("/").split("/") if part]
    return segments, is_dir


OBJ_CHAIN_SQL = """
select
  objId as "objId",
  vaultId as "vaultId",
  parentObjId as "parentObjId",
  name as "name",
  isDir as "isDir",
  isDeleted as "isDeleted"
from obj
where objId = %s
"""


def _fetch_obj_row(cursor, obj_id: str):
    cursor.execute(OBJ_CHAIN_SQL, (obj_id,))
    return cursor.fetchone()


def compute_vault_path_from_obj_id(obj_id: str):
    if not _to_text(obj_id):
        return "/"

    def action(cursor):
        chain = []
        current_id = _to_text(obj_id)
        seen = set()
        while current_id:
            if current_id in seen:
                raise RuntimeError(f"parentObjId cycle at objId {current_id}")
            seen.add(current_id)
            row = _fetch_obj_row(cursor, current_id)
            if not row:
                raise RuntimeError(f"obj not found: {current_id}")
            if row.get("isDeleted") is True:
                raise RuntimeError(f"obj is deleted: {current_id}")
            chain.append(row)
            current_id = _to_text(row.get("parentObjId"))

        chain.reverse()
        segments = [_to_text(item.get("name")) for item in chain if _to_text(item.get("name"))]
        is_dir = chain[-1].get("isDir") is True if chain else False
        return format_vault_path(segments, is_dir)

    return run_read(action)


def find_obj_id_by_vault_path(vault_id: str, vault_path: str):
    from obj_service import get_obj_by_parent_name

    vault_id_text = _to_text(vault_id)
    segments, is_dir = parse_vault_path_for_lookup(vault_path)
    if not segments:
        return ""

    parent_obj_id = ""
    row = None
    for index, segment in enumerate(segments):
        row = get_obj_by_parent_name(vault_id_text, parent_obj_id, segment)
        if not row:
            return None
        is_segment_final = index == len(segments) - 1
        is_dir_expected = is_dir if is_segment_final else True
        if row.get("isDir") is not is_dir_expected:
            return None
        parent_obj_id = _to_text(row.get("objId"))
    return _to_text(row.get("objId")) if row else None


def get_es_path(obj_id: str):
    from es_service import create_es_client, ensure_index, es_config

    ensure_index()
    es = create_es_client()
    try:
        result = es.get(index=es_config["index_name"], id=_to_text(obj_id), _source=["path"])
    except Exception:
        return None
    source = result.get("_source") or {}
    path = _to_text(source.get("path"))
    return path or None


def resolve_vault_path(obj_id: str, is_wait: bool = True):
    computed = compute_vault_path_from_obj_id(obj_id)
    es_path = get_es_path(obj_id)
    if es_path == computed:
        return computed

    from index_service import process_obj_index

    process_obj_index({"objId": obj_id, "vaultPath": computed})
    if is_wait:
        es_path = get_es_path(obj_id)
        return es_path or computed
    return computed


def resolve_obj_id_by_vault_path(vault_id: str, vault_path: str, is_wait: bool = True):
    segments, is_dir = parse_vault_path_for_lookup(vault_path)
    if not segments:
        return ""

    obj_id = find_obj_id_by_vault_path(vault_id, vault_path)
    if not obj_id:
        return None

    expected = format_vault_path(segments, is_dir)
    es_path = get_es_path(obj_id) if obj_id else None
    if es_path != expected and obj_id:
        resolve_vault_path(obj_id, is_wait=is_wait)
    return obj_id
