// web-note as the page asks it: one function per thing it does. THIS IS THE ONE PLACE the names of
// the apis of the service template "web-note" are written in the package
// (@obsidian-remote/cloud/doc/web-note-data.md#the-apis-of-the-template-web-note; the provider
// declares them: backend_aws/backend/note_service.py).
//
// Two ways to ask, one shape (a transport: { kind, call(api, params) -> { code, message, data } }):
//
//   the account   transportAccountBuild({ serviceStore, templateName })
//                 the one instance of the account signed in, through the service layer of the
//                 page (the backend service subsystem its .doc-page/service.yaml names). the
//                 instance is made the first time it is asked for (a space is one per account)
//   a link        transportLinkBuild({ publicCall, key })
//                 whoever holds a public link of a note, without an account: the public api
//                 linkCall { token, api, params }, which answers for the note of the link what a
//                 link may ask (web-note-data.md#what-a-link-may-ask)
//
// Pure: it is handed what asks, so it is tested with a made-up one (web-note-api.test.js).

import { LINK_PERMISSION_EDIT, LINK_PERMISSION_READ, TEMPLATE_NAME } from './note-format.js';
import { linkKeyRead } from './note-nav.js';

export const TRANSPORT_ACCOUNT = 'account';
export const TRANSPORT_LINK = 'link';

export const API = Object.freeze({
	spaceGet: 'spaceGet',
	vaultCreate: 'vaultCreate', vaultGet: 'vaultGet', vaultSet: 'vaultSet', vaultRemove: 'vaultRemove',
	nodeGet: 'nodeGet', nodeListGet: 'nodeListGet', childList: 'childList', edgeList: 'edgeList', pathGet: 'pathGet', treeGet: 'treeGet', graphGet: 'graphGet',
	nodeSearch: 'nodeSearch', recentList: 'recentList', versionList: 'versionList', eventList: 'eventList', asOfGet: 'asOfGet',
	topicCreate: 'topicCreate', noteCreate: 'noteCreate', noteSave: 'noteSave', nodeSet: 'nodeSet', nodeMove: 'nodeMove', nodeRemove: 'nodeRemove',
	nodeRestore: 'nodeRestore', nodePurge: 'nodePurge', trashList: 'trashList',
	relCreate: 'relCreate', edgePut: 'edgePut', edgeSet: 'edgeSet', edgeEnd: 'edgeEnd',
	assetCreate: 'assetCreate', assetCommit: 'assetCommit', assetUrlGet: 'assetUrlGet', assetCollect: 'assetCollect',
	registryList: 'registryList', registryPackageList: 'registryPackageList', vaultCompGet: 'vaultCompGet',
	indexSync: 'indexSync',
	linkList: 'linkList', linkCreate: 'linkCreate', linkSet: 'linkSet', linkRevoke: 'linkRevoke', linkRemove: 'linkRemove',
	linkCall: 'linkCall',
});

// how many assets one assetUrlGet names (the service takes a list: a page asks in parts of this)
export const ASSET_URL_COUNT_MAX = 50;
// how many nodes one nodeListGet names at most
export const NODE_LIST_COUNT_MAX = 100;

const CODE_NOT_FOUND = -3;
const JOB_POLL_MS = 1000;
const JOB_WAIT_MS = 10 * 60 * 1000;

const fail = (code, message, data = null) => ({ code, message, data });

function answerRead(result) {
	if (!result || typeof result.code !== 'number') return fail(-1, 'the service answered nothing that reads');
	return { code: result.code, message: String(result.message ?? ''), data: result.data ?? null };
}

// the account signed in. serviceStore: the service layer of the page (DocServiceStore):
// instanceOfTemplateEnsure, apiCall, jobGet
export function transportAccountBuild({ serviceStore, templateName = TEMPLATE_NAME, sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms)) }) {
	let instancePromise = null;
	const instanceEnsure = () => {
		if (!instancePromise) {
			instancePromise = Promise.resolve(serviceStore.instanceOfTemplateEnsure(templateName)).then((result) => {
				const answer = answerRead(result);
				// an answer that is none is asked again next time (signed out now, signed in later)
				if (answer.code !== 0) instancePromise = null;
				return answer;
			}, (error) => {
				instancePromise = null;
				return fail(-9, String(error?.message ?? error));
			});
		}
		return instancePromise;
	};
	const call = async (api, params) => {
		const instance = await instanceEnsure();
		if (instance.code !== 0) return instance;
		let result;
		try {
			result = answerRead(await serviceStore.apiCall({ templateName }, api, params ?? {}));
		} catch (error) {
			return fail(-9, String(error?.message ?? error));
		}
		// the instance went (removed elsewhere): the next call makes it again
		if (result.code === CODE_NOT_FOUND && result.data?.reason === 'instanceMissing') instancePromise = null;
		return result;
	};
	// an api answered with a job (vaultRemove): read until it is done -> its own answer
	const callJob = async (api, params) => {
		const called = await call(api, params);
		const job = called.data?.job ?? called.data;
		if (called.code !== 0 || !job || typeof job.jobId !== 'string') return called;
		const end = Date.now() + JOB_WAIT_MS;
		for (;;) {
			const read = answerRead(await serviceStore.jobGet(String(job.serviceId ?? ''), job.jobId));
			if (read.code !== 0) return read;
			const now = read.data?.job ?? read.data;
			if (now?.status === 'done' || now?.status === 'failed' || now?.status === 'error') return answerRead(now.result ?? fail(-1, 'the job ended without a result'));
			if (Date.now() > end) return fail(-6, 'the job did not end in time; it may still be running');
			await sleep(JOB_POLL_MS);
		}
	};
	return {
		kind: TRANSPORT_ACCOUNT, call, callJob,
		// { serviceId } of the space of the account: what the key of a public link starts with
		instanceGet: async () => {
			const instance = await instanceEnsure();
			if (instance.code !== 0) return instance;
			const found = instance.data?.instance ?? instance.data ?? {};
			return { code: 0, message: '', data: { serviceId: String(found.serviceId ?? '') } };
		},
		forget: () => { instancePromise = null; },
	};
}

// whoever holds a public link. publicCall(serviceId, api, params): an api answered to anybody
export function transportLinkBuild({ publicCall, key }) {
	const read = linkKeyRead(key);
	const call = async (api, params) => {
		if (!read) return fail(-8, 'the address holds no key of a link', { reason: 'noKey' });
		try {
			return answerRead(await publicCall(read.serviceId, API.linkCall, { token: read.token, api, params: params ?? {} }));
		} catch (error) {
			return fail(-9, String(error?.message ?? error));
		}
	};
	return { kind: TRANSPORT_LINK, call, callJob: call, instanceGet: async () => (read ? { code: 0, message: '', data: { serviceId: read.serviceId } } : fail(-8, 'no key', { reason: 'noKey' })), forget: () => {} };
}

// what is given, without the keys that say nothing (undefined): the service reads a key that is
// there as said
const given = (object) => Object.fromEntries(Object.entries(object).filter(([, value]) => value !== undefined));

// every api as a function, over a transport
export function webNoteApiBuild(transport) {
	const call = (api, params) => transport.call(api, params ?? {});
	return {
		transport,
		isLink: transport.kind === TRANSPORT_LINK,
		instanceGet: () => transport.instanceGet(),

		// ------------------------------------------------------------------ the space
		spaceGet: () => call(API.spaceGet),

		// --------------------------------------------------------------------- vaults
		vaultCreate: ({ name, says }) => call(API.vaultCreate, given({ name, says })),
		vaultGet: (vaultId) => call(API.vaultGet, { vaultId }),
		vaultSet: (vaultId, { versionBase, name, says, setting }) => call(API.vaultSet, given({ vaultId, versionBase, name, says, setting })),
		vaultRemove: (vaultId) => transport.callJob(API.vaultRemove, { vaultId }),

		// -------------------------------------------------------------------- reading
		nodeGet: (vaultId, nodeId, { version, isTextIncluded } = {}) => call(API.nodeGet, given({ vaultId, nodeId, version, isTextIncluded })),
		nodeListGet: (vaultId, nodeIdList) => call(API.nodeListGet, { vaultId, nodeIdList }),
		childList: (vaultId, nodeId, { relId, order, cursor, limit } = {}) => call(API.childList, given({ vaultId, nodeId, relId, order, cursor, limit })),
		edgeList: (vaultId, nodeId, direction) => call(API.edgeList, given({ vaultId, nodeId, direction })),
		pathGet: (vaultId, nodeId) => call(API.pathGet, { vaultId, nodeId }),
		treeGet: (vaultId, { nodeId, depth } = {}) => call(API.treeGet, given({ vaultId, nodeId, depth })),
		graphGet: (vaultId, { centerId, depth, relIdList, kindList, limit } = {}) => call(API.graphGet, given({ vaultId, centerId, depth, relIdList, kindList, limit })),
		nodeSearch: (vaultId, query, { kindList, limit } = {}) => call(API.nodeSearch, given({ vaultId, query, kindList, limit })),
		recentList: (vaultId, { kind, limit } = {}) => call(API.recentList, given({ vaultId, kind, limit })),
		versionList: (vaultId, nodeId, { cursor, limit } = {}) => call(API.versionList, given({ vaultId, nodeId, cursor, limit })),
		eventList: (vaultId, { nodeId, seqAfter, cursor, limit } = {}) => call(API.eventList, given({ vaultId, nodeId, seqAfter, cursor, limit })),
		asOfGet: (vaultId, nodeId, seq) => call(API.asOfGet, { vaultId, nodeId, seq }),

		// ------------------------------------------------------------- changing nodes
		topicCreate: (vaultId, { containerId, name, says, order, meta, data }) => call(API.topicCreate, given({ vaultId, containerId, name, says, order, meta, data })),
		noteCreate: (vaultId, { topicId, name, text, meta, data }) => call(API.noteCreate, given({ vaultId, topicId, name, text, meta, data })),
		// saved in place by default (the version it is at); isNewVersion: the next version. editBase: the seqEdit of the
		// note the change was made on, so a save made since refuses it (web-note-data.md#the-apis-of-the-template-web-note)
		noteSave: (vaultId, noteId, { versionBase, editBase, isNewVersion, text, name, meta, assetTrashList }) => call(API.noteSave, given({
			vaultId, noteId, versionBase, editBase, isNewVersion: isNewVersion ? true : undefined, text, name, meta, assetTrashList,
		})),
		nodeSet: (vaultId, nodeId, { versionBase, name, meta, content }) => call(API.nodeSet, given({ vaultId, nodeId, versionBase, name, meta, content })),
		nodeMove: (vaultId, nodeId, containerId, data) => call(API.nodeMove, given({ vaultId, nodeId, containerId, data })),
		nodeRemove: (vaultId, nodeId, { isChildMovedUp } = {}) => call(API.nodeRemove, given({ vaultId, nodeId, isChildMovedUp: isChildMovedUp ? true : undefined })),
		nodeRestore: (vaultId, nodeId, containerId) => call(API.nodeRestore, given({ vaultId, nodeId, containerId })),
		nodePurge: (vaultId, nodeId) => call(API.nodePurge, { vaultId, nodeId }),
		trashList: (vaultId, { cursor, limit } = {}) => call(API.trashList, given({ vaultId, cursor, limit })),

		// ---------------------------------------------------- relationships and edges
		relCreate: (vaultId, { name, nameInverse, says, srcKindList, dstKindList, color }) => call(API.relCreate, given({ vaultId, name, nameInverse, says, srcKindList, dstKindList, color })),
		edgePut: (vaultId, { srcId, relId, dstId, data, bind }) => call(API.edgePut, given({ vaultId, srcId, relId, dstId, data, bind })),
		edgeSet: (vaultId, { srcId, relId, dstId, data, bind }) => call(API.edgeSet, given({ vaultId, srcId, relId, dstId, data, bind })),
		edgeEnd: (vaultId, { srcId, relId, dstId }) => call(API.edgeEnd, { vaultId, srcId, relId, dstId }),

		// --------------------------------------------------------------------- assets
		assetCreate: (vaultId, noteId, { name, mime, size }) => call(API.assetCreate, { vaultId, noteId, name, mime, size }),
		assetCommit: (vaultId, assetId, { hash, width, height } = {}) => call(API.assetCommit, given({ vaultId, assetId, hash, width, height })),
		assetUrlGet: (vaultId, assetIdList) => call(API.assetUrlGet, { vaultId, assetIdList }),
		assetCollect: (vaultId, assetId, noteId) => call(API.assetCollect, { vaultId, assetId, noteId }),

		// ----------------------------------------------------------------- components
		registryList: () => call(API.registryList),
		registryPackageList: (registryId) => call(API.registryPackageList, { registryId }),
		vaultCompGet: (vaultId) => call(API.vaultCompGet, { vaultId }),

		// ------------------------------------------------------------------ the index
		indexSync: (vaultId, cursor) => call(API.indexSync, given({ vaultId, cursor: cursor || undefined })),

		// --------------------------------------------------- public links of a note
		linkList: (vaultId, noteId) => call(API.linkList, { vaultId, noteId }),
		linkCreate: (vaultId, noteId, { expire, note, permissionList }) => call(API.linkCreate, given({ vaultId, noteId, expire, note, permissionList })),
		linkSet: (vaultId, noteId, { linkId, expire, note, permissionList }) => call(API.linkSet, given({ vaultId, noteId, linkId, expire, note, permissionList })),
		linkRevoke: (vaultId, noteId, linkId) => call(API.linkRevoke, { vaultId, noteId, linkId }),
		linkRemove: (vaultId, noteId, linkId) => call(API.linkRemove, { vaultId, noteId, linkId }),
	};
}

// a link of a note gives reading, always; edit where it is chosen
const permissionListOf = (permissionList) => [...new Set([LINK_PERMISSION_READ, ...(permissionList ?? []).filter((one) => one === LINK_PERMISSION_EDIT)])];

// the links of ONE note, as react-doc's package public-link asks for them (its link api: list,
// create, set, revoke, remove, each answered { code, message, data }). The service answers a link
// with its key ({serviceId}.{token}): what the address of the link carries.
export function noteLinkApiBuild(api, vaultId, noteId) {
	const one = (result) => (result.code !== 0 ? result : { ...result, data: result.data?.link ?? result.data });
	return {
		list: () => api.linkList(vaultId, noteId),
		create: async ({ expire, note, permissionList }) => one(await api.linkCreate(vaultId, noteId, { expire, note, permissionList: permissionListOf(permissionList) })),
		set: async ({ linkId, expire, note, permissionList }) => one(await api.linkSet(vaultId, noteId, { linkId, expire, note, permissionList: permissionList ? permissionListOf(permissionList) : undefined })),
		revoke: async ({ linkId }) => one(await api.linkRevoke(vaultId, noteId, linkId)),
		remove: async ({ linkId }) => {
			const result = await api.linkRemove(vaultId, noteId, linkId);
			return result.code === 0 ? { ...result, data: { linkId } } : result;
		},
	};
}
