from __future__ import annotations

import os
import random
import string
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Any

from psycopg import connect
from psycopg.rows import dict_row

from config_loader import load_project_config


def get_dir_base():
    dir_current = Path(__file__).resolve().parent
    return Path(os.environ.get("DIR_BASE", str(dir_current.parent))).resolve()


def _to_text(value: Any):
    return str(value or "").strip()


ID_RANDOM_LENGTH = 12
ID_RANDOM_CHARS = string.ascii_lowercase + string.digits


def create_random_id(length: int = ID_RANDOM_LENGTH):
    return "".join(random.choice(ID_RANDOM_CHARS) for _ in range(length))


def is_random_id(value: Any, length: int = ID_RANDOM_LENGTH):
    text = _to_text(value)
    if len(text) != length:
        return False
    return all(char in ID_RANDOM_CHARS for char in text)


def require_random_id(value: Any, field_name: str, length: int = ID_RANDOM_LENGTH):
    text = _to_text(value)
    if not text:
        raise RuntimeError(f"{field_name} is required")
    if not is_random_id(text, length):
        raise RuntimeError(f"{field_name} must be a {length}-char string of digits 0-9 and lowercase letters a-z")
    return text


def timezone_minute_current():
    offset = datetime.now().astimezone().utcoffset()
    if offset is None:
        return 0
    return int(offset.total_seconds() // 60)


def _normalize_database_item(item_key: str, raw_item: dict[str, Any]):
    return {
        "key": _to_text(item_key) or "default",
        "label": _to_text(raw_item.get("label") or raw_item.get("name") or item_key),
        "host": _to_text(raw_item.get("host") or raw_item.get("ip") or "127.0.0.1"),
        "port": int(raw_item.get("port") or 5432),
        "database_name": _to_text(raw_item.get("database_name") or "obsidian_access_smb"),
        "username": _to_text(raw_item.get("username") or "postgres"),
        "password": str(raw_item.get("password") or "postgres"),
    }


def _runtime_database_key_path():
    return get_dir_base() / ".runtime" / "database_key.txt"


def _read_runtime_database_key():
    path = _runtime_database_key_path()
    if not path.is_file():
        return ""
    return _to_text(path.read_text(encoding="utf-8"))


def list_database_presets():
    project_config = load_project_config(get_dir_base())
    raw_items = project_config.get("config_dbs") or {}
    presets = []
    if not isinstance(raw_items, dict):
        return presets
    for item_key, raw_item in raw_items.items():
        if not isinstance(raw_item, dict):
            continue
        presets.append(_normalize_database_item(str(item_key), raw_item))
    return presets


def load_database_config():
    presets = list_database_presets()
    if not presets:
        return _normalize_database_item("default", {})
    runtime_key = _read_runtime_database_key()
    if runtime_key:
        for preset in presets:
            if preset["key"] == runtime_key:
                return preset
    return presets[0]


database_config = load_database_config()


def reload_database_config():
    global database_config
    database_config = load_database_config()
    return database_config


def _to_admin_db_config():
    return {
        "host": database_config["host"],
        "port": database_config["port"],
        "dbname": os.environ.get("DB_BOOTSTRAP_NAME", "postgres"),
        "user": database_config["username"],
        "password": database_config["password"],
    }


def _to_runtime_db_config():
    return {
        "host": database_config["host"],
        "port": database_config["port"],
        "dbname": database_config["database_name"],
        "user": database_config["username"],
        "password": database_config["password"],
    }


def ensure_database_exists():
    database_name = str(database_config["database_name"])
    with connect(**_to_admin_db_config(), autocommit=True) as db:
        with closing(db.cursor()) as cursor:
            cursor.execute("select 1 from pg_database where datname = %s", (database_name,))
            if cursor.fetchone():
                return
            cursor.execute(f'create database "{database_name}"')


def run_in_transaction(action):
    db = None
    try:
        db = connect(**_to_runtime_db_config())
        db.autocommit = False
        result = action(db)
        db.commit()
        return result
    except Exception:
        if db is not None:
            db.rollback()
        raise
    finally:
        if db is not None:
            db.close()


def run_read(action):
    with connect(**_to_runtime_db_config(), row_factory=dict_row) as db:
        with closing(db.cursor()) as cursor:
            return action(cursor)


def init_schema():
    dir_base = get_dir_base()
    sql_files = [
        dir_base / "database" / "init_db.sql",
        dir_base / "database" / "event_push.sql",
    ]

    def action(db):
        with closing(db.cursor()) as cursor:
            for sql_file in sql_files:
                cursor.execute(sql_file.read_text(encoding="utf-8"))
        return True

    return run_in_transaction(action)
