from __future__ import annotations

import select

from psycopg import connect

from event_push.channels import CHANNEL_FRONTEND_EVENT
from event_push.notify import get_listen_db_config
from event_push.payload import build_connected_payload, build_error_payload, build_heartbeat_payload, dumps_event_payload
from login import get_user_by_token


def _parse_auth_token_from_query(query_string: str):
    for part in str(query_string or "").split("&"):
        if part.startswith("authToken="):
            return part.split("=", 1)[1].strip()
    return ""


def register_event_ws_routes(sock):
    @sock.route("/ws/events")
    def frontend_events(ws):
        auth_token = _parse_auth_token_from_query(ws.environ.get("QUERY_STRING"))
        if not get_user_by_token(auth_token):
            ws.send(dumps_event_payload(build_error_payload("unauthorized")))
            return

        with connect(**get_listen_db_config(), autocommit=True) as db:
            with db.cursor() as cursor:
                cursor.execute(f"listen {CHANNEL_FRONTEND_EVENT}")
            ws.send(dumps_event_payload(build_connected_payload()))

            while True:
                readable, _writable, _error = select.select([db], [], [], 25)
                if not readable:
                    ws.send(dumps_event_payload(build_heartbeat_payload()))
                    continue
                for notify in db.notifies():
                    payload_text = str(getattr(notify, "payload") or "")
                    if payload_text:
                        ws.send(payload_text)
                    else:
                        ws.send(dumps_event_payload(build_heartbeat_payload()))
