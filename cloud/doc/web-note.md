<!-- The root document of web-note: what it is, its semantic model (vaults, topics, notes, assets, relationships, versions, events), and its parts. The table, the bucket and the apis: web-note-data.md. -->

# web-note

A note app that lives entirely in the cloud. Notes are MDX text. There are no folders: a note belongs to a **topic**, topics are related to each other, and everything that changes is recorded as an ordered list of **events**.

It is the second half of this repository. `local/` reads Obsidian vaults that lie on a disk at home; `cloud/` (this part) keeps its own vaults on AWS. The two do not depend on each other. Moving notes between them is planned and not built ([Not built yet](#not-built-yet)).

"web-note" is a working name. It is written in few places on purpose (the package name, the service template, the name prefix on AWS).

```text
 a browser, anywhere                    AWS
┌──────────────────────────┐   ┌────────────────────────────────────────────────────┐
│ the doc page             │   │ the backend service subsystem (of the deployment)  │
│  portal Notes: the app   │──►│        │ carries each call                         │
│  portal Shared: one note │   │        ▼                                           │
│   opened by a link       │   │ the provider (one function)                        │
└──────────────────────────┘   │   the table   every thing, its versions, the       │
                               │               relationships, the events            │
                               │   the bucket  note texts, assets, component        │
                               │               packages                             │
                               │   the index service (asked by name)  search by     │
                               │               any part of a name                   │
                               │   a daily schedule   empties the trash             │
                               └────────────────────────────────────────────────────┘
```

## The model in one page

```text
a space                      everything one account has here
  └─ a vault                 a set of notes with its own topics; an account has several
       ├─ topics             what notes are gathered under; they form a tree, and more
       ├─ notes              MDX text with a metadata object
       ├─ assets             pictures and other files a note brings
       └─ relationships      the named kinds of link between two things: CONTAIN, COLLECT, REFER,
                             and the ones the person makes
```

Four ideas hold it together:

1. **Everything is a node.** A vault, a topic, a note, an asset and a relationship are all nodes: each has an id that never changes, a name, a metadata object, and a list of versions.
2. **A link between two nodes is an edge**, written as a triple `(source, relationship, target)` with a small JSON object on it. The source holds the edge.
3. **A version belongs to one node only.** Giving a node a new version never rewrites an edge.
4. **Every change is one event with a number.** The numbers of a vault count up without gaps, so the events of a vault are in one exact order.

The rest of this section explains each.

### Nodes and their versions

| kind | what it is | what a version holds |
| --- | --- | --- |
| `vault` | the vault itself, the root of its tree | name, a description, the settings of the vault |
| `topic` | what things are gathered under | name, a description, how its items are ordered |
| `note` | one note | name, metadata, its text (in the bucket) |
| `asset` | a picture or another file | name, metadata, its bytes (in the bucket), type and size |
| `rel` | a relationship: a named kind of link | name, the name of its other direction, which kinds it may join |

A node starts at version 1. Changing its name, its metadata or its content makes the next version; the versions before stay as they were and can be read. The newest version is called **HEAD**.

**A note is saved in place by default.** Saving what was typed changes the version the note is at: its number stays, and one event (`nodeEdit`) says what changed, when and by whom. **Save as a new version** (the chevron beside Save) makes the next version instead, and the one before stays as it was last saved. So versions are the points the person chose to keep, not every save. What a version held before a save in place is not kept: the events say that it changed, not what it was. Topics, relationships and the vault still make a version at every change.

Every node has a **metadata object**: free JSON the person writes (`{ "status": "draft", "source": "…" }`). It is part of the version, and it is shown with the node.

### Edges

An edge says one thing: *this source has this relationship to this target*.

```text
(topic Physics, CONTAIN, note "Maxwell's equations")     { "rank": "i002" }
(topic Reading list, COLLECT, note "Maxwell's equations") { "rank": "i", "why": "read again" }
(topic Electromagnetism, "is part of", topic Physics)     { "since": 2021 }
(note "Maxwell's equations", REFER, asset "curl.png")     { "count": 2 }
```

- **The source holds the edge.** It is stored with the source, and the source decides it. A target only finds the edges that point at it (through an index of the table).
- **The JSON on an edge** is small and free, with two keys the system reads: `rank` (a lexorank: where the target stands among the others of this source) and `timeMs` (a moment: where it stands on a timeline). Every other key is the person's. A rank is written as a page writes its ranks (digits and the letters a-z, `@react-comp-misc/mui/README.md#ranks`), so a rank made by dragging on a page and a rank made here order one list.
- **There is at most one edge for a given source, relationship and target.**

### Three built-in relationships

| relationship | means | rules |
| --- | --- | --- |
| `CONTAIN` | the target lives in the source | every node except the vault is contained by exactly one node. A vault contains topics (and the relationships a person makes); a topic contains topics and notes; a note contains assets. No loops. |
| `COLLECT` | the source also gathers the target, which lives elsewhere | a topic may collect any topic, note or asset. It changes nothing about where the target lives. |
| `REFER` | the text of the source names the target | written by the system when a note is saved, from its text. Never written by hand. |

They are the same in every vault, have one version, and cannot be renamed or removed.

So the questions of the request have these answers:

- *The main topic of a note* is the topic that CONTAINs it. There is always exactly one.
- *Its side topics* are the topics that COLLECT it. There may be any number.
- *The folder tree* is what CONTAIN gives: a vault, its topics, their topics, the notes in them.
- *Where a note goes when no topic is named*: the topic **Default**, which every vault has.
- *A picture used by several notes*: one note CONTAINs it (it belongs there), every note showing it has a REFER edge to it.

A person makes more relationships (`is part of`, `contradicts`, `follows`), each a node of kind `rel` with a name, the name of its other direction (`has part`), and the kinds it may join. Like every node it has versions: renamed, its edges show the new name, except those pinned to the version before. A relationship that an edge still uses is not removed.

### Versions and edges do not multiply

The request asks how to record `(topic@v3, relationship@v2, note@v5)` without writing it again each time one of the three gets a new version. The answer has two parts.

**An end of an edge follows HEAD, or is pinned.** Each of the three ends (source, relationship, target) has a *bind*: `head` (the usual one) or a version number.

```text
(Physics@head, CONTAIN, Maxwell@head)      the note is in the topic as it is today
(Physics@3,    CONTAIN, Maxwell@head)      the note is bound to version 3 of the topic
```

An end bound to `head` needs no write when its node gets a new version. An end bound to a number never changes by itself. Pinning is how *"a note bound to a certain version of a topic"* is said.

**The triple of any moment is read from the order of events, not stored.** Each version records the event number it was made at. Each edge records the event number it started at, and, once ended, the number it ended at. So for any event number `S`:

```text
the edge existed at S        when   started ≤ S   and   (not ended, or ended > S)
an end bound to head was     the newest version of that node made at or before S
an end bound to a number was that version
```

That gives `(topic@v_k, relationship@v_l, target@v_m)` for every moment in the life of the vault, and nothing was written for it beyond the versions and the edges themselves. Each event that states an edge also writes down the three versions of that moment, once, as a plain fact of the log.

What it costs:

| what happens | what is written |
| --- | --- |
| a topic, a note or a relationship gets a new version | that version, the head of that node, one event. No edge is touched, however many it has. |
| a note is saved in place | the row of its version, its head, one event; its text in an object of its own, the one it replaces removed |
| a note is moved to another topic | one edge ended, one edge started, the head of the note, one event |
| the items of a topic are put in another order | the `rank` of the edges that moved, one event each |

### Events

Every change of a vault is an **event**: who did it, when, what, to which nodes, at which versions. A vault keeps a counter, and each event takes the next number. The event and the change it describes are written together, in one transaction that also checks that the counter still has the value that was read. Two writers therefore never share a number, and nothing is ever half written.

```text
#41  nodeCreate   note Maxwell@1 in topic Physics@3                      by wwf971
#42  nodeVersion  note Maxwell@2 (text)                                  by wwf971
#43  edgePut      (topic Reading list@1, COLLECT@1, note Maxwell@2)      by wwf971
#44  edgeMove     note Maxwell@2: CONTAIN from topic Physics@3 to topic Electromagnetism@1
#45  nodeVersion  topic Physics@4 (name)                                 by a link
```

- The events of a vault are its history, in order. The events of one node are its own history.
- Because every write checks the counter, the rules above (one container, no loops, one edge per triple) are checked against a state that cannot change underneath: a write that lost the race reads again and tries again.
- The index follows the events, and a page asks for the events after a number to see what changed elsewhere.

### Order inside a topic

A topic says how its items are ordered:

| order | by | meant for |
| --- | --- | --- |
| `rank` | the `rank` on each edge (a lexorank), set by dragging | most topics |
| `time` | the `timeMs` on each edge, newest or oldest first | a timeline: a diary, a log, meeting notes |

Every CONTAIN and COLLECT edge is given both when it is made (a rank after the last one, the moment of now), so changing the order of a topic rewrites nothing. On a timeline, `timeMs` is the moment the entry is about, and it can be set to any moment.

### Assets and the trash

- An asset is uploaded for a note, which CONTAINs it. Other notes may show it too; each then has a REFER edge to it.
- **Taking an asset out of the note it belongs to asks at once**: move it to the trash, or keep it attached to the note without showing it.
- **Removing a note** moves the note to the topic **Trash**, and its assets to the note **Asset trash**, a special note that every vault has. Each remembers where it came from, and what its edge said there, so a thing restored stands where it stood.
- **Removing a topic** moves it to the Trash too, once it holds nothing: a topic that holds something is refused, or its things are moved to its container first, as the person chooses.
- **An asset in the trash can be collected**: any note may take it over and become the note it belongs to. A note that still shows it says that it is in the trash, with one button to keep it.
- **The trash is emptied by a daily job**: what has been there longer than the retention of the vault (30 days unless set otherwise) is removed for good, with its versions and its objects.
- A note restored from the trash takes back those of its assets that are still in the trash.

### Components of notes

A note is MDX: it may hold components (`<Callout>`, a table, a formula, a code block). Which components a vault knows is chosen per vault from **component registries**: packages of components kept in the cloud, loaded by the page when the vault is opened. The components the editor brings itself (the formula, the table, the code block) need no registry. The contract of a component, the format of a package and the registry: `web-note-component.md`.

### Public links

A note can be shared by a **public link**: read only or editable, for a time or without end. Whoever holds the link opens that one note, without an account. The links are those of every service of the deployment (`@aws_oa/aws_utils/public_link_util.py`), shown by react-doc's package `public-link`.

### Search

Search is asked of an **index service**, named in the config of the provider (`index.infra`, empty for none), never built in. Topics and notes are indexed by their names, character by character, so any part of a name finds it (`axw` finds `Maxwell`). While no index answers, names are found by their beginning from the table. Indexing the text of notes is planned.

## The parts

| folder | what | document |
| --- | --- | --- |
| `doc/` | this design | `web-note.md` (this), `web-note-data.md` (the table, the bucket, the apis), `web-note-backend.md` (what is made on AWS, the scripts), `web-note-component.md` (components and their registry) |
| `backend_aws/` | the provider on AWS: a sub-project of the deployment (`@aws_oa/doc/aws_oa.md`) that lives in this repository | `web-note-backend.md` |
| `package/` | the react-doc package `web-note`: the portals Notes and Shared | `package/doc/README.md` |
| `product.yaml` | the page placed as a product of the remote backend | |

The editor of notes is the live editor of `@Yamd/code-mirror` (`@Yamd/code-mirror/doc/README.md`); component packages lie in `@Yamd/code-mirror/mdx-comp-packages/`.

## Not built yet

- **Moving notes between an Obsidian vault and a cloud vault** (`local/` and `cloud/`): a folder would become a topic, a wiki link a REFER edge, an attachment an asset.
- **The text of notes in the index**, and search inside notes.
- **A change channel**: a page learns what changed elsewhere by asking for the events after a number; nothing is pushed to it.
- **Registries of an account's own**: the registry of the deployment is the only one for now.
- **Thinning old versions**: every save of a note is kept.
- **Replacing the bytes of an asset**: an asset has one version of its bytes; a changed picture is a new asset.
