import { useState } from 'react';
import { observer } from 'mobx-react-lite';
import { Braces, CalendarClock, ChevronRight, Clock, FilePlus, GripVertical, MoreHorizontal, Pin, Tag, Trash2 } from 'lucide-react';
import { Box, Button, Chip, CircularProgress, IconButton, ToggleButton, ToggleButtonGroup, Tooltip, Typography } from '@wwf971/react-comp-misc/mui/material.js';
import { ActionMenu, DataTable } from '@wwf971/react-comp-misc/mui';
import { ReorderTable } from '@wwf971/react-comp-misc/mui/ReorderTable.jsx';
import { TreeView } from '@wwf971/react-comp-misc/mui/TreeView.jsx';
import { KIND_ASSET, KIND_NOTE, KIND_TOPIC, KIND_VAULT, ORDER_RANK, ORDER_TIME, REL_COLLECT, REL_CONTAIN, ROLE_DEFAULT, STATE_TRASHED, bindShortOf, edgeDataSplit, orderOf } from './note-format.js';
import { AboutBlock, JsonLine, KindIcon, MetaBlock, NodeChip, RelationBlock, TimeText } from './NoteBlocks.jsx';
import { DIALOG_EDGE_DATA, DIALOG_META, DIALOG_MOVE, DIALOG_TIME } from './NoteStore.js';

// The explorer view of a vault (../../doc/README.md#the-explorer): at the left the tree of its
// topics, in the middle the topic one is in: where it lies, what it is (its description, metadata
// and relationships), and what it holds, in its order. A click enters a topic or opens a note.

const DRAG_TYPE = 'application/x-web-note-node';

// what can be done with a topic or a note, wherever it is listed
function nodeMenuOf(store, node, { isCollectedIn = '' } = {}) {
	const isBuiltin = Boolean(node.role);
	return [
		...(node.kind === KIND_NOTE ? [{ label: 'Open in a new tab', onClick: () => void store.noteOpen(node.nodeId, { isNewTab: true }) }] : []),
		...(node.kind === KIND_TOPIC ? [
			{ label: 'New note here', onClick: () => void store.nodeCreate(KIND_NOTE, { containerId: node.nodeId }) },
			{ label: 'New topic here', onClick: () => void store.nodeCreate(KIND_TOPIC, { containerId: node.nodeId }) },
		] : []),
		...(isCollectedIn ? [{ label: 'Stop collecting it here', onClick: () => void store.edgeEnd({ src: isCollectedIn, rel: REL_COLLECT, dst: node.nodeId }) }] : []),
		'divider',
		{ label: 'Move…', isDisabled: isBuiltin, onClick: () => store.dialogOpen({ kind: DIALOG_MOVE, node, message: '' }) },
		{ label: 'Move to the trash…', isDisabled: isBuiltin, color: 'error', onClick: () => store.removeOpen(node.nodeId) },
	];
}

// the entries of nodeMenuOf behind one ⋯ (a row of a list, the head of a page)
export function MoreMenu({ label, entryList, builtinWhy = 'Every vault has this: it stays as it is.' }) {
	const itemList = [];
	let isDividerBefore = false;
	entryList.forEach((entry, index) => {
		if (entry === 'divider') {
			isDividerBefore = itemList.length > 0;
			return;
		}
		itemList.push({ id: String(index), label: entry.label, disabled: Boolean(entry.isDisabled), disabledWhy: entry.isDisabled ? (entry.disabledWhy ?? builtinWhy) : '', isDividerBefore, act: entry.onClick });
		isDividerBefore = false;
	});
	return <ActionMenu label={label} icon={<MoreHorizontal size={15} />} itemList={itemList} onChoose={(item) => item.act()} />;
}

// ----------------------------------------------------------------------- the tree

export { nodeMenuOf };

export const TopicTree = observer(function TopicTree({ store }) {
	const [dropOverId, dropOverIdSet] = useState('');
	const itemList = store.treeItemList;
	const isDragOurs = (event) => [...(event.dataTransfer?.types ?? [])].includes(DRAG_TYPE);
	// a row of the list of a topic let go on a topic of the tree: moved into it
	const dropPropsOf = (item) => ({
		onDragOver: (event) => { if (isDragOurs(event)) { event.preventDefault(); event.dataTransfer.dropEffect = 'move'; if (dropOverId !== item.id) dropOverIdSet(item.id); } },
		onDragLeave: () => { if (dropOverId === item.id) dropOverIdSet(''); },
		onDrop: (event) => {
			const nodeId = event.dataTransfer.getData(DRAG_TYPE);
			dropOverIdSet('');
			if (!nodeId || nodeId === item.id) return;
			event.preventDefault();
			void store.nodeMove(nodeId, item.id);
		},
		'data-drop-over': dropOverId === item.id ? '' : undefined,
	});
	return (
		<Box className="wn-left">
			<Box className="wn-left-tree">
				{store.tree.state === 'idle' || (store.tree.state !== 'ready' && itemList.length === 0) ? (
					<div className="wn-empty">{store.tree.state === 'error' ? 'The topics were not read.' : <><CircularProgress size={13} /> Reading the topics…</>}</div>
				) : (
					<TreeView
						label="The topics of the vault" title="Topics" isSearchable searchPlaceholder="Find a topic"
						action={(
							<Tooltip title="New topic at the top of the vault">
								<IconButton size="small" aria-label="New topic at the top of the vault" onClick={() => void store.nodeCreate(KIND_TOPIC, { containerId: store.vaultId })}><Tag size={14} /></IconButton>
							</Tooltip>
						)}
						itemList={itemList}
						selectedId={store.topicId === store.vaultId ? null : store.topicId}
						foldedIdList={store.treeFoldedIdList} onFoldedChange={store.treeFoldedChange}
						onOpen={(item) => void store.topicOpen(item.id)} onFolderOpen={(item) => void store.topicOpen(item.id)}
						iconOf={(item) => <KindIcon node={item.node} size={14} />}
						titleOf={(item) => (item.node.role === ROLE_DEFAULT ? 'Default: where a note goes when no topic is named' : item.node.content?.says || undefined)}
						menuOf={(item) => nodeMenuOf(store, item.node)}
						spaceMenuOf={() => [
							{ label: 'New topic', onClick: () => void store.nodeCreate(KIND_TOPIC, { containerId: store.vaultId }) },
							{ label: 'New note in Default', onClick: () => void store.nodeCreate(KIND_NOTE, { containerId: store.builtin.defaultTopicId }) },
						]}
						onRename={(item, name) => void store.nodeRename(item.id, name)} renameAskId={store.renameAskId || undefined} onRenameEnd={store.renameAskEnd}
						onMove={(item, where) => void store.treeMove(item.id, where)}
						canDrop={(item, { parentId }) => parentId !== item.id}
						dropPropsOf={dropPropsOf}
						sx={{ flex: 1, minHeight: 0 }}
					/>
				)}
			</Box>
			<button type="button" className="wn-left-trash" onClick={() => void store.trashOpen()} title={`What was removed, kept ${store.retainDay} days before it is removed for good`}>
				<Trash2 size={14} aria-hidden="true" /><span>Trash</span>
			</button>
		</Box>
	);
});

// ------------------------------------------------------------------- where one is

// the path from the vault down to the topic shown: it starts at a fixed place and grows to the right
export const PathBar = observer(function PathBar({ store, nodeList, tail = null }) {
	return (
		<nav className="wn-path" aria-label="Where this is">
			{nodeList.map((node, index) => (
				<span className="wn-path-step" key={node.nodeId}>
					{index > 0 ? <ChevronRight size={13} aria-hidden="true" className="wn-path-sep" /> : null}
					<button type="button" className="wn-path-name" aria-current={index === nodeList.length - 1 && !tail ? 'page' : undefined} onClick={() => void store.topicOpen(node.nodeId)}>
						<KindIcon node={node} size={13} /><span>{node.name}</span>
					</button>
				</span>
			))}
			{tail ? <span className="wn-path-step"><ChevronRight size={13} aria-hidden="true" className="wn-path-sep" />{tail}</span> : null}
		</nav>
	);
});

// ------------------------------------------------------------------ what it holds

const ORDER_MODE_LIST = [
	{ value: 'rank', label: 'Your order', says: 'What it holds stands in the order you drag it into' },
	{ value: 'timeDesc', label: 'Timeline, newest first', says: 'Each entry stands at the moment it is about: a diary, a log' },
	{ value: 'timeAsc', label: 'Timeline, oldest first', says: 'Each entry stands at the moment it is about, the oldest first' },
];
const orderModeOf = (order) => (order.by === ORDER_TIME ? (order.isDescending ? 'timeDesc' : 'timeAsc') : 'rank');
const orderOfMode = (mode) => (mode === 'rank' ? { by: ORDER_RANK, isDescending: false } : { by: ORDER_TIME, isDescending: mode === 'timeDesc' });

const TopicList = observer(function TopicList({ store, node }) {
	const rowList = store.topicRowList;
	const order = orderOf(node);
	const isVault = node.kind === KIND_VAULT;
	const isTrash = store.isTrashTopic;
	const isTimeline = order.by === ORDER_TIME && !isVault;
	const columnList = [
		{
			key: 'name', title: 'Name', render: (row) => (
				<span className="wn-row-name" draggable={!row.node.role && !row.isCollected && row.node.kind !== KIND_ASSET}
					onDragStart={(event) => { event.dataTransfer.setData(DRAG_TYPE, row.node.nodeId); event.dataTransfer.effectAllowed = 'move'; }}>
					<NodeChip store={store} node={row.node} />
					{row.isCollected ? <Chip size="small" variant="outlined" label="collected" title="It lives elsewhere: this topic gathers it too" sx={{ height: 18, fontSize: 11 }} /> : null}
					{Number(row.edge.srcBind) > 0 ? <span className="wn-bind" title={`Bound to version ${row.edge.srcBind} of this topic, not to its newest`}><Pin size={11} aria-hidden="true" />{bindShortOf(row.edge.srcBind)}</span> : null}
				</span>
			),
		},
		{ key: 'json', title: 'On the relationship', render: (row) => <JsonLine value={edgeDataSplit(row.edge.data).own} /> },
		...(isTimeline ? [{
			key: 'moment', title: 'Moment', isNoWrap: true, widthSample: '2026-12-17 09:30 +09', render: (row) => (
				<Tooltip title="The moment this entry is about. Press to change it">
					<button type="button" className="wn-moment" onClick={(event) => { event.stopPropagation(); store.dialogOpen({ kind: DIALOG_TIME, srcId: node.nodeId, relId: row.isCollected ? REL_COLLECT : REL_CONTAIN, dst: row.node, timeMs: Number(row.edge.data?.timeMs ?? Date.now()) }); }}>
						<CalendarClock size={12} aria-hidden="true" /><TimeText ms={row.edge.data?.timeMs} />
					</button>
				</Tooltip>
			),
		}] : [{ key: 'changed', title: 'Changed', isNoWrap: true, widthSample: '2026-12-17 09:30 +09', render: (row) => <TimeText ms={row.node.timeChangedMs} /> }]),
		{
			key: 'do', title: '', widthMin: 76, render: (row) => (isTrash ? null : (
				<span className="wn-row-do" onClick={(event) => event.stopPropagation()}>
					<Tooltip title="The JSON on this relationship, and what its ends are bound to">
						<IconButton size="small" aria-label={`The JSON on the relationship to ${row.node.name}`} onClick={() => store.dialogOpen({
							kind: DIALOG_EDGE_DATA, edge: row.edge, other: row.node, isInverse: false, dataText: JSON.stringify(edgeDataSplit(row.edge.data).own, null, 2),
							bind: { src: row.edge.srcBind, rel: row.edge.relBind, dst: row.edge.dstBind }, message: '', isSaving: false,
						})}><Braces size={13} /></IconButton>
					</Tooltip>
					<MoreMenu label={`What can be done with ${row.node.name}`} entryList={nodeMenuOf(store, row.node, { isCollectedIn: row.isCollected ? node.nodeId : '' })} />
				</span>
			)),
		},
	];
	const common = { rowList, rowKey: (row) => row.id, columnList, onRowClick: (row) => store.nodeGo(row.node), empty: isTrash ? 'The trash is empty.' : 'Nothing here yet. Make a note or a topic in it.' };
	if (!isTimeline && !isTrash && !isVault) {
		return <ReorderTable {...common} tableId="web-note-topic" labelOf={(row) => row.node.name} onReorder={(next, moved) => void store.topicRowMove(next, moved)} orderTitle="" />;
	}
	return <DataTable {...common} tableId="web-note-topic-time" />;
});

export const TopicPage = observer(function TopicPage({ store }) {
	const { topic } = store;
	const node = topic.node;
	if (topic.state === 'error') return <div className="wn-stage"><Typography variant="body2" color="error">{topic.message}</Typography><Button size="small" variant="outlined" onClick={() => void store.topicRead()}>Try again</Button></div>;
	if (!node) return <div className="wn-stage"><CircularProgress size={18} /><Typography variant="body2" color="text.secondary">Reading…</Typography></div>;
	const isVault = node.kind === KIND_VAULT;
	const isTrash = store.isTrashTopic;
	const isBuiltin = Boolean(node.role);
	const order = orderOf(node);
	const changeWhy = isTrash ? 'This is the trash of the vault.' : node.state === STATE_TRASHED ? 'It is in the trash.' : '';
	const count = store.topicRowList.length;
	return (
		<div className="wn-scroll">
			<article className="wn-page">
				<PathBar store={store} nodeList={store.pathList} />
				<header className="wn-head">
					<h1 className="wn-title"><KindIcon node={node} size={22} /><span>{node.name}</span></h1>
					<div className="wn-head-do">
						{isTrash ? null : (
							<>
								<Tooltip title={isVault ? 'A note lives in a topic: it is made in Default' : 'A new note in this topic (Alt+N)'}>
									<Button size="small" variant="contained" startIcon={<FilePlus size={14} />} disabled={Boolean(store.busy)} onClick={() => void store.nodeCreate(KIND_NOTE)}>New note</Button>
								</Tooltip>
								<Button size="small" variant="outlined" startIcon={<Tag size={14} />} disabled={Boolean(store.busy)} onClick={() => void store.nodeCreate(KIND_TOPIC)}>New topic</Button>
							</>
						)}
						{isVault || isTrash ? null : (
							<MoreMenu label="What can be done with this topic" entryList={[
								{ label: 'Name, description and metadata…', onClick: () => store.dialogOpen({ kind: DIALOG_META, nodeId: node.nodeId, node }) },
								{ label: 'Move…', isDisabled: isBuiltin, onClick: () => store.dialogOpen({ kind: DIALOG_MOVE, node, message: '' }) },
								{ label: 'Move to the trash…', isDisabled: isBuiltin, onClick: () => store.removeOpen(node.nodeId) },
							]} />
						)}
					</div>
				</header>
				<div className="wn-meta-line">
					<span>{isVault ? 'vault' : isTrash ? 'the trash' : 'topic'}</span>
					<span>version {node.version}</span>
					<span>changed <TimeText ms={node.timeChangedMs} /></span>
				</div>
				{node.content?.says ? <p className="wn-says">{node.content.says}</p> : null}
				{isTrash ? <p className="wn-says">What is moved to the trash stays {store.retainDay} days, then it is removed for good. Open Trash at the bottom left to restore something.</p> : null}
				{isTrash ? null : <MetaBlock store={store} node={node} editWhy={isVault ? 'The vault is changed in its settings.' : changeWhy} />}
				{isVault || isTrash ? null : (
					<RelationBlock store={store} node={node} outList={topic.outList} inList={topic.inList} changeWhy={changeWhy}
						isOutSkipped={(edge) => edge.rel === REL_CONTAIN || edge.rel === REL_COLLECT} />
				)}
				<div className="wn-list-head">
					<h2 className="wn-h2">{isVault ? 'At the top of the vault' : 'What it holds'}<span className="wn-block-count">{count}</span></h2>
					{isVault || isTrash ? null : (
						<ToggleButtonGroup size="small" exclusive value={orderModeOf(order)} aria-label="How this topic orders what it holds"
							onChange={(event, next) => { if (next && next !== orderModeOf(order)) void store.topicOrderSet(orderOfMode(next)); }}>
							{ORDER_MODE_LIST.map((mode) => (
								<ToggleButton key={mode.value} value={mode.value} sx={{ height: '26px !important', gap: 0.5, textTransform: 'none' }} title={mode.says}>
									{mode.value === 'rank' ? <GripVertical size={12} aria-hidden="true" /> : <Clock size={12} aria-hidden="true" />}{mode.label}
								</ToggleButton>
							))}
						</ToggleButtonGroup>
					)}
				</div>
				<TopicList store={store} node={node} />
				{topic.isMore ? <div className="wn-empty">More than 200 things: the first 200 are shown.</div> : null}
				{isTrash ? null : <AboutBlock store={store} node={node} />}
			</article>
		</div>
	);
});

