## Database

PostgreSQL is the source of truth for vault config, object tree metadata, tags, and index queue state. Text file body and **path** are not stored in PostgreSQL. Path lives in Elasticsearch. Text body is read from SMB at index time and stored in Elasticsearch as `contentLines`.

Schema file: `database/init_db.sql`.

## ID format

Entity primary keys use random ids: 12 characters from `0-9` and lowercase `a-z`, with no prefix or suffix. Examples: `vaultId`, `objId`, `tagId`.

This follows `project/ai-skills/app-dev/references/id-format.md`. The backend generates ids with `create_random_id()` and validates client-supplied ids with `require_random_id()`.

## Major tables

### `vault`

One row per Obsidian vault. Includes `pathRoot`: SMB folder path where the vault root lives on disk.

### `obj`

One row per file or folder. Tree shape only — no path columns.

- `objId` text primary key
- `vaultId` not null
- `parentObjId` text not null default `''` (empty string = direct child of vault root)
- `name` leaf file or folder name
- `isDir`, `isNote`, `suffix`
- `sizeBytes`, `modifiedAt`, `contentHash`
- `objVersion`, `indexVersion`, `indexStatus`
- `isDeleted`, timestamps

Unique active sibling names: `unique index (vaultId, parentObjId, name) where isDeleted = false`.

Index for listing direct children: `idx_obj_vault_parent` on `(vaultId, parentObjId)`.

Example rows for vault `k8m2p9x4a1bq`:

| objId | parentObjId | name | isDir |
|---|---|---|---|
| m4k8x2p1q9ab | `` | `notes` | true |
| q7r5n9a3k2cd | `m4k8x2p1q9ab` | `daily.md` | false |

`isNote` marks files whose body belongs to the normal note index. Dirs and non-note files use metadata-only indexing.

**Direct children** of a folder: `where vaultId = ? and parentObjId = ?`.

**Path** for an item is not in this table. It is computed by walking `parentObjId` links and joining `name` values, then stored in Elasticsearch. See `backend/path_service.py`.

### `obj_tag`, `obj_tag_map`, `obj_index_message`, `task`

Same roles as before for tag/map/index queue. `task` holds user-visible long jobs (scan/update). See `doc/task_and_event.md`.

## Path resolution

| Need | Mechanism |
|---|---|
| Path for `objId` (API / SMB) | Read Elasticsearch; if missing or stale vs SQL tree, compute path, run index update, wait, read again |
| `objId` for vault path (API `obj/list` with `path`) | Walk SQL tree by name segments, then verify or refresh ES path |
| Direct children in SQL | `parentObjId` only |
| SMB read/write during scan | Build SMB path from vault `pathRoot` + traversal context |

Path format rules are in `doc/file-access-smb-obsidian.md` section **Stipulations**.

## Related docs

- `doc/file-access-smb-obsidian.md`
- `doc/index_db_consistency.md`
- `doc/file_index_es.md`
- `doc/api.md`
