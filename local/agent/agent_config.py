# the one config of the agent that matters to keep (data/agent.yaml), and where
# everything it keeps lies. design: ../doc/obsidian-remote-agent.md#the-config
#
# EVERYTHING THE AGENT KEEPS LIES BESIDE ITS PROGRAM, never under a user folder:
#
#   {dir}/agent/, protocol/      the program
#   {dir}/data/agent.yaml        the config: who it is, its places, its mounts, the vaults bound to it
#   {dir}/data/api.token         the token of its local api
#   {dir}/data/state/            what a scan makes again: cache.sqlite, index/{vaultId}/, mount/ (credential files)
#   {dir}/data/cache/asset/      the asset cache: bytes of files read from the shares, kept for a while (agent_cache.py)
#   {dir}/data/log/
#   {dir}/mnt/{name}/            the shares it mounted
#
# agent.yaml (the keys are those of the wire, camelCase):
#   agent          { apiUrl, serviceId, agentId, secret }   the parts of its join token; empty before it joined
#   label, zone ("+09"), heartbeatSec, scanIntervalMin (what a vault without its own has)
#   limit          { stageSizeMax }
#   cache          { ttlHour, sizeMaxMb, itemSizeMaxMb, cleanIntervalMin }   the asset cache (agent_cache.py)
#   locationList   [{ name, host, share, user, password, port? }]     the network places it knows
#   mountList      [{ name, location, isReadOnly }]                   the shares it keeps mounted
#   vaultList      [{ vaultId, name, mode, access, setting }]         the vaults bound to it
#
# the file is written whole whenever a part of it is set (a temporary file renamed over
# it, readable by its owner alone: it holds the secret and the passwords of the places).
#
# how it runs is not kept there, it is said by the environment (script-host/agent-host.sh):
#   OBSIDIAN_AGENT_DATA        the data folder          (default: ../data beside this folder)
#   OBSIDIAN_AGENT_MNT         where shares are mounted (default: ../mnt beside this folder)
#   OBSIDIAN_AGENT_HOST_ROOT   in a container: where the root of the machine is seen ("/host"); "" as a process
#   OBSIDIAN_AGENT_HOST_DIR    in a container: the folder of the agent as the machine names it
#   OBSIDIAN_AGENT_HOST_UID, _GID   whom the files of a mounted share are shown as owned by
#   OBSIDIAN_AGENT_RUN_MODE    container | process (what it says of itself)
#   OBSIDIAN_AGENT_MOUNT       "1": the machine lets it mount (the container was given the capability)
#   OBSIDIAN_AGENT_API_HOST, _PORT   where its local api listens

import copy
import os
import secrets
import threading
from pathlib import Path

import yaml

from agent_cache import setting_default_get as cache_setting_default_get
from remote_protocol import HEARTBEAT_SEC_DEFAULT

DIR_AGENT = Path(__file__).resolve().parent
# 1.1.0: notes written, notes and folders made (remote_protocol.AGENT_VERSION_WRITE)
AGENT_VERSION = "1.1.0"

ENV_DATA = "OBSIDIAN_AGENT_DATA"
ENV_MNT = "OBSIDIAN_AGENT_MNT"
ENV_HOST_ROOT = "OBSIDIAN_AGENT_HOST_ROOT"
ENV_HOST_DIR = "OBSIDIAN_AGENT_HOST_DIR"
ENV_HOST_UID = "OBSIDIAN_AGENT_HOST_UID"
ENV_HOST_GID = "OBSIDIAN_AGENT_HOST_GID"
ENV_RUN_MODE = "OBSIDIAN_AGENT_RUN_MODE"
ENV_MOUNT = "OBSIDIAN_AGENT_MOUNT"
ENV_API_HOST = "OBSIDIAN_AGENT_API_HOST"
ENV_API_PORT = "OBSIDIAN_AGENT_API_PORT"

API_PORT_DEFAULT = 45235
STAGE_SIZE_MAX_DEFAULT = 200 * 1024 * 1024
SCAN_INTERVAL_MIN_DEFAULT = 30
ZONE_DEFAULT = "+09"

AGENT_KEY_LIST = ["apiUrl", "serviceId", "agentId", "secret"]


def dir_data_default():
    return Path(os.environ.get(ENV_DATA) or DIR_AGENT.parent / "data")


def dir_mnt_default():
    return Path(os.environ.get(ENV_MNT) or DIR_AGENT.parent / "mnt")


def config_default():
    return {
        "agent": {key: "" for key in AGENT_KEY_LIST},
        "label": "", "zone": ZONE_DEFAULT, "heartbeatSec": HEARTBEAT_SEC_DEFAULT, "scanIntervalMin": SCAN_INTERVAL_MIN_DEFAULT,
        "limit": {"stageSizeMax": STAGE_SIZE_MAX_DEFAULT},
        "cache": cache_setting_default_get(),
        "locationList": [], "mountList": [], "vaultList": [],
    }


class AgentConfig:
    """the config, read once and written whole at every change. value is the mapping
    itself: read it under no lock (a change replaces lists, never edits one in place)."""

    def __init__(self, dir_data=None, dir_mnt=None):
        self.dir_data = Path(dir_data) if dir_data else dir_data_default()
        self.dir_mnt = Path(dir_mnt) if dir_mnt else dir_mnt_default()
        self.path = self.dir_data / "agent.yaml"
        self.dir_state = self.dir_data / "state"
        self.dir_log = self.dir_data / "log"
        self.dir_cache = self.dir_data / "cache" / "asset"
        self.path_token = self.dir_data / "api.token"
        self.host_root = os.environ.get(ENV_HOST_ROOT, "").rstrip("/")
        self.host_dir = os.environ.get(ENV_HOST_DIR, "").rstrip("/")
        self.run_mode = os.environ.get(ENV_RUN_MODE) or "process"
        self.lock = threading.RLock()
        self.dir_state.mkdir(parents=True, exist_ok=True)
        self.dir_log.mkdir(parents=True, exist_ok=True)
        self.value = config_default()
        if self.path.is_file():
            held = yaml.safe_load(self.path.read_text(encoding="utf-8")) or {}
            for key, default in config_default().items():
                found = held.get(key, default)
                self.value[key] = dict(default, **found) if isinstance(default, dict) and isinstance(found, dict) else found

    # ------------------------------------------------------------------ read

    @property
    def agent_id(self):
        return self.value["agent"].get("agentId") or ""

    @property
    def secret(self):
        return self.value["agent"].get("secret") or ""

    @property
    def is_joined(self):
        return all(self.value["agent"].get(key) for key in AGENT_KEY_LIST)

    def location_get(self, name):
        return next((one for one in self.value["locationList"] if one.get("name") == name), None)

    def mount_get(self, name):
        return next((one for one in self.value["mountList"] if one.get("name") == name), None)

    def vault_get(self, vault_id):
        return next((one for one in self.value["vaultList"] if one.get("vaultId") == vault_id), None)

    def token_get(self):
        """the token of the local api: made the first time it is asked for."""
        with self.lock:
            if not self.path_token.is_file():
                self.path_token.write_text(secrets.token_hex(24), encoding="utf-8")
                os.chmod(self.path_token, 0o600)
            return self.path_token.read_text(encoding="utf-8").strip()

    # ----------------------------------------------------------------- write

    def save(self):
        with self.lock:
            path_part = self.path.with_suffix(".yaml.part")
            path_part.write_text(yaml.safe_dump(self.value, sort_keys=False, allow_unicode=True), encoding="utf-8")
            os.chmod(path_part, 0o600)
            os.replace(path_part, self.path)

    def set(self, key, value):
        with self.lock:
            self.value[key] = copy.deepcopy(value)
            self.save()

    def list_item_set(self, key, id_name, item):
        """an item of a list put in the place of the one with its id, or added."""
        with self.lock:
            kept = [one for one in self.value[key] if one.get(id_name) != item.get(id_name)]
            self.value[key] = kept + [copy.deepcopy(item)]
            self.save()

    def list_item_remove(self, key, id_name, id_value):
        with self.lock:
            kept = [one for one in self.value[key] if one.get(id_name) != id_value]
            is_removed = len(kept) != len(self.value[key])
            self.value[key] = kept
            if is_removed:
                self.save()
            return is_removed
