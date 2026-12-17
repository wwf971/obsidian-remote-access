import test from 'node:test';
import assert from 'node:assert/strict';
import { DIALOG_CONFLICT, NoteStore, TAB_KIND_BROWSE } from './NoteStore.js';

// The store with a made-up service: what is typed, kept, asked about and saved. The service keeps
// one note and answers as web-note-data.md says.

const ASSET = 'w7w6acwk1b5';
const TEXT = `Field lines:\n\n![lines](asset:${ASSET})\n`;

function keeperFake() {
	const held = new Map();
	return {
		held,
		get: async (key) => held.get(key) ?? null,
		set: async (key, draft) => { held.set(key, draft); },
		remove: async (key) => { held.delete(key); },
		list: async (prefix) => [...held.entries()].filter(([key]) => key.startsWith(prefix)).map(([key, draft]) => ({ key, ...draft })),
	};
}

function apiFake() {
	const note = { vaultId: 'v1', nodeId: 'n1', kind: 'note', role: '', name: 'Maxwell', version: 3, seq: 9, containerId: 't1', state: 'live', meta: { status: 'draft' }, content: {} };
	const asset = { vaultId: 'v1', nodeId: ASSET, kind: 'asset', role: '', name: 'lines.png', version: 1, containerId: 'n1', state: 'live', meta: {}, content: { mime: 'image/png' } };
	const state = { note, text: TEXT, saveList: [] };
	const ok = (data) => ({ code: 0, message: '', data });
	const api = {
		isLink: false,
		state,
		nodeGet: async () => ok({ node: { ...state.note }, text: state.text }),
		edgeList: async () => ok({ outList: [{ edge: { src: 'n1', rel: 'CONTAIN', dst: ASSET, data: {} }, node: asset }, { edge: { src: 'n1', rel: 'REFER', dst: ASSET, data: { count: 1 } }, node: asset }], inList: [] }),
		nodeListGet: async (vaultId, idList) => ok({ nodeList: idList.includes(ASSET) ? [asset] : [] }),
		noteSave: async (vaultId, noteId, params) => {
			state.saveList.push(params);
			const seqEdit = state.note.seqEdit ?? state.note.seq;
			if (params.versionBase !== state.note.version || (params.editBase !== undefined && params.editBase !== seqEdit)) {
				return { code: -2, message: 'changed', data: { reason: 'versionChanged', node: { ...state.note, seqEdit } } };
			}
			// in place by default: the version stays, one event; isNewVersion: the next version
			const seq = seqEdit + 1;
			const versionNext = params.isNewVersion ? { version: state.note.version + 1, seq, seqEdit: seq } : { seqEdit: seq };
			state.note = { ...state.note, ...versionNext, name: params.name ?? state.note.name, meta: params.meta ?? state.note.meta };
			if (params.text !== undefined) state.text = params.text;
			return ok({ node: { ...state.note }, referList: [], assetTrashedList: (params.assetTrashList ?? []).map((id) => ({ nodeId: id })) });
		},
		childList: async () => ok({ itemList: [] }), pathGet: async () => ok({ nodeList: [] }), treeGet: async () => ok({ node: {}, childList: [] }),
		vaultGet: async () => ok({ vault: { vaultId: 'v1', name: 'Vault', node: {} }, relList: [], seq: 12 }),
	};
	return api;
}

async function storeOpen({ api = apiFake(), keeper = keeperFake() } = {}) {
	const store = new NoteStore({ api, draftKeeper: keeper });
	store.vaultId = 'v1';
	store.status = 'ready';
	await store.noteOpen('n1', { isPlaceKept: true });
	return { store, api, keeper };
}

test('what is typed is the draft of the note, kept in the browser, and gone once it is typed back', async () => {
	const { store, keeper } = await storeOpen();
	const entry = () => store.entryById.n1;
	assert.equal(entry().state, 'ready');
	assert.equal(store.isDirtyOf(entry()), false);
	store.editSet('n1', true);
	store.draftSet('n1', { text: `${TEXT}More.` });
	assert.equal(store.isDirtyOf(entry()), true);
	await store.draftKeep('n1');
	assert.equal(keeper.held.get('account/v1/n1').text, `${TEXT}More.`);
	assert.equal(keeper.held.get('account/v1/n1').base, 3);
	// typed back to what is saved: no draft, nothing kept
	store.draftSet('n1', { text: TEXT });
	assert.equal(entry().draft, null);
	await new Promise((resolve) => setTimeout(resolve, 5));
	assert.equal(keeper.held.has('account/v1/n1'), false);
	store.dispose();
});

test('a draft kept in the browser is found again when the note is opened, and said so', async () => {
	const keeper = keeperFake();
	await keeper.set('account/v1/n1', { text: 'typed before', base: 3, timeMs: 5, extra: { name: 'Maxwell renamed', metaText: '{}', assetTrashList: [], assetKeepList: [] } });
	const { store } = await storeOpen({ keeper });
	const entry = store.entryById.n1;
	assert.equal(entry.draft.text, 'typed before');
	assert.equal(entry.draft.name, 'Maxwell renamed');
	assert.equal(entry.isDraftFound, true);
	assert.equal(entry.isEditing, true);
	store.dispose();
});

test('an asset of the note taken out of its text is asked about at once, and goes with the save', async () => {
	const { store, api } = await storeOpen();
	store.editSet('n1', true);
	store.draftSet('n1', { text: 'Field lines:\n\n' });
	assert.deepEqual(store.entryById.n1.assetAskList, [ASSET]);
	// not saved while it is not answered
	await store.noteSave('n1');
	assert.equal(api.state.saveList.length, 0);
	assert.match(store.entryById.n1.saveMessage, /what becomes of the file/);
	store.assetAskAnswer('n1', ASSET, 'trash');
	assert.deepEqual(store.entryById.n1.assetAskList, []);
	await store.noteSave('n1');
	assert.deepEqual(api.state.saveList[0], { versionBase: 3, editBase: 9, isNewVersion: false, text: 'Field lines:\n\n', name: undefined, meta: undefined, assetTrashList: [ASSET] });
	assert.equal(store.entryById.n1.draft, null);
	// saved in place: the version stays, the last change moves on
	assert.equal(store.entryById.n1.node.version, 3);
	assert.equal(store.entryById.n1.node.seqEdit, 10);
	store.dispose();
});

test('an asset put back into the text is asked about no longer; one kept attached is not put into the trash', async () => {
	const { store, api } = await storeOpen();
	store.editSet('n1', true);
	store.draftSet('n1', { text: 'x' });
	assert.deepEqual(store.entryById.n1.assetAskList, [ASSET]);
	store.draftSet('n1', { text: `x ![lines](asset:${ASSET})` });
	assert.deepEqual(store.entryById.n1.assetAskList, []);
	store.draftSet('n1', { text: 'y' });
	store.assetAskAnswer('n1', ASSET, 'keep');
	await store.noteSave('n1');
	assert.equal(api.state.saveList[0].assetTrashList, undefined);
	store.dispose();
});

test('a note changed elsewhere: the save asks, keep mine saves over theirs, take theirs gives the draft up', async () => {
	const { store, api, keeper } = await storeOpen();
	store.editSet('n1', true);
	store.draftSet('n1', { text: `${TEXT}Mine.`, name: 'Mine' });
	// saved elsewhere meanwhile
	api.state.note = { ...api.state.note, version: 4 };
	api.state.text = `${TEXT}Theirs.`;
	await store.noteSave('n1');
	assert.equal(store.dialog.kind, DIALOG_CONFLICT);
	assert.equal(store.dialog.node.version, 4);
	assert.equal(store.dialog.textTheirs, `${TEXT}Theirs.`);
	assert.equal(store.entryById.n1.draft.text, `${TEXT}Mine.`);
	await store.conflictAnswer('mine');
	// saved in place over theirs: their version holds mine
	assert.equal(api.state.note.version, 4);
	assert.equal(api.state.text, `${TEXT}Mine.`);
	assert.equal(api.state.note.name, 'Mine');
	assert.equal(store.entryById.n1.draft, null);
	assert.equal(keeper.held.size, 0);

	// again, and theirs is taken
	store.draftSet('n1', { text: `${TEXT}Mine again.` });
	api.state.note = { ...api.state.note, version: 6 };
	api.state.text = `${TEXT}Theirs again.`;
	await store.noteSave('n1');
	assert.equal(store.dialog.kind, DIALOG_CONFLICT);
	await store.conflictAnswer('theirs');
	assert.equal(store.entryById.n1.draft, null);
	assert.equal(store.entryById.n1.text, `${TEXT}Theirs again.`);
	assert.equal(store.entryById.n1.node.version, 6);
	store.dispose();
});

test('a save is in place by default; as a new version when asked; another save in place since is a conflict', async () => {
	const { store, api } = await storeOpen();
	store.editSet('n1', true);
	store.draftSet('n1', { text: `${TEXT}One.` });
	await store.noteSave('n1');
	assert.equal(api.state.note.version, 3);
	assert.match(store.notice?.text ?? store.notice ?? '', /Saved “Maxwell”\./);
	store.draftSet('n1', { text: `${TEXT}Two.` });
	await store.noteSave('n1', { isNewVersion: true });
	assert.equal(api.state.saveList[1].isNewVersion, true);
	assert.equal(store.entryById.n1.node.version, 4);
	assert.match(store.notice?.text ?? store.notice ?? '', /as version 4/);
	// another page saved in place meanwhile: the same version, a later change
	store.draftSet('n1', { text: `${TEXT}Three.` });
	api.state.note = { ...api.state.note, seqEdit: api.state.note.seqEdit + 1 };
	await store.noteSave('n1');
	assert.equal(store.dialog.kind, DIALOG_CONFLICT);
	assert.equal(store.dialog.isNewVersion, false);
	await store.conflictAnswer('mine');
	assert.equal(api.state.note.version, 4);
	assert.equal(api.state.text, `${TEXT}Three.`);
	store.dispose();
});

test('metadata that is no JSON object is not saved, and says why', async () => {
	const { store, api } = await storeOpen();
	store.editSet('n1', true);
	store.draftSet('n1', { metaText: '{ "status": ' });
	await store.noteSave('n1');
	assert.equal(api.state.saveList.length, 0);
	assert.match(store.entryById.n1.saveMessage, /metadata is not saved/);
	store.draftSet('n1', { metaText: '{ "status": "done" }' });
	await store.noteSave('n1');
	assert.deepEqual(api.state.saveList[0].meta, { status: 'done' });
	assert.equal(api.state.saveList[0].text, undefined);
	store.dispose();
});

test('the browser of topics is a tab like the others: closed by its cross, a new one by the +', async () => {
	const { store } = await storeOpen();
	// opened by noteOpen alone (the vault itself was not opened): only the note tab
	assert.deepEqual(store.tabList.map((tab) => tab.noteId ?? tab.kind), ['n1']);
	store.tabNew();
	const browse = store.tabList[1];
	assert.equal(browse.kind, TAB_KIND_BROWSE);
	assert.equal(store.tabIdActive, browse.tabId);
	assert.equal(store.isBrowseActive, true);
	assert.equal(store.noteIdActive, '');
	// a note opened from the browser takes a tab of its own: the browser tab is never replaced
	store.tabActivate(browse.tabId);
	await store.noteOpen('n1');
	assert.equal(store.tabList.length, 2);
	// the browser tab closed: the note tab is shown; every tab closed: none is shown
	store.tabClose(browse.tabId);
	assert.deepEqual(store.tabList.map((tab) => tab.noteId ?? tab.kind), ['n1']);
	store.tabClose(store.tabList[0].tabId);
	assert.equal(store.tabList.length, 0);
	assert.equal(store.tabIdActive, '');
	assert.equal(store.entryActive, null);
	store.dispose();
});

test('the Remove of a picture is asked once; for a file of the note the answer also says what becomes of the file', async () => {
	const { store } = await storeOpen();
	store.editSet('n1', true);
	const asked = store.pictureRemoveAsk({ src: `asset:${ASSET}`, alt: 'lines' });
	assert.equal(store.dialog.kind, 'pictureRemove');
	assert.equal(store.dialog.assetId, ASSET);
	store.pictureRemoveAnswer('trash');
	assert.equal(await asked, true);
	// the editor then takes the picture out of the text: it is not asked about again, it goes to the trash
	store.draftSet('n1', { text: 'Field lines:\n\n' });
	assert.deepEqual(store.entryById.n1.assetAskList, []);
	assert.deepEqual(store.entryById.n1.draft.assetTrashList, [ASSET]);
	// closed without an answer: not removed
	const again = store.pictureRemoveAsk({ src: 'https://example.com/a.png', alt: '' });
	assert.equal(store.dialog.assetId, '');
	store.dialogClose();
	assert.equal(await again, false);
	store.dispose();
});
