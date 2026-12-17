import { useEffect, useRef, useState } from 'react';
import { observer } from 'mobx-react-lite';
import { ArrowLeft, ArrowRight, FilePlus, Files, FolderInput, Keyboard, PanelLeft, PanelRight, RefreshCw, Search } from 'lucide-react';
import {
	Box, Button, ButtonBase, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, InputBase, MenuItem, ScopedCssBaseline, Select, ThemeProvider,
	ToggleButton, ToggleButtonGroup, Tooltip, Typography,
} from '@wwf971/react-comp-misc/mui/material.js';
import { ActionButton, WhyDisabled } from '@wwf971/react-comp-misc/mui';
import { DeskBar, DeskBarDivider, DeskBarSpace } from '@wwf971/react-comp-misc/mui/desk';
import { HotkeyTable } from '@wwf971/react-comp-misc/mui/HotkeyTable.jsx';
import { hotkeyHasClash } from '@wwf971/react-comp-misc/mui/hotkey-table.js';
import { PanelSplit } from '@wwf971/react-comp-misc/mui/PanelSplit.jsx';
import { PointMenu } from '@wwf971/react-comp-misc/mui/MenuBar.jsx';
import { StatusBar } from '@wwf971/react-comp-misc/mui/StatusBar.jsx';
import { TabStrip } from '@wwf971/react-comp-misc/mui/TabStrip.jsx';
import { themeOfMode, usePageMode } from '@wwf971/react-comp-misc/mui/theme.js';
import { countTextOf, filePathShownOf, scanSaysOf } from './vault-format.js';
import { commandKeyLabelOf, keyCanonical, keyOfEvent, labelOf, platformIsMac, rowListBuild, KEY_COUNT } from './vault-hotkey.js';
import { EditDialogs, EditHead } from './VaultEdit.jsx';
import { VaultEntry } from './VaultNote.jsx';
import { MoveDialog, moveStatusCellOf } from './VaultMove.jsx';
import { SearchHit, VaultSearch, VaultSide, VaultTree } from './VaultPanel.jsx';
import { LEFT_FILES, LEFT_SEARCH, LEFT_WIDTH_DEFAULT, RIGHT_WIDTH_DEFAULT } from './VaultStore.js';
import './Vault.css';

// A vault read as Obsidian shows one (../../doc/README.md#the-portal-vault), for the portals Vault
// and Shared: they hand the store (the account's, or a link's) and what stands at the two ends of
// the bar.
//
//   ┌ bar ─ [switcher] [▯] vault ▾  ← →  [⌕ Open a note…  Ctrl+Q]       [keys] [▯] [the caller's] ┐
//   ├ files | search ─────┬ tabs of the notes open ──────────────────────┬ backlinks | outgoing | outline ┤
//   │ the file tree,      │ the bar of the tab: ← → its path … Reading | │ of the note shown              │
//   │ a folder read when  │ Editing, Save. then the note: its name, its  │                                │
//   │ it is opened        │ text with its links, read or written         │                                │
//   ├─────────────────────┴──────────────────────────────────────────────┴────────────────────────────────┤
//   │ the vault · its scan · its agent · what was last said                                     [↻]       │
//   └──────────────────────────────────────────────────────────────────────────────────────────────────────┘
//
// One handler of keys for the whole portal (store.keyDown, by the table of vault-hotkey.js); a key
// typed in a field is the field's unless it holds Ctrl, Alt or ⌘.

const NARROW_WIDTH = 900;

// the frame: the theme of the page's mode, the window the portal's own
export function VaultShell({ className = '', children }) {
	const mode = usePageMode();
	useEffect(() => {
		const before = document.body.style.overflow;
		document.body.style.overflow = 'hidden';
		return () => { document.body.style.overflow = before; };
	}, []);
	return (
		<ThemeProvider theme={themeOfMode(mode)}>
			<ScopedCssBaseline className={`desk-kit not-prose obr${className ? ` ${className}` : ''}`}>{children}</ScopedCssBaseline>
		</ThemeProvider>
	);
}

function targetIsText(target) {
	if (!(target instanceof Element)) return false;
	return target.closest('input, textarea, select, [contenteditable=""], [contenteditable="true"]') !== null;
}

// whether the keyboard is in the text of a note being edited
function targetIsNoteTyped(target) {
	if (!(target instanceof Element)) return false;
	return target.closest('.obr-live .lv-root[data-mode="edit"] .cm-content') !== null;
}

// the Quick Switcher: a part of a path typed, what holds it listed as it is typed
const QuickSwitcher = observer(function QuickSwitcher({ store, isMac }) {
	const { isOpen, query, hitList, index, state, source, message } = store.switcher;
	const listRef = useRef(null);
	useEffect(() => {
		listRef.current?.querySelector('[data-active]')?.scrollIntoView({ block: 'nearest' });
	}, [index, hitList]);
	if (!isOpen) return null;
	const onKeyDown = (event) => {
		if (event.nativeEvent.isComposing) return;
		if (event.key === 'ArrowDown') { event.preventDefault(); store.switcherStep(1); }
		else if (event.key === 'ArrowUp') { event.preventDefault(); store.switcherStep(-1); }
		else if (event.key === 'Enter') { event.preventDefault(); store.switcherChoose(undefined, { isNewTab: event.ctrlKey || event.metaKey }); }
	};
	const says = state === 'error' ? message
		: query.trim() === '' ? (hitList.length ? 'Opened lately' : 'Type a part of a path. Nothing was opened here yet.')
			: state === 'loading' && hitList.length === 0 ? 'Searching…'
				: hitList.length === 0 ? 'No note or file holds that in its path.' : '';
	return (
		<Dialog open onClose={store.switcherClose} maxWidth="sm" fullWidth aria-label="Quick Switcher" transitionDuration={0}
			sx={{ '& .MuiDialog-container': { alignItems: 'flex-start' } }} slotProps={{ paper: { className: 'obr-switcher', sx: { mt: '12vh' } } }}>
			<Box className="obr-switcher-field">
				<Search size={16} aria-hidden="true" />
				<InputBase autoFocus fullWidth value={query} placeholder="Open a note: type a part of its path" onChange={(event) => store.switcherQuerySet(event.target.value)} onKeyDown={onKeyDown}
					inputProps={{ 'aria-label': 'A part of the path of a note', spellCheck: false, autoComplete: 'off' }} />
				{state === 'loading' ? <CircularProgress size={14} /> : null}
			</Box>
			<Box className="obr-switcher-list" ref={listRef} role="listbox" aria-label="Notes and files found">
				{says ? <Typography variant="caption" color={state === 'error' ? 'error' : 'text.secondary'} sx={{ px: 1.5, py: 0.75, display: 'block' }}>{says}</Typography> : null}
				{hitList.map((hit, at) => (
					<SearchHit key={hit.file.fileId} hit={hit} isActive={at === index} onPointerMove={() => store.switcherIndexSet(at)}
						onOpen={(event) => store.switcherChoose(at, { isNewTab: event.ctrlKey || event.metaKey })} />
				))}
			</Box>
			<Box className="obr-switcher-foot">
				<span>↑ ↓ to choose</span><span>Enter to open</span><span>{isMac ? '⌘' : 'Ctrl'}+Enter in a new tab</span><span>Esc to close</span>
				{source === 'table' ? <span className="obr-switcher-away" title="The local agent of the vault is away: only paths that begin with what you type are found">agent away: beginnings of paths only</span> : null}
			</Box>
		</Dialog>
	);
});

// the keys of the portal: every command with its keys, changed and kept with the vault
const HotkeyDialog = observer(function HotkeyDialog({ store, isMac }) {
	const draft = store.hotkeyDraft;
	if (!draft) return null;
	const rowList = rowListBuild(draft);
	const isClash = hotkeyHasClash(rowList);
	const isWritable = store.isHotkeyWritable;
	const why = !isWritable ? (store.isLink ? 'A link reads the keys of the vault; whoever owns the vault changes them.' : 'No vault is open.')
		: isClash ? 'A key is given to two commands: change one of them first.'
			: !store.isHotkeyDirty ? 'Nothing was changed.' : '';
	return (
		<Dialog open onClose={(event, reason) => { if (reason !== 'backdropClick' || !store.isHotkeyDirty) store.hotkeyClose(); }} maxWidth="md" fullWidth aria-labelledby="obr-hotkey-title"
			slotProps={{ paper: { sx: { height: 'min(760px, calc(100% - 64px))' } } }}>
			<DialogTitle id="obr-hotkey-title">Keys</DialogTitle>
			<DialogContent dividers sx={{ borderBottom: 'none' }}>
				<HotkeyTable
					rowList={rowList} keyCount={KEY_COUNT} tableId="obsidian-remote-hotkey" isMac={isMac}
					keyOfEvent={keyOfEvent} labelOf={(key) => labelOf(key, isMac)} keyCanonical={keyCanonical}
					onKeyChange={isWritable ? store.hotkeyKeySet : undefined} onReset={isWritable ? store.hotkeyReset : undefined}
					intro={isWritable ? 'The keys are kept with the vault, so they are the same on every device you read it on.' : 'These are the keys of this vault.'}
				/>
			</DialogContent>
			<DialogActions sx={{ px: 3, py: 1.5, borderTop: 1, borderColor: 'divider' }}>
				{store.hotkeyState.message ? <Typography variant="body2" color="error" sx={{ mr: 'auto' }}>{store.hotkeyState.message}</Typography> : null}
				<Button variant="text" onClick={store.hotkeyClose}>{isWritable ? 'Cancel' : 'Close'}</Button>
				{isWritable ? <ActionButton variant="contained" disabled={Boolean(why) || store.hotkeyState.isSaving} disabledWhy={why || 'The keys are being saved.'} onClick={() => void store.hotkeySave()}>Save</ActionButton> : null}
			</DialogActions>
		</Dialog>
	);
});

const LEFT_MODE_LIST = [
	{ value: LEFT_FILES, label: 'Files', icon: Files },
	{ value: LEFT_SEARCH, label: 'Search', icon: Search },
];

const LeftPanel = observer(function LeftPanel({ store }) {
	return (
		<Box className="obr-left">
			<Box sx={{ p: 1, pb: 0.5, flex: 'none' }}>
				<ToggleButtonGroup size="small" exclusive fullWidth value={store.leftMode} onChange={(event, next) => { if (next) store.leftModeSet(next); }} aria-label="What the left panel shows">
					{LEFT_MODE_LIST.map((one) => <ToggleButton key={one.value} value={one.value} sx={{ height: '26px !important', gap: 0.75 }}><one.icon size={13} aria-hidden="true" />{one.label}</ToggleButton>)}
				</ToggleButtonGroup>
			</Box>
			{store.leftMode === LEFT_SEARCH ? <VaultSearch store={store} /> : <VaultTree store={store} />}
		</Box>
	);
});

// the bar of the tab shown, over its note (Obsidian's view header): Go back and Go forward in THIS tab,
// each greyed out saying why when there is nowhere to go, its menu (a right click) the notes it would
// pass; then where the note lies
const TabHead = observer(function TabHead({ store, isMac }) {
	const [menu, menuSet] = useState(null);
	const file = store.fileGet(store.fileIdActive);
	const entry = store.entryActive;
	const keyOf = (id) => commandKeyLabelOf(store.keyListByCommand, id, isMac);
	const arrowList = [
		{ side: 'back', id: 'navBack', words: 'Go back', icon: ArrowLeft, stepList: store.tabBackStepList, why: 'This tab showed no note before this one.' },
		{ side: 'forward', id: 'navForward', words: 'Go forward', icon: ArrowRight, stepList: store.tabForwardStepList, why: 'Nothing to go forward to: Go back first.' },
	];
	return (
		<div className="obr-tab-head">
			{arrowList.map(({ side, id, words, icon: Icon, stepList, why }) => {
				const isOff = stepList.length === 0;
				const tip = `${words}${keyOf(id) ? ` (${keyOf(id)})` : ''}${isOff ? '' : `: ${stepList[0].title}. A right click lists them all`}`;
				const button = (
					<IconButton size="small" aria-label={words} disabled={isOff} onClick={() => store.tabHistoryGo(side)}
						onContextMenu={(event) => { event.preventDefault(); if (!isOff) menuSet({ side, stepList, at: { x: event.clientX, y: event.clientY } }); }}>
						<Icon size={16} />
					</IconButton>
				);
				return isOff ? <WhyDisabled key={side} why={why}>{button}</WhyDisabled> : <Tooltip key={side} title={tip}>{button}</Tooltip>;
			})}
			<Typography variant="body2" color="text.secondary" noWrap className="obr-tab-head-path" title={file?.path ?? ''}>{file ? filePathShownOf(file) : ''}</Typography>
			<Box sx={{ flex: 1 }} />
			<EditHead store={store} fileId={store.fileIdActive} keyOf={keyOf} />
			{store.isMoveAllowed && file ? (
				<Tooltip title={`Move or rename${keyOf('fileMove') ? ` (${keyOf('fileMove')})` : ''}`}>
					<IconButton size="small" aria-label="Move or rename" onClick={() => store.moveOpen(store.fileIdActive)}><FolderInput size={16} /></IconButton>
				</Tooltip>
			) : null}
			{store.isRefreshAllowed ? (
				<Tooltip title={`Read again from the disk at home, with every picture and file it shows${keyOf('noteReload') ? ` (${keyOf('noteReload')})` : ''}`}>
					<span>
						<IconButton size="small" aria-label="Read again from the disk at home" disabled={Boolean(entry?.isRefreshing)} onClick={() => void store.entryRefresh(store.fileIdActive)}>
							{entry?.isRefreshing ? <CircularProgress size={14} /> : <RefreshCw size={16} />}
						</IconButton>
					</span>
				</Tooltip>
			) : null}
			{menu ? (
				<PointMenu at={menu.at} onClose={() => menuSet(null)} itemList={menu.stepList.map((step, index) => ({
					id: `${menu.side}-${index}`, label: step.title, act: () => store.tabHistoryGo(menu.side, index),
				}))} />
			) : null}
		</div>
	);
});

const CenterPanel = observer(function CenterPanel({ store, isMac }) {
	const [menu, menuSet] = useState(null);
	const tabList = store.tabList.map((tab) => ({ id: tab.tabId, label: store.tabTitleOf(tab), title: store.fileGet(tab.fileId)?.path }));
	const fileId = store.fileIdActive;
	return (
		<Box className="obr-center">
			{tabList.length > 0 ? (
				<TabStrip tabList={tabList} activeId={store.tabIdActive} label="The notes open" closeLabel="Close this tab"
					onActivate={store.tabActivate} onClose={store.tabClose} onReorder={store.tabReorder}
					onMenu={(id, at) => { if (id) menuSet({ id, at }); }} />
			) : null}
			{menu ? (
				<PointMenu at={menu.at} onClose={() => menuSet(null)} itemList={[
					{ id: 'close', label: 'Close', act: () => store.tabClose(menu.id) },
					{ id: 'others', label: 'Close the others', isDisabled: store.tabList.length < 2, disabledWhy: 'It is the only tab.', act: () => store.tabCloseOthers(menu.id) },
				]} />
			) : null}
			{fileId ? <TabHead store={store} isMac={isMac} /> : null}
			<Box className="obr-center-body">
				{fileId ? <VaultEntry key={fileId} store={store} fileId={fileId} /> : (
					<div className="obr-stage-wait">
						<Typography variant="subtitle1">No note is open</Typography>
						<Typography variant="body2" color="text.secondary">Choose one in the files at the left, or open the Quick Switcher.</Typography>
						<Box sx={{ display: 'flex', gap: 1 }}>
							<Button variant="outlined" size="small" startIcon={<Search size={14} />} onClick={store.switcherOpen}>Open a note…</Button>
							{store.isEditAllowed ? <Button variant="outlined" size="small" startIcon={<FilePlus size={14} />} onClick={() => store.createOpen('note')}>New note…</Button> : null}
						</Box>
					</div>
				)}
			</Box>
		</Box>
	);
});

const Status = observer(function Status({ store }) {
	const vault = store.vault;
	const scanSays = scanSaysOf(store.scan);
	const count = vault?.state?.count;
	const cellList = [
		{ id: 'vault', text: vault?.name ?? '', title: 'The vault shown' },
		...(count ? [{ id: 'count', text: `${countTextOf(count.note)} notes · ${countTextOf(count.link)} links`, title: `${countTextOf(count.file)} files in ${countTextOf(count.dir)} folders; ${countTextOf(count.linkUnresolved)} links lead to nothing yet` }] : []),
		{ id: 'scan', text: scanSays.isRunning ? `${scanSays.label}${scanSays.detail ? `: ${scanSays.detail}` : ''}` : scanSays.label, title: scanSays.detail || 'When the local agent last looked at the vault', tone: scanSays.isFailed ? 'error' : scanSays.isRunning ? 'info' : undefined },
		...(store.isLink ? [] : [{
			id: 'agent', text: store.isAgentOnline ? 'Agent online' : 'Agent away', tone: store.isAgentOnline ? undefined : 'warning',
			title: store.isAgentOnline ? 'The local agent of this vault answers: search and files work' : 'The local agent of this vault is away: notes are read from what it last wrote; search inside notes and files that are no note wait for it',
		}]),
		...(store.move.job ? [moveStatusCellOf(store.move)] : []),
		{ id: 'notice', text: store.notice.text, isGrow: true, tone: store.notice.isError ? 'error' : undefined, title: store.notice.text },
	];
	return (
		<StatusBar label="The state of the vault" cellList={cellList} end={(
			<Tooltip title="Read the vault again: its state, its files, the note shown">
				<IconButton size="small" aria-label="Read the vault again" onClick={() => void store.refresh()} sx={{ p: 0.25 }}>
					{store.isStateReading ? <CircularProgress size={12} /> : <RefreshCw size={12} />}
				</IconButton>
			</Tooltip>
		)} />
	);
});

export const VaultReader = observer(function VaultReader({ store, barLeading = null, barTrailing = null, access = null }) {
	const hostRef = useRef(null);
	const [width, widthSet] = useState(1280);
	const isMac = platformIsMac();
	// ONE handler of keys for the portal, at the window, before the page's own: a key it takes is not
	// handed on (the page binds alt+left too)
	useEffect(() => {
		const onKeyDown = (event) => {
			// a dialog of the portal has the keyboard (the Quick Switcher answers its own keys)
			store.keyDown(event, { isTextFocused: targetIsText(event.target), isNoteTyped: targetIsNoteTyped(event.target), isMac });
		};
		window.addEventListener('keydown', onKeyDown, true);
		return () => window.removeEventListener('keydown', onKeyDown, true);
	}, [store, isMac]);
	useEffect(() => {
		const host = hostRef.current;
		if (!host || typeof ResizeObserver === 'undefined') return undefined;
		const observerOf = new ResizeObserver((entryList) => widthSet(entryList[0].contentRect.width));
		observerOf.observe(host);
		return () => observerOf.disconnect();
	}, []);
	const isNarrow = width < NARROW_WIDTH;
	const keyOf = (id) => commandKeyLabelOf(store.keyListByCommand, id, isMac);
	const tip = (words, id) => (keyOf(id) ? `${words} (${keyOf(id)})` : words);
	const isLeftShown = store.isLeftOpen;
	const isRightShown = store.isRightOpen && !isNarrow;

	const center = <CenterPanel store={store} isMac={isMac} />;
	const centerRight = isRightShown ? (
		<PanelSplit direction="row" first={center} second={<VaultSide store={store} />} sizeOf="second" size={store.rightWidth} onSizeChange={store.rightWidthSet}
			sizeMin={200} sizeMax={520} otherMin={320} sizeDefault={RIGHT_WIDTH_DEFAULT} label="Resize the panel of links" sx={{ flex: '1 1 auto', minWidth: 0 }} />
	) : center;
	const body = access ?? (isLeftShown ? (
		<PanelSplit direction="row" first={<LeftPanel store={store} />} second={centerRight} sizeOf="first" size={isNarrow ? Math.min(store.leftWidth, 260) : store.leftWidth} onSizeChange={store.leftWidthSet}
			sizeMin={180} sizeMax={560} otherMin={300} sizeDefault={LEFT_WIDTH_DEFAULT} label="Resize the panel of files" sx={{ flex: '1 1 auto', minHeight: 0 }} />
	) : <Box sx={{ display: 'flex', flex: '1 1 auto', minHeight: 0 }}>{centerRight}</Box>);

	return (
		<VaultShell>
			<Box ref={hostRef} sx={{ display: 'flex', flexDirection: 'column', height: '100%', minHeight: 0 }}>
				<DeskBar label="The vault">
					{barLeading}
					{barLeading ? <DeskBarDivider /> : null}
					<Tooltip title={tip(isLeftShown ? 'Hide the files' : 'Show the files', 'sideLeftToggle')}>
						<IconButton size="small" aria-label="Show or hide the files" aria-pressed={isLeftShown} onClick={store.leftToggle}><PanelLeft size={16} /></IconButton>
					</Tooltip>
					{!store.isLink && store.vaultList.length > 1 ? (
						<Select size="small" value={store.vaultId} onChange={(event) => store.vaultChoose(event.target.value)} aria-label="The vault shown" sx={{ maxWidth: 220, fontSize: 13, fontWeight: 600 }}>
							{store.vaultList.map((one) => <MenuItem key={one.vaultId} value={one.vaultId}>{one.name}</MenuItem>)}
						</Select>
					) : <Typography variant="subtitle2" noWrap sx={{ maxWidth: 220 }}>{store.vault?.name ?? ''}</Typography>}
					<ButtonBase className="obr-switcher-button desk-kit-find" disabled={!store.vaultId} onClick={store.switcherOpen} aria-label="Quick Switcher: open a note by a part of its path">
						<Search size={14} aria-hidden="true" /><span className="obr-switcher-button-words">Open a note…</span>{keyOf('quickSwitcher') ? <kbd>{keyOf('quickSwitcher')}</kbd> : null}
					</ButtonBase>
					{store.isEditAllowed ? (
						<Tooltip title={tip('New note', 'noteNew')}>
							<IconButton size="small" aria-label="New note" onClick={() => store.createOpen('note')}><FilePlus size={16} /></IconButton>
						</Tooltip>
					) : null}
					<DeskBarSpace />
					<Tooltip title={tip('Keys', 'hotkeyOpen')}><IconButton size="small" aria-label="Keys" disabled={!store.vaultId} onClick={store.hotkeyOpen}><Keyboard size={16} /></IconButton></Tooltip>
					{isNarrow ? null : (
						<Tooltip title={tip(store.isRightOpen ? 'Hide the links' : 'Show the links', 'sideRightToggle')}>
							<IconButton size="small" aria-label="Show or hide the links" aria-pressed={store.isRightOpen} onClick={store.rightToggle}><PanelRight size={16} /></IconButton>
						</Tooltip>
					)}
					{barTrailing}
				</DeskBar>
				{body}
				{access ? null : <Status store={store} />}
			</Box>
			<QuickSwitcher store={store} isMac={isMac} />
			<HotkeyDialog store={store} isMac={isMac} />
			<MoveDialog store={store} />
			<EditDialogs store={store} />
		</VaultShell>
	);
});

// what stands in the place of the vault while there is none to show: why, and what to do
export function VaultAccess({ title, says, isError = false, children }) {
	return (
		<div className="obr-stage-wait obr-access">
			<Typography variant="subtitle1" color={isError ? 'error' : undefined}>{title}</Typography>
			{says ? <Typography variant="body2" color="text.secondary" sx={{ maxWidth: 520, textAlign: 'center' }}>{says}</Typography> : null}
			{children}
		</div>
	);
}
