from __future__ import annotations

from typing import Any, Callable

from event_push.task_service import delete_task, get_task, list_tasks
from event_push.ws_relay import register_event_ws_routes


def register_event_push_routes(app, sock, run_api: Callable[..., Any]):
    register_event_ws_routes(sock)

    @app.post("/task/list")
    def route_task_list():
        from flask import request

        body = request.get_json(silent=True) or {}
        return run_api(lambda: list_tasks(body))

    @app.get("/task/get/<task_id>")
    def route_task_get(task_id: str):
        return run_api(lambda: get_task(task_id))

    @app.post("/task/delete")
    def route_task_delete():
        from flask import request

        body = request.get_json(silent=True) or {}
        return run_api(lambda: delete_task(body.get("taskId")), permission="W")
