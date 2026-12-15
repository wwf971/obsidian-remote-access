from __future__ import annotations

import json
from typing import Any

from event_push.channels import (
    EVENT_CONNECTED,
    EVENT_ERROR,
    EVENT_HEARTBEAT,
    EVENT_INDEX_MESSAGE_UPDATE,
    EVENT_OBJ_UPDATE,
    EVENT_TASK_UPDATE,
    EVENT_VAULT_UPDATE,
)


def _to_text(value: Any):
    return str(value or "").strip()


def build_event_payload(event_name: str, **fields: Any):
    payload = {"eventName": event_name}
    for key, value in fields.items():
        if value is None:
            continue
        payload[key] = value
    return payload


def dumps_event_payload(payload: dict[str, Any]):
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)


def build_obj_update_payload(operation: str, vault_id: str, obj_id: str, index_status: int | None = None):
    return build_event_payload(
        EVENT_OBJ_UPDATE,
        sourceTable="obj",
        operation=operation,
        vaultId=_to_text(vault_id),
        objId=_to_text(obj_id),
        indexStatus=index_status,
    )


def build_index_message_update_payload(
    operation: str,
    vault_id: str,
    obj_id: str,
    message_status: int | None = None,
):
    return build_event_payload(
        EVENT_INDEX_MESSAGE_UPDATE,
        sourceTable="obj_index_message",
        operation=operation,
        vaultId=_to_text(vault_id),
        objId=_to_text(obj_id),
        messageStatus=message_status,
    )


def build_task_update_payload(
    operation: str,
    task_id: str,
    vault_id: str = "",
    task_status: int | None = None,
    task_type: str = "",
):
    return build_event_payload(
        EVENT_TASK_UPDATE,
        sourceTable="task",
        operation=operation,
        taskId=_to_text(task_id),
        vaultId=_to_text(vault_id),
        taskStatus=task_status,
        taskType=_to_text(task_type) or None,
    )


def build_vault_update_payload(operation: str, vault_id: str):
    return build_event_payload(
        EVENT_VAULT_UPDATE,
        sourceTable="vault",
        operation=operation,
        vaultId=_to_text(vault_id),
    )


def build_connected_payload():
    return build_event_payload(EVENT_CONNECTED)


def build_heartbeat_payload():
    return build_event_payload(EVENT_HEARTBEAT)


def build_error_payload(message: str):
    return build_event_payload(EVENT_ERROR, message=_to_text(message))
