// What Obsidian writes beyond Markdown, read into nodes of the syntax tree: extensions of the
// Markdown parser of the live editor (@lezer/markdown; @Yamd/code-mirror/doc/kind.md#a-syntax).
// Each is a plain description of the parser's own form, with no import, so it is tested alone
// (obsidian-syntax.test.js); obsidian-live.js names them as syntaxes of the editor.
//
//   ![[picture.png|300]]  ![[note]]    VaultEmbed: VaultEmbedMark VaultEmbedTarget [VaultEmbedMark VaultEmbedAlias] VaultEmbedMark
//   #tag  #a/b                         VaultTag
//   %%words%%                          VaultComment (in a line), VaultCommentBlock (lines of its own)
//   words ^block-id                    VaultBlockId (the id of a block, at the end of its line)
//   a claim[^1]                        VaultFootnoteRef: VaultFootnoteMark VaultFootnoteLabel VaultFootnoteMark
//   [^1]: where it is from             VaultFootnoteDef: the same, with its colon (at the start of a paragraph)
//
// [[wiki links]], ==highlights==, formulas, tables, tasks and the properties at the top are the
// editor's own syntaxes. A callout (> [!note] Title) is a quote: no syntax, a kind reads its first
// line (obsidian-kind.js).

const CHAR_BANG = 33;
const CHAR_HASH = 35;
const CHAR_PERCENT = 37;
const CHAR_BRACKET_OPEN = 91;
const CHAR_CARET = 94;

// ---- ![[something shown in place]] ----

export const embedSyntax = {
	defineNodes: [
		{ name: 'VaultEmbed' },
		{ name: 'VaultEmbedMark' },
		{ name: 'VaultEmbedTarget' },
		{ name: 'VaultEmbedAlias' },
	],
	parseInline: [{
		name: 'VaultEmbed',
		// before a picture of Markdown, which starts with "![" too
		before: 'Image',
		parse(cx, next, pos) {
			if (next !== CHAR_BANG || cx.char(pos + 1) !== CHAR_BRACKET_OPEN || cx.char(pos + 2) !== CHAR_BRACKET_OPEN) return -1;
			const start = pos + 3;
			const text = cx.slice(start, cx.end);
			const end = text.indexOf(']]');
			if (end <= 0) return -1;
			const inner = text.slice(0, end);
			if (inner.includes('[') || inner.includes('\n')) return -1;
			const bar = inner.indexOf('|');
			const childList = [cx.elt('VaultEmbedMark', pos, start)];
			if (bar < 0) childList.push(cx.elt('VaultEmbedTarget', start, start + end));
			else {
				childList.push(cx.elt('VaultEmbedTarget', start, start + bar));
				childList.push(cx.elt('VaultEmbedMark', start + bar, start + bar + 1));
				childList.push(cx.elt('VaultEmbedAlias', start + bar + 1, start + end));
			}
			childList.push(cx.elt('VaultEmbedMark', start + end, start + end + 2));
			return cx.addElement(cx.elt('VaultEmbed', pos, start + end + 2, childList));
		},
	}],
};

// ---- #tag ----

// what a tag is made of: anything but a space and the marks that end a word. a tag of digits
// alone (#1) is none
const TAG_PATTERN = /^#[^\s#.,;:!?()[\]{}'"<>\\|`~^&*+=%$@，。、；：！？]+/;
const TAG_HAS_LETTER_PATTERN = /[^\d/_#-]/;
// what may stand before a tag: the start of the text, a space, an opening mark
const TAG_BEFORE_PATTERN = /^[\s(（、，。「『【]$/;

export function tagReadAt(text, isStartOk) {
	if (!isStartOk) return 0;
	const match = TAG_PATTERN.exec(text);
	if (!match || !TAG_HAS_LETTER_PATTERN.test(match[0])) return 0;
	return match[0].length;
}

export const tagSyntax = {
	defineNodes: [{ name: 'VaultTag' }],
	parseInline: [{
		name: 'VaultTag',
		parse(cx, next, pos) {
			if (next !== CHAR_HASH) return -1;
			const before = pos > cx.offset ? cx.slice(pos - 1, pos) : '';
			const length = tagReadAt(cx.slice(pos, Math.min(cx.end, pos + 200)), before === '' || TAG_BEFORE_PATTERN.test(before));
			return length > 1 ? cx.addElement(cx.elt('VaultTag', pos, pos + length)) : -1;
		},
	}],
};

// ---- %%a comment%% ----

export const commentSyntax = {
	defineNodes: [
		{ name: 'VaultComment' },
		{ name: 'VaultCommentBlock', block: true },
	],
	parseInline: [{
		name: 'VaultComment',
		parse(cx, next, pos) {
			if (next !== CHAR_PERCENT || cx.char(pos + 1) !== CHAR_PERCENT) return -1;
			const end = cx.slice(pos + 2, cx.end).indexOf('%%');
			return end < 0 ? -1 : cx.addElement(cx.elt('VaultComment', pos, pos + 2 + end + 2));
		},
	}],
	parseBlock: [{
		name: 'VaultCommentBlock',
		before: 'FencedCode',
		// "%%" opening a line and not closed on it: to the line that holds the closing "%%"
		parse(cx, line) {
			if (line.next !== CHAR_PERCENT || line.text.charCodeAt(line.pos + 1) !== CHAR_PERCENT) return false;
			if (line.text.slice(line.pos + 2).includes('%%')) return false;
			const from = cx.lineStart + line.pos;
			while (cx.nextLine()) {
				const index = line.text.indexOf('%%');
				if (index >= 0) {
					cx.addElement(cx.elt('VaultCommentBlock', from, cx.lineStart + line.text.length));
					cx.nextLine();
					return true;
				}
			}
			// never closed: everything after it is the comment, as Obsidian reads it
			cx.addElement(cx.elt('VaultCommentBlock', from, cx.prevLineEnd()));
			return true;
		},
	}],
};

// ---- words ^block-id ----

export const blockIdSyntax = {
	defineNodes: [{ name: 'VaultBlockId' }],
	parseInline: [{
		name: 'VaultBlockId',
		parse(cx, next, pos) {
			if (next !== CHAR_CARET) return -1;
			const before = pos > cx.offset ? cx.slice(pos - 1, pos) : '';
			if (before !== '' && before !== ' ' && before !== '\t') return -1;
			const match = /^\^[A-Za-z0-9-]+[ \t]*(?=\n|$)/.exec(cx.slice(pos, cx.end));
			return match ? cx.addElement(cx.elt('VaultBlockId', pos, pos + match[0].trimEnd().length)) : -1;
		},
	}],
};

// ---- a footnote[^1], and "[^1]: its text" ----

export const footnoteSyntax = {
	defineNodes: [
		{ name: 'VaultFootnoteRef' },
		{ name: 'VaultFootnoteDef' },
		{ name: 'VaultFootnoteMark' },
		{ name: 'VaultFootnoteLabel' },
	],
	parseInline: [{
		name: 'VaultFootnote',
		before: 'Link',
		parse(cx, next, pos) {
			if (next !== CHAR_BRACKET_OPEN || cx.char(pos + 1) !== CHAR_CARET) return -1;
			const match = /^\[\^([^\]\s]+)\]/.exec(cx.slice(pos, Math.min(cx.end, pos + 120)));
			if (!match) return -1;
			const labelFrom = pos + 2;
			const labelTo = labelFrom + match[1].length;
			// at the start of its paragraph and followed by a colon, it is where the footnote is written
			const isDef = pos === cx.offset && cx.slice(labelTo + 1, labelTo + 2) === ':';
			const to = labelTo + (isDef ? 2 : 1);
			return cx.addElement(cx.elt(isDef ? 'VaultFootnoteDef' : 'VaultFootnoteRef', pos, to, [
				cx.elt('VaultFootnoteMark', pos, labelFrom),
				cx.elt('VaultFootnoteLabel', labelFrom, labelTo),
				cx.elt('VaultFootnoteMark', labelTo, to),
			]));
		},
	}],
};
