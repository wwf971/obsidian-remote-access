<!-- The package web-note: the page side of web-note. Two portals of one frontend object (Notes: the vaults of an account; Shared: one note by a public link), the views of the browser of topics and how one is added, a note and a topic as they are shown, editing with drafts, the editor and the components of a vault, the store and the one api module, the scripts making its pages, the product. The model: @obsidian-remote/cloud/doc/web-note.md; the apis: @obsidian-remote/cloud/doc/web-note-data.md. -->

# web-note: the Page

web-note keeps notes in the cloud. A note is MDX text, and it is gathered under a **topic** instead of lying in a folder (the model: `@obsidian-remote/cloud/doc/web-note.md`). This package is what a person sees of it: **one frontend object, a space, with two portals**.

<!--renderComp=DiagramText-->
```text
 the object Space (type web-note.space): keeps nothing itself
   │
   ├─ portal Notes    the vaults of the account: topics, notes, the trash    the account signed in
   └─ portal Shared   one note, by a public link                             anybody holding the link
                                   │
                                   ▼
             web-note-api.js: every api of the service template web-note, asked through the
             service layer of the page (the backend service subsystem its .doc-page/service.yaml
             names), or through linkCall
```

- **The page keeps nothing of a vault.** Every account that opens the page has a space of its own at the service (the one instance of the template `web-note`, made the first time it is asked for). The object only says which portals there are.
- **What is typed and not saved is kept in the browser**, by the draft keeper of the editor, until it is saved or given up ([Editing](#editing)).
- **Material UI**, from react-comp-misc's kit, for the app around a note: the tree of topics (`TreeView`), the tabs (`TabStrip`), the panes (`PanelSplit`), the status line (`StatusBar`), the tables of what a topic holds (`ReorderTable`, `DataTable`), the menus, the dialogs. A note and a topic are drawn as one page in the look of the editor of notes ([The look](#the-look)).

## The portal Notes

<!--renderComp=DiagramText-->
```text
┌ [switcher] [▯] vault ▾ [⌕ Open a note or a topic…  Ctrl+Q] [+note] [+topic]    Explorer | Graph  [trash] [⚙]  account ┐
├ Topics ─────────────┬ [topic ×] [note ×] [note ×] [+]                                                                ┤
│ ▸ Default           │ a tab is a browser of topics (at a topic of its own), drawn by the view chosen:                │
│ ▾ Physics           │   Explorer   the topic: what it is, and what it holds, in its order                              │
│     Electromagnetism│   Graph      what is around the topic, joined by lines                                           │
│ ◷ Journal           │ or a note: its name, its metadata, its relationships, its text, its files                        │
│ Trash               │                                                                                                  │
├─────────────────────┴──────────────────────────────────────────────────────────────────────────────────────────────────┤
│ the vault · the event it is at · notes not saved · what the last thing done was told                            [↻]   │
└────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

- **The vault** is chosen at the top left, where **New vault** makes one at once (named `Vault`, `Vault 2`, …; no form asks for an id). Its name, the days its trash keeps things, its index, the components of its notes and its relationships are changed in its settings (⚙), each save a new version of the vault. A vault is removed there too, after its name is typed.
- **Where one is** is the place of the portal: the vault (`{vaultId}`), a topic of it (`{vaultId}/t/{topicId}`) or a note (`{vaultId}/n/{noteId}`). An address opens that place, and the browser's Back and Forward walk the places.
- **The topics** at the left are the tree CONTAIN gives. A click enters a topic. A topic is renamed in its place (F2), dragged into another topic or to another place among those it stands with, and has a menu (new note here, new topic here, move, move to the trash). A row of the list of a topic dragged onto a topic of the tree is moved into it.
- **The tabs** are of two kinds in one line: a **browser of topics**, standing at a topic of its own (the view chosen draws it), and a **note**. Every tab is closed by its cross; **+** after the last tab opens a new browser at the top of the vault. A topic chosen in the tree, a link or the address goes to the browser tab shown, else the one last shown, else a new one. A note opened from a browser takes a tab of its own; one opened from a note tab with nothing typed takes its place. With every tab closed, the page says so and offers a new tab or the quick open.
- **The quick open** (Ctrl+Q) finds a note or a topic by any part of its name, as it is typed, with what matched marked. With nothing typed it lists the notes changed lately. While the index does not answer, names are found by their beginning, and the list says so.
- **The status line** says the vault, the number of the last event of the vault the page knows, how many notes hold something not saved, and what the last thing done was told. When the window is shown again, the page asks for the events after that number and reads again what they touched.

### The views

How the things gathered under a topic are walked is a **view** of the browser of topics. There are two, and the list is made to grow.

| view | shows |
| --- | --- |
| **Explorer** | the topic one is in as a page: where it lies (a path from the vault down), what it is (its description, its metadata, its relationships), and what it holds, in its order. A click on a row enters a topic or opens a note |
| **Graph** | the things around the topic one is in as marks with their names, joined by lines with right angles. A press chooses a thing and says what it is; a second press goes there, and the graph is drawn around it |

<a id="adding-a-view"></a>**A view is one entry of `VIEW_LIST`** (`comp-mdx/note/NoteShell.jsx`): `{ id, label, icon, says, Comp }`. `Comp` is given the store and draws the topic one is in (`store.topicId`, `store.topic`) its own way. Going somewhere is `store.topicOpen(id)` or `store.noteOpen(id)`, so the address, the tree and the tabs follow whatever view is shown. A view that needs more than the store reads holds adds its reads to the store, next to `topicRead` and `graphRead`.

### The Explorer

- **What a topic holds** is a table: what it contains, then what it collects (marked *collected*: it lives elsewhere). Each row shows the JSON on its relationship, and a note pinned to a version of the topic says so.
- **The order is the topic's**: *Your order* (rows are dragged, or moved by their arrows; only the ranks that have to change are written), or a *Timeline*, newest or oldest first, where each row shows the moment it is about (with its zone) and a press changes it. Changing the order of a topic rewrites no row: every relationship carries both a rank and a moment.
- **New note** and **New topic** make one in the topic one is in, at once, with a name nobody has there. A note opens in Editing; the name of a topic is typed in the tree.

### The Graph

- **The layout reads from left to right**: the topic one is in at the left, what it is joined to in the next column, and so on, each column stacked downwards. Where a thing stands follows from the graph alone, so choosing a thing moves nothing (`note-graph-layout.js`, pure and tested).
- **A line says its relationship in words**, read from the left thing to the right one: `contains`, or `is in` where the edge runs the other way. Each relationship has its color (its own, set where it is made). Edges between two things that both have a place already are dashed side lines, routed between the rows so that no line runs through a name.
- **A chip a relationship** says whether the graph follows it. What a text names (`refers to`) is left out at first: those lines are many. **Topics | Topics and notes** and the number of **Steps** say how far the graph reaches.

## A topic shown, a note shown

A topic and a note are shown with the same blocks, in one column:

| block | shows | changes |
| --- | --- | --- |
| its name, and a line of facts | kind, version, when it changed (with its zone) | a topic: *Name, description and metadata…*; a note: its name is typed in its place while it is edited |
| **Metadata** | the metadata object of the version, a row a key, the value at the right | as JSON, in a dialog |
| **Relationships** | what it is joined to, read from here: the topic it *is in*, the topics it *is collected by*, the relationships a person made in both directions, what it *refers to* and what it *is referred to by*; each row with what its ends are pinned to and **the JSON on that relationship** | `{ }` on a row opens that relationship: its JSON, and what each of its three ends is bound to (HEAD, or a version); **Move…** beside the topic of *is in* changes where it lives (the same picker as Move; not on the topics every vault has); **Collect in a topic…** adds a side topic (its first row, **New topic**, makes one of the name typed at the top of the vault and collects into it; **Move…** of a note or a topic has the same row); **Relationship…** states a new one; ✕ ends one |
| the text (a note), or what it holds (a topic) | | [Editing](#editing); [The Explorer](#the-explorer) |
| **Files** (a note) | the files the note brings: shown in its text, or attached only; those it shows that are in the trash | add, insert, move to the trash, **Keep it in this note** |
| **Versions**, **History** | every version; every event it took part in, each in one sentence | **Read** shows an older version of a note, read only; **As it was** shows the thing and what it stated at that event |

**The JSON on a relationship** has a part of the person's own (shown and typed) and a part the system keeps (where the target stands: `rank`, `timeMs`), shown beside it and never typed.

**A note bound to a version of its topic**: the `{ }` of the row *is in* opens the relationship; its *Source* is switched from *Follows HEAD* to *Pinned*, at a version.

<a id="editing"></a>
## Editing

One switch on the bar of a note, **Reading | Editing** (Ctrl+E). It is greyed, saying why, where the page may not change the note (it is in the trash; a link that reads only; an older version is shown). Switching moves nothing on the page: the blocks are the same in both states, and what they change is typed in dialogs.

```text
something typed          the text, the name, the metadata (as JSON) of the note
  -> the draft of the note, in the store; a moment later kept in the browser (the draft keeper of the
     editor, by vault and note, with the version it was typed over)
  -> the tab and the bar say "Not saved"; the status line counts the notes not saved
reload, another day      the draft is found again when the note is opened, shown, and said so
Save (Ctrl+S)            noteSave over what the draft was typed on (its version, and the event of the
                         note's last change): the version the note is at holds what was typed, in place
Save ▾ Save as a new version   the same, as the next version: the version before stays as it was last saved
  -> saved; the draft is given up
  -> the note changed elsewhere since (saved as a new version, or in place): a dialog. Keep mine (saved
     over theirs, the way the person chose), take theirs (the draft given up), or look at both side by
     side first
Discard                  the draft given up: the note as it was saved
```

- **`[[`** opens the list of notes and topics found by a part of their name, as it is typed (the direct trigger of the editor, over the same search as the quick open). Choosing writes a link, `[Name](note:{id})` or `[Name](topic:{id})`. `/link` does the same.
- **A file pasted, dropped or picked** is sent to the vault (announced, put straight into the bucket, confirmed) and written into the text: a picture as `![name](asset:{id})`, any other file as a link.
- **Taking a file out of the note it belongs to asks at once**: move it to the trash, or keep it attached. The question floats over the foot of the note, so the text does not move; the note is not saved before it is answered, and what was chosen goes with the save.
- **A link to a thing** is drawn with what the page knows of it: one whose target is gone is struck through and says so, one whose target is in the trash says so, and one whose words are older than the name of its target shows the present name after them (`NodeLinkStyle`: rules of a stylesheet over what a link carries, so the editor is not touched).

<a id="the-editor"></a>
## The editor, and the components of a vault

The text of a note is drawn and typed in **Yamd's live editor**, a react-doc package of its own (`yamd-code-mirror`: `@Yamd/code-mirror/doc/README.md`). ONE file imports it, `comp-mdx/external/live-editor.js`; every other file imports from that one. It is taken as it is where it lies when a page is served or built, so a page built again has its latest version.

What web-note adds is said with the editor's public api, in `comp-mdx/note/note-live.js`: a kind for links that name a thing of the vault, the action behind `[[`, and where an `asset:{id}` lies (asked of the service, many at once).

**The components** a note may hold come from three places (`@obsidian-remote/cloud/doc/web-note-component.md`): the editor's own (the formula, the table, the code block), the packages the vault picked from a registry, and this package. When a vault is opened, `vaultCompGet` answers its picked packages; each is loaded by the editor's loader, which compares every file with the hash of its manifest before it runs it. A package that cannot be loaded is said in the status line, and its components are shown as their source. The packages are picked in the settings of the vault: each package of each registry with its components, how each is displayed, and a choice (not used, latest, a version).

## The trash

**Trash** (the foot of the tree, or the bar) lists what was removed, the last removed first: where it was, when it was removed, and when it leaves for good. **Restore** puts a thing back where it lay; **Remove now…** removes it for good, after a dialog. A note that still shows a file of the trash offers **Keep it in this note** in its Files, and **From the trash…** there takes any file of the trash.

## The portal Shared

One note as a public link opens it, for whoever holds it: no account, no sign-in. It is the same note view, asked through the public api `linkCall` (`transportLinkBuild`): the note, its topic by name, the pictures it shows, the components its vault picked. Where the link gives **edit**, the note is edited and saved the same way, files are added, and what its holder typed is kept in their browser, apart from the drafts of an account. Every refusal is said in words: a link revoked, a link whose time has passed, a note in the trash, an address that holds no key.

**The links of a note** are made by its owner with **Share** on the bar of the note: the button and the panel of react-doc's package `public-link`, over the five link apis (`noteLinkApiBuild`). A link reads always, and gives edit where its owner chooses; it ends after a time, or never. Its address is the address of the portal Shared with `?link={key}`: the page `SharedUrl` of the package config names ([Config](#config)), else the portal Shared of this page.

<a id="the-stores"></a>
## The store and the api

```text
comp-mdx/note/web-note-api.js      THE ONE PLACE the api names are written: webNoteApiBuild(transport),
                                   transportAccountBuild (the instance of the account), transportLinkBuild
                                   (linkCall), noteLinkApiBuild (the link api public-link takes)
comp-mdx/note/NoteStore.js         everything a component draws: the vaults, the vault open, the tree, the
                                   topic one is in, the tabs, a note open with its draft, the graph, the trash,
                                   the quick open, the dialog open, the components of the vault
comp-mdx/note/note-live.js         the editor as web-note configures it; the packages of a vault loaded
pure, tested (node --test)         note-format.js, note-nav.js, note-refer.js, note-graph-layout.js,
                                   web-note-api.js and NoteStore.js with a made-up service
```

<a id="the-dialogs"></a>The components draw the store and say what the person did. The page shows structure; whatever is typed to change a thing is typed in a dialog (`NoteDialogs.jsx`), one at a time, none of them a dialog of the browser. A store lives as long as the page, so a look at another portal loses nothing.

<a id="the-look"></a>
## The look

A note is one sheet: its name, its blocks and its text stand in one column and share the variables of the editor (`--lv-fg`, `--lv-border`, `--lv-fm-bg`, …), which `Note.css` sets for what stands outside the editor. The blocks look like the block of properties the editor draws for frontmatter. One sans-serif face; monospace only for JSON and code shown as they are. A dialog is drawn outside the frame of the portal, so it carries the same variables itself (`.wn-portal`).

## Config

One preference of the package (`note-format.js: webNoteConfigPackage`; `@react-doc/main/doc_page_impl_config.md#package-level-config`):

```yaml
config:
  packageConfig:
    web-note:
      SharedUrl: https://…/      # the page whoever holds a public link opens; a link is it with ?link={key}
```

## The pages

| script (`script-page/`) | what |
| --- | --- |
| `package-dev.mjs` | the package served alone as a doc page against the stack of this machine (`launch-dev web-note`, 45257; the backend: `launch-dev web-note-local`, 45256). Its object is the Space of `.doc-page/object-frontend/` (`package-space.mjs` made it) |
| `package-link.mjs` | the packages a page names that react-doc's `package/` folder does not hold, as links in `generated/package-link/`: this package, the client of the backend service subsystem, and the editor (`--yamd DIR`, or `YAMD_DIR`: where Yamd lies is said nowhere else) |
| `web-note-page.mjs` | THE page of a deployment: entry, `service.yaml` naming the backend service subsystem of the deployment with its auth provider, the objects Account and Space (ids kept in `../page-id.yaml`), `README.md`, `account.md` |
| `page-create.mjs`, `site-dev.mjs` | that page made in `generated/site-page` and served against the deployed backend (45258) |
| `product-page.mjs` | that page made for the product (`--shared-url`: the placement of the portal Shared) |

## The product

`../../product.yaml`: the product **Web Note** of the remote backend, opening the portal Notes for whoever holds the role `product-web-note` (given by the sign-up policy `web-note`), and a second placement showing the portal Shared to anybody, where public links send their holders (its address kept as `state.sharedUrl` of `product.0.yaml`, and handed to the page as `--shared-url`). The editor is named in `packageByName` by where Yamd lies on the desk that builds (`state.yamdDir` of the git-ignored `product.0.yaml`), so a product pushed and upgraded again has the latest editor.

## Tests

```sh
npm test        # the pure modules, and the store with a made-up service: node --test
```
