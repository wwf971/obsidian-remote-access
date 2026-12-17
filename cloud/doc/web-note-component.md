<!-- The components of notes in web-note: where a component comes from, what a component registry is, how a vault picks packages, how a page loads them, how a package is published. The contract of a component and the format of a package are Yamd's: @Yamd/code-mirror/doc/comp-package.md. Parent: web-note.md. -->

# Components and their registry

A note is MDX, so it may hold components: `<Callout type="info">…</Callout>`, a table, a formula. The page draws a component only when it knows it. This document says where the components of a vault come from.

```text
 Yamd                                         the cloud                         a page
┌──────────────────────────────┐   publish   ┌──────────────────────┐   pick   ┌──────────────────────┐
│ the live editor              │────────────►│ a component registry │◄─────────│ a vault: the packages│
│  built-in components         │  a package  │  packages, each with │          │ it picked            │
│   (formula, table, code)     │  built into │  its versions        │   load   │                      │
│ mdx-comp-packages/           │  one module │  (rows + objects)    │─────────►│ the editor, with the │
│  callout/  media/  …         │             └──────────────────────┘          │ built-in components  │
│  each a package of components│                                               │ and the picked ones  │
└──────────────────────────────┘                                               └──────────────────────┘
```

## Three places a component comes from

| where | which components | how the page gets them |
| --- | --- | --- |
| **the editor itself** | the formula, the table, the code block | they are part of the editor: always there, never picked |
| **a component registry** | the packages published to it | the vault picks packages; the page loads their modules from the cloud when the vault is opened |
| **the page** | components the package `web-note` writes for its own needs (a link to a note, a picture of the vault) | part of the page's own code |

## The contract of a component

A component follows the contract of the live editor: it is given `{ data, config, onEvent }`, keeps no copy of its data, and declares how it stands in the text (`layout`), the ways it is **displayed** (`viewList`: a code block as a card, as plain lines, or as an icon that opens it), the ways it is **edited** (`editModeList`), its properties (`propDefineList`) and its name in the slash menu. All of it is specified in `@Yamd/code-mirror/doc/comp-package.md` and `@Yamd/code-mirror/doc/mdx.md`; nothing of it is defined here.

## A package

A package is a folder of `@Yamd/code-mirror/mdx-comp-packages/`: its declaration (`comp-package.yaml`), the code of its components, their document. It is used in two ways:

- **linked**: a page that is built with the package imports its code, like any module;
- **published**: the package is built into one module and one stylesheet with a **manifest**, and kept by a registry. A page that never saw its code loads it by address.

The manifest is what a registry keeps of one version, and all a page reads before loading it:

```text
manifest.json
  formatVersion    1
  name, version    callout, 1.0.0
  label, says      how a list shows the package
  hostApiVersion   the version of the editor's api for components it was built against
  compList         [{ name, label, says, layout, viewList, editModeList, propDefineList, slashName }]
  fileList         [{ name, role: module | style, size, hash }]      hash: sha256 of the file
```

The module does not carry React or the editor: it asks the page for them when it is loaded, so every component of a page shares one React and one editor (`@Yamd/code-mirror/doc/comp-package.md#a-published-package`).

## A registry

A registry is a named set of published packages. It is kept by the provider of web-note: rows in its table (`r#{registryId}`), files in its bucket (`registry/{registryId}/…`) (`web-note-data.md#the-table`).

- **The registry of the deployment** (`system`) is the one registry for now. Every account may read it. It is written by whoever operates the deployment, with `backend_aws/registry_publish.py`: no api of a page writes it.
- **A version, once published, does not change.** A package changed is published as a new version. A version may be withdrawn: its files are removed, a vault that picked it is told that it is gone, and its number is never used again.
- **A version is listed only when its files are what its manifest says**: the provider reads each file back from the bucket and compares its size and its sha256.
- Registries of an account's own are planned ([Not built yet](web-note.md#not-built-yet)).

## A vault picks packages

Which packages a vault uses is a setting of the vault (`setting.compPickList`), so it is versioned and logged like every change of the vault:

```yaml
compPickList:
  - { registryId: system, name: callout, version: latest }
  - { registryId: system, name: media, version: 1.2.0 }
```

`latest` follows the registry; a number stays at that version. The page offers the packages of every registry the account may read, each with its components, and a switch.

## A page loads them

```text
the vault is opened
  -> vaultCompGet { vaultId }              the picked packages: each its manifest, and a signed address of each file
     a pick whose package is gone says so (problem) and the others are answered
  -> for each package: its module fetched, its sha256 compared with the manifest, then imported
  -> the components of all of them, with the built-in ones, become the components of the editor
     (a component of a picked package named like a built-in one replaces it)
  -> a package that cannot be loaded is said in the status line; its components are drawn as their source
```

A component of a registry is code that runs in the page. So a registry is only as trustworthy as who may publish to it: the registry of the deployment is written by its operator alone, and the hash of the manifest makes sure the page runs the file that was published. Whoever opens a note by a public link runs the components its vault picked.

## Publishing

```sh
# in Yamd: build one package (or all) into dist/, each with its manifest
node code-mirror/mdx-comp-packages/script/package-build.mjs callout

# here: publish what was built to the registry of the deployment
cd cloud/backend_aws && python3 registry_publish.py --package-dir /path/to/built/callout
```

`registry_publish.py` asks the provider by invoking its function, as whoever may invoke it (the deploy user): the version is announced with its manifest, the provider answers where each file is PUT, the files are uploaded, and the provider reads them back, compares each with the size and the sha256 of the manifest, and lists the version. `--package-dir` takes a built package or a folder of them, and may be given several times; `--list` shows the registry; `--withdraw NAME VERSION` takes a version out. On one machine (`local_serve.py --seed`) the built packages of `--package-dir` are published into the registry in memory when the stack starts, and the seeded vault picks each of them.
