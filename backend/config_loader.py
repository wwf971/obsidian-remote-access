from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


class UniqueKeyLoader(yaml.SafeLoader):
    pass


def _construct_mapping_without_duplicate_keys(loader: UniqueKeyLoader, node, deep=False):
    mapping = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in mapping:
            line_number = key_node.start_mark.line + 1
            column_number = key_node.start_mark.column + 1
            raise ValueError(f"duplicate config key '{key}' at {loader.name}:{line_number}:{column_number}")
        value = loader.construct_object(value_node, deep=deep)
        mapping[key] = value
    return mapping


UniqueKeyLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    _construct_mapping_without_duplicate_keys,
)


def _deep_merge(value_base: Any, value_override: Any):
    if isinstance(value_base, dict) and isinstance(value_override, dict):
        value_merged = dict(value_base)
        for key, value in value_override.items():
            value_merged[key] = _deep_merge(value_merged.get(key), value)
        return value_merged
    return value_override if value_override is not None else value_base


def load_yaml_config_file(file_path: Path):
    if not file_path.is_file():
        return {}
    with file_path.open("r", encoding="utf-8") as file:
        loader = UniqueKeyLoader(file)
        loader.name = str(file_path)
        try:
            data = loader.get_single_data() or {}
        finally:
            loader.dispose()
    return data if isinstance(data, dict) else {}


def load_project_config(dir_base: Path):
    config_dir = dir_base / "config"
    config_default = load_yaml_config_file(config_dir / "config.yaml")
    config_local = load_yaml_config_file(config_dir / "config.0.yaml")
    config_merged = _deep_merge(config_default, config_local)
    for key in ("config_dbs", "elasticsearch", "file_access_smb", "vaults"):
        if not isinstance(config_merged.get(key), dict):
            config_merged[key] = {}
    if not isinstance(config_merged.get("obsidian_access_points"), list):
        config_merged["obsidian_access_points"] = []
    return config_merged
