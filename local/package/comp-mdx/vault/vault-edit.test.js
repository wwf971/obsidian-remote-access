import test from 'node:test';
import assert from 'node:assert/strict';
import {
	SAVE_CONFLICT, SAVE_REFUSED, SAVE_RETRY, draftKeyOf, draftPrefixOf, folderPathOf, lineDiffHunkList, linkParamRead, linkTargetOf, linkTextOf, nameFreeOf, nameNewWhy,
	notePathOf, saveRefusalOf, textIsSame,
} from './vault-edit.js';

const note = (fileId, path) => ({ fileId, path, name: path.split('/').pop(), kind: 'note', ext: '.md' });
const file = (fileId, path) => ({ fileId, path, name: path.split('/').pop(), kind: 'file', ext: path.slice(path.lastIndexOf('.')) });

test('where a draft is kept: whose vault, the vault, the note', () => {
	assert.equal(draftKeyOf('', 'v1', 'f1'), 'account/v1/f1');
	assert.equal(draftKeyOf('link-abc', 'v1', 'f1'), 'link-abc/v1/f1');
	assert.equal(draftKeyOf('', 'v1', 'f1').startsWith(draftPrefixOf('', 'v1')), true);
	assert.equal(textIsSame('a\r\nb', 'a\nb'), true);
	assert.equal(textIsSame('a\nb', 'a\nb '), false);
});

test('what is typed after "[[": a part of a path, a heading and an alias kept as typed', () => {
	assert.deepEqual(linkParamRead('home ser'), { query: 'home ser', heading: '', alias: '' });
	assert.deepEqual(linkParamRead('home#First steps'), { query: 'home', heading: 'First steps', alias: '' });
	assert.deepEqual(linkParamRead('home|the server'), { query: 'home', heading: '', alias: 'the server' });
	assert.deepEqual(linkParamRead('home#Part|shown'), { query: 'home', heading: 'Part', alias: 'shown' });
	assert.deepEqual(linkParamRead(''), { query: '', heading: '', alias: '' });
});

test('a link is written as Obsidian would: the name where it finds one file, the path where it does not', () => {
	const plan = note('n1', 'Projects/Plan.md');
	const planOther = note('n2', 'Archive/plan.md');
	const picture = file('p1', 'attachments/diagram.png');
	assert.equal(linkTargetOf(plan, [{ file: plan }, { file: picture }]), 'Plan');
	// another file of that name (whatever its case): the path, without the suffix of a note
	assert.equal(linkTargetOf(plan, [{ file: plan }, { file: planOther }]), 'Projects/Plan');
	// the list cannot say (the agent away, the notes opened lately): the path, which always finds it
	assert.equal(linkTargetOf(plan, [{ file: plan }], false), 'Projects/Plan');
	// a file that is no note keeps its suffix
	assert.equal(linkTargetOf(picture, [{ file: picture }]), 'diagram.png');
	assert.equal(linkTextOf({ file: plan, hitList: [] }), '[[Plan]]');
	assert.equal(linkTextOf({ file: plan, hitList: [], heading: 'Part', alias: 'shown' }), '[[Plan#Part|shown]]');
	assert.equal(linkTextOf({ file: picture, hitList: [], isEmbed: true }), '![[diagram.png]]');
});

test('what a save that was refused means', () => {
	assert.equal(saveRefusalOf({ code: -2, data: { reason: 'noteChanged' } }).kind, SAVE_CONFLICT);
	for (const reason of ['scanRunning', 'agentAway', 'agentTimeout', 'textGone']) {
		const refusal = saveRefusalOf({ code: -4, data: { reason } });
		assert.equal(refusal.kind, SAVE_RETRY, reason);
		assert.match(refusal.text, /nothing was written|stay in this browser/i, reason);
	}
	for (const reason of ['vaultReadOnly', 'accessReadOnly', 'linkReadOnly', 'noteNotText']) assert.equal(saveRefusalOf({ code: -8, data: { reason } }).kind, SAVE_REFUSED, reason);
	assert.equal(saveRefusalOf({ code: -4, data: { reason: 'agentOutdated' } }).kind, SAVE_RETRY);
	assert.match(saveRefusalOf({ code: -10, data: { limit: 'noteWriteSizeMax' } }).text, /too long/);
	assert.match(saveRefusalOf({ code: -1, message: 'a bad parameter' }).text, /a bad parameter: nothing was written/);
});

test('the path of a note or a folder that is made', () => {
	assert.equal(notePathOf('/', 'Idea'), 'Idea.md');
	assert.equal(notePathOf('Projects/2027/', ' Idea '), 'Projects/2027/Idea.md');
	assert.equal(folderPathOf('Projects/', 'Archive'), 'Projects/Archive');
	assert.equal(nameNewWhy(''), 'Give it a name.');
	assert.equal(nameNewWhy('Idea'), '');
	assert.notEqual(nameNewWhy('a/b'), '');
	assert.notEqual(nameNewWhy('.hidden', ''), '');
	assert.equal(nameFreeOf('Untitled', ['untitled.md', 'Untitled 2.md']), 'Untitled 3');
	assert.equal(nameFreeOf('Untitled', []), 'Untitled');
});

test('two texts compared line by line, in hunks with a few lines kept around each change', () => {
	assert.deepEqual(lineDiffHunkList('a\nb', 'a\nb'), []);
	const before = ['a', 'b', 'c', 'd', 'e', 'f', 'g', 'h', 'i', 'j'].join('\n');
	const after = ['a', 'b', 'X', 'd', 'e', 'f', 'g', 'h', 'i', 'j', 'k'].join('\n');
	const hunkList = lineDiffHunkList(before, after);
	assert.equal(hunkList.length, 2);
	assert.deepEqual(hunkList[0].lineList.map((line) => `${line.kind[0]}${line.text}`), ['sa', 'sb', 'rc', 'aX', 'sd', 'se', 'sf']);
	assert.deepEqual([hunkList[0].fromStart, hunkList[0].fromCount, hunkList[0].toStart, hunkList[0].toCount], [1, 6, 1, 6]);
	assert.deepEqual(hunkList[1].lineList.map((line) => `${line.kind[0]}${line.text}`), ['sh', 'si', 'sj', 'ak']);
	// a line kept carries its number on both sides; one taken out or put in on its own side
	assert.deepEqual(hunkList[0].lineList[2], { kind: 'removed', text: 'c', from: 3 });
	assert.deepEqual(hunkList[0].lineList[3], { kind: 'added', text: 'X', to: 3 });
	assert.deepEqual(hunkList[0].lineList[4], { kind: 'same', text: 'd', from: 4, to: 4 });
	// Windows line endings are no difference
	assert.deepEqual(lineDiffHunkList('a\r\nb', 'a\nb'), []);
});
