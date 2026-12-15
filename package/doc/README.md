<!-- The package obsidian-remote: the page side of obsidian-remote. Three portals of one frontend object (Vault: a vault read as Obsidian shows it; Manage: the agents and vaults of an account; Shared: a vault by a public link), the stores behind them, the one api module, the keys, the scripts making its pages, the product. The service behind it: ../../doc/obsidian-remote.md (its concepts), ../../doc/obsidian-remote-data.md (its apis). -->

# obsidian-remote: the Page

Your Obsidian vaults lie on a disk at home. A **local agent** reads them there and keeps what it found at a service (the root document of the project: `@obsidian-remote/doc/obsidian-remote.md`). This package is what a person sees of it: **one frontend object, a space, with three portals**.

<!--renderComp=DiagramText-->
```text
 the object Space (type obsidian-remote.space): keeps nothing itself
   │
   ├─ portal Vault    a vault read as Obsidian shows it          the account signed in
   ├─ portal Manage   the agents and the vaults of the account   the account signed in
   └─ portal Shared   one vault, by a public link                anybody holding the link
                                   │
                                   ▼
             obsidian-api.js: every api of the service template obsidian-remote,
             asked through the service layer of the page (the backend service
             subsystem its .doc-page/service.yaml names), or through linkCall
```

- **The page keeps nothing of a vault.** Every account that opens the page has a space of its own at the service (the one instance of the template `obsidian-remote`, made the first time it is asked for); the object only says which portals there are.
- **Reading only, for now.** A vault is read, never written. What would write a note later stands behind one prop, `isEditable` (false), that the note view is handed; the store holds no other assumption of it.
- **Material UI**, from react-comp-misc's kit: the file tree (`TreeView`), the tabs (`TabStrip`), the panes (`PanelSplit`), the status line (`StatusBar`), the keys (`HotkeyTable`), the questionnaire (`StepDialog`), the tables, dialogs and tiles. The note itself is drawn by the fragment renderer of the page.

## The portal Vault

<!--renderComp=DiagramText-->
```text
┌ [switcher] [▯] Notes ▾  ← →  [⌕ Open a note…  Ctrl+Q]         [Keys] [▯] Manage  account ┐
├ Files | Search ─────┬ tabs of the notes open ─────────────┬ Backlinks | Outgoing | Outline ┤
│ ▾ 1B-计算机         │ the note: its name, its path, when   │ the notes linking to this one, │
│     note-a          │ it changed, its properties, its text │ each with its line of context  │
│ ▸ 2A-物理           │ with its links working               │                                │
├─────────────────────┴──────────────────────────────────────┴────────────────────────────────┤
│ Notes · 1,234 notes · 5,678 links · Scanned 3 min ago · Agent online · what was said   [↻] │
└──────────────────────────────────────────────────────────────────────────────────────────────┘
```

- **The files** at the left: the file tree of the vault, a folder read when it is opened, a page at a time (`dirList`), folders first. A click opens a note in the tab shown, Ctrl/⌘ in a new tab.
- **The note**, in reading view: Markdown as Obsidian writes it: `[[links]]`, `[[a|alias]]`, `[[a#heading]]`, `![[picture.png|300]]` and `![[another note]]` shown in place, Markdown links and pictures, `#tags`, callouts (`> [!note]`, folded ones), task lists, tables, `==highlights==`, footnotes, the properties at its top. **A link is what the service resolved it to**: `noteGet` answers the links of the note in the order of its text, and each link drawn takes the next one of its target (`vault-markdown.js`), so the page guesses no target. A link whose target is not in the vault looks so and says so; a link out of the vault opens in a new tab of the browser. The pictures of a note are asked for at once, in parts of 50 (what one `fileUrlGet` may name), side by side.
- **Read again from the disk at home** (the owner's; a public link reads what is there): the ↻ at the right of the bar of the tab (Alt+Shift+R) has the agent read the note again by force (`fileRefresh`: parsed again, its links and text written) and then every picture and file it shows (`fileUrlGet` with `isRefreshed`, never from the agent's cache); the ↻ over a picture while it is pointed at reads that picture alone; **Read again** beside **Download** reads a file opened in a tab.
- **At the right**, of the note shown: **Backlinks** (every note naming it, with the line it does so in), **Outgoing** (what it names, those not in the vault apart), **Outline** (its headings; a click brings one into sight).
- **The Quick Switcher** (Ctrl+Q): a part of a path typed, what holds it listed as it is typed (the agent's index finds `a/b` in `aa/bb`), what matched marked; the arrows and Enter open, Ctrl/⌘+Enter in a new tab; with nothing typed, the notes opened lately.
- **Search** (the left panel, Ctrl+Shift+F): in the text of notes, each hit with its lines, or in paths. While the agent is away the service finds paths by their beginning alone, and says so.
- **Each tab goes back and forward on its own**, as in Obsidian (`vault-tab-history.js`). A note opened in a tab (a link, the tree, the Quick Switcher) keeps the one it showed, and how far down it was read, to go back to; going somewhere new drops what Go back left to go forward to. The bar of the tab, over its note, has **←** and **→** (Alt+← and Alt+→), each greyed out saying why when there is nowhere to go; a right click on one lists the notes it would pass, and one is chosen. Going back or forward shows a note as far down as it was read; so does a tab shown again. The bar then says where the note lies.
- **Where the reader is** is the place of the portal (`{vaultId}/{fileId}`): an address opens that note (in the tab that shows it, if one does). The browser's own Back and Forward walk the tab shown when the note they lead to is its note just before or after. The tabs open, with their histories, and the looks of the panels are kept in the browser; a tab closed and opened again (Alt+Shift+T) has its history still.
- **The status line**: the vault, its counts, its scan, whether its agent answers, how a move goes, and what the last thing done was told.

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

Every command of the portal has keys, two at most: one table in code (`vault-hotkey.js: COMMAND_LIST`), its defaults chosen among keys a browser leaves to a page (Ctrl+Q the Quick Switcher, Ctrl+M move or rename, Ctrl+Shift+F search, Alt+← and Alt+→ back and forward, Alt+W close the tab, Alt+L and Alt+R the panels, Alt+B backlinks, Alt+K the keys…). **Keys…** shows them in the kit's `HotkeyTable`: found by a name or a key, set by pressing it, a key given twice said under both. **What a person changes is kept with the vault** (`vault.setting.hotkey`, written by `vaultSet` on Save, never per key), so the keys are the same on every device; only what differs from the defaults is kept. One handler reads every key at the window; a key typed in a field is the field's unless it holds Ctrl, Alt or ⌘. A key is written as react-doc writes its keys (`ctrl+shift+f`, the place of the key on the keyboard), shown as the system writes it (`⌥Q` on a Mac).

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

The panel of the package `public-link` (`PublicLinkPanel`) over the links of the vault shown (`vaultLinkApiBuild` of `obsidian-api.js`): a link gives reading the vault always (fixed: its tile cannot be switched off), and **edit** (moving and renaming its files) where its owner chooses it. Edit is offered only while the vault is editable; a link without it reads an editable vault only, and a link with it changes nothing while the vault is read only. Its address is the address of the portal Shared with `?link={serviceId}.{token}`: the page `SharedUrl` of the package config names ([Config](#config)), else the portal Shared of this page.

## The portal Shared

One vault as a public link opens it, for whoever holds it: no account, no sign-in. It is the reading of the portal Vault (`VaultReader`), driven through the public api `linkCall { token, api, params }` (`transportLinkBuild`), which answers the reading apis for the vault of the link, and moving its files where the link gives edit and the vault is editable (the same dialog as the portal Vault). No vault is chosen, the keys of the vault are read, not changed, nothing is kept in the browser but the widths of the panels. Every refusal is said in words: a link revoked, a link whose time has passed, an address that holds no key.

## The stores and the api

```text
comp-mdx/vault/obsidian-api.js     THE ONE PLACE the api names are written: obsidianApiBuild(transport),
                                   transportAccountBuild (the instance of the account), transportLinkBuild
                                   (linkCall), vaultLinkApiBuild (the link api public-link takes)
comp-mdx/vault/VaultStore.js       the reader: the vault, the tree, the tabs, an entry per file, the panels,
                                   the Quick Switcher, search, the keys
comp-mdx/vault/VaultMoveStore.js   moving a file: its dialog, the folders found, the dry run, the move watched
comp-mdx/manage/ManageStore.js     the space, the place shown, what an agent said, writes, dialogs, the
                                   questionnaire of a vault
pure, tested (node --test)         vault-format.js, vault-nav.js, vault-tree.js, vault-hotkey.js,
                                   vault-markdown.js, vault-move.js, vault-tab-history.js, manage-format.js;
                                   VaultMoveStore.js with a made-up service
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
| `package-link.mjs` | the packages a page names that react-doc's `package/` folder does not hold, as links in `generated/package-link/` |
| `obsidian-page.mjs` | THE page of a deployment: entry, `service.yaml` naming the backend service subsystem of the deployment with its auth provider, the objects Account and Space (ids kept in `../page-id.yaml`), `README.md`, `account.md` |
| `page-create.mjs`, `site-dev.mjs` | that page made in `generated/site-page` and served against the deployed backend (`launch-dev aws-obsidian-remote`, 45253) |
| `product-page.mjs` | that page made for the product (`--shared-url`: the placement of the portal Shared) |

## The product

`../../product.yaml`: the product **Obsidian Remote** of the remote backend (`launch-dev product obsidian-remote push|make|upgrade`), opening the portal Vault, for whoever holds the role `product-obsidian-remote` (given by the sign-up policy `obsidian-remote`); and a second placement showing the portal Shared to anybody, where public links send their holders (its address kept as `state.sharedUrl` of `product.0.yaml`, and handed to the page as `--shared-url`).

## Tests

```sh
npm test        # the pure modules: node --test
```
