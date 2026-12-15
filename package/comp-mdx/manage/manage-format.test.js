import test from 'node:test';
import assert from 'node:assert/strict';
import {
	PLACE_AGENT, PLACE_VAULT, WAY_MACHINE, accessLineOf, accessOfWay, accessWayListOf, agentSaysOf, excludeListOf, installStepListOf, locationWhyOf,
	managePlaceBuild, managePlaceRead, manageTreeBuild, mountNameIsValid, mountNameOf, nameNextOf, settingDraftOf, settingPatchOf, settingWhyOf,
} from './manage-format.js';

test('a place is the overview, an agent or a vault', () => {
	assert.deepEqual(managePlaceRead(''), { kind: '', id: '' });
	assert.deepEqual(managePlaceRead('agent/abc'), { kind: PLACE_AGENT, id: 'abc' });
	assert.deepEqual(managePlaceRead('/vault/v1/'), { kind: PLACE_VAULT, id: 'v1' });
	assert.deepEqual(managePlaceRead('other/x'), { kind: '', id: '' });
	assert.equal(managePlaceBuild(PLACE_VAULT, 'v1'), 'vault/v1');
	assert.equal(managePlaceBuild(), '');
});

test('the tree holds each agent with its vaults, and a vault of no agent at the top', () => {
	const itemList = manageTreeBuild(
		[{ agentId: 'b', name: 'raspi' }, { agentId: 'a', name: 'NAS box' }],
		[{ vaultId: 'v2', name: 'Work', agentId: 'b' }, { vaultId: 'v1', name: 'Notes', agentId: 'b' }, { vaultId: 'v3', name: 'Lost', agentId: 'gone' }],
	);
	assert.deepEqual(itemList.map((item) => [item.id, item.parentId]), [
		['agent/a', null], ['agent/b', null], ['vault/v1', 'agent/b'], ['vault/v2', 'agent/b'], ['vault/v3', null],
	]);
	assert.equal(itemList[0].isFolder, true);
});

test('a new name is the word, then the word and the first free number', () => {
	assert.equal(nameNextOf('Agent', []), 'Agent');
	assert.equal(nameNextOf('Agent', ['agent', 'Agent 2']), 'Agent 3');
});

test('an agent is online, away or never connected', () => {
	assert.equal(agentSaysOf({ isOnline: true, timeSeenMs: 5 }).label, 'Online');
	assert.equal(agentSaysOf({ isOnline: false, timeSeenMs: 0 }).label, 'Never connected');
	assert.match(agentSaysOf({ isOnline: false, timeSeenMs: 1000 }, 1000 + 7200 * 1000).says, /2 h ago/);
});

test('the ways an agent reaches a folder: its mounts, its places, a folder of the machine', () => {
	const wayList = accessWayListOf({
		capability: { smb: { isSupported: true } },
		mountList: [{ name: 'data', location: 'nas', path: '/x/mnt/data', state: 'mounted' }, { name: 'old', state: 'failed', message: 'denied' }],
		locationList: [{ name: 'nas', host: '192.168.1.4', share: 'Data' }],
	});
	assert.deepEqual(wayList.map((way) => way.id), ['mount:data', 'mount:old', 'smb:nas', WAY_MACHINE]);
	assert.equal(wayList[1].isDisabled, true);
	assert.match(wayList[1].why, /denied/);
	assert.deepEqual(accessOfWay(wayList[0], ['data', 'Note']), { kind: 'mount', mountName: 'data', path: 'data/Note' });
	assert.deepEqual(accessOfWay(wayList[2], []), { kind: 'smb', location: 'nas', path: '' });
	assert.deepEqual(accessOfWay(wayList[3], ['srv', 'notes']), { kind: 'mount', path: '/srv/notes' });
	assert.equal(accessWayListOf({ locationList: [{ name: 'nas' }] }).find((way) => way.kind === 'smb').isDisabled, true);
	// what an agent has none of is offered greyed, saying how it is had
	const noneList = accessWayListOf({ capability: { mount: { isSupported: true } } });
	assert.deepEqual(noneList.map((way) => [way.id, way.isDisabled]), [['mount:', true], ['smb:', true], [WAY_MACHINE, false]]);
	assert.match(noneList[0].why, /mount one/);
	assert.match(accessLineOf({ kind: 'mount', mountName: 'data', path: 'data/Note' }), /share data/);
});

test('a mount name is what a folder may be called', () => {
	assert.equal(mountNameIsValid('nas-data'), true);
	assert.equal(mountNameIsValid('NAS data'), false);
	assert.equal(mountNameOf('NAS Data!'), 'nas-data');
	assert.equal(mountNameOf('数据'), 'share');
});

test('a network place says what it lacks', () => {
	const place = { name: 'nas', host: '192.168.1.4', share: 'Data', user: 'u', password: 'p' };
	assert.equal(locationWhyOf(place, { isNew: true, nameList: [] }), '');
	assert.match(locationWhyOf(place, { isNew: true, nameList: ['nas'] }), /already/);
	assert.match(locationWhyOf({ ...place, password: '' }, { isNew: true, nameList: [] }), /password/);
	// set again without a password: the agent keeps the one it had
	assert.equal(locationWhyOf({ ...place, password: '' }, { isNew: false, nameList: ['nas'] }), '');
});

test('the settings of a vault are a draft, and only what differs is written', () => {
	const setting = { contentIndex: { isOn: true, charMax: 20000 }, isNoteKept: true, noteKeepSizeMax: 2097152, scanIntervalMin: 30, excludeNameList: ['.obsidian', '.trash'], hotkey: { a: ['alt+q'] } };
	const draft = settingDraftOf(setting);
	assert.deepEqual(settingPatchOf(draft, setting), {});
	assert.deepEqual(settingPatchOf({ ...draft, isContentIndexOn: false, excludeText: '.obsidian, .trash, .git' }, setting), {
		contentIndex: { isOn: false, charMax: 20000 }, excludeNameList: ['.obsidian', '.trash', '.git'],
	});
	assert.deepEqual(excludeListOf(' a ,b\nb, '), ['a', 'b']);
	assert.equal(settingWhyOf(draft), '');
	assert.match(settingWhyOf({ ...draft, contentCharMax: 10 }), /characters/);
	// with the index off, its size is not asked
	assert.equal(settingWhyOf({ ...draft, isContentIndexOn: false, contentCharMax: 10 }), '');
});

test('the install steps carry the token', () => {
	const stepList = installStepListOf('tok123', 'Raspi 5');
	assert.equal(stepList.length, 2);
	assert.match(stepList[0].code, /agent_send\.py raspi-5 install --token-stdin <<< 'tok123'/);
	assert.match(stepList[1].code, /join tok123/);
});

test('the asset cache of an agent: what it says, a draft of its setting, what may be saved', async () => {
	const { cacheDraftOf, cachePatchOf, cacheStateRead, cacheWhyOf, durationHourTextOf } = await import('./manage-format.js');
	const state = cacheStateRead({ entryCount: 3, byteCount: 2048, setting: { ttlHour: 168, sizeMaxMb: 2048 }, timeCleanLastMs: 5 });
	assert.equal(state.isKnown, true);
	assert.equal(cacheStateRead(undefined).isKnown, false);
	assert.deepEqual(cachePatchOf(cacheDraftOf(state), state), {});
	assert.deepEqual(cachePatchOf({ ttlHour: 24, sizeMaxMb: 2048 }, state), { ttlHour: 24 });
	assert.equal(cacheWhyOf({ ttlHour: 24, sizeMaxMb: 512 }), '');
	assert.match(cacheWhyOf({ ttlHour: 0, sizeMaxMb: 512 }), /kept from/);
	assert.match(cacheWhyOf({ ttlHour: 24, sizeMaxMb: 8 }), /holds from/);
	assert.equal(durationHourTextOf(168), '7 days');
	assert.equal(durationHourTextOf(36), '36 hours');
	assert.equal(durationHourTextOf(1), '1 hour');
});

test('a vault read only or editable; an editable one on a share mounted read only', async () => {
	const { settingDraftOf, settingPatchOf, vaultMountReadOnlyOf } = await import('./manage-format.js');
	const setting = { isEditable: false, scanIntervalMin: 30 };
	const draft = settingDraftOf(setting);
	assert.equal(draft.isEditable, false);
	assert.deepEqual(settingPatchOf({ ...draft, isEditable: true }, setting), { isEditable: true });
	const vault = { access: { kind: 'mount', mountName: 'nas', path: 'Note' } };
	assert.equal(vaultMountReadOnlyOf(vault, { mountList: [{ name: 'nas', isReadOnly: true }] }).name, 'nas');
	assert.equal(vaultMountReadOnlyOf(vault, { mountList: [{ name: 'nas', isReadOnly: false }] }), null);
	assert.equal(vaultMountReadOnlyOf({ access: { kind: 'smb', location: 'nas' } }, { mountList: [] }), null);
});
