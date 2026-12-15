from __future__ import annotations

import argparse
import select
import time

from psycopg import connect

from db import create_random_id
from event_push.channels import CHANNEL_INDEX_WORKER_WAKE
from event_push.notify import get_listen_db_config
from index_service import process_obj_index
from obj_service import claim_messages


def _process_claimed_messages(messages: list[dict]):
    for message in messages:
        obj_id = str(message.get("objId") or "")
        if not obj_id:
            continue
        process_obj_index(
            {
                "objId": obj_id,
                "claimVersion": message.get("claimVersion"),
            }
        )


def run_index_worker_loop(poll_seconds: float = 2.0, claim_limit: int = 20, lease_seconds: int = 120):
    worker_id = create_random_id()
    while True:
        messages = claim_messages(worker_id, limit=claim_limit, lease_seconds=lease_seconds)
        if messages:
            _process_claimed_messages(messages)
            continue

        try:
            with connect(**get_listen_db_config(), autocommit=True) as db:
                with db.cursor() as cursor:
                    cursor.execute(f"listen {CHANNEL_INDEX_WORKER_WAKE}")
                readable, _writable, _error = select.select([db], [], [], poll_seconds)
                if readable:
                    list(db.notifies())
        except Exception:
            time.sleep(poll_seconds)


def main():
    parser = argparse.ArgumentParser(description="Index worker for obj_index_message queue")
    parser.add_argument("--poll-seconds", type=float, default=2.0)
    parser.add_argument("--claim-limit", type=int, default=20)
    parser.add_argument("--lease-seconds", type=int, default=120)
    args = parser.parse_args()
    run_index_worker_loop(
        poll_seconds=args.poll_seconds,
        claim_limit=args.claim_limit,
        lease_seconds=args.lease_seconds,
    )


if __name__ == "__main__":
    main()
