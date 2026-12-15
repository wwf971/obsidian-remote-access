import test from 'node:test';
import assert from 'node:assert/strict';
import {
	LINK_DONE, LINK_LEFT, LINK_PENDING, LINK_UNCHANGED, MOVE_DONE, MOVE_FAILED, MOVE_LINKING, OPTION_CREATE, OPTION_FOLDER,
	folderOptionListOf, folderTextRead, linkRowListOf, moveIsEnded, nameSplit, nameWhy, pathBuild, pathNewWhy, planSummaryOf,
} from './vault-move.js';

test('a name: what the agent refuses is refused here, with the same reason', () => {
	assert.equal(nameWhy('Plan 2027'), '');
	assert.match(nameWhy('a#b'), /holds none of .* \(it holds #\)/);
	assert.match(nameWhy('  '), /not empty/);
	assert.match(nameWhy(' a'), /space/);
	assert.match(nameWhy('.hidden'), /dot/);
	assert.match(nameWhy('x'.repeat(256)), /255 bytes/);
	assert.match(nameWhy('名'.repeat(90)), /255 bytes/);
});

test('a new path: parts of good names, the kind kept, somewhere else', () => {
	assert.equal(pathNewWhy('a/b.md', 'c/d.md', 'note'), '');
	assert.equal(pathNewWhy('a/b.md', 'a/B.md', 'note'), '');
	assert.match(pathNewWhy('a/b.md', 'c/d.png', 'note'), /keeps its kind/);
	assert.match(pathNewWhy('a/b.md', 'a/b.md', 'note'), /already there/);
	assert.match(pathNewWhy('a/b.md', 'a//b.md', 'note'), /parts joined/);
	assert.match(pathNewWhy('a/b.md', 'x?/b.md', 'note'), /^x\?:/);
	assert.equal(pathNewWhy('p/pic.PNG', 'q/pic.png', 'file'), '');
});

test('a name split into what is typed and what is kept, and a path built of them', () => {
	assert.deepEqual(nameSplit({ name: 'Plan.md', kind: 'note' }), { base: 'Plan', ext: '.md' });
	assert.deepEqual(nameSplit({ name: 'scan 2026.pdf', kind: 'file' }), { base: 'scan 2026', ext: '.pdf' });
	assert.deepEqual(nameSplit({ name: 'README', kind: 'file' }), { base: 'README', ext: '' });
	assert.equal(pathBuild('Projects/2027', 'Plan', '.md'), 'Projects/2027/Plan.md');
	assert.equal(pathBuild('/', 'Plan', '.md'), 'Plan.md');
	assert.equal(pathBuild('a\\b/', 'x', ''), 'a/b/x');
	assert.equal(folderTextRead('/a/b/'), 'a/b');
	assert.equal(folderTextRead('/'), '');
});

test('the folders offered: the root, what was found with a slash at its end, and making a folder', () => {
	const hitList = [
		{ file: { kind: 'dir', path: 'aa/bb', fileId: 'f1' }, markList: [[1, 4]] },
		{ file: { kind: 'note', path: 'aa/bb.md', fileId: 'n1' }, markList: [] },
		{ file: { kind: 'dir', path: 'xaa/bbb', fileId: 'f2' }, markList: [[2, 5]] },
	];
	const empty = folderOptionListOf({ text: '', hitList: [] });
	assert.deepEqual(empty.map((one) => [one.kind, one.label]), [[OPTION_FOLDER, '/']]);
	const found = folderOptionListOf({ text: 'a/b', hitList });
	assert.deepEqual(found.map((one) => one.label), ['aa/bb/', 'xaa/bbb/', 'Create folder "a/b/"']);
	assert.deepEqual(found[0].markList, [[1, 4]]);
	assert.equal(found[2].kind, OPTION_CREATE);
	assert.equal(found[2].isDisabled, false);
	// a folder of exactly what is typed: the item making it is greyed, saying why
	const exact = folderOptionListOf({ text: 'AA/bb/', hitList });
	assert.equal(exact.at(-1).isDisabled, true);
	assert.match(exact.at(-1).why, /exists/);
	assert.equal(folderOptionListOf({ text: 'q', hitList: [], isExactFound: true }).at(-1).isDisabled, true);
	// a text that is no path of a folder
	const bad = folderOptionListOf({ text: 'a/b#c', hitList: [] }).at(-1);
	assert.equal(bad.isDisabled, true);
	assert.match(bad.why, /^b#c:/);
});

test('what a plan says, and its links as rows', () => {
	const plan = { linkList: [
		{ src: 's1', srcPath: 'A.md', line: 3, raw: 'Plan', rawNew: 'Plan', state: LINK_UNCHANGED },
		{ src: 's2', srcPath: 'B.md', line: 1, raw: 'Projects/Plan', rawNew: 'Archive/Plan', state: LINK_PENDING },
		{ src: 's3', srcPath: 'C.md', line: 9, raw: '../Plan.md', rawNew: '../Archive/Plan.md', state: LINK_DONE },
	] };
	assert.equal(planSummaryOf(plan).text, '3 links point to it: 2 will be written anew, 1 still finds it by its name.');
	assert.equal(planSummaryOf({ linkList: [{ state: LINK_LEFT }, { state: LINK_UNCHANGED }] }, false).text, '2 links point to it: 1 will no longer find it (left as written), 1 still finds it by its name.');
	assert.equal(planSummaryOf({ linkList: [] }).text, 'No link points to it: nothing else is written.');
	assert.equal(planSummaryOf({ linkList: [], countByState: { pending: 1500, unchanged: 2 } }).total, 1502);
	const rowList = linkRowListOf(plan);
	assert.equal(rowList.length, 3);
	assert.equal(rowList[1].rawNew, 'Archive/Plan');
	assert.notEqual(rowList[0].id, rowList[1].id);
	assert.equal(moveIsEnded({ state: MOVE_DONE }), true);
	assert.equal(moveIsEnded({ state: MOVE_FAILED }), true);
	assert.equal(moveIsEnded({ state: MOVE_LINKING }), false);
});
