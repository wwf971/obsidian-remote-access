# the local api of the agent: http on the loopback address of its machine. it is how the
# machine itself tells and asks the agent (script-host/agent-host.sh, agent_main.py op,
# agent_send.py through ssh), and a way to look at it when the cloud is away.
#
#   GET  /ping                     that it is there (no token): { agentId, version }
#   GET  /status                   what the agent says of itself (the op agentInfo)
#   POST /op   { op, params }      any op of Agent.OP_TABLE, done as a task of the provider is
#
# every answer is one json object { code, message?, data? }. every request but /ping carries
# the token of the agent (Authorization: Bearer {token}); the token is the file data/api.token,
# readable by whoever may read the data folder of the agent, and never leaves the machine.

import hmac
import json
import os
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from agent_config import AGENT_VERSION, API_PORT_DEFAULT, ENV_API_HOST, ENV_API_PORT
from remote_protocol import CODE_FAILURE, CODE_NOT_FOUND, CODE_REFUSED, OP_AGENT_INFO

BODY_SIZE_MAX = 4 << 20


def handler_make(agent, token):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format, *args):  # noqa: A002  quiet: the agent logs what matters itself
            pass

        def answer(self, status, body):
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def is_allowed(self):
            given = self.headers.get("Authorization") or ""
            return given.startswith("Bearer ") and hmac.compare_digest(given[7:].strip(), token)

        def do_GET(self):  # noqa: N802
            path = self.path.split("?", 1)[0]
            if path == "/ping":
                return self.answer(200, {"code": 0, "data": {"agentId": agent.config.agent_id, "version": AGENT_VERSION}})
            if not self.is_allowed():
                return self.answer(401, {"code": CODE_REFUSED, "message": "the token of the agent is asked (Authorization: Bearer)"})
            if path == "/status":
                return self.answer(200, agent.op_run(OP_AGENT_INFO, {}))
            return self.answer(404, {"code": CODE_NOT_FOUND, "message": f"the local api has no GET {path}"})

        def do_POST(self):  # noqa: N802
            path = self.path.split("?", 1)[0]
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if 0 < length <= BODY_SIZE_MAX else b""
            if not self.is_allowed():
                return self.answer(401, {"code": CODE_REFUSED, "message": "the token of the agent is asked (Authorization: Bearer)"})
            if path != "/op":
                return self.answer(404, {"code": CODE_NOT_FOUND, "message": f"the local api has no POST {path}"})
            try:
                body = json.loads(raw.decode("utf-8")) if raw else {}
            except ValueError:
                return self.answer(400, {"code": CODE_FAILURE, "message": "the body of the request is no json"})
            if not isinstance(body, dict) or not isinstance(body.get("op"), str):
                return self.answer(400, {"code": CODE_FAILURE, "message": "the body is { op, params }"})
            try:
                return self.answer(200, agent.op_run(body["op"], body.get("params")))
            except Exception as error:  # noqa: BLE001
                traceback.print_exc()
                return self.answer(500, {"code": CODE_FAILURE, "message": f"{type(error).__name__}: {error}"})

    return Handler


def api_address_get():
    return os.environ.get(ENV_API_HOST) or "127.0.0.1", int(os.environ.get(ENV_API_PORT) or API_PORT_DEFAULT)


def http_start(agent):
    """the local api started in a thread of its own -> the server (shutdown() ends it)."""
    host, port = api_address_get()
    server = ThreadingHTTPServer((host, port), handler_make(agent, agent.config.token_get()))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, name="http", daemon=True).start()
    agent.log(f"local api on {host}:{port}")
    return server
