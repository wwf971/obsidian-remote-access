from __future__ import annotations

from typing import Any

from psycopg import connect

from db import (
    _normalize_database_item,
    _runtime_database_key_path,
    _to_text,
    database_config,
    list_database_presets,
    reload_database_config,
)


def _find_preset(database_key: str):
    key_text = _to_text(database_key)
    for preset in list_database_presets():
        if preset["key"] == key_text:
            return preset
    return None


def _to_database_item(preset: dict[str, Any], is_connected: bool, error_message: str = ""):
    error_text = _to_text(error_message)
    is_in_error = not is_connected or bool(error_text)
    return {
        "key": preset["key"],
        "label": preset["label"],
        "host": preset["host"],
        "port": preset["port"],
        "databaseName": preset["database_name"],
        "username": preset["username"],
        "isConnected": is_connected,
        "isInError": is_in_error,
        "errorMessage": error_text,
    }


def _test_preset_connection(preset: dict[str, Any]):
    try:
        with connect(
            host=preset["host"],
            port=preset["port"],
            dbname=preset["database_name"],
            user=preset["username"],
            password=preset["password"],
            connect_timeout=5,
        ) as db:
            with db.cursor() as cursor:
                cursor.execute("select 1")
                cursor.fetchone()
        return _to_database_item(preset, True, "")
    except Exception as error:
        return _to_database_item(preset, False, str(error))


def get_database_presets_payload():
    current_key = _to_text(database_config.get("key"))
    database_items = []
    for preset in list_database_presets():
        if preset["key"] == current_key:
            database_items.append(_test_preset_connection(preset))
        else:
            database_items.append(_to_database_item(preset, False, ""))
    return {
        "endpointKeyCurrent": current_key,
        "databaseItems": database_items,
    }


def test_database_preset(database_key: str):
    preset = _find_preset(database_key)
    if not preset:
        raise RuntimeError("database preset not found")
    return _test_preset_connection(preset)


def switch_database_preset(database_key: str):
    preset = _find_preset(database_key)
    if not preset:
        raise RuntimeError("database preset not found")
    current_key = _to_text(database_config.get("key"))
    if preset["key"] == current_key:
        database_item = _test_preset_connection(preset)
        if database_item["isInError"]:
            raise RuntimeError(database_item["errorMessage"] or "database connection failed")
        return {
            "endpointKeyCurrent": current_key,
            "databaseItem": database_item,
        }

    database_item = _test_preset_connection(preset)
    if database_item["isInError"]:
        raise RuntimeError(database_item["errorMessage"] or "database connection failed")

    path = _runtime_database_key_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(preset["key"], encoding="utf-8")
    reload_database_config()
    return {
        "endpointKeyCurrent": preset["key"],
        "databaseItem": database_item,
    }
