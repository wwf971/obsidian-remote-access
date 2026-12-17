// What the page reads of the text of a note beside the editor that draws it (no React, no editor
// here). The note is drawn and edited by the live editor (../live/obsidian-live.js); this module is
// what the STORE needs of the text, and the small readers the editor's kinds share:
//
//   wikiTargetRead('Note#Heading|alias')   what stands inside [[ ]]
//   rawKeyOf(raw), vaultKeyOf(...)         how a link as written is compared, and named in the page
//   calloutRead('[!note]- Title')          the first line of a quote that is a callout
//   outlineRead(text)                      the headings of a note, each with where it stands
//   noteModelBuild({ text, linkList })     what the panels and the drawing need of one note
//
// A LINK IS RESOLVED BY THE SERVICE, never guessed here: noteGet answers the links of the note
// (linkList: raw, dst, dstFile, linkKind). A link drawn is found among them by its target AS
// WRITTEN (rawKeyOf): a target written twice in one note leads to one file, so the order of the
// text is not needed. A link typed since the note was last saved is in no list yet: it is drawn as
// one that leads nowhere until the note is saved, or until the page knows its file (a link put by
// the autocomplete: linkKnownAdd of the store).
//
// Pure: tested by vault-markdown.test.js.

export const LINK_CLASS_LINK = 'link';
export const LINK_CLASS_EMBED = 'embed';

const URL_EXTERNAL_PATTERN = /^[a-zA-Z][a-zA-Z0-9+.-]*:|^\/\//;
const FRONTMATTER_PATTERN = /^---[ \t]*\r?\n(?:[\s\S]*?\r?\n)?(?:---|\.\.\.)[ \t]*(?:\r?\n|$)/;
const CALLOUT_PATTERN = /^\[!([A-Za-z0-9_-]+)\]([+-]?)[ \t]*([^\n]*)$/;
const BLOCK_ID_PATTERN = /[ \t]\^[A-Za-z0-9-]+[ \t]*$/;
const FENCE_PATTERN = /^ {0,3}(`{3,}|~{3,})/;
const HEADING_ATX_PATTERN = /^ {0,3}(#{1,6})(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*$/;
const HEADING_SETEXT_PATTERN = /^ {0,3}(={2,}|-{2,})[ \t]*$/;
// a line a setext underline cannot make a heading of: a quote, an item, a heading, a row, a fence, indented code
const SETEXT_NO_TEXT_PATTERN = /^(?: {0,3}(?:>|[-*+][ \t]|\d{1,9}[.)][ \t]|#{1,6}(?:[ \t]|$)|\||`{3,}|~{3,}|<)| {4,}|\t)/;

export const targetIsExternal = (target) => URL_EXTERNAL_PATTERN.test(String(target ?? '').trim());

// ----------------------------------------------------------------------- links

// what stands inside [[ ]]: { raw (the target as written, with its #heading), target, heading, alias, size }
export function wikiTargetRead(inner) {
	const text = String(inner ?? '');
	const bar = text.indexOf('|');
	const raw = (bar < 0 ? text : text.slice(0, bar)).trim();
	const aliasText = bar < 0 ? '' : text.slice(bar + 1).trim();
	const hash = raw.search(/[#^]/);
	const target = (hash < 0 ? raw : raw.slice(0, hash)).trim();
	const heading = hash < 0 ? '' : raw.slice(hash + 1).replace(/^\^/, '').trim();
	// the alias of something shown in place is its width when it is a number: ![[a.png|300]], ![[a.png|300x200]]
	const sizeMatch = /^(\d+)(?:x(\d+))?$/.exec(aliasText);
	return { raw, target, heading, alias: sizeMatch ? '' : aliasText, size: sizeMatch ? { width: Number(sizeMatch[1]), height: sizeMatch[2] ? Number(sizeMatch[2]) : 0 } : null };
}

// what a link reads as when it has no alias: its target, a heading after " > "
export function linkLabelOf({ target, heading, alias }) {
	if (alias) return alias;
	const name = String(target ?? '');
	if (!heading) return name;
	return name ? `${name} > ${heading}` : heading;
}

// a target as it is compared: its alias left out, what a Markdown link encodes read (%20, <…>), the
// NFC form in lowercase (a name is found whatever its case, and whichever way a Mac wrote its accents)
export function rawKeyOf(raw) {
	let text = String(raw ?? '').split('|')[0].trim();
	try {
		text = decodeURIComponent(text);
	} catch {
		// a text that is no encoding stays as it is
	}
	if (text.startsWith('<') && text.endsWith('>')) text = text.slice(1, -1).trim();
	return text.normalize('NFC').toLowerCase();
}

// a short name of a text, of letters and digits alone: what a selector of the page can hold
export function textHashOf(text) {
	let hash = 0x811c9dc5;
	const value = String(text ?? '');
	for (let index = 0; index < value.length; index += 1) {
		hash ^= value.charCodeAt(index);
		hash = Math.imul(hash, 0x01000193) >>> 0;
	}
	return `${hash.toString(36)}${value.length.toString(36)}`;
}

// the name a link drawn carries in the page (data-vault-key): the note it is written in, and its
// target as it is compared. the rule that gives a link that leads somewhere its look names these
export const vaultKeyOf = (entryId, raw) => `${String(entryId ?? '')}-${textHashOf(rawKeyOf(raw))}`;

export const linkClassOf = (linkKind) => (linkKind === 'embed' || linkKind === 'mdImage' ? LINK_CLASS_EMBED : LINK_CLASS_LINK);

// the links the service resolved, by their target as written: get(raw) answers the one that leads
// somewhere when there is one, else one that leads nowhere, else null (a link the service never saw)
export function linkByRawBuild(linkList) {
	const linkByKey = new Map();
	for (const link of linkList ?? []) {
		const key = rawKeyOf(link?.raw);
		const held = linkByKey.get(key);
		if (!held || (!held.dst && link?.dst)) linkByKey.set(key, link);
	}
	return linkByKey;
}

// ------------------------------------------------------------------- callouts

// "[!note]- Title": the first line of a quote that is a callout -> { kind, fold ('' | + | -), title }, or null
export function calloutRead(lineText) {
	const match = CALLOUT_PATTERN.exec(String(lineText ?? '').trim());
	if (!match) return null;
	return { kind: match[1].toLowerCase(), fold: match[2], title: match[3].trim() };
}

// the lines of a quote as the text they quote: the indentation of their place and one ">" (with the
// space after it) taken off each
export function quoteBodyRead(text) {
	return String(text ?? '').split('\n').map((line) => line.replace(/^[ \t]*>[ \t]?/, '')).join('\n');
}

// -------------------------------------------------------------------- headings

// the words of a heading as they are read: the marks of styles, links and a block id left out
export function headingTextOf(textInput) {
	return String(textInput ?? '')
		.replace(BLOCK_ID_PATTERN, '')
		.replace(/!?\[\[([^\[\]\n]+?)\]\]/g, (_whole, inner) => linkLabelOf(wikiTargetRead(inner)))
		.replace(/!?\[([^\]\n]*)\]\([^)\n]*\)/g, '$1')
		.replace(/(\*\*|__|~~|==|`)/g, '')
		.replace(/(^|[\s(])[*_]([^*_\n]+)[*_](?=$|[\s).,;:!?])/g, '$1$2')
		.replace(/<\/?u>/g, '')
		.trim();
}

// the headings of a note, in the order of its text: [{ index, depth, text, from, line }]
//   from   where the line of the heading starts in the text (what the note view scrolls to)
//   line   its line, from 1
// what stands in the properties at the top, in a fenced block or in a formula on lines of its own is
// no heading
export function outlineRead(textInput) {
	const text = String(textInput ?? '');
	const outlineList = [];
	const frontmatter = FRONTMATTER_PATTERN.exec(text);
	let pos = frontmatter ? frontmatter[0].length : 0;
	let lineNumber = frontmatter ? frontmatter[0].split('\n').length : 1;
	let fence = '';
	let isMath = false;
	// the line before, when a setext underline could make a heading of it: { text, from, line }
	let before = null;
	const add = (depth, words, from, line) => outlineList.push({ index: outlineList.length, depth, text: headingTextOf(words), from, line });
	while (pos <= text.length) {
		const end = text.indexOf('\n', pos);
		const lineTo = end < 0 ? text.length : end;
		const line = text.slice(pos, lineTo).replace(/\r$/, '');
		const fenceMatch = FENCE_PATTERN.exec(line);
		if (fence) {
			if (fenceMatch && fenceMatch[1][0] === fence[0] && fenceMatch[1].length >= fence.length && line.trim() === fenceMatch[1]) fence = '';
			before = null;
		} else if (isMath) {
			if (line.trimEnd().endsWith('$$')) isMath = false;
			before = null;
		} else if (fenceMatch) {
			fence = fenceMatch[1];
			before = null;
		} else if (/^ {0,3}\$\$/.test(line) && !/\$\$[ \t]*$/.test(line.trim().slice(2))) {
			isMath = true;
			before = null;
		} else {
			const atx = HEADING_ATX_PATTERN.exec(line);
			const setext = before ? HEADING_SETEXT_PATTERN.exec(line) : null;
			if (atx) {
				// "#" with nothing after it is no heading yet (the editor draws none either)
				if (atx[2]) add(atx[1].length, atx[2], pos, lineNumber);
				before = null;
			} else if (setext) {
				add(setext[1][0] === '=' ? 1 : 2, before.text, before.from, before.line);
				before = null;
			} else if (line.trim() && !SETEXT_NO_TEXT_PATTERN.test(line)) {
				// a paragraph of several lines is one heading: its first line is where it starts
				before = before ? { ...before, text: `${before.text} ${line.trim()}` } : { text: line.trim(), from: pos, line: lineNumber };
			} else before = null;
		}
		if (end < 0) break;
		pos = end + 1;
		lineNumber += 1;
	}
	return outlineList;
}

// --------------------------------------------------------------------- the model

// what the panels and the drawing need of one note:
//   outlineList       its headings (outlineRead)
//   linkByRaw         the links the service resolved, by their target as written (linkByRawBuild)
//   outgoingList      [{ index, kind: link | embed, raw, target, heading, link }]: what the note names,
//                     as the service listed it, in the order of the text
//   embedFileIdList   the files shown in place that are no note (pictures, a pdf): asked for at once
//   resolvedRawList   the targets as written that lead somewhere: what gives a link its look
export function noteModelBuild({ text, linkList }) {
	const list = linkList ?? [];
	const embedFileIdList = [];
	const resolvedRawList = [];
	const outgoingList = list.map((link, index) => {
		const read = wikiTargetRead(link?.raw);
		const file = link?.dstFile ?? null;
		const kind = linkClassOf(link?.linkKind);
		if (kind === LINK_CLASS_EMBED && file && file.kind !== 'note' && file.kind !== 'dir' && !embedFileIdList.includes(file.fileId)) embedFileIdList.push(file.fileId);
		if (link?.dst) resolvedRawList.push(String(link.raw ?? ''));
		return { index, kind, raw: String(link?.raw ?? ''), target: read.target || String(link?.raw ?? ''), heading: read.heading, link };
	});
	return { outlineList: outlineRead(text), linkByRaw: linkByRawBuild(list), outgoingList, embedFileIdList, resolvedRawList };
}

// the link the service resolved for a target as written, or null
export const modelLinkGet = (model, raw) => model?.linkByRaw?.get(rawKeyOf(raw)) ?? null;
