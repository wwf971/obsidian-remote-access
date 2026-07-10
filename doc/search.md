# Search

## Asset Search

Asset search is for indexed file objects where `isDir = false` and `isBinary = true`.

The query text searches asset `name` and `path`. Asset body content is not searched, because binary asset files do not have `contentLines`.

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

1. Search note documents (`isBinary = false`) and aggregate nested `linksVault.objId`.
2. Treat the aggregated ids as candidate referenced assets.
3. Fetch asset documents (`isBinary = true`, `isDir = false`) whose `objId` is in those ids.
4. Apply normal asset `name` and `path` query text when query text is non-empty.
5. Return paginated asset rows with `referenceCount`.

This avoids checking each asset one by one. It also avoids adding a derived `isReferenced` flag that can become stale when notes are re-indexed.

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
