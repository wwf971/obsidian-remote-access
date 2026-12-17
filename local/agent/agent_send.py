# a local agent of obsidian-remote on its machine, worked from THIS machine by ssh (a key, never a
# password): sent there, installed, given its space, looked at, removed. design:
# ../doc/obsidian-remote-agent.md#sending-an-agent-to-its-machine
#
#   python3 agent_send.py NAME install [--token-stdin]   the agent sent there (its program only: never its
#                                                       data/ or mnt/), built, started; with the join token
#                                                       on the standard input it is given its space too
#   python3 agent_send.py NAME join [TOKEN | -]         given its space: the join token the page made for it
#                                                       ("-" or nothing: read from the standard input, so it
#                                                       stands in no process list of either machine)
#   python3 agent_send.py NAME status                   whether it runs, and what it says of itself
#   python3 agent_send.py NAME log [-n N]
#   python3 agent_send.py NAME start | stop | restart
#   python3 agent_send.py NAME op OP [JSON | -]         one op of the agent, through its local api THERE:
#                                                       op locationSet - <<< '{"name": "nas", "host": ..., "password": ...}'
#   python3 agent_send.py NAME uninstall                its container and image removed; data/ and mounts stay
#   python3 agent_send.py NAME clean [--yes]            the agent removed WHOLE (agent-clean.sh there): its
#                                                       shares unmounted first, then its folder deleted
#   python3 agent_send.py NAME write                    only the folder that would be sent, written here
#
# NAME is a machine of config.yaml / config.0.yaml beside this file (agent_by_name). the local api of
# the agent is asked ON ITS MACHINE through ssh (agent-host.sh op): this machine need not reach its
# port, and the token of the api never leaves that machine.

import argparse
import json
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

import yaml

DIR_SELF = Path(__file__).resolve().parent
DIR_PROJECT = DIR_SELF.parent
DIR_PROTOCOL = DIR_PROJECT / "protocol"
DIR_GENERATED = DIR_SELF / "generated"
SSH_OPTION_LIST = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=10"]
API_WAIT_SEC = 90
PROTOCOL_FILE_LIST = ["remote_protocol.py", "remote_cloud.py", "remote_cloud_aws.py"]


# --------------------------------------------------------------------- config

def dict_update_deep(base, patch):
    for key, value in (patch or {}).items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            dict_update_deep(base[key], value)
        else:
            base[key] = value
    return base


def config_load():
    """config.yaml, then config.0.yaml over it (config-two-layer.md)."""
    config = yaml.safe_load((DIR_SELF / "config.yaml").read_text(encoding="utf-8")) or {}
    path_local = DIR_SELF / "config.0.yaml"
    if path_local.is_file():
        dict_update_deep(config, yaml.safe_load(path_local.read_text(encoding="utf-8")) or {})
    return config


def agent_config_get(name):
    agent = (config_load().get("agent_by_name") or {}).get(name)
    if agent is None:
        raise SystemExit(f"no machine {name!r} in agent/config.yaml or config.0.yaml (agent_by_name)")
    host = agent.get("host") or {}
    if not host.get("ssh") or "@" not in str(host["ssh"]):
        raise SystemExit(f"the machine {name} names no ssh address (host.ssh: user@address)")
    return agent


def host_of(agent):
    host = agent["host"]
    return str(host["ssh"]), str(host.get("dir") or "~/project/.cache/obsidian-remote-agent")


def dir_shell(folder):
    """a folder as a shell of the machine reads it: a leading ~/ is its home."""
    return "$HOME/" + shlex.quote(folder[2:]) if folder.startswith("~/") else shlex.quote(folder)


# ------------------------------------------------------------------- the bundle

def bundle_write(name, agent):
    """the program of the agent as it lies on its machine (no data/, no mnt/: those are the machine's)."""
    host = agent["host"]
    folder = DIR_GENERATED / name
    if folder.exists():
        shutil.rmtree(folder)
    (folder / "agent").mkdir(parents=True)
    (folder / "protocol").mkdir()
    for path in sorted(DIR_SELF.glob("agent_*.py")):
        if path.name != "agent_send.py":
            shutil.copy(path, folder / "agent" / path.name)
    for file_name in PROTOCOL_FILE_LIST:
        shutil.copy(DIR_PROTOCOL / file_name, folder / "protocol" / file_name)
    shutil.copy(DIR_SELF / "requirements.txt", folder / "requirements.txt")
    shutil.copy(DIR_SELF / "container" / "Dockerfile", folder / "Dockerfile")
    for script in ("agent-host.sh", "agent-clean.sh"):
        shutil.copy(DIR_SELF / "script-host" / script, folder / script)
        (folder / script).chmod(0o755)
    (folder / "agent.env").write_text("\n".join([
        "# how the agent runs on this machine: written by agent_send.py (agent-host.sh reads it)",
        f"RUN_MODE={shlex.quote(str(host.get('run_mode') or 'container'))}",
        f"NAME={shlex.quote(str(host.get('container_name') or 'obsidian-remote-agent'))}",
        f"PORT={int(agent.get('api_port') or 45255)}",
        f"PYTHON={shlex.quote(str(host.get('python') or 'python3'))}",
        f"MOUNT_ALLOWED={1 if host.get('is_mount_allowed') else 0}",
    ]) + "\n")
    return folder


# ------------------------------------------------------------------------- ssh

def ssh_run(agent, command, is_checked=True, input_text=None, is_captured=False):
    ssh, _folder = host_of(agent)
    answer = subprocess.run(["ssh"] + SSH_OPTION_LIST + [ssh, command], input=input_text, capture_output=is_captured, text=True)
    if is_checked and answer.returncode != 0:
        if is_captured:
            print((answer.stderr or answer.stdout).rstrip(), file=sys.stderr)
        raise SystemExit(f"{ssh} refused: {command}")
    return answer


def host_script(agent, *args, is_checked=True, input_text=None, is_captured=False, script="agent-host.sh"):
    _ssh, folder = host_of(agent)
    return ssh_run(agent, f"cd {dir_shell(folder)} && ./{script} {' '.join(shlex.quote(str(one)) for one in args)}", is_checked, input_text, is_captured)


def bundle_send(name, agent):
    folder_local = bundle_write(name, agent)
    ssh, folder = host_of(agent)
    ssh_run(agent, f"mkdir -p {dir_shell(folder)}/data {dir_shell(folder)}/mnt")
    remote = f"{ssh}:{folder[2:] if folder.startswith('~/') else folder}"
    # what the machine holds of the agent (data/, mnt/ with the shares mounted in it, venv/) is
    # never compared, entered or deleted: excluded AND protected
    filter_list = []
    for one in ("/data/", "/mnt/", "/venv/"):
        filter_list += ["--filter", f"protect {one}", "--exclude", one]
    answer = subprocess.run(
        ["rsync", "-rlptz", "--delete", "-e", "ssh " + " ".join(SSH_OPTION_LIST)] + filter_list + ["--exclude", "__pycache__", f"{folder_local}/", f"{remote}/"],
        capture_output=True, text=True,
    )
    if answer.returncode != 0:
        raise SystemExit(f"the agent was not sent: {answer.stderr.strip()}")
    print(f"sent to {ssh}:{folder}")


# ------------------------------------------------------------------ local api

def op_ask(agent, op, params=None):
    """one op of the agent, asked on its machine -> its answer { code, message, data }."""
    answer = host_script(agent, "op", op, "-", is_checked=False, input_text=json.dumps(params or {}, ensure_ascii=False), is_captured=True)
    try:
        return json.loads(answer.stdout)
    except ValueError:
        return {"code": -9, "message": (answer.stdout or answer.stderr).strip()[:600]}


def api_wait(agent):
    time_end = time.time() + API_WAIT_SEC
    while True:
        answer = op_ask(agent, "agentInfo")
        if answer.get("code") == 0:
            return answer["data"]
        if time.time() > time_end:
            raise SystemExit(f"the agent did not answer in {API_WAIT_SEC} s: {answer.get('message')}")
        time.sleep(2)


def join(agent, token):
    token = (token or "").strip()
    if not token:
        raise SystemExit("no join token: copy it from the page (Manage, the agent, Install) and give it on the standard input")
    answer = host_script(agent, "join", "-", is_checked=False, input_text=token, is_captured=True)
    print(answer.stdout.rstrip() or answer.stderr.rstrip())
    return answer.returncode


def status(agent):
    shown = host_script(agent, "status", is_checked=False, is_captured=True)
    # its first line: whether the container (the process) runs; the rest is what agentInfo says below
    print((shown.stdout or shown.stderr).strip().split("\n")[0])
    answer = op_ask(agent, "agentInfo")
    if answer.get("code") != 0:
        print(f"the agent does not answer: {answer.get('message')}")
        return 1
    info = answer["data"]
    cloud = info.get("cloud") or {}
    print(f"agent {info.get('agentId') or '(not joined)'} {info.get('version')} on {info['host']['name']} ({info['host']['platform']}, python {info['host']['python']}), run mode {info.get('runMode')}")
    print(f"  cloud     {'connected' if cloud.get('isConnected') else 'NOT connected: ' + str(cloud.get('message'))}")
    for name, capability in (info.get("capability") or {}).items():
        print(f"  {name:<9} {'yes' if capability.get('isSupported') else 'no: ' + capability.get('why', '')}")
    for location in info.get("locationList") or []:
        print(f"  place     {location['name']}: //{location.get('host')}/{location.get('share')} as {location.get('user') or 'guest'}")
    for mount in info.get("mountList") or []:
        print(f"  mount     {mount['name']} at {mount['path']}: {mount['state']} {mount.get('message') or ''}")
    for vault in info.get("vaultList") or []:
        print(f"  vault     {vault['vaultId']}: {vault['state']} {vault.get('message') or ''}")
    return 0


def clean(agent, is_yes):
    """the agent removed whole, by agent-clean.sh on its machine: what it will remove is said first."""
    _ssh, folder = host_of(agent)
    shown = ssh_run(agent, f"if [ -x {dir_shell(folder)}/agent-clean.sh ]; then {dir_shell(folder)}/agent-clean.sh --dry-run; else echo no-agent; fi", is_checked=False, is_captured=True)
    if shown.stdout.strip() == "no-agent":
        print(f"there is no agent in {folder} (nothing removed)")
        return 0
    print(shown.stdout.rstrip())
    if shown.returncode != 0:
        print(shown.stderr.rstrip(), file=sys.stderr)
        return shown.returncode
    if not is_yes and input("remove all of it there? type yes: ").strip() != "yes":
        print("nothing removed")
        return 1
    answer = ssh_run(agent, f"{dir_shell(folder)}/agent-clean.sh --yes", is_checked=False)
    return answer.returncode


# ------------------------------------------------------------------------ main

def main():
    parser = argparse.ArgumentParser(description="a local agent of obsidian-remote on its machine, worked by ssh")
    parser.add_argument("name", help="the machine, in agent/config.yaml (agent_by_name)")
    parser.add_argument("command", choices=["install", "join", "status", "log", "start", "stop", "restart", "op", "uninstall", "clean", "write"])
    parser.add_argument("rest", nargs="*", help="join: TOKEN | -; op: OP [JSON | -]")
    parser.add_argument("-n", type=int, default=100, help="log: how many lines")
    parser.add_argument("--token-stdin", action="store_true", help="install: the join token is on the standard input")
    parser.add_argument("--yes", action="store_true", help="clean: ask nothing")
    args = parser.parse_args()
    agent = agent_config_get(args.name)
    if args.command == "write":
        print(f"written: {bundle_write(args.name, agent)}")
        return 0
    if args.command == "install":
        token = sys.stdin.read() if args.token_stdin else ""
        bundle_send(args.name, agent)
        host_script(agent, "install")
        host_script(agent, "restart")
        api_wait(agent)
        if token.strip():
            join(agent, token)
            time.sleep(3)
        return status(agent)
    if args.command == "join":
        token = args.rest[0] if args.rest and args.rest[0] != "-" else sys.stdin.read()
        return join(agent, token)
    if args.command == "status":
        return status(agent)
    if args.command == "log":
        return host_script(agent, "log", args.n, is_checked=False).returncode
    if args.command in ("start", "stop", "restart", "uninstall"):
        return host_script(agent, args.command, is_checked=False).returncode
    if args.command == "op":
        if not args.rest:
            raise SystemExit("op OP [JSON | -]")
        text = (sys.stdin.read() if args.rest[1] == "-" else args.rest[1]) if len(args.rest) > 1 else "{}"
        answer = op_ask(agent, args.rest[0], json.loads(text or "{}"))
        print(json.dumps(answer, indent=2, ensure_ascii=False))
        return 0 if answer.get("code") == 0 else 1
    if args.command == "clean":
        return clean(agent, args.yes)
    return 1


if __name__ == "__main__":
    sys.exit(main())
