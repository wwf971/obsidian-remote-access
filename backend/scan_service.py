from __future__ import annotations

import hashlib
import re
import time
from datetime import datetime
from typing import Any

from config_loader import load_project_config
from db import get_dir_base
from event_push.channels import EVENT_TASK_PROGRESS_MINOR, TASK_TYPE_SCAN_VAULT
from event_push.notify import notify_custom_frontend_event
from event_push.task_service import create_task, fail_task, finish_task, task_type_for_update_kind, update_task_progress
from file_access_smb_client import create_file_access_smb_client
from index_service import process_obj_index
from obj_service import (
    delete_obj,
    get_obj_by_parent_name,
    get_vault,
    list_obj,
    normalize_suffix,
    upsert_obj,
)
from path_service import (
    normalize_smb_path,
    parse_vault_path_for_lookup,
    resolve_obj_id_by_vault_path,
    smb_path_to_vault_path,
    vault_path_to_smb,
)

NOTE_SUFFIXES_DEFAULT = {
    ".md",
    ".markdown",
}

LINE_BREAK_RE = re.compile(r"\r\n|\n|\r")
TASK_PROGRESS_MAJOR_STEP = 100
TASK_PROGRESS_MINOR_INTERVAL_SEC = 0.1
CONTENT_LINE_INDEX_LIMIT = 9000


def _to_text(value: Any):
    return str(value or "").strip()


def _join_smb_path(path_base: str, name: str):
    base = normalize_smb_path(path_base)
    name_text = _to_text(name).strip("/")
    if not name_text:
        return base
    if base == "/":
        return f"/{name_text}"
    return f"{base}/{name_text}"


def _normalize_suffix_set(raw_items):
    suffixes = set()
    for item in raw_items or []:
        suffix = _to_text(item).lower()
        if not suffix:
            continue
        if not suffix.startswith("."):
            suffix = f".{suffix}"
        suffixes.add(suffix)
    return suffixes


def _load_scan_filter_config():
    project_config = load_project_config(get_dir_base())
    raw_exclude = project_config.get("scan_exclude") if isinstance(project_config.get("scan_exclude"), dict) else {}
    raw_include = project_config.get("scan_include") if isinstance(project_config.get("scan_include"), dict) else {}
    raw_note = project_config.get("scan_note") if isinstance(project_config.get("scan_note"), dict) else {}
    raw_exclude_all = raw_exclude.get("all") if isinstance(raw_exclude.get("all"), dict) else {}
    raw_exclude_content = raw_exclude.get("content") if isinstance(raw_exclude.get("content"), dict) else {}
    folder_names = (
        {_to_text(item).lower() for item in raw_exclude.get("folder_names") or [] if _to_text(item)}
        | {_to_text(item).lower() for item in raw_exclude_all.get("folder_names") or [] if _to_text(item)}
    )
    file_names_all = (
        {_to_text(item).lower() for item in raw_exclude.get("file_names") or [] if _to_text(item)}
        | {_to_text(item).lower() for item in raw_exclude_all.get("file_names") or [] if _to_text(item)}
    )
    suffixes_all = (
        _normalize_suffix_set(raw_exclude.get("file_suffixes"))
        | _normalize_suffix_set(raw_exclude_all.get("file_suffixes"))
    )
    file_names_content = {_to_text(item).lower() for item in raw_exclude_content.get("file_names") or [] if _to_text(item)}
    suffixes_content = _normalize_suffix_set(raw_exclude_content.get("file_suffixes"))
    include_suffixes = _normalize_suffix_set(raw_include.get("file_suffixes"))
    note_suffixes = _normalize_suffix_set(raw_note.get("file_suffixes")) or set(NOTE_SUFFIXES_DEFAULT)
    return {
        "folderNames": folder_names,
        "fileNamesAll": file_names_all,
        "suffixesAll": suffixes_all,
        "fileNamesContent": file_names_content,
        "suffixesContent": suffixes_content,
        "includeSuffixes": include_suffixes,
        "noteSuffixes": note_suffixes,
        "isWhitelistMode": bool(include_suffixes),
    }


def _is_excluded_all(name: str, is_dir: bool, filter_config: dict[str, Any]):
    name_lower = _to_text(name).lower()
    if is_dir:
        return name_lower in filter_config["folderNames"]
    if filter_config["isWhitelistMode"]:
        return normalize_suffix(name_lower) not in filter_config["includeSuffixes"]
    if name_lower in filter_config["fileNamesAll"]:
        return True
    return normalize_suffix(name_lower) in filter_config["suffixesAll"]


def _is_excluded_content(name: str, is_dir: bool, filter_config: dict[str, Any]):
    if is_dir:
        return False
    name_lower = _to_text(name).lower()
    if name_lower in filter_config["fileNamesContent"]:
        return True
    return normalize_suffix(name_lower) in filter_config["suffixesContent"]


def _is_tracked_remote_name(name: str, is_dir: bool, filter_config: dict[str, Any]):
    name_lower = _to_text(name).lower()
    if is_dir:
        return name_lower not in filter_config["folderNames"]
    if filter_config["isWhitelistMode"]:
        return normalize_suffix(name_lower) in filter_config["includeSuffixes"]
    if name_lower in filter_config["fileNamesAll"]:
        return False
    return normalize_suffix(name_lower) not in filter_config["suffixesAll"]


def _is_note_file(suffix: str, filter_config: dict[str, Any]):
    return suffix.lower() in filter_config["noteSuffixes"]


def _decode_text(file_bytes: bytes):
    try:
        return file_bytes.decode("utf-8")
    except UnicodeDecodeError:
        return file_bytes.decode("utf-8", errors="replace")


def _build_hash_text(text: str):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _process_index_now(context: dict[str, Any], obj_id: str, text: str, vault_path: str, index_mode: str | None = None):
    process_obj_index({
        "objId": obj_id,
        "text": text,
        "vaultPath": vault_path,
        "indexMode": index_mode or context["indexMode"],
    })


def _normalize_modified_at(value: Any):
    if isinstance(value, datetime):
        return value.isoformat()
    text = _to_text(value)
    return text or None


def _is_changed(obj_existing: dict[str, Any] | None, obj_next: dict[str, Any]):
    if not obj_existing:
        return True
    keys = ("name", "parentObjId", "isDir", "isNote", "suffix", "sizeBytes", "modifiedAt", "modifiedAtTimezone")
    for key in keys:
        value_existing = obj_existing.get(key)
        value_next = obj_next.get(key)
        if key == "modifiedAt":
            value_existing = _normalize_modified_at(value_existing)
            value_next = _normalize_modified_at(value_next)
        if value_existing != value_next:
            return True
    if not obj_next.get("modifiedAt") and obj_existing.get("contentHash") != obj_next.get("contentHash"):
        return True
    return False


def _should_download_text(obj_existing: dict[str, Any] | None, obj_next: dict[str, Any]):
    if not obj_existing:
        return True
    if not obj_next.get("modifiedAt"):
        return True
    return _is_changed(obj_existing, obj_next)


def _should_download_text_for_context(context: dict[str, Any], obj_existing: dict[str, Any] | None, obj_next: dict[str, Any]):
    if context.get("isForceRecreate") is True:
        return True
    return _should_download_text(obj_existing, obj_next)


def _empty_update_state():
    return {
        "countSeen": 0,
        "countUpserted": 0,
        "countDeleted": 0,
        "countIndexMetadataAndContent": 0,
        "countIndexMetadataOnly": 0,
        "countSkipFully": 0,
        "reasonIndexMetadataOnlyCounts": {
            "dir": 0,
            "nonNote": 0,
            "pathOnly": 0,
            "contentExcluded": 0,
            "tooManyLines": 0,
        },
        "reasonSkipFullyCounts": {
            "excluded": 0,
            "unchanged": 0,
        },
    }


def _load_update_context(body: dict[str, Any]):
    vault_id = _to_text(body.get("vaultId"))
    if not vault_id:
        raise RuntimeError("vaultId is required")
    vault = get_vault(vault_id)
    if not vault:
        raise RuntimeError("vault not found")
    file_access_point_id = _to_text(vault.get("fileAccessPointId"))
    if not file_access_point_id:
        raise RuntimeError("vault.fileAccessPointId is required")

    endpoint_id = _to_text(vault.get("fileAccessSmbEndpointId"))
    path_root = normalize_smb_path(vault.get("pathRoot") or "/")
    return {
        "vaultId": vault_id,
        "vault": vault,
        "fileAccessPointId": file_access_point_id,
        "fileAccessSmbEndpointId": endpoint_id,
        "pathRoot": path_root,
        "client": create_file_access_smb_client(endpoint_id),
        "filterConfig": _load_scan_filter_config(),
        "isIndexNow": body.get("isIndexNow") is not False,
        "isPathOnly": _to_text(body.get("indexMode")) == "pathOnly",
        "indexMode": "pathOnly" if _to_text(body.get("indexMode")) == "pathOnly" else "full",
        "isForceRecreate": body.get("isForceRecreate") is True,
        "isCheckMissingItems": body.get("isCheckMissingItems") is True,
        "maxObjCount": int(body.get("maxObjCount") or 100000),
        "taskId": "",
        "taskType": "",
        "taskProgressMajorLastSeen": 0,
        "taskProgressMinorLastTime": 0.0,
        "taskEventSeq": 0,
    }


def _should_create_task(body: dict[str, Any], default_value: bool):
    if "isCreateTask" in body:
        return body.get("isCreateTask") is True
    return default_value


def _start_task(context: dict[str, Any], body: dict[str, Any], task_type: str, task_info: dict[str, Any] | None = None):
    if not _should_create_task(body, task_type == TASK_TYPE_SCAN_VAULT):
        return
    task = create_task(context["vaultId"], task_type, task_info or {})
    context["taskId"] = _to_text(task.get("taskId"))
    context["taskType"] = task_type


def _next_task_event_seq(context: dict[str, Any]):
    context["taskEventSeq"] = int(context.get("taskEventSeq") or 0) + 1
    return context["taskEventSeq"]


def _build_task_progress_info(context: dict[str, Any], update_state: dict[str, int], path: str, task_event_seq: int):
    return {
        **update_state,
        "path": normalize_smb_path(path),
        "taskEventSeq": task_event_seq,
    }


def _report_task_progress_major(context: dict[str, Any], update_state: dict[str, int], path: str = ""):
    task_id = _to_text(context.get("taskId"))
    if not task_id:
        return
    count_seen = int(update_state.get("countSeen") or 0)
    last_seen = int(context.get("taskProgressMajorLastSeen") or 0)
    if count_seen - last_seen < TASK_PROGRESS_MAJOR_STEP:
        return
    context["taskProgressMajorLastSeen"] = count_seen
    update_task_progress(
        task_id,
        _build_task_progress_info(context, update_state, path, _next_task_event_seq(context)),
    )


def _report_task_progress_minor(context: dict[str, Any], update_state: dict[str, int], path: str = ""):
    task_id = _to_text(context.get("taskId"))
    if not task_id:
        return
    time_now = time.monotonic()
    time_last = float(context.get("taskProgressMinorLastTime") or 0.0)
    if time_now - time_last < TASK_PROGRESS_MINOR_INTERVAL_SEC:
        return
    context["taskProgressMinorLastTime"] = time_now
    task_event_seq = _next_task_event_seq(context)
    notify_custom_frontend_event(
        EVENT_TASK_PROGRESS_MINOR,
        taskId=task_id,
        vaultId=context["vaultId"],
        taskType=_to_text(context.get("taskType")),
        taskStatus=1,
        taskStatusText="running",
        taskInfo=_build_task_progress_info(context, update_state, path, task_event_seq),
    )


def _report_task_progress(context: dict[str, Any], update_state: dict[str, int], path: str = ""):
    _report_task_progress_major(context, update_state, path)
    _report_task_progress_minor(context, update_state, path)


def _finish_task_with_result(context: dict[str, Any], result: dict[str, Any]):
    task_id = _to_text(context.get("taskId"))
    if not task_id:
        return result
    result["taskEventSeq"] = _next_task_event_seq(context)
    finish_task(task_id, result)
    result["taskId"] = task_id
    return result


def _run_update_with_task(context: dict[str, Any], body: dict[str, Any], task_type: str, task_info: dict[str, Any], action):
    _start_task(context, body, task_type, task_info)
    try:
        return _finish_task_with_result(context, action())
    except Exception as error:
        task_id = _to_text(context.get("taskId"))
        if task_id:
            fail_task(task_id, str(error))
        raise


def _build_update_result(context: dict[str, Any], path: str, update_state: dict[str, int], extra: dict[str, Any] | None = None):
    result = {
        "vaultId": context["vaultId"],
        "fileAccessSmbEndpointId": context["fileAccessSmbEndpointId"],
        "fileAccessPointId": context["fileAccessPointId"],
        "pathRoot": context["pathRoot"],
        "path": normalize_smb_path(path),
        "countSeen": update_state["countSeen"],
        "countUpserted": update_state["countUpserted"],
        "countDeleted": update_state["countDeleted"],
        "countIndexMetadataAndContent": update_state["countIndexMetadataAndContent"],
        "countIndexMetadataOnly": update_state["countIndexMetadataOnly"],
        "countSkipFully": update_state["countSkipFully"],
        "reasonIndexMetadataOnlyCounts": update_state["reasonIndexMetadataOnlyCounts"],
        "reasonSkipFullyCounts": update_state["reasonSkipFullyCounts"],
        "isWhitelistMode": context["filterConfig"]["isWhitelistMode"],
        "indexMode": context["indexMode"],
        "isForceRecreate": context["isForceRecreate"],
    }
    if extra:
        result.update(extra)
    return result


def _delete_missing_children(context: dict[str, Any], parent_obj_id: str, name_actual_set: set[str], update_state: dict[str, int]):
    if not context["isCheckMissingItems"]:
        return
    for obj in list_obj(
        {
            "vaultId": context["vaultId"],
            "parentObjId": parent_obj_id,
            "isAttachPath": False,
            "limit": context["maxObjCount"],
        }
    ):
        name = _to_text(obj.get("name"))
        if name and name not in name_actual_set:
            delete_obj(obj["objId"])
            update_state["countDeleted"] += 1


def _record_skip_fully(update_state: dict[str, int], reason: str):
    update_state["countSkipFully"] += 1
    reason_counts = update_state["reasonSkipFullyCounts"]
    reason_counts[reason] = int(reason_counts.get(reason) or 0) + 1


def _record_index_metadata_only(
    context: dict[str, Any],
    update_state: dict[str, int],
    is_dir: bool,
    is_note: bool,
    is_content_excluded: bool,
    is_too_many_lines: bool = False,
):
    update_state["countIndexMetadataOnly"] += 1
    reason_counts = update_state["reasonIndexMetadataOnlyCounts"]
    if context["isPathOnly"]:
        reason = "pathOnly"
    elif is_dir:
        reason = "dir"
    elif not is_note:
        reason = "nonNote"
    elif is_content_excluded:
        reason = "contentExcluded"
    elif is_too_many_lines:
        reason = "tooManyLines"
    else:
        reason = "pathOnly"
    reason_counts[reason] = int(reason_counts.get(reason) or 0) + 1


def _record_index_result(
    context: dict[str, Any],
    update_state: dict[str, int],
    is_dir: bool,
    is_note: bool,
    is_content_excluded: bool,
    is_too_many_lines: bool = False,
):
    if is_dir or context["isPathOnly"] or not is_note or is_content_excluded or is_too_many_lines:
        _record_index_metadata_only(context, update_state, is_dir, is_note, is_content_excluded, is_too_many_lines)
        return
    update_state["countIndexMetadataAndContent"] += 1


def _is_text_too_many_lines(text: str):
    return len(LINE_BREAK_RE.findall(str(text or ""))) + 1 > CONTENT_LINE_INDEX_LIMIT


def _process_remote_item(
    context: dict[str, Any],
    smb_path: str,
    parent_obj_id: str,
    item: dict[str, Any],
    update_state: dict[str, int],
):
    if update_state["countSeen"] >= context["maxObjCount"]:
        return False

    name = _to_text(item.get("name"))
    if not name:
        return True
    is_dir = item.get("isDirectory") is True
    update_state["countSeen"] += 1
    if _is_excluded_all(name, is_dir, context["filterConfig"]):
        _record_skip_fully(update_state, "excluded")
        return True

    suffix = "" if is_dir else normalize_suffix(name)
    is_note = False if is_dir else _is_note_file(suffix, context["filterConfig"])
    is_content_excluded = _is_excluded_content(name, is_dir, context["filterConfig"])
    size_bytes = int(item.get("sizeBytes") or 0)
    modified_at = _normalize_modified_at(item.get("modifiedAt") or item.get("modifiedTime") or item.get("mtime"))
    modified_at_timezone = item.get("modifiedAtTimezone")
    text = ""
    content_hash = ""
    is_too_many_lines = False
    vault_path = smb_path_to_vault_path(context["pathRoot"], smb_path, is_dir)

    obj_next = {
        "vaultId": context["vaultId"],
        "parentObjId": parent_obj_id,
        "name": name,
        "isDir": is_dir,
        "isNote": is_note,
        "suffix": suffix,
        "sizeBytes": size_bytes,
        "modifiedAt": modified_at,
        "modifiedAtTimezone": modified_at_timezone,
        "contentHash": content_hash,
        "tagsId": [],
    }
    obj_existing_raw = get_obj_by_parent_name(context["vaultId"], parent_obj_id, name, is_attach_path=False)
    obj_existing = None
    if obj_existing_raw:
        obj_existing = {key: obj_existing_raw.get(key) for key in obj_next.keys() if key in obj_existing_raw}
        obj_existing["parentObjId"] = obj_existing_raw.get("parentObjId", parent_obj_id)
    if obj_existing and context["isPathOnly"]:
        obj_next["contentHash"] = _to_text(obj_existing.get("contentHash"))
    if obj_existing and is_content_excluded:
        obj_next["contentHash"] = _to_text(obj_existing.get("contentHash"))
    if (
        not context["isPathOnly"]
        and not is_content_excluded
        and not is_dir
        and is_note
        and _should_download_text_for_context(context, obj_existing, obj_next)
    ):
        file_bytes = context["client"].download_file_bytes(context["fileAccessPointId"], smb_path)
        text = _decode_text(file_bytes)
        content_hash = _build_hash_text(text)
        size_bytes = len(file_bytes)
        obj_next["contentHash"] = content_hash
        obj_next["sizeBytes"] = size_bytes
        is_too_many_lines = _is_text_too_many_lines(text)
        if is_too_many_lines:
            text = ""

    if context["isForceRecreate"] or _is_changed(obj_existing, obj_next):
        obj = upsert_obj(obj_next)
        update_state["countUpserted"] += 1
        if context["isIndexNow"]:
            index_mode = "pathOnly" if is_content_excluded or is_too_many_lines else context["indexMode"]
            _process_index_now(context, obj["objId"], text, vault_path, index_mode)
            _record_index_result(context, update_state, is_dir, is_note, is_content_excluded, is_too_many_lines)
    else:
        if (context["isPathOnly"] or is_content_excluded or is_dir) and context["isIndexNow"] and obj_existing_raw:
            _process_index_now(context, obj_existing_raw["objId"], "", vault_path, "pathOnly")
            _record_index_result(context, update_state, is_dir, is_note, is_content_excluded)
        else:
            _record_skip_fully(update_state, "unchanged")
    _report_task_progress(context, update_state, vault_path)
    return True


def _sync_dir(context: dict[str, Any], smb_path_dir: str, parent_obj_id: str, is_recursive: bool, update_state: dict[str, int]):
    path_current = normalize_smb_path(smb_path_dir)
    data = context["client"].list_dir(context["fileAccessPointId"], path_current)
    items_remote = data.get("items") or []

    name_actual_set = set()
    for item in items_remote:
        name = _to_text(item.get("name"))
        if not name:
            continue
        is_dir = item.get("isDirectory") is True
        if _is_tracked_remote_name(name, is_dir, context["filterConfig"]):
            name_actual_set.add(name)
    _delete_missing_children(context, parent_obj_id, name_actual_set, update_state)

    for item in items_remote:
        if update_state["countSeen"] >= context["maxObjCount"]:
            return
        name = _to_text(item.get("name"))
        if not name:
            continue
        smb_path_item = _join_smb_path(path_current, name)
        is_dir = item.get("isDirectory") is True
        obj_before = get_obj_by_parent_name(context["vaultId"], parent_obj_id, name, is_attach_path=False)
        if not _process_remote_item(context, smb_path_item, parent_obj_id, item, update_state):
            return
        if is_dir and is_recursive and not _is_excluded_all(name, True, context["filterConfig"]):
            obj_after = get_obj_by_parent_name(context["vaultId"], parent_obj_id, name, is_attach_path=False)
            child_obj_id = _to_text((obj_after or obj_before or {}).get("objId"))
            if child_obj_id:
                _sync_dir(context, smb_path_item, child_obj_id, True, update_state)


def _sync_dir_item(context: dict[str, Any], vault_path_dir: str, update_state: dict[str, int]):
    segments, is_dir = parse_vault_path_for_lookup(vault_path_dir)
    if not segments:
        return ""
    if not is_dir:
        raise RuntimeError("path must point to one folder")

    name = segments[-1]
    parent_segments = segments[:-1]
    parent_vault_path = "/" if not parent_segments else format_vault_path_from_segments(parent_segments, True)
    parent_obj_id = _sync_dir_item(context, parent_vault_path, update_state) if parent_segments else ""
    if parent_obj_id is None:
        return None
    parent_smb_path = vault_path_to_smb(context["pathRoot"], parent_vault_path)
    smb_path = vault_path_to_smb(context["pathRoot"], vault_path_dir)
    data = context["client"].list_dir(context["fileAccessPointId"], parent_smb_path)
    items_remote = data.get("items") or []
    item_remote = None
    for item in items_remote:
        if _to_text(item.get("name")) == name and item.get("isDirectory") is True:
            item_remote = item
            break
    if item_remote is None:
        if context["isCheckMissingItems"]:
            obj_existing = get_obj_by_parent_name(context["vaultId"], parent_obj_id, name, is_attach_path=False)
            if obj_existing:
                delete_obj(obj_existing["objId"])
                update_state["countDeleted"] += 1
        return None

    _process_remote_item(context, smb_path, parent_obj_id, item_remote, update_state)
    obj_current = get_obj_by_parent_name(context["vaultId"], parent_obj_id, name, is_attach_path=False)
    return _to_text((obj_current or {}).get("objId")) or None


def _resolve_parent_obj_id_for_vault_path(vault_id: str, vault_path: str):
    segments, is_dir = parse_vault_path_for_lookup(vault_path)
    if not segments:
        return ""
    if is_dir:
        return resolve_obj_id_by_vault_path(vault_id, vault_path, is_wait=True) or ""
    parent_segments = segments[:-1]
    if not parent_segments:
        return ""
    parent_path = format_vault_path_from_segments(parent_segments, True)
    return resolve_obj_id_by_vault_path(vault_id, parent_path, is_wait=True) or ""


def format_vault_path_from_segments(segments: list[str], is_dir: bool):
    from path_service import format_vault_path

    return format_vault_path(segments, is_dir)


def update_file(body: dict[str, Any]):
    context = _load_update_context(body)

    def action():
        vault_path_input = _to_text(body.get("path"))
        if not vault_path_input or vault_path_input == "/":
            raise RuntimeError("path must point to one file")
        smb_path = vault_path_to_smb(context["pathRoot"], vault_path_input)

        segments, is_dir = parse_vault_path_for_lookup(vault_path_input)
        if is_dir or not segments:
            raise RuntimeError("path must point to one file")
        name = segments[-1]
        parent_obj_id = _resolve_parent_obj_id_for_vault_path(context["vaultId"], vault_path_input)
        parent_segments = segments[:-1]
        parent_vault_path = "/" if not parent_segments else format_vault_path_from_segments(parent_segments, True)
        parent_smb_path = vault_path_to_smb(context["pathRoot"], parent_vault_path)

        update_state = _empty_update_state()
        data = context["client"].list_dir(context["fileAccessPointId"], parent_smb_path)
        items_remote = data.get("items") or []
        item_remote = None
        for item in items_remote:
            if _to_text(item.get("name")) == name:
                item_remote = item
                break

        if item_remote is None:
            if context["isCheckMissingItems"]:
                obj_existing = get_obj_by_parent_name(context["vaultId"], parent_obj_id, name, is_attach_path=False)
                if obj_existing:
                    delete_obj(obj_existing["objId"])
                    update_state["countDeleted"] += 1
            return _build_update_result(
                context,
                vault_path_input,
                update_state,
                {"updateKind": "file", "isRecursive": False},
            )

        _process_remote_item(context, smb_path, parent_obj_id, item_remote, update_state)
        return _build_update_result(
            context,
            vault_path_input,
            update_state,
            {"updateKind": "file", "isRecursive": False},
        )

    return _run_update_with_task(
        context,
        body,
        task_type_for_update_kind("file", context["indexMode"]),
        {
            "path": _to_text(body.get("path")),
            "indexMode": context["indexMode"],
            "isForceRecreate": context["isForceRecreate"],
        },
        action,
    )


def update_dir(body: dict[str, Any]):
    context = _load_update_context(body)

    def action():
        vault_path_input = _to_text(body.get("path"))
        if not vault_path_input:
            raise RuntimeError("path is required")
        smb_path = vault_path_to_smb(context["pathRoot"], vault_path_input)
        is_recursive = body.get("isRecursive") is True
        update_state = _empty_update_state()
        segments, is_dir = parse_vault_path_for_lookup(vault_path_input)
        if segments and not is_dir:
            raise RuntimeError("path must point to one folder")
        parent_obj_id = _sync_dir_item(context, vault_path_input, update_state) if segments else ""
        if parent_obj_id is not None:
            _sync_dir(context, smb_path, _to_text(parent_obj_id), is_recursive, update_state)
        return _build_update_result(
            context,
            vault_path_input,
            update_state,
            {"updateKind": "dir", "isRecursive": is_recursive},
        )

    return _run_update_with_task(
        context,
        body,
        task_type_for_update_kind("dir", context["indexMode"]),
        {
            "path": _to_text(body.get("path")),
            "isRecursive": body.get("isRecursive") is True,
            "indexMode": context["indexMode"],
            "isForceRecreate": context["isForceRecreate"],
        },
        action,
    )


def update_file_path_only(body: dict[str, Any]):
    return update_file({**(body or {}), "indexMode": "pathOnly"})


def update_dir_path_only(body: dict[str, Any]):
    return update_dir({**(body or {}), "indexMode": "pathOnly"})


def scan_vault(body: dict[str, Any]):
    context = _load_update_context(body)
    is_delete_missing = body.get("mode") == "rebuild" or body.get("isCheckMissingItems") is True
    context["isCheckMissingItems"] = is_delete_missing

    def action():
        update_state = _empty_update_state()
        _sync_dir(context, context["pathRoot"], "", True, update_state)
        return _build_update_result(
            context,
            "/",
            update_state,
            {"updateKind": "dir", "isRecursive": True, "isVaultRoot": True, "mode": _to_text(body.get("mode")) or "incremental"},
        )

    return _run_update_with_task(
        context,
        body,
        task_type_for_update_kind("vault", context["indexMode"]),
        {
            "mode": _to_text(body.get("mode")) or "incremental",
            "indexMode": context["indexMode"],
        },
        action,
    )


def scan_vault_path_only(body: dict[str, Any]):
    return scan_vault({**(body or {}), "indexMode": "pathOnly"})
