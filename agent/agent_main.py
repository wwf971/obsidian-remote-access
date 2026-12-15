# the local agent of obsidian-remote as a program.
#
#   agent_main.py run              the agent: its task loop, its beat, its local api. until SIGTERM / ctrl-c
#   agent_main.py join TOKEN       the agent given its space (the join token the page made for it): asked of
#                                  the running agent through its local api; written into its config when none runs
#   agent_main.py info             what the running agent says of itself
#   agent_main.py op NAME [JSON]   one op of the running agent (Agent.OP_TABLE), through its local api.
#                                  JSON "-": the parameters are read from the standard input (a password
#                                  then stands in no process list)
#   agent_main.py version
#
# where it keeps things and how it runs is said by the environment: agent_config.py.

import json
import os
import signal
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

DIR_SELF = Path(__file__).resolve().parent
for folder in (DIR_SELF, DIR_SELF.parent / "protocol"):
    if folder.is_dir() and str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

from agent_config import AGENT_KEY_LIST, AGENT_VERSION, AgentConfig  # noqa: E402
from agent_http import api_address_get  # noqa: E402
from remote_protocol import join_token_read  # noqa: E402

API_TIMEOUT_SEC = 900


def api_ask(config, method, path, body=None):
    """one request of the local api of the running agent -> its answer."""
    host, port = api_address_get()
    request = urllib.request.Request(
        f"http://{'127.0.0.1' if host == '0.0.0.0' else host}:{port}{path}", method=method,
        data=json.dumps(body).encode("utf-8") if body is not None else None,
        headers={"Authorization": f"Bearer {config.token_get()}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=API_TIMEOUT_SEC) as answer:
            return json.loads(answer.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        try:
            return json.loads(error.read().decode("utf-8"))
        except ValueError:
            return {"code": -1, "message": f"the local api answered {error.code}"}
    except OSError as error:
        return {"code": -9, "message": f"the local api of the agent was not reached on port {port}: {error}", "data": {"reason": "agentNotRunning"}}


def answer_print(answer):
    print(json.dumps(answer, indent=2, ensure_ascii=False))
    return 0 if answer.get("code") == 0 else 1


def run():
    from agent_loop import Agent

    config = AgentConfig()
    agent = Agent(config)
    agent.log(f"agent {config.agent_id or '(not joined)'} version {AGENT_VERSION}: data in {config.dir_data}, {len(agent.vault_by_id)} vault(s)")
    agent.start(is_http=True)
    done = threading.Event()
    for name in ("SIGTERM", "SIGINT"):
        signal.signal(getattr(signal, name), lambda *_args: done.set())
    done.wait()
    agent.log("stopping")
    agent.stop()
    return 0


def join(token):
    found = join_token_read(token)
    if found is None:
        print("that is no join token: copy it whole from the page that made the agent", file=sys.stderr)
        return 1
    config = AgentConfig()
    answer = api_ask(config, "POST", "/op", {"op": "join", "params": {"token": token}})
    if (answer.get("data") or {}).get("reason") == "agentNotRunning":
        # no agent runs: the token is written into its config, and it connects when it is started
        config.set("agent", {key: found[key] for key in AGENT_KEY_LIST})
        print(json.dumps({"code": 0, "message": "written into the config: the agent connects when it is started", "data": {"agentId": found["agentId"]}}, indent=2))
        return 0
    return answer_print(answer)


def main():
    args = sys.argv[1:]
    command = args[0] if args else ""
    if command == "run":
        return run()
    if command == "version":
        print(AGENT_VERSION)
        return 0
    if command == "join" and len(args) == 2:
        return join(args[1] if args[1] != "-" else sys.stdin.read().strip())
    if command == "info":
        return answer_print(api_ask(AgentConfig(), "GET", "/status"))
    if command == "op" and len(args) in (2, 3):
        text = (sys.stdin.read() if args[2] == "-" else args[2]) if len(args) == 3 else "{}"
        try:
            params = json.loads(text or "{}")
        except ValueError:
            print("the parameters of an op are one json object", file=sys.stderr)
            return 1
        return answer_print(api_ask(AgentConfig(), "POST", "/op", {"op": args[1], "params": params}))
    print(f"usage: {os.path.basename(sys.argv[0])} run | join TOKEN | info | op NAME [JSON | -] | version", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
