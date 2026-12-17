<!-- The data of web-note on AWS: the one table (its rows, keys and indexes, how a write is made and how each read is answered), the bucket, the events, the index, and the apis a page asks. The contract between the provider (/backend_aws) and the page (/package). Parent: web-note.md. -->

# The data and the apis

One table and one bucket, named `{prefix}--data` and `{prefix}--content` (`@aws_oa/doc/aws_oa.md#sub-project-namespace`). The concepts used here (node, version, edge, bind, event) are explained in `web-note.md`.

## The table

Keys `pk` + `sk` (texts). **Each node has a partition of its own**, which holds its head, its versions, the edges it is the source of, and pointers to the events it took part in. That is the rule "the source holds the edge" as the table sees it: one query of a node's partition reads the node and everything it states.

| pk | sk | row |
| --- | --- | --- |
| `s#{serviceId}` | `space` | the space of an account |
| `s#{serviceId}` | `vault#{vaultId}` | a vault of the space: its id, name and state (what lists the vaults) |
| `s#{serviceId}` | `link#{vaultId}.{noteId}#{linkId}` | a public link of a note (`LinkBook`) |
| `lt#{sha256 of token}` | `token` | which link a token is (`LinkBook`) |
| `sys#vault` | `{vaultId}` | every vault of the deployment: what the daily job walks |
| `v#{vaultId}` | `clock` | the counters of the vault: `seq`, the number of its last event, and `rev`, the number of its last write |
| `v#{vaultId}` | `pending#{nodeId}#{kind}` | work a request left on a node ([A write](#a-write)) |
| `v#{vaultId}#ev` | `{seq}` | an event |
| `v#{vaultId}#n#{nodeId}` | `head` | a node as it is now: its newest version, where it lives, its state |
| `v#{vaultId}#n#{nodeId}` | `v#{version}` | a version of the node |
| `v#{vaultId}#n#{nodeId}` | `e#{relId}#{dstId}` | an edge this node is the source of |
| `v#{vaultId}#n#{nodeId}` | `x#{seqTo}#{relId}#{dstId}` | an edge of this node that ended |
| `v#{vaultId}#n#{nodeId}` | `h#{seq}` | this node took part in event `seq` |
| `r#{registryId}` | `registry` | a component registry |
| `r#{registryId}` | `pkg#{name}` | a package of it: its newest version |
| `r#{registryId}` | `pkg#{name}#v#{version}` | a version of a package: its manifest |

Numbers in keys are written with leading zeros so that they sort: `seq` 12 digits, `version` 8 digits, a moment in milliseconds 15 digits.

The id of the root node of a vault is the id of the vault. Ids are made as `@ai-skills/app-dev/references/id-format.md` says (ms_48, written in 0-9 a-z); the three built-in relationships have the fixed ids `CONTAIN`, `COLLECT` and `REFER`, which no made id can equal. They are the same in every vault and have no rows: a page is answered them as nodes all the same (`vaultGet`: `relList`).

### Indexes

Three indexes, each used by two kinds of row. Projection `INCLUDE` (`GSI_INCLUDE_LIST` of `note_protocol.py`): an edge whole, and of a head its id alone. A list of nodes by name or by time reads their heads again by id, so it is never older than the heads. DynamoDB takes at most 20 such attributes in one index and 100 over all the indexes of a table; a test checks both.

| index | row | index pk | index sk | answers |
| --- | --- | --- | --- | --- |
| `gsi1` | edge | `v#{vaultId}#in#{dstId}` | `{relId}#{srcId}` | the edges pointing at a node: its container, the topics collecting it, the notes showing an asset |
| `gsi2` | edge | `v#{vaultId}#out#{srcId}#{relId}` | `{rank}#{dstId}` | what a node holds by one relationship, in the order of the ranks |
| `gsi2` | head (live) | `v#{vaultId}#k#{kind}` | `{name key}#{nodeId}` | the nodes of a kind by name; names beginning with a text |
| `gsi3` | edge | `v#{vaultId}#out#{srcId}#{relId}` | `{timeMs}#{dstId}` | what a node holds by one relationship, in the order of time |
| `gsi3` | head (live) | `v#{vaultId}#k#{kind}` | `{timeChangedMs}#{nodeId}` | the nodes of a kind, the last changed first |

The name key of a node is its name in NFC form and lowercase. A head has its index keys only while its state is `live`, so what is in the trash is in no list.

### Rows

```text
clock    seq, rev, serviceId, timeMs
pending  nodeId, kind (upload | refer | assetTrash | assetRestore | moveUp | purge), timeMs
         upload: an asset announced whose bytes are not confirmed yet (noteId, name, mime, size, objectKey)
head     vaultId, nodeId, kind (vault | topic | note | asset | rel), role ('' | default | trash | assetTrash)
         name, nameKey, version (of HEAD), seq (the event of its last version), seqEdit (the event of its last
         change: its last version, or a save in place of it; absent on a node of before: seq)
         containerId ('' for the vault), state (live | trashed)
         meta     the metadata object: free JSON, 16 KB at most
         content  what the kind keeps beside name and meta:
                    vault   { says, setting: { trash: { retainDay }, index: { isOn }, compPickList: [Pick] } }
                    topic   { says, order: { by: rank | time, isDescending }, color }
                    note    { format: mdx, textKey, size, hash, brief }       brief: its first 200 characters
                    asset   { objectKey, mime, size, hash, width, height }
                    rel     { nameInverse, says, srcKindList, dstKindList, color, isBuiltin }
         trash    { timeMs, fromId, fromName }      only while trashed: when, and where it lived
         edgeCount   a relationship a person made: how many edges use it (one that is used is not removed)
         timeCreatedMs, timeChangedMs, zoneMin, actor
version  version, seq, timeMs, zoneMin, actor, name, meta, content, changeList: [name | meta | content]
         and, once saved in place: editCount, seqEdit, timeEditMs, actorEdit (of its last save in place). its
         name, meta and content are what it holds now
edge     src, srcKind, rel, dst, dstKind
         srcBind, relBind, dstBind     0: follows HEAD; a number: pinned to that version
         srcAt, relAt, dstAt           the versions the three had when it was stated
         data                          the JSON on the edge, 4 KB at most. read by the system: rank, timeMs
                                       an edge into the trash: timeMs (when), fromId, fromName, dataBefore
                                       (the JSON of the edge it replaced, so a thing restored stands where it stood),
                                       bindBefore ({ src, dst }: what that edge was pinned to, when it was: a note
                                       bound to a version of its topic is bound so again once restored there)
         seqFrom, timeFromMs, actor
ended    the edge as it was, and seqTo, timeToMs, actorEnd, reason
pointer  seq, type, role (node | src | rel | dst | from | to)
event    seq, type, timeMs, zoneMin, actor: { userId, clientInstanceId, linkId? }, reason?
         and by its type (below)
Pick     { registryId, name, version }      version: a number, or latest
```

A moment is kept as milliseconds with the minutes of its zone beside it (`timeMs`, `zoneMin`), as `@ai-skills/app-dev/references/time-format.md` asks; a page shows it with its zone.

### A write

Every write of a vault is one transaction of the table:

```text
read the clock of the vault (rev = r, seq = n), and the rows the change depends on
check the rules against them           (one container, no loop, the kinds a relationship joins, …)
one transaction:
    the clock:    rev = r + 1, seq = n + k     only if rev is still r
    k events:     n+1 … n+k             only if absent
    the rows:     heads, versions, edges, ended edges
    the pointers: h#{seq} in the partition of each node an event names
refused because the clock moved?  read again and try again (a few times, then -2 busy)
```

- A change is never half written, and an event never lacks its change.
- **Every row of a vault is written this way and no other.** So whatever a write read is still what the table holds when it is applied, and the rules need no condition of their own. A write reads the rows it decides on from the table (a consistent read), never from an index. Two things are removed beside it, because nothing names them any more: what is left of a node once the write that removed it for good is applied (its versions, its pointers), and the rows of a vault that is being removed.
- A transaction holds 100 rows at most. A change that needs more (a note removed with many assets, a text that names many nodes, a topic whose things are moved out, a node removed for good) is cut into several writes, each with its own events. From the first one on, a row of the vault (`pending#{nodeId}#{kind}`) says that work is left on that node, and the last one takes it away. The request does the rest itself; what it could not finish in its time, the daily job does.
- A thing put at the end of what a node holds is given the rank after the last one, read from the index of ranks. That index follows the table a moment later, so two things made at the very same moment may get one rank; they then stand in the order of their ids, and a rank between two neighbours is always there for a thing dragged between them.
- The text of a note and the bytes of an asset are put in the bucket **before** the transaction, under the number of the version to be made. A transaction that fails leaves an object no row names; the next save writes over it.

### How each read is answered

| asked | read |
| --- | --- |
| a node | its `head` |
| a note with its text | its `head`, then the object `textKey` of the bucket |
| what a topic holds, in order | `gsi2` (order `rank`) or `gsi3` (order `time`) at `v#{vault}#out#{topic}#CONTAIN`, then the heads of the targets in batches. `COLLECT` the same way, shown after or among them |
| where a node lives and who collects it | `gsi1` at `v#{vault}#in#{node}`, then the heads of the sources |
| everything a node states | its partition, `sk` beginning with `e#` |
| the tree of topics | from the vault down, `gsi2` at each topic, topics only (an edge says the kind of its target), as deep as asked; the topic Trash is left out |
| a graph around a node | edges out (its partition) and in (`gsi1`), then the same for each neighbour, up to a number of nodes |
| the versions of a node | its partition, `sk` beginning with `v#` |
| the history of a node | its partition, `sk` beginning with `h#`, newest first, then those events in one batch |
| the events of a vault after a number | `v#{vault}#ev`, `sk` greater than it |
| a node as it was at event `S` | its versions, newest first, the first with `seq ≤ S`; its edges: those of `e#` with `seqFrom ≤ S`, and those of `x#` with `seqTo > S` and `seqFrom ≤ S`; each end bound to HEAD read the same way |
| a name by a part of it | the index service; while none answers, `gsi2` at `v#{vault}#k#{kind}` by the beginning of the name |
| the notes changed lately | `gsi3` at `v#{vault}#k#note`, backwards |
| what is in the trash | `gsi3` at `v#{vault}#out#{trash topic}#CONTAIN` and `…#out#{asset trash note}#CONTAIN`: the `timeMs` of an edge into the trash is the moment it was put there. A page reads it backwards (the last removed first), the daily job forwards, up to the moment the retention ends at |
| the work requests left | `v#{vault}`, `sk` beginning with `pending#` |

## The bucket

| key | what | kept |
| --- | --- | --- |
| `note/{vaultId}/{noteId}/{version}` | the text of one version of a note (UTF-8, gzip) | until the note is removed for good |
| `note/{vaultId}/{noteId}/{version}-{hash}` | the text of a version saved in place (the first 16 hex digits of its sha256): written before the save, so the text it replaces stays whole until the save is written; that one is removed after (unless it is an older version's: a version made by a change of its name or metadata alone holds the text of the one before) | as the line above |
| `asset/{vaultId}/{assetId}/{version}` | the bytes of one version of an asset | until the asset is removed for good |
| `registry/{registryId}/{name}/{version}/{file}` | a file of a component package | until that version is removed |

Private. A page reads and writes it through signed addresses the provider makes: an asset is uploaded by the page straight to the bucket (`assetCreate` answers where, and the address takes only a body of the size and the type announced), then confirmed (`assetCommit`). An upload announced and never confirmed is forgotten by the daily job after a day.

## Events

| type | says | names |
| --- | --- | --- |
| `vaultCreate` | the vault was made, with the things every vault has | `node` (the vault) |
| `nodeCreate` | a node was made in its container | `node`, `container`, `name` |
| `nodeVersion` | a node got a new version | `node` (at its new version), `changeList` |
| `nodeEdit` | a note was saved in place: the version it is at changed | `node` (at that version), `changeList` |
| `edgePut` | an edge was stated | `src`, `rel`, `dst`, `bind`, `data` |
| `edgeSet` | the JSON or the binds of an edge changed | `src`, `rel`, `dst`, `before`, `after` |
| `edgeEnd` | an edge ended | `src`, `rel`, `dst` |
| `edgeMove` | a node went to another container: one CONTAIN ended, one stated | `rel`, `dst`, `from`, `to`, `data` |
| `nodePurge` | a node was removed for good | `node`, `name` |

A node is named in an event with its kind, the version it had at that moment and the name it had then: `{ id, kind, version, name }`. So an event about an edge is the triple the request asks for, `(topic@v_k, relationship@v_l, target@v_m)`, logged once, and the log reads without looking anything up (the name of a node that is gone is still there).

`edgePut` says the binds as `{ src, rel, dst }`; `edgeSet` says `before` and `after`, each `{ data, bind }`.

`reason` says why, where it is not plain: `trash`, `restore`, `collect`, `moveUp` (the things of a removed topic moved to its container), `text` (a REFER edge written from the text of a note), `purge` (an edge ended because its target was removed for good), `sweep` (removed for good by the daily job).

`actor` is `{ userId, clientInstanceId }`: the account, and the running page that sent the change (`@aws_oa/doc/aws_oa.md#implementation-preference`). A change made by a public link has no `userId` and says `linkId`; one made by the daily job says `system: sweep`.

## The index

One index a vault, at the index service the config names (`@aws_oa/_doc_page_index/index_contract.md`), called `vault-{vaultId}`. One document a topic or a note, its id the id of the node:

```text
schema   kind: char
         name (text)   kind (keyword)   containerId (keyword)   timeChangedMs (long)
         group text (text): text.says (the line about a topic) now; text.body is where the text of
         notes will go
written  after a write, not waited for: put with the event number as its version, so an older
         write never replaces a newer one
removed  when a node goes to the trash; put again when it comes back. the topic Trash and the
         note Asset trash are never in it
```

A write to the index that fails does not fail the change. `indexSync` puts every topic and note of a vault again, a page at a time. A vault may switch its index off (`setting.index.isOn`): its names are then found by their beginning, from the table, as they are while the index service does not answer; the answer of `nodeSearch` says which (`source`, `reason`).

The provider reaches the index service through the backend service subsystem, as an infra service the account holds an instance of (an index space). Whether that instance is made together with the space of the account is a choice of the config (`index.is_required`).

## The apis of the template `web-note`

Every answer is `{ code, message, data }`; below, `->` is `data`. A page asks them through the backend service subsystem, as the one instance of its account.

| code | means | `data.reason` |
| --- | --- | --- |
| -1 | a parameter is wrong | `sizeDiffers`, `hashDiffers` where bytes are not what was said |
| -2 | a conflict | `versionChanged` (with `data.node`: the node as it is now), `busy` (too many writes of the vault at once: ask again), `exists` |
| -3 | not found | `vaultRemoving` for a vault that is being removed |
| -4 | not ready | `notUploaded`, `removeUnfinished` (part is done: ask again to go on), `indexOff` |
| -8 | refused | `kind`, `loop`, `builtin`, `notLive`, `notTrashed`, `topicNotEmpty`, `relReserved`, `relUsed`, and those of a link (below) |
| -10 | a limit | `data.limit` names it |

```text
the space
  spaceGet()                                   -> { vaultList: [Vault], describe }
      describe: { limit, link: what LinkBook describes, index: { infra, isOn } }
vaults
  vaultCreate({ name, says? })                 -> { vault }      with Default, Trash and Asset trash
  vaultGet({ vaultId })                        -> { vault, relList: [Node], seq }
      relList: the three built-in relationships, then those made, by name
  vaultSet({ vaultId, versionBase?, name?, says?, setting? })   -> { vault }     a new version of the vault
      setting: a patch: each key given (trash, index, compPickList) replaces what it names
  vaultRemove({ vaultId })                     a job -> { vaultId, rowRemovedCount }: its rows, its objects, its links, its index
reading
  nodeGet({ vaultId, nodeId, version?, isTextIncluded? })   -> { node, text?, textUrl? }
      text: of a note, when asked; a long one as an address instead (answered gzip: a browser reads the text)
  nodeListGet({ vaultId, nodeIdList })         -> { nodeList }        100 at most; those that are there
  childList({ vaultId, nodeId, relId?, order?, cursor?, limit? })     -> { itemList: [{ edge, node }], cursor, order }
      relId: CONTAIN when absent. order: { by: rank | time, isDescending } (or rank | time); of the topic when absent.
      what is in the trash is left out, except where the node asked is the trash itself
  edgeList({ vaultId, nodeId, direction? })    -> { outList: [{ edge, node }], inList: [{ edge, node }] }
      direction: out | in | both (when absent); node: the other end (null when it is gone)
  pathGet({ vaultId, nodeId })                 -> { nodeList }        from the vault down to it
  treeGet({ vaultId, nodeId?, depth? })        -> { node, childList: [Tree] }   topics only, without the topic Trash
      depth: 2 when absent. a topic at that depth has childList null: what it holds was not read
  graphGet({ vaultId, centerId?, depth?, relIdList?, kindList?, limit? })  -> { nodeList, edgeList, isMore }
      centerId: the vault when absent; kindList: vault and topic when absent; the trash is left out
  nodeSearch({ vaultId, query, kindList?, limit? })   -> { hitList: [{ node, markList: [[from, to]] }], source: index | table, reason?, message? }
      source table: by the beginning of names, with why (reason: indexOff | indexAway)
  recentList({ vaultId, kind?, limit? })       -> { nodeList }        kind: note when absent
  versionList({ vaultId, nodeId, cursor?, limit? })   -> { versionList: [Version], cursor }   the newest first
  eventList({ vaultId, nodeId?, seqAfter?, cursor?, limit? })   -> { eventList, cursor, seq }
      of the vault: after seqAfter, in their order (what a page asks to see what changed elsewhere); with none, the
      newest first. of one node (nodeId): the newest first. seq: the number of the last event of the vault
  asOfGet({ vaultId, nodeId, seq })            -> { node, outList: [{ edge, node }], seq }   as it was at that event
changing nodes
  topicCreate({ vaultId, containerId?, name, says?, order?, meta?, data? })   -> { node, edge }
      containerId: the vault when absent
  noteCreate({ vaultId, topicId?, name, text?, meta?, data? })               -> { node, edge, referList: [Edge] }
      topicId: Default when absent
  noteSave({ vaultId, noteId, versionBase, editBase?, isNewVersion?, text?, name?, meta?, assetTrashList? })
                                               -> { node, referList: [Edge], assetTrashedList: [Node] }
      saved in place by default: the version the note is at holds it, one event nodeEdit; isNewVersion:
      the next version (nodeVersion). -2 versionChanged (data.node: the note as it is now) when the note
      is no longer at versionBase, or (editBase given: the seqEdit the page read) was changed since.
      a save that changes nothing makes no event. assetTrashList: 8 assets of this note at most
  nodeSet({ vaultId, nodeId, versionBase?, name?, meta?, content? })   -> { node }    a new version for what differs
      content: a patch, of a topic ({ says, order, color }) or a relationship ({ nameInverse, says, srcKindList,
      dstKindList, color }). the text of a note is noteSave's, the vault is vaultSet's
  nodeMove({ vaultId, nodeId, containerId, data? })   -> { node, edge }      a topic, a note, or an asset (to another note)
  nodeRemove({ vaultId, nodeId, isChildMovedUp? })    -> { node, assetTrashedList }   to the trash
      a topic that holds something is refused (-8 topicNotEmpty, data.count) unless isChildMovedUp: its things then
      go to its container first. a relationship that an edge uses is refused (-8 relUsed)
  nodeRestore({ vaultId, nodeId, containerId? })      -> { node, edge }
      where it lay when that is still there, else Default (a note) or the vault (a topic); an asset only into the
      note it belonged to (else: assetCollect)
  nodePurge({ vaultId, nodeId })               -> {}                 from the trash, for good
  trashList({ vaultId, cursor?, limit? })      -> { itemList: [{ edge, node }], cursor, retainDay }   the last removed first
relationships and edges
  relCreate({ vaultId, name, nameInverse?, says?, srcKindList?, dstKindList?, color? })   -> { node }
      the kinds it joins: topic and note when absent (asset may be named too)
  edgePut({ vaultId, srcId, relId, dstId, data?, bind? })    -> { edge }     COLLECT, or a relationship that was made
  edgeSet({ vaultId, srcId, relId, dstId, data?, bind? })    -> { edge }     data: a patch (a key set to null is removed)
  edgeEnd({ vaultId, srcId, relId, dstId })                  -> {}
      CONTAIN and REFER are neither stated nor ended by hand (-8 relReserved): nodeMove, and the text of a note,
      write them. edgeSet changes a CONTAIN edge too (where a thing stands in its topic: rank, timeMs; a note
      bound to a version of its topic: bind.src), never a REFER edge.
      bind: { src?, rel?, dst? }, each 0 (follows HEAD) or a version of that node
assets
  assetCreate({ vaultId, noteId, name, mime, size })   -> { node, upload: { url, headerByName, expireMs } }
      node: as it will be, state pending. nothing of the vault changes until the upload is confirmed.
      the bytes are PUT to upload.url with the headers of headerByName
  assetCommit({ vaultId, assetId, hash?, width?, height? })   -> { node }    the bytes are there: the asset is made, live
      -4 notUploaded while they are not. hash: the sha256 of the bytes, in hex, kept as said
  assetUrlGet({ vaultId, assetIdList })        -> { urlById: { id: { url, expireMs, node } | { code, message } } }
  assetCollect({ vaultId, assetId, noteId })   -> { node, edge }     an asset in the trash: that note becomes the note it belongs to
components
  registryList()                               -> { registryList: [{ registryId, label, says, isWritable, packageCount }] }
  registryPackageList({ registryId })          -> { packageList: [Package + versionList] }
      both are of the account: asked without a vault
  vaultCompGet({ vaultId })                    -> { packageList: [{ pick, package, fileUrlByName, problem? }] }
      a pick whose package is gone or withdrawn: package null, problem { code, reason: packageGone, message }
the index
  indexSync({ vaultId, cursor? })              -> { count, cursor }   asked again with the cursor until it is ""
public links of a note
  linkList({ vaultId, noteId })                -> { linkList: [Link], describe }
  linkCreate({ vaultId, noteId, expire, note?, permissionList? })     -> { link }
      expire: "none", or { durationSec }. permissionList: read, edit (read is always given)
  linkSet({ vaultId, noteId, linkId, expire?, note?, permissionList? })   -> { link }
  linkRevoke({ vaultId, noteId, linkId })      -> { link }
  linkRemove({ vaultId, noteId, linkId })      -> {}
answered to anybody (POST /public/api/call)
  linkCall({ token, api, params })             an api asked by a link, for the note of the link

Vault    { vaultId, name, state, timeCreatedMs, builtin: { defaultTopicId, trashTopicId, assetTrashNoteId }, node: Node (kind vault) }
Node     { vaultId, nodeId, kind, role, name, version, seq, seqEdit, containerId, state, meta, content, trash?,
           timeCreatedMs, timeChangedMs, zoneMin, actor }
Edge     { src, srcKind, rel, dst, dstKind, srcBind, relBind, dstBind, srcAt, relAt, dstAt, data,
           seqFrom, timeFromMs, actor }       an ended one (asOfGet) more: seqTo, timeToMs, actorEnd, reason
Version  { version, seq, timeMs, zoneMin, actor, name, meta, content, changeList, editCount?, seqEdit?, timeEditMs?, actorEdit? }
Link     what LinkBook answers ({ linkId, token, permissionList, note, state, stateHistory, timeExpire, … }), and
         key ({serviceId}.{token}: what the address of the link carries), vaultId, noteId
Package  { registryId, name, version, state, label, says, formatVersion, hostApiVersion,
           compList: [{ name, label, says, layout, viewList, editModeList, propDefineList, slashName }],
           fileList: [{ name, role, size, hash }], timeMs }
```

### What a link may ask

A link is of one note. Its key is `{serviceId}.{token}`: the page of whoever holds it asks `linkCall` at the public door of the subsystem, for that instance. `linkCall` forces the vault and the note of the link into the parameters:

| a link asks | answered |
| --- | --- |
| `nodeGet` (that note, whatever is named), with `access: { permissionList, state, timeExpire, isEditable }` beside the node | always |
| `vaultCompGet`, `assetUrlGet` (assets the note contains or refers to; another one says so, alone), `nodeListGet` (the nodes the note refers to, and its topic: `{ nodeId, kind, name, state }` and nothing else of them) | always |
| `noteSave`, `assetCreate`, `assetCommit` (an upload of that note) | when the link gives `edit`, else `-8 linkReadOnly` |
| anything else | `-8 linkApiNotAllowed` |

A link that is not known, has ended or was revoked answers `-8` with `linkUnknown`, `linkExpired` or `linkRevoked`; a link whose note is in the trash, `linkUnavailable`. What a link changes says the link, not an account (`actor.linkId`).

### How a note names things in its text

A note names another node by its kind and id, wherever an address stands:

```text
[Maxwell's equations](note:w7q3k1x9d2a)      a link to a note
[Physics](topic:w7q3k0p4m8z)                 a link to a topic
![the curl of a field](asset:w7q3k2b6c5n)    a picture of the vault
<Video src="asset:w7q3k2f0h1j" />            an asset handed to a component
```

When a note is saved, the provider reads every `note:{id}`, `topic:{id}` and `asset:{id}` of its text that names a node of the vault and writes the REFER edges of the note to match (`data.count`: how often it is named). A name that leads nowhere is left as text and stated by no edge.
