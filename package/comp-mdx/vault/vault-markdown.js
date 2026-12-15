// The text of a note read as Obsidian reads it, for drawing (no React here). The text is parsed by
// the parser of the page (remark with gfm and math: handed in), then what Obsidian writes beyond
// Markdown is found in the tree and marked for the components that draw it:
//
//   [[target]]  [[target#heading|alias]]     a link of the vault        -> <a data-vault-link="n">
//   ![[picture.png|300]]  ![[note]]          something shown in place   -> <vault-embed data-vault-link="n">
//   [words](folder/note.md)  ![](a.png)      the same, written as Markdown
//   #tag                                     a tag                      -> <vault-tag>
//   ==words==                                a highlight                -> <mark>
//   > [!note] Title                          a callout                  -> <vault-callout>
//   %%words%%                                a comment                  -> left out
//   words ^block-id                          the id of a block          -> left out
//   --- … ---  at the top                    the properties of the note -> propertyList
//
// A LINK IS RESOLVED BY THE BACKEND, never guessed here: noteGet answers the links of the note in
// the order of its text (linkList: raw, dst, dstFile). Each link found while drawing takes the next
// one of the same target as written (linkMatcherBuild), so a link in a code block the agent counted
// and the page does not draw moves nothing.
//
//   noteModelBuild({ text, linkList, parse })
//     -> { propertyList, nodeList, outlineList, linkRenderList, embedFileIdList }
//        nodeList         mdast nodes for the fragment renderer of the page (markdownFragmentRender)
//        linkRenderList   [{ index, kind: link | embed, raw, heading, label, size, link }]: what
//                         data-vault-link="n" names; link: the one the backend resolved (null: none)
//        outlineList      [{ index, depth, text }]: its headings; a heading carries data-heading="index"
//        embedFileIdList  the files shown in place that are no note (pictures, a pdf): asked for at once
//
// Pure: tested by vault-markdown.test.js.

export const LINK_CLASS_LINK = 'link';
export const LINK_CLASS_EMBED = 'embed';

const URL_EXTERNAL_PATTERN = /^[a-zA-Z][a-zA-Z0-9+.-]*:|^\/\//;
const FRONTMATTER_PATTERN = /^---[ \t]*\r?\n([\s\S]*?)\r?\n(?:---|\.\.\.)[ \t]*(?:\r?\n|$)/;
// what a text holds beyond Markdown, found from left to right
const INLINE_PATTERN = /(!?)\[\[([^\[\]\n]+?)\]\]|==([^=\n](?:[^\n]*?[^=\n])?)==|%%[\s\S]*?%%|(^|[\s(（、，。])#([^\s#.,;:!?()[\]{}'"<>\\|`~^&*+=%$@，。、；：！？]+)/g;
const CALLOUT_PATTERN = /^\[!([A-Za-z0-9_-]+)\]([+-]?)[ \t]*([^\n]*)/;
const BLOCK_ID_PATTERN = /[ \t]\^[A-Za-z0-9-]+[ \t]*$/;
const TAG_HAS_LETTER_PATTERN = /[^\d/_-]/;

export const targetIsExternal = (target) => URL_EXTERNAL_PATTERN.test(String(target ?? '').trim());

// ------------------------------------------------------------------ properties

function scalarRead(textInput) {
	const text = String(textInput ?? '').trim();
	if ((text.startsWith('"') && text.endsWith('"') && text.length >= 2) || (text.startsWith("'") && text.endsWith("'") && text.length >= 2)) return text.slice(1, -1);
	return text;
}

// the properties at the top of a note (its frontmatter), as a list of a key and its values: flat
// keys, a value, a list in brackets or as "- " lines. anything deeper is kept as the text it is
export function frontmatterSplit(textInput) {
	const text = String(textInput ?? '').replace(/^﻿/, '');
	const match = FRONTMATTER_PATTERN.exec(text);
	if (!match) return { propertyList: [], body: text, lineOffset: 0 };
	const propertyList = [];
	let current = null;
	for (const line of match[1].split(/\r?\n/)) {
		if (!line.trim() || line.trim().startsWith('#')) continue;
		const item = /^\s+-\s+(.*)$/.exec(line) ?? /^-\s+(.*)$/.exec(line);
		if (item && current) {
			current.valueList.push(scalarRead(item[1]));
			continue;
		}
		const pair = /^([^\s:#][^:]*):\s*(.*)$/.exec(line);
		if (!pair) {
			if (current && /^\s+/.test(line)) current.valueList.push(line.trim());
			continue;
		}
		const value = pair[2].trim();
		current = { key: pair[1].trim(), valueList: [] };
		if (value.startsWith('[') && value.endsWith(']')) current.valueList = value.slice(1, -1).split(',').map(scalarRead).filter(Boolean);
		else if (value && value !== '|' && value !== '>') current.valueList = [scalarRead(value)];
		propertyList.push(current);
	}
	return { propertyList, body: text.slice(match[0].length), lineOffset: match[0].split('\n').length - 1 };
}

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

function rawKey(raw) {
	let text = String(raw ?? '').trim();
	try {
		text = decodeURIComponent(text);
	} catch {
		// a text that is no encoding stays as it is
	}
	if (text.startsWith('<') && text.endsWith('>')) text = text.slice(1, -1).trim();
	return text.normalize('NFC').toLowerCase();
}

const linkClassOf = (linkKind) => (linkKind === 'embed' || linkKind === 'mdImage' ? LINK_CLASS_EMBED : LINK_CLASS_LINK);

// the links the backend resolved, taken in the order of the text: take(linkClass, raw) answers the
// next one written that way, of that class first, of the other class when there is none left
export function linkMatcherBuild(linkList) {
	const queueByKey = new Map();
	for (const link of linkList ?? []) {
		// a wiki link's raw may come with its alias: the target alone is what is compared
		const raw = String(link?.raw ?? '').split('|')[0];
		for (const key of [`${linkClassOf(link?.linkKind)}|${rawKey(raw)}`, `*|${rawKey(raw)}`]) {
			if (!queueByKey.has(key)) queueByKey.set(key, []);
			queueByKey.get(key).push(link);
		}
	}
	const takenSet = new Set();
	const takeOf = (key) => {
		const queue = queueByKey.get(key) ?? [];
		while (queue.length > 0) {
			const link = queue.shift();
			if (takenSet.has(link)) continue;
			takenSet.add(link);
			return link;
		}
		return null;
	};
	return { take: (linkClass, raw) => takeOf(`${linkClass}|${rawKey(raw)}`) ?? takeOf(`*|${rawKey(raw)}`) };
}

// ------------------------------------------------------------------- the tree

const textOf = (node) => {
	if (!node) return '';
	if (typeof node.value === 'string') return node.value;
	return (node.children ?? []).map(textOf).join('');
};

// one text split into what it holds: [{ type: text | wiki | embed | mark | tag, … }]
export function inlineSplit(textInput) {
	const text = String(textInput ?? '');
	const partList = [];
	let last = 0;
	const push = (value) => { if (value) partList.push({ type: 'text', value }); };
	INLINE_PATTERN.lastIndex = 0;
	let match;
	while ((match = INLINE_PATTERN.exec(text)) !== null) {
		const whole = match[0];
		if (match[2] !== undefined) {
			push(text.slice(last, match.index));
			partList.push({ type: match[1] ? 'embed' : 'wiki', ...wikiTargetRead(match[2]) });
		} else if (match[3] !== undefined) {
			push(text.slice(last, match.index));
			partList.push({ type: 'mark', value: match[3] });
		} else if (whole.startsWith('%%')) {
			push(text.slice(last, match.index));
		} else if (match[5] !== undefined) {
			// a number alone (#1) is no tag
			if (!TAG_HAS_LETTER_PATTERN.test(match[5])) continue;
			push(text.slice(last, match.index) + match[4]);
			partList.push({ type: 'tag', value: match[5] });
		}
		last = match.index + whole.length;
	}
	push(text.slice(last));
	return partList;
}

const SKIP_TYPE_SET = new Set(['code', 'inlineCode', 'math', 'inlineMath', 'html', 'link', 'linkReference', 'definition', 'yaml']);

function modelBuild(tree, linkList) {
	const matcher = linkMatcherBuild(linkList);
	const linkRenderList = [];
	const outlineList = [];
	const linkAdd = (kind, { raw, target, heading, label, size }) => {
		const index = linkRenderList.length;
		linkRenderList.push({ index, kind, raw, target: target ?? raw, heading: heading ?? '', label, size: size ?? null, link: matcher.take(kind, raw) });
		return index;
	};
	const linkNode = (index, label) => ({ type: 'link', url: '#', children: [{ type: 'text', value: label }], data: { hProperties: { dataVaultLink: String(index) } } });
	const embedNode = (index) => ({ type: 'link', url: '#', children: [], data: { hName: 'vault-embed', hProperties: { dataVaultLink: String(index) } } });

	const textNodeMap = (node) => {
		const partList = inlineSplit(node.value);
		if (partList.length === 1 && partList[0].type === 'text' && partList[0].value === node.value) return [node];
		return partList.map((part) => {
			if (part.type === 'text') return { type: 'text', value: part.value };
			if (part.type === 'mark') return { type: 'emphasis', children: [{ type: 'text', value: part.value }], data: { hName: 'mark' } };
			if (part.type === 'tag') return { type: 'link', url: '#', children: [{ type: 'text', value: `#${part.value}` }], data: { hName: 'vault-tag', hProperties: { dataTag: part.value } } };
			if (part.type === 'embed') return embedNode(linkAdd(LINK_CLASS_EMBED, { ...part, label: linkLabelOf(part) }));
			return linkNode(linkAdd(LINK_CLASS_LINK, { ...part, label: linkLabelOf(part) }), linkLabelOf(part));
		});
	};

	const walk = (parent) => {
		if (!Array.isArray(parent.children)) return;
		const childList = [];
		for (const node of parent.children) {
			if (node.type === 'text') {
				childList.push(...textNodeMap(node));
				continue;
			}
			if (node.type === 'link' && !targetIsExternal(node.url) && !String(node.url ?? '').startsWith('#')) {
				// a link of the vault written as Markdown: [words](folder/note.md#heading)
				const read = wikiTargetRead(node.url);
				const index = linkAdd(LINK_CLASS_LINK, { ...read, raw: node.url, label: textOf(node) || read.target });
				childList.push({ ...node, url: '#', data: { ...(node.data ?? {}), hProperties: { ...(node.data?.hProperties ?? {}), dataVaultLink: String(index) } } });
				continue;
			}
			if (node.type === 'image' && !targetIsExternal(node.url)) {
				const read = wikiTargetRead(node.url);
				const sizeMatch = /^(\d+)(?:x(\d+))?$/.exec(String(node.alt ?? '').split('|').pop().trim());
				childList.push(embedNode(linkAdd(LINK_CLASS_EMBED, {
					...read, raw: node.url, label: node.alt || read.target,
					size: sizeMatch ? { width: Number(sizeMatch[1]), height: sizeMatch[2] ? Number(sizeMatch[2]) : 0 } : null,
				})));
				continue;
			}
			if (SKIP_TYPE_SET.has(node.type)) {
				childList.push(node);
				continue;
			}
			if (node.type === 'heading') {
				const index = outlineList.length;
				walk(node);
				outlineList.push({ index, depth: Number(node.depth) || 1, text: textOf(node).replace(BLOCK_ID_PATTERN, '').trim() });
				node.data = { ...(node.data ?? {}), hProperties: { ...(node.data?.hProperties ?? {}), dataHeading: String(index) } };
				childList.push(node);
				continue;
			}
			if (node.type === 'blockquote') calloutMark(node);
			walk(node);
			if (node.type === 'paragraph') {
				blockIdDrop(node);
				// something shown in place that stands alone in its paragraph is a block of its own
				const solidList = (node.children ?? []).filter((child) => !(child.type === 'text' && !child.value.trim()));
				if (solidList.length === 1 && solidList[0].data?.hName === 'vault-embed') {
					childList.push({ ...solidList[0], data: { ...solidList[0].data, hProperties: { ...solidList[0].data.hProperties, dataBlock: 'true' } } });
					continue;
				}
				if (solidList.length === 0 && (node.children ?? []).length > 0) continue;
			}
			childList.push(node);
		}
		parent.children = childList;
	};

	walk(tree);
	return { linkRenderList, outlineList };
}

// > [!note] Title  …: the quote is a callout; its first line gives its kind and its title
function calloutMark(node) {
	const first = node.children?.[0];
	const firstText = first?.type === 'paragraph' ? first.children?.[0] : null;
	if (firstText?.type !== 'text') return;
	const match = CALLOUT_PATTERN.exec(firstText.value);
	if (!match) return;
	const rest = firstText.value.slice(match[0].length).replace(/^\r?\n/, '');
	if (rest) firstText.value = rest;
	else first.children.shift();
	// a break right after the title line belongs to the title
	if (first.children[0]?.type === 'break') first.children.shift();
	if (first.children.length === 0) node.children.shift();
	node.data = {
		...(node.data ?? {}), hName: 'vault-callout',
		hProperties: { dataCallout: match[1].toLowerCase(), dataTitle: match[3].trim(), dataFold: match[2] },
	};
}

// "words ^block-id" at the end of a paragraph: the id is not read
function blockIdDrop(node) {
	const last = node.children?.[node.children.length - 1];
	if (last?.type === 'text' && BLOCK_ID_PATTERN.test(last.value)) last.value = last.value.replace(BLOCK_ID_PATTERN, '');
}

// An item written as its marker alone ("-", "*", "1.") right under a line of a list, as Obsidian
// writes an empty item:
//
//   - 20261007
//   	-                 Obsidian: an empty item. CommonMark: an empty item may not break into the
//   	- ![[a.png]]      line above it, so "-" is read as the underline of a heading (20261007 becomes
//                        a heading) and "*" or "1." as words of that line
//
// it is given the empty comment react-doc writes for an item without text (rehype-list-item.js of
// react-doc: such an item is drawn as an empty row), so the parser reads it as an item. what is in a
// fenced block is left alone, and no line moves (the lines of links stay where the agent counted them).
const FENCE_PATTERN = /^ {0,3}(`{3,}|~{3,})/;
const LIST_ITEM_PATTERN = /^\s*(?:[-*+]|\d{1,9}[.)])[ \t]+\S/;
const LIST_ITEM_EMPTY_PATTERN = /^\s*(?:[-*+]|\d{1,9}[.)])[ \t]*$/;
export const LIST_ITEM_EMPTY_MARK = '<!---->';

export function listItemEmptyMark(textInput) {
	const lineList = String(textInput ?? '').split('\n');
	let fence = '';
	// the line before is text of a list: an item, or a line of an item under it
	let isInList = false;
	for (let index = 0; index < lineList.length; index += 1) {
		const line = lineList[index].replace(/\r$/, '');
		const fenceMatch = FENCE_PATTERN.exec(line);
		if (fence) {
			if (fenceMatch && fenceMatch[1][0] === fence[0] && fenceMatch[1].length >= fence.length) fence = '';
			continue;
		}
		if (fenceMatch) {
			fence = fenceMatch[1];
			isInList = false;
			continue;
		}
		if (!line.trim()) {
			isInList = false;
			continue;
		}
		if (LIST_ITEM_EMPTY_PATTERN.test(line)) {
			if (isInList) lineList[index] = lineList[index].replace(/[ \t]*(\r?)$/, ` ${LIST_ITEM_EMPTY_MARK}$1`);
			continue;
		}
		if (LIST_ITEM_PATTERN.test(line)) isInList = true;
		// a line at the margin that is no item ends the list; an indented one is a line of the item above
		else if (!/^\s/.test(line)) isInList = false;
	}
	return lineList.join('\n');
}

// the model of a note for drawing. parse(text) -> an mdast root (markdownParse of the page)
export function noteModelBuild({ text, linkList, parse }) {
	const { propertyList, body, lineOffset } = frontmatterSplit(text);
	const tree = parse(listItemEmptyMark(body));
	const { linkRenderList, outlineList } = modelBuild(tree, linkList);
	const embedFileIdList = [];
	for (const one of linkRenderList) {
		const file = one.link?.dstFile;
		if (one.kind === LINK_CLASS_EMBED && file && file.kind !== 'note' && file.kind !== 'dir' && !embedFileIdList.includes(file.fileId)) embedFileIdList.push(file.fileId);
	}
	return { propertyList, nodeList: tree.children ?? [], outlineList, linkRenderList, embedFileIdList, lineOffset };
}

// the tags a note names in its properties (tags: [a, b]), without their "#"
export function propertyTagListOf(propertyList) {
	const found = (propertyList ?? []).find((one) => one.key.toLowerCase() === 'tags' || one.key.toLowerCase() === 'tag');
	return (found?.valueList ?? []).flatMap((one) => String(one).split(/[\s,]+/)).map((one) => one.replace(/^#/, '')).filter(Boolean);
}
