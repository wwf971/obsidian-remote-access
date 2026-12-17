import test from 'node:test';
import assert from 'node:assert/strict';
import { blockIdSyntax, commentSyntax, embedSyntax, footnoteSyntax, tagReadAt, tagSyntax } from './obsidian-syntax.js';

// the parser these syntaxes extend is the editor's (@lezer/markdown), no part of this package: where
// it is not found from here (a machine without the editor's packages), the tests that parse are skipped
let markdown = null;
try {
	markdown = await import('@lezer/markdown');
} catch {
	markdown = null;
}

// the nodes of a text that are of these syntaxes: [name, the text it covers]
function nodeListOf(text) {
	const parser = markdown.parser.configure([markdown.GFM, embedSyntax, tagSyntax, commentSyntax, blockIdSyntax, footnoteSyntax]);
	const list = [];
	parser.parse(text).iterate({ enter(node) { if (node.name.startsWith('Vault')) list.push([node.name, text.slice(node.from, node.to)]); } });
	return list;
}
const topOf = (text) => nodeListOf(text).filter(([name]) => !/Mark$|Target$|Alias$|Label$/.test(name));

test('a tag: letters after "#", at the start of a word; a number alone is none', () => {
	assert.equal(tagReadAt('#tag rest', true), 4);
	assert.equal(tagReadAt('#a/b-c_d.', true), 8);
	assert.equal(tagReadAt('#1', true), 0);
	assert.equal(tagReadAt('#2026a', true), 6);
	assert.equal(tagReadAt('#tag', false), 0);
	assert.equal(tagReadAt('#日本語 x', true), 4);
});

test('something shown in place: its target, its alias', { skip: !markdown }, () => {
	assert.deepEqual(nodeListOf('see ![[a.png|300]] here'), [
		['VaultEmbed', '![[a.png|300]]'], ['VaultEmbedMark', '![['], ['VaultEmbedTarget', 'a.png'], ['VaultEmbedMark', '|'], ['VaultEmbedAlias', '300'], ['VaultEmbedMark', ']]'],
	]);
	assert.deepEqual(topOf('![[Other note]]'), [['VaultEmbed', '![[Other note]]']]);
	// a picture of Markdown is none of it; neither is an embed never closed
	assert.deepEqual(topOf('![alt](a.png) and ![[open'), []);
});

test('tags, comments, the id of a block, footnotes', { skip: !markdown }, () => {
	assert.deepEqual(topOf('#one and (#two) but a#three and #4'), [['VaultTag', '#one'], ['VaultTag', '#two']]);
	// a heading is no tag; a tag in it is one
	assert.deepEqual(topOf('# Heading #tag'), [['VaultTag', '#tag']]);
	assert.deepEqual(topOf('a %%hidden%% b'), [['VaultComment', '%%hidden%%']]);
	assert.deepEqual(topOf('before\n\n%%\nlines\nof it\n%%\n\nafter'), [['VaultCommentBlock', '%%\nlines\nof it\n%%']]);
	assert.deepEqual(topOf('a paragraph ^block-1'), [['VaultBlockId', '^block-1']]);
	assert.deepEqual(topOf('x^2 and a ^note in the middle'), []);
	assert.deepEqual(topOf('a claim[^1] here\n\n[^1]: its text'), [['VaultFootnoteRef', '[^1]'], ['VaultFootnoteDef', '[^1]:']]);
	// nothing of it inside code
	assert.deepEqual(topOf('`#tag ![[a]] %%c%%`\n\n```\n#tag ![[a]]\n```'), []);
});

test('an item written as its marker alone under a line of a list stays an item', { skip: !markdown }, () => {
	// what Obsidian writes for an empty item: the line above stays a line of the list, never a heading
	const parser = markdown.parser.configure([markdown.GFM]);
	const nameList = [];
	parser.parse('- 20261007\n\t-\n\t- ![[a.png]]\n').iterate({ enter(node) { nameList.push(node.name); } });
	assert.equal(nameList.includes('SetextHeading2'), false);
	assert.equal(nameList.filter((name) => name === 'ListItem').length, 3);
});
