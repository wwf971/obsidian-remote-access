# the provider of obsidian-remote on this machine, without aws: the script behind the
# frame of a provider, on a table, a bucket and queues in memory. what test.py runs and
# local_serve.py serves, and the proof that the script needs nothing of aws.
#
#   provider_local_make(config=None, config_patch=None, api_url=URL, bucket_url_base="")
#     -> (provider, resource)
#        provider   aws_utils.service_provider_util.ServiceProvider over the script
#        resource   what the script is handed: table (TableMemory), bucket (BucketMemory),
#                   platform (PlatformMemory: a QueueMemory per agent, no credential), config
#   template_local_build(config=None) -> (template name, template, use)
#        what the template is registered with at a subsystem of this machine (audience account)
#   path_local_add(config)      the modules of the provider importable by their top level
#                               names, as its lambda has them
#   agent_real_start(resource, agent_row, dir_data, label)
#        A REAL AGENT of this process (../agent: agent_loop.agent_memory_start) on the queue
#        of an agent row; None with why printed when its code or whoosh is not there
#   AgentStub(resource, agent_row, vault_tree)
#        what stands in for an agent where the real one cannot run (a python without
#        whoosh) and where a test wants one it decides for: it reads the queue, checks
#        each task, says how it is, and answers every op from a vault kept in memory

import gzip
import hashlib
import sys
import threading
import time
from pathlib import Path

DIR_SELF = Path(__file__).resolve().parent
sys.path.insert(0, str(DIR_SELF))
from aws_oa_dir import DIR_AWS_OA  # noqa: E402,F401  the repository of the deployment, on the path of python

from config_gen import CONFIG_KEY, DIR_AGENT, DIR_BACKEND, DIR_PROTOCOL, config_load, service_config_build, service_define_path_get, use_build  # noqa: E402

URL_SUBSYSTEM_LOCAL = "http://127.0.0.1:45251"
TEMPLATE_DESCRIPTION = "Obsidian vaults that lie on disks at home, read from anywhere: local agents and the vaults they keep updated"
QUEUE_URL_PREFIX = "memory://queue/"


def path_local_add(config=None):
    """the backend and the protocol of this project, the standalone modules of aws_utils
    (remote_local_util puts those on the path), and service_define.py of react-doc as the
    module "service_define", by their top level names."""
    import aws_utils.remote_local_util  # noqa: F401  for what it puts on the path
    from aws_utils.service_register_util import service_define_load

    for dir_one in (DIR_BACKEND, DIR_PROTOCOL):
        if str(dir_one) not in sys.path:
            sys.path.insert(0, str(dir_one))
    service_define_load(service_define_path_get(config or config_load()).parents[2])


class PlatformMemory:
    """the platform adapter of this machine: a queue in memory per agent, no credential
    (an agent of this process is handed the table, its queue and the bucket themselves)."""

    def __init__(self):
        self.queue_by_url = {}
        self.credential_ask_list = []

    def place_get(self):
        return {"region": "local", "tableName": "memory", "bucketName": "memory"}

    def queue_make(self, agent_id):
        from remote_cloud import QueueMemory

        url = f"{QUEUE_URL_PREFIX}{agent_id}"
        self.queue_by_url.setdefault(url, QueueMemory())
        return url

    def queue_remove(self, queue_url):
        self.queue_by_url.pop(queue_url, None)

    def queue_get(self, queue_url):
        from remote_cloud import QueueMemory

        # a queue that was removed takes what is sent and hands it to nobody
        return self.queue_by_url.get(queue_url) or QueueMemory()

    def credential_issue(self, agent_id, queue_url, vault_id_list):
        self.credential_ask_list.append({"agentId": agent_id, "queueUrl": queue_url, "vaultIdList": list(vault_id_list)})
        return None


def provider_local_make(config=None, config_patch=None, api_url=URL_SUBSYSTEM_LOCAL, bucket_url_base="", time_ms_get=None):
    config = config or config_load()
    path_local_add(config)
    from aws_utils import dict_update_deep
    from remote_cloud import BucketMemory, TableMemory
    from remote_service import RemoteService
    from service_provider_util import ServiceProvider

    service_config = service_config_build(config, api_url)
    dict_update_deep(service_config, config_patch or {})
    resource = {"table": TableMemory(), "bucket": BucketMemory(bucket_url_base), "platform": PlatformMemory(), "config": service_config}
    return ServiceProvider(RemoteService, lambda: resource, None, time_ms_get or (lambda: int(time.time() * 1000))), resource


def template_local_build(config=None):
    config = config or config_load()
    use = dict(use_build(config), audience="account", nameList=[], roleList=[])
    return config[CONFIG_KEY]["template_name"], {"kind": "app", "description": TEMPLATE_DESCRIPTION, "config": {}}, use


def agent_real_start(resource, agent_row, dir_data, label="an agent of this process"):
    """a real agent of ../agent on the queue of agent_row, its threads started -> the agent,
    or None when it cannot run here (printed why)."""
    for dir_one in (DIR_PROTOCOL, DIR_AGENT):
        if str(dir_one) not in sys.path:
            sys.path.insert(0, str(dir_one))
    try:
        # the agent imports whoosh only when it indexes: asked first, so a python without it is told here
        import whoosh  # noqa: F401
        from agent_loop import agent_memory_start
    except Exception as error:  # noqa: BLE001  its code is not there yet, or this python has no whoosh
        print(f"no real agent in this process: {type(error).__name__}: {error} (run with the python of ../../.venv, which has whoosh)")
        return None
    queue = resource["platform"].queue_get(agent_row["queueUrl"])
    return agent_memory_start(str(dir_data), agent_row["agentId"], agent_row["secret"], resource["table"], queue, resource["bucket"], label=label)


# ------------------------------------------------------------------ the stub


class AgentStub:
    """a stand-in for an agent. vault_tree: { path: text | bytes | None (a folder) }, what
    the vault it is bound holds; a scan writes it to the table and the bucket as an agent
    does (rows by remote_protocol, a link per [[target]] found by its path or its name)."""

    def __init__(self, resource, agent_row, vault_tree=None, heartbeat_sec=1.0, time_ms_get=None):
        # the clock its heartbeat is stamped with (a test moves its own)
        self.time_ms_get = time_ms_get or (lambda: int(time.time() * 1000))
        self.table = resource["table"]
        self.bucket = resource["bucket"]
        self.queue = resource["platform"].queue_get(agent_row["queueUrl"])
        self.agent_id = agent_row["agentId"]
        self.secret = agent_row["secret"]
        self.vault_tree = dict(vault_tree or {})
        self.heartbeat_sec = heartbeat_sec
        self.vault_by_id = {}
        self.file_by_vault = {}
        self.id_by_vault = {}
        self.location_by_name = {}
        self.task_seen_list = []
        # the version it says of itself in its state (a test says another)
        self.version = "stub"
        self.is_ended = threading.Event()
        self.thread_list = []

    def start(self):
        self.state_put()
        for target in (self.task_loop, self.heartbeat_loop):
            thread = threading.Thread(target=target, daemon=True)
            thread.start()
            self.thread_list.append(thread)
        return self

    def stop(self):
        self.is_ended.set()
        for thread in self.thread_list:
            thread.join(timeout=2)

    def state_put(self):
        from remote_protocol import SK_STATE, pk_agent

        self.table.put({
            "pk": pk_agent(self.agent_id), "sk": SK_STATE, "timeMs": self.time_ms_get(), "version": self.version, "label": "a stand-in agent",
            "host": {"name": "this-machine", "platform": sys.platform, "python": sys.version.split()[0]}, "runMode": "process",
            "capability": {"mount": {"isSupported": False, "why": "a stand-in mounts nothing"}, "smb": {"isSupported": False, "why": "a stand-in asks no share"}},
            "locationList": [dict(one, name=name) for name, one in self.location_by_name.items()], "mountList": [],
            "vaultList": [{"vaultId": vault_id, "state": "bound", "message": ""} for vault_id in self.vault_by_id],
        })

    def heartbeat_loop(self):
        while not self.is_ended.wait(self.heartbeat_sec):
            self.state_put()

    def task_loop(self):
        from remote_protocol import result_row_build, task_verify

        while not self.is_ended.is_set():
            for handle, task in self.queue.receive(0.2, 10):
                said = task_verify(self.secret, task, self.agent_id)
                if said:
                    self.task_seen_list.append({"refused": said})
                    continue
                self.task_seen_list.append(task)
                try:
                    code, message, data = 0, "", self.op_run(task["op"], task.get("params") or {})
                except StubRefusal as error:
                    code, message, data = error.code, error.message, error.data
                self.table.put(result_row_build(self.agent_id, task["taskId"], code, message, data, int(time.time() * 1000)))
                self.queue.delete(handle)

    def op_run(self, op, params):
        import remote_protocol as protocol

        if op == protocol.OP_AGENT_INFO:
            return {"agentId": self.agent_id, "version": "stub"}
        if op in (protocol.OP_SETTING_SET, protocol.OP_CREDENTIAL_REFRESH, protocol.OP_VAULT_SCAN_STOP):
            return {}
        if op == protocol.OP_LOCATION_LIST:
            return {"locationList": [dict(one, name=name) for name, one in self.location_by_name.items()]}
        if op == protocol.OP_LOCATION_SET:
            # the password is taken and never answered
            self.location_by_name[params["name"]] = {key: params.get(key) or "" for key in ("host", "share", "user")}
            self.password_seen = params.get("password")
            return {}
        if op == protocol.OP_LOCATION_REMOVE:
            self.location_by_name.pop(params.get("name"), None)
            return {}
        if op == protocol.OP_MOUNT_LIST:
            return {"mountList": [], "capability": {"mount": {"isSupported": False, "why": "a stand-in mounts nothing"}}}
        if op in (protocol.OP_MOUNT_ADD, protocol.OP_MOUNT_REMOVE):
            raise StubRefusal(-8, "a stand-in mounts nothing")
        if op == protocol.OP_DIR_LIST:
            prefix = protocol.path_norm(params.get("path") or "")
            name_set = {path[len(prefix):].lstrip("/").split("/")[0] for path in self.vault_tree if not prefix or path.startswith(prefix + "/")}
            return {"entryList": [{"name": name, "isDir": self.vault_tree.get(f"{prefix}/{name}".lstrip("/"), None) is None} for name in sorted(name_set) if name], "hasObsidian": False}
        if op == protocol.OP_VAULT_BIND:
            self.vault_by_id[params["vault"]["vaultId"]] = params["vault"]
            self.state_put()
            return {}
        if op == protocol.OP_VAULT_UNBIND:
            self.vault_by_id.pop(params.get("vaultId"), None)
            self.file_by_vault.pop(params.get("vaultId"), None)
            self.state_put()
            return {}
        if op == protocol.OP_VAULT_SCAN:
            self.vault_of(params)
            self.scan(params["vaultId"])
            return {}
        if op == protocol.OP_FILE_SEARCH:
            return self.search(self.vault_of(params)["vaultId"], params.get("query") or "", params.get("mode") or protocol.SEARCH_PATH, int(params.get("limit") or 50), params.get("kind"))
        if op == protocol.OP_FILE_MOVE:
            return self.move(self.vault_of(params)["vaultId"], params)
        if op == protocol.OP_NOTE_WRITE:
            return self.note_write(self.vault_of(params)["vaultId"], params)
        if op == protocol.OP_NOTE_CREATE:
            return self.path_make(self.vault_of(params)["vaultId"], params, is_note=True)
        if op == protocol.OP_FOLDER_CREATE:
            return self.path_make(self.vault_of(params)["vaultId"], params, is_note=False)
        if op == protocol.OP_FILE_STAGE:
            return {"stageByFileId": {file_id: self.stage(self.vault_of(params)["vaultId"], file_id) for file_id in params.get("fileIdList") or []}}
        if op == protocol.OP_FILE_REFRESH:
            return {"isChanged": False}
        raise StubRefusal(-1, f"no such op: {op}")

    def vault_of(self, params):
        vault = self.vault_by_id.get(params.get("vaultId"))
        if vault is None:
            raise StubRefusal(-3, f"the vault {params.get('vaultId')} is not bound to this agent")
        return vault

    def scan(self, vault_id):
        """the vault of this stub written as a scan writes it: a row per folder and file, a
        row per link, the text of each note in the bucket, the state of the vault."""
        import re

        import remote_protocol as protocol

        setting = self.vault_by_id[vault_id].get("setting") or {}
        path_list = sorted(self.vault_tree)
        dir_set = {protocol.path_parent(path) for path in path_list} | {path for path in path_list if self.vault_tree[path] is None}
        while any(protocol.path_parent(one) not in dir_set and one for one in list(dir_set)):
            dir_set |= {protocol.path_parent(one) for one in dir_set}
        dir_set.discard("")
        # a file keeps its id from scan to scan
        id_kept = self.id_by_vault.setdefault(vault_id, {})
        id_by_path = {path: id_kept.setdefault(path, protocol.id_make()) for path in sorted(dir_set | set(path_list))}
        file_by_id, row_list = {}, []
        for path, file_id in id_by_path.items():
            content = self.vault_tree.get(path)
            is_dir = path in dir_set
            kind = protocol.KIND_DIR if is_dir else (protocol.KIND_NOTE if protocol.name_ext(path) in (setting.get("noteSuffixList") or [".md"]) else protocol.KIND_FILE)
            data = b"" if is_dir else (content.encode("utf-8") if isinstance(content, str) else bytes(content or b""))
            file_by_id[file_id] = {"path": path, "kind": kind, "data": data}
            extra = {}
            link_list = []
            if kind == protocol.KIND_NOTE:
                seq = 0
                for line_index, line in enumerate(data.decode("utf-8").split("\n")):
                    for match in re.finditer(r"(!?)\[\[([^\]|]+)(?:\|([^\]]*))?\]\]", line):
                        target = match.group(2).split("#")[0].strip()
                        dst = next((id_by_path[one] for one in id_by_path if one not in dir_set and (protocol.path_key(one) in (protocol.path_key(target), protocol.path_key(target + ".md")) or protocol.text_key(protocol.path_name(one)) in (protocol.text_key(target), protocol.text_key(target + ".md")))), "")
                        link_list.append(protocol.link_row_build(vault_id, file_id, seq, {
                            "dst": dst, "raw": match.group(2), "alias": match.group(3) or "", "linkKind": protocol.LINK_KIND_EMBED if match.group(1) else protocol.LINK_KIND_WIKI,
                            "line": line_index + 1, "context": line,
                        }))
                        seq += 1
                is_kept = bool(setting.get("isNoteKept", True))
                if is_kept:
                    self.bucket.put(protocol.note_key(vault_id, file_id), gzip.compress(data), "text/markdown; charset=utf-8", "gzip")
                extra = {"linkCount": len(link_list), "isKept": is_kept, "hash": hashlib.sha1(data).hexdigest()}
            parent_id = id_by_path.get(protocol.path_parent(path), "")
            row_list.append(protocol.file_row_build(vault_id, file_id, path, kind, parent_id, len(data), 1796600000000, extra))
            row_list.extend(link_list)
        self.table.batch_put(row_list)
        self.file_by_vault[vault_id] = file_by_id
        link_count = len([row for row in row_list if row["sk"].startswith(protocol.SK_LINK_PREFIX)])
        time_ms = int(time.time() * 1000)
        self.table.put({
            "pk": protocol.pk_vault(vault_id), "sk": protocol.SK_STATE, "agentId": self.agent_id, "timeMs": time_ms,
            "scan": {"state": protocol.SCAN_IDLE, "isFull": True, "timeStartMs": time_ms, "timeEndMs": time_ms, "fileSeen": len(id_by_path), "noteParsed": 0, "rowPushed": len(row_list), "rowTotal": len(row_list), "message": ""},
            "count": {
                "file": len([one for one in file_by_id.values() if one["kind"] != protocol.KIND_DIR]), "note": len([one for one in file_by_id.values() if one["kind"] == protocol.KIND_NOTE]),
                "dir": len(dir_set), "link": link_count, "linkUnresolved": len([row for row in row_list if row["sk"].startswith(protocol.SK_LINK_PREFIX) and not row["dst"]]),
            },
            "index": {"pathCount": len(id_by_path), "contentCount": 0, "isContentOn": False, "contentCharMax": 0}, "timeScanLastMs": time_ms,
        })

    def search(self, vault_id, query, mode, limit, kind=None):
        """a part of a path (or of a text) found char by char, as the index of an agent finds it.
        kind: folders alone (dir), files alone (file)."""
        import remote_protocol as protocol

        key = protocol.text_key(query)
        hit_list = []
        for file_id, one in sorted((self.file_by_vault.get(vault_id) or {}).items(), key=lambda item: item[1]["path"]):
            row = self.table.get(protocol.pk_vault(vault_id), protocol.sk_file(file_id))
            if row is None:
                continue
            if kind and (one["kind"] == protocol.KIND_DIR) != (kind == protocol.KIND_DIR):
                continue
            if mode == protocol.SEARCH_PATH:
                at = protocol.text_key(one["path"]).find(key)
                if at >= 0:
                    hit_list.append({"file": protocol.file_public(row), "markList": [[at, at + len(key)]]})
            elif one["kind"] == protocol.KIND_NOTE:
                line_list = [
                    {"line": index + 1, "text": line[:protocol.CONTEXT_LENGTH_MAX], "markList": [[protocol.text_key(line).find(key), protocol.text_key(line).find(key) + len(key)]]}
                    for index, line in enumerate(one["data"].decode("utf-8").split("\n")) if key in protocol.text_key(line)
                ]
                if line_list:
                    hit_list.append({"file": protocol.file_public(row), "markList": [], "lineList": line_list[:5]})
        return {"hitList": hit_list[:limit], "isMore": len(hit_list) > limit}

    def move(self, vault_id, params):
        """a file moved as an agent moves it, done at once (a real agent answers at once and works on):
        a link to it is written anew unless it still finds the file by its name; the rows written
        again by a scan, the file keeping its id; the row of the move written at each step."""
        import remote_protocol as protocol

        file_id, path_new = params.get("fileId"), protocol.path_norm(params.get("pathNew") or "")
        file_by_id = self.file_by_vault.get(vault_id) or {}
        one = file_by_id.get(file_id)
        if one is None or one["kind"] == protocol.KIND_DIR:
            raise StubRefusal(-3, "the vault has no such file")
        path_old = one["path"]
        why = protocol.path_new_why(path_old, path_new, one["kind"])
        if why:
            raise StubRefusal(-1, why)
        if any(protocol.path_key(path) == protocol.path_key(path_new) and path != path_old for path in self.vault_tree):
            raise StubRefusal(-8, f"{path_new} is taken")
        is_link_updated = params.get("isLinkUpdated", True) is not False
        name_old, name_new = protocol.path_name(path_old), protocol.path_name(path_new)
        link_list = []
        for row in self.table.query_all(protocol.pk_vault(vault_id), protocol.SK_LINK_PREFIX):
            if row.get("dst") != file_id:
                continue
            raw = row.get("raw") or ""
            target, hash_mark, heading = raw.partition("#")
            # a name alone (no folder in it) still finds the file when its name is kept
            is_name_alone = "/" not in target
            # its suffix written as it was ("Note" or "Note.md")
            ext_new = protocol.name_ext(name_new)
            name_written = name_new if protocol.name_ext(protocol.path_name(target)) or not ext_new else name_new[:-len(ext_new)]
            if is_name_alone and protocol.text_key(name_old) == protocol.text_key(name_new):
                state, raw_new = protocol.LINK_UNCHANGED, raw
            else:
                folder_new = protocol.path_parent(path_new)
                raw_new = (name_written if is_name_alone else (f"{folder_new}/{name_written}" if folder_new else name_written)) + (hash_mark + heading if hash_mark else "")
                state = protocol.LINK_PENDING if is_link_updated else protocol.LINK_LEFT
            src = file_by_id.get(row["src"]) or {}
            link_list.append({
                "src": row["src"], "srcPath": src.get("path") or "", "isOwn": row["src"] == file_id, "line": int(row.get("line") or 0),
                "raw": raw, "rawNew": raw_new, "linkKind": row.get("linkKind") or protocol.LINK_KIND_WIKI, "state": state, "message": "",
            })
        folder_list = [path for path in self.parent_path_list(path_new) if not any(protocol.path_key(one) == protocol.path_key(path) for one in self.dir_path_list())]
        plan = {
            "fileId": file_id, "kind": one["kind"], "pathOld": path_old, "pathNew": path_new, "folderNewList": folder_list,
            "isLinkUpdated": is_link_updated, "linkList": link_list, "countByState": self.state_count(link_list),
        }
        if params.get("isDryRun"):
            return {"plan": plan}
        move_id = params.get("moveId") or protocol.id_make()
        time_start = int(time.time() * 1000)
        self.move_row_put(vault_id, move_id, plan, protocol.MOVE_MOVING, time_start)
        # the file on the disk of the stub, its id kept
        self.vault_tree[path_new] = self.vault_tree.pop(path_old)
        id_kept = self.id_by_vault.setdefault(vault_id, {})
        id_kept[path_new] = id_kept.pop(path_old)
        for link in link_list:
            if link["state"] != protocol.LINK_PENDING:
                continue
            src_path = link["srcPath"] if link["srcPath"] != path_old else path_new
            text = self.vault_tree.get(src_path)
            if isinstance(text, str) and f"[[{link['raw']}" in text:
                self.vault_tree[src_path] = text.replace(f"[[{link['raw']}", f"[[{link['rawNew']}", 1)
                link["state"] = protocol.LINK_DONE
            else:
                link.update(state=protocol.LINK_FAILED, message="the link is no longer written in the note")
        # the rows written again by a scan: the file at its new path, with its id
        self.scan(vault_id)
        plan["countByState"] = self.state_count(link_list)
        self.move_row_put(vault_id, move_id, plan, protocol.MOVE_DONE, time_start, int(time.time() * 1000))
        return {"moveId": move_id, "plan": plan}

    def text_fetch(self, vault_id, params):
        """the text of a write, read from the bucket where the provider put it (None: the task names none)."""
        import remote_protocol as protocol

        key = params.get("textKey")
        if not key:
            return None
        data = self.bucket.get(key) if str(key).startswith(protocol.write_key(vault_id, "")) else None
        if data is None:
            raise StubRefusal(-4, "the text of this write is no longer in the bucket", {"reason": protocol.REASON_TEXT_GONE})
        text = gzip.decompress(data).decode("utf-8")
        if protocol.text_hash(text) != params.get("textHash"):
            raise StubRefusal(-1, "the text in the bucket is not the one the task names")
        return text

    def file_now(self, vault_id, file_id):
        import remote_protocol as protocol

        return protocol.file_public(self.table.get(protocol.pk_vault(vault_id), protocol.sk_file(file_id)) or {})

    def note_write(self, vault_id, params):
        """a note written whole as an agent writes it: the note the stub holds compared with what the
        page read (hashBase), the text taken, the rows written again by a scan."""
        import remote_protocol as protocol

        file_id = params.get("fileId")
        one = (self.file_by_vault.get(vault_id) or {}).get(file_id)
        if one is None:
            raise StubRefusal(-3, "the vault has no such note")
        if one["kind"] != protocol.KIND_NOTE:
            raise StubRefusal(-1, "a note is written here: this file is none")
        text = self.text_fetch(vault_id, params)
        if text is None:
            raise StubRefusal(-1, "a write names its text (textKey)")
        if text.encode("utf-8") == one["data"]:
            return {"isChanged": False, "file": self.file_now(vault_id, file_id)}
        hash_base = params.get("hashBase") or ""
        if hash_base and hash_base != hashlib.sha1(one["data"]).hexdigest() and not params.get("isForced"):
            raise StubRefusal(-2, "the note changed on the disk since it was read: it was not written", {"reason": protocol.REASON_NOTE_CHANGED, "file": self.file_now(vault_id, file_id)})
        self.vault_tree[one["path"]] = text
        # the links it had: a scan of the stub writes those it has now, and removes none
        self.table.batch_delete([(row["pk"], row["sk"]) for row in self.table.query_all(protocol.pk_vault(vault_id), protocol.sk_link_prefix(file_id))])
        self.scan(vault_id)
        return {"isChanged": True, "file": self.file_now(vault_id, file_id)}

    def path_make(self, vault_id, params, is_note):
        """a note (is_note) or a folder made at a path, with the folders above it that are missing."""
        import remote_protocol as protocol

        path = protocol.path_norm(params.get("path") or "")
        if protocol.path_why(path):
            raise StubRefusal(-1, protocol.path_why(path))
        dir_before = set(self.dir_path_list())
        held = next((one for one in list(self.vault_tree) + sorted(dir_before) if protocol.path_key(one) == protocol.path_key(path)), None)
        if held is not None:
            raise StubRefusal(-8, f"{held} is there already", {"reason": protocol.REASON_TARGET_EXISTS, "path": held})
        self.vault_tree[path] = (self.text_fetch(vault_id, params) or "") if is_note else None
        self.scan(vault_id)
        id_by_path = self.id_by_vault.get(vault_id) or {}
        folder_new_list = [self.file_now(vault_id, id_by_path[one]) for one in self.dir_path_list() if one not in dir_before]
        return {"file": self.file_now(vault_id, id_by_path[path]), "folderNewList": folder_new_list}

    def parent_path_list(self, path):
        import remote_protocol as protocol

        part_list = protocol.path_parent(path).split("/") if protocol.path_parent(path) else []
        return ["/".join(part_list[:index + 1]) for index in range(len(part_list))]

    def dir_path_list(self):
        import remote_protocol as protocol

        found = {path for path, content in self.vault_tree.items() if content is None}
        for path in self.vault_tree:
            found |= set(self.parent_path_list(path))
        return sorted(found)

    @staticmethod
    def state_count(link_list):
        count = {}
        for link in link_list:
            count[link["state"]] = count.get(link["state"], 0) + 1
        return count

    def move_row_put(self, vault_id, move_id, plan, state, time_start, time_end=0):
        import remote_protocol as protocol

        self.table.put(dict(
            plan, pk=protocol.pk_vault(vault_id), sk=protocol.sk_move(move_id), moveId=move_id, state=state, message="",
            timeStartMs=time_start, timeEndMs=time_end, expireAt=time_start // 1000 + protocol.MOVE_KEEP_SEC,
        ))

    def stage(self, vault_id, file_id):
        import remote_protocol as protocol

        one = (self.file_by_vault.get(vault_id) or {}).get(file_id)
        row = self.table.get(protocol.pk_vault(vault_id), protocol.sk_file(file_id))
        if one is None or row is None or one["kind"] == protocol.KIND_DIR:
            return {"code": -3, "message": "no such file in the vault"}
        key = protocol.stage_key(vault_id, file_id, row["mtimeMs"], row["size"])
        self.bucket.put(key, one["data"], "application/octet-stream")
        return {"key": key, "size": len(one["data"])}


class StubRefusal(Exception):
    def __init__(self, code, message, data=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data
