import { useContext, useEffect, useState } from 'react';
import { observer } from 'mobx-react-lite';
import { AlertTriangle, Bug, ChevronDown, ChevronRight, CircleCheck, CircleHelp, CircleX, FileText, Flame, Info, List, Pencil, Quote, RefreshCw, Zap } from 'lucide-react';
import { CircularProgress, IconButton, Tooltip } from '@wwf971/react-comp-misc/mui/material.js';
import { KIND_NOTE, fileShowKindOf, fileTitleOf, sizeTextOf } from '../vault/vault-format.js';
import { NoteContext } from './note-context.js';

// What the editor draws as a widget in a note of a vault (obsidian-kind.js): a file shown in place
// (![[…]]), and a callout (> [!note] …). Each is drawn by the editor in the React tree of the page,
// so it reads the note it stands in from NoteContext, and follows the store as any component does:
// a picture whose address arrives later, a link resolved after a save.
//
// The contract is the editor's: { data, config, onEvent }. Where the note is edited
// (config.isReadOnly false), a press on a widget asks for its source ('sourceOpen'), which the
// editor opens in the room the widget took; a press with Ctrl or ⌘ follows it instead, as on a link.

const EMBED_DEPTH_MAX = 2;

const isModifiedOf = (event) => event.ctrlKey || event.metaKey || event.button === 1;

// ---------------------------------------------------------------- shown in place

export const EmbedWidget = observer(function EmbedWidget({ data, config, onEvent }) {
	const context = useContext(NoteContext);
	const store = context?.store;
	const entryId = context?.entryId ?? '';
	const depth = context?.depth ?? 0;
	const isEdited = config?.isReadOnly === false && depth === 0;
	const link = store?.linkOfRaw(entryId, data.raw) ?? null;
	const file = link?.dst ? (link.dstFile ?? store.fileGet(link.dst)) : null;
	const isFile = Boolean(file) && file.kind !== KIND_NOTE;
	const fileId = file?.fileId ?? '';
	// a file shown by a link put since the note was saved was not asked for with the note
	useEffect(() => { if (isFile && fileId) store.embedEnsure(entryId, fileId); }, [store, entryId, fileId, isFile]);

	// where the note is edited, a plain press opens the source of the embed; elsewhere it follows it
	const press = {
		onMouseDown: (event) => {
			if (!isEdited || isModifiedOf(event) || event.button !== 0) return;
			if (event.target instanceof Element && event.target.closest('[data-embed-own]')) return;
			event.preventDefault();
			onEvent?.('sourceOpen');
		},
	};
	const open = (event) => {
		if (isEdited && !isModifiedOf(event)) return;
		event.preventDefault();
		store.linkFollowRaw(entryId, data.raw, { isNewTab: isModifiedOf(event) || isEdited });
	};
	const says = isEdited ? ' (press to write it, Ctrl or ⌘ and a press to open it)' : '';

	if (!store) return <span className="obr-embed-missing">{data.raw}</span>;
	if (!file) {
		return <span className="obr-embed-missing" {...press} title={`"${data.raw}" is not in this vault yet${link ? '' : ': a link written since the note was saved is found when it is saved'}`}>{data.label || data.raw}</span>;
	}
	if (file.kind === KIND_NOTE) {
		if (depth >= EMBED_DEPTH_MAX) return <a href="#" className="obr-link" {...press} onClick={open}>{data.label || fileTitleOf(file)}</a>;
		return <EmbedNote store={store} file={file} label={data.label} depth={depth + 1} press={press} onOpen={open} NoteBody={context.NoteBody} />;
	}
	const entry = store.entryById[entryId];
	const answer = entry?.urlByFileId?.[file.fileId];
	const showKind = fileShowKindOf(file);
	const size = data.size;
	if (!answer) return <span className="obr-embed-wait" {...press} data-block={data.isBlock ? '' : undefined}><CircularProgress size={12} /> <span>{file.name}</span></span>;
	if (!answer.url) return <span className="obr-embed-missing" {...press} title={answer.message || 'The file could not be read'}>{file.name}: {answer.message || 'not read'}</span>;
	if (showKind === 'image') {
		const image = (
			<img className="obr-embed-image" src={answer.url} alt={data.label || file.name} title={`${file.name}${says}`} loading="lazy" draggable={false}
				width={size?.width || undefined} height={size?.height || undefined} {...press} onClick={open} />
		);
		// the same box whether the note is read or written (switching between the two moves nothing);
		// where it is read by its owner, a button over its corner reads the picture again from the disk
		// at home, not from what the agent kept (shown while the picture is pointed at)
		return (
			<span className="obr-embed-image-wrap">
				{image}
				{store.isRefreshAllowed && !isEdited ? (
					<Tooltip title="Read this picture again from the disk at home">
						<IconButton className="obr-embed-refresh" size="small" aria-label="Read this picture again from the disk at home" data-embed-own=""
							onClick={(event) => { event.preventDefault(); event.stopPropagation(); void store.assetRefresh(entryId, file.fileId); }}>
							<RefreshCw size={14} />
						</IconButton>
					</Tooltip>
				) : null}
			</span>
		);
	}
	if (showKind === 'pdf') return <div className="obr-embed-frame" {...press}><iframe className="obr-embed-pdf" src={answer.url} title={file.name} style={size?.height ? { height: size.height } : undefined} /></div>;
	if (showKind === 'audio') return <div className="obr-embed-frame" {...press}><audio className="obr-embed-audio" src={answer.url} controls preload="none" /></div>;
	if (showKind === 'video') return <div className="obr-embed-frame" {...press}><video className="obr-embed-video" src={answer.url} controls preload="metadata" width={size?.width || undefined} /></div>;
	return (
		<a className="obr-embed-file" href={answer.url} target="_blank" rel="noopener noreferrer" title={`${file.name} · ${sizeTextOf(file.size)}${says}`} {...press}
			onClick={(event) => { if (isEdited && !isModifiedOf(event)) event.preventDefault(); }}>
			<FileText size={14} aria-hidden="true" /><span>{file.name}</span>
		</a>
	);
});

// another note shown in place: read when it is drawn, its own links working as in its own tab
const EmbedNote = observer(function EmbedNote({ store, file, label, depth, press, onOpen, NoteBody }) {
	useEffect(() => { void store.entryEnsure(file.fileId); }, [store, file.fileId]);
	const entry = store.entryById[file.fileId];
	return (
		<div className="obr-embed-note" {...press}>
			<a href="#" className="obr-embed-note-title" title="Open this note" onClick={onOpen}>{label || fileTitleOf(file)}</a>
			{!entry || entry.state === 'loading' || entry.state === 'idle' ? <span className="obr-embed-wait"><CircularProgress size={12} /> <span>Reading…</span></span>
				: entry.state === 'error' ? <span className="obr-embed-missing">{entry.message}</span>
					: NoteBody ? <NoteBody store={store} fileId={file.fileId} depth={depth} /> : null}
		</div>
	);
});

// ---------------------------------------------------------------------- a callout

const CALLOUT_BY_KIND = {
	note: { icon: Pencil, tone: 'info' }, info: { icon: Info, tone: 'info' }, todo: { icon: CircleCheck, tone: 'info' },
	abstract: { icon: List, tone: 'success' }, summary: { icon: List, tone: 'success' }, tldr: { icon: List, tone: 'success' },
	tip: { icon: Flame, tone: 'success' }, hint: { icon: Flame, tone: 'success' }, important: { icon: Flame, tone: 'success' },
	success: { icon: CircleCheck, tone: 'success' }, check: { icon: CircleCheck, tone: 'success' }, done: { icon: CircleCheck, tone: 'success' },
	question: { icon: CircleHelp, tone: 'warning' }, help: { icon: CircleHelp, tone: 'warning' }, faq: { icon: CircleHelp, tone: 'warning' },
	warning: { icon: AlertTriangle, tone: 'warning' }, caution: { icon: AlertTriangle, tone: 'warning' }, attention: { icon: AlertTriangle, tone: 'warning' },
	failure: { icon: CircleX, tone: 'error' }, fail: { icon: CircleX, tone: 'error' }, missing: { icon: CircleX, tone: 'error' },
	danger: { icon: Zap, tone: 'error' }, error: { icon: Zap, tone: 'error' }, bug: { icon: Bug, tone: 'error' },
	example: { icon: List, tone: 'secondary' }, quote: { icon: Quote, tone: 'plain' }, cite: { icon: Quote, tone: 'plain' },
};

// > [!kind]± Title: its title with the mark of its kind, what it holds drawn as the Markdown it is
// (by the editor itself: config.ChildrenRender), folded or not. "-" starts folded, "+" open and
// foldable; none: always open. the fold is of the page, never written into the note
export function CalloutWidget({ data, config, onEvent }) {
	const context = useContext(NoteContext);
	const isEdited = config?.isReadOnly === false && (context?.depth ?? 0) === 0;
	const define = CALLOUT_BY_KIND[data.kind] ?? CALLOUT_BY_KIND.note;
	const Icon = define.icon;
	const isFoldable = data.fold === '+' || data.fold === '-';
	const [isOpen, isOpenSet] = useState(data.fold !== '-');
	const title = data.title || `${data.kind.charAt(0).toUpperCase()}${data.kind.slice(1)}`;
	const ChildrenRender = config?.ChildrenRender;
	const hasBody = data.body.trim() !== '';
	return (
		<div className="obr-callout" data-tone={define.tone} data-edited={isEdited ? '' : undefined}
			title={isEdited ? 'Press to write this callout (its source opens in place)' : undefined}
			onMouseDown={(event) => {
				if (!isEdited || isModifiedOf(event) || event.button !== 0) return;
				if (event.target instanceof Element && event.target.closest('[data-callout-fold]')) return;
				event.preventDefault();
				onEvent?.('sourceOpen');
			}}>
			<div className="obr-callout-title">
				<Icon size={15} aria-hidden="true" />
				{ChildrenRender ? <ChildrenRender text={title} className="obr-callout-title-text" /> : <span>{title}</span>}
				{isFoldable ? (
					<button type="button" className="obr-callout-fold" data-callout-fold="" aria-expanded={isOpen} aria-label={isOpen ? 'Fold this callout' : 'Unfold this callout'}
						onClick={(event) => { event.preventDefault(); event.stopPropagation(); isOpenSet(!isOpen); }}>
						{isOpen ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
					</button>
				) : null}
			</div>
			{hasBody && (isOpen || !isFoldable) ? (
				<div className="obr-callout-body">{ChildrenRender ? <ChildrenRender text={data.body} /> : data.body}</div>
			) : null}
		</div>
	);
}
