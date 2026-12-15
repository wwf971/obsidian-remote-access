from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from elasticsearch import Elasticsearch

from config_loader import load_project_config
from db import get_dir_base


LINE_BREAK_RE = re.compile(r"\r\n|\n|\r")
NESTED_OBJECT_INDEX_LIMIT = 9000
INNER_HIT_SIZE_LIMIT = 100


def _to_text(value: Any):
    return str(value or "").strip()


def _inner_hit_size(value: Any, default_value: int = 50):
    return min(max(1, _to_int(value, default_value)), INNER_HIT_SIZE_LIMIT)


def _normalize_es_item(item_key: str, raw_item: dict[str, Any]):
    scheme = _to_text(raw_item.get("scheme")) or "http"
    host = _to_text(raw_item.get("host") or raw_item.get("ip") or "127.0.0.1")
    port = int(raw_item.get("port") or 9200)
    return {
        "key": _to_text(item_key) or "default",
        "label": _to_text(raw_item.get("label") or raw_item.get("name") or item_key),
        "scheme": scheme,
        "host": host,
        "port": port,
        "url": _to_text(raw_item.get("url")) or f"{scheme}://{host}:{port}",
        "index_name": _to_text(raw_item.get("index_name")) or "obsidian_access_smb_obj",
        "number_of_shards": int(raw_item.get("number_of_shards") or 1),
    }


def _runtime_elasticsearch_key_path():
    return get_dir_base() / ".runtime" / "elasticsearch_key.txt"


def _read_runtime_elasticsearch_key():
    path = _runtime_elasticsearch_key_path()
    if not path.is_file():
        return ""
    return _to_text(path.read_text(encoding="utf-8"))


def list_elasticsearch_presets():
    project_config = load_project_config(get_dir_base())
    raw_items = project_config.get("elasticsearch") or {}
    presets = []
    if not isinstance(raw_items, dict):
        return presets
    for item_key, raw_item in raw_items.items():
        if not isinstance(raw_item, dict):
            continue
        presets.append(_normalize_es_item(str(item_key), raw_item))
    return presets


def load_es_config():
    presets = list_elasticsearch_presets()
    if not presets:
        return _normalize_es_item("default", {})
    runtime_key = _read_runtime_elasticsearch_key()
    if runtime_key:
        for preset in presets:
            if preset["key"] == runtime_key:
                return preset
    return presets[0]


es_config = load_es_config()


def reload_es_config():
    global es_config
    es_config = load_es_config()
    return es_config


def create_es_client():
    return Elasticsearch(es_config["url"])


def get_obj_index_data_bulk(obj_ids: list[str]):
    ids = list(dict.fromkeys(_to_text(obj_id) for obj_id in obj_ids if _to_text(obj_id)))
    if not ids:
        return {}
    try:
        ensure_index()
        result = create_es_client().mget(
            index=es_config["index_name"],
            ids=ids,
            source=[
                "objId",
                "vaultId",
                "isDir",
                "isNote",
                "tagsId",
                "suffix",
                "sizeBytes",
                "modifiedAt",
                "modifiedAtTimezone",
                "indexVersion",
                "name",
                "path",
            ],
        )
    except Exception:
        return {}
    data_by_obj_id = {}
    for document in result.get("docs") or []:
        obj_id = _to_text(document.get("_id"))
        if obj_id and document.get("found") is True:
            data_by_obj_id[obj_id] = document.get("_source") or {}
    return data_by_obj_id


def build_index_body():
    def char_field():
        return {
            "type": "text",
            "analyzer": "charAnalyzerLowercase",
            "term_vector": "with_positions_offsets",
            "fields": {
                "keyword": {"type": "keyword"},
            },
        }

    return {
        "settings": {
            "number_of_shards": es_config["number_of_shards"],
            "analysis": {
                "analyzer": {
                    "charAnalyzerLowercase": {
                        "type": "custom",
                        "tokenizer": "charTokenizer",
                        "filter": ["lowercase"],
                    },
                },
                "tokenizer": {
                    "charTokenizer": {
                        "type": "pattern",
                        "pattern": "",
                    },
                },
            },
        },
        "mappings": {
            "dynamic": False,
            "properties": {
                "objId": {"type": "keyword"},
                "vaultId": {"type": "keyword"},
                "isDir": {"type": "boolean"},
                "isNote": {"type": "boolean"},
                "tagsId": {"type": "keyword"},
                "suffix": {"type": "keyword"},
                "isDeleted": {"type": "boolean"},
                "sizeBytes": {"type": "long"},
                "modifiedAt": {"type": "date"},
                "modifiedAtTimezone": {"type": "integer"},
                "indexVersion": {"type": "long"},
                "name": char_field(),
                "path": char_field(),
                "contentLines": {
                    "type": "nested",
                    "properties": {
                        "lineNo": {"type": "integer"},
                        "lineStartChar": {"type": "integer"},
                        "lineEndChar": {"type": "integer"},
                        "text": char_field(),
                    },
                },
                "linksVault": {
                    "type": "nested",
                    "properties": {
                        "linkText": {"type": "keyword"},
                        "objId": {"type": "keyword"},
                        "lineNo": {"type": "integer"},
                    },
                },
                "linksExternal": {
                    "type": "nested",
                    "properties": {
                        "linkText": {"type": "keyword"},
                        "url": {"type": "keyword"},
                    },
                },
            },
        },
    }


def ensure_index():
    es = create_es_client()
    index_name = es_config["index_name"]
    if es.indices.exists(index=index_name):
        es.indices.put_mapping(
            index=index_name,
            body={
                "properties": {
                    "isNote": {"type": "boolean"},
                },
            },
        )
        es.indices.put_mapping(
            index=index_name,
            body={
                "properties": {
                    "linksVault": {
                        "type": "nested",
                        "properties": {
                            "lineNo": {"type": "integer"},
                            "targetPath": {"type": "keyword"},
                        },
                    },
                },
            },
        )
        _validate_index_mapping(es, index_name)
        return {"indexName": index_name, "isCreated": False}
    es.indices.create(index=index_name, body=build_index_body())
    _validate_index_mapping(es, index_name)
    return {"indexName": index_name, "isCreated": True}


def _validate_index_mapping(es, index_name: str):
    mapping = es.indices.get_mapping(index=index_name)
    properties = ((mapping.get(index_name) or {}).get("mappings") or {}).get("properties") or {}
    if (properties.get("isNote") or {}).get("type") != "boolean":
        raise RuntimeError("Elasticsearch mapping error: isNote must be boolean")
    links_vault = properties.get("linksVault") or {}
    if links_vault.get("type") != "nested":
        raise RuntimeError("Elasticsearch mapping error: linksVault must be nested")
    links_properties = links_vault.get("properties") or {}
    if (links_properties.get("objId") or {}).get("type") != "keyword":
        raise RuntimeError("Elasticsearch mapping error: linksVault.objId must be keyword")


def clear_es_vault(vault_id: str):
    ensure_index()
    es = create_es_client()
    result = es.delete_by_query(
        index=es_config["index_name"],
        body={
            "query": {
                "term": {
                    "vaultId": _to_text(vault_id),
                },
            },
        },
        conflicts="proceed",
        refresh=True,
    )
    return {
        "indexName": es_config["index_name"],
        "countDeleted": int(result.get("deleted") or 0),
    }


def ping_es():
    es = create_es_client()
    return bool(es.ping())


def ping_es_preset(preset: dict[str, Any]):
    es = Elasticsearch(preset["url"])
    return bool(es.ping())


def split_text_lines(text: str):
    text_raw = str(text or "")
    lines = []
    index_start = 0
    line_no = 1
    for match in LINE_BREAK_RE.finditer(text_raw):
        index_end = match.start()
        lines.append(
            {
                "lineNo": line_no,
                "lineStartChar": index_start,
                "lineEndChar": index_end,
                "text": text_raw[index_start:index_end],
            }
        )
        line_no += 1
        index_start = match.end()
    lines.append(
        {
            "lineNo": line_no,
            "lineStartChar": index_start,
            "lineEndChar": len(text_raw),
            "text": text_raw[index_start:],
        }
    )
    return lines


def _format_es_date(value: Any):
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    text = str(value or "").strip()
    return text or None


def build_es_doc(obj: dict[str, Any], tags_id: list[str], text: str = "", vault_path: str = "", index_mode: str = "full"):
    is_dir = obj.get("isDir") is True
    is_note = obj.get("isNote") is True
    is_path_only = _to_text(index_mode) == "pathOnly"
    links_vault = list(obj.get("linksVault") or [])
    links_external = list(obj.get("linksExternal") or [])
    doc = {
        "objId": str(obj.get("objId") or ""),
        "vaultId": str(obj.get("vaultId") or ""),
        "isDir": is_dir,
        "isNote": is_note,
        "tagsId": tags_id,
        "suffix": str(obj.get("suffix") or ""),
        "isDeleted": obj.get("isDeleted") is True,
        "sizeBytes": int(obj.get("sizeBytes") or 0),
        "modifiedAt": _format_es_date(obj.get("modifiedAt")),
        "modifiedAtTimezone": obj.get("modifiedAtTimezone"),
        "indexVersion": int(obj.get("objVersion") or 0),
        "name": str(obj.get("name") or ""),
        "path": str(vault_path or ""),
        "linksVault": links_vault,
        "linksExternal": links_external,
    }
    if not is_dir and is_note and not is_path_only:
        content_lines = split_text_lines(text)
        nested_count = len(content_lines) + len(links_vault) + len(links_external)
        if nested_count <= NESTED_OBJECT_INDEX_LIMIT:
            doc["contentLines"] = content_lines
        else:
            doc["contentLines"] = []
    else:
        doc["contentLines"] = []
    return doc


def upsert_es_doc(obj: dict[str, Any], tags_id: list[str], text: str = "", vault_path: str = "", index_mode: str = "full"):
    ensure_index()
    es = create_es_client()
    doc = build_es_doc(obj, tags_id, text, vault_path, index_mode)
    version = int(obj.get("objVersion") or 1)
    es.index(
        index=es_config["index_name"],
        id=doc["objId"],
        document=doc,
        version=version,
        version_type="external_gte",
    )
    return {"objId": doc["objId"], "indexVersion": version}


def delete_es_doc(obj_id: str, obj_version: int):
    ensure_index()
    es = create_es_client()
    try:
        es.delete(
            index=es_config["index_name"],
            id=obj_id,
            version=int(obj_version or 1),
            version_type="external_gte",
        )
    except Exception as error:
        if "not_found" not in str(error).lower():
            raise
    return {"objId": obj_id, "indexVersion": int(obj_version or 0)}


def sort_line_hits(line_hits: list[dict[str, Any]]):
    return sorted(
        line_hits,
        key=lambda item: (
            int(item.get("lineNo") or 0),
            int(item.get("lineStartChar") or 0),
        ),
    )


def _to_int(value: Any, default_value: int = 0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default_value


def _total_value(total: Any):
    if isinstance(total, dict):
        return int(total.get("value") or 0)
    return int(total or 0)


def build_search_query(body: dict[str, Any]):
    query_text = str(body.get("query") or "").strip()
    obj_ids = [_to_text(item) for item in body.get("objIds") or [] if _to_text(item)]
    tags_id_include = [str(item) for item in body.get("tagsIdInclude") or [] if str(item)]
    tags_id_exclude = [str(item) for item in body.get("tagsIdExclude") or [] if str(item)]
    vault_id = _to_text(body.get("vaultId"))
    size = max(1, _to_int(body.get("limit", body.get("size")), 50))
    offset = max(0, _to_int(body.get("offset"), 0))
    is_content_search_disabled = body.get("isContentSearchDisabled") is True
    is_highlight_disabled = body.get("isHighlightDisabled") is True

    filter_items = [{"term": {"isDeleted": False}}]
    if vault_id:
        filter_items.append({"term": {"vaultId": vault_id}})
    if tags_id_include:
        filter_items.append({"terms": {"tagsId": tags_id_include}})
    if obj_ids:
        filter_items.append({"terms": {"objId": obj_ids}})
    if "isNote" in body:
        filter_items.append({"term": {"isNote": body.get("isNote") is True}})
    if "isDir" in body:
        filter_items.append({"term": {"isDir": body.get("isDir") is True}})

    must_not_items = []
    for tag_id in tags_id_exclude:
        must_not_items.append({"term": {"tagsId": tag_id}})

    should_items = []
    if query_text:
        should_items.extend(
            [
                {"match_phrase": {"name": query_text}},
                {"match_phrase": {"path": query_text}},
            ]
        )
        if not is_content_search_disabled:
            should_items.append(
                {
                    "nested": {
                        "path": "contentLines",
                        "query": {"match_phrase": {"contentLines.text": query_text}},
                        "inner_hits": {
                            "_source": [
                                "contentLines.lineNo",
                                "contentLines.lineStartChar",
                                "contentLines.lineEndChar",
                                "contentLines.text",
                            ],
                            "sort": [{"contentLines.lineNo": "asc"}],
                            "size": _inner_hit_size(body.get("lineSize"), 20),
                            "highlight": {
                                "pre_tags": ["[[HIGHLIGHT_START]]"],
                                "post_tags": ["[[HIGHLIGHT_END]]"],
                                "fields": {
                                    "contentLines.text": {
                                        "type": "fvh",
                                        "number_of_fragments": 0,
                                    },
                                },
                            },
                        },
                    },
                }
            )

    must_items = []
    if should_items:
        must_items.append(
            {
                "bool": {
                    "should": should_items,
                    "minimum_should_match": 1,
                },
            }
        )

    query_body = {
        "size": size,
        "from": offset,
        "query": {
            "bool": {
                "filter": filter_items,
                "must_not": must_not_items,
                "must": must_items,
            }
        },
    }
    if query_text and not is_highlight_disabled:
        query_body["highlight"] = {
            "pre_tags": ["[[HIGHLIGHT_START]]"],
            "post_tags": ["[[HIGHLIGHT_END]]"],
            "fields": {
                "name": {"type": "fvh", "number_of_fragments": 0},
                "path": {"type": "fvh", "number_of_fragments": 0},
            },
        }
    return query_body


def count_asset_references(asset_obj_id: str, vault_id: str = ""):
    asset_obj_id_text = _to_text(asset_obj_id)
    if not asset_obj_id_text:
        return 0
    filter_items = [
        {"term": {"isDeleted": False}},
        {"term": {"isNote": True}},
        {
            "nested": {
                "path": "linksVault",
                "query": {"term": {"linksVault.objId": asset_obj_id_text}},
            },
        },
    ]
    vault_id_text = _to_text(vault_id)
    if vault_id_text:
        filter_items.insert(1, {"term": {"vaultId": vault_id_text}})
    es = create_es_client()
    result = es.count(
        index=es_config["index_name"],
        body={
            "query": {
                "bool": {
                    "filter": filter_items,
                },
            },
        },
    )
    return int(result.get("count") or 0)


def attach_asset_reference_counts(items: list[dict[str, Any]], vault_id: str = ""):
    for item in items:
        item["referenceCount"] = count_asset_references(_to_text(item.get("objId")), vault_id)
    return items


def attach_asset_reference_counts_from_map(items: list[dict[str, Any]], count_by_obj_id: dict[str, int]):
    for item in items:
        item["referenceCount"] = int(count_by_obj_id.get(_to_text(item.get("objId"))) or 0)
    return items


def sort_items_by_id_order(items: list[dict[str, Any]], obj_ids: list[str]):
    order_by_id = {obj_id: index for index, obj_id in enumerate(obj_ids)}
    return sorted(items, key=lambda item: order_by_id.get(_to_text(item.get("objId")), len(order_by_id)))


def search_obj(body: dict[str, Any]):
    ensure_index()
    es = create_es_client()
    query_body = build_search_query(body)
    result = es.search(index=es_config["index_name"], body=query_body)
    hits = []
    for hit in result.get("hits", {}).get("hits", []):
        source = hit.get("_source") or {}
        line_hits = []
        inner_hits = hit.get("inner_hits", {}).get("contentLines", {}).get("hits", {}).get("hits", [])
        for line_hit in inner_hits:
            line_source = line_hit.get("_source") or {}
            line_highlight = line_hit.get("highlight", {}).get("contentLines.text") or []
            line_hits.append(
                {
                    "lineNo": line_source.get("lineNo"),
                    "lineStartChar": line_source.get("lineStartChar"),
                    "lineEndChar": line_source.get("lineEndChar"),
                    "text": line_source.get("text", ""),
                    "highlightText": line_highlight[0] if line_highlight else "",
                }
            )
        line_hits = sort_line_hits(line_hits)
        hits.append(
            {
                "objId": source.get("objId"),
                "vaultId": source.get("vaultId"),
                "name": source.get("name"),
                "path": source.get("path"),
                "isDir": source.get("isDir") is True,
                "isNote": source.get("isNote") is True,
                "suffix": source.get("suffix") or "",
                "sizeBytes": int(source.get("sizeBytes") or 0),
                "score": hit.get("_score"),
                "highlight": hit.get("highlight") or {},
                "lineHits": line_hits,
            }
        )
    return {
        "total": result.get("hits", {}).get("total", {}),
        "totalValue": _total_value(result.get("hits", {}).get("total")),
        "offset": int(query_body.get("from") or 0),
        "limit": int(query_body.get("size") or 0),
        "isMore": int(query_body.get("from") or 0) + len(hits) < _total_value(result.get("hits", {}).get("total")),
        "items": hits,
    }


def search_assets(body: dict[str, Any]):
    body = body or {}
    is_referenced_only = body.get("isReferencedOnly") is True
    query_text = _to_text(body.get("query"))
    if not query_text and not is_referenced_only:
        raise RuntimeError("enter asset search text, or enable referenced only")
    body_next = {
        **body,
        "isNote": False,
        "isDir": False,
        "isContentSearchDisabled": True,
        "isHighlightDisabled": True,
    }
    if not is_referenced_only:
        result = search_obj(body_next)
        result["items"] = attach_asset_reference_counts(result["items"], _to_text(body.get("vaultId")))
        return result

    return search_assets_referenced(body_next)


def list_referenced_asset_buckets(vault_id: str, size: int):
    ensure_index()
    filter_items = [
        {"term": {"isDeleted": False}},
        {"term": {"isNote": True}},
    ]
    vault_id_text = _to_text(vault_id)
    if vault_id_text:
        filter_items.insert(1, {"term": {"vaultId": vault_id_text}})
    es = create_es_client()
    result = es.search(
        index=es_config["index_name"],
        body={
            "size": 0,
            "query": {
                "bool": {
                    "filter": filter_items,
                },
            },
            "aggs": {
                "links": {
                    "nested": {"path": "linksVault"},
                    "aggs": {
                        "assets": {
                            "terms": {
                                "field": "linksVault.objId",
                                "size": max(1, size),
                            },
                        },
                    },
                },
            },
        },
    )
    buckets = result.get("aggregations", {}).get("links", {}).get("assets", {}).get("buckets", [])
    return [
        {
            "objId": _to_text(bucket.get("key")),
            "referenceCount": int(bucket.get("doc_count") or 0),
        }
        for bucket in buckets
        if _to_text(bucket.get("key"))
    ]


def search_assets_referenced(body: dict[str, Any]):
    offset_target = max(0, _to_int(body.get("offset"), 0))
    limit_target = max(1, _to_int(body.get("limit", body.get("size")), 50))
    query_text = _to_text(body.get("query"))
    bucket_size = max(offset_target + limit_target * 8, 10000)
    buckets = list_referenced_asset_buckets(_to_text(body.get("vaultId")), bucket_size)
    count_by_obj_id = {item["objId"]: item["referenceCount"] for item in buckets}
    obj_ids = [item["objId"] for item in buckets]
    if not obj_ids:
        return {
            "total": {"value": 0, "relation": "eq"},
            "totalValue": 0,
            "offset": offset_target,
            "limit": limit_target,
            "isMore": False,
            "items": [],
        }
    result = search_obj({
        **body,
        "objIds": obj_ids,
        "offset": offset_target,
        "limit": limit_target,
    })
    items = attach_asset_reference_counts_from_map(result["items"], count_by_obj_id)
    is_more = result.get("isMore") is True
    total_value = int(result.get("totalValue") or 0)
    return {
        "total": {"value": total_value, "relation": "gte" if is_more else "eq"},
        "totalValue": total_value,
        "offset": offset_target,
        "limit": limit_target,
        "isMore": is_more,
        "items": items[:limit_target],
    }


def search_asset_references(body: dict[str, Any]):
    ensure_index()
    es = create_es_client()
    asset_obj_id = _to_text(body.get("assetObjId") or body.get("objId"))
    asset_obj_ids = [_to_text(item) for item in body.get("objIds") or [] if _to_text(item)]
    if asset_obj_id:
        asset_obj_ids.insert(0, asset_obj_id)
    asset_obj_ids = list(dict.fromkeys(asset_obj_ids))
    if not asset_obj_ids:
        raise RuntimeError("assetObjId is required")
    vault_id = _to_text(body.get("vaultId"))
    obj_id_query = (
        {"term": {"linksVault.objId": asset_obj_ids[0]}}
        if len(asset_obj_ids) == 1
        else {"terms": {"linksVault.objId": asset_obj_ids}}
    )
    filter_items = [
        {"term": {"isDeleted": False}},
        {
            "nested": {
                "path": "linksVault",
                "query": obj_id_query,
                "inner_hits": {
                    "_source": [
                        "linksVault.linkText",
                        "linksVault.objId",
                        "linksVault.lineNo",
                        "linksVault.lineText",
                    ],
                    "size": _inner_hit_size(body.get("lineSize"), 50),
                },
            },
        },
    ]
    if vault_id:
        filter_items.insert(1, {"term": {"vaultId": vault_id}})
    result = es.search(
        index=es_config["index_name"],
        body={
            "size": int(body.get("size") or 50),
            "query": {
                "bool": {
                    "filter": filter_items,
                },
            },
            "sort": [{"path.keyword": "asc"}],
        },
    )
    items = _build_reference_items_from_hits(result)
    return {
        "total": result.get("hits", {}).get("total", {}),
        "items": items,
    }


def _build_reference_items_from_hits(result: dict[str, Any]):
    items = []
    for hit in result.get("hits", {}).get("hits", []):
        source = hit.get("_source") or {}
        link_hits = hit.get("inner_hits", {}).get("linksVault", {}).get("hits", {}).get("hits", [])
        line_items = []
        for link_hit in link_hits:
            link_source = link_hit.get("_source") or {}
            line_items.append(
                {
                    "linkText": link_source.get("linkText") or "",
                    "lineNo": link_source.get("lineNo"),
                    "lineText": link_source.get("lineText") or "",
                }
            )
        line_items = sorted(line_items, key=lambda item: int(item.get("lineNo") or 0))
        items.append(
            {
                "objId": source.get("objId"),
                "vaultId": source.get("vaultId"),
                "name": source.get("name"),
                "path": source.get("path"),
                "isNote": source.get("isNote") is True,
                "lineItems": line_items,
            }
        )
    return items


def get_note_references(body: dict[str, Any]):
    ensure_index()
    es = create_es_client()
    vault_id = _to_text(body.get("vaultId"))
    obj_id = _to_text(body.get("objId"))
    path = _normalize_vault_path_text(body.get("path"))
    if not vault_id:
        raise RuntimeError("vaultId is required")
    if not obj_id and not path:
        raise RuntimeError("path is required")

    source = _get_reference_source(es, vault_id, obj_id, path)
    if not source:
        raise RuntimeError("note not found in index")
    if source.get("isNote") is not True:
        raise RuntimeError("path must point to one note file")

    current_obj_id = _to_text(source.get("objId"))
    current_obj_ids = _get_reference_obj_ids_by_path(es, vault_id, _to_text(source.get("path"))) if path else []
    if current_obj_id:
        current_obj_ids.insert(0, current_obj_id)
    current_obj_ids = list(dict.fromkeys([obj_id for obj_id in current_obj_ids if obj_id]))
    link_items = source.get("linksVault") if isinstance(source.get("linksVault"), list) else []
    forward_items = _build_forward_reference_items(es, vault_id, link_items)
    backlink_items = search_asset_references({
        "vaultId": vault_id,
        "objIds": current_obj_ids,
        "size": int(body.get("size") or 50),
        "lineSize": int(body.get("lineSize") or 100),
    })["items"]
    return {
        "currentItem": _build_reference_obj_item(source),
        "forwardItems": forward_items,
        "backlinkItems": backlink_items,
    }


def _normalize_vault_path_text(value: Any):
    text = _to_text(value).replace("\\", "/")
    if not text:
        return ""
    while "//" in text:
        text = text.replace("//", "/")
    if not text.startswith("/"):
        text = f"/{text}"
    return text


def _get_reference_source(es, vault_id: str, obj_id: str, path: str):
    if obj_id:
        try:
            result = es.get(index=es_config["index_name"], id=obj_id)
        except Exception:
            return None
        source = result.get("_source") or {}
        if _to_text(source.get("vaultId")) == vault_id and source.get("isDeleted") is not True:
            return source
        return None

    result = es.search(
        index=es_config["index_name"],
        body={
            "size": 1,
            "query": {
                "bool": {
                    "filter": [
                        {"term": {"vaultId": vault_id}},
                        {"term": {"path.keyword": path}},
                        {"term": {"isDeleted": False}},
                    ],
                },
            },
        },
    )
    hits = result.get("hits", {}).get("hits", [])
    if not hits:
        return None
    return hits[0].get("_source") or {}


def _get_reference_obj_ids_by_path(es, vault_id: str, path: str):
    path_text = _to_text(path)
    if not path_text:
        return []
    result = es.search(
        index=es_config["index_name"],
        body={
            "size": 20,
            "_source": ["objId"],
            "query": {
                "bool": {
                    "filter": [
                        {"term": {"vaultId": vault_id}},
                        {"term": {"path.keyword": path_text}},
                        {"term": {"isDeleted": False}},
                    ],
                },
            },
        },
    )
    return [
        _to_text((hit.get("_source") or {}).get("objId"))
        for hit in result.get("hits", {}).get("hits", [])
        if _to_text((hit.get("_source") or {}).get("objId"))
    ]


def _build_reference_obj_item(source: dict[str, Any]):
    return {
        "objId": source.get("objId"),
        "vaultId": source.get("vaultId"),
        "name": source.get("name"),
        "path": source.get("path"),
        "isDir": source.get("isDir") is True,
        "isNote": source.get("isNote") is True,
        "suffix": source.get("suffix") or "",
        "sizeBytes": int(source.get("sizeBytes") or 0),
    }


def _build_forward_reference_items(es, vault_id: str, link_items: list[dict[str, Any]]):
    line_items_by_obj_id: dict[str, list[dict[str, Any]]] = {}
    obj_ids = []
    for link_item in link_items:
        obj_id = _to_text(link_item.get("objId"))
        if not obj_id:
            continue
        if obj_id not in line_items_by_obj_id:
            line_items_by_obj_id[obj_id] = []
            obj_ids.append(obj_id)
        line_items_by_obj_id[obj_id].append(
            {
                "lineNo": link_item.get("lineNo"),
                "lineText": link_item.get("lineText") or "",
                "linkText": link_item.get("linkText") or "",
                "targetPath": link_item.get("targetPath") or "",
            }
        )

    source_by_obj_id = _get_reference_sources_by_obj_id(es, vault_id, obj_ids)
    items = []
    for obj_id in obj_ids:
        source = source_by_obj_id.get(obj_id) or {"objId": obj_id, "vaultId": vault_id}
        line_items = sorted(line_items_by_obj_id[obj_id], key=lambda item: int(item.get("lineNo") or 0))
        item = _build_reference_obj_item(source)
        if not item.get("path") and line_items:
            item["path"] = line_items[0].get("targetPath") or ""
        item["lineItems"] = line_items
        items.append(item)
    return items


def _get_reference_sources_by_obj_id(es, vault_id: str, obj_ids: list[str]):
    obj_id_items = [_to_text(obj_id) for obj_id in obj_ids if _to_text(obj_id)]
    if not obj_id_items:
        return {}
    result = es.search(
        index=es_config["index_name"],
        body={
            "size": len(obj_id_items),
            "query": {
                "bool": {
                    "filter": [
                        {"term": {"vaultId": vault_id}},
                        {"terms": {"objId": obj_id_items}},
                        {"term": {"isDeleted": False}},
                    ],
                },
            },
        },
    )
    return {
        _to_text((hit.get("_source") or {}).get("objId")): hit.get("_source") or {}
        for hit in result.get("hits", {}).get("hits", [])
        if _to_text((hit.get("_source") or {}).get("objId"))
    }
