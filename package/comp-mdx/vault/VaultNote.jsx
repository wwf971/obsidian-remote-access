import { createContext, useContext, useEffect, useMemo, useRef } from 'react';
import { observer } from 'mobx-react-lite';
import { AlertTriangle, Bug, CircleCheck, CircleHelp, CircleX, Download, ExternalLink, FileText, Flame, FolderInput, Info, List, Pencil, Quote, RefreshCw, Zap } from 'lucide-react';
import { DynamicCodeBlock, markdownFragmentRender, timeTextDisplay } from '@wwf971/react-doc';
import { Button, Chip, CircularProgress, IconButton, Tooltip, Typography } from '@wwf971/react-comp-misc/mui/material.js';
import { KIND_NOTE, filePathShownOf, fileShowKindOf, fileTitleOf, sizeTextOf } from './vault-format.js';
import { propertyTagListOf } from './vault-markdown.js';

// What a tab shows: a note in reading view, or a file that is no note by its bytes.
//
//   <VaultEntry store fileId isEditable />
//
// A NOTE is drawn from its model (vault-markdown.js: the nodes of its text, with what Obsidian
// writes beyond Markdown marked) by the fragment renderer of the page; the elements below draw what
// was marked. A link of the vault is whatever the service resolved it to (store.linkFollow): the
// page guesses no target. isEditable is handed down and false for now: a note is read here, and
// what would write it later stands behind this one prop.

const EMBED_DEPTH_MAX = 2;
const TRANSFORM_LIST = [];
const NoteContext = createContext(null);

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

const isNewTabOf = (event) => event.ctrlKey || event.metaKey || event.button === 1;

// a link of the note: of the vault (data-vault-link), to a place of the note itself (#…), or outside
const NoteLink = observer(function NoteLink({ href, children, node, ...rest }) {
	const context = useContext(NoteContext);
	const indexText = rest['data-vault-link'];
	if (indexText !== undefined) {
		const linkRender = context.model.linkRenderList[Number(indexText)];
		const dst = linkRender?.link?.dstFile ?? null;
		const isResolved = Boolean(linkRender?.link?.dst);
		const says = isResolved ? (dst ? filePathShownOf(dst) : linkRender.raw) : `"${linkRender?.raw ?? ''}" is not in this vault yet`;
		return (
			<a
				href="#" className="obr-link" data-unresolved={isResolved ? undefined : ''} title={says}
				onClick={(event) => { event.preventDefault(); context.store.linkFollow(linkRender, { isNewTab: isNewTabOf(event) }); }}
				onAuxClick={(event) => { if (event.button === 1) { event.preventDefault(); context.store.linkFollow(linkRender, { isNewTab: true }); } }}
			>{children}</a>
		);
	}
	const target = String(href ?? '');
	if (target.startsWith('#')) {
		// a footnote and its way back: shown inside the note, the address untouched
		return <a href={target} className="obr-link" onClick={(event) => { event.preventDefault(); context.anchorShow(target.slice(1)); }}>{children}</a>;
	}
	return <a href={target} className="obr-link obr-link-external" target="_blank" rel="noopener noreferrer" title={target}>{children}<ExternalLink size={11} aria-hidden="true" /></a>;
});

function NoteTag({ children, ...rest }) {
	const context = useContext(NoteContext);
	const tag = rest['data-tag'] ?? '';
	return <a href="#" className="obr-tag" title={`Search #${tag} in the notes`} onClick={(event) => { event.preventDefault(); context.store.searchShow(); context.store.searchQuerySet(`#${tag}`); }}>{children}</a>;
}

function NoteCallout({ children, ...rest }) {
	const kind = String(rest['data-callout'] ?? 'note');
	const define = CALLOUT_BY_KIND[kind] ?? CALLOUT_BY_KIND.note;
	const Icon = define.icon;
	const title = rest['data-title'] || `${kind.charAt(0).toUpperCase()}${kind.slice(1)}`;
	const fold = rest['data-fold'];
	const head = <><Icon size={15} aria-hidden="true" /><span>{title}</span></>;
	if (fold === '+' || fold === '-') {
		return (
			<details className="obr-callout" data-tone={define.tone} open={fold === '+'}>
				<summary className="obr-callout-title">{head}</summary>
				<div className="obr-callout-body">{children}</div>
			</details>
		);
	}
	return (
		<div className="obr-callout" data-tone={define.tone}>
			<div className="obr-callout-title">{head}</div>
			<div className="obr-callout-body">{children}</div>
		</div>
	);
}

function NoteHeading(level) {
	const Tag = `h${level}`;
	return function Heading({ children, node, ...rest }) {
		return <Tag {...rest}>{children}</Tag>;
	};
}

// something of the vault shown in place: a picture, a pdf, sound, a film, another note, or the name of a file
const NoteEmbed = observer(function NoteEmbed(props) {
	const context = useContext(NoteContext);
	const { store, entry, depth } = context;
	const linkRender = context.model.linkRenderList[Number(props['data-vault-link'])];
	const isBlock = props['data-block'] === 'true';
	const file = linkRender?.link?.dstFile ?? null;
	if (!linkRender?.link?.dst || !file) {
		return <span className="obr-embed-missing" title="This file is not in the vault yet">{linkRender?.raw ?? ''}</span>;
	}
	const open = (event) => { event.preventDefault(); store.linkFollow(linkRender, { isNewTab: isNewTabOf(event) }); };
	if (file.kind === KIND_NOTE) {
		if (depth >= EMBED_DEPTH_MAX) return <a href="#" className="obr-link" onClick={open}>{fileTitleOf(file)}</a>;
		return <NoteEmbedNote store={store} file={file} linkRender={linkRender} depth={depth + 1} onOpen={open} />;
	}
	const answer = entry.urlByFileId?.[file.fileId];
	const showKind = fileShowKindOf(file);
	const size = linkRender.size;
	if (!answer) return <span className="obr-embed-wait" data-block={isBlock ? '' : undefined}><CircularProgress size={12} /> <span>{file.name}</span></span>;
	if (!answer.url) return <span className="obr-embed-missing" title={answer.message || 'The file could not be read'}>{file.name}: {answer.message || 'not read'}</span>;
	if (showKind === 'image') {
		const image = <img className="obr-embed-image" src={answer.url} alt={linkRender.label || file.name} title={file.name} loading="lazy" width={size?.width || undefined} height={size?.height || undefined} onClick={open} />;
		if (!store.isRefreshAllowed) return image;
		// a picture read again from the disk at home, not from what the agent kept (shown over it while pointed at)
		return (
			<span className="obr-embed-image-wrap">
				{image}
				<Tooltip title="Read this picture again from the disk at home">
					<IconButton className="obr-embed-refresh" size="small" aria-label="Read this picture again from the disk at home"
						onClick={(event) => { event.preventDefault(); event.stopPropagation(); void store.assetRefresh(entry.file.fileId, file.fileId); }}>
						<RefreshCw size={14} />
					</IconButton>
				</Tooltip>
			</span>
		);
	}
	if (showKind === 'pdf') return <iframe className="obr-embed-pdf" src={answer.url} title={file.name} style={size?.height ? { height: size.height } : undefined} />;
	if (showKind === 'audio') return <audio className="obr-embed-audio" src={answer.url} controls preload="none" />;
	if (showKind === 'video') return <video className="obr-embed-video" src={answer.url} controls preload="metadata" width={size?.width || undefined} />;
	return <a className="obr-embed-file" href={answer.url} target="_blank" rel="noopener noreferrer" title={`${file.name} · ${sizeTextOf(file.size)}`}><FileText size={14} aria-hidden="true" /><span>{file.name}</span></a>;
});

// another note shown in place: read when it is drawn, its own links working as in its own tab
const NoteEmbedNote = observer(function NoteEmbedNote({ store, file, linkRender, depth, onOpen }) {
	useEffect(() => { void store.entryEnsure(file.fileId); }, [store, file.fileId]);
	const entry = store.entryById[file.fileId];
	return (
		<div className="obr-embed-note">
			<a href="#" className="obr-embed-note-title" title="Open this note" onClick={onOpen}>{linkRender.label || fileTitleOf(file)}</a>
			{!entry || entry.state === 'loading' ? <div className="obr-embed-wait"><CircularProgress size={12} /> <span>Reading…</span></div>
				: entry.state === 'error' ? <div className="obr-embed-missing">{entry.message}</div>
					: <NoteBody store={store} entry={entry} depth={depth} />}
		</div>
	);
});

// the words of what a node holds, as one text (the lines of a fenced block)
function textOfChildren(children) {
	if (children === null || children === undefined || typeof children === 'boolean') return '';
	if (typeof children === 'string' || typeof children === 'number') return String(children);
	if (Array.isArray(children)) return children.map(textOfChildren).join('');
	return textOfChildren(children.props?.children);
}

// a fenced block of code, drawn by the code block of the page (highlighted, copied by its button) as a
// block of a document is. math the page drew already (katex), and anything else that is not one code
// element, stays as it was drawn
function NoteCode({ children, node, ...rest }) {
	const list = Array.isArray(children) ? children.filter((one) => one !== '\n') : [children];
	const code = list.length === 1 ? list[0] : null;
	const className = String(code?.props?.className ?? '');
	if (!code || code.type !== 'code' || /\bmath\b/.test(className)) return <pre className="obr-pre" {...rest}>{children}</pre>;
	const lang = (/language-([^\s]+)/.exec(className) ?? [])[1] ?? '';
	return <DynamicCodeBlock code={textOfChildren(code.props.children).replace(/\n$/, '')} lang={lang} codeblock={{ className: 'my-4', 'data-language': lang }} />;
}

const COMPONENTS = {
	a: NoteLink,
	pre: NoteCode,
	'vault-embed': NoteEmbed,
	'vault-tag': NoteTag,
	'vault-callout': NoteCallout,
	h1: NoteHeading(1), h2: NoteHeading(2), h3: NoteHeading(3), h4: NoteHeading(4), h5: NoteHeading(5), h6: NoteHeading(6),
	table: ({ children, node, ...rest }) => <div className="obr-table-wrap"><table {...rest}>{children}</table></div>,
	img: ({ node, ...rest }) => <img className="obr-embed-image" loading="lazy" {...rest} />,
	input: ({ node, ...rest }) => <input {...rest} readOnly />,
};

// the text of a note, drawn
export const NoteBody = observer(function NoteBody({ store, entry, depth = 0, bodyRef }) {
	const model = entry.model;
	const hostRef = useRef(null);
	const content = useMemo(() => {
		try {
			return { node: markdownFragmentRender({ nodeList: model.nodeList, transformList: TRANSFORM_LIST, components: COMPONENTS }) };
		} catch (error) {
			return { message: String(error?.message ?? error) };
		}
	}, [model]);
	const context = useMemo(() => ({
		store, entry, model, depth,
		anchorShow: (id) => {
			const host = hostRef.current;
			const target = host?.querySelector(`#${CSS.escape(id)}`) ?? host?.querySelector(`#${CSS.escape(`user-content-${id}`)}`);
			target?.scrollIntoView({ block: 'center', behavior: 'smooth' });
		},
	}), [store, entry, model, depth]);
	return (
		<NoteContext.Provider value={context}>
			<div className="obr-markdown" ref={(element) => { hostRef.current = element; if (bodyRef) bodyRef.current = element; }}>
				{content.message !== undefined ? <p role="alert">This note could not be drawn: {content.message}</p> : content.node}
			</div>
		</NoteContext.Provider>
	);
});

function NoteProperties({ store, propertyList }) {
	if (!propertyList?.length) return null;
	const tagList = propertyTagListOf(propertyList);
	const rowList = propertyList.filter((one) => !['tags', 'tag'].includes(one.key.toLowerCase()));
	return (
		<div className="obr-property" aria-label="Properties of the note">
			{rowList.map((one) => (
				<div className="obr-property-row" key={one.key}>
					<span className="obr-property-key">{one.key}</span>
					<span className="obr-property-value">{one.valueList.join(', ')}</span>
				</div>
			))}
			{tagList.length > 0 ? (
				<div className="obr-property-row">
					<span className="obr-property-key">tags</span>
					<span className="obr-property-value obr-property-tags">
						{tagList.map((tag) => <Chip key={tag} size="small" label={`#${tag}`} onClick={() => { store.searchShow(); store.searchQuerySet(`#${tag}`); }} />)}
					</span>
				</div>
			) : null}
		</div>
	);
}

// a note in reading view: its name, when it was changed, its properties, its text
const NoteView = observer(function NoteView({ store, entry, isEditable }) {
	const bodyRef = useRef(null);
	const scrollRef = useRef(null);
	const file = entry.file;
	const headingAsk = store.headingAsk;
	// a heading asked for (the outline, a link to a heading) is brought into sight
	useEffect(() => {
		if (!headingAsk || headingAsk.fileId !== file.fileId) return;
		const target = bodyRef.current?.querySelector(`[data-heading="${headingAsk.index}"]`);
		target?.scrollIntoView({ block: 'start', behavior: 'smooth' });
	}, [headingAsk, file.fileId]);
	// a note opened starts at its top; one gone back or forward to, or the note of a tab shown again,
	// as far down as it was read (store.scrollAsk)
	const scrollAsk = store.scrollAsk;
	const tabId = store.tabIdActive;
	useEffect(() => {
		const isAsked = scrollAsk && scrollAsk.fileId === file.fileId && scrollAsk.tabId === tabId;
		scrollRef.current?.scrollTo({ top: isAsked ? scrollAsk.scrollTop : 0 });
	}, [file.fileId, scrollAsk, tabId]);
	return (
		<div className="obr-note-scroll" ref={scrollRef} data-editable={isEditable ? '' : undefined}
			onScroll={(event) => store.tabScrollSet(tabId, event.currentTarget.scrollTop)}>
			<article className="obr-note">
				<h1 className="obr-note-title">{fileTitleOf(file)}</h1>
				{file.mtimeMs ? <div className="obr-note-meta"><span>changed {timeTextDisplay(new Date(file.mtimeMs))}</span></div> : null}
				<NoteProperties store={store} propertyList={entry.model.propertyList} />
				<NoteBody store={store} entry={entry} bodyRef={bodyRef} />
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

export const VaultEntry = observer(function VaultEntry({ store, fileId, isEditable = false }) {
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
	return <NoteView store={store} entry={entry} isEditable={isEditable} />;
});

