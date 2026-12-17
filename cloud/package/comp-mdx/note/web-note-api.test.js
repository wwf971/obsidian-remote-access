import test from 'node:test';
import assert from 'node:assert/strict';
import { API, noteLinkApiBuild, transportAccountBuild, transportLinkBuild, webNoteApiBuild } from './web-note-api.js';

function serviceStoreFake({ instanceCode = 0 } = {}) {
	const callList = [];
	return {
		callList,
		instanceOfTemplateEnsure: async (templateName) => ({ code: instanceCode, message: instanceCode ? 'sign in' : '', data: { serviceId: 's1', templateName } }),
		apiCall: async (target, api, params) => {
			callList.push({ target, api, params });
			if (api === API.vaultRemove) return { code: 0, data: { jobId: 'j1', serviceId: 's1', status: 'queued' } };
			return { code: 0, data: { api } };
		},
		jobGet: async () => ({ code: 0, data: { jobId: 'j1', status: 'done', result: { code: 0, data: { vaultId: 'v1', rowRemovedCount: 9 } } } }),
	};
}

test('the account asks its one instance, by the name of the template', async () => {
	const serviceStore = serviceStoreFake();
	const api = webNoteApiBuild(transportAccountBuild({ serviceStore, sleep: async () => {} }));
	assert.equal(api.isLink, false);
	const answer = await api.childList('v1', 't1', { relId: 'COLLECT' });
	assert.equal(answer.code, 0);
	assert.deepEqual(serviceStore.callList[0], { target: { templateName: 'web-note' }, api: 'childList', params: { vaultId: 'v1', nodeId: 't1', relId: 'COLLECT' } });
	assert.deepEqual((await api.instanceGet()).data, { serviceId: 's1' });
	// a key that says nothing is not sent
	await api.noteSave('v1', 'n1', { versionBase: 2, text: 'x' });
	assert.deepEqual(serviceStore.callList[1].params, { vaultId: 'v1', noteId: 'n1', versionBase: 2, text: 'x' });
	// a job is read until it is done
	assert.deepEqual((await api.vaultRemove('v1')).data, { vaultId: 'v1', rowRemovedCount: 9 });
});

test('an account that is not served is told so, and asked again next time', async () => {
	const serviceStore = serviceStoreFake({ instanceCode: -7 });
	const api = webNoteApiBuild(transportAccountBuild({ serviceStore }));
	assert.equal((await api.spaceGet()).code, -7);
	assert.equal(serviceStore.callList.length, 0);
});

test('a link asks linkCall with its token', async () => {
	const askList = [];
	const api = webNoteApiBuild(transportLinkBuild({ key: 's1.tok9', publicCall: async (serviceId, name, params) => { askList.push({ serviceId, name, params }); return { code: 0, data: {} }; } }));
	assert.equal(api.isLink, true);
	await api.nodeGet('', '', { isTextIncluded: true });
	assert.deepEqual(askList[0], { serviceId: 's1', name: 'linkCall', params: { token: 'tok9', api: 'nodeGet', params: { vaultId: '', nodeId: '', isTextIncluded: true } } });
	const none = webNoteApiBuild(transportLinkBuild({ key: 'nothing', publicCall: async () => ({ code: 0 }) }));
	assert.equal((await none.nodeGet('', '')).data.reason, 'noKey');
});

test('the links of a note as the panel of public links asks for them', async () => {
	const askList = [];
	const api = {
		linkList: async (...args) => { askList.push(['list', ...args]); return { code: 0, data: { linkList: [{ linkId: 'l1', key: 's1.t' }], describe: {} } }; },
		linkCreate: async (...args) => { askList.push(['create', ...args]); return { code: 0, data: { link: { linkId: 'l2', key: 's1.u' } } }; },
		linkSet: async (...args) => { askList.push(['set', ...args]); return { code: 0, data: { link: { linkId: 'l2' } } }; },
		linkRevoke: async () => ({ code: 0, data: { link: { linkId: 'l2', state: 'revoked' } } }),
		linkRemove: async () => ({ code: 0, data: {} }),
	};
	const linkApi = noteLinkApiBuild(api, 'v1', 'n1');
	assert.equal((await linkApi.list()).data.linkList.length, 1);
	// read is always given; edit where chosen; nothing else
	assert.deepEqual((await linkApi.create({ expire: 'none', note: 'x', permissionList: ['edit', 'other'] })).data, { linkId: 'l2', key: 's1.u' });
	assert.deepEqual(askList[1], ['create', 'v1', 'n1', { expire: 'none', note: 'x', permissionList: ['read', 'edit'] }]);
	await linkApi.set({ linkId: 'l2', note: 'y' });
	assert.deepEqual(askList[2], ['set', 'v1', 'n1', { linkId: 'l2', expire: undefined, note: 'y', permissionList: undefined }]);
	assert.equal((await linkApi.revoke({ linkId: 'l2' })).data.state, 'revoked');
	assert.deepEqual((await linkApi.remove({ linkId: 'l2' })).data, { linkId: 'l2' });
});
