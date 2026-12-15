from __future__ import annotations

from typing import Any

from psycopg import connect

from db import load_database_config
from event_push.channels import CHANNEL_FRONTEND_EVENT, CHANNEL_INDEX_WORKER_WAKE
from event_push.payload import build_event_payload, dumps_event_payload


def get_listen_db_config():
    database_config = load_database_config()
    return {
        "host": database_config["host"],
        "port": database_config["port"],
        "dbname": database_config["database_name"],
        "user": database_config["username"],
        "password": database_config["password"],
    }


def notify_channel(channel: str, payload_text: str):
    with connect(**get_listen_db_config(), autocommit=True) as db:
        with db.cursor() as cursor:
            cursor.execute("select pg_notify(%s, %s)", (channel, payload_text))


def notify_frontend_event(payload: dict[str, Any]):
    notify_channel(CHANNEL_FRONTEND_EVENT, dumps_event_payload(payload))


def notify_index_worker_wake(obj_id: str = ""):
    notify_channel(CHANNEL_INDEX_WORKER_WAKE, str(obj_id or ""))


def notify_custom_frontend_event(event_name: str, **fields: Any):
    notify_frontend_event(build_event_payload(event_name, **fields))
