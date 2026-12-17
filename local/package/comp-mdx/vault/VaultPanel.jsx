import { useEffect, useRef, useState } from 'react';
import { observer } from 'mobx-react-lite';
import { CornerDownRight, File, FileImage, FileText, Folder, FolderOpen, Link2, Link2Off } from 'lucide-react';
import { Box, ButtonBase, CircularProgress, ToggleButton, ToggleButtonGroup, Typography } from '@wwf971/react-comp-misc/mui/material.js';
import { SearchField } from '@wwf971/react-comp-misc/mui';
import { MarkedText } from '@wwf971/react-comp-misc/mui/MarkedText.jsx';
import { PointMenu } from '@wwf971/react-comp-misc/mui/MenuBar.jsx';
import { TreeView } from '@wwf971/react-comp-misc/mui/TreeView.jsx';
import { KIND_DIR, KIND_NOTE, SEARCH_CONTENT, SEARCH_PATH, filePathShownOf, fileShowKindOf, fileTitleOf, markListClip, pathParentOf } from './vault-format.js';
import { LINK_CLASS_EMBED } from './vault-markdown.js';
import { SIDE_BACKLINK, SIDE_OUTGOING, SIDE_OUTLINE } from './VaultStore.js';

// The panels beside the note (../../doc/README.md#the-portal-vault): at the left the files of the
// vault (the file tree of the kit) or the search; at the right the backlinks, the outgoing links
// and the outline of the note shown. They draw the store and say what the reader did.

const iconOfFile = (file, isOpen) => {
	if (file?.kind === KIND_DIR) return isOpen ? <FolderOpen size={15} /> : <Folder size={15} />;
	if (file?.kind === KIND_NOTE) return <FileText size={14} />;
	return fileShowKindOf(file) === 'image' ? <FileImage size={14} /> : <File size={14} />;
};

// ----------------------------------------------------------------------- the files

export const VaultTree = observer(function VaultTree({ store }) {
	const hostRef = useRef(null);
	// a click with Ctrl or ⌘ opens in a tab of its own: the tree says only which row was opened
	const isNewTabRef = useRef(false);
	const [menu, menuSet] = useState(null);
	const focusAsk = store.treeFocusAsk;
	useEffect(() => {
		if (!focusAsk) return;
		const host = hostRef.current;
		const row = host?.querySelector('[role="treeitem"][aria-selected="true"]') ?? host?.querySelector('[role="treeitem"][tabindex="0"]');
		row?.scrollIntoView({ block: 'nearest' });
		row?.focus();
	}, [focusAsk]);
	const itemList = store.treeItemList;
	const root = store.dirByParent[''];
	return (
		<Box ref={hostRef} className="obr-tree" onClickCapture={(event) => { isNewTabRef.current = event.ctrlKey || event.metaKey; }} onKeyDownCapture={(event) => { isNewTabRef.current = event.ctrlKey || event.metaKey; }}
			// the empty room of the tree: what is made at the root of the vault (a row has its own menu)
			onContextMenu={(event) => {
				if (!store.isEditAllowed || (event.target instanceof Element && event.target.closest('[role="treeitem"]'))) return;
				event.preventDefault();
				menuSet({ x: event.clientX, y: event.clientY });
			}}>
			{root?.state === 'ready' && itemList.length === 0 ? <Typography variant="body2" color="text.secondary" sx={{ p: 1.5 }}>This vault holds no file yet. A scan fills it.</Typography> : (
				<TreeView
					label="The files of the vault"
					itemList={itemList}
					selectedId={store.fileIdActive || null}
					foldedIdList={store.treeFoldedIdList}
					onFoldedChange={store.treeFoldedChange}
					onOpen={(item) => store.treeItemOpen(item, { isNewTab: isNewTabRef.current })}
					iconOf={(item, { isOpen }) => (item.rowKind ? <CornerDownRight size={13} /> : iconOfFile(item.file, isOpen))}
					isDimmedOf={(item) => Boolean(item.rowKind)}
					titleOf={(item) => (item.rowKind ? item.message || undefined : item.file?.path)}
					menuOf={(item) => {
						if (item.rowKind) return [];
						// changing the vault: shown only where this page may (an editable vault, a link giving edit)
						if (item.isFolder) {
							return store.isEditAllowed ? [
								{ label: 'New note here…', onClick: () => store.createOpen('note', item.file.fileId) },
								{ label: 'New folder here…', onClick: () => store.createOpen('folder', item.file.fileId) },
							] : [];
						}
						return [
							{ label: 'Open in a new tab', onClick: () => store.treeItemOpen(item, { isNewTab: true }) },
							{ label: 'Copy its path', onClick: () => { void Promise.resolve(store.clipboardWrite(item.file.path)).then(() => store.noticeSet(`Copied: ${item.file.path}`)); } },
							...(store.isMoveAllowed ? [{ label: 'Move or rename…', onClick: () => store.moveOpen(item.file.fileId) }] : []),
							...(store.isEditAllowed ? [
								{ label: 'New note beside it…', onClick: () => store.createOpen('note', item.file.parentId ?? '') },
								{ label: 'New folder beside it…', onClick: () => store.createOpen('folder', item.file.parentId ?? '') },
							] : []),
						];
					}}
					sx={{ flex: '1 0 auto' }}
				/>
			)}
			{menu ? (
				<PointMenu at={menu} onClose={() => menuSet(null)} itemList={[
					{ id: 'note', label: 'New note…', act: () => store.createOpen('note', '') },
					{ id: 'folder', label: 'New folder…', act: () => store.createOpen('folder', '') },
				]} />
			) : null}
		</Box>
	);
});

// ---------------------------------------------------------------------- the search

const SEARCH_MODE_LIST = [
	{ value: SEARCH_CONTENT, label: 'In notes', title: 'Find a text inside the notes' },
	{ value: SEARCH_PATH, label: 'In paths', title: 'Find a part of a path or a name' },
];

// a hit: its path with what matched marked; in the text of notes, the lines that matched under it
export const SearchHit = observer(function SearchHit({ hit, isActive = false, onOpen, onPointerMove }) {
	const file = hit.file;
	const pathShown = filePathShownOf(file);
	const title = fileTitleOf(file);
	const parent = pathParentOf(pathShown);
	// the marks are of the whole path: the name is its last part
	const nameOffset = pathShown.length - title.length;
	return (
		<div className="obr-hit" data-active={isActive ? '' : undefined} role="option" aria-selected={isActive}>
			<ButtonBase className="obr-hit-file" disableRipple onClick={(event) => onOpen(event)} onPointerMove={onPointerMove} title={file.path}>
				<span className="obr-hit-icon">{iconOfFile(file, false)}</span>
				<span className="obr-hit-words">
					<MarkedText className="obr-hit-name" text={title} markList={markListClip(hit.markList, title.length, nameOffset)} />
					{parent ? <MarkedText className="obr-hit-path" text={parent} markList={markListClip(hit.markList, parent.length)} /> : null}
				</span>
			</ButtonBase>
			{(hit.lineList ?? []).map((line, index) => (
				<ButtonBase key={`${line.line}-${index}`} className="obr-hit-line" disableRipple onClick={(event) => onOpen(event)} title={`Line ${line.line}`}>
					<span className="obr-hit-line-number">{line.line}</span>
					<MarkedText className="obr-hit-line-text" text={String(line.text ?? '')} markList={line.markList} />
				</ButtonBase>
			))}
		</div>
	);
});

export const VaultSearch = observer(function VaultSearch({ store }) {
	const inputRef = useRef(null);
	const focusAsk = store.searchFocusAsk;
	useEffect(() => { if (focusAsk) inputRef.current?.focus(); }, [focusAsk]);
	const { query, mode, hitList, state, source, message, isMore } = store.search;
	const says = state === 'error' ? message
		: !query.trim() ? (mode === SEARCH_CONTENT ? 'Type a text: every note holding it is listed with the lines it stands in.' : 'Type a part of a path or a name.')
			: state === 'loading' ? 'Searching…'
				: hitList.length === 0 ? 'Nothing found.'
					: `${hitList.length}${isMore ? '+' : ''} ${hitList.length === 1 ? 'file' : 'files'}`;
	return (
		<Box className="obr-search">
			<Box sx={{ p: 1, display: 'flex', flexDirection: 'column', gap: 1, flex: 'none' }}>
				<SearchField value={query} onChange={store.searchQuerySet} placeholder="Search in the vault" inputRef={inputRef} fullWidth
					end={state === 'loading' ? <CircularProgress size={13} /> : null} />
				<ToggleButtonGroup size="small" exclusive fullWidth value={mode} onChange={(event, next) => { if (next) store.searchModeSet(next); }} aria-label="Where to search">
					{SEARCH_MODE_LIST.map((one) => <ToggleButton key={one.value} value={one.value} title={one.title} sx={{ height: '26px !important' }}>{one.label}</ToggleButton>)}
				</ToggleButtonGroup>
			</Box>
			<Typography variant="caption" color={state === 'error' ? 'error' : 'text.secondary'} sx={{ px: 1.25, pb: 0.5, flex: 'none' }} role="status">{says}</Typography>
			{source === 'table' && state === 'ready' ? (
				<Typography variant="caption" color="warning.main" sx={{ px: 1.25, pb: 0.75, flex: 'none' }}>
					The local agent is away: only paths that BEGIN with what you typed are found, and nothing inside notes.
				</Typography>
			) : null}
			<Box className="obr-search-list" role="listbox" aria-label="What was found">
				{hitList.map((hit) => (
					<SearchHit key={hit.file.fileId} hit={hit}
						onOpen={(event) => void store.fileOpen(hit.file.fileId, { isNewTab: event.ctrlKey || event.metaKey, file: hit.file })} />
				))}
			</Box>
		</Box>
	);
});

// ------------------------------------------------- the links and the outline of the note

const SIDE_MODE_LIST = [
	{ value: SIDE_BACKLINK, label: 'Backlinks', title: 'The notes that link to this one' },
	{ value: SIDE_OUTGOING, label: 'Outgoing', title: 'What this note links to' },
	{ value: SIDE_OUTLINE, label: 'Outline', title: 'The headings of this note' },
];

const SideEmpty = ({ children }) => <Typography variant="body2" color="text.secondary" sx={{ p: 1.5 }}>{children}</Typography>;

const BacklinkList = observer(function BacklinkList({ store, entry, fileId }) {
	const backlink = entry.backlink;
	if (!backlink || (backlink.state === 'loading' && backlink.linkList.length === 0)) return <SideEmpty>Reading…</SideEmpty>;
	if (backlink.state === 'error') return <SideEmpty>{backlink.message}</SideEmpty>;
	if (backlink.linkList.length === 0) return <SideEmpty>No note links to this one.</SideEmpty>;
	// the links of one note stand together, under its name
	const groupList = [];
	const groupById = new Map();
	for (const link of backlink.linkList) {
		const src = link.srcFile ?? store.fileGet(link.src);
		if (!groupById.has(link.src)) {
			groupById.set(link.src, { src: link.src, file: src, linkList: [] });
			groupList.push(groupById.get(link.src));
		}
		groupById.get(link.src).linkList.push(link);
	}
	return (
		<div className="obr-side-list">
			<Typography variant="caption" color="text.secondary" sx={{ px: 1.25, py: 0.5, display: 'block' }}>{backlink.linkList.length}{backlink.cursor ? '+' : ''} {backlink.linkList.length === 1 ? 'link' : 'links'} from {groupList.length} {groupList.length === 1 ? 'note' : 'notes'}</Typography>
			{groupList.map((group) => (
				<div className="obr-side-group" key={group.src}>
					<ButtonBase className="obr-side-file" disableRipple title={group.file?.path}
						onClick={(event) => void store.fileOpen(group.src, { isNewTab: event.ctrlKey || event.metaKey, file: group.file })}>
						<FileText size={13} aria-hidden="true" /><span>{group.file ? fileTitleOf(group.file) : 'A note'}</span>
					</ButtonBase>
					{group.linkList.map((link) => (
						<ButtonBase className="obr-side-context" disableRipple key={`${link.src}-${link.seq}`} title={`Line ${link.line}`}
							onClick={(event) => void store.fileOpen(group.src, { isNewTab: event.ctrlKey || event.metaKey, file: group.file })}>
							{link.context || link.raw}
						</ButtonBase>
					))}
				</div>
			))}
			{backlink.cursor ? <ButtonBase className="obr-side-more" disableRipple onClick={() => void store.backlinkLoad(fileId, { isMore: true })}>{backlink.state === 'loading' ? 'Reading…' : 'Show more…'}</ButtonBase> : null}
		</div>
	);
});

const OutgoingList = observer(function OutgoingList({ store, entry }) {
	// what the service listed of the note as it was last saved (a link written since shows once it is saved)
	const renderList = entry.model?.outgoingList ?? [];
	if (renderList.length === 0) return <SideEmpty>This note links to nothing.</SideEmpty>;
	// a target named twice is listed once
	const seenSet = new Set();
	const rowList = renderList.filter((one) => {
		const key = one.link?.dst || `?${one.raw.toLowerCase()}`;
		if (seenSet.has(key)) return false;
		seenSet.add(key);
		return true;
	});
	const foundList = rowList.filter((one) => one.link?.dst);
	const missingList = rowList.filter((one) => !one.link?.dst);
	const row = (one) => {
		const file = one.link?.dstFile ?? null;
		return (
			<ButtonBase className="obr-side-file" disableRipple key={one.index} data-unresolved={one.link?.dst ? undefined : ''} title={file ? file.path : `"${one.raw}" is not in this vault yet`}
				onClick={(event) => store.linkFollow(one, { isNewTab: event.ctrlKey || event.metaKey })}>
				{one.link?.dst ? (one.kind === LINK_CLASS_EMBED ? <FileImage size={13} aria-hidden="true" /> : <Link2 size={13} aria-hidden="true" />) : <Link2Off size={13} aria-hidden="true" />}
				<span>{file ? fileTitleOf(file) : one.target || one.raw}</span>
			</ButtonBase>
		);
	};
	return (
		<div className="obr-side-list">
			{foundList.length > 0 ? <Typography variant="caption" color="text.secondary" sx={{ px: 1.25, py: 0.5, display: 'block' }}>{foundList.length} in the vault</Typography> : null}
			{foundList.map(row)}
			{missingList.length > 0 ? <Typography variant="caption" color="text.secondary" sx={{ px: 1.25, pt: 1, pb: 0.5, display: 'block' }}>{missingList.length} not in the vault yet</Typography> : null}
			{missingList.map(row)}
		</div>
	);
});

const OutlineList = observer(function OutlineList({ store, entry, fileId }) {
	const outlineList = entry.model?.outlineList ?? [];
	if (outlineList.length === 0) return <SideEmpty>This note has no heading.</SideEmpty>;
	const depthMin = Math.min(...outlineList.map((one) => one.depth));
	return (
		<div className="obr-side-list">
			{outlineList.map((one) => (
				<ButtonBase className="obr-side-heading" disableRipple key={one.index} style={{ paddingLeft: 10 + (one.depth - depthMin) * 14 }} title={one.text}
					onClick={() => store.headingShow(fileId, one.index)}>{one.text || '(no words)'}</ButtonBase>
			))}
		</div>
	);
});

export const VaultSide = observer(function VaultSide({ store }) {
	const fileId = store.fileIdActive;
	const entry = store.entryActive;
	const isNote = entry?.state === 'ready' && entry.file?.kind === KIND_NOTE;
	const mode = store.sideMode;
	return (
		<Box className="obr-side">
			<Box sx={{ p: 1, flex: 'none' }}>
				<ToggleButtonGroup size="small" exclusive fullWidth value={mode} onChange={(event, next) => { if (next) store.sideModeSet(next); }} aria-label="What is shown of the note">
					{SIDE_MODE_LIST.map((one) => <ToggleButton key={one.value} value={one.value} title={one.title} sx={{ height: '26px !important', px: '6px !important' }}>{one.label}</ToggleButton>)}
				</ToggleButtonGroup>
			</Box>
			<Box className="obr-side-body">
				{!fileId ? <SideEmpty>No note is open.</SideEmpty>
					: !entry || (entry.state !== 'ready' && !entry.model) ? <SideEmpty>{entry?.state === 'error' ? 'The note was not read.' : 'Reading…'}</SideEmpty>
						: mode === SIDE_BACKLINK ? <BacklinkList store={store} entry={entry} fileId={fileId} />
							: !isNote ? <SideEmpty>This file is no note: it has no links and no headings.</SideEmpty>
								: mode === SIDE_OUTGOING ? <OutgoingList store={store} entry={entry} />
									: <OutlineList store={store} entry={entry} fileId={fileId} />}
			</Box>
		</Box>
	);
});
