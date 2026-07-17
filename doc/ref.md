# Reference

Reference means one note points to another object in the same vault.

The parser reads markdown text during note indexing. It extracts Obsidian wiki links, embeds, and markdown links, then converts each link target into one vault-relative path. The backend looks up this exact path in the PostgreSQL object tree. If the target object exists, the note Elasticsearch document stores a `linksVault` item with the target `objId`.

Backlinks are not parsed again at read time. A backlink list is built by searching indexed note documents whose `linksVault.objId` equals the current note or asset `objId`.

## Link Resolve Rule

All internal links resolve from the mentioning note path.

Example: note `/folder/b.md` has these links:

```text
[[./a.md]]      -> /folder/a.md
[[a.md]]        -> /folder/a.md
[[/a/bc.md]]    -> /a/bc.md
[[./b/c.md]]    -> /folder/b/c.md
[[../b.md]]     -> /b.md
```

So `[[./a.md]]` in `/folder/b.md` only refers to `/folder/a.md`. If another `/other/a.md` exists, it is a different object and is not a backlink target for this link.

Relative path parts work like normal file paths:

- `.` means current folder.
- `..` means parent folder.
- A link starting with `/` starts from vault root.
- A link without leading `/` starts from the mentioning note folder.
- `#heading` and `^block` parts are removed before object lookup.

When the link target has no file suffix, the backend first checks the path as written, then also checks `.md`. This lets `[[note-a]]` resolve to `/same-folder/note-a.md` when that note exists.

External links are not stored in `linksVault`. They are stored separately as `linksExternal`.

## Data Flow

```text
index note file
  -> parse markdown text
  -> extract internal link target
  -> resolve target path from note folder
  -> lookup target path in PostgreSQL object tree
  -> store target objId in Elasticsearch linksVault
```

For backlinks:

```text
open note or asset reference panel
  -> read current object objId
  -> search Elasticsearch note docs
  -> filter linksVault.objId = current objId
  -> return referring notes and line numbers
```

The important invariant is: reference relation is stored by `objId`, not by file name. Two files with the same name in different folders are different targets.

## Stale Index Behavior

Reference results come from Elasticsearch. If a note was changed on SMB but not indexed again, its reference data may still show the old relation. Scan or update the note to rebuild `linksVault`.

If a target file is moved or renamed, its `objId` stays the same after scan/update. Old note documents that already store this `objId` can still find the target as a backlink. When the note itself is re-indexed, the link text is resolved again from the note folder; if the new path no longer exists, the link is not stored in `linksVault`.

## Code Location

- `backend/note_parse/md_parse.py`: entry point for markdown parsing.
- `backend/note_parse/link_internal.py`: internal link extraction, relative path resolving, and object lookup.
- `backend/note_parse/link_external.py`: external URL extraction.
- `backend/path_service.py`: vault path formatting and PostgreSQL tree path lookup.
- `backend/index_service.py`: calls note parsing during object indexing.
- `backend/es_service.py`: stores `linksVault`, searches forward links and backlinks.
