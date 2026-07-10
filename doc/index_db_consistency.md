# SQL And Elasticsearch Consistency Design

This document explains design choices, and the strategy to maintain consistency between an object stored in sql database, and its index(full index or metadata-only index) in elasticsearch.

## Core Idea

PostgreSQL is the source of truth. Elasticsearch is a derived index.

Every object row has a monotonically increasing `objVersion`. Every successful Elasticsearch write records which `objVersion` it indexed. If a SQL row changes, the same SQL transaction updates the object row and requests index work through a durable table.

Use PostgreSQL as the first queue implementation. A separate message queue product is not needed for the first version because the most important correctness property is atomicity between SQL row changes and index work requests. PostgreSQL gives that directly.

## Why Use PostgreSQL As Queue

Use a PostgreSQL queue table because:

- Object metadata already lives in PostgreSQL.
- Row update and index work request can happen in one transaction.
- Pending work can be queried with normal SQL.
- Multiple backend instances can safely claim work using row locks.
- Crash recovery is simple because unfinished rows remain in the table.

A message queue product can be added later if index throughput becomes the limit. It should not replace the SQL status table; it should only wake workers faster. PostgreSQL should still keep the durable source of pending index state.

## Tables

### `obj`

```sql
obj (
  objId text primary key,
  vaultId text not null,
  parentObjId text not null default '',
  name text not null,
  isDir boolean not null default false,
  isNote boolean not null default false,
  suffix text not null default '',
  sizeBytes bigint not null default 0,
  modifiedAt timestamptz,
  modifiedAtTimezone integer,
  contentHash text not null default '',
  objVersion bigint not null default 0,
  indexVersion bigint not null default 0,
  indexStatus integer not null default -1,
  indexErrorText text not null default '',
  isDeleted boolean not null default false,
  createAt timestamptz not null default now(),
  createAtTimezone integer not null,
  updateAt timestamptz not null default now(),
  updateAtTimezone integer not null
)
```

Path is **not** stored in `obj`. The indexer computes vault-relative path from the `parentObjId` chain and writes it to Elasticsearch only.

`indexStatus` values:

- `0`: indexed
- `-1`: needs index
- `-2`: indexing
- `-3`: failed

The easy consistency check is:

```sql
select *
from obj
where indexStatus <> 0
   or indexVersion < objVersion
order by updateAt asc
limit 100;
```

### `obj_index_message`

This table is the queue.

```sql
obj_index_message (
  objId text primary key,
  vaultId text not null,
  messageOperationType text not null,
  messageVersion bigint not null,
  messageStatus integer not null default -1,
  attemptCount integer not null default 0,
  claimVersion bigint not null default 0,
  leaseOwnerId text not null default '',
  leaseExpireAt timestamptz,
  leaseExpireAtTimezone integer,
  errorText text not null default '',
  createAt timestamptz not null default now(),
  createAtTimezone integer not null,
  updateAt timestamptz not null default now(),
  updateAtTimezone integer not null
)
```

`messageOperationType` values:

- `upsert`
- `delete`

`messageStatus` values:

- `0`: done
- `-1`: pending
- `-2`: leased
- `-3`: failed retryable
- `-4`: failed permanent

Use one queue row per `objId`. New SQL changes coalesce into the same row by updating `messageVersion` to the newest `objVersion`.

## Change Transaction

Any create, update, or delete of an object must update `obj` and `obj_index_message` in one SQL transaction.

```text
changeObj()
  [SQL TRANSACTION]
    -> lock or upsert obj row
    -> objVersion = objVersion + 1
    -> write object metadata and isDeleted
    -> indexStatus = -1
    -> upsert obj_index_message
         messageOperationType = upsert or delete
         messageVersion = objVersion
         messageStatus = -1
         errorText = ''
  [COMMIT]
```

Do not call Elasticsearch inside this transaction. Elasticsearch work can be slow and can fail independently.

## Worker Claim

Multiple workers can run in multiple backend instances.

Workers claim rows with `FOR UPDATE SKIP LOCKED`. The claim step increments `claimVersion`; that token is the fencing token for later completion.

```sql
with candidate as (
  select objId
  from obj_index_message
  where messageStatus in (-1, -3)
     or (
       messageStatus = -2
       and leaseExpireAt < now()
     )
  order by updateAt asc
  limit 20
  for update skip locked
)
update obj_index_message message
set messageStatus = -2,
    attemptCount = attemptCount + 1,
    claimVersion = claimVersion + 1,
    leaseOwnerId = :workerId,
    leaseExpireAt = :leaseExpireAt,
    leaseExpireAtTimezone = :timezoneMinute,
    updateAt = now(),
    updateAtTimezone = :timezoneMinute
from candidate
where message.objId = candidate.objId
returning message.*;
```

Only the worker holding the returned `claimVersion` can mark that message done.

## Elasticsearch Version Guard

Use Elasticsearch external versioning with `objVersion`.

For upsert:

```text
es.index(
  index = objIndexName,
  id = objId,
  version = objVersion,
  version_type = external_gte
)
```

For delete:

```text
es.delete(
  index = objIndexName,
  id = objId,
  version = objVersion,
  version_type = external_gte
)
```

This prevents an older worker from overwriting a newer Elasticsearch document. If version `12` is already indexed, a late worker for version `11` gets a version conflict or becomes a no-op depending on the operation.

## Worker Flow

```text
indexWorker()
  -> claim messages with row lock
  -> for each message
      -> read obj row
      -> if obj.objVersion != message.messageVersion
           -> mark message pending for newest version
           -> continue
      -> if obj.isDeleted
           -> delete ES document using external version objVersion
         else
           -> compute vault-relative path from parentObjId chain
           -> read text content if isDir = false and isNote = true
           -> split text into contentLines without dropping empty lines
           -> build ES document including path
           -> upsert ES document using external version objVersion
      -> [SQL TRANSACTION]
           -> check obj_index_message.claimVersion still matches
           -> check obj_index_message.messageVersion still matches
           -> check obj.objVersion still matches
           -> set obj.indexVersion = objVersion
           -> set obj.indexStatus = 0
           -> set obj_index_message.messageStatus = 0
      -> [COMMIT]
```

The final SQL transaction confirms that the worker is still finishing the same version it indexed.

## Race Condition Example

```text
object version 10 changes
  -> messageVersion = 10
  -> workerA starts indexing version 10

object version 11 changes before workerA finishes
  -> messageVersion = 11
  -> workerB starts indexing version 11

workerB writes ES with external version 11
  -> succeeds
  -> marks SQL indexVersion = 11

workerA writes ES with external version 10
  -> rejected by ES version guard
  -> cannot mark SQL done because messageVersion is now 11
```

This handles reverse completion order without a long outer lock.

## Crash Recovery

If a worker crashes:

- The SQL transaction that changed the object has already committed.
- The queue row remains pending or leased.
- Another worker can claim the row after `leaseExpireAt`.
- If Elasticsearch was already written but SQL was not marked done, retrying the same version with `external_gte` is safe.

Rows needing attention can be found without scanning the SMB vault:

```sql
select *
from obj_index_message
where messageStatus in (-1, -3)
   or (
     messageStatus = -2
     and leaseExpireAt < now()
   )
order by updateAt asc
limit 100;
```

Rows whose SQL metadata says the index is stale:

```sql
select *
from obj
where indexStatus <> 0
   or indexVersion < objVersion
order by updateAt asc
limit 100;
```

## Delete Handling

Prefer soft delete in PostgreSQL first:

```text
deleteObj()
  [SQL TRANSACTION]
    -> set obj.isDeleted = true
    -> objVersion = objVersion + 1
    -> indexStatus = -1
    -> upsert obj_index_message
         messageOperationType = delete
         messageVersion = objVersion
         messageStatus = -1
  [COMMIT]
```

After Elasticsearch delete is confirmed, keep the SQL row as a tombstone for a retention period. This prevents an old update worker from recreating a deleted document. Cleanup can remove old tombstones after enough time has passed.

## Active Folder Rename Or Move

When this service renames or moves a folder on SMB, SQL updates tree fields only (`name`, `parentObjId` on the moved folder). Descendant rows keep the same `parentObjId` links unless explicitly moved. Each affected `obj` row gets `objVersion` bump and one `obj_index_message`.

There is no path column in SQL to rewrite. Elasticsearch paths are recomputed when index workers run (or immediately on read via `path_service.resolve_vault_path`):

```text
activeFolderRenameOrMove()
  [SMB] rename or move folder on disk
  [SQL TRANSACTION]
    -> update name and/or parentObjId on moved folder row
    -> for each descendant that needs SQL change, update row
    -> objVersion++ on each affected row
    -> upsert obj_index_message per objId
  [COMMIT]
  -> index workers compute path from tree and upsert ES
```

After a folder rename, descendant SQL rows are unchanged but their Elasticsearch `path` is stale until reindexed. A read that needs path compares ES path to `compute_vault_path_from_obj_id` and triggers sync index if different.

Folder rename can enqueue index work for all descendants (same queue pattern as before). Each worker upsert writes a freshly computed `path`. Document id stays `objId`.

`contentLines` only need re-read from SMB when file content changed.

## Rebuild And Incremental Scan

A full vault scan should update SQL rows first, not Elasticsearch directly.

```text
scanVault()
  -> updateDir(path = vault.pathRoot, isRecursive = true)
```

Local update uses the same core path:

```text
updateFile(path)
  -> list SMB parent folder
  -> compare one child with SQL row
  -> upsert or delete one row
  -> enqueue index message

updateDir(path, isRecursive)
  -> list SMB direct children
  -> compare with SQL rows by parentObjId and name
  -> upsert changed rows
  -> delete missing direct children when isCheckMissingItems
  -> if isRecursive, repeat for child folders
```

The index worker then processes the queue. This keeps rebuild and normal updates on the same consistency path.

A full Elasticsearch rebuild can create a new index name and alias-swap after completion:

```text
rebuildIndex()
  -> create new ES index
  -> enqueue all non-deleted object rows for rebuild target
  -> workers index into new index
  -> compare indexed count with SQL expected count
  -> switch alias to new index
```

Alias-swap can be added after the first version. The first version can rebuild the current index if the vault is small enough.

## Recommended Service Boundary

Use these backend responsibilities:

- `obj_service`: writes SQL rows and creates index messages in the same transaction.
- `obj_index_message_service`: claims messages, renews leases, marks done or failed.
- `obj_index_worker`: reads messages and calls Elasticsearch.
- `obj_index_es_service`: creates mappings, upserts documents, deletes documents, searches.

Only `obj_service` should change `objVersion`. Only `obj_index_worker` should change `indexVersion`.

## Failure Policy

On retryable failure:

```text
worker failure
  -> set messageStatus = -3
  -> keep messageVersion unchanged
  -> save short errorText
  -> do not change obj.indexVersion
```

On permanent failure:

```text
permanent failure
  -> set messageStatus = -4
  -> set obj.indexStatus = -3
  -> keep obj.indexVersion below objVersion
```

A permanent failure remains easy to find through the stale-row query.
