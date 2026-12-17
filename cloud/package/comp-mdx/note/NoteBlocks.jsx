import { useState } from 'react';
import { observer } from 'mobx-react-lite';
import { ArrowRightLeft, Braces, ChevronDown, ChevronRight, CircleAlert, Clock, FileText, History, Image as ImageIcon, Library, Paperclip, Pin, Plus, Tag, Trash2, Waypoints, X } from 'lucide-react';
import { timeTextDisplay } from '@wwf971/react-doc';
import { Button, CircularProgress, IconButton, Tooltip } from '@wwf971/react-comp-misc/mui/material.js';
import {
	KIND_ASSET, KIND_NOTE, KIND_REL, KIND_TOPIC, KIND_VAULT, ORDER_TIME, REL_COLLECT, REL_CONTAIN, REL_REFER, ROLE_ASSET_TRASH, ROLE_TRASH, STATE_TRASHED,
	actorTextOf, bindShortOf, bindTextOf, edgeDataSplit, eventSaysOf, kindWordOf, metaRowListOf, mimeIsImage, orderOf, relNameOf,
} from './note-format.js';
import { DIALOG_EDGE, DIALOG_EDGE_DATA, DIALOG_META, DIALOG_MOVE, DIALOG_PICK } from './NoteStore.js';

// The blocks a thing of a vault is shown with (../../doc/README.md#a-note-shown): its metadata,
// its relationships with the JSON on each, its versions, its history. A topic and a note are shown
// with the same blocks. They take the look of the editor of notes (its --lv-* variables: Note.css),
// so a note with its blocks reads as one page.

export function KindIcon({ node, size = 14 }) {
	const kind = node?.kind;
	if (node?.role === ROLE_TRASH || node?.role === ROLE_ASSET_TRASH) return <Trash2 size={size} aria-hidden="true" />;
	if (kind === KIND_VAULT) return <Library size={size} aria-hidden="true" />;
	if (kind === KIND_TOPIC) return orderOf(node).by === ORDER_TIME ? <Clock size={size} aria-hidden="true" /> : <Tag size={size} aria-hidden="true" />;
	if (kind === KIND_NOTE) return <FileText size={size} aria-hidden="true" />;
	if (kind === KIND_ASSET) return mimeIsImage(node?.content?.mime) ? <ImageIcon size={size} aria-hidden="true" /> : <Paperclip size={size} aria-hidden="true" />;
	if (kind === KIND_REL) return <Waypoints size={size} aria-hidden="true" />;
	return <CircleAlert size={size} aria-hidden="true" />;
}

// a moment, with its zone
export function TimeText({ ms }) {
	const text = ms ? timeTextDisplay(new Date(Number(ms))) : '';
	return text ? <span className="wn-time">{text}</span> : null;
}

// a thing named where it stands: its mark and its name, a press goes to it
export const NodeChip = observer(function NodeChip({ store, node, onOpen, isPlain = false }) {
	if (!node || node.state === 'gone') return <span className="wn-chip is-gone" title="It is no longer there">no longer there</span>;
	const isTrashed = node.state === STATE_TRASHED;
	const says = `${kindWordOf(node.kind)} “${node.name}”${isTrashed ? ', in the trash' : ''}`;
	const body = <><KindIcon node={node} size={13} /><span className="wn-chip-name">{node.name}</span>{isTrashed ? <span className="wn-chip-note">in the trash</span> : null}</>;
	if (isPlain || store.isLink) return <span className="wn-chip" data-kind={node.kind} title={says}>{body}</span>;
	return (
		<button type="button" className="wn-chip is-link" data-kind={node.kind} title={`Go to the ${says}`}
			onClick={(event) => (onOpen ? onOpen(event) : store.nodeGo(node, { isNewTab: event.ctrlKey || event.metaKey }))}>{body}</button>
	);
});

// the JSON a person wrote on an edge, in one line; none: nothing is drawn unless isEmptyShown
export function JsonLine({ value, isEmptyShown = false }) {
	const keyList = Object.keys(value ?? {});
	if (keyList.length === 0) return isEmptyShown ? <span className="wn-json is-empty">no JSON</span> : null;
	return <code className="wn-json" title={JSON.stringify(value, null, 2)}>{JSON.stringify(value)}</code>;
}

// a block of a page, in the look of the editor: a head line that folds it, its rows under it
export function Block({ title, count, action = null, isOpenDefault = true, says = '', children }) {
	const [isOpen, isOpenSet] = useState(isOpenDefault);
	return (
		<section className="wn-block" data-open={isOpen ? '' : undefined}>
			<div className="wn-block-head">
				<button type="button" className="wn-block-fold" aria-expanded={isOpen} title={says || undefined} onClick={() => isOpenSet(!isOpen)}>
					{isOpen ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
					<span className="wn-block-title">{title}</span>
					{count !== undefined ? <span className="wn-block-count">{count}</span> : null}
				</button>
				<span className="wn-block-action">{action}</span>
			</div>
			{isOpen ? <div className="wn-block-body">{children}</div> : null}
		</section>
	);
}

// the metadata object of a thing: a row a key, its value at the right
export function MetaRows({ meta }) {
	const rowList = metaRowListOf(meta);
	if (rowList.length === 0) return <div className="wn-empty">No metadata. It is a free JSON object: any key you need.</div>;
	return (
		<div className="wn-kv">
			{rowList.map((row) => (
				<div className="wn-kv-row" key={row.key}>
					<span className="wn-kv-key">{row.key}</span>
					<span className="wn-kv-value" title={row.text}>{row.text}</span>
				</div>
			))}
		</div>
	);
}

export const MetaBlock = observer(function MetaBlock({ store, node, editWhy = '' }) {
	const count = Object.keys(node.meta ?? {}).length;
	return (
		<Block title="Metadata" count={count} isOpenDefault={count > 0} says="The metadata object of this version: free JSON"
			action={store.isLink ? null : (
				<Tooltip title={editWhy || 'Change the metadata: a new version'}>
					<span><IconButton size="small" aria-label="Change the metadata" disabled={Boolean(editWhy)} onClick={() => store.dialogOpen({ kind: DIALOG_META, nodeId: node.nodeId, node })}><Braces size={14} /></IconButton></span>
				</Tooltip>
			)}>
			<MetaRows meta={node.meta} />
		</Block>
	);
});

// what an end of an edge is pinned to, when it does not follow the newest version
function BindMark({ edge }) {
	const pinList = [['src', 'its source'], ['rel', 'the relationship'], ['dst', 'its target']].filter(([end]) => Number(edge[`${end}Bind`]) > 0);
	if (pinList.length === 0) return null;
	return (
		<span className="wn-bind" title={pinList.map(([end, word]) => `${word} is pinned to ${bindTextOf(edge[`${end}Bind`])}`).join('; ')}>
			<Pin size={11} aria-hidden="true" />{pinList.map(([end]) => `${end} ${bindShortOf(edge[`${end}Bind`])}`).join(', ')}
		</span>
	);
}

// one edge as a row: the words of its relationship read from this node, the other end, what it is
// pinned to, the JSON on it, and what can be done with it
//   onMove   given on the row of where the thing lives (is in): Move… beside the topic, to change it
const EdgeRow = observer(function EdgeRow({ store, item, isInverse, isChangeable, endWhy = '', onMove = null }) {
	const { edge, node } = item;
	const rel = store.relById[edge.rel];
	const { own } = edgeDataSplit(edge.data);
	return (
		<div className="wn-edge">
			<span className="wn-edge-rel" title={rel?.content?.says || undefined}>{relNameOf(rel, isInverse)}</span>
			<NodeChip store={store} node={node} />
			{isChangeable && onMove ? (
				<Tooltip title="Move it to another topic (or a new one): where it lives changes, what collects it and what it names stay">
					<Button size="small" variant="text" className="wn-edge-move" startIcon={<ArrowRightLeft size={13} />} onClick={onMove}>Move…</Button>
				</Tooltip>
			) : null}
			{edge.rel === REL_REFER && Number(edge.data?.count) > 1 ? <span className="wn-edge-count" title="How often the text names it">×{edge.data.count}</span> : null}
			<BindMark edge={edge} />
			<span className="wn-edge-json"><JsonLine value={own} /></span>
			{isChangeable ? (
				<span className="wn-edge-action">
					<Tooltip title="The JSON on this relationship, and what its ends are bound to">
						<IconButton size="small" aria-label="Change the JSON on this relationship" onClick={() => store.dialogOpen({
							kind: DIALOG_EDGE_DATA, edge, other: node, isInverse, dataText: JSON.stringify(own, null, 2),
							bind: { src: edge.srcBind, rel: edge.relBind, dst: edge.dstBind }, message: '', isSaving: false,
						})}><Braces size={13} /></IconButton>
					</Tooltip>
					{edge.rel !== REL_CONTAIN ? (
						<Tooltip title={endWhy || 'End this relationship'}>
							<span><IconButton size="small" aria-label="End this relationship" disabled={Boolean(endWhy)} onClick={() => void store.edgeEnd(edge)}><X size={13} /></IconButton></span>
						</Tooltip>
					) : null}
				</span>
			) : null}
		</div>
	);
});

// the relationships of a thing, in both directions, each with the JSON on it
//   node      the thing shown        outList, inList   what it states, what points at it ([{ edge, node }])
//   isOutSkipped(edge)               an edge shown elsewhere on the page (what a topic holds is its list)
export const RelationBlock = observer(function RelationBlock({ store, node, outList, inList, isOutSkipped = () => false, changeWhy = '' }) {
	const isChangeable = !store.isLink && !changeWhy;
	const containIn = inList.filter((item) => item.edge.rel === REL_CONTAIN);
	const collectIn = inList.filter((item) => item.edge.rel === REL_COLLECT);
	const madeOut = outList.filter((item) => ![REL_CONTAIN, REL_COLLECT, REL_REFER].includes(item.edge.rel) && !isOutSkipped(item.edge));
	const madeIn = inList.filter((item) => ![REL_CONTAIN, REL_COLLECT, REL_REFER].includes(item.edge.rel));
	const referOut = outList.filter((item) => item.edge.rel === REL_REFER);
	const referIn = inList.filter((item) => item.edge.rel === REL_REFER);
	const count = containIn.length + collectIn.length + madeOut.length + madeIn.length + referOut.length + referIn.length;
	const isCollectable = node.kind !== KIND_VAULT && node.kind !== KIND_REL;
	return (
		<Block title="Relationships" count={count} says="What this is joined to, read from here, with the JSON on each relationship"
			action={isChangeable ? (
				<>
					{isCollectable ? (
						<Tooltip title="Another topic gathers it too: it stays where it lives">
							<Button size="small" variant="text" startIcon={<Plus size={13} />} onClick={() => store.dialogOpen({ kind: DIALOG_PICK, purpose: 'collect', nodeId: node.nodeId, title: `A topic that also collects “${node.name}”`, kindList: [KIND_TOPIC], message: '' })}>Collect in a topic…</Button>
						</Tooltip>
					) : null}
					<Tooltip title="State a relationship to another note or topic">
						<Button size="small" variant="text" startIcon={<Plus size={13} />} onClick={() => store.dialogOpen({ kind: DIALOG_EDGE, nodeId: node.nodeId, node, relId: '', other: null, isInverse: false, dataText: '{}', message: '', isSaving: false })}>Relationship…</Button>
					</Tooltip>
				</>
			) : null}>
			{count === 0 ? <div className="wn-empty">Nothing is joined to it yet.</div> : null}
			{containIn.map((item) => (
				<EdgeRow key={`in:${item.edge.src}:${item.edge.rel}`} store={store} item={item} isInverse isChangeable={isChangeable}
					onMove={node.role || node.kind === KIND_VAULT ? null : () => store.dialogOpen({ kind: DIALOG_MOVE, node, message: '' })} />
			))}
			{collectIn.map((item) => <EdgeRow key={`in:${item.edge.src}:${item.edge.rel}`} store={store} item={item} isInverse isChangeable={isChangeable} />)}
			{madeOut.map((item) => <EdgeRow key={`out:${item.edge.rel}:${item.edge.dst}`} store={store} item={item} isInverse={false} isChangeable={isChangeable} />)}
			{madeIn.map((item) => <EdgeRow key={`in:${item.edge.src}:${item.edge.rel}`} store={store} item={item} isInverse isChangeable={isChangeable} />)}
			{referOut.length > 0 ? (
				<div className="wn-edge-group">
					<span className="wn-edge-rel">{relNameOf(store.relById[REL_REFER], false)}</span>
					<span className="wn-edge-chips">{referOut.map((item) => <NodeChip key={item.edge.dst} store={store} node={item.node} />)}</span>
				</div>
			) : null}
			{referIn.length > 0 ? (
				<div className="wn-edge-group">
					<span className="wn-edge-rel">{relNameOf(store.relById[REL_REFER], true)}</span>
					<span className="wn-edge-chips">{referIn.map((item) => <NodeChip key={item.edge.src} store={store} node={item.node} />)}</span>
				</div>
			) : null}
		</Block>
	);
});

// the versions and the history of a thing, each read when its part is opened
export const AboutBlock = observer(function AboutBlock({ store, node, onVersionShow = null, versionShown = 0 }) {
	const about = store.about.nodeId === node.nodeId ? store.about : { part: '' };
	const partButton = (part, label, Icon, says) => (
		<Tooltip title={says}>
			<Button size="small" variant={about.part === part ? 'outlined' : 'text'} startIcon={<Icon size={13} />} aria-pressed={about.part === part} onClick={() => void store.aboutOpen(node.nodeId, part)}>{label}</Button>
		</Tooltip>
	);
	return (
		<section className="wn-about">
			<div className="wn-about-head">
				{partButton('version', `Versions (${node.version})`, Pin, node.kind === KIND_NOTE
					? 'Every version of it: Save changes the newest one in place, Save as a new version makes the next'
					: 'Every version of it: a version is made when its name, its metadata or what it holds changes')}
				{partButton('history', 'History', History, 'Every event it took part in, the newest first')}
			</div>
			{about.part && about.state === 'loading' ? <div className="wn-empty"><CircularProgress size={13} /> Reading…</div> : null}
			{about.part && about.state === 'error' ? <div className="wn-empty is-error">{about.message}</div> : null}
			{about.part === 'version' && about.state === 'ready' ? (
				<div className="wn-log">
					{about.versionList.map((version) => (
						<div className="wn-log-row" key={version.version} data-current={version.version === (versionShown || node.version) ? '' : undefined}>
							<span className="wn-log-seq">v{version.version}</span>
							<span className="wn-log-says">
								{version.name}{(version.changeList ?? []).length ? ` · ${version.changeList.join(', ')} changed` : ''}
								{version.editCount ? ` · saved again ${version.editCount} time${version.editCount === 1 ? '' : 's'} in place` : ''}
							</span>
							<span className="wn-log-who">{actorTextOf(version.actorEdit ?? version.actor)}</span>
							<TimeText ms={version.timeEditMs || version.timeMs} />
							{onVersionShow ? (
								<Button size="small" variant="text" onClick={() => onVersionShow(version.version === node.version ? 0 : version.version)}>{version.version === node.version ? 'Newest' : 'Read'}</Button>
							) : null}
							<Tooltip title="What it was, and what it stated, at that event">
								<Button size="small" variant="text" onClick={() => void store.asOfOpen(node.nodeId, version.seq)}>As it was</Button>
							</Tooltip>
						</div>
					))}
				</div>
			) : null}
			{about.part === 'history' && about.state === 'ready' ? (
				<div className="wn-log">
					{about.eventList.length === 0 ? <div className="wn-empty">No event names it.</div> : null}
					{about.eventList.map((event) => (
						<div className="wn-log-row" key={event.seq}>
							<span className="wn-log-seq" title="The number of the event in the vault">#{event.seq}</span>
							<span className="wn-log-says">{eventSaysOf(event)}</span>
							<span className="wn-log-who">{actorTextOf(event.actor)}</span>
							<TimeText ms={event.timeMs} />
							<Tooltip title="What it was, and what it stated, at that event">
								<Button size="small" variant="text" onClick={() => void store.asOfOpen(node.nodeId, event.seq)}>As it was</Button>
							</Tooltip>
						</div>
					))}
				</div>
			) : null}
		</section>
	);
});
