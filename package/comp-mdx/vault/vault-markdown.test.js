import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { LIST_ITEM_EMPTY_MARK, frontmatterSplit, inlineSplit, linkLabelOf, linkMatcherBuild, listItemEmptyMark, noteModelBuild, propertyTagListOf, targetIsExternal, wikiTargetRead } from './vault-markdown.js';

test('what stands inside [[ ]]', () => {
	assert.deepEqual(wikiTargetRead('a/b#Head|An alias'), { raw: 'a/b#Head', target: 'a/b', heading: 'Head', alias: 'An alias', size: null });
	assert.deepEqual(wikiTargetRead('pic.png|300'), { raw: 'pic.png', target: 'pic.png', heading: '', alias: '', size: { width: 300, height: 0 } });
	assert.equal(linkLabelOf(wikiTargetRead('a#b')), 'a > b');
	assert.equal(linkLabelOf(wikiTargetRead('#b')), 'b');
	assert.equal(targetIsExternal('https://x'), true);
	assert.equal(targetIsExternal('mailto:a@b'), true);
	assert.equal(targetIsExternal('folder/note.md'), false);
});

test('a text is split into links, shown things, highlights and tags; a comment is left out', () => {
	const partList = inlineSplit('See [[Note A|here]] and ![[p.png]] ==bold== #tag/sub %%hidden%% end #1 a#b');
	assert.deepEqual(partList.map((part) => part.type), ['text', 'wiki', 'text', 'embed', 'text', 'mark', 'text', 'tag', 'text', 'text']);
	assert.equal(partList[1].alias, 'here');
	assert.equal(partList[7].value, 'tag/sub');
	assert.equal(partList.map((part) => (part.type === 'text' ? part.value : '')).join(''), 'See  and     end #1 a#b');
});

test('the properties at the top of a note', () => {
	const { propertyList, body } = frontmatterSplit('---\ntitle: "A note"\ntags: [a, b]\naliases:\n  - One\n  - Two\n---\n# Head\n');
	assert.deepEqual(propertyList, [{ key: 'title', valueList: ['A note'] }, { key: 'tags', valueList: ['a', 'b'] }, { key: 'aliases', valueList: ['One', 'Two'] }]);
	assert.equal(body, '# Head\n');
	assert.deepEqual(propertyTagListOf(propertyList), ['a', 'b']);
	assert.equal(frontmatterSplit('no properties\n---\n').propertyList.length, 0);
});

test('links are taken in the order of the text, by how they are written', () => {
	const linkList = [
		{ raw: 'A', linkKind: 'wiki', dst: 'f1' },
		{ raw: 'in-code', linkKind: 'wiki', dst: 'f9' },
		{ raw: 'A', linkKind: 'wiki', dst: 'f2' },
		{ raw: 'p.png', linkKind: 'embed', dst: 'f3' },
		{ raw: 'My%20Note.md', linkKind: 'md', dst: 'f4' },
	];
	const matcher = linkMatcherBuild(linkList);
	assert.equal(matcher.take('link', 'a').dst, 'f1');
	assert.equal(matcher.take('embed', 'p.png').dst, 'f3');
	assert.equal(matcher.take('link', 'A').dst, 'f2');
	assert.equal(matcher.take('link', 'A'), null);
	assert.equal(matcher.take('link', 'My Note.md').dst, 'f4');
});

test('the model of a note, from a tree made by hand', () => {
	const tree = { type: 'root', children: [
		{ type: 'heading', depth: 2, children: [{ type: 'text', value: 'Plan ^h1' }] },
		{ type: 'paragraph', children: [{ type: 'text', value: 'Go to [[B]] now ^para1' }] },
		{ type: 'paragraph', children: [{ type: 'text', value: '![[p.png|200]]' }] },
		{ type: 'code', value: '[[not a link]]' },
		{ type: 'blockquote', children: [{ type: 'paragraph', children: [{ type: 'text', value: '[!warning]- Careful\nwith this' }] }] },
		{ type: 'paragraph', children: [{ type: 'link', url: 'c/d.md', children: [{ type: 'text', value: 'D' }] }, { type: 'link', url: 'https://x', children: [{ type: 'text', value: 'x' }] }] },
	] };
	const linkList = [
		{ raw: 'B', linkKind: 'wiki', dst: 'fb', dstFile: { fileId: 'fb', kind: 'note' } },
		{ raw: 'p.png', linkKind: 'embed', dst: 'fp', dstFile: { fileId: 'fp', kind: 'file' } },
		{ raw: 'c/d.md', linkKind: 'md', dst: '', dstFile: null },
	];
	const model = noteModelBuild({ text: 'x', linkList, parse: () => tree });
	assert.deepEqual(model.outlineList, [{ index: 0, depth: 2, text: 'Plan' }]);
	assert.deepEqual(model.linkRenderList.map((one) => [one.kind, one.raw, one.link?.dst ?? null]), [['link', 'B', 'fb'], ['embed', 'p.png', 'fp'], ['link', 'c/d.md', '']]);
	assert.deepEqual(model.embedFileIdList, ['fp']);
	assert.deepEqual(model.linkRenderList[1].size, { width: 200, height: 0 });
	const [heading, paragraph, embed, code, callout, last] = model.nodeList;
	assert.equal(heading.data.hProperties.dataHeading, '0');
	assert.equal(paragraph.children[1].data.hProperties.dataVaultLink, '0');
	assert.equal(paragraph.children[2].value, ' now');
	assert.equal(embed.data.hName, 'vault-embed');
	assert.equal(embed.data.hProperties.dataBlock, 'true');
	assert.equal(code.value, '[[not a link]]');
	assert.deepEqual(callout.data.hProperties, { dataCallout: 'warning', dataTitle: 'Careful', dataFold: '-' });
	assert.equal(callout.children[0].children[0].value, 'with this');
	assert.equal(last.children[0].data.hProperties.dataVaultLink, '2');
	assert.equal(last.children[1].url, 'https://x');
});

// with the parser of the page, when a checkout of react-doc is found: REACT_DOC_DIR, else a folder
// react-doc beside a folder above this one (or in its 2026/: the desk of this project)
function reactDocDirFind() {
	if (process.env.REACT_DOC_DIR) return process.env.REACT_DOC_DIR;
	let dir = path.dirname(fileURLToPath(import.meta.url));
	while (dir !== path.dirname(dir)) {
		dir = path.dirname(dir);
		for (const candidate of [path.join(dir, 'react-doc'), path.join(dir, '2026', 'react-doc')]) {
			if (fs.existsSync(path.join(candidate, 'main/frontend/package.json'))) return candidate;
		}
	}
	return '';
}
const dirReactDoc = reactDocDirFind();
const frontendPackage = path.join(dirReactDoc, 'main/frontend/package.json');
test('the model of a note, with the parser of the page', { skip: !fs.existsSync(frontendPackage) }, async () => {
	const require = createRequire(frontendPackage);
	const load = async (name) => import(pathToFileURL(require.resolve(name)).href);
	const [{ remark }, { default: remarkGfm }, { default: remarkMath }] = await Promise.all([load('remark'), load('remark-gfm'), load('remark-math')]);
	const parser = remark().use(remarkGfm).use(remarkMath);
	const text = ['---', 'tags: [x]', '---', '# Title', '', 'A [[Note B#Part|b]] and `[[code]]` and #topic.', '', '- [ ] task with [[C]]', '', '> [!note] Read', '> body ==lit==', '', '| a | b |', '| - | - |', '| [[D]] | 1 |', ''].join('\n');
	const model = noteModelBuild({ text, linkList: [{ raw: 'Note B#Part', linkKind: 'wiki', dst: 'b' }, { raw: 'C', linkKind: 'wiki', dst: 'c' }, { raw: 'D', linkKind: 'wiki', dst: 'd' }], parse: (body) => parser.parse(body) });
	assert.deepEqual(model.propertyList, [{ key: 'tags', valueList: ['x'] }]);
	assert.deepEqual(model.linkRenderList.map((one) => [one.raw, one.label, one.link?.dst]), [['Note B#Part', 'b', 'b'], ['C', 'C', 'c'], ['D', 'D', 'd']]);
	assert.deepEqual(model.outlineList, [{ index: 0, depth: 1, text: 'Title' }]);
	const flat = JSON.stringify(model.nodeList);
	assert.match(flat, /"hName":"vault-tag"/);
	assert.match(flat, /"hName":"vault-callout"/);
	assert.match(flat, /"hName":"mark"/);
});

test('an item written as its marker alone under a line of a list is an empty item, as in Obsidian', () => {
	const text = '- 20261007\n\t- \n\t- ![[a.png]]\n- b\n-\n- c\n  more\n  *\n1. one\n1.\n';
	const marked = listItemEmptyMark(text).split('\n');
	assert.equal(marked[1], `\t- ${LIST_ITEM_EMPTY_MARK}`);
	assert.equal(marked[4], `- ${LIST_ITEM_EMPTY_MARK}`);
	assert.equal(marked[7], `  * ${LIST_ITEM_EMPTY_MARK}`);
	assert.equal(marked[9], `1. ${LIST_ITEM_EMPTY_MARK}`);
	assert.equal(marked.length, text.split('\n').length);
	// not under a list (the underline of a heading, a rule), after an empty line, in a fenced block: as it was
	const kept = 'Title\n-\n\n- a\n\n-\n```\n- a\n-\n```\nx\n---\n';
	assert.equal(listItemEmptyMark(kept), kept);
	assert.equal(listItemEmptyMark('- a\r\n-\r\n'), `- a\r\n- ${LIST_ITEM_EMPTY_MARK}\r\n`);
});

test('an empty item under a dated line: the date stays a line of the list, the empty item an item', { skip: !fs.existsSync(frontendPackage) }, async () => {
	const require = createRequire(frontendPackage);
	const { remark } = await import(pathToFileURL(require.resolve('remark')).href);
	const { default: remarkGfm } = await import(pathToFileURL(require.resolve('remark-gfm')).href);
	const parser = remark().use(remarkGfm);
	const model = noteModelBuild({ text: '- 20261007\n\t- \n\t- ![[20261007_22504638+09.png]]\n', linkList: [], parse: (body) => parser.parse(body) });
	const item = model.nodeList[0].children[0];
	assert.equal(item.children[0].type, 'paragraph');
	assert.equal(item.children[1].type, 'list');
	assert.equal(item.children[1].children.length, 2);
	assert.equal(item.children[1].children[0].children[0].type, 'html');
});

