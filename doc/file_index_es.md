# Object Index Elasticsearch Design

## Core Idea

Each Elasticsearch document represents one SQL row in the `obj` table. The Elasticsearch document id should be the same random id as `objId` in PostgreSQL.

PostgreSQL is the source of truth for object metadata, tag names, and update state. Elasticsearch is a derived index for fast filtering and substring search.

The indexed objects include:

- dir
- note file
- non-note file

The basic type is stored as booleans:

- `isDir`
- `isNote`

`isNote` means "this file should have metadata and content indexed in the normal note index." It does not mean "text file" and it is not the inverse of "binary file".

More detailed types are represented by tag ids in `tagsId`. The ids are random strings. Their names live in PostgreSQL.

## Tag And Type Filtering

Use stable ids in Elasticsearch, not display names.

PostgreSQL tables should hold the editable tag names:

```sql
obj_tag (
  tagId text primary key,
  name text not null,
  tagKind text not null default '',
  createAt timestamptz not null default now(),
  createAtTimezone integer not null,
  updateAt timestamptz not null default now(),
  updateAtTimezone integer not null
)
```

The Elasticsearch document stores only ids:

```json
{
  "objId": "9x4m2p7qk1",
  "vaultId": "a8k3n5p9r2",
  "isDir": false,
  "isNote": true,
  "tagsId": ["m4k8x2p1", "q7r5n9a3"],
  "name": "note.md",
  "path": "/folder/note.md",
  "contentLines": [
    {
      "lineNo": 1,
      "lineStartChar": 0,
      "lineEndChar": 15,
      "text": "# markdown text"
    }
  ],
      "linksVault": [
        {
          "linkText": "photo.png",
          "objId": "h2d7z8c4p1ab",
          "lineNo": 8,
          "lineText": "![[photo.png]]"
        }
      ],
  "linksExternal": []
}
```

This means changing a tag name from `Markdown` to `MD Note` only updates PostgreSQL. Elasticsearch does not need reindexing because search filters use `tagId`.

For search, tag toggles should become `bool.filter` clauses, not post-processing in application code:

```json
{
  "query": {
    "bool": {
      "filter": [
        { "term": { "vaultId": "a8k3n5p9r2" } },
        { "terms": { "tagsId": ["m4k8x2p1", "h2d7z8c4"] } }
      ],
      "must": [
        {
          "bool": {
            "should": [
              { "match_phrase": { "name": "daily" } },
              { "match_phrase": { "path": "daily" } },
              {
                "nested": {
                  "path": "contentLines",
                  "query": {
                    "match_phrase": {
                      "contentLines.text": "daily"
                    }
                  }
                }
              }
            ],
            "minimum_should_match": 1
          }
        }
      ]
    }
  }
}
```

For independent tag toggles, use this frontend state model:

```json
{
  "tagStateById": {
    "m4k8x2p1": "include",
    "h2d7z8c4": "exclude",
    "q7r5n9a3": "ignore"
  }
}
```

Translate it to Elasticsearch:

- `include`: add `term` or `terms` in `bool.filter`
- `exclude`: add `term` in `bool.must_not`
- `ignore`: no Elasticsearch clause

## Character-Level Search Fields

Use fixed fields instead of a generic flattened JSON model because the searchable fields are known:

- `name`
- `path`
- `contentLines.text`

`contentLines` is empty or missing for dirs and non-note files.

Use a lowercase character analyzer and `match_phrase`. This follows the experiment in `/Users/timwang/project/2025/elasticsearch-index/src/char_index`, especially the case-insensitive analyzer and `fvh` highlighter with `term_vector: with_positions_offsets`.

Recommended index body:

```json
{
  "settings": {
    "number_of_shards": 1,
    "analysis": {
      "analyzer": {
        "charAnalyzerLowercase": {
          "type": "custom",
          "tokenizer": "charTokenizer",
          "filter": ["lowercase"]
        }
      },
      "tokenizer": {
        "charTokenizer": {
          "type": "pattern",
          "pattern": ""
        }
      }
    }
  },
  "mappings": {
    "dynamic": false,
    "properties": {
      "objId": { "type": "keyword" },
      "vaultId": { "type": "keyword" },
      "isDir": { "type": "boolean" },
      "isNote": { "type": "boolean" },
      "tagsId": { "type": "keyword" },
      "suffix": { "type": "keyword" },
      "isDeleted": { "type": "boolean" },
      "sizeBytes": { "type": "long" },
      "modifiedAt": { "type": "date" },
      "modifiedAtTimezone": { "type": "integer" },
      "indexVersion": { "type": "long" },
      "name": {
        "type": "text",
        "analyzer": "charAnalyzerLowercase",
        "term_vector": "with_positions_offsets",
        "fields": {
          "keyword": { "type": "keyword" }
        }
      },
      "path": {
        "type": "text",
        "analyzer": "charAnalyzerLowercase",
        "term_vector": "with_positions_offsets",
        "fields": {
          "keyword": { "type": "keyword" }
        }
      },
      "contentLines": {
        "type": "nested",
        "properties": {
          "lineNo": { "type": "integer" },
          "lineStartChar": { "type": "integer" },
          "lineEndChar": { "type": "integer" },
          "text": {
            "type": "text",
            "analyzer": "charAnalyzerLowercase",
            "term_vector": "with_positions_offsets"
          }
        }
      },
      "linksVault": {
        "type": "nested",
        "properties": {
          "linkText": { "type": "keyword" },
          "objId": { "type": "keyword" },
          "targetPath": { "type": "keyword" },
          "lineNo": { "type": "integer" }
        }
      },
      "linksExternal": {
        "type": "nested",
        "properties": {
          "linkText": { "type": "keyword" },
          "url": { "type": "keyword" }
        }
      }
    }
  }
}
```

For large vaults, set shard count from config instead of hardcoding `1`. The first local version can use one shard.

## Mapping Invariants

Some fields are not just storage fields. Query correctness depends on their Elasticsearch mapping:

| Field | Required mapping | Why it matters |
|---|---|---|
| `isNote` | `boolean` | Note-only filters use `term: { isNote: true }`. If this is not mapped as boolean, note search and backlink lookup can return empty results. |
| `linksVault` | `nested` | Each vault link occurrence must stay grouped with its own `objId`, `linkText`, and line fields. |
| `linksVault.objId` | `keyword` | Backlink lookup is an exact nested `term` query by target object id. |
| `linksVault.targetPath` | `keyword` | Forward-link display can keep the resolved vault path without affecting backlink matching. |

`ensure_index()` must validate these mappings. Do not silently ignore mapping update failures. If a live index cannot accept the required mapping, recreate the index and re-index the vault.

Backlink lookup should be one nested Elasticsearch query on `linksVault.objId` plus normal filters such as `vaultId` and `isNote`. Do not replace this with a scan over all note documents.

## Text Line Storage

Text content should be stored in Elasticsearch, not PostgreSQL. PostgreSQL keeps metadata such as `name`, `path`, `sizeBytes`, `modifiedAt`, `contentHash`, `objVersion`, and index state.

For note files, split text into `contentLines` before indexing. Search then returns matching lines instead of only saying that the object matched.

There are exactly three indexing result patterns:

| Pattern | Elasticsearch document |
|---|---|
| Skip fully | No document is written for this scan item. |
| Index metadata only | Document has searchable metadata (`name`, `path`, `suffix`, `tagsId`, etc.) and empty `contentLines`. |
| Index metadata and content | Document has searchable metadata and `contentLines` with text body lines. |

Dirs, non-note files, path-only mode, content-excluded note files, and note files with too many lines are reasons for `index metadata only`. They are not separate indexing behaviors.

Elasticsearch has an index-level nested document limit. `contentLines`, `linksVault`, and `linksExternal` are nested fields. To avoid creating a document that exceeds the nested limit, note files with more than 9000 text lines are indexed as metadata only. This keeps `name` and `path` searchable and avoids failing the scan task.

Line splitting must recognize common line break forms:

- `\r\n`
- `\n`
- `\r`

Split with `\r\n|\n|\r` in that order. Do not trim empty lines. Do not drop empty lines. This keeps line numbers stable and makes index calculation easier to check.

Example:

```text
a\n\nb\r\nc\r
```

becomes:

```json
[
  { "lineNo": 1, "lineStartChar": 0, "lineEndChar": 1, "text": "a" },
  { "lineNo": 2, "lineStartChar": 2, "lineEndChar": 2, "text": "" },
  { "lineNo": 3, "lineStartChar": 3, "lineEndChar": 4, "text": "b" },
  { "lineNo": 4, "lineStartChar": 6, "lineEndChar": 7, "text": "c" },
  { "lineNo": 5, "lineStartChar": 8, "lineEndChar": 8, "text": "" }
]
```

`lineStartChar` and `lineEndChar` are offsets in the original text. `lineEndChar` is exclusive and does not include the line break.

## Search Query Shape

Use `match_phrase` against char-analyzed fields. This searches exact character sequences, including spaces and punctuation.

```json
{
  "query": {
    "bool": {
      "filter": [
        { "term": { "vaultId": "a8k3n5p9r2" } },
        { "term": { "isDeleted": false } },
        { "terms": { "tagsId": ["m4k8x2p1"] } }
      ],
      "must": [
        {
          "bool": {
            "should": [
              { "match_phrase": { "name": "abc" } },
              { "match_phrase": { "path": "abc" } },
              {
                "nested": {
                  "path": "contentLines",
                  "query": {
                    "match_phrase": {
                      "contentLines.text": "abc"
                    }
                  },
                  "inner_hits": {
                    "_source": [
                      "contentLines.lineNo",
                      "contentLines.lineStartChar",
                      "contentLines.lineEndChar",
                      "contentLines.text"
                    ],
                    "size": 20,
                    "highlight": {
                      "pre_tags": ["[[HIGHLIGHT_START]]"],
                      "post_tags": ["[[HIGHLIGHT_END]]"],
                      "fields": {
                        "contentLines.text": {
                          "type": "fvh",
                          "number_of_fragments": 0
                        }
                      }
                    }
                  }
                }
              }
            ],
            "minimum_should_match": 1
          }
        }
      ]
    }
  },
  "highlight": {
    "pre_tags": ["[[HIGHLIGHT_START]]"],
    "post_tags": ["[[HIGHLIGHT_END]]"],
    "fields": {
      "name": {
        "type": "fvh",
        "number_of_fragments": 0
      },
      "path": {
        "type": "fvh",
        "number_of_fragments": 0
      }
    }
  }
}
```

Use `fvh` because the character analyzer creates one token per character. The fast vector highlighter can highlight the whole phrase when `term_vector: with_positions_offsets` is enabled.

For content matches, use the nested `inner_hits` from `contentLines`. The result should include `objId`, `name`, `path`, `lineNo`, `lineStartChar`, `lineEndChar`, original line text, and highlight text.

## SQL Row To ES Document Mapping

PostgreSQL `obj` row (no path columns):

```sql
obj (
  objId text primary key,
  vaultId text not null,
  parentObjId text not null default '',
  name text not null,
  isDir boolean not null default false,
  isNote boolean not null default false,
  ...
)
```

Elasticsearch document adds computed vault-relative `path` (see stipulations in `doc/file-access-smb-obsidian.md`: leading `/`, directories end with `/`, files do not, `/` separator only). Path is computed from the `parentObjId` chain at index time via `path_service.compute_vault_path_from_obj_id`.

The SQL table should not store text body or path. `contentHash` is enough for change detection. Text body is read from SMB and written to Elasticsearch when indexing.

`objVersion` changes whenever the SQL source row changes. `indexVersion` is the latest object version confirmed in Elasticsearch. Rows needing index work are easy to query:

```sql
select *
from obj
where indexStatus <> 0
   or indexVersion < objVersion
order by updateAt asc
limit 100;
```

## Type Detection

Type detection should be deterministic and stored in SQL before indexing.

Rules:

- Dirs use `isDir = true` and `isNote = false`.
- Note files use `isDir = false` and `isNote = true`.
- Non-note files use `isDir = false` and `isNote = false`.
- Detailed type is stored in `tagsId`.
- Suffix maps to a type tag id.
- Unknown suffixes are non-note files unless the note suffix whitelist says otherwise.

Suggested suffix map:

```json
{
  ".md": "tag id for Markdown",
  ".markdown": "tag id for Markdown",
  ".txt": "tag id for Text",
  ".html": "tag id for HTML",
  ".css": "tag id for Code",
  ".js": "tag id for Code",
  ".ts": "tag id for Code",
  ".tsx": "tag id for Code",
  ".jsx": "tag id for Code",
  ".json": "tag id for Code",
  ".py": "tag id for Code",
  ".java": "tag id for Code",
  ".png": "tag id for Image",
  ".jpg": "tag id for Image",
  ".jpeg": "tag id for Image",
  ".gif": "tag id for Image",
  ".webp": "tag id for Image",
  ".svg": "tag id for Image",
  ".pdf": "tag id for PDF"
}
```
