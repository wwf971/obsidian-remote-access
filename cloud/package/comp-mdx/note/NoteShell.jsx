import { useEffect, useMemo, useRef, useState } from 'react';
import { observer } from 'mobx-react-lite';
import { FilePlus, ListTree, Network, PanelLeft, Plus, RefreshCw, Search, Settings2, Tag, Trash2 } from 'lucide-react';
import {
	Box, Button, ButtonBase, CircularProgress, IconButton, MenuItem, ScopedCssBaseline, Select, ThemeProvider, ToggleButton, ToggleButtonGroup, Tooltip, Typography,
} from '@wwf971/react-comp-misc/mui/material.js';
import { DeskBar, DeskBarDivider, DeskBarSpace } from '@wwf971/react-comp-misc/mui/desk';
import { PanelSplit } from '@wwf971/react-comp-misc/mui/PanelSplit.jsx';
import { PointMenu } from '@wwf971/react-comp-misc/mui/MenuBar.jsx';
import { StatusBar } from '@wwf971/react-comp-misc/mui/StatusBar.jsx';
import { TabStrip } from '@wwf971/react-comp-misc/mui/TabStrip.jsx';
import { themeOfMode, usePageMode } from '@wwf971/react-comp-misc/mui/theme.js';
import { KIND_NOTE, KIND_TOPIC } from './note-format.js';
import { noteLiveConfigBuild } from './note-live.js';
import { KindIcon } from './NoteBlocks.jsx';
import { NoteDialogs, QuickOpen } from './NoteDialogs.jsx';
import { EntryHead, NoteEntry } from './NoteEntry.jsx';
import { GraphView } from './NoteGraph.jsx';
import { LEFT_WIDTH_DEFAULT, TAB_KIND_BROWSE, VIEW_EXPLORER, VIEW_GRAPH } from './NoteStore.js';
import { TopicPage, TopicTree } from './NoteTopic.jsx';
import './Note.css';

// The portal Notes as it is drawn (../../doc/README.md#the-portal-notes), and the frame the portal
// Shared draws one note in.
//
//   ┌ bar ─ [switcher] [▯] vault ▾ [⌕ Open…  Ctrl+Q] [+note] [+topic]      Explorer | Graph  [trash] [⚙] [the caller's] ┐
//   ├ the topics ─────────┬ [the topic one is in] [note] [note] …                                                    ┤
//   │ a tree; Trash at    │ the first tab is the browser of topics, drawn by the view chosen (Explorer: the topic,    │
//   │ its end             │ what it is and what it holds; Graph: what is around it); every other tab is a note        │
//   ├─────────────────────┴────────────────────────────────────────────────────────────────────────────────────────────┤
//   │ the vault · the event it is at · what was last said                                                      [↻]    │
//   └──────────────────────────────────────────────────────────────────────────────────────────────────────────────────┘

// THE VIEWS of the browser of topics: how the things gathered under a topic are walked. A view is
// { id, label, icon, says, Comp }: Comp is given the store and draws the topic one is in
// (store.topicId) its own way; going somewhere is store.topicOpen / store.noteOpen. A new view is
// one more entry here (../../doc/README.md#adding-a-view).
export const VIEW_LIST = Object.freeze([
	{ id: VIEW_EXPLORER, label: 'Explorer', icon: ListTree, says: 'The topic one is in: what it is, and what it holds, in its order', Comp: TopicPage },
	{ id: VIEW_GRAPH, label: 'Graph', icon: Network, says: 'What is around the topic one is in, joined by lines', Comp: GraphView },
]);

const NARROW_WIDTH = 860;

// the frame: the theme of the page's mode, the window the portal's own
export function NoteShell({ children }) {
	const mode = usePageMode();
	useEffect(() => {
		const before = document.body.style.overflow;
		document.body.style.overflow = 'hidden';
		return () => { document.body.style.overflow = before; };
	}, []);
	return (
		<ThemeProvider theme={themeOfMode(mode)}>
			<ScopedCssBaseline className="desk-kit not-prose wn" data-mode={mode}>{children}</ScopedCssBaseline>
		</ThemeProvider>
	);
}

// what stands in the place of the vault while there is none to show: why, and what to do
export function NoteAccess({ title, says, isError = false, children }) {
	return (
		<div className="wn-stage wn-access">
			<Typography variant="subtitle1" color={isError ? 'error' : undefined}>{title}</Typography>
			{says ? <Typography variant="body2" color="text.secondary" sx={{ maxWidth: 520, textAlign: 'center' }}>{says}</Typography> : null}
			{children}
		</div>
	);
}

function targetIsText(target) {
	if (!(target instanceof Element)) return false;
	return target.closest('input, textarea, select, [contenteditable=""], [contenteditable="true"]') !== null;
}

// the editor of the notes of the vault: its config is made anew only when the components of the
// vault change (a new config makes a new editor), and asks the store for what it needs
export function useNoteLiveConfig(store) {
	const comp = store.comp;
	return useMemo(() => noteLiveConfigBuild({
		loadedList: comp.loadedList,
		host: {
			assetUrlGet: (src) => store.assetUrlGet(src),
			pictureRemoveConfirm: (picture) => store.pictureRemoveAsk(picture),
			...(store.isLink ? {} : {
				searchRun: async (query) => {
					const found = await store.searchRun(query);
					return { ...found, hitList: found.hitList.map((hit) => ({ ...hit, where: store.nodeInfoGet(hit.node.containerId)?.name ?? '' })) };
				},
			}),
		},
	}), [store, comp]);
}

const Status = observer(function Status({ store }) {
	const cellList = [
		{ id: 'vault', text: store.vault?.name ?? '', title: 'The vault shown' },
		{ id: 'seq', text: `event #${store.seq}`, title: 'The number of the last event of the vault this page knows. Every change of a vault is one event, in one order' },
		...(store.comp.state === 'loading' ? [{ id: 'comp', text: 'Loading the components…', tone: 'info' }] : []),
		...(store.comp.problemList.length ? [{ id: 'comp', text: `${store.comp.problemList.length} component package${store.comp.problemList.length === 1 ? '' : 's'} not loaded`, title: store.comp.problemList.join('\n'), tone: 'warning' }] : []),
		...(store.draftIdList.length ? [{ id: 'draft', text: `${store.draftIdList.length} not saved`, title: 'Notes of this vault with something typed and not saved, kept in this browser. Open one to go on.', isMarked: true }] : []),
		{ id: 'notice', text: store.notice.text, isGrow: true, tone: store.notice.isError ? 'error' : undefined, title: store.notice.text },
	];
	return (
		<StatusBar label="The state of the vault" cellList={cellList} end={(
			<Tooltip title="Read the vault again">
				<IconButton size="small" aria-label="Read the vault again" onClick={() => void store.refresh()} sx={{ p: 0.25 }}><RefreshCw size={12} /></IconButton>
			</Tooltip>
		)} />
	);
});

const Center = observer(function Center({ store, liveConfig, sharedUrlGet }) {
	const [menu, menuSet] = useState(null);
	const view = VIEW_LIST.find((one) => one.id === store.view) ?? VIEW_LIST[0];
	// one line of tabs: a browser of topics (at a topic of its own) or a note, each closed by its cross
	const ViewIcon = useMemo(() => function ViewIcon() { return <view.icon size={14} aria-hidden="true" />; }, [view]);
	const tabList = store.tabList.map((tab) => {
		if (tab.kind === TAB_KIND_BROWSE) {
			const name = tab.topicId === store.vaultId ? store.vault?.name ?? 'Topics' : store.nodeInfoGet(tab.topicId)?.name ?? 'Topics';
			return { id: tab.tabId, label: name, title: `${view.label}: ${name}`, Icon: ViewIcon };
		}
		const entry = store.entryById[tab.noteId];
		return { id: tab.tabId, label: entry?.draft?.name ?? entry?.node?.name ?? '…', title: entry?.node?.name, isMarked: store.isDirtyOf(entry) };
	});
	const noteId = store.noteIdActive;
	const isBrowse = store.isBrowseActive;
	const tabNew = (
		<Tooltip title="New tab: the topics, from the top of the vault">
			<IconButton size="small" aria-label="New tab" onClick={() => store.tabNew()} sx={{ p: 0.25, borderRadius: '4px' }}><Plus size={15} /></IconButton>
		</Tooltip>
	);
	return (
		<Box className="wn-center">
			<div className="wn-tabs">
				<TabStrip tabList={tabList} activeId={store.tabIdActive} label="The tabs open" closeLabel="Close this tab"
					onActivate={store.tabActivate} onClose={store.tabClose} onReorder={store.tabReorder} after={tabNew}
					onMenu={(id, at) => { if (id) menuSet({ id, at }); }} />
			</div>
			{menu ? (
				<PointMenu at={menu.at} onClose={() => menuSet(null)} itemList={[
					{ id: 'close', label: 'Close', act: () => store.tabClose(menu.id) },
					{ id: 'others', label: 'Close the others', isDisabled: store.tabList.length < 2, disabledWhy: 'It is the only tab open.', act: () => { for (const tab of [...store.tabList]) if (tab.tabId !== menu.id) store.tabClose(tab.tabId); store.tabActivate(menu.id); } },
				]} />
			) : null}
			{noteId ? <EntryHead store={store} noteId={noteId} sharedUrlGet={sharedUrlGet} /> : null}
			<Box className="wn-center-body">
				{isBrowse ? <view.Comp store={store} />
					: noteId ? <NoteEntry key={noteId} store={store} noteId={noteId} liveConfig={liveConfig} />
						: (
							<div className="wn-stage">
								<Typography variant="body2" color="text.secondary">No tab is open.</Typography>
								<span className="wn-kind-row">
									<Button size="small" variant="outlined" startIcon={<Plus size={14} />} onClick={() => store.tabNew()}>New tab</Button>
									<Button size="small" variant="outlined" startIcon={<Search size={14} />} onClick={() => store.quickOpen()}>Open a note…</Button>
								</span>
							</div>
						)}
			</Box>
		</Box>
	);
});

// the portal Notes: the vaults of the account, one of them open
export const NoteApp = observer(function NoteApp({ store, barLeading = null, barTrailing = null, access = null, sharedUrlGet }) {
	const hostRef = useRef(null);
	const [width, widthSet] = useState(1280);
	const liveConfig = useNoteLiveConfig(store);
	useEffect(() => {
		const onKeyDown = (event) => store.keyDown(event, { isTextFocused: targetIsText(event.target) });
		window.addEventListener('keydown', onKeyDown, true);
		// what changed elsewhere is looked for when the window is shown again
		const onShown = () => { if (document.visibilityState === 'visible') { store.clockTick(); void store.changeLook(); } };
		document.addEventListener('visibilitychange', onShown);
		window.addEventListener('focus', onShown);
		const onLeave = () => { void store.draftKeepAll(); };
		window.addEventListener('pagehide', onLeave);
		return () => {
			window.removeEventListener('keydown', onKeyDown, true);
			document.removeEventListener('visibilitychange', onShown);
			window.removeEventListener('focus', onShown);
			window.removeEventListener('pagehide', onLeave);
		};
	}, [store]);
	useEffect(() => {
		const host = hostRef.current;
		if (!host || typeof ResizeObserver === 'undefined') return undefined;
		const observerOf = new ResizeObserver((entryList) => widthSet(entryList[0].contentRect.width));
		observerOf.observe(host);
		return () => observerOf.disconnect();
	}, []);
	const isNarrow = width < NARROW_WIDTH;
	const isReady = !access && Boolean(store.vaultId);
	const center = <Center store={store} liveConfig={liveConfig} sharedUrlGet={sharedUrlGet} />;
	const body = access ?? (!store.vaultId ? (
		<NoteAccess title="No vault yet" says="A vault is a set of notes with its own topics. Make the first one: it starts with the topic Default, where a note goes when no topic is named.">
			<Button variant="contained" size="small" startIcon={<Plus size={14} />} disabled={Boolean(store.busy)} onClick={() => void store.vaultCreate()}>Make a vault</Button>
		</NoteAccess>
	) : store.isLeftOpen ? (
		<PanelSplit direction="row" first={<TopicTree store={store} />} second={center} sizeOf="first" size={isNarrow ? Math.min(store.leftWidth, 220) : store.leftWidth} onSizeChange={store.leftWidthSet}
			sizeMin={170} sizeMax={520} otherMin={320} sizeDefault={LEFT_WIDTH_DEFAULT} label="Resize the panel of topics" sx={{ flex: '1 1 auto', minHeight: 0 }} />
	) : <Box sx={{ display: 'flex', flex: '1 1 auto', minHeight: 0 }}>{center}</Box>);
	return (
		<NoteShell>
			<Box ref={hostRef} sx={{ display: 'flex', flexDirection: 'column', height: '100%', minHeight: 0 }}>
				<DeskBar label="The vault">
					{barLeading}
					{barLeading ? <DeskBarDivider /> : null}
					<Tooltip title={store.isLeftOpen ? 'Hide the topics' : 'Show the topics'}>
						<IconButton size="small" aria-label="Show or hide the topics" aria-pressed={store.isLeftOpen} onClick={store.leftToggle}><PanelLeft size={16} /></IconButton>
					</Tooltip>
					{store.vaultList.length > 0 ? (
						<Select size="small" value={store.vaultId || ''} displayEmpty aria-label="The vault shown" sx={{ maxWidth: 220, fontSize: 13, fontWeight: 600 }}
							onChange={(event) => { if (event.target.value === '+') void store.vaultCreate(); else void store.vaultOpen(event.target.value); }}
							renderValue={(value) => store.vaultList.find((one) => one.vaultId === value)?.name ?? 'Choose a vault'}>
							{store.vaultList.map((one) => <MenuItem key={one.vaultId} value={one.vaultId}>{one.name}</MenuItem>)}
							<MenuItem value="+" sx={{ borderTop: 1, borderColor: 'divider', mt: 0.5, gap: 1 }}><Plus size={14} aria-hidden="true" />New vault</MenuItem>
						</Select>
					) : null}
					<ButtonBase className="wn-quick-button desk-kit-find" disabled={!isReady} onClick={store.quickOpen} aria-label="Open a note or a topic by a part of its name">
						<Search size={14} aria-hidden="true" /><span className="wn-quick-button-words">Open a note or a topic…</span><kbd>Ctrl+Q</kbd>
					</ButtonBase>
					<Tooltip title="New note in the topic you are in (Alt+N)"><span><IconButton size="small" aria-label="New note" disabled={!isReady || Boolean(store.busy)} onClick={() => void store.nodeCreate(KIND_NOTE)}><FilePlus size={16} /></IconButton></span></Tooltip>
					<Tooltip title="New topic in the topic you are in"><span><IconButton size="small" aria-label="New topic" disabled={!isReady || Boolean(store.busy)} onClick={() => void store.nodeCreate(KIND_TOPIC)}><Tag size={16} /></IconButton></span></Tooltip>
					<DeskBarSpace />
					<ToggleButtonGroup size="small" exclusive value={store.view} disabled={!isReady} aria-label="How the topics are walked" onChange={(event, next) => { if (next) { store.viewSet(next); if (!store.isBrowseActive) void store.topicOpen(store.browseTabLastGet()?.topicId ?? store.topicId); } }}>
						{VIEW_LIST.map((view) => (
							<ToggleButton key={view.id} value={view.id} title={view.says} sx={{ height: '26px !important', gap: 0.5, textTransform: 'none' }}><view.icon size={13} aria-hidden="true" />{isNarrow ? null : view.label}</ToggleButton>
						))}
					</ToggleButtonGroup>
					<Tooltip title={`Trash: what was removed, kept ${store.retainDay} days`}><span><IconButton size="small" aria-label="Trash" disabled={!isReady} onClick={() => void store.trashOpen()}><Trash2 size={16} /></IconButton></span></Tooltip>
					<Tooltip title="The vault: its name, the trash, the index, the components of notes, the relationships"><span><IconButton size="small" aria-label="The settings of the vault" disabled={!isReady} onClick={() => void store.settingOpen()}><Settings2 size={16} /></IconButton></span></Tooltip>
					{barTrailing}
				</DeskBar>
				{body}
				{isReady ? <Status store={store} /> : null}
			</Box>
			<QuickOpen store={store} />
			<NoteDialogs store={store} />
		</NoteShell>
	);
});

// the portal Shared: one note, as its link opens it
export const SharedApp = observer(function SharedApp({ store, barLeading = null, barTrailing = null, access = null }) {
	const liveConfig = useNoteLiveConfig(store);
	useEffect(() => {
		const onKeyDown = (event) => store.keyDown(event, { isTextFocused: targetIsText(event.target) });
		window.addEventListener('keydown', onKeyDown, true);
		const onLeave = () => { void store.draftKeepAll(); };
		window.addEventListener('pagehide', onLeave);
		return () => { window.removeEventListener('keydown', onKeyDown, true); window.removeEventListener('pagehide', onLeave); };
	}, [store]);
	const noteId = store.noteIdActive;
	const node = store.entryById[noteId]?.node;
	return (
		<NoteShell>
			<Box sx={{ display: 'flex', flexDirection: 'column', height: '100%', minHeight: 0 }}>
				<DeskBar label="The note shared">
					{barLeading}
					{barLeading ? <DeskBarDivider /> : null}
					{node ? <Typography variant="subtitle2" noWrap sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.75, maxWidth: 360 }}><KindIcon node={node} size={15} />{node.name}</Typography> : null}
					<DeskBarSpace />
					{barTrailing}
				</DeskBar>
				{access ?? (
					<Box className="wn-center">
						{noteId ? <EntryHead store={store} noteId={noteId} /> : null}
						<Box className="wn-center-body">{noteId ? <NoteEntry key={noteId} store={store} noteId={noteId} liveConfig={liveConfig} /> : <div className="wn-stage"><CircularProgress size={18} /></div>}</Box>
					</Box>
				)}
				{access ? null : <StatusBar label="What was last said" cellList={[{ id: 'notice', text: store.notice.text, isGrow: true, tone: store.notice.isError ? 'error' : undefined, title: store.notice.text }]} />}
			</Box>
			<NoteDialogs store={store} />
		</NoteShell>
	);
});
