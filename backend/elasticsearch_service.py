from __future__ import annotations

from typing import Any

from db import _to_text
from es_service import (
    _runtime_elasticsearch_key_path,
    es_config,
    list_elasticsearch_presets,
    ping_es_preset,
    reload_es_config,
)


def _find_preset(endpoint_key: str):
    key_text = _to_text(endpoint_key)
    for preset in list_elasticsearch_presets():
        if preset["key"] == key_text:
            return preset
    return None


def _to_endpoint_item(preset: dict[str, Any], is_connected: bool, error_message: str = ""):
    error_text = _to_text(error_message)
    is_in_error = not is_connected or bool(error_text)
    return {
        "key": preset["key"],
        "label": preset["label"],
        "url": preset["url"],
        "host": preset["host"],
        "port": preset["port"],
        "indexName": preset["index_name"],
        "isConnected": is_connected,
        "isInError": is_in_error,
        "errorMessage": error_text,
    }


def _test_preset_connection(preset: dict[str, Any]):
    try:
        if not ping_es_preset(preset):
            raise RuntimeError("elasticsearch ping failed")
        return _to_endpoint_item(preset, True, "")
    except Exception as error:
        return _to_endpoint_item(preset, False, str(error))


def get_elasticsearch_presets_payload():
    current_key = _to_text(es_config.get("key"))
    endpoint_items = []
    for preset in list_elasticsearch_presets():
        if preset["key"] == current_key:
            endpoint_items.append(_test_preset_connection(preset))
        else:
            endpoint_items.append(_to_endpoint_item(preset, False, ""))
    return {
        "endpointKeyCurrent": current_key,
        "endpointItems": endpoint_items,
    }


def test_elasticsearch_preset(endpoint_key: str):
    preset = _find_preset(endpoint_key)
    if not preset:
        raise RuntimeError("elasticsearch preset not found")
    return _test_preset_connection(preset)


def switch_elasticsearch_preset(endpoint_key: str):
    preset = _find_preset(endpoint_key)
    if not preset:
        raise RuntimeError("elasticsearch preset not found")
    current_key = _to_text(es_config.get("key"))
    if preset["key"] == current_key:
        endpoint_item = _test_preset_connection(preset)
        if endpoint_item["isInError"]:
            raise RuntimeError(endpoint_item["errorMessage"] or "elasticsearch connection failed")
        return {
            "endpointKeyCurrent": current_key,
            "endpointItem": endpoint_item,
        }

    endpoint_item = _test_preset_connection(preset)
    if endpoint_item["isInError"]:
        raise RuntimeError(endpoint_item["errorMessage"] or "elasticsearch connection failed")

    path = _runtime_elasticsearch_key_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(preset["key"], encoding="utf-8")
    reload_es_config()
    return {
        "endpointKeyCurrent": preset["key"],
        "endpointItem": endpoint_item,
    }
