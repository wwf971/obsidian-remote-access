from __future__ import annotations

import json
from contextlib import closing
from datetime import datetime, timedelta
from typing import Any

from psycopg.rows import dict_row

from config_loader import load_project_config
from db import create_random_id, get_dir_base, require_random_id, run_in_transaction, timezone_minute_current
from path_service import normalize_smb_path, resolve_obj_id_by_vault_path, resolve_vault_path


MESSAGE_STATUS_DONE = 0
MESSAGE_STATUS_PENDING = -1
MESSAGE_STATUS_LEASED = -2
MESSAGE_STATUS_FAILED_RETRYABLE = -3

INDEX_STATUS_DONE = 0
INDEX_STATUS_PENDING = -1
INDEX_STATUS_FAILED = -3


def _to_text(value: Any):
    return str(value or "").strip()


def normalize_suffix(name: str):
    name_text = _to_text(name)
    if "." not in name_text:
        return ""
    suffix = "." + name_text.rsplit(".", 1)[-1].lower()
    return suffix if suffix != "." else ""


def _row_obj(row: dict[str, Any]):
    return {
        "objId": row.get("objId"),
        "vaultId": row.get("vaultId"),
        "parentObjId": row.get("parentObjId"),
        "name": row.get("name"),
        "isDir": row.get("isDir"),
        "isNote": row.get("isNote"),
        "suffix": row.get("suffix"),
        "sizeBytes": row.get("sizeBytes"),
        "modifiedAt": row.get("modifiedAt"),
        "modifiedAtTimezone": row.get("modifiedAtTimezone"),
        "contentHash": row.get("contentHash"),
        "objVersion": row.get("objVersion"),
        "indexVersion": row.get("indexVersion"),
        "indexStatus": row.get("indexStatus"),
        "indexErrorText": row.get("indexErrorText"),
        "isDeleted": row.get("isDeleted"),
        "createAt": row.get("createAt"),
        "createAtTimezone": row.get("createAtTimezone"),
        "updateAt": row.get("updateAt"),
        "updateAtTimezone": row.get("updateAtTimezone"),
    }


OBJ_SELECT_SQL = """
select
  objId as "objId",
  vaultId as "vaultId",
  parentObjId as "parentObjId",
  name as "name",
  isDir as "isDir",
  isNote as "isNote",
  suffix as "suffix",
  sizeBytes as "sizeBytes",
  modifiedAt as "modifiedAt",
  modifiedAtTimezone as "modifiedAtTimezone",
  contentHash as "contentHash",
  objVersion as "objVersion",
  indexVersion as "indexVersion",
  indexStatus as "indexStatus",
  indexErrorText as "indexErrorText",
  isDeleted as "isDeleted",
  createAt as "createAt",
  createAtTimezone as "createAtTimezone",
  updateAt as "updateAt",
  updateAtTimezone as "updateAtTimezone"
from obj
"""


def _fetch_obj(cursor, obj_id: str):
    cursor.execute(f"{OBJ_SELECT_SQL} where objId = %s", (obj_id,))
    row = cursor.fetchone()
    return _row_obj(row) if row else None


def _attach_path(obj: dict[str, Any], is_wait: bool = True):
    if not obj or obj.get("isDeleted") is True:
        return obj
    try:
        obj["path"] = resolve_vault_path(str(obj.get("objId") or ""), is_wait=is_wait)
    except Exception:
        obj["path"] = ""
    return obj


def _fetch_tags_id(cursor, obj_id: str):
    cursor.execute(
        """
        select tagId as "tagId"
        from obj_tag_map
        where objId = %s
        order by tagId asc
        """,
        (obj_id,),
    )
    return [str(row["tagId"]) for row in cursor.fetchall() or []]


def _set_obj_tags(cursor, obj_id: str, tags_id: list[str]):
    cursor.execute("delete from obj_tag_map where objId = %s", (obj_id,))
    timezone_minute = timezone_minute_current()
    for tag_id in tags_id:
        cursor.execute(
            """
            insert into obj_tag_map(objId, tagId, createAtTimezone)
            values (%s, %s, %s)
            on conflict(objId, tagId) do nothing
            """,
            (obj_id, tag_id, timezone_minute),
        )


def _enqueue_obj(cursor, obj: dict[str, Any], message_operation_type: str):
    timezone_minute = timezone_minute_current()
    cursor.execute(
        """
        insert into obj_index_message(
          objId,
          vaultId,
          messageOperationType,
          messageVersion,
          messageStatus,
          errorText,
          updateAt,
          updateAtTimezone,
          createAtTimezone
        )
        values (%s, %s, %s, %s, %s, '', now(), %s, %s)
        on conflict(objId) do update set
          vaultId = excluded.vaultId,
          messageOperationType = excluded.messageOperationType,
          messageVersion = excluded.messageVersion,
          messageStatus = excluded.messageStatus,
          errorText = '',
          updateAt = now(),
          updateAtTimezone = excluded.updateAtTimezone
        """,
        (
            obj["objId"],
            obj["vaultId"],
            message_operation_type,
            obj["objVersion"],
            MESSAGE_STATUS_PENDING,
            timezone_minute,
            timezone_minute,
        ),
    )


def upsert_obj(body: dict[str, Any]):
    def action(db):
        with closing(db.cursor(row_factory=dict_row)) as cursor:
            obj_id_input = _to_text(body.get("objId"))
            vault_id = _to_text(body.get("vaultId"))
            if not vault_id:
                raise RuntimeError("vaultId is required")
            name = _to_text(body.get("name"))
            if not name:
                raise RuntimeError("name is required")
            parent_obj_id = _to_text(body.get("parentObjId"))
            if parent_obj_id:
                require_random_id(parent_obj_id, "parentObjId")
            obj_id = require_random_id(obj_id_input, "objId") if obj_id_input else create_random_id()
            is_dir = body.get("isDir") is True
            is_note = body.get("isNote") is True and not is_dir
            suffix = "" if is_dir else (_to_text(body.get("suffix")) or normalize_suffix(name))
            size_bytes = int(body.get("sizeBytes") or 0)
            content_hash = _to_text(body.get("contentHash"))
            modified_at = body.get("modifiedAt") or None
            modified_at_timezone = body.get("modifiedAtTimezone")
            timezone_minute = timezone_minute_current()

            cursor.execute(
                """
                select objId as "objId"
                from obj
                where vaultId = %s
                  and parentObjId = %s
                  and name = %s
                  and isDeleted = false
                """,
                (vault_id, parent_obj_id, name),
            )
            existing = cursor.fetchone()
            if existing and not obj_id_input:
                obj_id = existing["objId"]

            cursor.execute(
                """
                insert into obj(
                  objId,
                  vaultId,
                  parentObjId,
                  name,
                  isDir,
                  isNote,
                  suffix,
                  sizeBytes,
                  modifiedAt,
                  modifiedAtTimezone,
                  contentHash,
                  objVersion,
                  indexStatus,
                  indexErrorText,
                  isDeleted,
                  createAtTimezone,
                  updateAtTimezone
                )
                values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 1, %s, '', false, %s, %s)
                on conflict(objId) do update set
                  vaultId = excluded.vaultId,
                  parentObjId = excluded.parentObjId,
                  name = excluded.name,
                  isDir = excluded.isDir,
                  isNote = excluded.isNote,
                  suffix = excluded.suffix,
                  sizeBytes = excluded.sizeBytes,
                  modifiedAt = excluded.modifiedAt,
                  modifiedAtTimezone = excluded.modifiedAtTimezone,
                  contentHash = excluded.contentHash,
                  objVersion = obj.objVersion + 1,
                  indexStatus = excluded.indexStatus,
                  indexErrorText = '',
                  isDeleted = false,
                  updateAt = now(),
                  updateAtTimezone = excluded.updateAtTimezone
                returning objId as "objId"
                """,
                (
                    obj_id,
                    vault_id,
                    parent_obj_id,
                    name,
                    is_dir,
                    is_note,
                    suffix,
                    size_bytes,
                    modified_at,
                    modified_at_timezone,
                    content_hash,
                    INDEX_STATUS_PENDING,
                    timezone_minute,
                    timezone_minute,
                ),
            )
            obj_id = cursor.fetchone()["objId"]
            _set_obj_tags(
                cursor,
                obj_id,
                [require_random_id(str(item), "tagsId") for item in body.get("tagsId") or [] if str(item)],
            )
            obj = _fetch_obj(cursor, obj_id)
            _enqueue_obj(cursor, obj, "upsert")
            return {**_attach_path(obj, is_wait=False), "tagsId": _fetch_tags_id(cursor, obj_id)}

    return run_in_transaction(action)


def delete_obj(obj_id: str):
    normalized_id = require_random_id(obj_id, "objId")

    def action(db):
        with closing(db.cursor(row_factory=dict_row)) as cursor:
            timezone_minute = timezone_minute_current()
            cursor.execute(
                """
                update obj set
                  objVersion = objVersion + 1,
                  indexStatus = %s,
                  indexErrorText = '',
                  isDeleted = true,
                  updateAt = now(),
                  updateAtTimezone = %s
                where objId = %s
                """,
                (INDEX_STATUS_PENDING, timezone_minute, normalized_id),
            )
            obj = _fetch_obj(cursor, normalized_id)
            if not obj:
                raise RuntimeError("obj not found")
            _enqueue_obj(cursor, obj, "delete")
            return obj

    return run_in_transaction(action)


def get_obj(obj_id: str, is_attach_path: bool = True):
    def action(db):
        with closing(db.cursor(row_factory=dict_row)) as cursor:
            obj = _fetch_obj(cursor, obj_id)
            if not obj:
                return None
            result = {**obj, "tagsId": _fetch_tags_id(cursor, obj_id)}
            if is_attach_path:
                return _attach_path(result)
            return result

    return run_in_transaction(action)


def rename_obj_file(obj_id: str, name_next: str):
    obj_id_text = require_random_id(obj_id, "objId")
    name_next_text = _to_text(name_next)
    if not name_next_text:
        raise RuntimeError("nameNext is required")
    if "/" in name_next_text or "\\" in name_next_text:
        raise RuntimeError("nameNext cannot include path separator")
    if name_next_text in (".", ".."):
        raise RuntimeError("nameNext is invalid")

    project_config = load_project_config(get_dir_base())
    scan_note = project_config.get("scan_note") if isinstance(project_config.get("scan_note"), dict) else {}
    suffixes_note = {
        ("." + str(item or "").strip().lower().lstrip("."))
        for item in scan_note.get("file_suffixes") or [".md", ".markdown"]
        if str(item or "").strip()
    }
    suffix_next = normalize_suffix(name_next_text)

    def action(db):
        with closing(db.cursor(row_factory=dict_row)) as cursor:
            obj = _fetch_obj(cursor, obj_id_text)
            if not obj or obj.get("isDeleted") is True:
                raise RuntimeError("obj not found")
            if obj.get("isDir") is True:
                raise RuntimeError("folder rename is not supported here")
            timezone_minute = timezone_minute_current()
            cursor.execute(
                """
                update obj set
                  name = %s,
                  suffix = %s,
                  isNote = %s,
                  objVersion = objVersion + 1,
                  indexStatus = %s,
                  indexErrorText = '',
                  updateAt = now(),
                  updateAtTimezone = %s
                where objId = %s
                """,
                (
                    name_next_text,
                    suffix_next,
                    suffix_next in suffixes_note,
                    INDEX_STATUS_PENDING,
                    timezone_minute,
                    obj_id_text,
                ),
            )
            obj_next = _fetch_obj(cursor, obj_id_text)
            _enqueue_obj(cursor, obj_next, "upsert")
            return {**obj_next, "tagsId": _fetch_tags_id(cursor, obj_id_text)}

    return run_in_transaction(action)


def get_obj_by_parent_name(vault_id: str, parent_obj_id: str, name: str, is_attach_path: bool = False):
    vault_id_text = _to_text(vault_id)
    parent_id_text = _to_text(parent_obj_id)
    name_text = _to_text(name)
    if not vault_id_text or not name_text:
        return None

    def action(db):
        with closing(db.cursor(row_factory=dict_row)) as cursor:
            cursor.execute(
                f"""
                {OBJ_SELECT_SQL}
                where vaultId = %s
                  and parentObjId = %s
                  and name = %s
                  and isDeleted = false
                """,
                (vault_id_text, parent_id_text, name_text),
            )
            row = cursor.fetchone()
            if not row:
                return None
            obj = _row_obj(row)
            if not is_attach_path:
                return {**obj, "tagsId": _fetch_tags_id(cursor, obj["objId"])}
            return {**_attach_path(obj), "tagsId": _fetch_tags_id(cursor, obj["objId"])}

    return run_in_transaction(action)


def list_obj(body: dict[str, Any]):
    vault_id = _to_text(body.get("vaultId"))
    parent_obj_id = body.get("parentObjId")
    folder_path = body.get("path")
    limit = int(body.get("limit") or 200)
    is_attach_path = body.get("isAttachPath") is not False

    if folder_path is not None and parent_obj_id is None:
        if not vault_id:
            raise RuntimeError("vaultId is required when path is set")
        parent_obj_id = resolve_obj_id_by_vault_path(vault_id, str(folder_path), is_wait=True)
        if parent_obj_id is None:
            return []

    def action(db):
        with closing(db.cursor(row_factory=dict_row)) as cursor:
            clauses = ["isDeleted = false"]
            params: list[Any] = []
            if vault_id:
                clauses.append("vaultId = %s")
                params.append(vault_id)
            if parent_obj_id is not None:
                clauses.append("parentObjId = %s")
                params.append(_to_text(parent_obj_id))
            params.append(limit)
            cursor.execute(
                f"""
                {OBJ_SELECT_SQL}
                where {' and '.join(clauses)}
                order by isDir desc, name asc
                limit %s
                """,
                params,
            )
            rows = [_row_obj(row) for row in cursor.fetchall() or []]
            if not is_attach_path:
                return rows
            return [_attach_path(row) for row in rows]

    return run_in_transaction(action)


def clear_vault_index_data(vault_id: str):
    vault_id_text = _to_text(vault_id)
    if not vault_id_text:
        raise RuntimeError("vaultId is required")

    def action(db):
        with closing(db.cursor(row_factory=dict_row)) as cursor:
            cursor.execute(
                """
                delete from obj_tag_map
                where objId in (
                  select objId from obj where vaultId = %s
                )
                """,
                (vault_id_text,),
            )
            count_tag_map = cursor.rowcount
            cursor.execute("delete from obj_index_message where vaultId = %s", (vault_id_text,))
            count_message = cursor.rowcount
            cursor.execute("delete from obj where vaultId = %s", (vault_id_text,))
            count_obj = cursor.rowcount
            cursor.execute("delete from task where vaultId = %s", (vault_id_text,))
            count_task = cursor.rowcount
            return {
                "vaultId": vault_id_text,
                "countObjDeleted": count_obj,
                "countIndexMessageDeleted": count_message,
                "countTaskDeleted": count_task,
                "countObjTagMapDeleted": count_tag_map,
            }

    return run_in_transaction(action)


def list_stale_obj(limit: int = 100):
    def action(db):
        with closing(db.cursor(row_factory=dict_row)) as cursor:
            cursor.execute(
                f"""
                {OBJ_SELECT_SQL}
                where indexStatus <> %s
                   or indexVersion < objVersion
                order by updateAt asc
                limit %s
                """,
                (INDEX_STATUS_DONE, int(limit)),
            )
            return [_row_obj(row) for row in cursor.fetchall() or []]

    return run_in_transaction(action)


def mark_index_done(cursor, obj_id: str, obj_version: int, claim_version: int | None = None):
    params: list[Any] = [INDEX_STATUS_DONE, obj_version, obj_id, obj_version]
    message_clause = ""
    message_params: list[Any] = [MESSAGE_STATUS_DONE, obj_id, obj_version]
    if claim_version is not None:
        message_clause = "and claimVersion = %s"
        message_params.append(claim_version)
    cursor.execute(
        """
        update obj set
          indexStatus = %s,
          indexVersion = %s,
          indexErrorText = '',
          updateAt = now()
        where objId = %s
          and objVersion = %s
        """,
        params,
    )
    cursor.execute(
        f"""
        update obj_index_message set
          messageStatus = %s,
          errorText = '',
          updateAt = now()
        where objId = %s
          and messageVersion = %s
          {message_clause}
        """,
        message_params,
    )


def mark_index_failed(obj_id: str, error_text: str):
    def action(db):
        with closing(db.cursor()) as cursor:
            cursor.execute(
                """
                update obj set
                  indexStatus = %s,
                  indexErrorText = %s,
                  updateAt = now()
                where objId = %s
                """,
                (INDEX_STATUS_FAILED, error_text[:2000], obj_id),
            )
            cursor.execute(
                """
                update obj_index_message set
                  messageStatus = %s,
                  errorText = %s,
                  updateAt = now()
                where objId = %s
                """,
                (MESSAGE_STATUS_FAILED_RETRYABLE, error_text[:2000], obj_id),
            )

    return run_in_transaction(action)


def claim_messages(worker_id: str, limit: int = 20, lease_seconds: int = 120):
    worker_id_normalized = require_random_id(worker_id, "workerId")

    def action(db):
        with closing(db.cursor(row_factory=dict_row)) as cursor:
            lease_expire_at = datetime.now().astimezone() + timedelta(seconds=lease_seconds)
            timezone_minute = timezone_minute_current()
            cursor.execute(
                """
                with candidate as (
                  select objId
                  from obj_index_message
                  where messageStatus in (%s, %s)
                     or (
                       messageStatus = %s
                       and leaseExpireAt < now()
                     )
                  order by updateAt asc
                  limit %s
                  for update skip locked
                )
                update obj_index_message message set
                  messageStatus = %s,
                  attemptCount = attemptCount + 1,
                  claimVersion = claimVersion + 1,
                  leaseOwnerId = %s,
                  leaseExpireAt = %s,
                  leaseExpireAtTimezone = %s,
                  updateAt = now(),
                  updateAtTimezone = %s
                from candidate
                where message.objId = candidate.objId
                returning
                  message.objId as "objId",
                  message.vaultId as "vaultId",
                  message.messageOperationType as "messageOperationType",
                  message.messageVersion as "messageVersion",
                  message.messageStatus as "messageStatus",
                  message.attemptCount as "attemptCount",
                  message.claimVersion as "claimVersion",
                  message.leaseOwnerId as "leaseOwnerId",
                  message.leaseExpireAt as "leaseExpireAt",
                  message.errorText as "errorText"
                """,
                (
                    MESSAGE_STATUS_PENDING,
                    MESSAGE_STATUS_FAILED_RETRYABLE,
                    MESSAGE_STATUS_LEASED,
                    int(limit),
                    MESSAGE_STATUS_LEASED,
                    worker_id_normalized,
                    lease_expire_at,
                    timezone_minute,
                    timezone_minute,
                ),
            )
            return list(cursor.fetchall() or [])

    return run_in_transaction(action)


def get_message_list(limit: int = 100):
    def action(db):
        with closing(db.cursor(row_factory=dict_row)) as cursor:
            cursor.execute(
                """
                select
                  objId as "objId",
                  vaultId as "vaultId",
                  messageOperationType as "messageOperationType",
                  messageVersion as "messageVersion",
                  messageStatus as "messageStatus",
                  attemptCount as "attemptCount",
                  claimVersion as "claimVersion",
                  leaseOwnerId as "leaseOwnerId",
                  leaseExpireAt as "leaseExpireAt",
                  errorText as "errorText",
                  updateAt as "updateAt"
                from obj_index_message
                order by updateAt asc
                limit %s
                """,
                (int(limit),),
            )
            return list(cursor.fetchall() or [])

    return run_in_transaction(action)


def list_tags():
    def action(db):
        with closing(db.cursor(row_factory=dict_row)) as cursor:
            cursor.execute(
                """
                select
                  tagId as "tagId",
                  name as "name",
                  tagKind as "tagKind",
                  createAt as "createAt",
                  updateAt as "updateAt"
                from obj_tag
                order by tagKind asc, name asc
                """
            )
            return list(cursor.fetchall() or [])

    return run_in_transaction(action)


def upsert_tag(body: dict[str, Any]):
    tag_id_input = _to_text(body.get("tagId"))
    tag_id = require_random_id(tag_id_input, "tagId") if tag_id_input else create_random_id()
    name = _to_text(body.get("name"))
    if not name:
        raise RuntimeError("name is required")
    tag_kind = _to_text(body.get("tagKind"))

    def action(db):
        with closing(db.cursor(row_factory=dict_row)) as cursor:
            timezone_minute = timezone_minute_current()
            cursor.execute(
                """
                insert into obj_tag(tagId, name, tagKind, createAtTimezone, updateAtTimezone)
                values (%s, %s, %s, %s, %s)
                on conflict(tagId) do update set
                  name = excluded.name,
                  tagKind = excluded.tagKind,
                  updateAt = now(),
                  updateAtTimezone = excluded.updateAtTimezone
                returning
                  tagId as "tagId",
                  name as "name",
                  tagKind as "tagKind"
                """,
                (tag_id, name, tag_kind, timezone_minute, timezone_minute),
            )
            return cursor.fetchone()

    return run_in_transaction(action)


def delete_tag(tag_id: str):
    def action(db):
        with closing(db.cursor()) as cursor:
            cursor.execute("delete from obj_tag where tagId = %s", (require_random_id(tag_id, "tagId"),))
        return {"tagId": tag_id}

    return run_in_transaction(action)


def _load_config_vaults():
    project_config = load_project_config(get_dir_base())
    vaults = []
    raw_vaults = project_config.get("vaults") or {}
    if isinstance(raw_vaults, dict):
        for key, raw_item in raw_vaults.items():
            item = _normalize_config_vault(key, raw_item)
            if item:
                vaults.append(item)
    raw_access_points = project_config.get("obsidian_access_points") or []
    if isinstance(raw_access_points, list):
        for index, raw_item in enumerate(raw_access_points):
            item = _normalize_config_vault(f"obsidian_access_point_{index + 1}", raw_item)
            if item:
                vaults.append(item)
    return vaults


def _pick_config_value(raw_item: dict[str, Any], key_camel: str, key_snake: str, value_default: Any = ""):
    if key_camel in raw_item:
        return raw_item.get(key_camel)
    if key_snake in raw_item:
        return raw_item.get(key_snake)
    return value_default


def _normalize_config_vault(key: str, raw_item: Any):
    if not isinstance(raw_item, dict):
        return None
    name = _to_text(raw_item.get("name")) or _to_text(key)
    file_access_point_name = _to_text(_pick_config_value(raw_item, "fileAccessPointName", "file_access_point_name"))
    file_access_point_id = _to_text(_pick_config_value(raw_item, "fileAccessPointId", "file_access_point_id"))
    if not file_access_point_id and file_access_point_name:
        file_access_point_id = f"config:{file_access_point_name}"
    path_root = _pick_config_value(raw_item, "pathRoot", "path", "/")
    endpoint_id = _pick_config_value(raw_item, "fileAccessSmbEndpointId", "file_access_smb_endpoint_id", "local")
    vault_id = _to_text(_pick_config_value(raw_item, "vaultId", "vault_id")) or name
    return {
        "vaultId": vault_id,
        "name": name,
        "description": _to_text(raw_item.get("description")),
        "fileAccessSmbEndpointId": _to_text(endpoint_id),
        "fileAccessPointId": file_access_point_id,
        "fileAccessPointName": file_access_point_name,
        "pathRoot": normalize_smb_path(path_root or "/"),
        "metadata": raw_item.get("metadata") if isinstance(raw_item.get("metadata"), dict) else {},
        "sourceType": "config",
        "isDeletable": False,
    }


def list_vaults():
    def action(db):
        with closing(db.cursor(row_factory=dict_row)) as cursor:
            cursor.execute(
                """
                select
                  vaultId as "vaultId",
                  name as "name",
                  description as "description",
                  fileAccessSmbEndpointId as "fileAccessSmbEndpointId",
                  fileAccessPointId as "fileAccessPointId",
                  fileAccessPointName as "fileAccessPointName",
                  pathRoot as "pathRoot",
                  metadata as "metadata",
                  isDeleted as "isDeleted",
                  createAt as "createAt",
                  updateAt as "updateAt"
                from vault
                where isDeleted = false
                order by name asc
                """
            )
            rows = []
            for row in cursor.fetchall() or []:
                rows.append({**row, "sourceType": "database", "isDeletable": True})
            return [*_load_config_vaults(), *rows]

    return run_in_transaction(action)


def upsert_vault(body: dict[str, Any]):
    vault_id_input = _to_text(body.get("vaultId"))
    vault_id = require_random_id(vault_id_input, "vaultId") if vault_id_input else create_random_id()
    name = _to_text(body.get("name")) or vault_id
    description = _to_text(body.get("description"))
    file_access_smb_endpoint_id = _to_text(body.get("fileAccessSmbEndpointId"))
    file_access_point_id = _to_text(body.get("fileAccessPointId"))
    file_access_point_name = _to_text(body.get("fileAccessPointName"))
    path_root = normalize_smb_path(body.get("pathRoot") or "/")
    metadata = body.get("metadata") if isinstance(body.get("metadata"), dict) else {}

    def action(db):
        with closing(db.cursor(row_factory=dict_row)) as cursor:
            timezone_minute = timezone_minute_current()
            cursor.execute(
                """
                insert into vault(
                  vaultId,
                  name,
                  description,
                  fileAccessSmbEndpointId,
                  fileAccessPointId,
                  fileAccessPointName,
                  pathRoot,
                  metadata,
                  isDeleted,
                  createAtTimezone,
                  updateAtTimezone
                )
                values (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, false, %s, %s)
                on conflict(vaultId) do update set
                  name = excluded.name,
                  description = excluded.description,
                  fileAccessSmbEndpointId = excluded.fileAccessSmbEndpointId,
                  fileAccessPointId = excluded.fileAccessPointId,
                  fileAccessPointName = excluded.fileAccessPointName,
                  pathRoot = excluded.pathRoot,
                  metadata = excluded.metadata,
                  isDeleted = false,
                  updateAt = now(),
                  updateAtTimezone = excluded.updateAtTimezone
                returning
                  vaultId as "vaultId",
                  name as "name",
                  description as "description",
                  fileAccessSmbEndpointId as "fileAccessSmbEndpointId",
                  fileAccessPointId as "fileAccessPointId",
                  fileAccessPointName as "fileAccessPointName",
                  pathRoot as "pathRoot",
                  metadata as "metadata"
                """,
                (
                    vault_id,
                    name,
                    description,
                    file_access_smb_endpoint_id,
                    file_access_point_id,
                    file_access_point_name,
                    path_root,
                    json.dumps(metadata),
                    timezone_minute,
                    timezone_minute,
                ),
            )
            return cursor.fetchone()

    return run_in_transaction(action)


def get_vault(vault_id: str):
    vault_id_normalized = _to_text(vault_id)
    for vault in _load_config_vaults():
        if vault.get("vaultId") == vault_id_normalized:
            return vault

    def action(db):
        with closing(db.cursor(row_factory=dict_row)) as cursor:
            cursor.execute(
                """
                select
                  vaultId as "vaultId",
                  name as "name",
                  description as "description",
                  fileAccessSmbEndpointId as "fileAccessSmbEndpointId",
                  fileAccessPointId as "fileAccessPointId",
                  fileAccessPointName as "fileAccessPointName",
                  pathRoot as "pathRoot",
                  metadata as "metadata",
                  isDeleted as "isDeleted"
                from vault
                where vaultId = %s
                  and isDeleted = false
                """,
                (vault_id_normalized,),
            )
            return cursor.fetchone()

    return run_in_transaction(action)


def delete_vault(vault_id: str):
    def action(db):
        with closing(db.cursor()) as cursor:
            cursor.execute(
                """
                update vault set
                  isDeleted = true,
                  updateAt = now(),
                  updateAtTimezone = %s
                where vaultId = %s
                """,
                (timezone_minute_current(), _to_text(vault_id)),
            )
        return {"vaultId": vault_id}

    return run_in_transaction(action)
