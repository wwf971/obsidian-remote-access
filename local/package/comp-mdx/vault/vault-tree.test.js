import test from 'node:test';
import assert from 'node:assert/strict';
import { ancestorIdListOf, foldedIdListOf, openChangeOf, rowIdRead, treeItemListBuild } from './vault-tree.js';

const dir = (fileId, name, parentId = '') => ({ fileId, name, parentId, kind: 'dir', ext: '' });
const note = (fileId, name, parentId = '') => ({ fileId, name, parentId, kind: 'note', ext: '.md' });

test('only the folders opened and read are listed below their rows', () => {
	const dirByParent = {
		'': { state: 'ready', fileList: [dir('d1', 'A'), dir('d2', 'B'), note('n1', 'Top.md')], cursor: null },
		d1: { state: 'ready', fileList: [note('n2', 'In A.md', 'd1')], cursor: 'next' },
	};
	const itemList = treeItemListBuild(dirByParent, new Set(['d1', 'd2']));
	assert.deepEqual(itemList.map((item) => [item.id, item.parentId, item.name]), [
		['d1', null, 'A'], ['n2', 'd1', 'In A'], ['more:d1', 'd1', 'Show more…'],
		['d2', null, 'B'], ['loading:d2', 'd2', 'Reading…'],
		['n1', null, 'Top'],
	]);
	assert.deepEqual(foldedIdListOf(itemList, new Set(['d1'])), ['d2']);
	assert.deepEqual(rowIdRead('more:d1'), { rowKind: 'more', parentId: 'd1' });
	assert.equal(rowIdRead('n1'), null);
});

test('an empty folder says so, a folder not read says why', () => {
	const itemList = treeItemListBuild({
		'': { state: 'ready', fileList: [dir('d1', 'A'), dir('d2', 'B')] },
		d1: { state: 'ready', fileList: [] },
		d2: { state: 'error', fileList: [], message: 'away' },
	}, new Set(['d1', 'd2']));
	assert.deepEqual(itemList.map((item) => item.rowKind ?? ''), ['', 'empty', '', 'error']);
});

test('a change of the folds says what was opened', () => {
	const itemList = treeItemListBuild({ '': { state: 'ready', fileList: [dir('d1', 'A'), dir('d2', 'B')] } }, new Set(['d2']));
	assert.deepEqual(openChangeOf(itemList, new Set(['d2']), ['d2']), { openedList: ['d1'], closedList: ['d2'] });
});

test('the folders above a file', () => {
	const fileById = { d1: dir('d1', 'A'), d2: dir('d2', 'B', 'd1') };
	assert.deepEqual(ancestorIdListOf(fileById, note('n', 'x.md', 'd2')), { idList: ['d1', 'd2'], isWhole: true });
	assert.deepEqual(ancestorIdListOf({}, note('n', 'x.md', 'd9')), { idList: ['d9'], isWhole: false });
	assert.deepEqual(ancestorIdListOf({}, note('n', 'x.md')), { idList: [], isWhole: true });
});
