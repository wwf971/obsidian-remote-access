import test from 'node:test';
import assert from 'node:assert/strict';
import {
	COMMAND_LIST, commandByKeyBuild, keyCanonical, keyHasModifier, keyListByCommandBuild, keyListByCommandSet, keyOfEvent, labelOf, overrideOf, overrideRead, rowListBuild,
} from './vault-hotkey.js';

const event = (code, modifier = {}) => ({ code, ctrlKey: false, shiftKey: false, altKey: false, metaKey: false, ...modifier });

test('a key is read from the place of the key, not from what it types', () => {
	assert.equal(keyOfEvent({ ...event('KeyQ', { altKey: true }), key: 'œ' }), 'alt+q');
	assert.equal(keyOfEvent(event('ArrowLeft', { altKey: true, shiftKey: true })), 'shift+alt+left');
	assert.equal(keyOfEvent(event('AltLeft', { altKey: true })), '');
	assert.equal(keyOfEvent({ ...event('KeyA'), isComposing: true }), '');
	assert.equal(keyOfEvent(event('F5')), 'f5');
});

test('a text is read as a key however it is written', () => {
	assert.equal(keyCanonical('Ctrl+Shift+T'), 'ctrl+shift+t');
	assert.equal(keyCanonical('shift ctrl t'), 'ctrl+shift+t');
	assert.equal(keyCanonical('⌥Q'), 'alt+q');
	assert.equal(keyCanonical('cmd+left'), 'meta+left');
	assert.equal(keyCanonical('ctrl+nothing'), '');
	assert.equal(keyCanonical('ctrl'), '');
});

test('a key as it is read', () => {
	assert.equal(labelOf('alt+q'), 'Alt+Q');
	assert.equal(labelOf('ctrl+shift+left'), 'Ctrl+Shift+←');
	assert.equal(labelOf('alt+q', true), '⌥Q');
	assert.equal(keyHasModifier('alt+q'), true);
	assert.equal(keyHasModifier('shift+a'), false);
	assert.equal(keyHasModifier('f5'), true);
});

test('ctrl+q opens the Quick Switcher by default, and no default key is given twice', () => {
	const byCommand = keyListByCommandBuild({});
	const commandByKey = commandByKeyBuild(byCommand);
	assert.equal(commandByKey['ctrl+q'], 'quickSwitcher');
	assert.equal(commandByKey['ctrl+m'], 'fileMove');
	const keyList = COMMAND_LIST.flatMap((one) => one.keyList);
	assert.equal(new Set(keyList).size, keyList.length);
	for (const key of keyList) assert.equal(keyCanonical(key), key);
});

test('only the keys that differ from the defaults are kept', () => {
	let byCommand = keyListByCommandBuild({});
	assert.deepEqual(overrideOf(byCommand), {});
	byCommand = keyListByCommandSet(byCommand, 'search', 0, 'Ctrl+K');
	assert.deepEqual(overrideOf(byCommand), { search: ['ctrl+k'] });
	// a first key cleared gives its place to the second
	byCommand = keyListByCommandSet(byCommand, 'quickSwitcher', 0, '');
	assert.deepEqual(overrideOf(byCommand).quickSwitcher, ['ctrl+o']);
	// back to the default: nothing kept of it
	byCommand = keyListByCommandSet(byCommand, 'search', 0, 'ctrl+shift+f');
	assert.equal(overrideOf(byCommand).search, undefined);
	assert.equal(commandByKeyBuild(byCommand)['ctrl+o'], 'quickSwitcher');
	assert.equal(rowListBuild(byCommand).find((row) => row.id === 'quickSwitcher').keyList[1], '');
});

test('an override that does not read is dropped', () => {
	assert.deepEqual(overrideRead({ nothing: ['alt+x'], search: ['Alt+X', 'bad key', 'alt+x'], navBack: 'alt+y' }), { search: ['alt+x'] });
	assert.deepEqual(keyListByCommandBuild({ tabClose: [] }).tabClose, []);
});
