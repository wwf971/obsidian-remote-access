# Scan Process

Scan is the process that reads the real SMB folder tree and updates this service's object records and search index.

The source of truth for files and folders is file system subtree exposed by file access point of file-access-smb service. PostgreSQL stores the object tree and object metadata. Elasticsearch stores searchable `name`, `path`, and text lines. The scan process connects these three parts.

## Shared Model

The scan APIs use the same backend logic in `backend/scan_service.py`.

Important paths:

- `POST /update/file` scans one file.
- `POST /update/dir` scans one folder.
- `POST /scan/vault/run` scans the whole Obsidian access point.
- The `/path-only` variants skip text reading and only update searchable names and paths.

The core flow is:

1. Convert the vault-relative path to an SMB path by using the Obsidian access point root.
2. List the related SMB folder through `file-access-smb`.
3. Compare SMB items with PostgreSQL objects by parent object id and name.
4. Create, update, or soft-delete PostgreSQL object rows.
5. Index the object into Elasticsearch when immediate indexing is enabled.

PostgreSQL does not store the full vault-relative path. The path is derived from the SQL tree and written to Elasticsearch when the object is indexed.

## Scan Filter

Scan uses two exclude modes.

`exclude all` means the SMB item is not tracked. It is not written to PostgreSQL and it is not indexed in Elasticsearch.

`exclude content` means the SMB item is tracked, but its file content is not read or indexed. The object row still exists in PostgreSQL. Elasticsearch still gets searchable `name` and `path`, with empty `contentLines`.

Default blacklist mode is used when `scan_include.file_suffixes` is empty. In this mode, `scan_exclude.all` decides what not to track, and `scan_exclude.content` decides what not to read.

```yaml
scan_exclude:
  all:
    folder_names:
      - .git
      - .obsidian
      - node_modules
    file_names: []
    file_suffixes: []
  content:
    file_names: []
    file_suffixes:
      - .html
      - .htm
      - .css
      - .js
```

So `.html` and `.htm` files are tracked by default. Their content is not indexed, but their name and path are searchable.

Whitelist mode is enabled when `scan_include.file_suffixes` is non-empty. In that mode, only listed suffixes are tracked. Excluded folder names still apply.

## Note And Non-Note Handling

Scan treats only `scan_note.file_suffixes` as note files. Default:

- `.md`
- `.markdown`

Note files get `isNote = true` and can have `contentLines` in Elasticsearch during full indexing.

Non-note files get `isNote = false`. This does not mean the file is physically binary. `.docx`, `.pdf`, `.png`, `.js`, `.py`, and `.txt` can all be non-note files. They still get searchable `name` and `path`, but they do not get text lines in the normal note index.

## Scan Item Result Patterns

For one seen item, scan uses exactly three result patterns:

| Pattern | Meaning |
|---|---|
| Skip fully | No PostgreSQL object metadata and no Elasticsearch document are written for this seen item. |
| Index metadata only | The object row is stored, and Elasticsearch stores metadata such as `name`, `path`, `suffix`, and `tagsId`. File body text is not read. `contentLines` is empty. |
| Index metadata and content | The object row is stored, Elasticsearch stores metadata, and text body lines are stored in `contentLines`. |

Reasons are separate from behavior. They explain why one behavior was chosen.

| Behavior | Reason examples |
|---|---|
| Skip fully | excluded by scan config, unchanged existing object |
| Index metadata only | dir, non-note file, path-only mode, content-excluded note file, note file with too many lines |
| Index metadata and content | note file in full mode and not content-excluded |

The task progress stores reason counts under the behavior outcome, for example `reasonIndexMetadataOnlyCounts.nonNote` and `reasonIndexMetadataOnlyCounts.contentExcluded`. It does not expose `non-note` or `content excluded` as top-level behaviors.

Large note files can exceed Elasticsearch nested document limits because every indexed text line is one nested `contentLines` item. When a file has more than 9000 text lines, scan uses `index metadata only` with reason `tooManyLines`. The file still gets searchable `name` and `path`, but body lines are not indexed.

## Single File Scan

Single file scan starts from a vault-relative file path, for example `/notes/a.md`.

The backend:

1. Resolves the parent folder from the SQL tree.
2. Lists the parent folder on SMB.
3. Finds the selected file by name.
4. Applies the track filter.
5. Builds the next object metadata from SMB.
6. Downloads text only when full mode needs it, the file is a note file, and content is not excluded.
7. Upserts the PostgreSQL row if metadata changed.
8. Writes the Elasticsearch document when `isIndexNow` is enabled.

If `isCheckMissingItems` is true and the file does not exist on SMB, the matching PostgreSQL row is soft-deleted and Elasticsearch is updated by the delete index flow.

## Folder Scan

Folder scan starts from a vault-relative folder path, for example `/notes/`.

For one selected folder, the backend first updates the folder object itself. This stores the folder `name` in PostgreSQL and writes searchable `name` and `path` to Elasticsearch. A folder has no file content, so its index document always has empty `contentLines`.

Then, for that folder's direct children, the backend:

1. Lists direct children on SMB.
2. Builds the set of tracked child names after applying the scan filter.
3. Deletes missing SQL children when `isCheckMissingItems` is true.
4. Processes each direct SMB child with the same item logic used by file scan.

If `isRecursive` is true, the backend descends into tracked child folders and repeats the same folder scan.

Excluded folders are not processed and are not descended into.

## Whole Vault Scan

Whole vault scan is a recursive folder scan that starts from the Obsidian access point root.

`POST /scan/vault/run` calls the same folder sync logic with:

- path set to the vault root.
- recursive scan enabled.
- missing-item deletion enabled when `mode` is `rebuild`.

Incremental mode updates items it sees. Rebuild mode also removes SQL objects that are no longer found in the tracked SMB tree.

## Path-Only Mode

Path-only scan uses the same traversal and filtering rules as full scan.

The difference is indexing:

- It does not download file text.
- It does not parse note links.
- It writes searchable `name` and `path` to Elasticsearch.
- It writes empty `contentLines`.

Path-only mode is useful when folder names or file names changed, or when the path index needs to be rebuilt without reading file content.

It does not override `exclude all`. If a file is excluded by `scan_exclude.all`, path-only scan still ignores it.

## Task Path Display

Task progress and task result paths are vault-relative paths. They are relative to the Obsidian vault root, not the full file access point path.

Example: if the file access point root is `/data/Note`, the task path should show `/2A-物理∣天文/`, not `/data/Note/2A-物理∣天文`.
