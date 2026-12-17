import { useEffect, useRef, useState } from 'react';
import { observer } from 'mobx-react-lite';
import { ArrowLeftRight, Plus, Search } from 'lucide-react';
import {
	Box, Button, Checkbox, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, InputBase, MenuItem, Select, TextField, ToggleButton, ToggleButtonGroup,
	Typography,
} from '@wwf971/react-comp-misc/mui/material.js';
import { ActionButton, DataTable } from '@wwf971/react-comp-misc/mui';
import { ColorSwatches } from '@wwf971/react-comp-misc/mui/ColorSwatches.jsx';
import { MarkedText } from '@wwf971/react-comp-misc/mui/MarkedText.jsx';
import { NumberField } from '@wwf971/react-comp-misc/mui/NumberField.jsx';
import { usePageMode } from '@wwf971/react-comp-misc/mui/theme.js';
import {
	KIND_ASSET, KIND_NOTE, KIND_REL, KIND_TOPIC, KIND_VAULT, REL_CONTAIN, bindShortOf, edgeDataSplit, jsonObjectRead, jsonTextOf, kindWordOf, relJoins, relNameOf,
	sizeTextOf, timeFieldOf, timeFieldRead, trashEndMsOf, untilTextOf,
} from './note-format.js';
import { JsonLine, KindIcon, MetaRows, NodeChip, TimeText } from './NoteBlocks.jsx';
import {
	DIALOG_AS_OF, DIALOG_CONFLICT, DIALOG_PICTURE_REMOVE, DIALOG_EDGE, DIALOG_EDGE_DATA, DIALOG_META, DIALOG_MOVE, DIALOG_NOTE_META, DIALOG_PICK, DIALOG_REL, DIALOG_REMOVE, DIALOG_SETTING, DIALOG_TIME, DIALOG_TRASH,
	DIALOG_VAULT_REMOVE,
} from './NoteStore.js';

// The dialogs of the portal Notes (../../doc/README.md#the-dialogs): everything that asks before it
// changes something, and every form. One is open at a time (store.dialog); none is a dialog of the
// browser. The page itself shows structure; what is typed to change a thing is typed here.

const REL_COLOR_LIST = ['#b45309', '#be185d', '#1d4ed8', '#4d7c0f', '#a21caf', '#0e7490', '#64748b'];
const KIND_JOIN_LIST = [KIND_TOPIC, KIND_NOTE, KIND_ASSET];

function Frame({ title, onClose, children, action = null, message = '', width = 'sm', isTall = false }) {
	const mode = usePageMode();
	return (
		<Dialog open onClose={onClose} maxWidth={width} fullWidth aria-label={typeof title === 'string' ? title : undefined}
			slotProps={{ paper: { className: 'wn-portal', 'data-mode': mode, sx: isTall ? { height: 'min(720px, calc(100% - 64px))' } : undefined } }}>
			<DialogTitle sx={{ pb: 1 }}>{title}</DialogTitle>
			<DialogContent dividers sx={{ display: 'flex', flexDirection: 'column', gap: 1.5, borderBottom: action ? undefined : 'none' }}>{children}</DialogContent>
			<DialogActions sx={{ px: 3, py: 1.5 }}>
				{message ? <Typography variant="body2" color="error" sx={{ mr: 'auto' }} role="alert">{message}</Typography> : null}
				{action}
			</DialogActions>
		</Dialog>
	);
}

// a field with its words over it. never a <label>: a press on a button inside a label is handed on
// to the first control of the label, which after a render may be another button
const Field = ({ label, says, children }) => (
	<div className="wn-field" role="group" aria-label={typeof label === 'string' ? label : undefined}>
		<span className="wn-field-label">{label}</span>
		{children}
		{says ? <span className="wn-field-says">{says}</span> : null}
	</div>
);

// a thing found by a part of its name (the search of the vault), chosen by a press
//   kindList   the kinds offered             isOffered(node) -> '' | why not
//   itemListEmpty   what is listed while nothing is typed ([node]); absent: the notes changed lately
// onCreate(name): given, the first row makes a new one of the name typed (a topic chosen where none fits
// yet), and createSays says where it is made
const NodePicker = observer(function NodePicker({ store, kindList, onChoose, onCreate = null, createSays = '', isOffered = () => '', itemListEmpty = null, placeholder = 'Type a part of its name' }) {
	const [query, querySet] = useState('');
	const [isCreating, isCreatingSet] = useState(false);
	const [found, foundSet] = useState({ hitList: [], source: '', message: '', state: 'idle' });
	const tokenRef = useRef(0);
	// what is asked follows what is typed and the kinds offered, by their value: a caller hands a new
	// list at every render, which must not ask again
	const kindKey = kindList.join(',');
	const emptyRef = useRef(itemListEmpty);
	emptyRef.current = itemListEmpty;
	const emptyKey = itemListEmpty ? itemListEmpty.map((node) => node.nodeId).join(',') : null;
	useEffect(() => {
		const token = ++tokenRef.current;
		if (query.trim() === '' && emptyRef.current) {
			foundSet({ hitList: emptyRef.current.map((node) => ({ node, markList: [] })), source: 'all', message: '', state: 'ready' });
			return undefined;
		}
		foundSet((before) => ({ ...before, state: 'loading' }));
		const timer = setTimeout(() => {
			void store.searchRun(query, { kindList: kindKey.split(',') }).then((answer) => { if (token === tokenRef.current) foundSet({ ...answer, state: 'ready' }); });
		}, query.trim() ? 160 : 0);
		return () => clearTimeout(timer);
	}, [store, query, kindKey, emptyKey]);
	return (
		<div className="wn-picker">
			<div className="wn-picker-field">
				<Search size={15} aria-hidden="true" />
				<InputBase autoFocus fullWidth value={query} placeholder={placeholder} onChange={(event) => querySet(event.target.value)} inputProps={{ 'aria-label': placeholder, spellCheck: false, autoComplete: 'off' }} />
				{found.state === 'loading' ? <CircularProgress size={13} /> : null}
			</div>
			<div className="wn-picker-list" role="listbox">
				{onCreate ? (
					<button type="button" className="wn-picker-row wn-picker-create" disabled={isCreating}
						onClick={async () => { isCreatingSet(true); try { await onCreate(query.trim()); } finally { isCreatingSet(false); } }}>
						{isCreating ? <CircularProgress size={13} /> : <Plus size={14} aria-hidden="true" />}
						<span>{query.trim() ? `New topic “${query.trim()}”` : 'New topic'}</span>
						<span className="wn-picker-where">{createSays}</span>
					</button>
				) : null}
				{found.message ? <div className="wn-empty">{found.message}</div> : null}
				{found.state === 'ready' && found.hitList.length === 0 ? <div className="wn-empty">Nothing has that in its name.</div> : null}
				{found.hitList.map((hit) => {
					const why = isOffered(hit.node);
					return (
						<button type="button" key={hit.node.nodeId} className="wn-picker-row" disabled={Boolean(why)} title={why || undefined} onClick={() => onChoose(hit.node)}>
							<KindIcon node={hit.node} size={14} />
							<MarkedText text={hit.node.name} markList={hit.markList} />
							<span className="wn-picker-where">{why || (store.nodeInfoGet(hit.node.containerId)?.name ? `in ${store.nodeInfoGet(hit.node.containerId).name}` : kindWordOf(hit.node.kind))}</span>
						</button>
					);
				})}
			</div>
		</div>
	);
});

// --------------------------------------------------------- name, description, metadata

const MetaDialog = observer(function MetaDialog({ store, dialog }) {
	const { node } = dialog;
	const [name, nameSet] = useState(node.name);
	const [says, saysSet] = useState(node.content?.says ?? '');
	const [metaText, metaTextSet] = useState(jsonTextOf(node.meta));
	const read = jsonObjectRead(metaText);
	const isNamed = !node.role || node.kind !== KIND_VAULT;
	const why = !name.trim() ? 'It has a name.' : read.message ? read.message : '';
	const save = () => void store.nodeContentSet(node.nodeId, {
		name: name.trim() !== node.name ? name.trim() : undefined,
		meta: metaText !== jsonTextOf(node.meta) ? read.value : undefined,
		content: says !== (node.content?.says ?? '') ? { says } : undefined,
	});
	return (
		<Frame title={`The ${kindWordOf(node.kind)} “${node.name}”`} onClose={store.dialogClose} message={dialog.message}
			action={<><Button variant="text" onClick={store.dialogClose}>Cancel</Button><ActionButton variant="contained" disabled={Boolean(why)} disabledWhy={why} onClick={save}>Save as a new version</ActionButton></>}>
			{isNamed ? <Field label="Name"><TextField size="small" fullWidth value={name} onChange={(event) => nameSet(event.target.value)} autoFocus /></Field> : null}
			<Field label="What it is about" says="One line, shown under its name."><TextField size="small" fullWidth value={says} onChange={(event) => saysSet(event.target.value)} /></Field>
			<Field label="Metadata" says={read.message || 'A JSON object: any key you need. It is a part of each version.'}>
				<textarea className="wn-json-field" value={metaText} spellCheck={false} rows={8} onChange={(event) => metaTextSet(event.target.value)} aria-label="Metadata, as JSON" />
			</Field>
		</Frame>
	);
});

// the metadata of a note being edited: typed here, kept with what else is typed (the draft), saved
// with the note
const NoteMetaDialog = observer(function NoteMetaDialog({ store, dialog }) {
	const entry = store.entryById[dialog.noteId];
	if (!entry?.node) return null;
	const metaText = entry.draft?.metaText ?? jsonTextOf(entry.node.meta);
	const read = jsonObjectRead(metaText);
	return (
		<Frame title={`The metadata of “${entry.draft?.name ?? entry.node.name}”`} onClose={store.dialogClose}
			action={<ActionButton variant="contained" disabled={Boolean(read.message)} disabledWhy={read.message ? 'It is not JSON yet. What you typed is kept all the same.' : ''} onClick={store.dialogClose}>Done</ActionButton>}>
			<Field label="Metadata" says={read.message || 'A JSON object: any key you need. It is kept with what you type in the note, and saved with it as one version.'}>
				<textarea className="wn-json-field" value={metaText} spellCheck={false} rows={10} autoFocus onChange={(event) => store.draftSet(dialog.noteId, { metaText: event.target.value })} aria-label="The metadata of the note, as JSON" />
			</Field>
		</Frame>
	);
});

// ------------------------------------------------------------------------- moving

const MoveDialog = observer(function MoveDialog({ store, dialog }) {
	const { node } = dialog;
	const isAsset = node.kind === KIND_ASSET;
	const topicList = store.treeItemList.map((item) => item.node);
	// a topic may stand at the top of the vault; a note lives in a topic; an asset belongs to a note
	const itemListEmpty = isAsset ? null : [...(node.kind === KIND_TOPIC && store.vault ? [store.vault.node] : []), ...topicList];
	const whyNot = (target) => (target.nodeId === node.nodeId ? 'It is this one.' : target.nodeId === node.containerId ? 'It lives here now.' : '');
	return (
		<Frame title={`Move “${node.name}” to…`} onClose={store.dialogClose} message={dialog.message} isTall action={<Button variant="text" onClick={store.dialogClose}>Cancel</Button>}>
			<Typography variant="body2" color="text.secondary">
				{isAsset ? 'A file belongs to one note. Choose the note it belongs to from now on.' : `It lives in “${store.nodeInfoGet(node.containerId)?.name ?? ''}” now. Choose where it lives from now on; what collects it and what names it stay as they are.`}
			</Typography>
			<NodePicker store={store} kindList={isAsset ? [KIND_NOTE] : [KIND_TOPIC]} itemListEmpty={itemListEmpty} isOffered={whyNot} placeholder={isAsset ? 'A note: type a part of its name' : 'A topic: type a part of its name, or the name of a new one'}
				onCreate={isAsset ? null : async (name) => { const topic = await store.topicCreateNamed(name); if (topic) await store.nodeMove(node.nodeId, topic.nodeId); }}
				createSays="made at the top of the vault, then it lives there"
				onChoose={(target) => void store.nodeMove(node.nodeId, target.nodeId)} />
		</Frame>
	);
});

// ----------------------------------------------------------------------- removing

const RemoveDialog = observer(function RemoveDialog({ store, dialog }) {
	const { node } = dialog;
	const isTrashed = node.state !== 'live';
	const container = store.nodeInfoGet(node.containerId);
	const isHolding = node.kind === KIND_TOPIC && dialog.count > 0;
	const why = dialog.isRunning ? 'It is being done.' : isHolding && !dialog.isChildMovedUp ? 'Say first what becomes of the things it holds.' : '';
	if (isTrashed) {
		return (
			<Frame title={`Remove “${node.name}” for good?`} onClose={store.dialogClose} message={dialog.message}
				action={<><Button variant="text" onClick={store.dialogClose}>Cancel</Button><Button variant="contained" color="error" onClick={() => void store.nodePurge(node)}>Remove for good</Button></>}>
				<Typography variant="body2">It is in the trash. Removed for good, its versions and its files are gone, and it cannot be restored.</Typography>
			</Frame>
		);
	}
	return (
		<Frame title={`Move “${node.name}” to the trash?`} onClose={store.dialogClose} message={dialog.message}
			action={<><Button variant="text" onClick={store.dialogClose}>Cancel</Button><ActionButton variant="contained" color="error" disabled={Boolean(why)} disabledWhy={why} onClick={() => void store.nodeRemove()}>Move to the trash</ActionButton></>}>
			<Typography variant="body2">
				{node.kind === KIND_NOTE ? `The note stays in the trash ${store.retainDay} days and can be restored. Its files go to the trash with it; a restored note takes back those that no other note kept meanwhile.`
					: node.kind === KIND_ASSET ? `The file stays in the trash ${store.retainDay} days. The note it belonged to, or any other note, can keep it until then.`
						: node.kind === KIND_REL ? 'A relationship that no edge uses any more is removed.'
							: `The topic stays in the trash ${store.retainDay} days and can be restored.`}
			</Typography>
			{isHolding ? (
				<div className="wn-banner" data-tone="warning">
					<span>This topic holds {dialog.count} thing{dialog.count === 1 ? '' : 's'}. A topic is removed empty.</span>
					<FormControlLabel sx={{ m: 0 }} control={<Checkbox size="small" checked={dialog.isChildMovedUp} onChange={(event) => store.dialogPatch({ isChildMovedUp: event.target.checked })} />}
						label={<Typography variant="body2">Move {dialog.count === 1 ? 'it' : 'them'} up to “{container?.name ?? 'the vault'}” first</Typography>} />
				</div>
			) : null}
		</Frame>
	);
});

// ------------------------------------------------------------------- relationships

const RelDialog = observer(function RelDialog({ store, dialog }) {
	const kindToggle = (key, kind) => {
		const list = dialog[key];
		store.dialogPatch({ [key]: list.includes(kind) ? list.filter((one) => one !== kind) : [...list, kind] });
	};
	const why = dialog.isSaving ? 'It is being saved.' : dialog.srcKindList.length === 0 || dialog.dstKindList.length === 0 ? 'Say which kinds of things it joins, at both ends.' : '';
	const kindRow = (key, label) => (
		<Field label={label}>
			<span className="wn-kind-row">
				{KIND_JOIN_LIST.map((kind) => (
					<FormControlLabel key={kind} sx={{ m: 0, mr: 1.5 }} control={<Checkbox size="small" checked={dialog[key].includes(kind)} onChange={() => kindToggle(key, kind)} />} label={<Typography variant="body2">{kindWordOf(kind)}s</Typography>} />
				))}
			</span>
		</Field>
	);
	return (
		<Frame title={dialog.relId ? 'Change the relationship' : 'A new relationship'} onClose={store.dialogClose} message={dialog.message}
			action={<><Button variant="text" onClick={() => store.dialogOpen(dialog.then ?? null)}>Cancel</Button><ActionButton variant="contained" disabled={Boolean(why)} disabledWhy={why} onClick={() => void store.relCreate()}>{dialog.relId ? 'Save as a new version' : 'Make it'}</ActionButton></>}>
			<Typography variant="body2" color="text.secondary">A relationship is a named kind of link between two things. It reads from its source to its target, and back by its other name.</Typography>
			<Field label="Its name, read from the source" says="For example: builds on, contradicts, follows. Left empty, it is named Relationship."><TextField size="small" fullWidth autoFocus value={dialog.name} placeholder="Relationship" onChange={(event) => store.dialogPatch({ name: event.target.value })} /></Field>
			<Field label="Its name, read from the target" says="For example: is the basis of."><TextField size="small" fullWidth value={dialog.nameInverse} onChange={(event) => store.dialogPatch({ nameInverse: event.target.value })} /></Field>
			<Field label="What it means"><TextField size="small" fullWidth value={dialog.says} onChange={(event) => store.dialogPatch({ says: event.target.value })} /></Field>
			{kindRow('srcKindList', 'Its source may be')}
			{kindRow('dstKindList', 'Its target may be')}
			<Field label="The color of its lines in the graph"><ColorSwatches colorList={REL_COLOR_LIST} value={dialog.color} onChoose={(color) => store.dialogPatch({ color })} label="Color" /></Field>
		</Frame>
	);
});

export const relDialogNew = (then = null) => ({ kind: DIALOG_REL, relId: '', name: '', nameInverse: '', says: '', srcKindList: [KIND_TOPIC, KIND_NOTE], dstKindList: [KIND_TOPIC, KIND_NOTE], color: REL_COLOR_LIST[0], message: '', isSaving: false, then });

export const relDialogOf = (rel) => ({
	kind: DIALOG_REL, relId: rel.nodeId, name: rel.name, nameInverse: rel.content?.nameInverse ?? '', says: rel.content?.says ?? '',
	srcKindList: [...(rel.content?.srcKindList ?? [])], dstKindList: [...(rel.content?.dstKindList ?? [])], color: rel.content?.color || REL_COLOR_LIST[0], message: '', isSaving: false, then: null,
});

// an edge stated from the thing shown: which way, by which relationship, to what, with which JSON
const EdgeDialog = observer(function EdgeDialog({ store, dialog }) {
	const { node, other, isInverse } = dialog;
	const relList = store.relMadeList;
	const rel = store.relById[dialog.relId];
	const src = isInverse ? other : node;
	const dst = isInverse ? node : other;
	const joinWhy = rel && src && dst && !relJoins(rel, src.kind, dst.kind) ? `“${rel.name}” does not join a ${kindWordOf(src.kind)} to a ${kindWordOf(dst.kind)}.` : '';
	const read = jsonObjectRead(dialog.dataText);
	const why = dialog.isSaving ? 'It is being saved.' : !rel ? 'Choose the relationship.' : !other ? 'Choose the other thing.' : joinWhy || read.message || '';
	return (
		<Frame title={`A relationship of “${node.name}”`} onClose={store.dialogClose} message={dialog.message} isTall
			action={<><Button variant="text" onClick={store.dialogClose}>Cancel</Button><ActionButton variant="contained" disabled={Boolean(why)} disabledWhy={why} onClick={() => void store.edgePut()}>State it</ActionButton></>}>
			<div className="wn-triple">
				<span className="wn-triple-end">{src ? <NodeChip store={store} node={src} isPlain /> : <em>the other thing</em>}</span>
				<span className="wn-triple-rel">{rel ? rel.name : 'relationship'}</span>
				<span className="wn-triple-end">{dst ? <NodeChip store={store} node={dst} isPlain /> : <em>the other thing</em>}</span>
				<Button size="small" variant="text" startIcon={<ArrowLeftRight size={13} />} title="Read it the other way round: this thing becomes the target" onClick={() => store.dialogPatch({ isInverse: !isInverse })}>Turn round</Button>
			</div>
			<Field label="Relationship">
				<span className="wn-kind-row">
					<Select size="small" displayEmpty value={dialog.relId} onChange={(event) => store.dialogPatch({ relId: event.target.value })} sx={{ minWidth: 240 }} inputProps={{ 'aria-label': 'Relationship' }}>
						<MenuItem value="" disabled>{relList.length ? 'Choose one' : 'None was made yet'}</MenuItem>
						{relList.map((one) => <MenuItem key={one.nodeId} value={one.nodeId}>{one.name}{one.content?.nameInverse ? ` / ${one.content.nameInverse}` : ''}</MenuItem>)}
					</Select>
					<Button size="small" variant="text" startIcon={<Plus size={13} />} onClick={() => store.dialogOpen(relDialogNew(dialog))}>New relationship…</Button>
				</span>
			</Field>
			<Field label={other ? 'The other thing' : 'The other thing: a note or a topic'}>
				{other ? <span className="wn-kind-row"><NodeChip store={store} node={other} isPlain /><Button size="small" variant="text" onClick={() => store.dialogPatch({ other: null })}>Choose another</Button></span>
					: <NodePicker store={store} kindList={[KIND_NOTE, KIND_TOPIC]} isOffered={(one) => (one.nodeId === node.nodeId ? 'It is this one.' : '')} onChoose={(chosen) => store.dialogPatch({ other: chosen })} />}
			</Field>
			<Field label="The JSON on it" says={read.message || 'Free JSON about this one relationship: since when, why, how sure.'}>
				<textarea className="wn-json-field" value={dialog.dataText} spellCheck={false} rows={4} onChange={(event) => store.dialogPatch({ dataText: event.target.value })} aria-label="The JSON on the relationship" />
			</Field>
		</Frame>
	);
});

// the JSON on one edge, and what each of its three ends is bound to
const EdgeDataDialog = observer(function EdgeDataDialog({ store, dialog }) {
	const { edge, other, isInverse } = dialog;
	const rel = store.relById[edge.rel];
	const srcNode = store.nodeInfoGet(edge.src) ?? (isInverse ? other : null);
	const dstNode = store.nodeInfoGet(edge.dst) ?? (isInverse ? null : other);
	const { system } = edgeDataSplit(edge.data);
	const read = jsonObjectRead(dialog.dataText);
	const endList = [
		{ end: 'src', label: 'Source', node: srcNode, at: edge.srcAt },
		{ end: 'rel', label: 'Relationship', node: rel, at: edge.relAt },
		{ end: 'dst', label: 'Target', node: dstNode, at: edge.dstAt },
	];
	const why = dialog.isSaving ? 'It is being saved.' : read.message || '';
	return (
		<Frame title="What this relationship says" onClose={store.dialogClose} message={dialog.message}
			action={<><Button variant="text" onClick={store.dialogClose}>Cancel</Button><ActionButton variant="contained" disabled={Boolean(why)} disabledWhy={why} onClick={() => void store.edgeDataSave()}>Save</ActionButton></>}>
			<div className="wn-triple">
				<span className="wn-triple-end"><NodeChip store={store} node={srcNode} isPlain /><span className="wn-bind">{bindShortOf(dialog.bind.src)}</span></span>
				<span className="wn-triple-rel">{relNameOf(rel)}<span className="wn-bind">{bindShortOf(dialog.bind.rel)}</span></span>
				<span className="wn-triple-end"><NodeChip store={store} node={dstNode} isPlain /><span className="wn-bind">{bindShortOf(dialog.bind.dst)}</span></span>
			</div>
			<Typography variant="caption" color="text.secondary">Stated at event #{edge.seqFrom}, <TimeText ms={edge.timeFromMs} />, when the three were at versions {edge.srcAt}, {edge.relAt} and {edge.dstAt}.</Typography>
			<Field label="The JSON on it" says={read.message || 'What you write here is yours. Where the target stands (its rank, its moment) is kept beside it by the system.'}>
				<textarea className="wn-json-field" value={dialog.dataText} spellCheck={false} rows={5} autoFocus onChange={(event) => store.dialogPatch({ dataText: event.target.value })} aria-label="The JSON on the relationship" />
			</Field>
			{Object.keys(system).length ? <div className="wn-system-json"><span>Kept by the system</span><JsonLine value={system} /></div> : null}
			<div className="wn-bind-table">
				<Typography variant="subtitle2">What each end is bound to</Typography>
				<Typography variant="caption" color="text.secondary">An end that follows HEAD is always the newest version of that thing. A pinned end stays at one version: a note bound to a version of its topic belongs to the topic as it was then.</Typography>
				{endList.map(({ end, label, node }) => {
					const isPinned = Number(dialog.bind[end]) > 0;
					const versionMax = Math.max(1, Number(node?.version ?? 1));
					const isFixed = end === 'rel' && rel?.content?.isBuiltin;
					return (
						<div className="wn-bind-row" key={end}>
							<span className="wn-bind-label">{label}</span>
							<span className="wn-bind-name">{node?.name ?? ''}</span>
							<ToggleButtonGroup size="small" exclusive value={isPinned ? 'pin' : 'head'} disabled={isFixed} aria-label={`What the ${label.toLowerCase()} is bound to`}
								onChange={(event, next) => { if (next) store.dialogPatch({ bind: { ...dialog.bind, [end]: next === 'pin' ? versionMax : 0 } }); }}>
								<ToggleButton value="head" sx={{ height: '26px !important', textTransform: 'none' }} title="Always its newest version">Follows HEAD</ToggleButton>
								<ToggleButton value="pin" sx={{ height: '26px !important', textTransform: 'none' }} title={isFixed ? 'A built-in relationship has one version' : 'Stays at one version'}>Pinned</ToggleButton>
							</ToggleButtonGroup>
							{isPinned ? <NumberField value={Number(dialog.bind[end])} min={1} max={versionMax} step={1} ariaLabel={`The version the ${label.toLowerCase()} is pinned to`} sx={{ width: 84 }}
								onChange={(value) => store.dialogPatch({ bind: { ...dialog.bind, [end]: Math.max(1, Math.min(versionMax, Math.round(Number(value) || 1))) } })} /> : <span className="wn-bind-now">now version {versionMax}</span>}
						</div>
					);
				})}
			</div>
		</Frame>
	);
});

// --------------------------------------------------------------- choosing a thing

const PickDialog = observer(function PickDialog({ store, dialog }) {
	const trashAssetList = store.trash.itemList.filter((item) => item.node.kind === KIND_ASSET).map((item) => item.node);
	useEffect(() => { if (dialog.purpose === 'assetCollect') void store.trashRead(); }, [store, dialog.purpose]);
	return (
		<Frame title={dialog.title} onClose={store.dialogClose} message={dialog.message} isTall action={<Button variant="text" onClick={store.dialogClose}>Cancel</Button>}>
			{dialog.purpose === 'collect' ? (
				<>
					<Typography variant="body2" color="text.secondary">It stays where it lives. The topic chosen gathers it too, and lists it marked as collected.</Typography>
					<NodePicker store={store} kindList={[KIND_TOPIC]} itemListEmpty={store.treeItemList.map((item) => item.node)} placeholder="A topic: type a part of its name, or the name of a new one"
						isOffered={(topic) => (topic.nodeId === dialog.nodeId ? 'It is this one.' : topic.nodeId === store.nodeInfoGet(dialog.nodeId)?.containerId ? 'It lives here already.' : '')}
						onCreate={async (name) => { const topic = await store.topicCreateNamed(name); if (topic) await store.collectPut(topic.nodeId, dialog.nodeId); }}
						createSays="made at the top of the vault, then it collects this"
						onChoose={(topic) => void store.collectPut(topic.nodeId, dialog.nodeId)} />
				</>
			) : (
				<>
					<Typography variant="body2" color="text.secondary">A file in the trash belongs to no note any more. Chosen here, it belongs to this note and leaves the trash.</Typography>
					<div className="wn-picker-list" role="listbox">
						{store.trash.state === 'loading' ? <div className="wn-empty"><CircularProgress size={13} /> Reading the trash…</div> : null}
						{store.trash.state === 'ready' && trashAssetList.length === 0 ? <div className="wn-empty">No file is in the trash.</div> : null}
						{trashAssetList.map((asset) => (
							<button type="button" key={asset.nodeId} className="wn-picker-row" onClick={() => void store.assetCollect(asset.nodeId, dialog.nodeId)}>
								<KindIcon node={asset} size={14} /><span>{asset.name}</span>
								<span className="wn-picker-where">{asset.trash?.fromName ? `was in ${asset.trash.fromName}` : ''} · {sizeTextOf(asset.content?.size)}</span>
							</button>
						))}
					</div>
				</>
			)}
		</Frame>
	);
});

// the editor's Remove of a picture: asked once; for a file of the note, with what becomes of the file
const PictureRemoveDialog = observer(function PictureRemoveDialog({ store, dialog }) {
	return (
		<Frame title={`Remove the picture “${dialog.name}”?`} onClose={store.dialogClose}
			action={dialog.assetId ? (
				<>
					<Button variant="text" onClick={() => store.pictureRemoveAnswer('')}>Cancel</Button>
					<Button variant="outlined" onClick={() => store.pictureRemoveAnswer('keep')}>Remove, keep the file</Button>
					<Button variant="contained" color="error" onClick={() => store.pictureRemoveAnswer('trash')}>Remove, file to the trash</Button>
				</>
			) : (
				<>
					<Button variant="text" onClick={() => store.pictureRemoveAnswer('')}>Cancel</Button>
					<Button variant="contained" color="error" onClick={() => store.pictureRemoveAnswer('remove')}>Remove</Button>
				</>
			)}>
			<Typography variant="body2">It is taken out of the text. Nothing is saved until you save the note.</Typography>
			{dialog.assetId ? (
				<Typography variant="body2" color="text.secondary">
					The picture is a file of this note. Kept, it stays one of its files, shown under Files. Moved to the trash, it leaves the note when you save, and stays in the trash {store.retainDay} days.
				</Typography>
			) : null}
		</Frame>
	);
});

// ------------------------------------------------------------------------ settings

const SettingDialog = observer(function SettingDialog({ store, dialog }) {
	const { registry } = store;
	const why = dialog.isSaving ? 'It is being saved.' : !dialog.name.trim() ? 'A vault has a name.' : '';
	const pickOf = (registryId, name) => dialog.pickList.find((pick) => pick.registryId === registryId && pick.name === name);
	return (
		<Frame title="The vault" onClose={store.dialogClose} message={dialog.message} width="md" isTall
			action={(
				<>
					<Button variant="text" color="error" sx={{ mr: 'auto' }} onClick={() => store.dialogOpen({ kind: DIALOG_VAULT_REMOVE, vaultId: store.vaultId, name: store.vault.name, typed: '' })}>Remove this vault…</Button>
					<Button variant="text" onClick={store.dialogClose}>Cancel</Button>
					<ActionButton variant="contained" disabled={Boolean(why)} disabledWhy={why} onClick={() => void store.settingSave()}>Save as a new version</ActionButton>
				</>
			)}>
			<Field label="Name"><TextField size="small" fullWidth value={dialog.name} onChange={(event) => store.dialogPatch({ name: event.target.value })} /></Field>
			<Field label="What it is about"><TextField size="small" fullWidth value={dialog.says} onChange={(event) => store.dialogPatch({ says: event.target.value })} /></Field>
			<div className="wn-setting-row">
				<div><Typography variant="subtitle2">The trash</Typography><Typography variant="caption" color="text.secondary">How long a removed note, topic or file stays before it is removed for good.</Typography></div>
				<span className="wn-kind-row"><NumberField value={dialog.retainDay} min={1} max={3650} step={1} ariaLabel="Days a removed thing stays in the trash" sx={{ width: 116 }} onChange={(value) => store.dialogPatch({ retainDay: Math.max(1, Math.round(Number(value) || 1)) })} /><Typography variant="body2">days</Typography></span>
			</div>
			<div className="wn-setting-row">
				<div>
					<Typography variant="subtitle2">The index</Typography>
					<Typography variant="caption" color="text.secondary">On: a topic or a note is found by any part of its name. Off: by the beginning of its name only.{dialog.indexSays ? ` ${dialog.indexSays}` : ''}</Typography>
				</div>
				<span className="wn-kind-row">
					<Button size="small" variant="text" disabled={!dialog.isIndexOn} title="Every topic and note put into the index again (after the index was away, or switched off)" onClick={() => void store.indexSync()}>Write it again</Button>
					<ToggleButtonGroup size="small" exclusive value={dialog.isIndexOn ? 'on' : 'off'} aria-label="The index of the vault" onChange={(event, next) => { if (next) store.dialogPatch({ isIndexOn: next === 'on' }); }}>
						<ToggleButton value="off" sx={{ height: '26px !important', textTransform: 'none' }}>Off</ToggleButton>
						<ToggleButton value="on" sx={{ height: '26px !important', textTransform: 'none' }}>On</ToggleButton>
					</ToggleButtonGroup>
				</span>
			</div>
			<Typography variant="subtitle2" sx={{ mt: 1 }}>Components of notes</Typography>
			<Typography variant="caption" color="text.secondary">A note may hold components. The formula, the table and the code block are part of the editor. More come in packages of a registry: pick the ones this vault uses. Latest follows the registry; a version stays as it is.</Typography>
			{registry.state === 'loading' ? <div className="wn-empty"><CircularProgress size={13} /> Reading the registries…</div> : null}
			{registry.state === 'error' ? <div className="wn-empty is-error">{registry.message}</div> : null}
			{registry.registryList.map((one) => (
				<div className="wn-registry" key={one.registryId}>
					<div className="wn-registry-head"><Typography variant="body2" fontWeight={600}>{one.label}</Typography><Typography variant="caption" color="text.secondary">{one.says}</Typography></div>
					{(registry.packageListById[one.registryId] ?? []).length === 0 ? <div className="wn-empty">This registry holds no package yet.</div> : null}
					{(registry.packageListById[one.registryId] ?? []).map((pack) => {
						const pick = pickOf(one.registryId, pack.name);
						return (
							<div className="wn-package" key={pack.name} data-picked={pick ? '' : undefined}>
								<div className="wn-package-main">
									<Typography variant="body2" fontWeight={600}>{pack.label || pack.name}<span className="wn-package-version">{pack.version}</span></Typography>
									<Typography variant="caption" color="text.secondary">{pack.says}</Typography>
									<div className="wn-package-comps">
										{(pack.compList ?? []).map((comp) => (
											<span className="wn-package-comp" key={comp.name} title={`${comp.says || comp.label}${(comp.viewList ?? []).length ? `. Shown as: ${comp.viewList.map((view) => view.label).join(', ')}` : ''}${(comp.editModeList ?? []).length ? `. Edited as: ${comp.editModeList.map((mode) => mode.label).join(', ')}` : ''}`}>
												<code>{`<${comp.name}>`}</code>{(comp.viewList ?? []).length ? <span>{comp.viewList.map((view) => view.label).join(' · ')}</span> : null}
											</span>
										))}
									</div>
								</div>
								<Select size="small" value={pick?.version ?? ''} displayEmpty onChange={(event) => store.settingPickSet(one.registryId, pack.name, event.target.value)} sx={{ minWidth: 130 }} inputProps={{ 'aria-label': `Whether this vault uses ${pack.label || pack.name}` }}>
									<MenuItem value="">Not used</MenuItem>
									<MenuItem value="latest">Latest</MenuItem>
									{(pack.versionList ?? [pack.version]).map((version) => {
										const value = typeof version === 'string' ? version : version.version;
										return <MenuItem key={value} value={value}>Version {value}</MenuItem>;
									})}
								</Select>
							</div>
						);
					})}
				</div>
			))}
			<Typography variant="subtitle2" sx={{ mt: 1 }}>Relationships</Typography>
			<div className="wn-rel-list">
				{store.relList.map((rel) => (
					<div className="wn-rel-row" key={rel.nodeId}>
						<span className="wn-rel-swatch" style={{ background: rel.content?.color || 'var(--lv-muted)' }} aria-hidden="true" />
						<span className="wn-rel-name">{rel.name}<span className="wn-rel-inverse">{rel.content?.nameInverse ? ` / ${rel.content.nameInverse}` : ''}</span></span>
						<span className="wn-rel-says">{rel.content?.isBuiltin ? 'every vault has it' : rel.content?.says}</span>
						{rel.content?.isBuiltin ? null : <Button size="small" variant="text" onClick={() => store.dialogOpen(relDialogOf(rel))}>Change…</Button>}
						{rel.content?.isBuiltin ? null : <Button size="small" variant="text" color="error" title={Number(rel.edgeCount) > 0 ? `${rel.edgeCount} edge${Number(rel.edgeCount) === 1 ? '' : 's'} use it: end them first` : 'No edge uses it'} disabled={Number(rel.edgeCount) > 0} onClick={() => store.removeOpen(rel.nodeId)}>Remove…</Button>}
					</div>
				))}
				<Button size="small" variant="text" startIcon={<Plus size={13} />} sx={{ alignSelf: 'flex-start' }} onClick={() => store.dialogOpen(relDialogNew())}>New relationship…</Button>
			</div>
		</Frame>
	);
});

const VaultRemoveDialog = observer(function VaultRemoveDialog({ store, dialog }) {
	const isNamed = dialog.typed.trim() === dialog.name.trim();
	const why = store.busy ? 'It is being removed.' : isNamed ? '' : 'Type the name of the vault first.';
	return (
		<Frame title={`Remove the vault “${dialog.name}”?`} onClose={store.dialogClose}
			action={<><Button variant="text" onClick={store.dialogClose}>Cancel</Button><ActionButton variant="contained" color="error" disabled={Boolean(why)} disabledWhy={why} onClick={() => void store.vaultRemove(dialog.vaultId)}>Remove the vault</ActionButton></>}>
			<Typography variant="body2">Everything of it is removed for good: its topics, its notes with every version, its files, its history, its public links. There is no trash for a vault.</Typography>
			<Field label={`Type its name to go on: ${dialog.name}`}><TextField size="small" fullWidth autoFocus value={dialog.typed} onChange={(event) => store.dialogPatch({ typed: event.target.value })} /></Field>
		</Frame>
	);
});

// ------------------------------------------------------- a note changed elsewhere

const ConflictDialog = observer(function ConflictDialog({ store, dialog }) {
	const entry = store.entryById[dialog.noteId];
	return (
		<Frame title="This note was changed elsewhere" onClose={store.dialogClose} width={dialog.isBothShown ? 'lg' : 'sm'} isTall={dialog.isBothShown}
			action={(
				<>
					<Button variant="text" sx={{ mr: 'auto' }} onClick={() => void store.conflictAnswer('both')}>{dialog.isBothShown ? 'Hide them' : 'Look at both'}</Button>
					<Button variant="text" onClick={store.dialogClose}>Decide later</Button>
					<Button variant="outlined" onClick={() => void store.conflictAnswer('theirs')}>Take theirs</Button>
					<Button variant="contained" onClick={() => void store.conflictAnswer('mine')}>Keep mine</Button>
				</>
			)}>
			<Typography variant="body2">
				Since you began to type, “{dialog.node?.name}” was saved elsewhere, in version {dialog.node?.version} (<TimeText ms={dialog.node?.timeChangedMs} />). What you typed is still here, kept in this browser.
			</Typography>
			<Typography variant="body2" color="text.secondary">{dialog.isNewVersion ? 'Keep mine saves what you typed as the next version: theirs stays readable as the version before it.' : 'Keep mine saves what you typed over theirs, in the same version: theirs is then gone (choose Save as a new version first to keep both).'} Take theirs gives up what you typed.</Typography>
			{dialog.isBothShown ? (
				<div className="wn-both">
					<div className="wn-both-side"><Typography variant="subtitle2">Mine, not saved</Typography><pre>{entry?.draft?.text ?? ''}</pre></div>
					<div className="wn-both-side"><Typography variant="subtitle2">Theirs, version {dialog.node?.version}</Typography><pre>{dialog.textTheirs}</pre></div>
				</div>
			) : null}
		</Frame>
	);
});

// ----------------------------------------------------------------------- the trash

const TrashDialog = observer(function TrashDialog({ store }) {
	const { trash } = store;
	return (
		<Frame title="Trash" onClose={store.dialogClose} width="md" isTall action={<Button variant="text" onClick={store.dialogClose}>Close</Button>}>
			<Typography variant="body2" color="text.secondary">What was removed, the last removed first. It stays {trash.retainDay} days, then a daily job removes it for good. A file whose note was removed can be kept by any note that shows it (in the Files of that note).</Typography>
			{trash.state === 'loading' ? <div className="wn-empty"><CircularProgress size={13} /> Reading the trash…</div> : null}
			{trash.state === 'error' ? <div className="wn-empty is-error">{trash.message}</div> : null}
			{trash.state === 'ready' ? (
				<DataTable tableId="web-note-trash" rowList={trash.itemList} rowKey={(row) => row.node.nodeId} empty="The trash is empty."
					columnList={[
						{ key: 'name', title: 'Name', render: (row) => <NodeChip store={store} node={{ ...row.node, state: 'live' }} isPlain={row.node.kind !== KIND_NOTE} onOpen={() => { store.dialogClose(); void store.noteOpen(row.node.nodeId, { isNewTab: true }); }} /> },
						{ key: 'from', title: 'Was in', render: (row) => row.node.trash?.fromName ?? '' },
						{ key: 'when', title: 'Removed', isNoWrap: true, widthSample: '2026-12-17 09:30 +09', render: (row) => <TimeText ms={row.node.trash?.timeMs} /> },
						{ key: 'end', title: 'Gone for good', isNoWrap: true, render: (row) => untilTextOf(trashEndMsOf(row.node.trash?.timeMs, trash.retainDay), store.timeNowMs) },
						{
							key: 'do', title: '', widthMin: 190, render: (row) => (
								<span className="wn-row-do">
									<Button size="small" variant="outlined" title={row.node.kind === KIND_ASSET ? 'Back into the note it belonged to, when that note is still there' : 'Back to where it lay, when that is still there'} onClick={() => void store.nodeRestore(row.node)}>Restore</Button>
									<Button size="small" variant="text" color="error" onClick={() => store.dialogOpen({ kind: DIALOG_REMOVE, node: row.node, count: 0, isChildMovedUp: false, message: '' })}>Remove now…</Button>
								</span>
							),
						},
					]} />
			) : null}
		</Frame>
	);
});

// ------------------------------------------------------------------- as it was

const AsOfDialog = observer(function AsOfDialog({ store, dialog }) {
	const { node } = dialog;
	return (
		<Frame title={`As it was at event #${dialog.seq}`} onClose={store.dialogClose} isTall action={<Button variant="text" onClick={store.dialogClose}>Close</Button>}>
			{dialog.state === 'loading' ? <div className="wn-empty"><CircularProgress size={13} /> Reading…</div> : null}
			{dialog.state === 'error' ? <div className="wn-empty is-error">{dialog.message}</div> : null}
			{dialog.state === 'ready' && node ? (
				<>
					<div className="wn-triple"><span className="wn-triple-end"><KindIcon node={node} size={15} /><strong>{node.name}</strong><span className="wn-bind">v{node.version}</span></span></div>
					<Typography variant="caption" color="text.secondary">Its version then, made <TimeText ms={node.timeChangedMs ?? node.timeMs} />.</Typography>
					<Typography variant="subtitle2">Its metadata then</Typography>
					<MetaRows meta={node.meta} />
					<Typography variant="subtitle2">What it stated then</Typography>
					{dialog.outList.length === 0 ? <div className="wn-empty">It stated nothing.</div> : null}
					{dialog.outList.map(({ edge, node: other }) => (
						<div className="wn-edge" key={`${edge.rel}:${edge.dst}:${edge.seqFrom}`}>
							<span className="wn-edge-rel">{relNameOf(store.relById[edge.rel])}</span>
							<NodeChip store={store} node={other} isPlain />
							{other?.version ? <span className="wn-bind">v{other.version}</span> : null}
							<span className="wn-edge-json"><JsonLine value={edgeDataSplit(edge.data).own} /></span>
							{edge.seqTo ? <span className="wn-edge-count" title="This edge ended later">ended at #{edge.seqTo}</span> : null}
						</div>
					))}
				</>
			) : null}
		</Frame>
	);
});

const TimeDialog = observer(function TimeDialog({ store, dialog }) {
	const [text, textSet] = useState(timeFieldOf(dialog.timeMs));
	const timeMs = timeFieldRead(text);
	return (
		<Frame title={`The moment of “${dialog.dst.name}”`} onClose={store.dialogClose}
			action={<><Button variant="text" onClick={store.dialogClose}>Cancel</Button><ActionButton variant="contained" disabled={timeMs === null} disabledWhy="Choose a day and a time." onClick={() => void store.edgeTimeSet(dialog.srcId, dialog.relId, dialog.dst.nodeId, timeMs)}>Set</ActionButton></>}>
			<Typography variant="body2" color="text.secondary">An entry of a timeline stands at the moment it is about, which may be any moment: the day of a meeting, not the day it was written down.</Typography>
			<Field label="Day and time" says={timeMs === null ? '' : <>It will show as <TimeText ms={timeMs} /></>}>
				<TextField size="small" type="datetime-local" value={text} onChange={(event) => textSet(event.target.value)} autoFocus />
			</Field>
		</Frame>
	);
});

// ------------------------------------------------------------------ the quick open

export const QuickOpen = observer(function QuickOpen({ store }) {
	const { isOpen, query, hitList, index, state, source, message } = store.quick;
	const listRef = useRef(null);
	useEffect(() => { listRef.current?.querySelector('[data-active]')?.scrollIntoView({ block: 'nearest' }); }, [index, hitList]);
	// every hook before the closed dialog returns: a hook after it would be called only while open
	const mode = usePageMode();
	if (!isOpen) return null;
	const onKeyDown = (event) => {
		if (event.nativeEvent.isComposing) return;
		if (event.key === 'ArrowDown') { event.preventDefault(); store.quickStep(1); }
		else if (event.key === 'ArrowUp') { event.preventDefault(); store.quickStep(-1); }
		else if (event.key === 'Enter') { event.preventDefault(); store.quickChoose(undefined, { isNewTab: event.ctrlKey || event.metaKey }); }
	};
	const says = state === 'error' ? message : source === 'recent' ? (hitList.length ? 'Changed lately' : 'Type a part of a name.') : state === 'ready' && hitList.length === 0 ? 'No note or topic has that in its name.' : message;
	return (
		<Dialog open onClose={store.quickClose} maxWidth="sm" fullWidth aria-label="Open a note or a topic" transitionDuration={0}
			sx={{ '& .MuiDialog-container': { alignItems: 'flex-start' } }} slotProps={{ paper: { className: 'wn-portal wn-quick', 'data-mode': mode, sx: { mt: '12vh' } } }}>
			<Box className="wn-picker-field">
				<Search size={16} aria-hidden="true" />
				<InputBase autoFocus fullWidth value={query} placeholder="Open a note or a topic: type a part of its name" onChange={(event) => store.quickQuerySet(event.target.value)} onKeyDown={onKeyDown}
					inputProps={{ 'aria-label': 'A part of the name of a note or a topic', spellCheck: false, autoComplete: 'off' }} />
				{state === 'loading' ? <CircularProgress size={14} /> : null}
			</Box>
			<Box className="wn-picker-list wn-quick-list" ref={listRef} role="listbox" aria-label="Notes and topics found">
				{says ? <div className="wn-empty" data-error={state === 'error' ? '' : undefined}>{says}</div> : null}
				{hitList.map((hit, at) => (
					<button type="button" key={hit.node.nodeId} className="wn-picker-row" data-active={at === index ? '' : undefined} onPointerMove={() => store.quickIndexSet(at)}
						onClick={(event) => store.quickChoose(at, { isNewTab: event.ctrlKey || event.metaKey })}>
						<KindIcon node={hit.node} size={14} />
						<MarkedText text={hit.node.name} markList={hit.markList} />
						<span className="wn-picker-where">{store.nodeInfoGet(hit.node.containerId)?.name ? `in ${store.nodeInfoGet(hit.node.containerId).name}` : kindWordOf(hit.node.kind)}</span>
					</button>
				))}
			</Box>
			<Box className="wn-quick-foot"><span>↑ ↓ to choose</span><span>Enter to open</span><span>Ctrl+Enter in a new tab</span><span>Esc to close</span></Box>
		</Dialog>
	);
});

export const NoteDialogs = observer(function NoteDialogs({ store }) {
	const dialog = store.dialog;
	if (!dialog) return null;
	switch (dialog.kind) {
		case DIALOG_META: return <MetaDialog key={dialog.nodeId} store={store} dialog={dialog} />;
		case DIALOG_NOTE_META: return <NoteMetaDialog store={store} dialog={dialog} />;
		case DIALOG_MOVE: return <MoveDialog store={store} dialog={dialog} />;
		case DIALOG_REMOVE: return <RemoveDialog store={store} dialog={dialog} />;
		case DIALOG_REL: return <RelDialog store={store} dialog={dialog} />;
		case DIALOG_EDGE: return <EdgeDialog store={store} dialog={dialog} />;
		case DIALOG_EDGE_DATA: return <EdgeDataDialog store={store} dialog={dialog} />;
		case DIALOG_PICK: return <PickDialog store={store} dialog={dialog} />;
		case DIALOG_PICTURE_REMOVE: return <PictureRemoveDialog store={store} dialog={dialog} />;
		case DIALOG_SETTING: return <SettingDialog store={store} dialog={dialog} />;
		case DIALOG_VAULT_REMOVE: return <VaultRemoveDialog store={store} dialog={dialog} />;
		case DIALOG_CONFLICT: return <ConflictDialog store={store} dialog={dialog} />;
		case DIALOG_TRASH: return <TrashDialog store={store} />;
		case DIALOG_AS_OF: return <AsOfDialog store={store} dialog={dialog} />;
		case DIALOG_TIME: return <TimeDialog key={`${dialog.srcId}:${dialog.dst.nodeId}`} store={store} dialog={dialog} />;
		default: return null;
	}
});

export { REL_CONTAIN, KIND_REL, KIND_VAULT };
