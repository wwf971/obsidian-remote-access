<!-- The data of obsidian-remote on AWS: the one table (its rows, keys and indexes, and how each thing a page does is answered), the bucket, a task and its result, the apis a page asks, moving a file, writing a note. Code: /protocol/remote_protocol.py. Parent: obsidian-remote.md. -->

# The data on AWS

One table, one bucket, one queue per agent. Their names: `{prefix}--data`, `{prefix}--content`, `{prefix}--agent-{agentId}` (`@aws_oa/doc/aws_oa.md#sub-project-namespace`).

## The table

Keys `pk` + `sk` (texts). Three kinds of partition: of a space (what its owner says), of an agent, of a vault (what the agent keeps updated).

| pk | sk | what | written by |
| --- | --- | --- | --- |
| `s#{serviceId}` | `space` | the space of an account | provider |
| `s#{serviceId}` | `agent#{agentId}` | an agent: name, secret, queue | provider |
| `s#{serviceId}` | `vault#{vaultId}` | a vault: name, mode, agent, access, setting (its hotkeys among them) | provider |
| `s#{serviceId}` | `link#{vaultId}#{linkId}` | a public link of a vault | provider |
| `lt#{sha256 of token}` | `token` | which link a token is | provider |
| `a#{agentId}` | `state` | what the agent last said of itself (its heartbeat) | agent |
| `a#{agentId}` | `task#{taskId}` | the result of a task, removed after an hour (`expireAt`) | agent |
| `v#{vaultId}` | `state` | the scan (stage, counts) and the counts of the vault | agent |
| `v#{vaultId}` | `f#{fileId}` | a file or a folder | agent |
| `v#{vaultId}` | `l#{srcFileId}#{seq}` | a link written in a note, in the order of the text | agent |

**A file has an id of its own** (`fileId`, random), and its path is an attribute: a link names its target by id, so a file moved by this service keeps its backlinks. The root folder has no row; what lies directly in it has `parentId` `""`.

Two indexes, each used by two kinds of row (projection `INCLUDE`: the few attributes a list shows):

| index | row | index pk | index sk | answers |
| --- | --- | --- | --- | --- |
| `gsi1` | file | `v#{vaultId}#p` | the key of its path | a file by its path; every path beginning with a text |
| `gsi1` | link with a target | `v#{vaultId}#b#{dstFileId}` | `{srcFileId}#{seq}` | the backlinks of a file |
| `gsi2` | file | `v#{vaultId}#c#{parentId}` | `0#{name key}` (folder), `1#{name key}` (file) | what a folder holds, folders first, by name |

The key of a path or a name is its NFC form in lowercase: a name is found whatever its case, and whichever way a Mac wrote its accents.

### How each thing is answered

| a page asks | read |
| --- | --- |
| what a folder holds | `gsi2`: `pk = v#{vault}#c#{folder}` (pages of 200) |
| a file by its path | `gsi1`: `pk = v#{vault}#p`, `sk = key(path)`, then the row itself |
| paths beginning with a text | `gsi1`: `pk = v#{vault}#p`, `begins_with(sk, key(text))` |
| the links of a note | the table: `pk = v#{vault}`, `begins_with(sk, l#{file}#)`; then the rows of their targets in one batch |
| the backlinks of a file | `gsi1`: `pk = v#{vault}#b#{file}`; then the rows of the notes they are written in, in one batch |
| a path by a part in its middle, a text inside notes | the agent (its whoosh index): never the table |

A link whose target is not found has `dst` `""` and is in no index. When a file appears that it names, the agent finds it at its next scan and writes the link again.

### Rows

```text
file    fileId, path, name, parentId, kind (dir | note | file), ext, size, mtimeMs
        a note more: hash (sha1 of its bytes as the agent last read them), linkCount, isKept (its text is in the bucket)
link    src, seq, dst ('' not found), raw (the target as written, with #heading), alias,
        linkKind (wiki | embed | md | mdImage), line (from 1), context (its line, up to 240 characters)
vault   vaultId, name, mode (aws | agent), agentId, access, setting, timeCreatedMs
          access   { kind: mount, path, mountName? } | { kind: smb, location, path }     never a password
          setting  { excludeNameList, noteSuffixList, isNoteKept, noteKeepSizeMax,
                     contentIndex: { isOn, charMax }, scanIntervalMin, hotkey: { commandId: [key, key] } }
vault state    agentId, timeMs, scan: { state (idle | walk | parse | push | index | failed), isFull,
               timeStartMs, timeEndMs, fileSeen, noteParsed, rowPushed, rowTotal, message,
                       stageMs: { walk, parse, push, index } (how long each stage took) },
               count: { file (every file that is no folder, notes included), note (the notes among them),
                        dir, link, linkUnresolved },
               index: { pathCount, contentCount, isContentOn, contentCharMax }, timeScanLastMs
agent   agentId, name, secret, queueUrl, timeCreatedMs
agent state    timeMs, version, label, host: { name, platform, python }, runMode,
               capability: { mount: { isSupported, why }, smb: { isSupported, why } },
               locationList: [{ name, host, share, user }],
               mountList: [{ name, location, path, isReadOnly, state (mounted | failed | unmounted), message }],
               vaultList: [{ vaultId, state, message }],
               cache: { entryCount, byteCount, setting: { ttlHour, sizeMaxMb, itemSizeMaxMb, cleanIntervalMin },
                        hitCount, missCount, timeCleanLastMs }      its asset cache (obsidian-remote-agent.md)
```

## The bucket

| key | what | kept |
| --- | --- | --- |
| `note/{vaultId}/{fileId}` | the text of a note (gzip), written at a scan while the vault keeps note texts (`isNoteKept`) | until the note or the vault is removed |
| `stage/{vaultId}/{fileId}-{mtimeMs}-{size}` | the bytes of a file a page asked for (a picture, a pdf), uploaded by the agent at every ask: a place of transfer, no cache (the agent keeps an asset cache of its own) | removed by the bucket after a day |
| `stage/{vaultId}/write/{writeId}` | the text of a note on its way to the agent that writes it (gzip), put by the provider ([Writing a note](#writing-a-note)) | removed by the provider as soon as the write is answered or given up; by the bucket after a day at the latest |

## A task and its result

```text
the provider                                        the agent
  task = { taskId, agentId, op, params, timeMs, sign }
  -> its queue                                        receives it (long polling), checks sign and agentId
                                                      does the op (remote_protocol: OP_*)
  reads the row a#{agentId} / task#{taskId}  ◄──────  writes its result { code, message, data }
  (every 150 ms, up to the wait of the call)
```

- An agent whose last heartbeat is older than 150 s is **away**: a call that waits is refused at once (`-4`, `data.reason: agentAway`); one that timed out answers `-4 agentTimeout`.
- **Connecting**: the agent asks the public api `agentConnect` (signed with its secret) and is answered where its queue, the table and the bucket are, the vaults bound to it, and a credential for an hour that reaches only those. It asks again before the hour ends, and when told its bindings changed.

## The apis of the template `obsidian-remote`

Every answer is `{ code, message, data }`; below, `->` is `data`. A page asks them through the backend service subsystem, as the one instance of its account.

```text
the space
  spaceGet()                                   -> { agentList: [Agent], vaultList: [Vault], timeMs }
agents
  agentCreate({ name })                        -> { agent, joinToken }
  agentSet({ agentId, name })                  -> { agent }
  agentJoinTokenGet({ agentId })               -> { joinToken }
  agentRemove({ agentId })                     -> {}         its queue too; refused while a vault is bound to it
  agentCall({ agentId, op, params })           -> what the agent answered     a password goes in secret of the call; op of OP_MANAGE_LIST:
      agentInfo, settingSet (its cache too), locationList, locationSet, locationRemove, mountList, mountAdd, mountRemove, dirList, cacheClear
vaults
  vaultCreate({ name, agentId, access, setting?, isScanStarted?, mode? })   -> { vault, isAgentTold, agentMessage }
  vaultSet({ vaultId, name?, setting? })       -> { vault, isAgentTold, agentMessage }   setting: a patch (its keys replaced)
  vaultBind({ vaultId, agentId, access })      -> { vault, isAgentTold, agentMessage }   bound to another agent, or reached another way
      isAgentTold false: the agent was away; the row is written all the same, and the agent takes it up when it connects
  vaultScan({ vaultId, isFull? })              -> {}                  started; how far it is: vaultGet
  vaultRemove({ vaultId })                     a job: its rows, its objects, its links
  vaultGet({ vaultId })                        -> { vault }           with state and isAgentOnline
reading (a link asks these too)
  dirList({ vaultId, parentId?, cursor?, limit? })          -> { fileList: [File], cursor }
  fileGet({ vaultId, fileId?, path? })                      -> { file }
  noteGet({ vaultId, fileId?, path? })                      -> { file, text?, textUrl?, linkList: [Link + dstFile?] }
  backlinkList({ vaultId, fileId, cursor?, limit? })        -> { linkList: [Link + srcFile], cursor }
  fileSearch({ vaultId, query, mode?, limit?, kind? })      -> { hitList: [Hit], source: agent | table, isMore, reason? }
      reason: why the table answered instead of the agent; kind (mode path): dir (folders alone) | file (every file, notes too)
  fileUrlGet({ vaultId, fileIdList, isRefreshed? })         -> { urlByFileId: { id: { url, expireMs, isCached } | { code, message } } }
      50 files at most (a page asks in parts); isRefreshed: read from the share, not the agent's cache (no link may)
  fileRefresh({ vaultId, fileId })                          -> { isChanged, file }
      read again by its agent now, by force: a note parsed again, the bytes of a file out of the agent's cache (no link may)
changing (a vault in editable mode: setting.isEditable; refused otherwise, -8 vaultReadOnly)
  fileMove({ vaultId, fileId, pathNew, isLinkUpdated?, isDryRun? })  -> dry run: { plan }; else { moveId, plan }
      the file moved or renamed by its agent, the links to it written anew (isLinkUpdated, true when absent):
      answered at once, the work goes on; how it goes: moveGet
  moveGet({ vaultId, moveId })                  -> { move }
  noteWrite({ vaultId, fileId, text, hashBase?, isForced? })   -> { file, linkList: [Link + dstFile?], isChanged }
      the note written whole by its agent, answered when it is written. hashBase: file.hash as the page read it;
      another note on the disk: -2 noteChanged, data.file (the note as it is now), unless isForced
  noteCreate({ vaultId, path, text? })          -> { file, folderNewList: [File] }
      ".md" added to a name that has no suffix of a note; the folders of the path made; -8 targetExists
  folderCreate({ vaultId, path })               -> { file, folderNewList: [File] }
public links of a vault
  linkList({ vaultId })  linkCreate({ vaultId, expire, note?, permissionList? })  linkSet({ vaultId, linkId, expire?, note?, permissionList? })
      a link carries key ({serviceId}.{token}): the shared page is opened at ?link={key}
  linkRevoke({ vaultId, linkId })  linkRemove({ vaultId, linkId })
answered to anybody (POST /public/api/call)
  linkCall({ token, api, params })             an api asked by a link, for the vault of the link: the reading apis
                                               (not isRefreshed, not fileRefresh); the changing apis also when
                                               the link gives edit and the vault is editable
  agentConnect({ agentId, timeMs, nonce, sign })

Agent  { agentId, name, timeCreatedMs, isOnline, timeSeenMs, state }
Vault  { vaultId, name, mode, agentId, access, setting, timeCreatedMs, state, isAgentOnline, isEditable }
         isEditable: whether this page may change it (the setting, and for a link: the link giving edit)
File   { fileId, path, name, parentId, kind, ext, size, mtimeMs, linkCount, isKept, hash }
         hash: of a note, where its row itself was read (noteGet, fileGet, what a change answers); '' in a
         list of a folder and in a hit of a search (an index does not carry it), and for what is no note
Link   { src, seq, dst, raw, alias, linkKind, line, context }
Hit    { file, markList: [[from, to]] (in its path), lineList?: [{ line, text, markList }] (mode content) }
Plan   { fileId, kind, pathOld, pathNew, folderNewList: [path], isLinkUpdated, linkList: [LinkChange], countByState }
Move   Plan + { moveId, state, message, timeStartMs, timeEndMs }
LinkChange  { src, srcPath, isOwn, line, raw, rawNew, linkKind, state, message }
```

`vaultGet` of a link answers the vault without its access and its agent, and `isEditable` as it holds for the link (the vault editable, and the link giving edit). A page reads the hotkeys of a vault in `vault.setting.hotkey` and writes them with `vaultSet`.

## Read only, or editable

A vault is **read only** unless its owner makes it **editable** (`setting.isEditable`, set in the portal Manage). Read only, nothing of it is changed from a page: every api that changes it is refused (`-8 vaultReadOnly`) and a page shows no control that would. Editable, its notes may be written, notes and folders made, and its files moved and renamed. The agent must also be able to write where the vault lies: a vault on a share the agent mounted read only answers `-8 accessReadOnly` (the share is mounted read and write from the portal Manage).

**A public link gives `read`, and `edit` where its owner says so.** A link without `edit` reads an editable vault as if it were read only; a link with `edit` changes nothing while the vault is read only.

## Moving a file

A file (a note or any other file) is moved or renamed by the agent of its vault: `fileMove`, then `moveGet` until it ends.

```text
fileMove { fileId, pathNew, isLinkUpdated, isDryRun }
  -> refused: the vault read only, the name (remote_protocol.path_new_why), a file there already
     (-8 targetExists), another move running in the vault (-4 moveRunning)
  -> the plan: every link to the file (from the backlinks), and, for a note, its own links;
     each looked at as Obsidian would find it once the file has moved:
       it still finds the file as written ("Note" when the name is kept)   unchanged
       it would not:  isLinkUpdated  -> pending (written anew)   else -> left (as written)
     the folders to make for the new path (folderNewList)
  -> isDryRun: the plan, nothing done (what a page shows before the person decides)
  -> else answered at once with { moveId, plan }; then, in the agent, the row move#{moveId} said at every step:
       waiting    a scan of the vault runs: it waits for its end
       moving     the folders made, the file renamed on the disk; its id, and so its backlinks, kept
       linking    note by note: read again from the disk, each pending link of it written anew
                  (processing, then done | failed), the note written whole (a temporary file renamed)
       pushing    the rows of the file and of the notes written, the index of the agent
       done | failed
```

- **A link is written anew in the style it was written**: a name alone stays a name (a path only where the name would find another file, as Obsidian's "shortest path"), a path from the root stays one, `./` `../` stay relative to the note, `/a/b` stays absolute; its `#heading`, `|alias`, `!` of an embed, `.md` written or not, and the `<…>` or `%20` of a markdown link are kept.
- **A name alone that still finds the file is not written** (`unchanged`): a move to another folder keeps the name, and Obsidian finds a note by its name anywhere.
- **What a link becomes is decided on the note as it is on the disk when it is written**, not as the last scan saw it: a note changed since is read and parsed again first. A note that is no UTF-8 text is not written (`failed`, said why).
- **A move ends `done` once the file is moved and the rows written**, even when some links could not be written: those say `failed` with why, and the message of the move counts them. It ends `failed` only when the file itself could not be moved, or what changed could not be written to AWS.
- **A name changed only in its case** (`note.md` to `Note.md`) rewrites no link: Obsidian finds a name whatever its case.
- A link written into a note since the last scan is found when the note is read again, and listed (`seq` -1).
- The row of a move ends a day after it was made (`expireAt`). It lists at most 1000 link changes; `countByState` counts every one.

## Writing a note

A note is written by the agent of its vault, on the disk at home. The page sends the whole text and waits until it is written.

```text
noteWrite { vaultId, fileId, text, hashBase?, isForced? }
  the provider
    -> refused: the vault read only (-8 vaultReadOnly); no such file (-3); a file that is no note (-1);
       a text longer than a page writes (-10, limit noteWriteSizeMax: 2 MB unless the config says
       otherwise); the agent away (-4 agentAway) or of a version that writes no notes (-4 agentOutdated)
    -> puts the text in the bucket (stage/{vaultId}/write/{writeId}) and asks the agent, naming the
       text by its key and its sha256; removes the text when the agent answered, or did not in time
  the agent                                                    (obsidian-remote-agent.md#writing-a-note)
    -> reads the note from the disk as it is now, and compares
         the text is what the disk holds already      -> isChanged false, nothing written
         hashBase is not the hash of the disk         -> -2 noteChanged, data.file: the note as it is now
                                                         (unless isForced)
    -> writes it, parses it again, writes its row, its links, its kept text, its index entry
  the provider
    -> { file, linkList, isChanged }: the file as the agent read it back (its new hash, size and
       change time), its links as noteGet answers them
```

| refusal | `data.reason` | what a page does |
| --- | --- | --- |
| `-2` | `noteChanged` | the note was changed elsewhere since the page read it. `data.file` is the note as it is now, and `noteGet` already answers its new text: the page shows both and lets the person choose (write over it with `isForced`, or take the other) |
| `-4` | `scanRunning` | a scan or a move holds the vault for more than a few seconds: save again when it has ended |
| `-4` | `agentAway`, `agentTimeout` | the agent did not answer. Nothing is written later either: the text is gone from the bucket. Save again when the agent is back |
| `-4` | `agentOutdated` | the agent runs a version from before notes were written (`data.version`, `data.versionNeeded`): its new version is installed on its machine |
| `-8` | `vaultReadOnly`, `accessReadOnly`, `linkReadOnly` | the vault, the share it lies on, or the link is read only |
| `-8` | `noteNotText` | the file on the disk is no UTF-8 text: it is never written from a page |
| `-8` | `targetExists` | `noteCreate`, `folderCreate`: something lies at that path already (`data.path`, and `data.file` where the vault knows it) |

- **`hashBase` is how two edits of one note do not overwrite each other.** The page keeps `file.hash` of the note it read (`noteGet`), sends it with its write, and takes the new hash from the answer for its next write. A page that sends no `hashBase` writes whatever the disk holds.
- **A write asked twice is harmless**: the second finds the text on the disk already and answers `isChanged: false`.
- **The text travels through the bucket**, never through the queue of the agent (a queue takes 256 KB, and JSON makes a text of Chinese or Japanese twice as long). So a note is written at any length up to the limit.
- **A note keeps its line endings and its byte order mark.** A page never sees either (`noteGet` answers the text without the mark), and the agent puts back what the file had.
- **`noteWrite` answers no text.** The page has it. What the vault keeps is settled before the answer: where note texts are kept in the bucket, the kept text is the new one; where they are not, `noteGet` asks the agent, which reads the disk.
- **`noteCreate`** makes the note and the folders of its path that are missing (`folderNewList`), and looks at every link of the vault again: a link that named the note before it was there finds it now. **`folderCreate`** makes a folder with those above it. Both refuse a path where something lies already, whatever its case.
- **An answer may carry `message`**: the note is written on the disk, and the table could not be reached. What the table holds follows at the next scan.

