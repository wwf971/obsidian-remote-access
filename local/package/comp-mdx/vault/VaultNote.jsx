import { useCallback, useEffect, useMemo, useRef } from 'react';
import { observer } from 'mobx-react-lite';
import { Download, FolderInput, RefreshCw } from 'lucide-react';
import { timeTextDisplay } from '@wwf971/react-doc';
import { Button, CircularProgress, Tooltip, Typography } from '@wwf971/react-comp-misc/mui/material.js';
import { LiveEditor } from '../external/live-editor.js';
import { NoteContext } from '../live/note-context.js';
import { obsidianLiveConfigGet } from '../live/obsidian-live.js';
import { KIND_NOTE, filePathShownOf, fileShowKindOf, fileTitleOf, sizeTextOf } from './vault-format.js';

// What a tab shows: a note, read or edited, or a file that is no note by its bytes.
//
//   <VaultEntry store fileId />
//
// A NOTE IS DRAWN BY THE LIVE EDITOR (../live/obsidian-live.js: the editor of Yamd with what
// Obsidian writes beyond Markdown), the same whether it is read or edited: the mode of the editor
// alone changes (view | edit), so switching Reading to Editing moves nothing. The text is the
// store's: as it was read, or as it is typed (store.textShownOf); the editor reports what is typed
// (store.editTextSet), and the store keeps it in the browser until it is saved.
//
// A link of the vault is whatever the service resolved it to. The editor draws a link with its
// target as written and a name of it (data-vault-raw, data-vault-key); this view looks the target
// up in the store when the link is pressed, and gives the links that lead somewhere their look by
// ONE rule naming their keys, which follows the store without anything being drawn again.

const isNewTabOf = (event) => event.ctrlKey || event.metaKey || event.button === 1;

// the rule that gives the links of a note that lead somewhere their look
function resolvedRuleOf(keyList) {
	if (keyList.length === 0) return '';
	return `${keyList.map((key) => `.obr-live .lv-link.obr-vault-link[data-vault-key="${key}"]`).join(',\n')} { color: var(--lv-accent); text-decoration-style: solid; text-decoration-color: color-mix(in srgb, var(--lv-accent) 40%, transparent); text-underline-offset: 2px; }`;
}

// the text of a note, drawn by the editor: read (view) or written (edit)
//   depth      0: the note of a tab; more: a note shown in place inside another (always read)
//   onView     told the view of the editor once it is there (the note view scrolls by it)
export const NoteBody = observer(function NoteBody({ store, fileId, depth = 0, onView }) {
	const entry = store.entryById[fileId];
	const isEditing = depth === 0 && store.editIs(fileId);
	const liveConfig = useMemo(() => obsidianLiveConfigGet(store, fileId), [store, fileId]);
	const viewRef = useRef(null);
	// the text as it is shown: read from the store at each drawing (what is typed is not observed;
	// the editor writes a text it is handed only when it differs from the one it holds)
	const text = store.textShownOf(fileId);
	const context = useMemo(() => ({ store, entryId: fileId, depth, NoteBody }), [store, fileId, depth]);
	const onEvent = useCallback((eventType, eventData) => {
		if (eventType === 'textChange') {
			if (depth === 0) store.editTextSet(fileId, eventData.text);
		} else if (eventType === 'viewReady') {
			viewRef.current = eventData.view;
			onView?.(eventData.view);
		}
		return undefined;
	}, [store, fileId, depth, onView]);
	const editorData = useMemo(() => ({ text, format: 'md', mode: isEditing ? 'edit' : 'view' }), [text, isEditing]);
	const editorConfig = useMemo(() => ({ liveConfig, className: 'obr-live-root' }), [liveConfig]);
	const rule = resolvedRuleOf(store.resolvedKeyListOf(fileId));

	// a press in the note: a link of the vault, a tag, a footnote. what a note shown in place holds is
	// that note's (its own view answers)
	const pressHandle = (event, isNewTabForced = false) => {
		const target = event.target instanceof Element ? event.target : null;
		if (!target || target.closest('[data-vault-entry]') !== event.currentTarget) return;
		const isModified = isNewTabOf(event) || isNewTabForced;
		// where the note is edited a plain press puts the caret; with Ctrl or ⌘ it follows
		if (isEditing && !isModified) return;
		const linkEl = target.closest('[data-vault-raw]');
		if (linkEl) {
			event.preventDefault();
			store.linkFollowRaw(fileId, linkEl.getAttribute('data-vault-raw'), { isNewTab: isModified });
			return;
		}
		const tagEl = target.closest('[data-vault-tag]');
		if (tagEl) {
			event.preventDefault();
			store.searchShow();
			store.searchQuerySet(`#${tagEl.getAttribute('data-vault-tag')}`);
			return;
		}
		const footEl = target.closest('[data-vault-footnote]');
		if (footEl) {
			event.preventDefault();
			// where the footnote is written: the line starting with its label
			const label = footEl.getAttribute('data-vault-footnote');
			const index = `\n${store.textShownOf(fileId)}`.indexOf(`\n[^${label}]:`);
			if (index >= 0) store.posShow(fileId, index);
		}
	};
	// what a link leads to, said under the pointer when it is pointed at
	const overHandle = (event) => {
		const linkEl = event.target instanceof Element ? event.target.closest('[data-vault-raw]') : null;
		if (!linkEl || linkEl.closest('[data-vault-entry]') !== event.currentTarget) return;
		const raw = linkEl.getAttribute('data-vault-raw');
		const link = store.linkOfRaw(fileId, raw);
		const file = link?.dst ? (link.dstFile ?? store.fileGet(link.dst)) : null;
		const says = file ? filePathShownOf(file) : link ? `"${raw}" is not in this vault yet` : `"${raw}": a link written since the note was saved; where it leads is known once it is saved`;
		linkEl.setAttribute('title', isEditing ? `${says} (Ctrl or ⌘ and a press opens it)` : says);
	};
	if (!entry) return null;
	return (
		<NoteContext.Provider value={context}>
			<div className="obr-live" data-vault-entry={fileId} data-depth={depth || undefined}
				onClick={pressHandle} onAuxClick={(event) => { if (event.button === 1) pressHandle(event, true); }} onMouseOver={overHandle}>
				{rule ? <style>{rule}</style> : null}
				<LiveEditor data={editorData} config={editorConfig} onEvent={onEvent} />
			</div>
		</NoteContext.Provider>
	);
});

// a note: its name, when it was changed, its text
const NoteView = observer(function NoteView({ store, entry }) {
	const scrollRef = useRef(null);
	const viewRef = useRef(null);
	const file = entry.file;
	const fileId = file.fileId;
	const onView = useCallback((view) => { viewRef.current = view; }, []);
	// a place of the text brought into sight: the line of a position of it at the top of the note
	// view. the editor knows the height of lines it has not drawn only roughly, so the place is
	// looked at again once it has drawn them
	const posShow = useCallback((pos) => {
		const scroll = scrollRef.current;
		const view = viewRef.current;
		if (!scroll || !view) return;
		const go = (behavior) => {
			const block = view.lineBlockAt(Math.max(0, Math.min(pos, view.state.doc.length)));
			const top = view.documentTop + block.top - scroll.getBoundingClientRect().top + scroll.scrollTop - 12;
			scroll.scrollTo({ top: Math.max(0, top), behavior });
		};
		go('auto');
		requestAnimationFrame(() => requestAnimationFrame(() => go('auto')));
	}, []);
	// a note opened starts at its top; one gone back or forward to, or the note of a tab shown again,
	// as far down as it was read (store.scrollAsk)
	const scrollAsk = store.scrollAsk;
	const tabId = store.tabIdActive;
	useEffect(() => {
		const isAsked = scrollAsk && scrollAsk.fileId === fileId && scrollAsk.tabId === tabId;
		const top = isAsked ? scrollAsk.scrollTop : 0;
		scrollRef.current?.scrollTo({ top });
		// the editor draws what is in sight a moment later: the place is taken again then
		if (top > 0) requestAnimationFrame(() => requestAnimationFrame(() => scrollRef.current?.scrollTo({ top })));
	}, [fileId, scrollAsk, tabId]);
	// a heading asked for (the outline, a link to a heading), a position asked for (a footnote): shown
	// once (the asking is taken, so the note of a tab shown again later is not moved by it)
	const headingAsk = store.headingAsk;
	const posAsk = store.posAsk;
	useEffect(() => {
		if (headingAsk && headingAsk.fileId === fileId) {
			const heading = store.entryById[fileId]?.model?.outlineList?.[headingAsk.index];
			store.askTake();
			if (heading) posShow(heading.from);
		} else if (posAsk && posAsk.fileId === fileId) {
			store.askTake();
			posShow(posAsk.pos);
		}
	}, [store, headingAsk, posAsk, fileId, posShow]);
	const isEditing = store.editIs(fileId);
	return (
		<div className="obr-note-scroll" ref={scrollRef} data-editing={isEditing ? '' : undefined}
			onScroll={(event) => store.tabScrollSet(tabId, event.currentTarget.scrollTop)}>
			<article className="obr-note">
				<h1 className="obr-note-title">{fileTitleOf(file)}</h1>
				<div className="obr-note-meta">{file.mtimeMs ? <span>changed {timeTextDisplay(new Date(file.mtimeMs))}</span> : <span>not written yet</span>}</div>
				<NoteBody store={store} fileId={fileId} onView={onView} />
			</article>
		</div>
	);
});

// a file that is no note: a picture, a pdf, sound, a film; anything else by its name and a way to save it
const FileView = observer(function FileView({ store, entry }) {
	const file = entry.file;
	const answer = entry.urlByFileId?.[file.fileId];
	const showKind = fileShowKindOf(file);
	let body;
	if (!answer) body = <div className="obr-stage-wait"><CircularProgress size={18} /><Typography variant="body2" color="text.secondary">The local agent is sending this file…</Typography></div>;
	else if (!answer.url) body = <div className="obr-stage-wait"><Typography variant="body2" color="error">{answer.message || 'The file could not be read.'}</Typography></div>;
	else if (showKind === 'image') body = <div className="obr-file-stage"><img className="obr-file-image" src={answer.url} alt={file.name} /></div>;
	else if (showKind === 'pdf') body = <iframe className="obr-file-pdf" src={answer.url} title={file.name} />;
	else if (showKind === 'audio') body = <div className="obr-file-stage"><audio src={answer.url} controls /></div>;
	else if (showKind === 'video') body = <div className="obr-file-stage"><video className="obr-file-image" src={answer.url} controls /></div>;
	else body = <div className="obr-stage-wait"><Typography variant="body2" color="text.secondary">This kind of file is not shown here.</Typography></div>;
	return (
		<div className="obr-file">
			<div className="obr-file-head">
				<div className="obr-file-name">
					<Typography variant="subtitle2" noWrap title={file.path}>{file.name}</Typography>
					<Typography variant="caption" color="text.secondary" noWrap>{file.path} · {sizeTextOf(file.size)}{file.mtimeMs ? ` · changed ${timeTextDisplay(new Date(file.mtimeMs))}` : ''}</Typography>
				</div>
				{store.isMoveAllowed ? (
					<Button size="small" variant="text" startIcon={<FolderInput size={14} />} onClick={() => store.moveOpen(file.fileId)}>Move…</Button>
				) : null}
				{store.isRefreshAllowed ? (
					<Tooltip title="Read this file again from the disk at home, not from what the agent kept">
						<span>
							<Button size="small" variant="text" startIcon={<RefreshCw size={14} />} disabled={!answer} onClick={() => void store.entryRefresh(file.fileId)}>Read again</Button>
						</span>
					</Tooltip>
				) : null}
				{answer?.url ? (
					<Tooltip title="Save this file, or open it in a tab of the browser">
						<Button size="small" variant="outlined" startIcon={<Download size={14} />} component="a" href={answer.url} target="_blank" rel="noopener noreferrer" download={file.name}>Download</Button>
					</Tooltip>
				) : null}
			</div>
			{body}
		</div>
	);
});

export const VaultEntry = observer(function VaultEntry({ store, fileId }) {
	const entry = store.entryById[fileId];
	if (!entry || entry.state === 'idle' || (entry.state === 'loading' && !entry.model && !(entry.file && entry.file.kind !== KIND_NOTE))) {
		return <div className="obr-stage-wait"><CircularProgress size={18} /><Typography variant="body2" color="text.secondary">Reading…</Typography></div>;
	}
	if (entry.state === 'error') {
		return (
			<div className="obr-stage-wait">
				<Typography variant="body2" color="error">{entry.message}</Typography>
				<Button size="small" variant="outlined" onClick={() => void store.entryReload(fileId)}>Try again</Button>
			</div>
		);
	}
	if (entry.file.kind !== KIND_NOTE) return <FileView store={store} entry={entry} />;
	return <NoteView store={store} entry={entry} />;
});
