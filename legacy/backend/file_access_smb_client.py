from __future__ import annotations

import time
import json
import base64
from typing import Any

import requests
from flask import has_request_context, request

from config_loader import load_project_config
from db import get_dir_base

AUTH_TYPE_AUTH_JWT = "@wwf971/auth-jwt"


def _to_text(value: Any):
    return str(value or "").strip()


def _normalize_auth_provider(auth_config: Any):
    if not isinstance(auth_config, dict):
        auth_config = {}
    auth_type = _to_text(auth_config.get("type")) or "internal"
    ip = _to_text(auth_config.get("ip")) or _to_text(auth_config.get("host")) or "127.0.0.1"
    port = int(auth_config.get("port") or 9531)
    base_url = _to_text(auth_config.get("base_url") or auth_config.get("baseUrl"))
    if not base_url:
        base_url = f"http://{ip}:{port}"
    return {
        "type": auth_type,
        "baseUrl": base_url.rstrip("/"),
        "timeout": max(1, int(auth_config.get("timeout") or 20)),
    }


def _load_auth_provider():
    project_config = load_project_config(get_dir_base())
    return _normalize_auth_provider(project_config.get("auth"))


def _extract_request_auth_token():
    if not has_request_context():
        return ""
    auth_header = _to_text(request.headers.get("Authorization"))
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    token_header = _to_text(request.headers.get("X-Auth-Token"))
    if token_header:
        return token_header
    token_query = _to_text(request.args.get("authToken"))
    if token_query:
        return token_query
    if request.method == "POST":
        body = request.get_json(silent=True) or {}
        if isinstance(body, dict):
            token_body = _to_text(body.get("authToken"))
            if token_body:
                return token_body
    return _to_text(request.cookies.get("obsidian_access_smb_auth"))


def _decode_jwt_claims(token: str):
    token_text = _to_text(token)
    parts = token_text.split(".")
    if len(parts) != 3:
        return {}
    try:
        claims_text = parts[1]
        claims_text += "=" * (-len(claims_text) % 4)
        claims_json = base64.urlsafe_b64decode(claims_text.encode("utf-8")).decode("utf-8")
        claims = json.loads(claims_json)
    except (ValueError, TypeError, json.JSONDecodeError):
        return {}
    return claims if isinstance(claims, dict) else {}


def _is_auth_jwt_temporary_token(token: str):
    return _to_text(_decode_jwt_claims(token).get("token_type")) == "temp"


def _normalize_endpoint(item_key: str, raw_item: dict[str, Any]):
    return {
        "key": _to_text(item_key) or "local",
        "label": _to_text(raw_item.get("label") or raw_item.get("name") or item_key),
        "baseUrl": _to_text(raw_item.get("base_url") or raw_item.get("baseUrl") or "http://127.0.0.1:9400").rstrip("/"),
        "authToken": _to_text(raw_item.get("auth_token") or raw_item.get("authToken")),
        "username": _to_text(raw_item.get("username")),
        "password": str(raw_item.get("password") or ""),
    }


def _runtime_file_access_smb_key_path():
    return get_dir_base() / ".runtime" / "file_access_smb_key.txt"


def _read_runtime_file_access_smb_key():
    path = _runtime_file_access_smb_key_path()
    if not path.is_file():
        return ""
    return _to_text(path.read_text(encoding="utf-8"))


def list_file_access_smb_presets():
    project_config = load_project_config(get_dir_base())
    raw_items = project_config.get("file_access_smb") or {}
    presets = []
    if not isinstance(raw_items, dict):
        return presets
    for item_key, raw_item in raw_items.items():
        if not isinstance(raw_item, dict):
            continue
        presets.append(_normalize_endpoint(str(item_key), raw_item))
    return presets


def load_file_access_smb_endpoint(endpoint_id: str = ""):
    presets = list_file_access_smb_presets()
    if not presets:
        return _normalize_endpoint("local", {})
    key = _to_text(endpoint_id)
    if not key:
        runtime_key = _read_runtime_file_access_smb_key()
        if runtime_key:
            key = runtime_key
    if key:
        for preset in presets:
            if preset["key"] == key:
                return preset
    return presets[0]


def reload_file_access_smb_config():
    return load_file_access_smb_endpoint()


class FileAccessSmbClient:
    def __init__(self, endpoint: dict[str, Any]):
        self.endpoint = endpoint
        self.base_url = endpoint["baseUrl"]
        self.auth_token = endpoint.get("authToken") or ""
        self.temporary_token_by_token: dict[str, dict[str, Any]] = {}

    def _headers(self):
        auth_token = self._get_service_auth_token()
        return {"Authorization": f"Bearer {auth_token}"} if auth_token else {}

    def _with_auth_token(self, body: dict[str, Any]):
        body_next = dict(body or {})
        auth_token = self._get_service_auth_token()
        if auth_token:
            body_next["authToken"] = auth_token
        return body_next

    def _get_service_auth_token(self):
        if self._is_auth_jwt_enabled():
            request_token = _extract_request_auth_token()
            if request_token:
                if _is_auth_jwt_temporary_token(request_token):
                    return request_token
                return self._issue_temporary_token(request_token)
            source_token = self._get_auth_jwt_source_token()
            if not source_token:
                return ""
            if _is_auth_jwt_temporary_token(source_token):
                return source_token
            return self._issue_temporary_token(source_token)
        if not self.auth_token:
            self._login_if_possible()
        if not self.auth_token:
            return ""
        return self.auth_token

    def _is_auth_jwt_enabled(self):
        return _load_auth_provider().get("type") == AUTH_TYPE_AUTH_JWT

    def _get_auth_jwt_source_token(self):
        request_token = _extract_request_auth_token()
        if request_token:
            return request_token
        if self.auth_token:
            return self.auth_token
        self._login_if_possible()
        return self.auth_token

    def _issue_temporary_token(self, token: str):
        token_text = _to_text(token)
        if not token_text:
            return ""
        cached_item = self.temporary_token_by_token.get(token_text) or {}
        if _to_text(cached_item.get("token")) and int(cached_item.get("expires_at") or 0) > int(time.time()) + 30:
            return _to_text(cached_item.get("token"))
        auth_provider = _load_auth_provider()
        response = requests.post(
            f"{auth_provider['baseUrl']}/api/temporary-token",
            json={"token": token_text},
            timeout=auth_provider["timeout"],
        )
        response.raise_for_status()
        data = response.json()
        if int(data.get("code", -1)) != 0:
            raise RuntimeError(data.get("message") or "temporary token issue failed")
        data_item = data.get("data") or {}
        temporary_token = _to_text(data_item.get("token"))
        self.temporary_token_by_token[token_text] = {
            "token": temporary_token,
            "expires_at": int(data_item.get("expires_at") or 0),
        }
        return temporary_token

    def _login_if_possible(self):
        username = _to_text(self.endpoint.get("username"))
        password = str(self.endpoint.get("password") or "")
        if not username or not password:
            return
        response = requests.post(
            f"{self.base_url}/login",
            json={"username": username, "password": password},
            timeout=20,
        )
        response.raise_for_status()
        data = response.json()
        if int(data.get("code", -1)) != 0:
            raise RuntimeError(data.get("message") or "file-access-smb login failed")
        self.auth_token = str((data.get("data") or {}).get("token") or "")

    def _post_json(self, path: str, body: dict[str, Any]):
        response = requests.post(
            f"{self.base_url}{path}",
            json=self._with_auth_token(body),
            headers=self._headers(),
            timeout=60,
        )
        response.raise_for_status()
        data = response.json()
        if int(data.get("code", -1)) != 0:
            raise RuntimeError(data.get("message") or f"file-access-smb request failed: {path}")
        return data.get("data") or {}

    def list_dir(self, file_access_point_id: str, path: str):
        return self._post_json(
            "/fap-smb-external/explore/list",
            {
                "fileAccessPointId": file_access_point_id,
                "path": path,
            },
        )

    def rename_path(self, file_access_point_id: str, path: str, name_next: str):
        return self._post_json(
            "/fap-smb-external/explore/rename",
            {
                "fileAccessPointId": file_access_point_id,
                "path": path,
                "nextName": name_next,
            },
        )

    def download_file_bytes(self, file_access_point_id: str, path: str, max_size_bytes: int = 0):
        response = requests.post(
            f"{self.base_url}/fap-smb-external/explore/download",
            json=self._with_auth_token(
                {
                    "fileAccessPointId": file_access_point_id,
                    "path": path,
                }
            ),
            headers=self._headers(),
            timeout=120,
            stream=True,
        )
        response.raise_for_status()
        content_type = response.headers.get("content-type") or ""
        if "application/json" in content_type:
            data = response.json()
            if int(data.get("code", -1)) != 0:
                raise RuntimeError(data.get("message") or "file download failed")
        size_limit = max(0, int(max_size_bytes or 0))
        size_header = int(response.headers.get("content-length") or 0)
        if size_limit and size_header > size_limit:
            response.close()
            raise RuntimeError(f"file is larger than {size_limit} bytes")
        content = bytearray()
        for chunk in response.iter_content(chunk_size=256 * 1024):
            if not chunk:
                continue
            content.extend(chunk)
            if size_limit and len(content) > size_limit:
                response.close()
                raise RuntimeError(f"file is larger than {size_limit} bytes")
        response.close()
        return bytes(content)


def create_file_access_smb_client(endpoint_id: str = ""):
    return FileAccessSmbClient(load_file_access_smb_endpoint(endpoint_id))
