
# Obsidian Access SMB

This service is a backend for accessing Obsidian access points on an SMB disk through a browser app.

# Architecture

Current implemented backend scope:

- Flask service with config-selected auth.
- PostgreSQL schema for vaults, objects, tags, object-tag mapping, and index messages.
- Config loading from `config/config.yaml` and local override `config/config.0.yaml`.
- Elasticsearch object index with char-level search for `name`, `path`, and text lines.
- Queue-style SQL table `obj_index_message` using `claimVersion` for multi-worker indexing.
- Event push: PostgreSQL notify, WebSocket relay, and task rows for long scan/update jobs. See `doc/task_and_event.md`.
- Local update APIs: one file, one folder (recursive or not), and full vault scan as recursive dir update at `pathRoot`.

PostgreSQL is the source of truth for object metadata and index state. Text body is not stored in PostgreSQL. Text body is read during indexing and stored in Elasticsearch as `contentLines`.

An Obsidian access point is modeled in the backend as a vault: a folder under an `smb/external` file access point in `file-access-smb`. The vault row or config item stores `fileAccessSmbEndpointId`, `fileAccessPointId`, and `pathRoot`.

Folder update uses `file-access-smb` endpoints to list folders and download text files. `POST /update/file`, `POST /update/dir`, and `POST /scan/vault/run` share the same core logic in `backend/scan_service.py` (`_sync_dir`, `_process_remote_item`). Scan file filtering is configured in `config/config.yaml` under `scan_exclude.all`, `scan_exclude.content`, and optional `scan_include` (whitelist). Local service endpoints are configured in `config/config.0.yaml`.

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

`auth.type: "@wwf971/auth-jwt"` uses auth-jwt for login and token verification. The frontend still calls this service's `/login` and `/login/token`; the backend adapts those calls to auth-jwt. Existing `R` and `W` permission checks remain in this service. For now, externally verified users receive `default_permission`.

When this service calls `file-access-smb`, it uses the current user's auth-jwt token to request a temporary token from auth-jwt, then sends that temporary token to `file-access-smb`. This follows the refresh-token to access-token model while keeping `file-access-smb` independent when its own `auth.type` is `internal`.

# Design Choices

### Path is stored in index, not SQL database

PostgreSQL `obj` row stores: `objId`, `vaultId`, `parentObjId`, `name`, type flags (`isDir`, `isBinary`), file metadata, and index state. It does **not** store path.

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

Path strings (vault-relative, stored in Elasticsearch):

- Always begin with `/`.
- Directory path always ends with `/` (example: `/notes/`).
- File path never ends with `/` (example: `/notes/daily.md`).
- Always use `/` as separator. Never `\` or `//`.

SMB paths used with `file-access-smb` are derived from `vault.pathRoot` plus vault-relative path (SMB layer may normalize trailing slash differently; conversion is in `path_service.py`).

See `doc/file_index_es.md` and `doc/index_db_consistency.md`.


## How is item type represented?

Two layers: coarse flags on every object, and optional type tags for finer classification.

See also `doc/asset.md`, `doc/database.md`, and `doc/file_index_es.md`.

### How do we know if an item is dir or file?

Use `isDir` on the `obj` row (PostgreSQL) and on the Elasticsearch document.

| isDir | Meaning |
|---|---|
| true | folder |
| false | file |

Folders always have `isBinary = false`. There is no `suffix` on folders.

### How do we know if a file item is a markdown note or an asset file?

Use `isBinary`:

| isDir | isBinary | Meaning |
|---|---|---|
| false | false | text file (markdown note when suffix is `.md` or `.markdown`) |
| false | true | asset file (binary) |

Scan sets `isBinary = false` when suffix is in `.md`, `.markdown`, `.txt`. All other file suffixes are asset files.

Markdown vs plain text: both are `isBinary = false`. Distinguish by `suffix` or by type tag (example: tag name `Markdown` for `.md`).

Some tracked files can be content-excluded by scan config. They use the `index metadata only` pattern: PostgreSQL stores the object row, Elasticsearch stores searchable metadata such as `name` and `path`, and `contentLines` stays empty. See `doc/process-scan.md`.

### How do we know if an asset file is an image file?

Use type tags, not a separate boolean.

- PostgreSQL: `obj_tag` defines tags; `obj_tag_map` links `objId` to `tagId`. Tag names are editable; ids are stable.
- Elasticsearch: `tagsId` array on the object document. Search filters use tag ids (`tagsIdInclude` / `tagsIdExclude`).

Example: suffix `.png` maps to a tag with `tagKind = type` and name `Image`. An object with that tag id in `tagsId` is an image asset.

Coarse fallback without tags: `isBinary = true` and `suffix` in `.png`, `.jpg`, `.jpeg`, `.gif`, `.webp`, `.svg`.

Suggested suffix-to-tag map: `doc/file_index_es.md` section **Type Detection**.

**Note:** scan currently sets `tagsId = []` on upsert. Tag assignment from suffix is designed but not yet applied in `scan_service.py`. Tags can be set manually via `POST /obj/upsert` until scan assigns them.
