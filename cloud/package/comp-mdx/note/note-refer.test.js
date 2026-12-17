import test from 'node:test';
import assert from 'node:assert/strict';
import { assetDroppedListGet, assetIdListOf, assetTextBuild, linkTextBuild, nodeHrefRead, referListOf } from './note-refer.js';

const TEXT = [
	'See [Vector calculus](note:w7w6acvqxts) and [Physics](topic:w7w6acvmkse).',
	'![Field lines](asset:w7w6acwk1b5)',
	'<Video src="asset:w7w6acwk1b6" /> and again [it](note:w7w6acvqxts).',
	'footnote:abc is no thing, nor is keynote:w7w6acvqxts',
].join('\n');

test('the things a text names, counted, in the order they are first named', () => {
	assert.deepEqual(referListOf(TEXT), [
		{ kind: 'note', id: 'w7w6acvqxts', count: 2 },
		{ kind: 'topic', id: 'w7w6acvmkse', count: 1 },
		{ kind: 'asset', id: 'w7w6acwk1b5', count: 1 },
		{ kind: 'asset', id: 'w7w6acwk1b6', count: 1 },
	]);
	assert.deepEqual(assetIdListOf(TEXT), ['w7w6acwk1b5', 'w7w6acwk1b6']);
	assert.deepEqual(referListOf(''), []);
});

test('an address of the text read', () => {
	assert.deepEqual(nodeHrefRead('note:w7w6acvqxts'), { kind: 'note', id: 'w7w6acvqxts' });
	assert.equal(nodeHrefRead('https://example.com/note:abc'), null);
	assert.equal(nodeHrefRead('note:AB'), null);
});

test('an asset the note contains, taken out of its text, is asked about once', () => {
	const textBefore = '![a](asset:w7w6acwk1b5) ![b](asset:w7w6acwk1b6)';
	const textNow = '![b](asset:w7w6acwk1b6)';
	assert.deepEqual(assetDroppedListGet({ textBefore, textNow, containedIdList: ['w7w6acwk1b5', 'w7w6acwk1b6'] }), ['w7w6acwk1b5']);
	// an asset of another note shown here is not this note's to remove
	assert.deepEqual(assetDroppedListGet({ textBefore, textNow, containedIdList: ['w7w6acwk1b6'] }), []);
	// answered already
	assert.deepEqual(assetDroppedListGet({ textBefore, textNow, containedIdList: ['w7w6acwk1b5'], decidedIdList: ['w7w6acwk1b5'] }), []);
	// never named in the text: attached only, nothing to ask
	assert.deepEqual(assetDroppedListGet({ textBefore: '', textNow: '', containedIdList: ['w7w6acwk1b5'] }), []);
});

test('links and assets as they are written into a text', () => {
	assert.equal(linkTextBuild({ kind: 'note', nodeId: 'w7w6acvqxts', name: 'Vector [calculus]' }), '[Vector \\[calculus\\]](note:w7w6acvqxts)');
	assert.equal(linkTextBuild({ kind: 'topic', nodeId: 'w7w6acvmkse', name: 'Physics' }), '[Physics](topic:w7w6acvmkse)');
	assert.equal(assetTextBuild({ nodeId: 'w7w6acwk1b5', name: 'a.png', content: { mime: 'image/png' } }), '![a.png](asset:w7w6acwk1b5)');
	assert.equal(assetTextBuild({ nodeId: 'w7w6acwk1b5', name: 'a.pdf', content: { mime: 'application/pdf' } }), '[a.pdf](asset:w7w6acwk1b5)');
	// what was written is read back as the same thing
	assert.deepEqual(referListOf(linkTextBuild({ kind: 'note', nodeId: 'w7w6acvqxts', name: 'x' })), [{ kind: 'note', id: 'w7w6acvqxts', count: 1 }]);
});
