# Search

## Asset Search

Asset search is for indexed non-note file objects where `isDir = false` and `isNote = false`.

The query text searches asset `name` and `path`. Asset body content is not searched because non-note files use metadata-only indexing in the normal note index.

## Empty Query Rule

| Query text | Referenced only | Result |
|---|---|---|
| empty | false | rejected |
| empty | true | allowed |
| non-empty | false | allowed |
| non-empty | true | allowed |

Empty query without `referenced only` is rejected because it means listing all indexed assets. This can be too broad for a large vault.

Empty query with `referenced only` is allowed because the result has a clear semantic meaning: assets that at least one indexed note refers to.

## Referenced-Only Strategy

References live on note documents in Elasticsearch under `linksVault`. Asset rows do not store reverse reference state.

For referenced-only asset search:

1. Search note documents (`isNote = true`) and aggregate nested `linksVault.objId`.
2. Treat the aggregated ids as candidate referenced assets.
3. Fetch non-note file documents (`isNote = false`, `isDir = false`) whose `objId` is in those ids.
4. Apply normal asset `name` and `path` query text when query text is non-empty.
5. Return paginated asset rows with `referenceCount`.

This avoids checking each asset one by one. It also avoids adding a derived `isReferenced` flag that can become stale when notes are re-indexed.

## Backlink Lookup

Backlink lookup uses the same core idea as referenced-only search: reference edges live in note documents under `linksVault`.

Given a target object id:

1. Search note documents with `isNote = true`.
2. Use a nested query where `linksVault.objId` equals the target object id.
3. Return matching note rows and matching line occurrences from `inner_hits`.

This must remain an indexed lookup. Do not scan all note documents and inspect `_source.linksVault` in application code. If the nested query returns no result while forward links show a match, check Elasticsearch mapping first. Required fields are documented in `./file_index_es.md#mapping-invariants`.

## Pagination

Asset search accepts `offset` and `limit`.

The response includes:

| Field | Meaning |
|---|---|
| `items` | Current page rows |
| `offset` | Page start offset |
| `limit` | Requested page size |
| `totalValue` | Known or estimated total count |
| `isMore` | Whether another page is available |

The frontend keeps already loaded rows and requests the next page when the user chooses load more.
