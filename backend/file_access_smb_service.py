from __future__ import annotations

from typing import Any

import requests

from db import _to_text
from file_access_smb_client import (
    FileAccessSmbClient,
    _runtime_file_access_smb_key_path,
    list_file_access_smb_presets,
    load_file_access_smb_endpoint,
    reload_file_access_smb_config,
)


def _find_preset(endpoint_key: str):
    key_text = _to_text(endpoint_key)
    for preset in list_file_access_smb_presets():
        if preset["key"] == key_text:
            return preset
    return None


def _to_endpoint_item(preset: dict[str, Any], is_connected: bool, error_message: str = ""):
    error_text = _to_text(error_message)
    is_in_error = not is_connected or bool(error_text)
    return {
        "key": preset["key"],
        "label": preset["label"],
        "baseUrl": preset["baseUrl"],
        "username": preset["username"],
        "isAuthTokenConfigured": bool(preset.get("authToken")),
        "isPasswordConfigured": bool(preset.get("password")),
        "isConnected": is_connected,
        "isInError": is_in_error,
        "errorMessage": error_text,
    }


def _test_preset_connection(preset: dict[str, Any]):
    try:
        response = requests.get(f"{preset['baseUrl']}/health/ping", timeout=5)
        response.raise_for_status()
        data = response.json()
        if int(data.get("code", -1)) != 0:
            raise RuntimeError(data.get("message") or "file-access-smb health ping failed")
        username = _to_text(preset.get("username"))
        password = str(preset.get("password") or "")
        if username and password:
            client = FileAccessSmbClient(preset)
            client._login_if_possible()
            if not client.auth_token:
                raise RuntimeError("file-access-smb login failed")
        return _to_endpoint_item(preset, True, "")
    except Exception as error:
        return _to_endpoint_item(preset, False, str(error))


def get_file_access_smb_presets_payload():
    current_endpoint = load_file_access_smb_endpoint()
    current_key = _to_text(current_endpoint.get("key"))
    endpoint_items = []
    for preset in list_file_access_smb_presets():
        if preset["key"] == current_key:
            endpoint_items.append(_test_preset_connection(preset))
        else:
            endpoint_items.append(_to_endpoint_item(preset, False, ""))
    return {
        "endpointKeyCurrent": current_key,
        "endpointItems": endpoint_items,
    }


def test_file_access_smb_preset(endpoint_key: str):
    preset = _find_preset(endpoint_key)
    if not preset:
        raise RuntimeError("file-access-smb preset not found")
    return _test_preset_connection(preset)


def switch_file_access_smb_preset(endpoint_key: str):
    preset = _find_preset(endpoint_key)
    if not preset:
        raise RuntimeError("file-access-smb preset not found")
    current_endpoint = load_file_access_smb_endpoint()
    current_key = _to_text(current_endpoint.get("key"))
    if preset["key"] == current_key:
        endpoint_item = _test_preset_connection(preset)
        if endpoint_item["isInError"]:
            raise RuntimeError(endpoint_item["errorMessage"] or "file-access-smb connection failed")
        return {
            "endpointKeyCurrent": current_key,
            "endpointItem": endpoint_item,
        }

    endpoint_item = _test_preset_connection(preset)
    if endpoint_item["isInError"]:
        raise RuntimeError(endpoint_item["errorMessage"] or "file-access-smb connection failed")

    path = _runtime_file_access_smb_key_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(preset["key"], encoding="utf-8")
    reload_file_access_smb_config()
    return {
        "endpointKeyCurrent": preset["key"],
        "endpointItem": endpoint_item,
    }
