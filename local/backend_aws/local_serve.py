# obsidian-remote on this machine, without aws: the backend service subsystem of
# @aws_oa/_doc_page_service in memory with the template "obsidian-remote" registered, the
# provider behind it on a table, a bucket and queues in memory, and agents of this
# process. for a look at the portals (../package, served as a doc page: launch-dev
# obsidian-remote) and for developing against the real answers.
#
#   ../../.venv/bin/python local_serve.py [--port 45251] [--seed] [--stub]
#
#   --seed   the local account holds a space with one agent ("this-machine") and one vault
#            ("Sample vault", editable: its notes may be written, notes and folders made, its files
#            moved and renamed): a sample vault
#            written into a temporary folder (sample_vault.py), bound to the agent by its path
#            and scanned
#   --stub   a stand-in agent (remote_store_local.AgentStub) instead of a real one
#
# THE AGENT IS REAL when this runs with a python that has whoosh (the .venv of the
# project): ../agent (agent_loop.agent_memory_start), in this process, handed the table,
# its queue and the bucket themselves. with another python (the conda env of the
# deployment scripts) a stand-in answers instead, and says so. an agent made in the portal
# Manage is started here too (a real one in a temporary folder of its own), as if somebody
# had installed it with its join token.
#
# everything is in memory (the vault: in a temporary folder) and gone when this stops.
# nobody signs in: every request is the local account (the status of the subsystem says
# auth.kind "none", so a page asks for no session).
#
#   GET /__local/object/{key}     an object of the bucket: what a signed address of s3 answers

import argparse
import shutil
import signal
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import unquote

DIR_SELF = Path(__file__).resolve().parent
sys.path.insert(0, str(DIR_SELF))
from aws_oa_dir import DIR_AWS_OA  # noqa: E402  the repository of the deployment, on the path of python

from config_gen import config_load  # noqa: E402
from remote_store_local import AgentStub, agent_real_start, path_local_add, provider_local_make, template_local_build  # noqa: E402
from sample_vault import vault_tree_scanned_build, vault_write  # noqa: E402

PORT_DEFAULT = 45251
ROUTE_OBJECT = "/__local/object/"
AGENT_NAME = "this-machine"
VAULT_NAME = "Sample vault"
SCAN_WAIT_SEC = 90
WATCH_INTERVAL_SEC = 0.5


class AgentHost:
    """the agents of this process: one per agent row of the table, started when the row
    appears (the seed, or the portal Manage) and stopped when it is gone."""

    def __init__(self, resource, dir_home, is_stub):
        self.resource = resource
        self.dir_home = Path(dir_home)
        self.is_stub = is_stub
        self.agent_by_id = {}
        self.lock = threading.Lock()
        # set when this process stops: no agent is started again after that
        self.is_stopped = threading.Event()

    def agent_row_list(self):
        table = self.resource["table"]
        with table.lock:
            return [dict(row) for (_pk, sk), row in table.row_by_key.items() if sk.startswith("agent#") and row.get("secret")]

    def ensure(self, row):
        """the agent of a row, started when it is not."""
        with self.lock:
            if self.is_stopped.is_set():
                return None
            if row["agentId"] in self.agent_by_id:
                return self.agent_by_id[row["agentId"]]
            agent = None
            if not self.is_stub:
                agent = agent_real_start(self.resource, row, self.dir_home / f"agent-{row['agentId']}", label=f"{row.get('name') or 'an agent'} (in the process of local_serve.py)")
            if agent is None:
                # the stand-in holds the sample vault, whatever folder a vault names
                agent = AgentStub(self.resource, row, vault_tree_scanned_build()).start()
                print(f"the agent {row.get('name')} ({row['agentId']}) is a stand-in: it answers from the sample vault kept in memory")
            else:
                print(f"the agent {row.get('name')} ({row['agentId']}) is a real agent of this process")
            self.agent_by_id[row["agentId"]] = agent
            return agent

    def watch(self):
        while not self.is_stopped.is_set():
            row_list = self.agent_row_list()
            for row in row_list:
                try:
                    self.ensure(row)
                except Exception as error:  # noqa: BLE001
                    print(f"the agent {row.get('agentId')} was not started: {type(error).__name__}: {error}")
            with self.lock:
                gone_list = [agent_id for agent_id in self.agent_by_id if agent_id not in {row["agentId"] for row in row_list}]
                for agent_id in gone_list:
                    self.agent_stop(self.agent_by_id.pop(agent_id))
            time.sleep(WATCH_INTERVAL_SEC)

    def agent_stop(self, agent):
        try:
            agent.stop()
        except Exception as error:  # noqa: BLE001
            print(f"an agent did not stop cleanly: {type(error).__name__}: {error}")

    def stop(self):
        self.is_stopped.set()
        with self.lock:
            for agent in self.agent_by_id.values():
                self.agent_stop(agent)
            self.agent_by_id.clear()


def seed(subsystem, claims, template_name, host, dir_vault):
    """the space of the local account, an agent, the sample vault bound and scanned."""

    def ask(method, path, args):
        _status, answer = subsystem.request(method, path, args if method == "GET" else {}, args if method == "POST" else {}, claims, {})
        if answer["code"] != 0:
            raise SystemExit(f"{method} {path} {args.get('api') or ''} answered {answer['code']}: {answer.get('message')} {answer.get('data') or ''}")
        return answer["data"]

    service_id = ask("POST", "/instance/create", {"templateName": template_name})["instance"]["serviceId"]

    def api(api_name, **params):
        return ask("POST", "/api/call", {"target": {"serviceId": service_id}, "api": api_name, "params": params})

    agent_id = api("agentCreate", name=AGENT_NAME)["agent"]["agentId"]
    host.ensure(next(row for row in host.agent_row_list() if row["agentId"] == agent_id))
    # the agent says how it is before it is asked anything
    time_end = time.time() + 15
    while not next(one for one in api("spaceGet")["agentList"] if one["agentId"] == agent_id)["isOnline"]:
        if time.time() > time_end:
            raise SystemExit("the agent did not say how it is within 15 s")
        time.sleep(0.1)
    # editable: a page served against this stack may write its notes, make notes and folders, and move and
    # rename its files (a folder of its own, in a temporary folder)
    made = api("vaultCreate", name=VAULT_NAME, agentId=agent_id, access={"kind": "mount", "path": str(dir_vault)}, setting={"isEditable": True})
    if not made["isAgentTold"]:
        raise SystemExit(f"the agent was not told of the vault: {made.get('agentMessage')}")
    vault_id = made["vault"]["vaultId"]
    time_end = time.time() + SCAN_WAIT_SEC
    while True:
        state = api("vaultGet", vaultId=vault_id)["vault"].get("state") or {}
        scan = state.get("scan") or {}
        if scan.get("state") == "failed":
            raise SystemExit(f"the scan of the sample vault failed: {scan.get('message')}")
        if scan.get("state") == "idle" and state.get("timeScanLastMs"):
            break
        if time.time() > time_end:
            raise SystemExit(f"the scan of the sample vault did not end within {SCAN_WAIT_SEC} s: {scan}")
        time.sleep(0.2)
    count = state.get("count") or {}
    print(f"seeded the space {service_id}: the agent {AGENT_NAME} ({agent_id}), the vault {VAULT_NAME} ({vault_id}) at {dir_vault}: {count.get('file')} files, {count.get('note')} of them notes, {count.get('link')} links")


def main():
    parser = argparse.ArgumentParser(description="obsidian-remote on this machine, in memory, with agents of this process")
    parser.add_argument("--port", type=int, default=PORT_DEFAULT)
    parser.add_argument("--seed", action="store_true", help="the local account holds a space with an agent and a sample vault, scanned")
    parser.add_argument("--stub", action="store_true", help="a stand-in agent instead of a real one")
    args = parser.parse_args()

    config = config_load()
    path_local_add(config)
    from aws_utils.remote_local_util import USER_ID_LOCAL, ThreadRunner, claims_local_build, local_serve, sub_module_load

    url_base = f"http://127.0.0.1:{args.port}"
    provider, resource = provider_local_make(config, api_url=url_base, bucket_url_base=f"{url_base}{ROUTE_OBJECT.rstrip('/')}")
    subsystem_local = sub_module_load(DIR_AWS_OA / "_doc_page_service", "service_store_local")
    runner = ThreadRunner()
    subsystem, _db = subsystem_local.subsystem_local_make(runner=runner)
    runner.service = subsystem
    template_name, template, use = template_local_build(config)
    subsystem_local.template_register_local(subsystem, template_name, provider.handle, template, use)
    claims = claims_local_build(USER_ID_LOCAL, [])

    dir_home = Path(tempfile.mkdtemp(prefix="obsidian-remote-local-"))
    # stopped by a signal (launch-dev, kill), it still stops its agents and removes its temporary folder
    signal.signal(signal.SIGTERM, lambda _signum, _frame: sys.exit(0))
    host = AgentHost(resource, dir_home, args.stub)

    def route_extra(url, _header_dict):
        """an object of the bucket in memory, as a signed address of s3 answers it."""
        if not url.path.startswith(ROUTE_OBJECT):
            return None
        found = resource["bucket"].object_get(unquote(url.path[len(ROUTE_OBJECT):]))
        if found is None:
            return 404, b'{"code":-3,"message":"no such object"}', "application/json; charset=utf-8", {}
        header_dict = {"Content-Encoding": found["contentEncoding"]} if found.get("contentEncoding") else {}
        return 200, found["data"], found.get("contentType") or "application/octet-stream", header_dict

    try:
        if args.seed:
            seed(subsystem, claims, template_name, host, vault_write(dir_home / "vault"))
        else:
            print("no space yet: the page makes one (or run with --seed)")
        threading.Thread(target=host.watch, daemon=True).start()
        print(f"a doc page names this backend by {url_base} (the backend type remote-service.subsystem) and relies on the template {template_name}")
        local_serve(subsystem, claims, args.port, [], "obsidian-remote on this machine (the backend service subsystem, the template obsidian-remote, agents of this process)", route_extra=route_extra)
    finally:
        host.stop()
        shutil.rmtree(dir_home, ignore_errors=True)


if __name__ == "__main__":
    main()
