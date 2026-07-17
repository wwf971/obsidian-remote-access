from __future__ import annotations

import os
from io import BytesIO
from typing import Any

from flask import Flask, Response, jsonify, request, send_file, send_from_directory
from flask_sock import Sock

from config_loader import load_project_config
from database_schema_service import check_database_schema, reinit_database
from database_service import get_database_presets_payload, switch_database_preset, test_database_preset
from elasticsearch_service import (
    get_elasticsearch_presets_payload,
    switch_elasticsearch_preset,
    test_elasticsearch_preset,
)
from file_access_smb_service import (
    get_file_access_smb_presets_payload,
    switch_file_access_smb_preset,
    test_file_access_smb_preset,
)
from file_access_smb_client import create_file_access_smb_client
from db import create_random_id, database_config, ensure_database_exists, get_dir_base, init_schema
from es_service import clear_es_vault, ensure_index, es_config, get_note_references, ping_es, search_asset_references, search_assets, search_obj
from index_service import process_obj_index
from login import has_request_permission, is_request_authorized, register_login_routes
from obj_service import (
    claim_messages,
    clear_vault_index_data,
    delete_obj,
    delete_tag,
    delete_vault,
    get_vault,
    get_message_list,
    get_obj,
    list_obj,
    list_stale_obj,
    list_tags,
    list_vaults,
    upsert_obj,
    upsert_tag,
    upsert_vault,
)
from scan_service import scan_vault, scan_vault_path_only, update_dir, update_dir_path_only, update_file, update_file_path_only
from path_service import normalize_smb_path, vault_path_to_smb
from event_push.register_routes import register_event_push_routes
from workspace_service import get_vault_image_file, list_vault_tree_children, rename_vault_file


app = Flask(__name__)
sock = Sock(app)
APP_BASE_ASSET_PLACEHOLDER = "/__APP_BASE__/"
is_database_bootstrap_ok = False
database_bootstrap_error_text = ""


def make_json_response(code: int, data: Any = None, message: str = ""):
    response_data = {"code": code}
    if data is not None:
        response_data["data"] = data
    if message:
        response_data["message"] = message
    return jsonify(response_data)


def request_body():
    return request.get_json(silent=True) or {}


def run_api(action, permission: str = "R"):
    try:
        if permission and not has_request_permission(permission):
            return make_json_response(-1, message="permission denied"), 403
        return make_json_response(0, data=action())
    except Exception as error:
        return make_json_response(-1, message=str(error)), 500


def get_vault_smb_context(vault_id: str):
    vault = get_vault(vault_id)
    if not vault:
        raise RuntimeError("obsidian access point not found")
    file_access_point_id = str(vault.get("fileAccessPointId") or "").strip()
    if not file_access_point_id:
        raise RuntimeError("obsidian access point fileAccessPointId is required")
    endpoint_id = str(vault.get("fileAccessSmbEndpointId") or "").strip()
    path_root = normalize_smb_path(vault.get("pathRoot") or "/")
    client = create_file_access_smb_client(endpoint_id)
    return {
        "vault": vault,
        "fileAccessPointId": file_access_point_id,
        "pathRoot": path_root,
        "client": client,
    }


def list_vault_smb_path(vault_id: str, path: str = ""):
    context = get_vault_smb_context(vault_id)
    path_target = normalize_smb_path(path or context["pathRoot"])
    data = context["client"].list_dir(context["fileAccessPointId"], path_target)
    items = data.get("items") if isinstance(data.get("items"), list) else []
    return {
        "vault": context["vault"],
        "path": path_target,
        "items": items,
        "itemCount": len(items),
    }


def get_vault_file_text(vault_id: str, path: str):
    context = get_vault_smb_context(vault_id)
    vault_path = str(path or "").strip()
    if not vault_path or vault_path == "/":
        raise RuntimeError("path must point to one file")
    smb_path = vault_path_to_smb(context["pathRoot"], vault_path)
    file_bytes = context["client"].download_file_bytes(context["fileAccessPointId"], smb_path)
    is_decode_lossy = False
    try:
        content_text = file_bytes.decode("utf-8")
    except UnicodeDecodeError:
        content_text = file_bytes.decode("utf-8", errors="replace")
        is_decode_lossy = True
    return {
        "vaultId": vault_id,
        "path": vault_path,
        "smbPath": smb_path,
        "contentText": content_text,
        "sizeBytes": len(file_bytes),
        "isDecodeLossy": is_decode_lossy,
    }


def get_build_dir():
    return get_dir_base() / "build"


def get_frontend_asset_base():
    forwarded_prefix = request.headers.get("X-Forwarded-Prefix", "").strip()
    if not forwarded_prefix:
        return "/"
    return f"/{forwarded_prefix.strip('/')}/"


def serve_frontend_page():
    build_dir = get_build_dir()
    index_file = build_dir / "index.html"
    if index_file.is_file():
        index_html = index_file.read_text(encoding="utf-8")
        index_html = index_html.replace(APP_BASE_ASSET_PLACEHOLDER, get_frontend_asset_base())
        return Response(index_html, mimetype="text/html")
    return make_json_response(-1, message=f"build not found: {build_dir}"), 404


@app.get("/health/ping")
def health_ping():
    return make_json_response(
        0,
        data={
            "service": "obsidian-access-smb",
            "isDatabaseBootstrapOk": is_database_bootstrap_ok,
            "databaseBootstrapErrorText": database_bootstrap_error_text,
        },
    )


@app.get("/health/database")
def health_database():
    return make_json_response(
        0,
        data={
            "databaseKey": database_config["key"],
            "databaseName": database_config["database_name"],
            "host": database_config["host"],
            "port": database_config["port"],
            "username": database_config["username"],
            "isDatabaseBootstrapOk": is_database_bootstrap_ok,
            "databaseBootstrapErrorText": database_bootstrap_error_text,
        },
    )


@app.get("/health/elasticsearch")
def health_elasticsearch():
    def action():
        return {
            "elasticsearchKey": es_config["key"],
            "url": es_config["url"],
            "indexName": es_config["index_name"],
            "isConnected": ping_es(),
        }

    return run_api(action)


@app.get("/database/presets")
@app.post("/database/presets")
def route_database_presets():
    return run_api(get_database_presets_payload)


@app.post("/database/test")
def route_database_test():
    body = request_body()
    database_key = str(body.get("databaseKey") or body.get("database_key") or "")
    return run_api(lambda: {"databaseItem": test_database_preset(database_key)})


@app.post("/database/switch")
def route_database_switch():
    body = request_body()
    database_key = str(body.get("databaseKey") or body.get("database_key") or "")
    return run_api(lambda: switch_database_preset(database_key), permission="W")


@app.post("/database/check")
def route_database_check():
    return run_api(check_database_schema)


@app.post("/database/reinit")
def route_database_reinit():
    return run_api(reinit_database, permission="W")


@app.get("/elasticsearch/presets")
@app.post("/elasticsearch/presets")
def route_elasticsearch_presets():
    return run_api(get_elasticsearch_presets_payload)


@app.post("/elasticsearch/test")
def route_elasticsearch_test():
    body = request_body()
    endpoint_key = str(body.get("endpointKey") or body.get("endpoint_key") or body.get("elasticsearchKey") or "")
    return run_api(lambda: {"endpointItem": test_elasticsearch_preset(endpoint_key)})


@app.post("/elasticsearch/switch")
def route_elasticsearch_switch():
    body = request_body()
    endpoint_key = str(body.get("endpointKey") or body.get("endpoint_key") or body.get("elasticsearchKey") or "")
    return run_api(lambda: switch_elasticsearch_preset(endpoint_key), permission="W")


@app.get("/file-access-smb/presets")
@app.post("/file-access-smb/presets")
def route_file_access_smb_presets():
    return run_api(get_file_access_smb_presets_payload)


@app.post("/file-access-smb/test")
def route_file_access_smb_test():
    body = request_body()
    endpoint_key = str(body.get("endpointKey") or body.get("endpoint_key") or body.get("fileAccessSmbKey") or "")
    return run_api(lambda: {"endpointItem": test_file_access_smb_preset(endpoint_key)})


@app.post("/file-access-smb/switch")
def route_file_access_smb_switch():
    body = request_body()
    endpoint_key = str(body.get("endpointKey") or body.get("endpoint_key") or body.get("fileAccessSmbKey") or "")
    return run_api(lambda: switch_file_access_smb_preset(endpoint_key), permission="W")


@app.get("/service/config")
def service_config():
    def action():
        project_config = load_project_config(get_dir_base())
        file_access_smb = project_config.get("file_access_smb") or {}
        file_access_smb_public = {}
        for key, item in file_access_smb.items():
            if not isinstance(item, dict):
                continue
            file_access_smb_public[key] = {
                "baseUrl": item.get("base_url") or item.get("baseUrl") or "",
                "username": item.get("username") or "",
                "isAuthTokenConfigured": bool(item.get("auth_token") or item.get("authToken")),
                "isPasswordConfigured": bool(item.get("password")),
            }
        return {
            "database": {
                "key": database_config["key"],
                "host": database_config["host"],
                "port": database_config["port"],
                "databaseName": database_config["database_name"],
                "username": database_config["username"],
            },
            "elasticsearch": {
                "key": es_config["key"],
                "url": es_config["url"],
                "indexName": es_config["index_name"],
            },
            "fileAccessSmb": file_access_smb_public,
        }

    return run_api(action)


register_login_routes(app, make_json_response)
register_event_push_routes(app, sock, run_api)


@app.before_request
def auth_guard():
    path = str(request.path or "")
    if path in ("/login", "/login/token", "/login/temporary-token", "/logout", "/health/ping"):
        return None
    protected_prefixes = (
        "/health/",
        "/service/",
        "/vault/",
        "/tag/",
        "/obj/",
        "/index/",
        "/scan/",
        "/update/",
        "/search/",
        "/task/",
        "/database/",
        "/elasticsearch/",
        "/file-access-smb/",
        "/login/check",
    )
    if not path.startswith(protected_prefixes):
        return None
    if is_request_authorized():
        return None
    return make_json_response(-1, message="unauthorized"), 401


@app.get("/vault/list")
@app.post("/vault/list")
def route_vault_list():
    return run_api(list_vaults)


@app.post("/vault/root/check")
def route_vault_root_check():
    body = request_body()
    vault_id = str(body.get("vaultId") or "").strip()
    return run_api(lambda: list_vault_smb_path(vault_id))


@app.post("/vault/explore/list")
def route_vault_explore_list():
    body = request_body()
    vault_id = str(body.get("vaultId") or "").strip()
    path = str(body.get("path") or "").strip()
    return run_api(lambda: list_vault_smb_path(vault_id, path))


@app.post("/vault/tree/children")
def route_vault_tree_children():
    return run_api(lambda: list_vault_tree_children(request_body()))


@app.post("/vault/file/text")
def route_vault_file_text():
    body = request_body()
    vault_id = str(body.get("vaultId") or "").strip()
    path = str(body.get("path") or "").strip()
    return run_api(lambda: get_vault_file_text(vault_id, path))


@app.post("/vault/file/bytes")
def route_vault_file_bytes():
    try:
        if not has_request_permission("R"):
            return make_json_response(-1, message="permission denied"), 403
        file_data = get_vault_image_file(request_body())
        return send_file(
            BytesIO(file_data["bytes"]),
            mimetype=file_data["mimeType"],
            as_attachment=False,
            download_name=file_data["fileName"],
            max_age=0,
        )
    except Exception as error:
        return make_json_response(-1, message=str(error)), 500


@app.post("/vault/upsert")
def route_vault_upsert():
    return run_api(lambda: upsert_vault(request_body()), permission="W")


@app.post("/vault/delete")
def route_vault_delete():
    body = request_body()
    return run_api(lambda: delete_vault(body.get("vaultId")), permission="W")


@app.get("/tag/list")
def route_tag_list():
    return run_api(list_tags)


@app.post("/tag/upsert")
def route_tag_upsert():
    return run_api(lambda: upsert_tag(request_body()), permission="W")


@app.post("/tag/delete")
def route_tag_delete():
    body = request_body()
    return run_api(lambda: delete_tag(body.get("tagId")), permission="W")


@app.post("/obj/list")
def route_obj_list():
    return run_api(lambda: list_obj(request_body()))


@app.get("/obj/get/<obj_id>")
def route_obj_get(obj_id: str):
    return run_api(lambda: get_obj(obj_id))


@app.post("/obj/upsert")
def route_obj_upsert():
    return run_api(lambda: upsert_obj(request_body()), permission="W")


@app.post("/obj/delete")
def route_obj_delete():
    body = request_body()
    return run_api(lambda: delete_obj(body.get("objId")), permission="W")


@app.post("/obj/rename")
def route_obj_rename():
    return run_api(lambda: rename_vault_file(request_body()), permission="W")


@app.get("/obj/stale/list")
def route_obj_stale_list():
    limit = int(request.args.get("limit") or 100)
    return run_api(lambda: list_stale_obj(limit))


@app.post("/index/ensure")
def route_index_ensure():
    return run_api(ensure_index, permission="W")


@app.post("/index/vault/clear")
def route_index_vault_clear():
    body = request_body()
    vault_id = str(body.get("vaultId") or "").strip()

    def action():
        result_db = clear_vault_index_data(vault_id)
        result_es = clear_es_vault(vault_id)
        return {
            **result_db,
            "countEsDeleted": result_es["countDeleted"],
            "indexName": result_es["indexName"],
        }

    return run_api(action, permission="W")


@app.post("/index/vault/reinit")
def route_index_vault_reinit():
    body = request_body()
    vault_id = str(body.get("vaultId") or "").strip()

    def action():
        result_reinit = reinit_database()
        result_db = clear_vault_index_data(vault_id)
        result_es = clear_es_vault(vault_id)
        return {
            **result_db,
            "isInitDbSuccess": result_reinit.get("isInitDbSuccess") is True,
            "sqlFiles": result_reinit.get("sqlFiles") or [],
            "countEsDeleted": result_es["countDeleted"],
            "indexName": result_es["indexName"],
        }

    return run_api(action, permission="W")


@app.get("/index/message/list")
def route_index_message_list():
    limit = int(request.args.get("limit") or 100)
    return run_api(lambda: get_message_list(limit))


@app.post("/index/message/claim")
def route_index_message_claim():
    body = request_body()
    worker_id = str(body.get("workerId") or create_random_id())
    limit = int(body.get("limit") or 20)
    lease_seconds = int(body.get("leaseSeconds") or 120)
    return run_api(lambda: claim_messages(worker_id, limit, lease_seconds), permission="W")


@app.post("/index/obj/process")
def route_index_obj_process():
    return run_api(lambda: process_obj_index(request_body()), permission="W")


@app.post("/update/file")
def route_update_file():
    return run_api(lambda: update_file(request_body()), permission="W")


@app.post("/update/file/path-only")
def route_update_file_path_only():
    return run_api(lambda: update_file_path_only(request_body()), permission="W")


@app.post("/update/dir")
def route_update_dir():
    return run_api(lambda: update_dir(request_body()), permission="W")


@app.post("/update/dir/path-only")
def route_update_dir_path_only():
    return run_api(lambda: update_dir_path_only(request_body()), permission="W")


@app.post("/scan/vault/run")
def route_scan_vault_run():
    return run_api(lambda: scan_vault(request_body()), permission="W")


@app.post("/scan/vault/path-only")
def route_scan_vault_path_only():
    return run_api(lambda: scan_vault_path_only(request_body()), permission="W")


@app.post("/search/query")
def route_search_query():
    return run_api(lambda: search_obj(request_body()))


@app.post("/asset/search")
def route_asset_search():
    return run_api(lambda: search_assets(request_body()))


@app.post("/asset/reference/list")
def route_asset_reference_list():
    return run_api(lambda: search_asset_references(request_body()))


@app.post("/note/reference/get")
def route_note_reference_get():
    return run_api(lambda: get_note_references(request_body()))


@app.get("/", defaults={"resource_path": ""})
@app.get("/<path:resource_path>")
def serve_frontend(resource_path: str):
    build_dir = get_build_dir()
    if resource_path:
        file_path = build_dir / resource_path
        if file_path.is_file():
            return send_from_directory(build_dir, resource_path)
    return serve_frontend_page()


@app.errorhandler(404)
def handle_not_found(_error):
    if request.method == "POST":
        return make_json_response(-1, message=f"POST endpoint not found: {request.path}"), 404
    if request.method == "GET":
        return serve_frontend_page()
    return make_json_response(-1, message=f"endpoint not found: {request.path}"), 404


@app.errorhandler(405)
def handle_method_not_allowed(_error):
    if request.method == "POST":
        return make_json_response(-1, message=f"POST method not allowed: {request.path}"), 405
    return make_json_response(-1, message=f"method not allowed: {request.path}"), 405


def bootstrap_app():
    global is_database_bootstrap_ok
    global database_bootstrap_error_text
    try:
        ensure_database_exists()
        init_schema()
        is_database_bootstrap_ok = True
        database_bootstrap_error_text = ""
    except Exception as error:
        is_database_bootstrap_ok = False
        database_bootstrap_error_text = str(error)


if __name__ == "__main__":
    bootstrap_app()
    port = int(os.environ.get("PORT", "9520"))
    app.run(host="0.0.0.0", port=port)
