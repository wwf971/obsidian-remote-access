// How the live editor draws what Obsidian writes beyond Markdown: kinds of the editor
// (@Yamd/code-mirror/doc/kind.md), read from the nodes of obsidian-syntax.js and of the editor's own
// syntaxes. obsidian-live.js puts them into the config of the editor of one note.
//
//   [[target|alias]]         the alias, or the target, as a link of the vault      (kind wikiLink: replaces the editor's)
//   [words](folder/note.md)  the same, written as Markdown                         (kind link: replaces the editor's)
//   ![[file]]  ![](a.png)    the file shown in place: a widget                     (vaultEmbed, vaultImage)
//   #tag                     a tag: a press on it searches it                      (vaultTag)
//   %%words%%  ^block-id     not there where the note is read, dimmed where it is edited
//   a claim[^1]  [^1]: …     a footnote and where it is written
//   > [!note] Title          a callout: a widget; its source opens on a press, where the note is edited
//
// A LINK OF THE VAULT IS DRAWN WITHOUT KNOWING WHERE IT LEADS: it carries its target as written
// (data-vault-raw) and a name of it in the page (data-vault-key). Where it leads is the service's
// answer, which the note view looks up when the link is pressed, and gives its look by a rule
// naming the keys that lead somewhere (VaultNote.jsx). So a drawing never goes stale when the links
// of a note are read again.

import { blockPartBuild, hiddenWidgetGet, kindDefine, part, unitSourceOpen, KIND_LAYER_BLOCK, KIND_LAYER_INLINE, REVEAL_SOURCE } from '../external/live-editor.js';
import { calloutRead, quoteBodyRead, targetIsExternal, vaultKeyOf, wikiTargetRead } from '../vault/vault-markdown.js';

const CLASS_SYNTAX = 'lv-syntax';
const IMAGE_EXT_PATTERN = /\.(png|jpe?g|gif|webp|svg|bmp|avif|ico)$/i;

// what a link of the vault carries in the page
function vaultAttributeGet(entryId, raw, linkClass) {
	return { 'data-vault-raw': raw, 'data-vault-key': vaultKeyOf(entryId, raw), 'data-vault-class': linkClass };
}

// the kinds of one note
//   entryId   the id of the file the note is: part of the name of its links in the page
//   EmbedWidget, CalloutWidget   the React components drawing a file shown in place and a callout
export function obsidianKindListBuild({ entryId, EmbedWidget, CalloutWidget }) {
	// [[target|alias]]: the alias, or the target, as a link; its marks never shown
	const kindWikiLink = kindDefine({
		name: 'wikiLink',
		layer: KIND_LAYER_INLINE,
		nodeList: ['WikiLink'],
		read(node, context) {
			const target = node.node.getChild('WikiLinkTarget');
			if (!target) return undefined;
			const alias = node.node.getChild('WikiLinkAlias');
			const shown = alias || target;
			return { shownFrom: shown.from, shownTo: shown.to, raw: context.textGet(target.from, target.to).trim(), targetFrom: target.from, targetTo: target.to };
		},
		frame: (thing) => ({ partList: [[thing.from, thing.data.shownFrom], [thing.data.shownTo, thing.to]], contentFrom: thing.data.shownFrom, contentTo: thing.data.shownTo }),
		link: (thing) => ({ href: thing.data.raw, hrefFrom: thing.data.targetFrom, hrefTo: thing.data.targetTo, linkKind: 'wiki' }),
		draw(thing) {
			const { shownFrom, shownTo, raw } = thing.data;
			return [
				part.hide(thing.from, shownFrom),
				part.mark(shownFrom, shownTo, { class: 'lv-link obr-vault-link', attributes: vaultAttributeGet(entryId, raw, 'link') }),
				// the caret at the end of a link stands after its closing marks: what is typed there goes on
				// after the link, as in Obsidian. (typed before them it would change where the link leads)
				part.hide(shownTo, thing.to, { caret: 'after' }),
			];
		},
	});

	// [words](address): a link of the web as the editor draws it; an address that is none of the web
	// is a file of the vault, a link like a wiki link
	const kindLink = kindDefine({
		name: 'link',
		layer: KIND_LAYER_INLINE,
		nodeList: ['Link'],
		read(node, context) {
			const markList = node.node.getChildren('LinkMark');
			const url = node.node.getChild('URL');
			if (!url || markList.length < 2) return undefined;
			const textFrom = markList[0].to;
			const textTo = markList[1].from;
			if (textTo <= textFrom) return undefined;
			return { textFrom, textTo, href: context.textGet(url.from, url.to).replace(/^<|>$/g, ''), hrefFrom: url.from, hrefTo: url.to };
		},
		frame: (thing) => ({ partList: [[thing.from, thing.data.textFrom], [thing.data.textTo, thing.to]], contentFrom: thing.data.textFrom, contentTo: thing.data.textTo }),
		link: (thing) => ({ href: thing.data.href, hrefFrom: thing.data.hrefFrom, hrefTo: thing.data.hrefTo, linkKind: 'link' }),
		draw(thing) {
			const { textFrom, textTo, href } = thing.data;
			const isVault = href !== '' && !targetIsExternal(href) && !href.startsWith('#');
			return [
				part.hide(thing.from, textFrom),
				part.mark(textFrom, textTo, isVault
					? { class: 'lv-link obr-vault-link', attributes: vaultAttributeGet(entryId, href, 'link') }
					: { class: 'lv-link', attributes: { 'data-href': href } }),
				part.hide(textTo, thing.to),
			];
		},
	});

	// what an embed draws: the widget in place of its source; its source where it was opened (the
	// note is edited, and it was pressed)
	function embedDraw(thing, context, nodeName, anchorOffset) {
		if (context.isRevealed) return { partList: [part.mark(thing.from, thing.to, { class: CLASS_SYNTAX })], isChildSkipped: true };
		const { raw, alias, size, isAlone } = thing.data;
		const isReadOnly = context.modeDef.isReadOnly;
		// a picture stands in its line; anything else (a pdf, a film, another note) takes a row
		const isRow = !IMAGE_EXT_PATTERN.test(wikiTargetRead(raw).target);
		return {
			partList: [part.widget(thing.from, thing.to, {
				type: 'vaultEmbed',
				key: `${isReadOnly ? 'r' : 'e'}|${raw}|${alias}|${size ? `${size.width}x${size.height}` : ''}|${isAlone ? 'a' : ''}`,
				className: `obr-embed-widget${isRow ? ' obr-embed-row' : ''}`,
				isRow,
				Comp: EmbedWidget,
				props: { data: { raw, label: alias, size, isBlock: isAlone || isRow }, config: { isReadOnly, format: context.format } },
				textFallback: raw,
				eventHandle(eventType, _eventData, { view, el }) {
					if (eventType === 'sourceOpen' && !view.state.readOnly) unitSourceOpen(view, el, [nodeName], (found) => found.from + anchorOffset);
				},
			})],
			isChildSkipped: true,
		};
	}

	// whether a thing in a line is all its paragraph holds
	function aloneIs(node, context) {
		const parent = node.node.parent;
		if (!parent || parent.name !== 'Paragraph') return false;
		return context.textGet(parent.from, node.from).trim() === '' && context.textGet(node.to, parent.to).trim() === '';
	}

	// ![[file|300]]: the file shown in place
	const kindEmbed = kindDefine({
		name: 'vaultEmbed',
		layer: KIND_LAYER_INLINE,
		nodeList: ['VaultEmbed'],
		reveal: REVEAL_SOURCE,
		read(node, context) {
			const target = node.node.getChild('VaultEmbedTarget');
			if (!target) return undefined;
			const aliasNode = node.node.getChild('VaultEmbedAlias');
			const read = wikiTargetRead(`${context.textGet(target.from, target.to)}${aliasNode ? `|${context.textGet(aliasNode.from, aliasNode.to)}` : ''}`);
			return { raw: read.raw, alias: read.alias, size: read.size, isAlone: aloneIs(node, context) };
		},
		draw: (thing, context) => embedDraw(thing, context, 'VaultEmbed', 3),
	});

	// ![alt](a.png): a picture of the vault written as Markdown, shown in place the same way; one of
	// the web is the editor's own picture (this kind says it is none of its, and the editor's is asked)
	const kindImage = kindDefine({
		name: 'vaultImage',
		layer: KIND_LAYER_INLINE,
		nodeList: ['Image'],
		reveal: REVEAL_SOURCE,
		read(node, context) {
			const markList = node.node.getChildren('LinkMark');
			const url = node.node.getChild('URL');
			if (!url || markList.length < 2) return undefined;
			const src = context.textGet(url.from, url.to).replace(/^<|>$/g, '');
			if (!src || targetIsExternal(src)) return undefined;
			const alt = context.textGet(markList[0].to, markList[1].from);
			const sizeMatch = /^(\d+)(?:x(\d+))?$/.exec(alt.split('|').pop().trim());
			return {
				raw: src, alias: sizeMatch ? '' : alt, isAlone: aloneIs(node, context),
				size: sizeMatch ? { width: Number(sizeMatch[1]), height: sizeMatch[2] ? Number(sizeMatch[2]) : 0 } : null,
			};
		},
		draw: (thing, context) => embedDraw(thing, context, 'Image', 2),
	});

	// #tag
	const kindTag = kindDefine({
		name: 'vaultTag',
		layer: KIND_LAYER_INLINE,
		nodeList: ['VaultTag'],
		read: (node, context) => ({ tag: context.textGet(node.from + 1, node.to) }),
		draw: (thing) => [part.mark(thing.from, thing.to, { class: 'obr-tag', attributes: { 'data-vault-tag': thing.data.tag } })],
	});

	// %%a comment%% in a line, ^block-id at the end of one: dimmed while the note is edited, not there
	// where it is read (as the editor draws a comment of HTML)
	const kindAside = kindDefine({
		name: 'vaultAside',
		layer: KIND_LAYER_INLINE,
		nodeList: ['VaultComment', 'VaultBlockId'],
		draw: (thing, context) => (context.modeDef.isReadOnly
			? [part.hide(thing.from, thing.to)]
			: [part.mark(thing.from, thing.to, { class: 'lv-comment' })]),
	});

	const kindCommentBlock = kindDefine({
		name: 'vaultCommentBlock',
		layer: KIND_LAYER_BLOCK,
		nodeList: ['VaultCommentBlock'],
		draw(thing, context) {
			if (!context.modeDef.isReadOnly) return { partList: [part.line(thing.from, thing.to, { class: 'lv-comment-line' })], isChildSkipped: true };
			return { partList: [blockPartBuild(context, thing.from, thing.to, hiddenWidgetGet()).part], isChildSkipped: true };
		},
	});

	// a claim[^1]: its label raised, its brackets never shown; "[^1]:" where the footnote is written
	const kindFootnote = kindDefine({
		name: 'vaultFootnote',
		layer: KIND_LAYER_INLINE,
		nodeList: ['VaultFootnoteRef', 'VaultFootnoteDef'],
		read(node, context) {
			const label = node.node.getChild('VaultFootnoteLabel');
			if (!label) return undefined;
			return { isDef: node.name === 'VaultFootnoteDef', labelFrom: label.from, labelTo: label.to, label: context.textGet(label.from, label.to) };
		},
		frame: (thing) => ({ partList: [[thing.from, thing.data.labelFrom], [thing.data.labelTo, thing.to]], contentFrom: thing.data.labelFrom, contentTo: thing.data.labelTo }),
		draw(thing) {
			const { isDef, labelFrom, labelTo, label } = thing.data;
			return {
				partList: [
					part.hide(thing.from, labelFrom),
					part.mark(labelFrom, labelTo, { class: isDef ? 'obr-footnote-def' : 'obr-footnote-ref', attributes: { [isDef ? 'data-vault-footnote-def' : 'data-vault-footnote']: label } }),
					part.hide(labelTo, thing.to),
				],
				isChildSkipped: true,
			};
		},
	});

	// > [!note] Title: a quote whose first line names a kind of callout. drawn as one unit (its title
	// with the mark of its kind, what it holds drawn as the Markdown it is, folded or not); where the
	// note is edited, a press on it opens its source in the room it took, as the editor opens a table
	const kindCallout = kindDefine({
		name: 'vaultCallout',
		layer: KIND_LAYER_BLOCK,
		nodeList: ['Blockquote'],
		reveal: REVEAL_SOURCE,
		read(node, context) {
			const { doc } = context;
			const lineFirst = doc.lineAt(node.from);
			const head = calloutRead(quoteBodyRead(doc.sliceString(node.from, lineFirst.to)));
			if (!head) return undefined;
			const raw = doc.sliceString(lineFirst.from, node.to);
			const bodyLineList = quoteBodyRead(raw).split('\n').slice(1);
			return { ...head, raw, body: bodyLineList.join('\n') };
		},
		draw(thing, context) {
			if (context.isRevealed) {
				// its source: its lines as written, as the editor shows the source of a table. nothing inside
				// is drawn, so its lines are the lines the widget stood for and nothing around it moves
				// (a list drawn inside would take the blank line after it off the page)
				return { partList: [part.line(thing.from, thing.to, { class: 'obr-callout-source' })], isChildSkipped: true };
			}
			const { kind, fold, title, body, raw } = thing.data;
			const isReadOnly = context.modeDef.isReadOnly;
			const built = blockPartBuild(context, thing.from, thing.to, {
				type: 'vaultCallout',
				key: `${isReadOnly ? 'r' : 'e'}|${raw}`,
				className: 'obr-callout-widget',
				Comp: CalloutWidget,
				props: { data: { kind, fold, title, body }, config: { isReadOnly, format: context.format } },
				textFallback: title || kind,
				eventHandle(eventType, _eventData, { view, el }) {
					if (eventType === 'sourceOpen' && !view.state.readOnly) unitSourceOpen(view, el, ['Blockquote'], (found) => found.from);
				},
			});
			return { partList: [built.part], isChildSkipped: true };
		},
	});

	return [kindWikiLink, kindLink, kindEmbed, kindImage, kindTag, kindAside, kindCommentBlock, kindFootnote, kindCallout];
}
