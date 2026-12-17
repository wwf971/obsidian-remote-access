import test from 'node:test';
import assert from 'node:assert/strict';
import { VaultStore } from './VaultStore.js';

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const until = async (isDone, text) => {
	const end = Date.now() + 4000;
	while (!isDone()) {
		if (Date.now() > end) throw new Error(`not within 4 s: ${text}`);
		await wait(15);
	}
};

// a place for drafts, as the keeper of the editor is asked
function keeperMake() {
	const draftByKey = new Map();
	return {
		draftByKey,
		get: async (key) => draftByKey.get(key) ?? null,
		set: async (key, draft) => { draftByKey.set(key, { ...draft, timeMs: draft.timeMs ?? 1700000000000 }); },
		remove: async (key) => { draftByKey.delete(key); },
	};
}

// a service that answers as the contract says, over a vault of two notes kept here
function serviceMake({ isEditable = true } = {}) {
	const asked = [];
	const disk = {
		n1: { text: '# Plan\n\nsee [[Other]]\n', hash: 'h1' },
		n2: { text: '# Other\n', hash: 'h9' },
	};
	const fileOf = (fileId) => ({ fileId, path: fileId === 'n1' ? 'Projects/Plan.md' : 'Other.md', name: fileId === 'n1' ? 'Plan.md' : 'Other.md', parentId: '', kind: 'note', ext: '.md', hash: disk[fileId].hash, mtimeMs: 1 });
	const linkListOf = (fileId) => (fileId === 'n1' && disk.n1.text.includes('[[Other]]') ? [{ raw: 'Other', dst: 'n2', dstFile: fileOf('n2'), linkKind: 'wiki' }] : []);
	const vault = { vaultId: 'v1', name: 'Vault', setting: { isEditable }, state: {}, isAgentOnline: true };
	let writeAnswer = null;
	const api = {
		isLink: false,
		spaceGet: async () => ({ code: 0, data: { vaultList: [vault] } }),
		vaultGet: async () => ({ code: 0, data: { vault } }),
		dirList: async () => ({ code: 0, data: { fileList: [fileOf('n1'), fileOf('n2')], cursor: null } }),
		fileGet: async (vaultId, { fileId }) => (disk[fileId] ? { code: 0, data: { file: fileOf(fileId) } } : { code: -3, message: 'no such file' }),
		noteGet: async (vaultId, { fileId }) => ({ code: 0, data: { file: fileOf(fileId), text: disk[fileId].text, linkList: linkListOf(fileId) } }),
		backlinkList: async () => ({ code: 0, data: { linkList: [], cursor: null } }),
		fileUrlGet: async () => ({ code: 0, data: { urlByFileId: {} } }),
		fileSearch: async (vaultId, query) => {
			asked.push(['fileSearch', query]);
			return { code: 0, data: { source: 'agent', hitList: [{ file: fileOf('n2'), markList: [[0, 2]] }, { file: { fileId: 'd1', kind: 'dir', path: 'Other dir' }, markList: [] }] } };
		},
		noteWrite: async (vaultId, params) => {
			asked.push(['noteWrite', params.fileId, params.hashBase, params.isForced]);
			if (writeAnswer) return writeAnswer;
			if (params.hashBase && params.hashBase !== disk[params.fileId].hash && !params.isForced) return { code: -2, message: 'changed', data: { reason: 'noteChanged', file: fileOf(params.fileId) } };
			disk[params.fileId] = { text: params.text, hash: `h${params.text.length}` };
			return { code: 0, data: { file: fileOf(params.fileId), linkList: linkListOf(params.fileId), isChanged: true } };
		},
	};
	return { api, asked, disk, writeAnswerSet: (answer) => { writeAnswer = answer; } };
}

async function storeOpen({ keeper = keeperMake(), service = serviceMake() } = {}) {
	const store = new VaultStore({ api: service.api, storage: null, draftKeeper: keeper });
	await store.load();
	await store.fileOpen('n1');
	await until(() => store.entryById.n1?.state === 'ready', 'the note read');
	return { store, keeper, service };
}

test('a note written: what is typed is not saved until Save, kept in the browser meanwhile', async () => {
	const { store, keeper, service } = await storeOpen();
	assert.equal(store.isEditAllowed, true);
	assert.equal(store.editIs('n1'), false);
	store.editModeSet('n1', true);
	assert.equal(store.editIs('n1'), true);
	assert.equal(store.textShownOf('n1'), '# Plan\n\nsee [[Other]]\n');
	store.editTextSet('n1', '# Plan\n\nsee [[Other]] and more\n');
	assert.equal(store.dirtyIs('n1'), true);
	assert.equal(store.tabTitleOf(store.tabActive), '● Plan');
	assert.equal(store.textShownOf('n1'), '# Plan\n\nsee [[Other]] and more\n');
	assert.equal(service.disk.n1.text, '# Plan\n\nsee [[Other]]\n');
	await until(() => keeper.draftByKey.has('account/v1/n1'), 'the draft kept');
	assert.equal(keeper.draftByKey.get('account/v1/n1').base, 'h1');
	// typed back to what was read: no change, no draft
	store.editTextSet('n1', '# Plan\n\nsee [[Other]]\n');
	assert.equal(store.dirtyIs('n1'), false);
	await until(() => !keeper.draftByKey.has('account/v1/n1'), 'the draft taken out');
	// saved: with the hash of the note as it was read
	store.editTextSet('n1', '# Plan\n\nnew words\n');
	await store.editSave('n1');
	assert.deepEqual(service.asked.filter((one) => one[0] === 'noteWrite').at(-1), ['noteWrite', 'n1', 'h1', false]);
	assert.equal(service.disk.n1.text, '# Plan\n\nnew words\n');
	assert.equal(store.dirtyIs('n1'), false);
	assert.equal(store.entryById.n1.text, '# Plan\n\nnew words\n');
	assert.equal(store.entryById.n1.edit.hashBase, service.disk.n1.hash);
	// the links of the note as the service resolved them again: none now
	assert.deepEqual(store.entryById.n1.model.outgoingList, []);
	await until(() => !keeper.draftByKey.has('account/v1/n1'), 'the draft taken out after the save');
	assert.match(store.notice.text, /Plan is saved/);
});

test('a draft kept by an earlier visit is found again when the note is read', async () => {
	const keeper = keeperMake();
	await keeper.set('account/v1/n1', { text: '# Plan\n\ntyped before the reload\n', base: 'h1', extra: { linkKnown: { idea: { fileId: 'n2', path: 'Other.md', name: 'Other.md', kind: 'note', ext: '.md' } } } });
	const { store } = await storeOpen({ keeper });
	assert.equal(store.dirtyIs('n1'), true);
	assert.equal(store.entryById.n1.edit.isFound, true);
	assert.equal(store.entryById.n1.edit.isBaseChanged, false);
	assert.equal(store.editIs('n1'), true);
	assert.equal(store.textShownOf('n1'), '# Plan\n\ntyped before the reload\n');
	// what the autocomplete knew of its links came back with it
	assert.equal(store.linkOfRaw('n1', 'Idea').dst, 'n2');
	// a draft typed over another note than the disk holds now says so
	const keeperOld = keeperMake();
	await keeperOld.set('account/v1/n1', { text: 'older draft', base: 'h0' });
	const other = await storeOpen({ keeper: keeperOld });
	assert.equal(other.store.entryById.n1.edit.isBaseChanged, true);
	// a draft that holds what the note holds is no draft
	const keeperSame = keeperMake();
	await keeperSame.set('account/v1/n1', { text: '# Plan\n\nsee [[Other]]\n', base: 'h1' });
	const same = await storeOpen({ keeper: keeperSame });
	assert.equal(same.store.dirtyIs('n1'), false);
	assert.equal(keeperSame.draftByKey.size, 0);
});

test('a note changed at home meanwhile: nothing is written until the person chooses', async () => {
	const { store, service, keeper } = await storeOpen();
	store.editModeSet('n1', true);
	store.editTextSet('n1', 'mine');
	service.disk.n1 = { text: 'theirs', hash: 'h-theirs' };
	await store.editSave('n1');
	assert.equal(service.disk.n1.text, 'theirs');
	assert.equal(store.editAsk.kind, 'conflict');
	await until(() => store.editAsk?.state === 'ready', 'theirs read');
	assert.equal(store.editAsk.textTheirs, 'theirs');
	assert.equal(store.dirtyIs('n1'), true);
	// keep mine: written over it
	await store.conflictKeepMine();
	assert.equal(service.disk.n1.text, 'mine');
	assert.equal(store.editAsk, null);
	assert.equal(store.dirtyIs('n1'), false);
	// once more, taking theirs: what was typed is given up, the note read again
	store.editTextSet('n1', 'mine again');
	service.disk.n1 = { text: 'theirs again', hash: 'h-theirs-2' };
	await store.editSave('n1');
	assert.equal(store.editAsk.kind, 'conflict');
	store.conflictTakeTheirs();
	await until(() => store.entryById.n1.text === 'theirs again' && store.entryById.n1.state === 'ready', 'theirs taken');
	assert.equal(store.dirtyIs('n1'), false);
	assert.equal(store.textShownOf('n1'), 'theirs again');
	await until(() => keeper.draftByKey.size === 0, 'no draft left');
});

test('a save refused says why and keeps what was typed; a discard asks first', async () => {
	const { store, service } = await storeOpen();
	store.editModeSet('n1', true);
	store.editTextSet('n1', 'typed');
	service.writeAnswerSet({ code: -4, message: 'busy', data: { reason: 'scanRunning' } });
	await store.editSave('n1');
	assert.equal(store.dirtyIs('n1'), true);
	assert.match(store.notice.text, /busy with this vault.*Save again/);
	assert.equal(store.notice.isError, true);
	assert.equal(store.editAsk, null);
	store.editDiscardAsk('n1');
	assert.deepEqual(store.editAsk, { kind: 'discard', fileId: 'n1' });
	store.editDiscard('n1');
	assert.equal(store.dirtyIs('n1'), false);
	assert.equal(store.textShownOf('n1'), '# Plan\n\nsee [[Other]]\n');
	assert.equal(store.editAsk, null);
});

test('a vault read only writes nothing, and says why', async () => {
	const { store } = await storeOpen({ service: serviceMake({ isEditable: false }) });
	assert.equal(store.isEditAllowed, false);
	assert.match(store.editWhy, /read only/);
	store.editModeSet('n1', true);
	assert.equal(store.editIs('n1'), false);
	assert.match(store.notice.text, /read only/);
});

test('one finding for the Quick Switcher and the autocomplete; a link put by it leads somewhere at once', async () => {
	const { store, service } = await storeOpen();
	// nothing typed: what was opened lately (the note shown is left out)
	await store.fileOpen('n2');
	await until(() => store.entryById.n2?.state === 'ready', 'the second note read');
	const recent = await store.fileFind('');
	assert.equal(recent.source, 'recent');
	assert.deepEqual(recent.hitList.map((hit) => hit.file.fileId), ['n1']);
	const found = await store.fileFind(' oth ');
	assert.deepEqual(service.asked.at(-1), ['fileSearch', 'oth']);
	assert.equal(found.source, 'agent');
	// folders are no target of a link
	assert.deepEqual(found.hitList.map((hit) => hit.file.fileId), ['n2']);
	// a link typed since the note was saved leads nowhere the page knows, until it is told
	assert.equal(store.linkOfRaw('n1', 'Other note'), null);
	store.linkKnownAdd('n1', 'Other note', found.hitList[0].file);
	assert.equal(store.linkOfRaw('n1', 'other note').dst, 'n2');
	assert.equal(store.resolvedKeyListOf('n1').length, 2);
	// a link the service resolved is found by its target as written
	assert.equal(store.linkOfRaw('n1', 'Other').dst, 'n2');
});
