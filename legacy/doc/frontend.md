
# Frontend

Architecture follows `project/ai-skills/app-dev/references/frontend-design.md`: MobX store is source of truth; render components read store data; network I/O goes through store methods.

Stack: Vite + React + MobX + `@wwf971/react-comp-misc`.

# MobX Store Design

## Store split

| Store | Role |
|---|---|
| `authStore` | login token, username, permission |
| `serviceStore` | backend service endpoints (database, later elasticsearch, file-access-smb) |
| `vaultStore` | per-vault cached tree and object data, keyed by `vaultId` |
| `tabStore` | main panel tab instance data, keyed by pseudo tab id |
| `uiStore` | UI-only state (test panel open, selected test item) |
| `appStore` | bootstrap after login |

Components do not call `fetch` directly. They call store methods or pass store callbacks to data-driven components.

## Data format conventions

Entity ids (`vaultId`, `objId`, `tagId`, `taskId`) are 12-char strings (`0-9`, `a-z`). See `project/ai-skills/app-dev/references/id-format.md`.

Naming: noun first (`endpointKeyCurrent`, `databaseItems`, `isTestPanelOpen`). See `project/ai-skills/app-dev/references/naming.md`.

### serviceStore.databaseItems

Each item:

```json
{
  "key": "local",
  "label": "local",
  "host": "127.0.0.1",
  "port": 5432,
  "databaseName": "obsidian_access_smb",
  "isConnected": true,
  "isInError": false,
  "isCurrent": true,
  "errorMessage": ""
}
```

Loaded from `GET /database/presets`. Updated by test/switch APIs.

### vaultStore (planned)

Per `vaultId`:

- folder tree cache from `POST /obj/list` results
- object detail cache from `GET /obj/get/<objId>`
- search result cache from `POST /search/query`

Most data is filled from prior HTTP responses and WebSocket refresh hints (`doc/task_and_event.md`), not active polling.

### tabStore (planned)

Per tab pseudo id:

- tab type (`note`, `asset`, ...)
- bound `objId`
- scroll position and editor-local UI state

# Main Layout

Layout is similar to `project/2026/file-access-smb`: header on top, body below.

```text
+--------------------------------------------------+
| Header                                           |
+----------+---------------------------------------+
| Side     | Main panel                            |
| panel    |  [tab] [tab] [tab]                    |
| (tree)   |  active tab content                   |
+----------+---------------------------------------+
```

## Header

Top bar across full width. Shows app title and buttons such as **test panel**. Database endpoint switcher can also live here later (same `serviceStore` + `DbSwitcher` as test item).

## Side Panel

Left file tree for the selected vault. Lists folders and files from cached vault data. Not implemented yet (placeholder).

## Main Panel

Right area. Top row uses `TabsOnTop` from `@wwf971/react-comp-misc`. Each tab is one markdown note or asset view. Only a welcome placeholder tab exists now.

# Test Panel

Opened from Header **test panel** button. Replaces main layout while open.

Style follows `project/2025/react-comp-misc` dev test page: left list of test items, right panel runs one item.

Test items use the same MobX stores as the main app.

Each test item file: `frontend/src/test-items/{test-index}-{test-name}.tsx`. Registry: `frontend/src/test-items/testRegistry.ts`.

| Item | File | What it tests |
|---|---|---|
| 0a database endpoint cards | `0a-database-endpoint-cards.tsx` | `serviceStore` + `DbSwitcher` + `/database/*` APIs |

# Major components

| Component | Path | Role |
|---|---|---|
| `App` | `src/App.tsx` | login gate, layout switch |
| `Header` | `src/layout/Header.tsx` | top bar |
| `SidePanel` | `src/layout/SidePanel.tsx` | vault tree placeholder |
| `MainPanel` | `src/layout/MainPanel.tsx` | `TabsOnTop` shell |
| `TestPanel` | `src/layout/TestPanel.tsx` | test item host |
| `DbSwitcher` | `src/comp-custom/DbSwitcher.tsx` | database endpoint dropdown + cards |

# Folder layout

```text
frontend/src/
  store/
  auth/
  layout/
  comp-custom/
  test-items/
```
