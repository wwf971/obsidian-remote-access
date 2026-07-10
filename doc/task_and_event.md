# Task And Event

## Core Idea

PostgreSQL holds durable state. WebSocket messages are refresh hints or live progress hints. The frontend must read real durable state from HTTP APIs after receiving a major hint.

This avoids the pattern where WebSocket carries authoritative state and later diverges from the database.

Task progress has two message classes:

| Class | Durable | Source | Purpose |
|---|---|---|---|
| Major message | yes | PostgreSQL row change, then `pg_notify` | Durable task status and checkpoint progress |
| Minor message | no | Backend process, then `pg_notify` | Fast live task progress between durable checkpoints |

Minor messages are allowed to be missed. They must never be the only place where final status or final counts exist.

Two kinds of background work:

| Kind | Table | Purpose |
|---|---|---|
| Index queue | `obj_index_message` | Async Elasticsearch indexing per object |
| User-visible task | `task` | Long scan/update jobs with progress for the UI |

PostgreSQL `pg_notify` connects database changes to the backend WebSocket relay. This is not a message queue. If notify is missed, polling still works.

## End-To-End Flow

```text
SQL row change (obj / obj_index_message / task / vault)
  -> trigger notify_frontend_event()
  -> pg_notify on channel frontend_event
  -> backend WebSocket connection (LISTEN frontend_event)
  -> browser receives JSON hint
  -> frontend MobX store refreshes from HTTP API
```

For minor task progress:

```text
scan/update loop
  -> backend builds taskProgressMinor event at most every 0.1 seconds
  -> pg_notify on channel frontend_event without changing task row
  -> backend WebSocket connection forwards event JSON
  -> frontend MobX store applies it only when taskEventSeq is newer
```

For index workers:

```text
obj_index_message insert/update
  -> pg_notify on channel index_worker_wake
  -> index worker LISTEN loop wakes up
  -> worker claims rows from obj_index_message
  -> worker calls index process logic
```

Workers also poll when no notify arrives.

## Source Of Truth

| Data | Source |
|---|---|
| Object tree | PostgreSQL `obj` |
| Index queue | PostgreSQL `obj_index_message` |
| Task status | PostgreSQL `task` |
| Search/path/content | Elasticsearch |
| WebSocket event | Hint only |

## PostgreSQL Notify Channels

| Channel | Listener | Meaning |
|---|---|---|
| `frontend_event` | WebSocket relay (`/ws/events`) | Something changed; frontend should refresh |
| `index_worker_wake` | Index worker process | Index queue may have pending work |

Triggers live in `database/event_push.sql`. They fire after commit on `obj`, `obj_index_message`, `task`, and `vault`.

## WebSocket

Endpoint: `GET /ws/events?authToken=<token>`

Implementation: `backend/event_push/ws_relay.py`

After auth, the connection:

1. Sends `connected`
2. LISTEN `frontend_event`
3. Forwards each notify event JSON to the browser
4. Sends `heartbeat` every 25 seconds when idle

Frontend rule: on any event except `heartbeat`, refresh the relevant API view. Debounce by `vaultId` when many `objUpdate` events arrive during scan.

## Event Semantics

Every notify/WebSocket message is one JSON object with field `eventName`.

### Connection events (from WebSocket relay only)

| eventName | Fields | Meaning |
|---|---|---|
| `connected` | none | WebSocket ready |
| `heartbeat` | none | Keep connection alive |
| `error` | `message` | Auth or connection error |

### Database events (from triggers)

| eventName | Key fields | Frontend refresh |
|---|---|---|
| `objUpdate` | `vaultId`, `objId`, `operation`, `indexStatus` | `GET /obj/get/<objId>` or folder list if folder view is open |
| `indexMessageUpdate` | `vaultId`, `objId`, `messageStatus` | `GET /index/message/list` or stale list if index panel open |
| `taskUpdate` | `taskId`, `vaultId`, `taskStatus`, `taskType` | `GET /task/get/<taskId>` or task list |
| `vaultUpdate` | `vaultId`, `operation` | `GET /vault/list` |

These are major messages. For task progress, the durable order field is inside the task row: `taskInfo.taskEventSeq`. A major `taskUpdate` event tells the frontend to fetch the task row; the fetched row may have a lower `taskEventSeq` than a minor message already rendered, so the frontend preserves the newer running progress until a newer durable row or final task row arrives.

### Minor task progress events (from backend process)

| eventName | Key fields | Frontend behavior |
|---|---|---|
| `taskProgressMinor` | `taskId`, `vaultId`, `taskType`, `taskStatus`, `taskStatusText`, `taskInfo` | Patch visible running task progress if `taskInfo.taskEventSeq` is newer |

Minor messages are non-durable and are sent at most every 0.1 seconds by one running scan/update process. The event includes the same progress fields stored in `taskInfo`, such as `countSeen`, `countUpserted`, `countIndexMetadataAndContent`, `countIndexMetadataOnly`, `countSkipFully`, `reasonIndexMetadataOnlyCounts`, `reasonSkipFullyCounts`, `countDeleted`, `path`, and `taskEventSeq`.

Ordering rule:

1. Each task progress update gets a monotonic `taskEventSeq`.
2. The frontend ignores any task progress message whose `taskEventSeq` is older than the one already rendered for that task.
3. A final task row wins over running-progress merge rules because final state is durable and complete.

Common fields on database events:

| Field | Meaning |
|---|---|
| `sourceTable` | SQL table that changed |
| `operation` | `INSERT`, `UPDATE`, or `DELETE` |
| `vaultId` | Vault scope when known |
| `objId` | Object id when relevant |
| `taskId` | Task id when relevant |

Example:

```json
{
  "eventName": "taskUpdate",
  "sourceTable": "task",
  "operation": "UPDATE",
  "vaultId": "k8m2p9x4a1bq",
  "taskId": "m4k8x2p1q9ab",
  "taskStatus": 1,
  "taskType": "scanVault"
}
```

Do not treat event body as full row data. Always fetch from API.

## Task Table

Schema: `database/event_push.sql`

| Column | Meaning |
|---|---|
| `taskId` | 12-char random id |
| `vaultId` | Vault this task belongs to |
| `taskType` | `scanVault`, `scanVaultPathOnly`, `updateDir`, `updateFile`, `updateDirPathOnly`, `updateFilePathOnly` |
| `taskStatus` | `1` running, `2` success, `3` fail, `4` cancel |
| `taskStatusText` | Short text: `running`, `success`, `fail`, `cancel` |
| `taskInfo` | JSON progress and result fields |
| `startedAt`, `startedAtTimezone` | Task start timestamp and timezone minutes |
| `finishedAt`, `finishedAtTimezone` | Task end timestamp and timezone minutes; set for success and fail |

Task API:

| Endpoint | Purpose |
|---|---|
| `POST /task/list` | List tasks, optional filter by `vaultId`, `taskStatus` |
| `GET /task/get/<taskId>` | One task row |
| `POST /task/delete` | Delete one non-running task row |

Scan/update APIs create a task row when:

- `POST /scan/vault/run` — always (unless `isCreateTask: false`)
- `POST /scan/vault/path-only` — always (unless `isCreateTask: false`)
- `POST /update/dir`, `POST /update/file` — when `isCreateTask: true`
- `POST /update/dir/path-only`, `POST /update/file/path-only` — when `isCreateTask: true`

During scan/update, the task row is updated every 100 seen items with counts from the scan result (`countSeen`, `countUpserted`, `countIndexMetadataAndContent`, `countIndexMetadataOnly`, `countSkipFully`, etc.). Update task info includes `indexMode` and `isForceRecreate` when requested. Each task row update triggers a major `taskUpdate` message on WebSocket.

### Scan item result patterns

For each seen SMB item, scan uses these result patterns:

| Pattern | Meaning | Task count |
|---|---|---|
| Skip fully | No PostgreSQL object metadata and no Elasticsearch document are written for this seen item. | `countSkipFully` |
| Index metadata only | PostgreSQL object metadata is stored, and Elasticsearch gets searchable metadata such as `name`, `path`, `suffix`, and `tagsId`. File body text is not read and `contentLines` is empty. | `countIndexMetadataOnly` |
| Index metadata and content | PostgreSQL object metadata is stored, Elasticsearch gets metadata, and text body lines are indexed into `contentLines`. | `countIndexMetadataAndContent` |

Reasons are nested under a behavior outcome:

| Reason map | Meaning |
|---|---|
| `reasonIndexMetadataOnlyCounts.dir` | metadata-only because item is a dir |
| `reasonIndexMetadataOnlyCounts.nonNote` | metadata-only because file is not a note file |
| `reasonIndexMetadataOnlyCounts.pathOnly` | metadata-only because path-only mode was requested |
| `reasonIndexMetadataOnlyCounts.contentExcluded` | metadata-only because content-exclude config forbids reading body text |
| `reasonIndexMetadataOnlyCounts.tooManyLines` | metadata-only because text line count is too large for one Elasticsearch document |
| `reasonSkipFullyCounts.excluded` | skip fully because item is excluded by scan config |
| `reasonSkipFullyCounts.unchanged` | skip fully because existing object needs no DB/index update |

Task progress `path` is always vault-relative, such as `/2A-物理∣天文/`. It must not show the full SMB path under the file access point root.

Between major updates, the scan loop may emit minor `taskProgressMinor` messages at most every 0.1 seconds. These are not written to PostgreSQL. They improve visible progress smoothness only.

Path-only scan/update tasks use the same task progress fields, but skip file text download and note parsing. They update PostgreSQL file/folder rows and rewrite Elasticsearch docs with searchable `name` and `path` fields only.

Content-excluded files use the same searchable `name` and `path` behavior as path-only indexing for that file, even when the larger scan is running in full mode.

Task deletion only accepts tasks whose `taskStatus` is not `1`. The delete operation removes the task row from PostgreSQL and emits a `taskUpdate` event with `operation: DELETE`, so the frontend should refresh the visible task list after deletion.

Frontend task progress UI shows start and end time using the project time format `yyyymmdd_hhmmsscc+09`, where `cc` is 10 millisecond precision and timezone is hour precision. Time consumption is derived from `startedAt` and `finishedAt`; running tasks use current frontend time as the temporary end.

## Index Queue (Database Message Queue)

Design detail: `doc/index_db_consistency.md`.

The index queue is `obj_index_message`. One row per `objId`. Enqueued in the same SQL transaction as `obj` changes.

Worker claim: `POST /index/message/claim`

Process one message: `POST /index/obj/process`

Background worker entry point:

```bash
cd backend
python -m event_push.index_worker
```

The worker listens on `index_worker_wake` and polls when idle. It claims messages and calls index process logic.

**Limitation:** the background worker does not download markdown text from SMB yet. When `isIndexNow` is false during scan, indexed note files may get empty `contentLines` until text fetch is added to the worker. Scan with default `isIndexNow: true` still indexes text inline in the HTTP handler.

## Backend Module Layout

All push-related code lives under `backend/event_push/`:

| File | Role |
|---|---|
| `channels.py` | Channel names, event names, task status codes |
| event builder module | Build JSON event objects |
| `notify.py` | Call `pg_notify` from Python when needed outside triggers |
| `task_service.py` | Task CRUD |
| `ws_relay.py` | WebSocket LISTEN relay to frontend |
| `index_worker.py` | Background index worker loop |
| `register_routes.py` | Register WebSocket and task HTTP routes |

Integration points outside `event_push/`:

| Location | Role |
|---|---|
| `database/event_push.sql` | Task table + notify triggers |
| `backend/db.py` | Loads `event_push.sql` at bootstrap |
| `backend/scan_service.py` | Creates/updates task rows during scan/update |
| `backend/obj_service.py` | Enqueues index messages (triggers fire notify) |
| `backend/app.py` | Registers routes and WebSocket |

## Frontend Pattern

Follow `project/ai-skills/app-dev/references/frontend-design.md`: MobX store owns state; components do not call HTTP directly.

Suggested store behavior:

1. On app load, open WebSocket with auth token.
2. On `taskUpdate` for visible task, call `GET /task/get/<taskId>` or refresh the visible task list.
3. On `taskProgressMinor`, patch the MobX task item only when `taskInfo.taskEventSeq` is newer than the displayed task item.
4. On `objUpdate` for current vault, debounce then refresh folder list or open object.
5. On `indexMessageUpdate`, refresh stale/index panel if open.
6. Display running tasks in the same task list as finished tasks. Poll task list every few seconds while a task is running, and less often when idle, because notify can be missed.
7. Task progress list selection is stored in MobX as `taskIdsSelected`, allowing multi-select delete through the task list context menu.

## What Is Not In Scope Yet

- Background scan job detached from HTTP request (scan still runs inside the request handler; task row tracks progress and emits events during that request)
- Task cancel API
- WebSocket fan-out across multiple backend instances (each instance has its own LISTEN connections; all receive the same PostgreSQL notify)
- Separate notify channel per user (all authenticated clients receive all vault events; filter client-side by `vaultId`)
