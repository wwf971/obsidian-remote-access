import { useEffect, useMemo, useRef } from 'react';
import { observer } from 'mobx-react-lite';
import { Braces, CopyPlus, ExternalLink, Paperclip, Pencil, Save, Trash2, Undo2, Upload } from 'lucide-react';
import { PublicLinkButton } from '@react-doc-package/public-link/comp-mdx/link/PublicLinkButton.jsx';
import { PublicLinkStore } from '@react-doc-package/public-link/comp-mdx/link/PublicLinkStore.js';
import '@react-doc-package/public-link/comp-mdx/link/PublicLink.css';
import { Button, CircularProgress, IconButton, ToggleButton, ToggleButtonGroup, Tooltip, Typography } from '@wwf971/react-comp-misc/mui/material.js';
import { ActionMenu, WhyDisabled } from '@wwf971/react-comp-misc/mui';
import { LiveEditor, pictureUploadBegin, pictureUploadEnd, pictureUploadFail } from '../external/live-editor.js';
import { KIND_ASSET, REL_CONTAIN, REL_REFER, STATE_LIVE, STATE_TRASHED, jsonObjectRead, mimeIsImage, refusalOf, sizeTextOf, trashEndMsOf, untilTextOf } from './note-format.js';
import { sharedUrlBuild } from './note-nav.js';
import { assetIdListOf, assetTextBuild, referListOf } from './note-refer.js';
import { noteLinkApiBuild } from './web-note-api.js';
import { AboutBlock, Block, KindIcon, MetaRows, RelationBlock, TimeText } from './NoteBlocks.jsx';
import { MoreMenu, PathBar } from './NoteTopic.jsx';
import { DIALOG_MOVE, DIALOG_NOTE_META, DIALOG_PICK } from './NoteStore.js';

// A note shown (../../doc/README.md#a-note-shown): its name, its metadata and its relationships as
// blocks of the page, then its text in the live editor, the files it brings, its versions and its
// history. Read, or written: one switch, Reading | Editing. What is typed (the text, the name, the
// metadata) is the draft of the note, kept in the browser by the store until it is saved.
//
// The blocks stand in the column of the text and take its look, so the note reads as one page.

// what the links of the text say of the things they name, without touching the editor: a link
// carries what it names (note-live.js: data-href, data-label), and these rules mark one whose
// target is gone or in the trash, and add the present name of one whose words are older
const NodeLinkStyle = observer(function NodeLinkStyle({ store, text }) {
	const css = useMemo(() => {
		const ruleList = [];
		const quote = (value) => `"${String(value).replace(/\\/g, '\\\\').replace(/"/g, '\\"').replace(/\n/g, ' ')}"`;
		for (const named of referListOf(text)) {
			const info = store.nodeInfoGet(named.id);
			const at = `.wn-page .wn-node-link[data-href=${quote(`${named.kind}:${named.id}`)}]`;
			if (!info) continue;
			if (info.state === 'gone') ruleList.push(`${at} { text-decoration: line-through; color: var(--lv-faint); } ${at}::after { content: " (no longer there)"; font-size: 0.85em; }`);
			else if (info.state === STATE_TRASHED) ruleList.push(`${at} { color: var(--wn-warn); } ${at}::after { content: " (in the trash)"; font-size: 0.85em; }`);
			else if (info.name) ruleList.push(`${at}:not([data-label=${quote(info.name)}])::after { content: " → " ${quote(info.name)}; font-size: 0.85em; color: var(--lv-muted); }`);
		}
		return ruleList.join('\n');
	}, [store, store.nodeInfoById, text]);
	return css ? <style>{css}</style> : null;
});

// the files a note brings: those it contains (shown in its text or only attached), and those it
// shows that are in the trash, which it may keep
const AssetBlock = observer(function AssetBlock({ store, entry, text, isEditing, onInsert, onPick }) {
	const noteId = entry.noteId;
	const shownSet = new Set(assetIdListOf(text));
	const containedList = entry.outList.filter((item) => item.edge.rel === REL_CONTAIN && item.node);
	const trashedList = entry.outList.filter((item) => item.edge.rel === REL_REFER && item.node?.kind === KIND_ASSET && item.node.state === STATE_TRASHED);
	const pendingTrash = new Set(entry.draft?.assetTrashList ?? []);
	const count = containedList.length + trashedList.length;
	return (
		<Block title="Files" count={count} isOpenDefault={count > 0} says="The pictures and files this note brings"
			action={isEditing && !store.isLink ? (
				<>
					<Tooltip title="A file of the trash kept: this note becomes the note it belongs to">
						<Button size="small" variant="text" onClick={() => store.dialogOpen({ kind: DIALOG_PICK, purpose: 'assetCollect', nodeId: noteId, title: 'A file of the trash this note keeps', kindList: [KIND_ASSET], message: '' })}>From the trash…</Button>
					</Tooltip>
					<Button size="small" variant="text" startIcon={<Upload size={13} />} onClick={onPick}>Add a file…</Button>
				</>
			) : isEditing ? <Button size="small" variant="text" startIcon={<Upload size={13} />} onClick={onPick}>Add a file…</Button> : null}>
			{count === 0 ? <div className="wn-empty">{isEditing ? 'Paste or drop a picture into the text, or add a file.' : 'This note brings no file.'}</div> : null}
			{containedList.map(({ node }) => (
				<div className="wn-asset" key={node.nodeId} data-pending={pendingTrash.has(node.nodeId) ? '' : undefined}>
					<AssetThumb store={store} node={node} />
					<span className="wn-asset-name" title={node.name}>{node.name}</span>
					<span className="wn-asset-says">{pendingTrash.has(node.nodeId) ? 'goes to the trash when you save' : shownSet.has(node.nodeId) ? 'shown in the text' : 'attached, not shown'}</span>
					<span className="wn-asset-size">{sizeTextOf(node.content?.size)}</span>
					<span className="wn-edge-action">
						{isEditing && !shownSet.has(node.nodeId) ? <Tooltip title="Write it into the text, at the caret"><Button size="small" variant="text" onClick={() => onInsert(node)}>Insert</Button></Tooltip> : null}
						<Tooltip title="Open the file"><IconButton size="small" aria-label={`Open ${node.name}`} onClick={() => void store.assetOpen(node.nodeId)}><ExternalLink size={13} /></IconButton></Tooltip>
						{!store.isLink && !shownSet.has(node.nodeId) && !pendingTrash.has(node.nodeId) ? (
							<Tooltip title="Move this file to the trash"><IconButton size="small" aria-label={`Move ${node.name} to the trash`} onClick={() => store.removeOpen(node.nodeId)}><Trash2 size={13} /></IconButton></Tooltip>
						) : null}
					</span>
				</div>
			))}
			{trashedList.map(({ node }) => (
				<div className="wn-asset is-trashed" key={node.nodeId}>
					<AssetThumb store={store} node={node} />
					<span className="wn-asset-name" title={node.name}>{node.name}</span>
					<span className="wn-asset-says">in the trash: removed for good {untilTextOf(trashEndMsOf(node.trash?.timeMs, store.retainDay), store.timeNowMs)}</span>
					<span className="wn-edge-action">
						{store.isLink ? null : (
							<Tooltip title="This note becomes the note it belongs to, and it leaves the trash">
								<Button size="small" variant="outlined" onClick={() => void store.assetCollect(node.nodeId, noteId)}>Keep it in this note</Button>
							</Tooltip>
						)}
					</span>
				</div>
			))}
		</Block>
	);
});

function AssetThumb({ store, node }) {
	const ref = useRef(null);
	const isImage = mimeIsImage(node.content?.mime);
	useEffect(() => {
		if (!isImage) return undefined;
		let isLive = true;
		Promise.resolve(store.assetUrlGet(`asset:${node.nodeId}`)).then((url) => { if (isLive && ref.current) ref.current.src = url; }, () => {});
		return () => { isLive = false; };
	}, [store, node.nodeId, isImage]);
	return <span className="wn-asset-thumb">{isImage ? <img ref={ref} alt="" /> : <Paperclip size={14} aria-hidden="true" />}</span>;
}

// the bar of the note shown, over it: where it lies, Reading | Editing, Save, Share, and the rest
export const EntryHead = observer(function EntryHead({ store, noteId, sharedUrlGet }) {
	const entry = store.entryById[noteId];
	const node = entry?.node;
	const linkStore = useMemo(() => (store.isLink || !node ? null : new PublicLinkStore({
		api: noteLinkApiBuild(store.api, store.vaultId, noteId),
		target: { vaultId: store.vaultId, noteId },
		urlBuild: (link) => sharedUrlBuild(sharedUrlGet?.() ?? '', link.key, typeof window === 'undefined' ? undefined : window.location.href),
		refusalTextGet: (result) => refusalOf(result).text,
	})), [store, noteId, sharedUrlGet, Boolean(node)]);
	useEffect(() => () => linkStore?.dispose(), [linkStore]);
	if (!node) return null;
	const editWhy = store.editWhyOf(entry);
	const isOld = Boolean(entry.versionShown);
	const isDirty = store.isDirtyOf(entry);
	const switchWhy = editWhy || (isOld ? 'An older version is shown. Go back to the newest to change the note.' : '');
	const modeSwitch = (
		<ToggleButtonGroup size="small" exclusive value={entry.isEditing && !isOld ? 'edit' : 'read'} disabled={Boolean(switchWhy)} aria-label="Reading or editing this note"
			onChange={(event, next) => { if (next) store.editSet(noteId, next === 'edit'); }}>
			<ToggleButton value="read" title="Reading: nothing is changed (Ctrl+E)" sx={{ height: '26px !important', px: '10px !important', textTransform: 'none' }}>Reading</ToggleButton>
			<ToggleButton value="edit" title="Editing: what you type is kept in this browser until you save (Ctrl+E)" sx={{ height: '26px !important', px: '10px !important', gap: 0.5, textTransform: 'none' }}><Pencil size={12} aria-hidden="true" />Editing</ToggleButton>
		</ToggleButtonGroup>
	);
	const saveWhy = entry.isSaving ? 'It is being saved.' : !isDirty ? 'Nothing was typed.' : '';
	return (
		<div className="wn-entry-head">
			{store.isLink ? <span className="wn-entry-head-name"><KindIcon node={node} size={14} />{node.name}</span>
				: <PathBar store={store} nodeList={store.pathOf(node.containerId)} tail={<span className="wn-path-name is-tail"><KindIcon node={node} size={13} /><span>{entry.draft?.name ?? node.name}</span></span>} />}
			<span className="wn-entry-head-space" />
			{isDirty ? (
				<Typography variant="caption" className="wn-not-saved" noWrap title={`What you typed is kept in this browser${entry.draft?.timeMs ? ` (last at ${new Date(entry.draft.timeMs).toLocaleTimeString()})` : ''} until you save it or give it up.`}>
					{entry.isDraftFound ? 'Not saved · found again in this browser' : 'Not saved'}
				</Typography>
			) : null}
			{isDirty ? (
				<>
					{/* Save changes the version the note is at, in place; the chevron offers the next version instead */}
					<ActionMenu size="small" variant="contained" disabled={Boolean(saveWhy)} disabledWhy={saveWhy} label="Other ways to save"
						sx={{ height: 26, '& .MuiButton-root': { minHeight: 26, height: 26 } }}
						primary={{
							label: 'Save', icon: entry.isSaving ? <CircularProgress size={12} color="inherit" /> : <Save size={13} />,
							title: `Save: version ${node.version} holds what you typed (Ctrl+S)`, onClick: () => void store.noteSave(noteId),
						}}
						itemList={[{
							id: 'newVersion', label: 'Save as a new version', icon: <CopyPlus size={15} />,
							detail: `What you typed becomes version ${node.version + 1}; version ${node.version} stays as it was last saved.`,
						}]}
						onChoose={(item) => { if (item.id === 'newVersion') void store.noteSave(noteId, { isNewVersion: true }); }} />
					<Tooltip title="Give up what was typed: the note as it was saved">
						<span><IconButton size="small" aria-label="Give up what was typed" disabled={entry.isSaving} onClick={() => store.draftDiscard(noteId)}><Undo2 size={15} /></IconButton></span>
					</Tooltip>
				</>
			) : null}
			{switchWhy ? <WhyDisabled why={switchWhy}>{modeSwitch}</WhyDisabled> : modeSwitch}
			{linkStore ? (
				<PublicLinkButton store={linkStore} targetLabel="this note" durationSecDefault={86400}
					permissionFixedList={[{ id: 'read', why: 'Every link reads the note: its text, its metadata, the pictures and files it shows.' }]}
					says="Whoever holds a link reads this note without an account, until the link ends or is revoked. A link may also give edit: its holder then changes the text and the metadata, and adds files." />
			) : null}
			{store.isLink ? null : (
				<MoreMenu label="What can be done with this note" entryList={[
					{ label: 'Move to another topic…', onClick: () => store.dialogOpen({ kind: DIALOG_MOVE, node, message: '' }) },
					{ label: 'Read it again', onClick: () => void store.entryRead(noteId) },
					'divider',
					{ label: 'Move to the trash…', isDisabled: Boolean(node.role), onClick: () => store.removeOpen(noteId) },
				]} />
			)}
		</div>
	);
});

export const NoteEntry = observer(function NoteEntry({ store, noteId, liveConfig }) {
	const entry = store.entryById[noteId];
	const viewRef = useRef(null);
	const fileRef = useRef(null);
	useEffect(() => { void store.entryEnsure(noteId); }, [store, noteId]);
	if (!entry || (entry.state === 'loading' && !entry.node)) return <div className="wn-stage"><CircularProgress size={18} /><Typography variant="body2" color="text.secondary">Reading the note…</Typography></div>;
	if (entry.state === 'error') {
		return (
			<div className="wn-stage">
				<Typography variant="body2" color="error">{entry.message}</Typography>
				{entry.refusal?.isFinal ? null : <Button size="small" variant="outlined" onClick={() => void store.entryRead(noteId)}>Try again</Button>}
			</div>
		);
	}
	const old = entry.versionShown;
	const node = old?.node ?? entry.node;
	const draft = old ? null : entry.draft;
	const isEditing = entry.isEditing && !old && store.editWhyOf(entry) === '';
	const text = old ? old.text : draft?.text ?? entry.text;
	const metaRead = draft ? jsonObjectRead(draft.metaText) : { value: node.meta };
	const isTrashed = entry.node.state !== STATE_LIVE;

	// a text written at the caret of the editor (a file given to the note)
	const textInsert = (insert) => {
		const view = viewRef.current;
		if (!view) return store.draftSet(noteId, { text: `${text}${text.endsWith('\n') || text === '' ? '' : '\n'}${insert}\n` });
		view.dispatch({ ...view.state.replaceSelection(insert), userEvent: 'input.paste', scrollIntoView: true });
		view.focus();
		return undefined;
	};
	// a picture: its placeholder at the caret at once, a spinning circle over it, until it is uploaded;
	// any other file: its link written once it is uploaded
	const fileListTake = async (fileList) => {
		const view = viewRef.current;
		const waitList = fileList.map((file) => {
			if (!view || !String(file.type).startsWith('image/')) return { file, id: '' };
			const previewUrl = URL.createObjectURL(file);
			return { file, previewUrl, id: pictureUploadBegin(view, { previewUrl, name: file.name }) };
		});
		for (const wait of waitList) {
			const asset = await store.assetUpload(noteId, wait.file);
			if (wait.id) {
				if (asset) pictureUploadEnd(view, wait.id, `${assetTextBuild(asset)} `);
				else pictureUploadFail(view, wait.id, `Not uploaded: ${store.notice.text || 'the file was refused'}`);
				// the picture is drawn from its own address from now on
				setTimeout(() => URL.revokeObjectURL(wait.previewUrl), 5000);
			} else if (asset) textInsert(`${assetTextBuild(asset)} `);
		}
	};
	// a file pasted or dropped while the note is edited goes to the vault, not into the text as it is
	const filesOf = (transfer) => [...(transfer?.files ?? [])];
	const onPaste = (event) => {
		const fileList = filesOf(event.clipboardData);
		if (!isEditing || fileList.length === 0) return;
		event.preventDefault();
		event.stopPropagation();
		void fileListTake(fileList);
	};
	const onDrop = (event) => {
		const fileList = filesOf(event.dataTransfer);
		if (!isEditing || fileList.length === 0) return;
		event.preventDefault();
		event.stopPropagation();
		void fileListTake(fileList);
	};
	const nameShown = draft?.name ?? node.name;
	return (
		<div className="wn-entry">
		<div className="wn-scroll" data-editing={isEditing ? '' : undefined}>
			<article className="wn-page wn-note">
				{old ? (
					<div className="wn-banner" data-tone="info">
						<span>Version {old.version} of this note, as it was. It is read only.</span>
						<Button size="small" variant="outlined" onClick={() => void store.versionShow(noteId, 0)}>Back to the newest (version {entry.node.version})</Button>
					</div>
				) : null}
				{isTrashed ? <div className="wn-banner" data-tone="warning"><span>This note is in the trash. It is removed for good {untilTextOf(trashEndMsOf(entry.node.trash?.timeMs, store.retainDay), store.timeNowMs)}.</span>{store.isLink ? null : <Button size="small" variant="outlined" onClick={() => void store.nodeRestore(entry.node)}>Restore it</Button>}</div> : null}
				{entry.isDraftFound && draft ? (
					<div className="wn-banner" data-tone="info">
						<span>What you typed here before was kept in this browser{draft.timeMs ? <> (last at <TimeText ms={draft.timeMs} />)</> : null} and is shown again. It is not saved yet{draft.base !== entry.node.version ? '; the note was changed elsewhere since, so saving will ask which one to keep' : ''}.</span>
					</div>
				) : null}
				{isEditing ? (
					<input className="wn-title wn-title-input" value={nameShown} aria-label="The name of the note" spellCheck={false}
						onChange={(event) => store.draftSet(noteId, { name: event.target.value })} />
				) : <h1 className="wn-title"><span>{nameShown}</span></h1>}
				<div className="wn-meta-line">
					<span>note</span>
					<span>version {node.version}</span>
					<span>changed <TimeText ms={node.timeChangedMs} /></span>
					<span>{sizeTextOf(node.content?.size)}</span>
				</div>
				{entry.saveMessage ? <div className="wn-banner" data-tone="error"><span>{entry.saveMessage}</span></div> : null}

				{/* the rows are the same read and written (the page does not move when Editing is switched on):
				    the JSON is typed in a dialog, and what is typed is a part of the draft of the note */}
				<Block title="Metadata" count={Object.keys(metaRead.value ?? node.meta ?? {}).length} isOpenDefault={Object.keys(metaRead.value ?? node.meta ?? {}).length > 0} says="The metadata object of this note: free JSON, a part of each version"
					action={old ? null : (
						<Tooltip title={isEditing ? 'Change the metadata: it is saved with the note' : 'Switch to Editing to change the metadata'}>
							<span><IconButton size="small" aria-label="Change the metadata" disabled={!isEditing} onClick={() => store.dialogOpen({ kind: DIALOG_NOTE_META, noteId })}><Braces size={14} /></IconButton></span>
						</Tooltip>
					)}>
					{metaRead.message ? <div className="wn-empty is-error">The metadata typed is not JSON yet: {metaRead.message}</div> : <MetaRows meta={metaRead.value ?? node.meta} />}
				</Block>
				{store.isLink ? (
					node.containerId && store.nodeInfoGet(node.containerId) ? <div className="wn-meta-line"><span>in the topic “{store.nodeInfoGet(node.containerId).name}”</span></div> : null
				) : (
					<RelationBlock store={store} node={entry.node} outList={entry.outList} inList={entry.inList} changeWhy={isTrashed ? 'It is in the trash.' : ''}
						isOutSkipped={(edge) => edge.rel === REL_CONTAIN} />
				)}

				<div className="wn-text" onPasteCapture={onPaste} onDropCapture={onDrop} onDragOverCapture={(event) => { if (isEditing && [...(event.dataTransfer?.types ?? [])].includes('Files')) event.preventDefault(); }}>
					<NodeLinkStyle store={store} text={text} />
					<LiveEditor
						data={{ text, format: 'mdx', mode: isEditing ? 'edit' : 'view' }}
						config={{ liveConfig, className: 'wn-live' }}
						onEvent={(eventType, eventData) => {
							if (eventType === 'textChange') { if (isEditing) store.draftSet(noteId, { text: eventData.text }); return undefined; }
							if (eventType === 'viewReady') { viewRef.current = eventData.view; return undefined; }
							if (eventType === 'linkOpen') return store.hrefGo(eventData.href, { isNewTab: eventData.isNewTab }) ? true : undefined;
							return undefined;
						}}
					/>
				</div>

				<input ref={fileRef} type="file" multiple hidden onChange={(event) => { const fileList = [...event.target.files]; event.target.value = ''; void fileListTake(fileList); }} />
				<AssetBlock store={store} entry={entry} text={text} isEditing={isEditing} onInsert={(asset) => textInsert(`${assetTextBuild(asset)} `)} onPick={() => fileRef.current?.click()} />
				{store.isLink ? null : <AboutBlock store={store} node={entry.node} versionShown={old?.version ?? 0} onVersionShow={(version) => void store.versionShow(noteId, version)} />}
			</article>
		</div>
		{/* asked at once, and floating over the foot of the note: what is typed does not move */}
		{entry.assetAskList.length > 0 ? (
			<div className="wn-ask">
				{entry.assetAskList.map((assetId) => {
					const asset = store.nodeInfoGet(assetId);
					return (
						<div className="wn-banner" data-tone="warning" key={assetId} role="alert">
							<span>“{asset?.name ?? 'A file'}” was taken out of the text. It belongs to this note: what becomes of it?</span>
							<Button size="small" variant="outlined" color="warning" onClick={() => store.assetAskAnswer(noteId, assetId, 'trash')}>Move it to the trash</Button>
							<Button size="small" variant="outlined" onClick={() => store.assetAskAnswer(noteId, assetId, 'keep')}>Keep it attached</Button>
						</div>
					);
				})}
			</div>
		) : null}
		</div>
	);
});
