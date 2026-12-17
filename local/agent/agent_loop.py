# the local agent of obsidian-remote: one process at home that reads vaults, keeps the cloud
# and its own index updated, and does what the provider asks through its queue.
# design: ../doc/obsidian-remote-agent.md
#
# START READING HERE: Agent.op_run(op, params). EVERY op of the agent is named in ONE table
# (Agent.OP_TABLE: op -> method), and is asked two ways and done the same way for both:
#   a task of the provider      taken from the queue of the agent, its signature checked
#                               (remote_protocol.task_verify), its result written as a row
#                               (a#{agentId} / task#{taskId})
#   the local api               agent_http.py, on the loopback address
#
# what runs while the agent runs (Agent.start):
#   the task loop      queue.receive (long polling) -> a pool of workers, so a search never waits
#                      behind another task; a scan runs in a thread of its own vault and its task is
#                      answered at once
#   the cache cleaner  every cleanIntervalMin: what expired in the asset cache removed (agent_cache.py)
#   the beat           every few seconds: the cloud connected (again before its credential ends),
#                      the vaults settled with what the provider says is bound, the mounts ensured,
#                      the scans that are due started; every heartbeatSec, and whenever something
#                      changed: the state row of the agent (a#{agentId} / state)
#
# the provider is the truth of which vaults are bound here: the answer of agentConnect lists
# them, and the agent drops what is no longer listed.
#
#   agent_memory_start(dir_data, agent_id, secret, table, queue, bucket)    an agent on a table, a
#       queue and a bucket in memory, its threads started: the tests, a whole stack on one machine

import platform
import socket
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

from agent_access import access_make, access_reach_check
from agent_cache import AssetCache
from agent_cloud import CloudAws, CloudError, CloudMemory
from agent_config import AGENT_KEY_LIST, AGENT_VERSION, AgentConfig
from agent_error import CODE_BAD, CODE_NOT_FOUND, CODE_NOT_READY, AgentError, answer_error, answer_ok
from agent_mount import MountManager
from agent_scan import META_SCAN_LAST
from agent_search import PathCache
from agent_store import Store
from agent_vault import Vault
from remote_protocol import (
    ACCESS_KIND_LIST,
    CODE_FAILURE,
    MODE_AWS,
    MODE_LIST,
    OP_AGENT_INFO,
    OP_CACHE_CLEAR,
    OP_CREDENTIAL_REFRESH,
    OP_DIR_LIST,
    OP_FILE_MOVE,
    OP_FILE_REFRESH,
    OP_FILE_SEARCH,
    OP_FILE_STAGE,
    OP_FOLDER_CREATE,
    OP_LOCATION_LIST,
    OP_LOCATION_REMOVE,
    OP_LOCATION_SET,
    OP_MOUNT_ADD,
    OP_MOUNT_LIST,
    OP_MOUNT_REMOVE,
    OP_NOTE_CREATE,
    OP_NOTE_WRITE,
    OP_SETTING_SET,
    OP_VAULT_BIND,
    OP_VAULT_SCAN,
    OP_VAULT_SCAN_STOP,
    OP_VAULT_UNBIND,
    OP_WRITE_LIST,
    SK_STATE,
    join_token_read,
    pk_agent,
    result_row_build,
    task_verify,
)

# ops of the local api alone: no task asks them
OP_JOIN = "join"
OP_VAULT_LIST = "vaultList"

TASK_WORKER = 8
BEAT_SEC = 5
MOUNT_ENSURE_SEC = 60
DIR_ENTRY_MAX = 2000
# a task that only reads is not answered when it waited this long: whoever asked is gone
TASK_STALE_MS = 5 * 60 * 1000
# a write whoever asked waits for (a note written, a note or a folder made) is NOT DONE when it waited
# this long in the queue: the page was told long ago that the agent did not answer, and a note written
# minutes later would write over what was done since
TASK_WRITE_STALE_MS = 2 * 60 * 1000
OP_READ_LIST = [OP_AGENT_INFO, OP_LOCATION_LIST, OP_MOUNT_LIST, OP_DIR_LIST, OP_FILE_SEARCH, OP_FILE_STAGE, OP_FILE_REFRESH]
LOCATION_NAME_MAX = 40
HEARTBEAT_SEC_MIN = 10


def time_ms():
    return int(time.time() * 1000)


class Agent:
    def __init__(self, config, cloud=None):
        self.config = config
        self.cloud = cloud if cloud is not None else CloudAws(config)
        self.store = Store(config.dir_state / "cache.sqlite")
        self.path_cache = PathCache(self.store)
        self.mount = MountManager(config)
        # the bytes of files read from the shares, kept for a while: what a page asks for again is not read again
        self.cache = AssetCache(config.dir_cache, config.value.get("cache"))
        self.vault_by_id = {}
        self.vault_lock = threading.RLock()
        self.stop_event = threading.Event()
        self.state_event = threading.Event()
        self.thread_list = []
        self.pool = None
        self.http = None
        self.time_started_ms = time_ms()
        for spec in config.value["vaultList"]:
            self.vault_by_id[spec["vaultId"]] = Vault(self, spec)

    # =================================================================== ops

    def op_run(self, op, params=None):
        """one op done -> { code, message, data }. never raises."""
        method_name = self.OP_TABLE.get(op)
        if method_name is None:
            return answer_error(CODE_BAD, f"the agent has no op {op}")
        try:
            return answer_ok(getattr(self, method_name)(params if isinstance(params, dict) else {}))
        except AgentError as error:
            return answer_error(error.code, error.message, error.data)
        except Exception as error:  # noqa: BLE001
            traceback.print_exc()
            return answer_error(CODE_FAILURE, f"{type(error).__name__}: {error}")

    OP_TABLE = {
        # the agent itself
        OP_AGENT_INFO: "op_agent_info",
        OP_SETTING_SET: "op_setting_set",
        OP_CREDENTIAL_REFRESH: "op_credential_refresh",
        OP_JOIN: "op_join",
        # the network places it knows
        OP_LOCATION_LIST: "op_location_list",
        OP_LOCATION_SET: "op_location_set",
        OP_LOCATION_REMOVE: "op_location_remove",
        # the shares it mounted
        OP_MOUNT_LIST: "op_mount_list",
        OP_MOUNT_ADD: "op_mount_add",
        OP_MOUNT_REMOVE: "op_mount_remove",
        # looking around
        OP_DIR_LIST: "op_dir_list",
        # vaults
        OP_VAULT_LIST: "op_vault_list",
        OP_VAULT_BIND: "op_vault_bind",
        OP_VAULT_UNBIND: "op_vault_unbind",
        OP_VAULT_SCAN: "op_vault_scan",
        OP_VAULT_SCAN_STOP: "op_vault_scan_stop",
        # what a page reads through the agent
        OP_FILE_SEARCH: "op_file_search",
        OP_FILE_STAGE: "op_file_stage",
        OP_FILE_REFRESH: "op_file_refresh",
        # its asset cache
        OP_CACHE_CLEAR: "op_cache_clear",
        # what changes a vault (an editable one)
        OP_FILE_MOVE: "op_file_move",
        OP_NOTE_WRITE: "op_note_write",
        OP_NOTE_CREATE: "op_note_create",
        OP_FOLDER_CREATE: "op_folder_create",
    }

    # ------------------------------------------------------- the agent itself

    def state_build(self):
        """what the agent says of itself: the answer of agentInfo, and its state row."""
        value = self.config.value
        return {
            "timeMs": time_ms(), "version": AGENT_VERSION, "label": value.get("label") or "", "zone": value.get("zone") or "",
            "agentId": self.config.agent_id, "timeStartedMs": self.time_started_ms,
            "host": {"name": socket.gethostname(), "platform": f"{platform.system()} {platform.machine()}", "python": platform.python_version()},
            "runMode": self.config.run_mode,
            "cloud": {"isConnected": bool(self.cloud.is_connected), "message": self.cloud.message},
            "capability": {"mount": self.mount.capability(), "smb": self.smb_capability()},
            "locationList": [self.location_public(one) for one in value["locationList"]],
            "mountList": self.mount.list(),
            "vaultList": [vault.state_public() for vault in self.vault_list()],
            "cache": self.cache.stat(),
        }

    def smb_capability(self):
        try:
            import smbclient  # noqa: F401
        except ImportError:
            return {"isSupported": False, "why": "the agent was installed without the library smbprotocol"}
        return {"isSupported": True, "why": ""}

    def op_agent_info(self, params):
        return self.state_build()

    def op_setting_set(self, params):
        if "label" in params:
            self.config.set("label", str(params["label"] or "")[:80])
        if "zone" in params:
            self.config.set("zone", str(params["zone"] or ""))
        if "heartbeatSec" in params:
            self.config.set("heartbeatSec", max(HEARTBEAT_SEC_MIN, int(params["heartbeatSec"])))
        if "scanIntervalMin" in params:
            self.config.set("scanIntervalMin", max(0, int(params["scanIntervalMin"])))
        if "cache" in params:
            if not isinstance(params["cache"], dict):
                raise AgentError(CODE_BAD, "cache is a mapping: { ttlHour, sizeMaxMb, itemSizeMaxMb, cleanIntervalMin }")
            try:
                self.config.set("cache", self.cache.setting_set(params["cache"]))
            except ValueError as error:
                raise AgentError(CODE_BAD, str(error)) from None
        self.state_changed()
        return self.state_build()

    def op_credential_refresh(self, params):
        self.connect_now()
        return {}

    def op_join(self, params):
        """the agent given the space it is of (its join token): who it is, where the backend is asked."""
        found = join_token_read(params.get("token"))
        if found is None:
            raise AgentError(CODE_BAD, "that is no join token: copy it whole from the page that made the agent")
        if self.cloud.is_memory:
            raise AgentError(CODE_BAD, "an agent of a stack in memory joins nothing")
        self.config.set("agent", {key: found[key] for key in AGENT_KEY_LIST})
        # the token is kept whatever happens now: a backend away is asked again by the beat
        try:
            self.connect_now()
        except AgentError as error:
            return {"agentId": self.config.agent_id, "isConnected": False, "message": error.message}
        return {"agentId": self.config.agent_id, "isConnected": True, "message": ""}

    # ------------------------------------------------------- network places

    def location_public(self, location):
        """a place without its password."""
        return {key: location.get(key) for key in ("name", "host", "share", "user") if location.get(key) is not None}

    def op_location_list(self, params):
        return {"locationList": [self.location_public(one) for one in self.config.value["locationList"]]}

    def op_location_set(self, params):
        name = str(params.get("name") or "").strip()
        if not name or len(name) > LOCATION_NAME_MAX:
            raise AgentError(CODE_BAD, f"a place has a name of 1 to {LOCATION_NAME_MAX} characters")
        if not params.get("host") or not params.get("share"):
            raise AgentError(CODE_BAD, "a place names its host and its share")
        known = self.config.location_get(name) or {}
        location = {
            "name": name, "host": str(params["host"]).strip(), "share": str(params["share"]).strip("/\\ "), "user": str(params.get("user") or ""),
            # a place set again without a password keeps the one it had
            "password": str(params["password"]) if params.get("password") is not None else str(known.get("password") or ""),
        }
        if params.get("port"):
            location["port"] = int(params["port"])
        self.config.list_item_set("locationList", "name", location)
        self.state_changed()
        return {"location": self.location_public(location)}

    def op_location_remove(self, params):
        name = params.get("name")
        used = [mount["name"] for mount in self.config.value["mountList"] if mount.get("location") == name]
        used += [vault.get("name") or vault["vaultId"] for vault in self.config.value["vaultList"] if (vault.get("access") or {}).get("location") == name]
        if used:
            raise AgentError(-8, f"the place is used by {used[0]}: remove that first", {"reason": "locationUsed"})
        if not self.config.list_item_remove("locationList", "name", name):
            raise AgentError(CODE_NOT_FOUND, f"the agent knows no network place named {name}", {"reason": "locationUnknown"})
        self.state_changed()
        return {}

    # ----------------------------------------------------------------- mounts

    def op_mount_list(self, params):
        return {"mountList": self.mount.list(), "capability": self.mount.capability()}

    def op_mount_add(self, params):
        mount = self.mount.add(params.get("name"), params.get("location"), bool(params.get("isReadOnly", True)))
        self.state_changed()
        return {"mount": mount}

    def op_mount_remove(self, params):
        self.mount.remove(params.get("name"))
        self.state_changed()
        return {}

    # ---------------------------------------------------------- looking around

    def op_dir_list(self, params):
        """one folder listed, folders first, by name; and whether it looks like a vault."""
        access = access_make(params.get("access"), self.config)
        path = str(params.get("path") or "")
        try:
            entry_list = access.list(path)
        except AgentError:
            raise
        except OSError as error:
            raise AgentError(CODE_NOT_READY, f"the folder was not listed: {type(error).__name__}: {error}", {"reason": "folderUnreachable"})
        has_obsidian = any(entry["name"] == ".obsidian" and entry["isDir"] for entry in entry_list)
        shown_list = sorted(({"name": entry["name"], "isDir": bool(entry["isDir"])} for entry in entry_list if not entry["name"].startswith(".")), key=lambda entry: (not entry["isDir"], entry["name"].lower()))
        return {"entryList": shown_list[:DIR_ENTRY_MAX], "hasObsidian": has_obsidian, "isMore": len(shown_list) > DIR_ENTRY_MAX, "access": access.describe()}

    # ----------------------------------------------------------------- vaults

    def vault_list(self):
        with self.vault_lock:
            return list(self.vault_by_id.values())

    def vault_get(self, vault_id):
        with self.vault_lock:
            vault = self.vault_by_id.get(vault_id)
        if vault is None:
            raise AgentError(CODE_NOT_FOUND, "the vault is not bound to this agent", {"reason": "vaultUnbound"})
        return vault

    def spec_read(self, spec):
        if not isinstance(spec, dict) or not spec.get("vaultId"):
            raise AgentError(CODE_BAD, "vault is { vaultId, name, mode, access, setting }")
        access = spec.get("access")
        if not isinstance(access, dict) or access.get("kind") not in ACCESS_KIND_LIST:
            raise AgentError(CODE_BAD, f"access.kind is one of {', '.join(ACCESS_KIND_LIST)}")
        mode = spec.get("mode") or MODE_LIST[0]
        if mode not in MODE_LIST:
            raise AgentError(CODE_BAD, f"mode is one of {', '.join(MODE_LIST)}")
        # an access the agent cannot make (a place it does not know) is refused now, not at the first scan
        access_make(access, self.config)
        return {"vaultId": str(spec["vaultId"]), "name": str(spec.get("name") or ""), "mode": mode, "access": dict(access), "setting": dict(spec.get("setting") or {})}

    def vault_bind(self, spec):
        """a vault bound here, or its binding changed -> the vault."""
        spec = self.spec_read(spec)
        with self.vault_lock:
            vault = self.vault_by_id.get(spec["vaultId"])
            self.config.list_item_set("vaultList", "vaultId", spec)
            if vault is None:
                vault = Vault(self, spec)
                self.vault_by_id[spec["vaultId"]] = vault
                try:
                    vault.adopt()
                except Exception as error:  # noqa: BLE001  not adopted: its first scan gives new ids and writes every row
                    self.log(f"vault {spec['name']}: the rows of the table were not adopted: {type(error).__name__}: {error}")
            else:
                vault.spec = spec
        return vault

    def op_vault_list(self, params):
        return {"vaultList": [dict(vault.spec, state=vault.state_public()) for vault in self.vault_list()]}

    def op_vault_bind(self, params):
        vault = self.vault_bind(params.get("vault"))
        vault.state_write()
        self.state_changed()
        return {"vault": vault.state_public(), "reachMessage": vault.reach_message() or ""}

    def vault_unbind(self, vault_id, is_purged=False):
        with self.vault_lock:
            vault = self.vault_by_id.pop(vault_id, None)
            self.config.list_item_remove("vaultList", "vaultId", vault_id)
        if vault is not None:
            vault.drop(is_purged)
        return vault is not None

    def op_vault_unbind(self, params):
        self.vault_unbind(params.get("vaultId"), bool(params.get("isPurged")))
        self.state_changed()
        return {}

    def op_vault_scan(self, params):
        vault = self.vault_get(params.get("vaultId"))
        is_started = vault.scan_start(bool(params.get("isFull")))
        self.state_changed()
        return {"isStarted": is_started, "isRunning": True}

    def op_vault_scan_stop(self, params):
        return {"isStopped": self.vault_get(params.get("vaultId")).scan_stop()}

    # ------------------------------------------- what a page reads through it

    def op_file_search(self, params):
        return self.vault_get(params.get("vaultId")).search(params.get("query"), params.get("mode") or "path", params.get("limit"), params.get("kind"))

    def op_file_stage(self, params):
        self.cloud_require()
        return self.vault_get(params.get("vaultId")).stage(params.get("fileIdList"), bool(params.get("isRefreshed")))

    def op_file_refresh(self, params):
        return self.vault_get(params.get("vaultId")).refresh(params.get("fileId"), bool(params.get("isForced")))

    # ------------------------------------------------ what changes a vault

    def op_file_move(self, params):
        return self.vault_get(params.get("vaultId")).move(params)

    def op_note_write(self, params):
        self.cloud_require()
        return self.vault_get(params.get("vaultId")).note_write(params)

    def op_note_create(self, params):
        self.cloud_require()
        return self.vault_get(params.get("vaultId")).note_create(params)

    def op_folder_create(self, params):
        self.cloud_require()
        return self.vault_get(params.get("vaultId")).folder_create(params)

    # ------------------------------------------------------------ its asset cache

    def op_cache_clear(self, params):
        vault_id = params.get("vaultId")
        if vault_id is not None and (not isinstance(vault_id, str) or not vault_id):
            raise AgentError(CODE_BAD, "vaultId is the id of a vault, or left out for every vault")
        count = self.cache.drop(vault_id) if vault_id else self.cache.clear()
        self.state_changed()
        return {"removedCount": count, "cache": self.cache.stat()}

    # ============================================================== the cloud

    def cloud_require(self):
        if not self.cloud.is_connected:
            raise AgentError(CODE_NOT_READY, f"the cloud is not reached: {self.cloud.message}", {"reason": "cloudAway"})

    def connect_now(self):
        try:
            self.connected(self.cloud.connect())
        except CloudError as error:
            raise AgentError(CODE_NOT_READY, str(error), {"reason": "cloudAway"})

    def connected(self, data):
        """the agent connected just now: what the provider says of it is taken."""
        if not data:
            return
        if data.get("heartbeatSec"):
            self.config.value["heartbeatSec"] = max(HEARTBEAT_SEC_MIN, int(data["heartbeatSec"]))
        if isinstance(data.get("vaultList"), list):
            self.vault_settle(data["vaultList"])
        self.log(f"connected: {len(self.vault_by_id)} vault(s) bound")
        self.state_changed()

    def vault_settle(self, spec_list):
        """the vaults brought to what the provider says is bound here: what is missing bound,
        what is no longer listed dropped (its cache; its rows are the provider's to remove)."""
        listed_id_set = set()
        for spec in spec_list:
            try:
                self.vault_bind(spec)
                listed_id_set.add(spec.get("vaultId"))
            except AgentError as error:
                listed_id_set.add(spec.get("vaultId") if isinstance(spec, dict) else None)
                self.log(f"a vault the provider lists was not bound: {error.message}")
        for vault_id in [one for one in self.vault_by_id if one not in listed_id_set]:
            self.log(f"vault {vault_id} is no longer bound here: its cache is dropped")
            self.vault_unbind(vault_id)

    # ========================================================== what runs

    def log(self, message):
        print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message}", flush=True)

    def state_changed(self):
        self.state_event.set()

    def state_write(self):
        if not self.cloud.is_connected or not self.config.agent_id:
            return
        try:
            self.cloud.table.put(dict(self.state_build(), pk=pk_agent(self.config.agent_id), sk=SK_STATE))
        except Exception as error:  # noqa: BLE001  said again at the next beat
            self.log(f"state not written: {type(error).__name__}: {error}")

    def start(self, is_http=False):
        self.pool = ThreadPoolExecutor(max_workers=TASK_WORKER, thread_name_prefix="task")
        if is_http:
            from agent_http import http_start

            self.http = http_start(self)
        for name, target in (("beat", self.beat_loop), ("task", self.task_loop)):
            thread = threading.Thread(target=target, name=name, daemon=True)
            thread.start()
            self.thread_list.append(thread)
        self.thread_list.append(self.cache.cleaner_start(self.stop_event, lambda result: self.log(
            f"cache cleaned: {result['removedCount']} file(s), {result['byteRemoved']} bytes")))
        return self

    def stop(self):
        self.stop_event.set()
        self.state_event.set()
        for vault in self.vault_list():
            vault.scan_stop(wait_sec=20)
        # a mount talks through the network of this process (its container): left mounted, it would be
        # dead once the process is gone (agent_mount.py)
        for message in self.mount.release_all():
            self.log(f"a mount not taken off: {message}")
        for thread in self.thread_list:
            thread.join(self.cloud.receive_wait_sec + 5)
        if self.pool is not None:
            self.pool.shutdown(wait=True)
        if self.http is not None:
            self.http.shutdown()
        self.store.close()
        self.cache.close()

    def beat_loop(self):
        time_state = 0.0
        time_mount = 0.0
        while not self.stop_event.is_set():
            try:
                self.connected(self.cloud.ensure())
                now = time.time()
                if now - time_mount >= MOUNT_ENSURE_SEC:
                    time_mount = now
                    if self.mount.ensure_all():
                        self.state_event.set()
                self.scan_due_start()
                if self.state_event.is_set() or now - time_state >= int(self.config.value.get("heartbeatSec") or 60):
                    self.state_event.clear()
                    time_state = now
                    self.state_write()
            except Exception:  # noqa: BLE001  the beat goes on whatever one round met
                traceback.print_exc()
            self.state_event.wait(BEAT_SEC)

    def scan_due_start(self):
        """a vault is looked at again every scanIntervalMin of its setting. one this agent never
        scanned is due at once (it was bound while the agent was away, or bound to this agent after
        another): scanIntervalMin 0 is the only way to say a vault is never scanned by itself."""
        now_ms = time_ms()
        for vault in self.vault_list():
            interval_min = int(vault.setting.get("scanIntervalMin", self.config.value.get("scanIntervalMin") or 0) or 0)
            if interval_min <= 0 or vault.is_scanning:
                continue
            if vault.mode == MODE_AWS and not self.cloud.is_connected:
                continue
            with vault.report.lock:
                time_end_ms = vault.report.scan["timeEndMs"]
            time_last_ms = max(int(self.store.meta_get(vault.vault_id, META_SCAN_LAST, 0) or 0), time_end_ms)
            if now_ms - time_last_ms >= interval_min * 60000:
                vault.scan_start(False)

    def task_loop(self):
        while not self.stop_event.is_set():
            if not self.cloud.is_connected:
                self.stop_event.wait(1)
                continue
            try:
                queue = self.cloud.queue
                found_list = queue.receive(wait_sec=self.cloud.receive_wait_sec, count_max=10)
            except Exception as error:  # noqa: BLE001  a credential that ended, a network that is away
                self.log(f"the queue was not asked: {type(error).__name__}: {error}")
                self.stop_event.wait(3)
                continue
            for handle, task in found_list:
                # a task is taken once: one that is done twice (a scan started twice) is worse than one that is lost
                try:
                    queue.delete(handle)
                except Exception:  # noqa: BLE001
                    pass
                self.pool.submit(self.task_do, task)

    def task_do(self, task):
        """one task of the queue: checked, done, its result written."""
        why = task_verify(self.config.secret, task, self.config.agent_id)
        if why:
            self.log(f"a task was refused: {why}")
            return
        op, task_id = task["op"], str(task.get("taskId") or "")
        age_ms = time_ms() - int(task.get("timeMs") or 0)
        if op in OP_READ_LIST and age_ms > TASK_STALE_MS:
            return
        if op in OP_WRITE_LIST and age_ms > TASK_WRITE_STALE_MS:
            self.log(f"a task {op} was not done: it waited {age_ms // 1000} s in the queue, and whoever asked is gone")
            return
        answer = self.op_run(op, task.get("params"))
        if not task_id:
            return
        try:
            self.cloud.table.put(result_row_build(self.config.agent_id, task_id, answer["code"], answer.get("message"), answer.get("data"), time_ms()))
        except Exception as error:  # noqa: BLE001
            self.log(f"the result of the task {op} was not written: {type(error).__name__}: {error}")


def agent_memory_start(dir_data, agent_id, secret, table, queue, bucket, label=""):
    """an agent on a table, a queue and a bucket in memory, started."""
    config = AgentConfig(dir_data, dir_mnt=str(dir_data) + "/mnt")
    config.value["agent"].update({"agentId": agent_id, "secret": secret})
    if label:
        config.value["label"] = label
    config.save()
    return Agent(config, CloudMemory(table, queue, bucket)).start()


def access_check(agent, access):
    """for a diagnostic: whether an access is reached."""
    return access_reach_check(access_make(access, agent.config))


if __name__ == "__main__":
    sys.exit("run agent_main.py")
