# what an operator does from this machine with the space of ONE account of the deployment,
# without its password: every request goes to the maintenance door of the backend service
# subsystem (its api function invoked by the deploy user), as that account, so it is what the
# portal Manage would do, and the account's page shows it afterwards.
#
#   python3 space_manage.py [--user-id U] COMMAND ...
#
#   space                                       the space: its agents and vaults (made when the account has none)
#   agent-create NAME                           an agent made: prints its join token, what it is installed with
#   agent-token AGENT                           the join token of an agent, again
#   agent-list
#   agent-call AGENT OP [PARAMS_JSON]           a management op of an agent: agentInfo, locationList, locationSet,
#        [--secret JSON | --secret-file FILE    locationRemove, mountList, mountAdd, mountRemove, dirList, settingSet.
#         | --password-ask]                     a password goes in what the call carries that is kept nowhere
#                                               (secret): typed at a prompt, or a file holding { password }
#   vault-create NAME --agent AGENT --access JSON [--setting JSON] [--no-scan]
#   vault-list
#   vault-get VAULT
#   vault-set VAULT [--name N] [--setting JSON]
#   vault-scan VAULT [--full] [--watch]         --watch: how far the scan is, every few seconds, until it ends
#   vault-watch VAULT
#   api NAME [PARAMS_JSON]                      any api of the template, as it is
#   space-remove                                the space deleted (asks confirm-YYYYMMDD): its agents and
#                                               their queues, its vaults with their rows, objects and links.
#                                               an agent still running keeps its places and mounts, and is
#                                               joined to another space with a new token (agent_send.py join)
#
#   AGENT, VAULT: an id or a name of the space.
#   --user-id: the account; absent: space.userId of ../product.0.yaml (git-ignored), else its
#   operator.userId.
#
# the account must be allowed the template (the audience of obsidian-remote: a role, by default
# product-obsidian-remote; or an allowance an account admin gave it): the subsystem says so otherwise.

import argparse
import getpass
import json
import sys
import time
from pathlib import Path

DIR_SELF = Path(__file__).resolve().parent
sys.path.insert(0, str(DIR_SELF))
from aws_oa_dir import DIR_AWS_OA  # noqa: E402,F401  the repository of the deployment, on the path of python

import yaml  # noqa: E402

from aws_utils import maintain_invoke  # noqa: E402
from aws_utils import delete_confirm  # noqa: E402
from config_gen import CONFIG_KEY, aws_client_make, config_load, space_user_id_get, subsystem_gen_load  # noqa: E402

WATCH_INTERVAL_SEC = 5
SCAN_STATE_END_LIST = ["idle", "failed"]


class Door:
    """the subsystem at its maintenance door, as one account."""

    def __init__(self, config, user_id):
        self.config = config
        self.user_id = user_id
        self.lambda_client = aws_client_make(config, "lambda")
        self.function_name = subsystem_gen_load()["api_function"]
        self.template_name = config[CONFIG_KEY]["template_name"]

    def request(self, method, path, args):
        answer = maintain_invoke(self.lambda_client, self.function_name, self.user_id, method, path, args, time_zone="+09")
        if answer.get("code") != 0:
            raise SystemExit(f"{method} {path}{' ' + str(args.get('api')) if args.get('api') else ''} answered {answer.get('code')}: {answer.get('message')} {json.dumps(answer.get('data'), ensure_ascii=False) if answer.get('data') else ''}")
        return answer.get("data")

    def space_find(self):
        """the instance of the account, or None."""
        registry = self.request("GET", "/registry", {})
        found = [one for one in registry.get("instanceList") or [] if (one.get("template") or {}).get("name") == self.template_name]
        return found[0] if found else None

    def space_ensure(self):
        """the instance of the account: its space, made when it has none."""
        registry = self.request("GET", "/registry", {})
        found = [one for one in registry.get("instanceList") or [] if (one.get("template") or {}).get("name") == self.template_name]
        if found:
            return found[0]
        made = self.request("POST", "/instance/create", {"templateName": self.template_name})["instance"]
        print(f"(the account had no space: made {made['serviceId']})")
        return made

    def api(self, api_name, params=None, secret=None):
        args = {"target": {"templateName": self.template_name}, "api": api_name, "params": params or {}}
        if secret:
            args["secret"] = secret
        return self.request("POST", "/api/call", args)


def json_arg(text, what):
    if text is None:
        return None
    try:
        return json.loads(text)
    except ValueError as error:
        raise SystemExit(f"{what} is json: {error}")


def name_resolve(item_list, key_id, given, what):
    """an agent or a vault named by its id or its name -> its id."""
    for one in item_list:
        if one[key_id] == given:
            return given
    match_list = [one for one in item_list if one.get("name") == given]
    if len(match_list) == 1:
        return match_list[0][key_id]
    raise SystemExit(f"no {what} {given!r} in the space" if not match_list else f"several {what}s are called {given!r}: name it by its id")


def secret_read(args):
    if args.password_ask:
        return {"password": getpass.getpass("the password of the network place (kept by the agent alone): ")}
    if args.secret_file:
        held = yaml.safe_load(Path(args.secret_file).read_text(encoding="utf-8"))
        if not isinstance(held, dict):
            raise SystemExit(f"{args.secret_file} holds no mapping")
        return held
    return json_arg(args.secret, "--secret")


def scan_line(vault):
    state = vault.get("state") or {}
    scan, count = state.get("scan") or {}, state.get("count") or {}
    return (
        f"{time.strftime('%H:%M:%S')} {scan.get('state', '?'):6} seen {scan.get('fileSeen', 0)}, parsed {scan.get('noteParsed', 0)}, "
        f"pushed {scan.get('rowPushed', 0)}/{scan.get('rowTotal', 0)}; files {count.get('file', 0)} (notes {count.get('note', 0)}), "
        f"links {count.get('link', 0)} ({count.get('linkUnresolved', 0)} not found)" + (f"; {scan['message']}" if scan.get("message") else "")
        + ("" if vault.get("isAgentOnline") else "; the agent is away")
    )


def watch(door, vault_id):
    while True:
        vault = door.api("vaultGet", {"vaultId": vault_id})["vault"]
        print(scan_line(vault), flush=True)
        if ((vault.get("state") or {}).get("scan") or {}).get("state") in SCAN_STATE_END_LIST:
            return vault
        time.sleep(WATCH_INTERVAL_SEC)


def show(value):
    print(json.dumps(value, indent=2, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description="the space of one account of obsidian-remote, worked from this machine")
    parser.add_argument("--user-id", default="", help="the account; absent: space.userId of ../product.0.yaml, else its operator.userId")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("space")
    sub.add_parser("agent-create").add_argument("name")
    sub.add_parser("agent-token").add_argument("agent")
    sub.add_parser("agent-list")
    call = sub.add_parser("agent-call")
    call.add_argument("agent")
    call.add_argument("op")
    call.add_argument("params", nargs="?")
    call.add_argument("--secret", help="json: what the call carries that is kept nowhere ({ password })")
    call.add_argument("--secret-file", help="a yaml or json file holding that mapping")
    call.add_argument("--password-ask", action="store_true", help="the password typed at a prompt")
    create = sub.add_parser("vault-create")
    create.add_argument("name")
    create.add_argument("--agent", required=True)
    create.add_argument("--access", required=True, help='json: { "kind": "mount", "path": ..., "mountName"?: ... } or { "kind": "smb", "location": ..., "path": ... }')
    create.add_argument("--setting", help="json: a patch of the setting of a new vault")
    create.add_argument("--no-scan", action="store_true")
    sub.add_parser("vault-list")
    sub.add_parser("vault-get").add_argument("vault")
    vault_set = sub.add_parser("vault-set")
    vault_set.add_argument("vault")
    vault_set.add_argument("--name")
    vault_set.add_argument("--setting", help="json: a patch of its setting")
    scan = sub.add_parser("vault-scan")
    scan.add_argument("vault")
    scan.add_argument("--full", action="store_true")
    scan.add_argument("--watch", action="store_true")
    sub.add_parser("vault-watch").add_argument("vault")
    raw = sub.add_parser("api")
    raw.add_argument("name")
    raw.add_argument("params", nargs="?")
    sub.add_parser("space-remove")
    args = parser.parse_args()

    user_id = args.user_id or space_user_id_get()
    if not user_id:
        raise SystemExit("which account: --user-id, or space.userId / operator.userId of ../product.0.yaml")
    door = Door(config_load(), user_id)
    if args.command == "space-remove":
        found = door.space_find()
        if found is None:
            print(f"the account {user_id} has no space")
            return 0
        try:
            held = door.api("spaceGet")
            what = f"its {len(held['agentList'])} agent(s) and {len(held['vaultList'])} vault(s)"
        except SystemExit as error:
            # a space whose removal stopped half way takes no call: what it holds is not known
            what = f"whatever it still holds ({error})"
        delete_confirm(
            f"The space {found['serviceId']} of the account {user_id} will be deleted with {what}: their rows, queues, "
            "objects and public links. The files of the vaults at home are not touched."
        )
        door.request("POST", "/instance/delete", {"serviceId": found["serviceId"]})
        print(f"the space {found['serviceId']} is deleted")
        return 0
    instance = door.space_ensure()

    def space():
        return door.api("spaceGet")

    def agent_id_of(given):
        return name_resolve(space()["agentList"], "agentId", given, "agent")

    def vault_id_of(given):
        return name_resolve(space()["vaultList"], "vaultId", given, "vault")

    if args.command == "space":
        print(f"the space {instance['serviceId']} of the account {user_id}")
        show(space())
    elif args.command == "agent-create":
        made = door.api("agentCreate", {"name": args.name})
        print(f"agent {made['agent']['name']} ({made['agent']['agentId']}) made. its join token (install it with it; it is a secret):")
        print(made["joinToken"])
    elif args.command == "agent-token":
        print(door.api("agentJoinTokenGet", {"agentId": agent_id_of(args.agent)})["joinToken"])
    elif args.command == "agent-list":
        for agent in space()["agentList"]:
            state = agent.get("state") or {}
            print(f"{agent['agentId']}  {agent['name']:20} {'online' if agent['isOnline'] else 'away  '}  {state.get('version', '')} {(state.get('host') or {}).get('name', '')} {state.get('runMode', '')}")
    elif args.command == "agent-call":
        show(door.api("agentCall", {"agentId": agent_id_of(args.agent), "op": args.op, "params": json_arg(args.params, "PARAMS_JSON") or {}}, secret_read(args)))
    elif args.command == "vault-create":
        made = door.api("vaultCreate", {
            "name": args.name, "agentId": agent_id_of(args.agent), "access": json_arg(args.access, "--access"),
            "setting": json_arg(args.setting, "--setting"), "isScanStarted": not args.no_scan,
        })
        show(made)
        if not made["isAgentTold"]:
            print(f"the agent was not told now ({made.get('agentMessage')}): it takes the vault up when it connects")
    elif args.command == "vault-list":
        for vault in space()["vaultList"]:
            print(f"{vault['vaultId']}  {vault['name']:20} agent {vault['agentId']}  {json.dumps(vault['access'], ensure_ascii=False)}")
            print(f"    {scan_line(vault)}")
    elif args.command == "vault-get":
        show(door.api("vaultGet", {"vaultId": vault_id_of(args.vault)}))
    elif args.command == "vault-set":
        params = {"vaultId": vault_id_of(args.vault)}
        if args.name:
            params["name"] = args.name
        if args.setting:
            params["setting"] = json_arg(args.setting, "--setting")
        show(door.api("vaultSet", params))
    elif args.command == "vault-scan":
        vault_id = vault_id_of(args.vault)
        door.api("vaultScan", {"vaultId": vault_id, "isFull": args.full})
        print("the scan is started")
        if args.watch:
            watch(door, vault_id)
    elif args.command == "vault-watch":
        watch(door, vault_id_of(args.vault))
    elif args.command == "api":
        show(door.api(args.name, json_arg(args.params, "PARAMS_JSON") or {}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
