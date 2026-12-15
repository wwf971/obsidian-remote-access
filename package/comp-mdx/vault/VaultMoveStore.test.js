import test from 'node:test';
import assert from 'node:assert/strict';
import { VaultMoveStore, VIEW_PROGRESS } from './VaultMoveStore.js';
import { LINK_DONE, LINK_PENDING, LINK_PROCESSING, LINK_UNCHANGED, MOVE_DONE, MOVE_LINKING, OPTION_CREATE } from './vault-move.js';

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const until = async (isDone, text) => {
	const end = Date.now() + 4000;
	while (!isDone()) {
		if (Date.now() > end) throw new Error(`not within 4 s: ${text}`);
		await wait(20);
	}
};

// a host standing for the reader, and a service that answers as the contract says
function hostMake() {
	const asked = [];
	const fileList = {
		n1: { fileId: 'n1', kind: 'note', name: 'Plan.md', path: 'Projects/Plan.md' },
		d1: { fileId: 'd1', kind: 'dir', name: 'Archive', path: 'Archive' },
	};
	const linkList = [
		{ src: 's1', srcPath: 'A.md', line: 3, raw: 'Plan', rawNew: 'Plan', state: LINK_UNCHANGED },
		{ src: 's2', srcPath: 'B.md', line: 1, raw: 'Projects/Plan', rawNew: 'Archive/Plan', state: LINK_PENDING },
	];
	let pollCount = 0;
	const api = {
		fileSearch: async (vaultId, query, mode, limit, option) => {
			asked.push(['fileSearch', query, option?.kind]);
			return { code: 0, data: { hitList: [{ file: { kind: 'dir', path: 'Archive', fileId: 'd1' }, markList: [[0, 2]] }, { file: { kind: 'note', path: 'Arc.md' }, markList: [] }] } };
		},
		fileGet: async (vaultId, { path }) => (path === 'Archive' ? { code: 0, data: { file: fileList.d1 } } : { code: -3, message: 'no such file' }),
		fileMove: async (vaultId, params) => {
			asked.push(['fileMove', params.pathNew, params.isDryRun, params.isLinkUpdated]);
			if (params.pathNew === 'Taken/Plan.md') return { code: -8, message: 'a file lies there already', data: { reason: 'targetExists' } };
			const plan = { fileId: params.fileId, pathOld: 'Projects/Plan.md', pathNew: params.pathNew, isLinkUpdated: params.isLinkUpdated, linkList };
			return params.isDryRun ? { code: 0, data: { plan } } : { code: 0, data: { moveId: 'm1', plan } };
		},
		moveGet: async () => {
			pollCount += 1;
			const state = pollCount < 2 ? MOVE_LINKING : MOVE_DONE;
			return { code: 0, data: { move: { moveId: 'm1', state, linkList: [linkList[0], { ...linkList[1], state: pollCount < 2 ? LINK_PROCESSING : LINK_DONE }] } } };
		},
	};
	const followed = [];
	const noticeList = [];
	const host = {
		api, vaultId: 'v1', isAgentOnline: true, moveWhy: '',
		fileGet: (fileId) => fileList[fileId] ?? null,
		noticeSet: (text, isError) => noticeList.push([text, isError]),
		moveFollow: (job) => followed.push(job),
	};
	return { host, asked, followed, noticeList };
}

test('a move made ready: the folder found as typed, the plan asked of what stands, Move greyed until it is known', async () => {
	const { host, asked } = hostMake();
	const store = new VaultMoveStore({ host });
	store.open('n1');
	assert.equal(store.dialog.nameText, 'Plan');
	assert.equal(store.dialog.ext, '.md');
	assert.equal(store.dialog.folderText, 'Projects/');
	assert.match(store.moveWhy, /already there/);

	store.folderTextSet('arc');
	await until(() => store.folder.state === 'ready', 'the folders found');
	assert.deepEqual(asked.find((one) => one[0] === 'fileSearch'), ['fileSearch', 'arc', 'dir']);
	assert.deepEqual(store.folderOptionList.map((one) => one.label), ['Archive/', 'Create folder "arc/"']);
	assert.equal(store.isFolderNew, true);

	store.folderChoose(store.folderOptionList[0]);
	assert.equal(store.dialog.folderText, 'Archive/');
	assert.equal(store.pathNew, 'Archive/Plan.md');
	assert.equal(store.moveWhy, 'Looking at what the move would change…');
	await until(() => store.plan.state === 'ready', 'the plan');
	assert.equal(store.moveWhy, '');
	assert.equal(store.planSummary.text, '2 links point to it: 1 will be written anew, 1 still finds it by its name.');

	store.linkUpdateSet(false);
	await until(() => store.plan.state === 'ready' && asked.some((one) => one[0] === 'fileMove' && one[3] === false), 'the plan without links');

	store.folderTextSet('Taken');
	await until(() => store.plan.state === 'error', 'a refused plan');
	assert.match(store.moveWhy, /lies there already/);

	store.nameTextSet('a#b');
	assert.match(store.moveWhy, /holds none of/);
	store.close();
	assert.equal(store.dialog, null);
});

test('the move made: watched until it ends, and the reader told to follow it', async () => {
	const { host, followed } = hostMake();
	const store = new VaultMoveStore({ host });
	store.open('n1');
	store.folderChoose({ kind: OPTION_CREATE, path: 'Archive/2026', isDisabled: false });
	assert.equal(store.isFolderNew, true);
	await until(() => store.plan.state === 'ready', 'the plan');
	await store.start();
	assert.equal(store.dialog.view, VIEW_PROGRESS);
	assert.equal(store.isJobRunning, true);
	assert.match(store.moveWhy, /Another move/);
	await until(() => followed.length === 1, 'the move ended');
	assert.equal(store.job.move.state, MOVE_DONE);
	assert.equal(store.jobCount.doneCount, 1);
	assert.equal(followed[0].pathNew, 'Archive/2026/Plan.md');
	// the panel closed and opened again while nothing runs
	store.close();
	store.panelOpen();
	assert.equal(store.dialog.view, VIEW_PROGRESS);
	store.stop();
});

test('a folder is not moved here', () => {
	const { host, noticeList } = hostMake();
	const store = new VaultMoveStore({ host });
	store.open('d1');
	assert.equal(store.dialog, null);
	assert.match(noticeList[0][0], /not a folder/);
});
