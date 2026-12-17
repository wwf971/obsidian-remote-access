import test from 'node:test';
import assert from 'node:assert/strict';
import { accessTextOf, agoTextOf, filePathShownOf, fileShowKindOf, fileTitleOf, markListClip, refusalOf, scanSaysOf, sizeTextOf } from './vault-format.js';

test('a note is read without its suffix, any other file as it is named', () => {
	assert.equal(fileTitleOf({ name: 'Plan.md', ext: '.md', kind: 'note' }), 'Plan');
	assert.equal(fileTitleOf({ name: 'a.png', ext: '.png', kind: 'file' }), 'a.png');
	assert.equal(filePathShownOf({ path: 'x/Plan.MD', ext: '.md', kind: 'note' }), 'x/Plan');
	assert.equal(fileShowKindOf({ ext: '.PNG' }), 'image');
	assert.equal(fileShowKindOf({ ext: '.pdf' }), 'pdf');
	assert.equal(fileShowKindOf({ ext: '.zip' }), 'other');
});

test('marks are clipped to what is shown', () => {
	assert.deepEqual(markListClip([[0, 3], [5, 12]], 8), [[0, 3], [5, 8]]);
	assert.deepEqual(markListClip([[2, 4], [9, 12]], 6, 2), [[0, 2]]);
	assert.deepEqual(markListClip(null, 5), []);
});

test('sizes and spans of time', () => {
	assert.equal(sizeTextOf(512), '512 B');
	assert.equal(sizeTextOf(1536), '1.5 KB');
	assert.equal(agoTextOf(0), 'never');
	assert.equal(agoTextOf(1000, 1000 + 120000), '2 min ago');
});

test('a scan is said by its stage', () => {
	assert.equal(scanSaysOf(null).label, 'Never scanned');
	const push = scanSaysOf({ state: 'push', rowPushed: 50, rowTotal: 100 });
	assert.equal(push.isRunning, true);
	assert.equal(push.detail, '50 of 100');
	assert.equal(push.fraction, (2 + 0.5) / 4);
	assert.equal(scanSaysOf({ state: 'failed', message: 'no share' }).isFailed, true);
	assert.match(scanSaysOf({ state: 'idle', timeEndMs: 1000 }, 61000).label, /Scanned 1 min ago/);
});

test('how a vault is reached, and what a refusal means', () => {
	assert.equal(accessTextOf({ kind: 'smb', location: 'nas', path: 'data/Note' }), 'nas › data/Note (smb requests)');
	assert.equal(accessTextOf({ kind: 'mount', mountName: 'data', path: 'Note' }), 'data › Note (mounted share)');
	assert.equal(refusalOf({ code: 0 }).text, '');
	assert.equal(refusalOf({ code: -8, data: { reason: 'linkRevoked' } }).isFinal, true);
	assert.equal(refusalOf({ code: -4, data: { reason: 'agentAway' } }).isFinal, false);
	assert.match(refusalOf({ code: -7 }).text, /signed in/);
});
