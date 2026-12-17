<!-- The package obsidian-remote: the page side of obsidian-remote. Three portals of one frontend object (Vault: a vault read and written as Obsidian shows it; Manage: the agents and vaults of an account; Shared: a vault by a public link), the editor of notes and how it is set up for Obsidian, editing with drafts, the stores behind the portals, the one api module, the keys, the scripts making its pages, the product. The service behind it: ../../doc/obsidian-remote.md (its concepts), ../../doc/obsidian-remote-data.md (its apis). -->

# obsidian-remote: the Page

Your Obsidian vaults lie on a disk at home. A **local agent** reads them there and keeps what it found at a service (the root document of the project: `@obsidian-remote/local/doc/obsidian-remote.md`). This package is what a person sees of it: **one frontend object, a space, with three portals**.

<!--renderComp=DiagramText-->
```text
 the object Space (type obsidian-remote.space): keeps nothing itself
   │
   ├─ portal Vault    a vault read and written, as Obsidian      the account signed in
   │                  shows it
   ├─ portal Manage   the agents and the vaults of the account   the account signed in
   └─ portal Shared   one vault, by a public link                anybody holding the link
                                   │
                                   ▼
             obsidian-api.js: every api of the service template obsidian-remote,
             asked through the service layer of the page (the backend service
             subsystem its .doc-page/service.yaml names), or through linkCall
```

- **The page keeps nothing of a vault.** Every account that opens the page has a space of its own at the service (the one instance of the template `obsidian-remote`, made the first time it is asked for); the object only says which portals there are.
- **A note is read, and written where its vault is editable.** A vault is read only until its owner makes it editable in the portal Manage. Then a note is edited in place, new notes and folders are made, and files are moved and renamed. What is typed is kept in the browser until it is saved ([Editing a note](#editing-a-note)).
- **The editor of notes is Yamd's live editor**, a package of its own that this one finds by its name ([The editor](#the-editor)). The same editor draws a note whether it is read or edited, so switching between the two moves nothing on the page.
- **Material UI**, from react-comp-misc's kit: the file tree (`TreeView`), the tabs (`TabStrip`), the panes (`PanelSplit`), the status line (`StatusBar`), the keys (`HotkeyTable`), the questionnaire (`StepDialog`), the tables, dialogs and tiles. The note itself is drawn by the live editor ([The editor](#the-editor)).

## The portal Vault

<!--renderComp=DiagramText-->
```text
┌ [switcher] [▯] Notes ▾  ← →  [⌕ Open a note…  Ctrl+Q]         [Keys] [▯] Manage  account ┐
├ Files | Search ─────┬ tabs of the notes open ─────────────┬ Backlinks | Outgoing | Outline ┤
│ ▾ 1B-计算机         │ ← → its path   Reading | Editing Save │ the notes linking to this one, │
│     note-a          │ the note: its name, when it changed,  │ each with its line of context  │
│ ▸ 2A-物理           │ its text with its links working       │                                │
├─────────────────────┴──────────────────────────────────────┴────────────────────────────────┤
│ Notes · 1,234 notes · 5,678 links · Scanned 3 min ago · Agent online · what was said   [↻] │
└──────────────────────────────────────────────────────────────────────────────────────────────┘
```

- **The files** at the left: the file tree of the vault, a folder read when it is opened, a page at a time (`dirList`), folders first. A click opens a note in the tab shown, Ctrl/⌘ in a new tab.
- **The note** is drawn by the live editor ([The editor](#the-editor)), as Obsidian writes it: `[[links]]`, `[[a|alias]]`, `[[a#heading]]`, `![[picture.png|300]]` and `![[another note]]` shown in place, Markdown links and pictures, `#tags`, callouts (`> [!note]`, folded ones), task lists, tables, `==highlights==`, formulas, footnotes, fenced code, and the properties at its top (its frontmatter, drawn as a block). **A link is what the service resolved it to**: `noteGet` answers the links of the note, and a link drawn is looked up among them by its target as written, so the page guesses no target. A link whose target is not in the vault looks so and says so; a link out of the vault opens in a new tab of the browser. The pictures of a note are asked for at once, in parts of 50 (what one `fileUrlGet` may name), side by side.
- **Read again from the disk at home** (the owner's; a public link reads what is there): the ↻ at the right of the bar of the tab (Alt+Shift+R) has the agent read the note again by force (`fileRefresh`: parsed again, its links and text written) and then every picture and file it shows (`fileUrlGet` with `isRefreshed`, never from the agent's cache); the ↻ over a picture while it is pointed at reads that picture alone; **Read again** beside **Download** reads a file opened in a tab.
- **At the right**, of the note shown: **Backlinks** (every note naming it, with the line it does so in), **Outgoing** (what it names, those not in the vault apart), **Outline** (its headings; a click brings one into sight).
- **The Quick Switcher** (Ctrl+Q): a part of a path typed, what holds it listed as it is typed (the agent's index finds `a/b` in `aa/bb`), what matched marked; the arrows and Enter open, Ctrl/⌘+Enter in a new tab; with nothing typed, the notes opened lately.
- **Search** (the left panel, Ctrl+Shift+F): in the text of notes, each hit with its lines, or in paths. While the agent is away the service finds paths by their beginning alone, and says so.
- **Each tab goes back and forward on its own**, as in Obsidian (`vault-tab-history.js`). A note opened in a tab (a link, the tree, the Quick Switcher) keeps the one it showed, and how far down it was read, to go back to; going somewhere new drops what Go back left to go forward to. The bar of the tab, over its note, has **←** and **→** (Alt+← and Alt+→), each greyed out saying why when there is nowhere to go; a right click on one lists the notes it would pass, and one is chosen. Going back or forward shows a note as far down as it was read; so does a tab shown again. The bar then says where the note lies.
- **Where the reader is** is the place of the portal (`{vaultId}/{fileId}`): an address opens that note (in the tab that shows it, if one does). The browser's own Back and Forward walk the tab shown when the note they lead to is its note just before or after. The tabs open, with their histories, and the looks of the panels are kept in the browser; a tab closed and opened again (Alt+Shift+T) has its history still.
- **The status line**: the vault, its counts, its scan, whether its agent answers, how a move goes, and what the last thing done was told.

### The editor

A note is drawn and edited by **the live editor of Yamd** (`@Yamd/code-mirror/doc/README.md`): an editor of Markdown text on CodeMirror that draws the text while it is typed. The text of the note is the only thing it keeps, so saving a note is writing its text back.

- **It is a package of its own, found by its name.** The editor lies in the repository of Yamd, in its folder `code-mirror/`, which is a react-doc package named `yamd-code-mirror`. This package names it in `doc-package.yaml`, and **one file imports it**: `comp-mdx/external/live-editor.js`. Every other file imports the editor from that file.
- **Where Yamd lies is said outside the code.** A page served on this machine is told by `--yamd DIR` or `YAMD_DIR` (`launch-dev obsidian-remote` hands it; `script-page/package-link.mjs` makes the link). The product reads it from its git-ignored `product.0.yaml` (`state.yamdDir`, used by `packageByName` of `product.yaml`).
- **A page built again has the latest editor.** Nothing of the editor is copied here: the builder takes it from the checkout of Yamd as it is at that moment. So after a change in Yamd, `launch-dev product obsidian-remote push` and then `upgrade` put the new editor into the product, with no step of its own.

**What Obsidian writes beyond Markdown** is added to the editor as a config of this package (`comp-mdx/live/`), written with the editor's public api:

<!--renderComp=DiagramText-->
```text
live/obsidian-syntax.js    text -> nodes     ![[embeds]], #tags, %%comments%%, ^block-ids, footnotes
live/obsidian-kind.js      nodes -> drawing  a link of the vault, a file shown in place, a tag, a callout, …
live/ObsidianWidget.jsx    the two widgets   a file shown in place (a picture, a pdf, sound, a film, another
                                             note), and a callout with its fold
live/obsidian-live.js      the config of the editor of ONE note: the above, and the autocomplete of a link
```

- `[[wiki links]]`, `==highlights==`, formulas, tables, tasks, fenced code and the properties at the top are the editor's own, turned on here.
- **A link is drawn without knowing where it leads.** It carries its target as written and a name of it in the page. Where it leads is looked up in the store when the link is pressed. The links that lead somewhere get their look from one rule that names them, which the note view writes from the store. So when the links of a note are read again (after a save), their looks follow without anything being drawn again.
- **A callout and a file shown in place are each one unit**, as a table is in this editor: drawn whole, and where the note is edited, a press on one opens its source in the room it took.
- **A comment (`%%…%%`) and the id of a block (`^id`) are not shown where the note is read, and dimmed where it is edited**, as the editor does for a comment of HTML. A note that holds one is the one case where switching to Editing moves text: what was hidden has to appear to be edited.

### Editing a note

The bar of a tab has one switch, **Reading | Editing** (Ctrl+Shift+E). It is a state, not a button that does something: it says which of the two the note is in. Where the vault is not editable for this page (a vault read only, a link that only reads), the switch is greyed and says why.

<!--renderComp=DiagramText-->
```text
Editing                the same drawing as Reading, now typed in. nothing moves when it is switched on
  typing               the editor reports the text; the store keeps it, and marks the note "Not saved"
                       (the tab shows ● before its name)
  kept in the browser  half a second after the last key, in the draft keeper of the editor (IndexedDB),
                       under the vault and the note, with the hash of the note it was typed over
  Save (Ctrl+S)        noteWrite { text, hashBase }: the agent writes the note on the disk at home
  Discard…             asked first, then the note is as it was saved and the draft is gone
a reload, a closed tab the draft is found again when the note is opened: "Not saved · found again in this
                       browser", with what was typed, in Editing
```

- **Nothing is written until Save.** What is typed lives in the page and in the browser's storage. Closing the tab of a note with changes says that they are kept.
- **A save that is refused says why, and keeps what was typed.** The agent busy with a scan, the agent away, the service not reached: the status line says so, and the note is saved again when it works (`vault-edit.js: saveRefusalOf`).
- **A note changed at home meanwhile is never written over without asking.** The save carries the hash of the note as the page read it. When the disk holds another note (`-2 noteChanged`), a dialog shows both line by line (the kit's `TextDiff`: the note on the disk at the left, yours at the right) and offers **Keep mine** (yours is written over it) and **Take theirs** (what was typed is given up, the note read again). Closing the dialog decides nothing. A draft found again that was typed over an older note says so in the bar before any save.
- **A press on a link puts the caret there** while the note is edited; Ctrl or ⌘ with the press follows the link, in a new tab.
- **The text typed is not observed by the page.** The editor holds it while it is typed, and the store is told (`VaultStore.editTextSet`): a key draws nothing but the editor. The outline at the right follows a moment later.
- **On a Mac, a key with Option alone is the text's while a note is typed** (it types a letter of its own, or moves the caret by a word), so the commands whose key is Option and a letter work there only when the keyboard is elsewhere.

### The autocomplete of a link

Typing `[[` in a note opens a menu of the notes and files of the vault, and `![[` the same for something shown in place. It is the direct trigger of the editor's slash menu, and it lists **what the Quick Switcher lists**: both ask one function of the store (`VaultStore.fileFind`).

- Nothing typed yet: the notes opened lately. Something typed: what holds it anywhere in its path (the agent's search: `a/b` finds `aa/bb`). While the agent is away, paths that begin with it, and the menu says so.
- The one chosen is written as Obsidian would write it: `[[Name]]` when the name finds one file, the path from the root of the vault when another file has that name (or when the list cannot tell: the agent away, the notes opened lately). A file that is no note keeps its suffix.
- `#` and `|` typed after the part of the path are kept: `[[home#First steps|the server` and Enter writes `[[Home server#First steps|the server]]`. The headings of the target are not listed.
- A link put this way leads somewhere at once: the page knows its file, before the service resolves the link at the next save.
- `/note` and `/embed` of the slash menu are the same two actions.

### A new note, a new folder

**New note…** (Alt+N; Ctrl+N where the page has a window of its own, a browser keeps that key) asks the folder and the name, makes the note (`noteCreate`: the agent makes it on the disk at home) and opens it in Editing. **New folder…** (Alt+Shift+N) makes a folder (`folderCreate`). Both are also in the menu of a row of the tree (a folder: *New note here…*; a file: *New note beside it…*), in the menu of the empty room of the tree, and New note in the bar. The folder is chosen as in a move: a part of its path typed lists the folders holding it, and a folder that is not there yet is made with the note. Shown only where the vault is editable for this page.

### Moving a file

A note or any other file is moved to another folder, renamed, or both, where the vault is **editable** for this page (an editable vault, or a link giving edit on one: `VaultStore.moveWhy`). On a vault read only nothing that would change it is shown, and **Ctrl+M** says why in the status line. It is opened by **Ctrl+M** (the note shown), the folder icon on the bar of the tab, **Move or rename…** in the menu of a row of the tree, and **Move…** beside a file opened in a tab. Everything of it is the store `VaultMoveStore.js` beside the reader, drawn by `VaultMove.jsx`; its rules are pure in `vault-move.js`.

```text
the dialog              its path now; the folder; the name (a note without its .md: a file keeps its kind)
  the folder            typed: the folders holding a part of it, anywhere ("a/b" finds aa/bb/), each with a /
                        at its end and what matched marked (fileSearch kind dir), the root as /; always the
                        item Create folder "x/", greyed saying why when that folder exists (or the text is
                        no folder's path)
  Update the links to it    on: the links that would no longer find it are written anew; off: left as written
  what it would change  the move asked as a dry run a moment after each change (fileMove isDryRun): how many
                        links point to it, which are written anew, which still find it by its name, which
                        would be left; Move greyed saying why until it is known (and while the path is the
                        same, a name breaks a rule, a file lies there already, the agent is away)
Move                    fileMove: the agent moves it and writes the links; the dialog watches it (moveGet,
                        every 0.7 s): its state (waiting, moving, writing the links anew, writing to the vault
                        index), then a row a link: the note and its line, the link as written and as it
                        becomes; the one being written spins, a written one is ticked green, one not written
                        red with why, one that still finds it grey, one left as written amber
closed                  the move goes on: a cell of the status line says how it goes, a click shows it again
ended                   the file read again where it is (the same id: its tabs, its backlinks follow), the
                        folders read again, the notes whose links were written read again
```

### Keys

Every command of the portal has keys, two at most: one table in code (`vault-hotkey.js: COMMAND_LIST`), its defaults chosen among keys a browser leaves to a page (Ctrl+Q the Quick Switcher, Ctrl+S save, Ctrl+Shift+E reading or editing, Alt+N a new note, Ctrl+M move or rename, Ctrl+Shift+F search, Alt+← and Alt+→ back and forward, Alt+W close the tab, Alt+L and Alt+R the panels, Alt+B backlinks, Alt+K the keys…). No default takes a key of the editor itself (Ctrl+B bold, Ctrl+I italic, Ctrl+E code, Ctrl+K a link). **Keys…** shows them in the kit's `HotkeyTable`: found by a name or a key, set by pressing it, a key given twice said under both. **What a person changes is kept with the vault** (`vault.setting.hotkey`, written by `vaultSet` on Save, never per key), so the keys are the same on every device; only what differs from the defaults is kept. One handler reads every key at the window; a key typed in a field is the field's unless it holds Ctrl, Alt or ⌘. A key is written as react-doc writes its keys (`ctrl+shift+f`, the place of the key on the keyboard), shown as the system writes it (`⌥Q` on a Mac).

## The portal Manage

<!--renderComp=DiagramText-->
```text
┌ [switcher] Manage ─────────────────────────────────────────────────── Vault  account ┐
├ Agents and vaults ┬ the overview │ an agent │ a vault ──────────────────────────────────┤
│ ▾ raspi 5  online │ its head: name, state, what is done to it (Install…, Scan now, …) │
│     Notes         │ its parts, a section each                                         │
│ ▸ NAS box  away   │                                                                   │
├───────────────────┴───────────────────────────────────────────────────────────────────┤
│ 2 agents, 1 online · 3 vaults · what the last change was told                    [↻] │
└───────────────────────────────────────────────────────────────────────────────────────┘
```

- **The side** is the space as a tree: each agent a folder of the vaults it reads, each thing once. A click enters it; its menu (⋯, right click) has what is done to it; a right click on the empty space offers **Add an agent** and **Add a vault…**.
- **The overview**: the agents (their state, their machine, the vaults each reads, when each was last heard, with its zone) and the vaults (who reads each, how many notes and links, how far its scan is). A click on a row enters it.
- **An agent**: its machine (how it runs, its version, whether it can mount shares, and why not), its **network places** (shares of other machines with the account it reaches them as; a password is handed to the agent and never shown again; a place set again without one keeps it), its **mounted shares** (a share of a place mounted on its machine, read only by default, with its state; why mounting is not possible here when it is not), its **cache of files** (what it holds, how long it keeps a file and how much in all, a draft saved once; **Empty the cache**), the vaults it reads. **Add agent** makes one at once, named `Agent` (`Agent 2`, …), and shows **Install**: its join token and the commands that install it. Removing an agent is refused while it reads a vault, and says so.
- **A vault is read only or editable** (its settings, **Changes**: Read only | Editable). Read only, nothing of it is changed from a page; editable, its files are moved and renamed ([Moving a file](#moving-a-file)). An editable vault on a share its agent mounted read only says so under the choice, with **Mount it read and write**; every mounted share of an agent has the same choice in its row (Read only | Read and write).
- **A vault**: its scan (its stage, a bar, when it started and ended, with their zone; **Scan now**, **Full scan**), what it holds (notes, folders, links and those leading nowhere, what the agent can search), where it lies (its agent; **Bind to another agent…**, the same questionnaire without its name: what the vault holds stays and the new agent takes it up), its **settings** (the text of notes searchable, up to a number of characters a note; note texts kept at the service; how often it is scanned by itself; names left out), a draft written once by **Save**, and its **public links**.
- **Add vault…** is a questionnaire (`StepDialog`), one question a step: which agent (an agent away cannot look into its folders, and says so) → how it reaches the folder (a share it mounted, a network place by smb requests, a folder of its machine; a way that cannot be taken says why) → which folder (walked into by `agentCall dirList`, a folder holding `.obsidian` marked) → its name and what is searchable → what will be made. The vault is made and its first scan starts.
- Nothing here is gated by an edit mode: what is managed lives at the service, and a page placed as the product is never in edit mode.

### Public links

The panel of the package `public-link` (`PublicLinkPanel`) over the links of the vault shown (`vaultLinkApiBuild` of `obsidian-api.js`): a link gives reading the vault always (fixed: its tile cannot be switched off), and **edit** (writing its notes, making notes and folders, moving and renaming its files) where its owner chooses it. Edit is offered only while the vault is editable; a link without it reads an editable vault only, and a link with it changes nothing while the vault is read only. Its address is the address of the portal Shared with `?link={serviceId}.{token}`: the page `SharedUrl` of the package config names ([Config](#config)), else the portal Shared of this page.

## The portal Shared

One vault as a public link opens it, for whoever holds it: no account, no sign-in. It is the reader of the portal Vault (`VaultReader`), driven through the public api `linkCall { token, api, params }` (`transportLinkBuild`), which answers the reading apis for the vault of the link. Where the link gives edit and the vault is editable, its holder writes notes, makes notes and folders and moves files exactly as the owner does (the same switch, the same dialogs). No vault is chosen, and the keys of the vault are read, not changed. What is kept in the browser of the holder: the widths of the panels, and what they typed and did not save (apart from the drafts of an account and of any other link). Every refusal is said in words: a link revoked, a link whose time has passed, an address that holds no key.

## The stores and the api

```text
comp-mdx/vault/obsidian-api.js     THE ONE PLACE the api names are written: obsidianApiBuild(transport),
                                   transportAccountBuild (the instance of the account), transportLinkBuild
                                   (linkCall), vaultLinkApiBuild (the link api public-link takes)
comp-mdx/vault/VaultStore.js       the reader: the vault, the tree, the tabs, an entry per file, the panels,
                                   the Quick Switcher, search, the keys; editing: the text as typed, drafts,
                                   a save, a conflict, a discard; fileFind (the one finding of a note)
comp-mdx/vault/VaultMoveStore.js   moving a file: its dialog, the folders found, the dry run, the move watched
comp-mdx/vault/VaultCreateStore.js a new note or folder: its dialog; VaultFolderFind.js: the folders found
comp-mdx/manage/ManageStore.js     the space, the place shown, what an agent said, writes, dialogs, the
                                   questionnaire of a vault
comp-mdx/vault/VaultNote.jsx       the note view: the editor, a press on a link, the look of resolved links
comp-mdx/vault/VaultEdit.jsx       Reading | Editing, Save, Discard in the bar of a tab; the dialogs of editing
comp-mdx/external/live-editor.js   THE ONE PLACE the editor is imported from
pure, tested (node --test)         vault-format.js, vault-nav.js, vault-tree.js, vault-hotkey.js,
                                   vault-markdown.js (the outline, links by their target as written),
                                   vault-edit.js (drafts, the link written, a refusal, two texts compared),
                                   vault-move.js, vault-tab-history.js, manage-format.js,
                                   live/obsidian-syntax.js (with the parser of the editor);
                                   VaultMoveStore.js and the editing of VaultStore.js with a made-up service
```

The stores keep every state a component draws (the folders opened, the tab shown, a dialog open); the components draw them and say what the reader did. A store lives as long as the page, so a look at another portal loses nothing.

## Config

One preference of the package (`vault-format.js: obsidianRemoteConfigPackage`; `@react-doc/main/doc_page_impl_config.md#package-level-config`):

```yaml
config:
  packageConfig:
    obsidian-remote:
      SharedUrl: https://…/      # the page whoever holds a public link opens; a link is it with ?link={key}
```

## The pages

| script (`script-page/`) | what |
| --- | --- |
| `package-dev.mjs` | the package served alone as a doc page against the stack of this machine (`launch-dev obsidian-remote`, 45252; the backend: `launch-dev obsidian-remote-local`, 45251). Its object is the Space of `.doc-page/object-frontend/` (`package-space.mjs` made it) |
| `package-link.mjs` | the packages a page names that react-doc's `package/` folder does not hold, as links in `generated/package-link/`: this package, the client of the backend service subsystem, and the editor (`--yamd DIR` or `YAMD_DIR`: the checkout of Yamd) |
| `obsidian-page.mjs` | THE page of a deployment: entry, `service.yaml` naming the backend service subsystem of the deployment with its auth provider, the objects Account and Space (ids kept in `../page-id.yaml`), `README.md`, `account.md` |
| `page-create.mjs`, `site-dev.mjs` | that page made in `generated/site-page` and served against the deployed backend (`launch-dev aws-obsidian-remote`, 45253) |
| `product-page.mjs` | that page made for the product (`--shared-url`: the placement of the portal Shared) |

## The product

`../../product.yaml`: the product **Obsidian Remote** of the remote backend (`launch-dev product obsidian-remote push|make|upgrade`), opening the portal Vault, for whoever holds the role `product-obsidian-remote` (given by the sign-up policy `obsidian-remote`); and a second placement showing the portal Shared to anybody, where public links send their holders (its address kept as `state.sharedUrl` of `product.0.yaml`, and handed to the page as `--shared-url`). The editor is taken from the checkout of Yamd that `state.yamdDir` of `product.0.yaml` names, as it is when the product is built ([The editor](#the-editor)).

## Tests

```sh
npm test        # the pure modules and the two stores with a made-up service: node --test (64 tests)
```

What a browser shows is checked on the stack of this machine (`launch-dev obsidian-remote-local`, `launch-dev obsidian-remote`): every kind of thing a note holds, Editing switched on with nothing moved, the menu of `[[`, a draft found after a reload, a save, a conflict made by changing the file of the sample vault on the disk, a new note, and the portal Shared with a link that gives edit.
