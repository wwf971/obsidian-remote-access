from __future__ import annotations

import json
from contextlib import closing
from typing import Any

from psycopg.rows import dict_row

from db import create_random_id, require_random_id, run_in_transaction, run_read, timezone_minute_current
from event_push.channels import (
    TASK_STATUS_FAIL,
    TASK_STATUS_RUNNING,
    TASK_STATUS_SUCCESS,
    TASK_STATUS_TEXT_BY_CODE,
    TASK_TYPE_SCAN_VAULT,
    TASK_TYPE_SCAN_VAULT_PATH_ONLY,
    TASK_TYPE_UPDATE_DIR,
    TASK_TYPE_UPDATE_DIR_PATH_ONLY,
    TASK_TYPE_UPDATE_FILE,
    TASK_TYPE_UPDATE_FILE_PATH_ONLY,
)


def _to_text(value: Any):
    return str(value or "").strip()


def _row_task(row: dict[str, Any]):
    task_info = row.get("taskInfo")
    if isinstance(task_info, str):
        try:
            task_info = json.loads(task_info)
        except json.JSONDecodeError:
            task_info = {}
    if not isinstance(task_info, dict):
        task_info = {}
    return {
        "taskId": row.get("taskId"),
        "vaultId": row.get("vaultId"),
        "taskType": row.get("taskType"),
        "taskStatus": row.get("taskStatus"),
        "taskStatusText": row.get("taskStatusText"),
        "taskInfo": task_info,
        "createAt": row.get("createAt"),
        "createAtTimezone": row.get("createAtTimezone"),
        "updateAt": row.get("updateAt"),
        "updateAtTimezone": row.get("updateAtTimezone"),
        "startedAt": row.get("startedAt"),
        "startedAtTimezone": row.get("startedAtTimezone"),
        "finishedAt": row.get("finishedAt"),
        "finishedAtTimezone": row.get("finishedAtTimezone"),
    }


TASK_RETURNING_SQL = """
returning
  taskId as "taskId",
  vaultId as "vaultId",
  taskType as "taskType",
  taskStatus as "taskStatus",
  taskStatusText as "taskStatusText",
  taskInfo as "taskInfo",
  createAt as "createAt",
  createAtTimezone as "createAtTimezone",
  updateAt as "updateAt",
  updateAtTimezone as "updateAtTimezone",
  startedAt as "startedAt",
  startedAtTimezone as "startedAtTimezone",
  finishedAt as "finishedAt",
  finishedAtTimezone as "finishedAtTimezone"
"""


def create_task(vault_id: str, task_type: str, task_info: dict[str, Any] | None = None):
    task_id = create_random_id()
    vault_id_text = _to_text(vault_id)
    task_type_text = _to_text(task_type)
    if not task_type_text:
        raise RuntimeError("taskType is required")
    task_info_obj = task_info if isinstance(task_info, dict) else {}
    timezone_minute = timezone_minute_current()

    def action(db):
        with closing(db.cursor(row_factory=dict_row)) as cursor:
            cursor.execute(
                f"""
                insert into task(
                  taskId,
                  vaultId,
                  taskType,
                  taskStatus,
                  taskStatusText,
                  taskInfo,
                  startedAt,
                  startedAtTimezone,
                  createAtTimezone,
                  updateAtTimezone
                )
                values (%s, %s, %s, %s, %s, %s::jsonb, now(), %s, %s, %s)
                {TASK_RETURNING_SQL}
                """,
                (
                    task_id,
                    vault_id_text,
                    task_type_text,
                    TASK_STATUS_RUNNING,
                    TASK_STATUS_TEXT_BY_CODE[TASK_STATUS_RUNNING],
                    json.dumps(task_info_obj),
                    timezone_minute,
                    timezone_minute,
                    timezone_minute,
                ),
            )
            return _row_task(cursor.fetchone())

    return run_in_transaction(action)


def update_task_progress(task_id: str, task_info_patch: dict[str, Any] | None = None, task_status_text: str = ""):
    task_id_normalized = require_random_id(task_id, "taskId")
    patch = task_info_patch if isinstance(task_info_patch, dict) else {}
    status_text = _to_text(task_status_text) or TASK_STATUS_TEXT_BY_CODE[TASK_STATUS_RUNNING]
    timezone_minute = timezone_minute_current()

    def action(db):
        with closing(db.cursor(row_factory=dict_row)) as cursor:
            cursor.execute(
                f"""
                update task set
                  taskInfo = coalesce(taskInfo, '{{}}'::jsonb) || %s::jsonb,
                  taskStatusText = %s,
                  updateAt = now(),
                  updateAtTimezone = %s
                where taskId = %s
                  and taskStatus = %s
                {TASK_RETURNING_SQL}
                """,
                (
                    json.dumps(patch),
                    status_text,
                    timezone_minute,
                    task_id_normalized,
                    TASK_STATUS_RUNNING,
                ),
            )
            row = cursor.fetchone()
            if not row:
                return get_task(task_id_normalized)
            return _row_task(row)

    return run_in_transaction(action)


def _finish_task(task_id: str, task_status: int, task_info_patch: dict[str, Any] | None = None):
    task_id_normalized = require_random_id(task_id, "taskId")
    patch = task_info_patch if isinstance(task_info_patch, dict) else {}
    status_text = TASK_STATUS_TEXT_BY_CODE.get(task_status, "unknown")
    timezone_minute = timezone_minute_current()

    def action(db):
        with closing(db.cursor(row_factory=dict_row)) as cursor:
            cursor.execute(
                f"""
                update task set
                  taskStatus = %s,
                  taskStatusText = %s,
                  taskInfo = coalesce(taskInfo, '{{}}'::jsonb) || %s::jsonb,
                  finishedAt = now(),
                  finishedAtTimezone = %s,
                  updateAt = now(),
                  updateAtTimezone = %s
                where taskId = %s
                {TASK_RETURNING_SQL}
                """,
                (
                    task_status,
                    status_text,
                    json.dumps(patch),
                    timezone_minute,
                    timezone_minute,
                    task_id_normalized,
                ),
            )
            row = cursor.fetchone()
            if not row:
                raise RuntimeError("task not found")
            return _row_task(row)

    return run_in_transaction(action)


def finish_task(task_id: str, task_info_patch: dict[str, Any] | None = None):
    return _finish_task(task_id, TASK_STATUS_SUCCESS, task_info_patch)


def fail_task(task_id: str, error_text: str = "", task_info_patch: dict[str, Any] | None = None):
    patch = dict(task_info_patch or {})
    if error_text:
        patch["errorText"] = _to_text(error_text)[:2000]
    return _finish_task(task_id, TASK_STATUS_FAIL, patch)


def get_task(task_id: str):
    task_id_normalized = require_random_id(task_id, "taskId")

    def action(cursor):
        cursor.execute(
            """
            select
              taskId as "taskId",
              vaultId as "vaultId",
              taskType as "taskType",
              taskStatus as "taskStatus",
              taskStatusText as "taskStatusText",
              taskInfo as "taskInfo",
              createAt as "createAt",
              createAtTimezone as "createAtTimezone",
              updateAt as "updateAt",
              updateAtTimezone as "updateAtTimezone",
              startedAt as "startedAt",
              startedAtTimezone as "startedAtTimezone",
              finishedAt as "finishedAt",
              finishedAtTimezone as "finishedAtTimezone"
            from task
            where taskId = %s
            """,
            (task_id_normalized,),
        )
        row = cursor.fetchone()
        return _row_task(row) if row else None

    return run_read(action)


def delete_task(task_id: str):
    task_id_normalized = require_random_id(task_id, "taskId")

    def action(db):
        with closing(db.cursor(row_factory=dict_row)) as cursor:
            cursor.execute(
                f"""
                delete from task
                where taskId = %s
                  and taskStatus <> %s
                {TASK_RETURNING_SQL}
                """,
                (task_id_normalized, TASK_STATUS_RUNNING),
            )
            row = cursor.fetchone()
            if row:
                return _row_task(row)

            cursor.execute(
                """
                select taskStatus as "taskStatus"
                from task
                where taskId = %s
                """,
                (task_id_normalized,),
            )
            existing_row = cursor.fetchone()
            if existing_row:
                raise RuntimeError("running task cannot be deleted")
            raise RuntimeError("task not found")

    return run_in_transaction(action)


def list_tasks(body: dict[str, Any] | None = None):
    body = body or {}
    vault_id = _to_text(body.get("vaultId"))
    task_status_raw = body.get("taskStatus")
    limit = int(body.get("limit") or 50)
    clauses = []
    params: list[Any] = []
    if vault_id:
        clauses.append("vaultId = %s")
        params.append(vault_id)
    if task_status_raw is not None and str(task_status_raw).strip() != "":
        clauses.append("taskStatus = %s")
        params.append(int(task_status_raw))
    where_text = f"where {' and '.join(clauses)}" if clauses else ""
    params.append(limit)

    def action(cursor):
        cursor.execute(
            f"""
            select
              taskId as "taskId",
              vaultId as "vaultId",
              taskType as "taskType",
              taskStatus as "taskStatus",
              taskStatusText as "taskStatusText",
              taskInfo as "taskInfo",
              createAt as "createAt",
              createAtTimezone as "createAtTimezone",
              updateAt as "updateAt",
              updateAtTimezone as "updateAtTimezone",
              startedAt as "startedAt",
              startedAtTimezone as "startedAtTimezone",
              finishedAt as "finishedAt",
              finishedAtTimezone as "finishedAtTimezone"
            from task
            {where_text}
            order by updateAt desc
            limit %s
            """,
            tuple(params),
        )
        return [_row_task(row) for row in cursor.fetchall() or []]

    return run_read(action)


def task_type_for_update_kind(update_kind: str, index_mode: str = "full"):
    kind = _to_text(update_kind)
    is_path_only = _to_text(index_mode) == "pathOnly"
    if kind == "file":
        if is_path_only:
            return TASK_TYPE_UPDATE_FILE_PATH_ONLY
        return TASK_TYPE_UPDATE_FILE
    if kind == "dir":
        if is_path_only:
            return TASK_TYPE_UPDATE_DIR_PATH_ONLY
        return TASK_TYPE_UPDATE_DIR
    if is_path_only:
        return TASK_TYPE_SCAN_VAULT_PATH_ONLY
    return TASK_TYPE_SCAN_VAULT
