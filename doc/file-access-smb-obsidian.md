
# Obsidian Access SMB

This service is for accessing obsidian vault folders(also referred to as obsidian access points in this project) on network disks. it utilizes file-access-smb service to access network file system.

# Architecture

The backend is a Flask service. Auth mode is selected in config (`internal` or auth-jwt). See **Auth Model** below.

**Stores**

- PostgreSQL is the source of truth for vaults, objects, tags, object-tag mapping, index messages, and task/event state. Object metadata and index state live here. Text body does not.
- Elasticsearch holds the derived object index: char-level search on `name`, `path`, and text lines (`contentLines`). Text body is read from SMB during indexing and written into Elasticsearch.

**Config**

Shared defaults: `config/config.yaml`. Machine-local overrides (endpoints, secrets): `config/config.0.yaml` (gitignored).

**Main flows**

- Scan / update: `POST /update/file`, `POST /update/dir`, and `POST /scan/vault/run` share the same core in `bacWkend/scan_service.py` (`_sync_dir`, `_process_remote_item`). Full vault scan is a recursive dir update at `vault.pathRoot`. Filtering uses `scan_exclude.all`, `scan_exclude.content`, `scan_note`, and optional tracking whitelist `scan_include`.
- Indexing: queue table `obj_index_message` with `claimVersion` for multi-worker claim. See `doc/index_db_consistency.md`.
- Reference parsing: note indexing parses internal links, resolves them to exact vault-relative paths, and stores target `objId` in Elasticsearch `linksVault`. Backlinks search `linksVault.objId`. See `doc/ref.md`.
- Long jobs: task rows, PostgreSQL notify, and WebSocket relay for progress. See `doc/task_and_event.md`.

An Obsidian access point is a vault: a folder under an `#mb/external` file access point in `file-access-smb`. The vault stores `fileAccessSmbEndpointId`, `fileAccessPointId`, and `pathRoot`. Folder listing and text download go through `file-access-smb`.

## Auth Model

Auth is configured under `auth` in `config/config.yaml` or `config/config.0.yaml`.

Standalone mode:

```yaml
auth:
  type: internal
  users:
    - username: example_rw
      password: example_password
      permission: RW
```

`auth.type: internal` uses the service's built-in users and local tokens. This lets the service run independently without auth-jwt.

Shared sign-in mode:

```yaml
auth:
  type: "@wwf971/auth-jwt"
  ip: 127.0.0.1
  port: 9531
  service_id: file-access-smb-obsidian
  read_permission_code: 1
  write_permission_code: 2
  default_permission: RW
```

`auth.type: "@wwf971/auth-jwt"` uses auth-jwt for login and token verification. The frontend still calls this service's `/login` and `/login/token`; the backend adapts those calls to auth-jwt. Existing `R` and `W` permission checks remain in this service. Externally verified users receive `default_permission`.

When this service calls `file-access-smb`, it uses the current user's auth-jwt token to request a temporary token from auth-jwt, then sends that temporary token to `file-access-smb`. This follows the refresh-token to access-token model while keeping `file-access-smb` independent when its own `auth.type` is `internal`.

# Design Choices

### Path is stored in index, not SQL database

PostgreSQL `obj` row stores: `objId`, `vaultId`, `parentObjId`, `name`, type flags (`isDir`, `isNote`), file metadata, and index state. It does **not** store path.

Elasticsearch stores vault-relative `path` per object (see **Stipulations** below). Path is computed from the SQL tree by walking `parentObjId` to root and joining `name` segments. The indexer writes that path into Elasticsearch.

For any operation that needs path (SMB download, API response, path-based folder listing):

1. Read `path` from the Elasticsearch document for that `objId`.
2. If the document is missing, or the stored path does not match the path computed from the current SQL tree, run an immediate index update for that object (and wait when the caller needs a correct path now).
3. Use the updated Elasticsearch `path`. Convert to SMB path with `vault.pathRoot` when calling `file-access-smb`.

SQL remains authoritative for tree shape (`parentObjId`, `name`). Elasticsearch holds the derived path for search and for path-based lookups. Stale Elasticsearch path is repaired on read, not by storing path in SQL.

Implementation: `backend/path_service.py` (`resolve_vault_path`, `compute_vault_path_from_obj_id`, `resolve_obj_id_by_vault_path`).

# Project Folder

## Important Files

- `database/init_db.sql`
- `backend/app.py`
- `backend/obj_service.py`
- `backend/path_service.py`
- `backend/es_service.py`
- `doc/database.md`
- `doc/file_index_es.md`
- `doc/index_db_consistency.md`
- `doc/ref.md`
- `doc/api.md`

Local machine endpoints are in `config/config.0.yaml`, which is ignored by git.

### How to acquire all direct items under a folder in database?

**From SMB (disk truth).** `POST /fap-smb-external/explore/list` with `fileAccessPointId` and SMB folder path (`vault.pathRoot` + vault-relative path).

**From PostgreSQL (logged tree).**

1. Resolve folder vault path to `parentObjId` (walk SQL tree by name, or use `parentObjId` directly in API).
2. `POST /obj/list` with `vaultId` and `parentObjId`, or with `vaultId` and `path` (backend resolves `path` → `parentObjId` via SQL tree + Elasticsearch verify).
3. Query: `where vaultId = ? and parentObjId = ? and isDeleted = false`.

Example:

```json
{
  "vaultId": "k8m2p9x4a1bq",
  "path": "/notes/",
  "limit": 200
}
```

Equivalent SQL after resolving `/notes/` to folder `objId`:

```sql
select objId, parentObjId, name, isDir, ...
from obj
where vaultId = 'k8m2p9x4a1bq'
  and parentObjId = 'm4k8x2p1q9ab'
  and isDeleted = false
order by isDir desc, name asc
limit 200;
```

Response rows include `path` loaded from Elasticsearch (with refresh if stale).

Scan compares SMB direct children (by name) with SQL direct children (by `parentObjId` + `name`).

## Deal with Changes

- **Passive change**: edits on SMB from outside this service; detected on scan.
- **Active change**: this service performs SMB ops and updates SQL + index queue immediately.

Passive scan matches by `(parentObjId, name)`. Active rename/move updates `name` and/or `parentObjId` in SQL, then enqueues index work so Elasticsearch paths are recomputed. See `doc/index_db_consistency.md`.

## Passive Change

Detection during `POST /update/file`, `POST /update/dir`, or `POST /scan/vault/run`:

1. List SMB direct children.
2. List SQL direct children by `parentObjId`.
3. Upsert or delete by `(vaultId, parentObjId, name)`.
4. Index worker writes computed vault-relative path to Elasticsearch.

## Active Change

After SMB success, update SQL tree fields (`name`, `parentObjId`), bump `objVersion`, enqueue index messages. Folder rename changes one folder row in SQL; descendants keep the same `parentObjId` links unless moved. Each affected object gets index work so Elasticsearch recomputes path from the tree.

Elasticsearch path update for descendants: `doc/index_db_consistency.md` section **Active Folder Rename Or Move**.

## How an Obsidian markdown note is stored

**PostgreSQL:** `objId`, `parentObjId`, `name`, metadata, index state. No path. No text body.

**Elasticsearch:** `objId`, `vaultId`, `path`, `name`, `contentLines`, tags, etc. Document `_id` = `objId`.

# Stipulations

All the note path, should be the path relative to its vault folder, not its path in the file access point of file-access-smb service. For example, if the vault folder is `{file-access-point-root}/obsidian-vault/`, and a markdown note file is `{file-access-point-root}/obsidian-vault/a/b.md`, then the markdown note path should always be shown as `/a/b.md`.

Path strings (vault-relative, stored in Elasticsearch):

- Always begin with `/`.
- Directory path always ends with `/` (example: `/notes/`).
- File path never ends with `/` (example: `/notes/daily.md`).
- Always use `/` as separator. Never `\` or `//`.

SMB paths used with `file-access-smb` are derived from `vault.pathRoot` plus vault-relative path (SMB layer may normalize trailing slash differently; conversion is in `path_service.py`).

See `doc/file_index_es.md` and `doc/index_db_consistency.md`.


## Core Object Model

The object model has three user-visible kinds:

| Kind | Flags | Index pattern by default |
|---|---|---|
| dir | `isDir = true`, `isNote = false` | index metadata only |
| note file | `isDir = false`, `isNote = true` | index metadata and content |
| non-note file | `isDir = false`, `isNote = false` | index metadata only |

`isNote` does not mean "text" and does not mean "not binary". It means this file is a note for this service and its body should be indexed as searchable `contentLines` when full indexing is allowed.

Non-note files include images, PDFs, Office files, code scripts, and any other tracked file whose body is not part of the note index. They still get searchable metadata such as `name`, `path`, `suffix`, and `tagsId`.

The scan/index process has exactly three result patterns:

| Pattern | Meaning |
|---|---|
| Skip fully | No PostgreSQL row and no Elasticsearch document are written for this seen item. |
| Index metadata only | PostgreSQL row is written; Elasticsearch stores metadata with empty `contentLines`. |
| Index metadata and content | PostgreSQL row is written; Elasticsearch stores metadata and note body lines. |

Reasons are not extra patterns. For example, `dir`, `nonNote`, `pathOnly`, `contentExcluded`, and `tooManyLines` all select `index metadata only`.

Finer file type, such as image, PDF, or code, uses tags (`tagsId`), not another core boolean. See `doc/process-scan.md`, `doc/file_index_es.md`, and `doc/database.md`.
