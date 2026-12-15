# Asset

## Terms

- **Note file**: file with `isNote = true`. Body is indexed in Elasticsearch as `contentLines` during normal full indexing.
- **Asset file**: non-note file (`isDir = false`, `isNote = false`) stored in the vault, such as an image, PDF, Office file, or code script. Body is not indexed in the normal note index. Metadata and tags are stored like any other file object.
- **Vault link**: markdown note points to another file or folder inside the same vault (wiki link, embed, vault-relative markdown link).
- **External link**: markdown note points to a URL outside the vault.

Vault links and external links are stored on the note's Elasticsearch document only. They are not stored in PostgreSQL.

## How an asset file is identified

During scan/update, a remote file item is an asset file when it is not a dir and its suffix is not in `scan_note.file_suffixes`. The object row has `isDir = false`, `isNote = false`.

There is no separate SQL table for assets. An asset file is a normal `obj` row.

## How an image asset is identified

Use type tags, not a separate boolean.

- PostgreSQL: `obj_tag` defines tags; `obj_tag_map` links `objId` to `tagId`. Tag names are editable; ids are stable.
- Elasticsearch: `tagsId` array on the object document. Search filters use tag ids (`tagsIdInclude` / `tagsIdExclude`).

Example: How does the system represent an png image file with suffix `.png`? simply by giving the object reprenting this image file a tag with `tagKind = type` and tag name `Image`. In this way when seeing an object with a tag (actually it is `tagsId`), we know its an image asset.

Coarse fallback without tags: `isNote = false` and suffix in `.png`, `.jpg`, `.jpeg`, `.gif`, `.webp`, `.svg`.

Suffix-to-tag map: `doc/file_index_es.md` section **Type Detection**.

Tags can also be set via `POST /obj/upsert`.

## Links on a markdown note document

When a markdown note is indexed, the indexer parses the note body and writes two nested lists on that note's Elasticsearch document.

### `linksVault`

Each item is one **resolved** vault link — a target that exists in PostgreSQL at index time:

```json
{
  "linkText": "assets/photo.png",
  "objId": "k8m2p9x4a1bq",
  "lineNo": 12,
  "lineText": "![[assets/photo.png]]"
}
```

| Field | Meaning |
|---|---|
| `linkText` | raw target string from the note body |
| `objId` | target `objId` |
| `lineNo` | one-based note line number where this occurrence appears |
| `lineText` | full note line text for display |

Parsing covers Obsidian wiki links (`[[...]]`), embeds (`![[...]]`), and vault-relative markdown links. Relative targets resolve from the note's folder, then the backend looks up `objId` by vault path. **If lookup fails, the link is omitted from `linksVault`.** Broken or not-yet-scanned targets stay only in the note markdown body, not in this list.

Each link occurrence is stored. If one note refers to the same asset multiple times, `linksVault` has multiple items with the same `objId` and different occurrence lines.

`objId` is stable across asset rename/move. Fetch and back-reference search use `objId`. Load path for SMB download from the target object (`GET /obj/get`), not from the link entry.

### `linksExternal`

Each item is one external URL:

```json
{
  "linkText": "Example site",
  "url": "https://example.com/page"
}
```

Example note document fragment:

```json
{
  "objId": "q7r5n9a3k2cd",
  "isNote": true,
  "linksVault": [
    {
      "linkText": "assets/photo.png",
      "objId": "k8m2p9x4a1bq",
      "lineNo": 12,
      "lineText": "![[assets/photo.png]]"
    }
  ],
  "linksExternal": [
    {
      "linkText": "Example",
      "url": "https://example.com"
    }
  ]
}
```

Elasticsearch mapping uses `nested` for both lists so queries can match one link entry without cross-matching fields from other entries in the same note.

## Lookup: notes that refer to one asset

**Input:** asset `objId`.

**Process:**

1. Search Elasticsearch for note documents (`isNote = true`) where some `linksVault` entry has `objId` equal to that asset id.
2. Return matching note `objId`, `path`, `name`, and the matching link occurrence entries.

**Complexity:** one Elasticsearch search. The indexer already parsed each note once at write time, so read path does not re-parse note bodies. Cost at query time is driven by vault size and how many notes link to that asset, not by scanning SMB or SQL for every note.

This lookup depends on Elasticsearch mapping: `isNote` must be boolean, `linksVault` must be nested, and `linksVault.objId` must be keyword. The backend validates this in `ensure_index()`. If validation fails, recreate the Elasticsearch index instead of weakening the query or scanning note documents.

API shape used by the test panel:

| Endpoint | Purpose |
|---|---|
| `POST /asset/search` | Search indexed asset files only (`isNote = false`, `isDir = false`) by name/path |
| `POST /asset/reference/list` | List markdown notes and occurrence lines referring to one asset |

Example filter shape:

```json
{
  "bool": {
    "filter": [
      { "term": { "vaultId": "a8k3n5p9r2" } },
      { "term": { "isNote": true } },
      {
        "nested": {
          "path": "linksVault",
          "query": { "term": { "linksVault.objId": "k8m2p9x4a1bq" } }
        }
      }
    ]
  }
}
```

If the asset was renamed or moved, `linksVault.objId` on already-indexed notes is unchanged until those notes are re-indexed. Back-reference search by `objId` still finds them. See **When the note changes** for removed links.

## Lookup: asset files referred to in one markdown note

**Input:** note `objId`.

**Process:**

1. Read the note's Elasticsearch document (or `GET /obj/get` which includes indexed fields).
2. Take each `linksVault` entry's `objId`.
3. Load those objects (PostgreSQL or Elasticsearch batch by `objId`).
4. Keep rows where `isNote = false` and `isDir = false` (asset files). Entries pointing to notes or dirs are vault links but not assets.

**Complexity:** one document read plus one batch load for `k` linked `objId` values, where `k` is the number of resolved vault links on that note.

## When the asset changes (move, rename, delete)

Back-references live on note documents only. There is no reverse index on the asset row. Behavior depends on whether SQL/scan already picked up the asset change and whether the note document was re-indexed.

### Asset moved or renamed on disk

Scan or `POST /update/file` updates the asset's SQL tree fields (`name`, `parentObjId`). The asset `objId` does not change. The asset's own Elasticsearch document gets a new `path` after index work.

The note's `linksVault` is unchanged until that note is re-indexed. Existing entries still point at the same `objId`, so **fetch by `objId` keeps working** after asset move/rename.

**Fetch assets for a note after asset move:**

1. Read note `linksVault`.
2. For each `objId`, `GET /obj/get/<objId>`.
3. SMB path comes from the asset object, not from the link entry.

**Find notes for an asset after asset move:**

Nested search on `linksVault.objId` still finds notes indexed before the move.

**After asset move, if the note is re-indexed:** the parser resolves `linkText` again. If the note body still says `[[photo.png]]` but the file left that folder, lookup fails and the link is **omitted** from `linksVault` (not stored with empty `objId`). The embed still appears in the markdown body.

### Asset deleted on disk

Scan with missing-item check soft-deletes the asset row and removes its Elasticsearch document.

**Fetch assets for a note:** `GET /obj/get/<objId>` fails or returns tombstone. The link entry may still sit on the note document until the note is re-indexed.

**Find notes for a deleted asset:** notes indexed before deletion still list that `objId` until re-indexed.

| Situation | Fetch by `objId` |
|---|---|
| Asset ok, note not re-indexed after move | works |
| Asset deleted, note not re-indexed | fails / tombstone |
| Note re-indexed, link no longer resolves | link absent from `linksVault` |

## When the note changes (link removed)

Editing the note removes an embed from the body. Scan or `POST /update/file` on that note detects content change, re-indexes the note, and **rebuilds `linksVault` from the new body**. The removed asset is simply absent from the new list.

**Effect on the asset row:** none. The asset `obj` row stays. Nothing is deleted because the note stopped linking to it.

**Find notes for an asset after link removed:**

After the note is re-indexed, that note no longer appears in `linksVault.objId` search. Until re-index, the old note document still lists the asset — back-reference search over-counts.

**Fetch assets for a note after link removed:**

After re-index, the dropped asset is not in `linksVault`; it will not be returned. No orphan cleanup on the asset side is required.

There is no separate graph edge table. Link membership is whatever the latest note index wrote.

## What is not an asset

- Dirs (`isDir = true`) are not assets.
- Markdown notes are not assets even when they only embed an image; the note row stays a text object.
- External URLs in `linksExternal` are not vault assets.
