import test from 'node:test';
import assert from 'node:assert/strict';
import { TAB_HISTORY_MAX, tabBack, tabBackListShown, tabForward, tabGo, tabJump, tabKeepOf, tabMake, tabRead, tabStepOf } from './vault-tab-history.js';

const idsOf = (list) => list.map((one) => one.fileId);

test('a tab goes to other notes, back and forward, each with how far down it was read', () => {
	let tab = tabMake('t', 'a');
	tab = tabGo(tab, 'b', 120);
	tab = tabGo(tab, 'c', 340);
	assert.deepEqual(idsOf(tab.backList), ['a', 'b']);
	const back = tabBack(tab, 50);
	assert.equal(back.tab.fileId, 'b');
	assert.equal(back.step.scrollTop, 340);
	assert.deepEqual(idsOf(back.tab.forwardList), ['c']);
	assert.equal(back.tab.forwardList[0].scrollTop, 50);
	const forward = tabForward(back.tab, 340);
	assert.equal(forward.tab.fileId, 'c');
	assert.equal(forward.step.scrollTop, 50);
	assert.deepEqual(idsOf(forward.tab.backList), ['a', 'b']);
});

test('going somewhere new drops what Go back left to go forward to; the same note is no step', () => {
	let tab = tabGo(tabGo(tabMake('t', 'a'), 'b'), 'c');
	tab = tabBack(tab).tab;
	tab = tabGo(tab, 'd');
	assert.deepEqual(idsOf(tab.backList), ['a', 'b']);
	assert.deepEqual(tab.forwardList, []);
	assert.equal(tabGo(tab, 'd'), tab);
	assert.equal(tabBack(tabMake('t', 'a')), null);
	assert.equal(tabForward(tab), null);
});

test('a step chosen in the menu of an arrow passes the ones between', () => {
	let tab = tabMake('t', 'a');
	for (const id of ['b', 'c', 'd']) tab = tabGo(tab, id);
	assert.deepEqual(idsOf(tabBackListShown(tab)), ['c', 'b', 'a']);
	const jumped = tabJump(tab, 'back', 2);
	assert.equal(jumped.tab.fileId, 'a');
	assert.deepEqual(jumped.tab.backList, []);
	assert.deepEqual(idsOf(jumped.tab.forwardList), ['b', 'c', 'd']);
	const ahead = tabJump(jumped.tab, 'forward', 1);
	assert.equal(ahead.tab.fileId, 'c');
	assert.deepEqual(idsOf(ahead.tab.backList), ['a', 'b']);
	assert.deepEqual(idsOf(ahead.tab.forwardList), ['d']);
	assert.equal(tabJump(tab, 'back', 3), null);
});

test('the address walked by the browser is a step of the tab when it is the one just before or after', () => {
	const tab = tabBack(tabGo(tabGo(tabMake('t', 'a'), 'b'), 'c')).tab;
	assert.equal(tabStepOf(tab, 'a'), 'back');
	assert.equal(tabStepOf(tab, 'c'), 'forward');
	assert.equal(tabStepOf(tab, 'x'), '');
});

test('the history is kept to a length, and read back from what the browser kept', () => {
	let tab = tabMake('t', 'n0');
	for (let index = 1; index <= TAB_HISTORY_MAX + 10; index += 1) tab = tabGo(tab, `n${index}`);
	assert.equal(tab.backList.length, TAB_HISTORY_MAX);
	const read = tabRead(JSON.parse(JSON.stringify(tabKeepOf(tab))), 'u');
	assert.equal(read.tabId, 'u');
	assert.deepEqual(read.backList, tab.backList);
	assert.deepEqual(tabRead('plain', 'v'), tabMake('v', 'plain'));
	assert.equal(tabRead({ fileId: '' }, 'w'), null);
	assert.deepEqual(tabRead({ fileId: 'a', backList: [{ fileId: 'b', scrollTop: -5 }, { nope: 1 }] }, 'x').backList, [{ fileId: 'b', scrollTop: 0 }]);
});
