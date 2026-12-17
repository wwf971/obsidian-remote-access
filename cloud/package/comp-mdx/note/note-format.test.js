import test from 'node:test';
import assert from 'node:assert/strict';
import {
	bindShortOf, edgeDataPatchOf, edgeDataSplit, eventSaysOf, jsonObjectRead, jsonTextOf, metaRowListOf, nameDefaultGet, orderOf, refusalOf,
	relJoins, relNameOf, sizeTextOf, timeFieldOf, timeFieldRead, trashEndMsOf, untilTextOf, webNoteConfigRead,
} from './note-format.js';

test('a new thing takes a name nobody has', () => {
	assert.equal(nameDefaultGet('note', []), 'Note');
	assert.equal(nameDefaultGet('note', ['note', 'Note 2']), 'Note 3');
	assert.equal(nameDefaultGet('topic', ['Physics']), 'Topic');
});

test('a refusal in words', () => {
	assert.equal(refusalOf({ code: -8, data: { reason: 'topicNotEmpty' } }).text, 'This topic still holds things.');
	assert.equal(refusalOf({ code: -8, data: { reason: 'linkRevoked' } }).isFinal, true);
	assert.equal(refusalOf({ code: -10, data: { limit: 'vaultCountMax' } }).text, 'A limit was reached: vaultCountMax.');
	assert.equal(refusalOf({ code: -1, message: 'name is empty' }).text, 'name is empty');
	assert.equal(refusalOf({ code: -9 }).text, 'The service was not reached.');
});

test('a relationship read from either end, and what it joins', () => {
	const rel = { nodeId: 'r1', name: 'builds on', content: { nameInverse: 'is the basis of', srcKindList: ['topic', 'note'], dstKindList: ['topic'] } };
	assert.equal(relNameOf(rel), 'builds on');
	assert.equal(relNameOf(rel, true), 'is the basis of');
	assert.equal(relNameOf({ nodeId: 'r2', name: 'follows', content: {} }, true), 'follows (the other way)');
	assert.equal(relJoins(rel, 'note', 'topic'), true);
	assert.equal(relJoins(rel, 'note', 'note'), false);
	assert.equal(bindShortOf(0), 'HEAD');
	assert.equal(bindShortOf(3), 'v3');
	assert.deepEqual(orderOf({ content: { order: { by: 'time', isDescending: true } } }), { by: 'time', isDescending: true });
	assert.deepEqual(orderOf({ content: {} }), { by: 'rank', isDescending: false });
});

test('JSON typed and shown', () => {
	assert.deepEqual(jsonObjectRead('{"a": 1}'), { value: { a: 1 } });
	assert.deepEqual(jsonObjectRead(''), { value: {} });
	assert.ok(jsonObjectRead('[1]').message);
	assert.ok(jsonObjectRead('{a}').message);
	assert.equal(jsonTextOf({ a: 1 }), '{\n  "a": 1\n}');
	assert.deepEqual(metaRowListOf({ status: 'draft', tags: ['a', 'b'], deep: { x: 1 } }), [
		{ key: 'status', text: 'draft' }, { key: 'tags', text: 'a, b' }, { key: 'deep', text: '{"x":1}' },
	]);
});

test('the JSON on an edge: the person\'s part and the system\'s, and the patch of what was typed', () => {
	const data = { why: 'read again', rank: 'i', timeMs: 5, since: 2021 };
	assert.deepEqual(edgeDataSplit(data), { own: { why: 'read again', since: 2021 }, system: { rank: 'i', timeMs: 5 } });
	// a key changed, a key removed, a key added; rank typed by hand is not the person's to set here
	assert.deepEqual(edgeDataPatchOf(data, { why: 'for the exam', note: 'x', rank: 'zzz' }), { since: null, why: 'for the exam', note: 'x' });
	assert.deepEqual(edgeDataPatchOf(data, { why: 'read again', since: 2021 }), {});
});

test('sizes, times, the trash', () => {
	assert.equal(sizeTextOf(900), '900 B');
	assert.equal(sizeTextOf(2048), '2.0 KB');
	assert.equal(sizeTextOf(5 * 1024 * 1024), '5.0 MB');
	const timeMs = new Date(2026, 11, 17, 9, 30).getTime();
	assert.equal(timeFieldOf(timeMs), '2026-12-17T09:30');
	assert.equal(timeFieldRead('2026-12-17T09:30'), timeMs);
	assert.equal(timeFieldRead('nothing'), null);
	assert.equal(trashEndMsOf(1000, 30), 1000 + 30 * 86400000);
	assert.equal(untilTextOf(3 * 86400000 + 5, 0), 'in 3 days');
	assert.equal(untilTextOf(2 * 3600000 + 5, 0), 'in 2 hours');
	assert.equal(untilTextOf(0, 5), 'any moment now');
});

test('an event in one sentence', () => {
	const src = { id: 't1', kind: 'topic', version: 3, name: 'Physics' };
	const dst = { id: 'n1', kind: 'note', version: 2, name: 'Maxwell' };
	const rel = { id: 'COLLECT', kind: 'rel', version: 1, name: 'collects' };
	assert.equal(eventSaysOf({ type: 'edgePut', src, rel, dst }), 'The topic “Physics” (v3) now collects the note “Maxwell” (v2).');
	assert.equal(eventSaysOf({ type: 'nodeVersion', node: dst, changeList: ['name', 'content'] }), 'The note “Maxwell” got version 2: its name, what it holds changed.');
	assert.equal(eventSaysOf({ type: 'nodeEdit', node: dst, changeList: ['content'] }), 'The note “Maxwell” was saved again in its version 2: what it holds changed.');
	assert.equal(eventSaysOf({ type: 'edgeMove', dst, from: src, to: { id: 't2', kind: 'topic', version: 1, name: 'Trash' }, reason: 'trash' }), 'The note “Maxwell” (v2) went from the topic “Physics” to the topic “Trash” (put into the trash).');
	assert.equal(eventSaysOf({ type: 'nodePurge', node: dst, name: 'Maxwell', reason: 'sweep' }), 'The note “Maxwell” was removed for good (the retention of the trash ended).');
});

test('the preference of the package', () => {
	assert.deepEqual(webNoteConfigRead({ SharedUrl: ' https://x/ ' }), { SharedUrl: 'https://x/' });
	assert.deepEqual(webNoteConfigRead(undefined), { SharedUrl: '' });
});
