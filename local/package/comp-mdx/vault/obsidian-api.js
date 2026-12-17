// obsidian-remote as the page asks it: one function per thing it does. THIS IS THE ONE PLACE the
// names of the apis of the service template "obsidian-remote" are written in the package
// (@obsidian-remote/local/doc/obsidian-remote-data.md#the-apis-of-the-template-obsidian-remote;
// the provider declares them: backend_aws/backend).
//
// Two ways to ask, one shape (a transport: { kind, call(api, params) -> { code, message, data } }):
//
//   the account   transportAccountBuild({ serviceStore, templateName })
//                 the one instance of the account signed in, through the service layer of the
//                 page (the backend service subsystem its .doc-page/service.yaml names). the
//                 instance is made the first time it is asked for (a space is one per account)
//   a link        transportLinkBuild({ publicCall, key })
//                 whoever holds a public link of a vault, without an account: the public api
//                 linkCall { token, api, params }, which answers the reading apis for the vault
//                 of the link, and the changing ones (a file moved, a note written, a note or a
//                 folder made) where the link gives edit and the vault is editable
//
// Pure: it is handed what asks, so it is tested with a made-up one (obsidian-api.test.js).

import { TEMPLATE_NAME } from './vault-format.js';
import { linkKeyRead } from './vault-nav.js';

export const TRANSPORT_ACCOUNT = 'account';
export const TRANSPORT_LINK = 'link';

export const API = Object.freeze({
	spaceGet: 'spaceGet',
	agentCreate: 'agentCreate', agentSet: 'agentSet', agentJoinTokenGet: 'agentJoinTokenGet', agentRemove: 'agentRemove', agentCall: 'agentCall',
	vaultCreate: 'vaultCreate', vaultSet: 'vaultSet', vaultBind: 'vaultBind', vaultScan: 'vaultScan', vaultRemove: 'vaultRemove', vaultGet: 'vaultGet',
	dirList: 'dirList', fileGet: 'fileGet', noteGet: 'noteGet', backlinkList: 'backlinkList', fileSearch: 'fileSearch', fileUrlGet: 'fileUrlGet', fileRefresh: 'fileRefresh',
	fileMove: 'fileMove', moveGet: 'moveGet', noteWrite: 'noteWrite', noteCreate: 'noteCreate', folderCreate: 'folderCreate',
	linkList: 'linkList', linkCreate: 'linkCreate', linkSet: 'linkSet', linkRevoke: 'linkRevoke', linkRemove: 'linkRemove',
	linkCall: 'linkCall',
});

// what a page asks an agent directly (agentCall): the ops of its management
export const AGENT_OP = Object.freeze({
	agentInfo: 'agentInfo', settingSet: 'settingSet',
	locationList: 'locationList', locationSet: 'locationSet', locationRemove: 'locationRemove',
	mountList: 'mountList', mountAdd: 'mountAdd', mountRemove: 'mountRemove',
	dirList: 'dirList', cacheClear: 'cacheClear',
});

// how many files one fileUrlGet names at most (the service refuses more): a page asks in parts of it
export const FILE_URL_COUNT_MAX = 50;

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

// every api as a function, over a transport
export function obsidianApiBuild(transport) {
	const call = (api, params) => transport.call(api, params);
	const agentCall = (agentId, op, params) => call(API.agentCall, { agentId, op, params: params ?? {} });
	return {
		transport,
		isLink: transport.kind === TRANSPORT_LINK,
		instanceGet: () => transport.instanceGet(),

		// ------------------------------------------------------------------ the space
		spaceGet: () => call(API.spaceGet),

		// --------------------------------------------------------------------- agents
		agentCreate: (name) => call(API.agentCreate, { name }),
		agentRename: (agentId, name) => call(API.agentSet, { agentId, name }),
		agentJoinTokenGet: (agentId) => call(API.agentJoinTokenGet, { agentId }),
		agentRemove: (agentId) => call(API.agentRemove, { agentId }),
		// what an agent is asked directly
		agentInfo: (agentId) => agentCall(agentId, AGENT_OP.agentInfo),
		agentSettingSet: (agentId, setting) => agentCall(agentId, AGENT_OP.settingSet, setting),
		locationList: (agentId) => agentCall(agentId, AGENT_OP.locationList),
		// { name, host, share, user, password }: the password is given, never answered
		locationSet: (agentId, location) => agentCall(agentId, AGENT_OP.locationSet, location),
		locationRemove: (agentId, name) => agentCall(agentId, AGENT_OP.locationRemove, { name }),
		mountList: (agentId) => agentCall(agentId, AGENT_OP.mountList),
		mountAdd: (agentId, { name, location, isReadOnly = true }) => agentCall(agentId, AGENT_OP.mountAdd, { name, location, isReadOnly }),
		mountRemove: (agentId, name) => agentCall(agentId, AGENT_OP.mountRemove, { name }),
		// the folders of a place of the agent, before a vault is chosen: { entryList: [{ name, isDir }], hasObsidian }
		agentDirList: (agentId, access, path = '') => agentCall(agentId, AGENT_OP.dirList, { access, path }),
		// the asset cache of an agent: its setting (a patch) and everything it holds dropped
		agentCacheSet: (agentId, cache) => agentCall(agentId, AGENT_OP.settingSet, { cache }),
		agentCacheClear: (agentId) => agentCall(agentId, AGENT_OP.cacheClear, {}),

		// --------------------------------------------------------------------- vaults
		vaultCreate: ({ name, agentId, access, setting, isScanStarted = true }) => call(API.vaultCreate, { name, agentId, access, ...(setting ? { setting } : {}), isScanStarted }),
		vaultRename: (vaultId, name) => call(API.vaultSet, { vaultId, name }),
		// setting: a patch, its keys replaced
		vaultSettingSet: (vaultId, setting) => call(API.vaultSet, { vaultId, setting }),
		vaultBind: (vaultId, agentId, access) => call(API.vaultBind, { vaultId, agentId, access }),
		vaultScan: (vaultId, isFull = false) => call(API.vaultScan, { vaultId, isFull }),
		// a job: its rows, its objects, its links
		vaultRemove: (vaultId) => transport.callJob(API.vaultRemove, { vaultId }),
		vaultGet: (vaultId) => call(API.vaultGet, { vaultId }),

		// -------------------------------------------------------------------- reading
		dirList: (vaultId, parentId = '', cursor = null, limit = 200) => call(API.dirList, { vaultId, parentId, ...(cursor ? { cursor } : {}), limit }),
		fileGet: (vaultId, { fileId, path } = {}) => call(API.fileGet, { vaultId, ...(fileId ? { fileId } : { path }) }),
		noteGet: (vaultId, { fileId, path } = {}) => call(API.noteGet, { vaultId, ...(fileId ? { fileId } : { path }) }),
		backlinkList: (vaultId, fileId, cursor = null, limit = 100) => call(API.backlinkList, { vaultId, fileId, ...(cursor ? { cursor } : {}), limit }),
		// kind (mode path): 'dir' folders alone, 'file' files alone
		fileSearch: (vaultId, query, mode = 'path', limit = 30, { kind } = {}) => call(API.fileSearch, { vaultId, query, mode, limit, ...(kind ? { kind } : {}) }),
		// isRefreshed: the agent reads the files from the share again, not from its cache (the owner's alone)
		fileUrlGet: (vaultId, fileIdList, { isRefreshed = false } = {}) => call(API.fileUrlGet, { vaultId, fileIdList, ...(isRefreshed ? { isRefreshed: true } : {}) }),
		// a file read again from the share by its agent now, by force: a note parsed again (the owner's alone)
		fileRefresh: (vaultId, fileId) => call(API.fileRefresh, { vaultId, fileId }),

		// -------------------------------------------------- changing (a vault that is editable)
		// a file moved or renamed, the links to it written anew (isLinkUpdated). isDryRun: { plan } of what
		// would be done, nothing done; else { moveId, plan } at once, and moveGet says how it goes
		fileMove: (vaultId, { fileId, pathNew, isLinkUpdated = true, isDryRun = false }) => call(API.fileMove, { vaultId, fileId, pathNew, isLinkUpdated, isDryRun }),
		moveGet: (vaultId, moveId) => call(API.moveGet, { vaultId, moveId }),
		// a note written whole by its agent -> { file, linkList, isChanged }. hashBase: the hash of the note as
		// it was read (file.hash of noteGet); another note on the disk answers -2 noteChanged with data.file
		// (the note as it is now), unless isForced. left out: written whatever the disk holds
		noteWrite: (vaultId, { fileId, text, hashBase, isForced = false }) => call(API.noteWrite, { vaultId, fileId, text, ...(hashBase ? { hashBase } : {}), ...(isForced ? { isForced: true } : {}) }),
		// a note made at a path (".md" added to a name without a suffix of a note; the folders of the path
		// made) -> { file, folderNewList }; something lying there answers -8 targetExists
		noteCreate: (vaultId, { path, text }) => call(API.noteCreate, { vaultId, path, ...(text ? { text } : {}) }),
		// a folder made, with those above it that are missing -> { file, folderNewList }
		folderCreate: (vaultId, path) => call(API.folderCreate, { vaultId, path }),

		// ----------------------------------------------- the public links of a vault
		linkList: (vaultId) => call(API.linkList, { vaultId }),
		// permissionList: ['read'] (what a link gives when it says nothing), or ['read', 'edit']
		linkCreate: (vaultId, { expire, note = '', permissionList }) => call(API.linkCreate, { vaultId, expire, note, ...(permissionList ? { permissionList } : {}) }),
		linkSet: (vaultId, { linkId, expire, note, permissionList }) => call(API.linkSet, {
			vaultId, linkId, ...(expire !== undefined ? { expire } : {}), ...(note !== undefined ? { note } : {}), ...(permissionList ? { permissionList } : {}),
		}),
		linkRevoke: (vaultId, linkId) => call(API.linkRevoke, { vaultId, linkId }),
		linkRemove: (vaultId, linkId) => call(API.linkRemove, { vaultId, linkId }),
	};
}

// the link api of the package public-link (@react-doc/package/public-link/doc/README.md#the-contract)
// over the links of one vault. a link read here carries its key ({serviceId}.{token}): what the
// address of the portal Shared holds. A link gives read, and edit where its owner chooses it;
// isEditOffered() false (the vault is read only): edit is not offered for a new choice (the
// panel shows the permissions the service describes)
export const LINK_PERMISSION_READ = 'read';
export const LINK_PERMISSION_EDIT = 'edit';

// read always; edit when it is asked
const permissionListOf = (permissionList) => [LINK_PERMISSION_READ, ...((permissionList ?? []).includes(LINK_PERMISSION_EDIT) ? [LINK_PERMISSION_EDIT] : [])];

export function vaultLinkApiBuild(api, vaultId, serviceIdGet, { isEditOffered = () => true } = {}) {
	const keyAdd = async (link) => {
		if (!link || typeof link !== 'object' || link.key) return link;
		const serviceId = await serviceIdGet();
		return serviceId && link.token ? { ...link, key: `${serviceId}.${link.token}` } : link;
	};
	const one = async (result) => {
		if (result.code !== 0) return result;
		return { ...result, data: await keyAdd(result.data?.link ?? result.data) };
	};
	return {
		list: async () => {
			const result = await api.linkList(vaultId);
			if (result.code !== 0) return result;
			const linkList = await Promise.all((result.data?.linkList ?? []).map(keyAdd));
			const describe = result.data?.describe;
			const describeShown = describe && !isEditOffered()
				? { ...describe, permissionList: (describe.permissionList ?? []).filter((one) => one.id !== LINK_PERMISSION_EDIT) }
				: describe;
			return { ...result, data: { ...result.data, linkList, ...(describeShown ? { describe: describeShown } : {}) } };
		},
		// a link of a vault gives reading, always; edit where it is chosen
		create: async ({ expire, note, permissionList }) => one(await api.linkCreate(vaultId, { expire, note, permissionList: permissionListOf(permissionList) })),
		set: async ({ linkId, expire, note, permissionList }) => one(await api.linkSet(vaultId, { linkId, expire, note, permissionList: permissionList ? permissionListOf(permissionList) : undefined })),
		revoke: async ({ linkId }) => one(await api.linkRevoke(vaultId, linkId)),
		remove: async ({ linkId }) => {
			const result = await api.linkRemove(vaultId, linkId);
			return result.code === 0 ? { ...result, data: { linkId } } : result;
		},
	};
}
