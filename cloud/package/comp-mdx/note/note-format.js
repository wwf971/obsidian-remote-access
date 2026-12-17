// What the page of web-note says and computes of the things of a vault, without asking anybody:
// the names of kinds and relationships, the words of a refusal and of an event, the JSON of a
// metadata object or of an edge as it is shown and typed, default names, times. Pure: tested by
// note-format.test.js. The model: @obsidian-remote/cloud/doc/web-note.md.

export const PACKAGE_NAME = 'web-note';
export const TEMPLATE_NAME = 'web-note';
export const PORTAL_NOTE = 'note';
export const PORTAL_SHARED = 'shared';

export const KIND_VAULT = 'vault';
export const KIND_TOPIC = 'topic';
export const KIND_NOTE = 'note';
export const KIND_ASSET = 'asset';
export const KIND_REL = 'rel';

export const REL_CONTAIN = 'CONTAIN';
export const REL_COLLECT = 'COLLECT';
export const REL_REFER = 'REFER';
export const REL_BUILTIN_LIST = Object.freeze([REL_CONTAIN, REL_COLLECT, REL_REFER]);

export const ROLE_DEFAULT = 'default';
export const ROLE_TRASH = 'trash';
export const ROLE_ASSET_TRASH = 'assetTrash';

export const STATE_LIVE = 'live';
export const STATE_TRASHED = 'trashed';

export const ORDER_RANK = 'rank';
export const ORDER_TIME = 'time';

export const LINK_PERMISSION_READ = 'read';
export const LINK_PERMISSION_EDIT = 'edit';

// the keys of the JSON on an edge the system reads (where a thing stands in what holds it), and
// those it writes on an edge into the trash: shown apart from what the person wrote
export const EDGE_DATA_SYSTEM_KEY_LIST = Object.freeze(['rank', 'timeMs', 'count', 'fromId', 'fromName', 'dataBefore', 'bindBefore']);

const KIND_WORD = { [KIND_VAULT]: 'vault', [KIND_TOPIC]: 'topic', [KIND_NOTE]: 'note', [KIND_ASSET]: 'file', [KIND_REL]: 'relationship' };
export const kindWordOf = (kind) => KIND_WORD[kind] ?? 'thing';

const NAME_DEFAULT = { [KIND_VAULT]: 'Vault', [KIND_TOPIC]: 'Topic', [KIND_NOTE]: 'Note', [KIND_REL]: 'Relationship' };

// the name a new thing takes when none is typed: "Note", "Note 2", … (never one of nameList)
export function nameDefaultGet(kind, nameList = []) {
	const base = NAME_DEFAULT[kind] ?? 'Thing';
	const taken = new Set(nameList.map((one) => String(one ?? '').trim().toLowerCase()));
	if (!taken.has(base.toLowerCase())) return base;
	for (let count = 2; ; count++) {
		const name = `${base} ${count}`;
		if (!taken.has(name.toLowerCase())) return name;
	}
}

// ------------------------------------------------------------------------ refusals

const REASON_TEXT = {
	versionChanged: 'It was changed elsewhere since you read it.',
	busy: 'Too many changes of this vault at once. Try again in a moment.',
	exists: 'It is there already.',
	vaultRemoving: 'This vault is being removed.',
	notUploaded: 'The file has not arrived yet.',
	removeUnfinished: 'Part of it is done. Ask again to go on.',
	indexOff: 'The index of this vault is switched off.',
	kind: 'This relationship does not join these kinds of things.',
	loop: 'A topic cannot be put into itself, or into a topic it holds.',
	builtin: 'This is one of the things every vault has: it is not changed.',
	notLive: 'It is in the trash.',
	notTrashed: 'It is not in the trash.',
	topicNotEmpty: 'This topic still holds things.',
	relReserved: 'This relationship is written by the system, not by hand.',
	relUsed: 'This relationship is still used by an edge.',
	linkReadOnly: 'This link reads only.',
	linkApiNotAllowed: 'A link cannot do this.',
	linkUnknown: 'This link is not known. Ask whoever gave it to you for the whole address.',
	linkExpired: 'This link has ended.',
	linkRevoked: 'This link was withdrawn by its owner.',
	linkUnavailable: 'The note of this link is in the trash.',
	noKey: 'This address holds no key of a link.',
	sizeDiffers: 'The file that arrived is not as large as was said.',
	hashDiffers: 'The file that arrived is not the one that was said.',
};
const REASON_FINAL_SET = new Set(['linkUnknown', 'linkExpired', 'linkRevoked', 'linkUnavailable', 'noKey']);

const CODE_TEXT = {
	[-1]: 'Something asked was wrong.',
	[-2]: 'It was changed meanwhile.',
	[-3]: 'It is not there.',
	[-4]: 'It is not ready yet.',
	[-6]: 'It took too long.',
	[-7]: 'Sign in first.',
	[-8]: 'This is not allowed.',
	[-9]: 'The service was not reached.',
	[-10]: 'A limit was reached.',
};

// what a refused answer says, in words: { text, reason, code, isFinal }
export function refusalOf(result) {
	const code = Number(result?.code ?? -1);
	const reason = String(result?.data?.reason ?? '');
	const message = String(result?.message ?? '');
	let text = REASON_TEXT[reason] ?? '';
	if (!text && code === -10 && result?.data?.limit) text = `A limit was reached: ${result.data.limit}.`;
	if (!text) text = message || CODE_TEXT[code] || 'It did not work.';
	return { text, reason, code, isFinal: REASON_FINAL_SET.has(reason) };
}

// ------------------------------------------------------------------- relationships

// the words of a relationship read from one of its ends: from its source ("contains"), or from its
// target ("is in")
export function relNameOf(rel, isInverse = false) {
	if (!rel) return isInverse ? 'is named by' : 'names';
	if (!isInverse) return rel.name || rel.nodeId;
	return rel.content?.nameInverse || `${rel.name || rel.nodeId} (the other way)`;
}

// which kinds a relationship joins: can it be stated from srcKind to dstKind
export function relJoins(rel, srcKind, dstKind) {
	const srcList = rel?.content?.srcKindList ?? [];
	const dstList = rel?.content?.dstKindList ?? [];
	return srcList.includes(srcKind) && dstList.includes(dstKind);
}

// what an end of an edge is bound to, in words: 0 follows the newest version
export const bindTextOf = (bind) => (Number(bind) > 0 ? `version ${Number(bind)}` : 'the newest version');
export const bindShortOf = (bind) => (Number(bind) > 0 ? `v${Number(bind)}` : 'HEAD');

// how a topic orders what it holds
export function orderOf(node) {
	const order = node?.content?.order ?? {};
	return { by: order.by === ORDER_TIME ? ORDER_TIME : ORDER_RANK, isDescending: order.isDescending === true };
}

// ---------------------------------------------------------------------------- JSON

// a JSON object as it is typed: two spaces, keys in the order they have
export function jsonTextOf(value) {
	if (value === undefined || value === null) return '{}';
	try {
		return JSON.stringify(value, null, 2);
	} catch {
		return '{}';
	}
}

// what a typed text is, as a JSON OBJECT: { value } | { message }
export function jsonObjectRead(text) {
	const source = String(text ?? '').trim();
	if (source === '') return { value: {} };
	let value;
	try {
		value = JSON.parse(source);
	} catch (error) {
		return { message: `This is not JSON: ${String(error?.message ?? error)}` };
	}
	if (value === null || typeof value !== 'object' || Array.isArray(value)) return { message: 'Write an object: { "key": value }.' };
	return { value };
}

// a value of a JSON object in one line, as a row shows it
export function valueTextOf(value) {
	if (value === null || value === undefined) return '';
	if (typeof value === 'string') return value;
	if (typeof value === 'number' || typeof value === 'boolean') return String(value);
	if (Array.isArray(value) && value.every((one) => one === null || ['string', 'number', 'boolean'].includes(typeof one))) return value.map((one) => String(one)).join(', ');
	return JSON.stringify(value);
}

// the rows of a metadata object: [{ key, text }]
export const metaRowListOf = (meta) => Object.entries(meta && typeof meta === 'object' ? meta : {}).map(([key, value]) => ({ key, text: valueTextOf(value) }));

// the JSON on an edge, in two parts: what the person wrote (own), and what the system reads or
// wrote (system: rank, timeMs, …)
export function edgeDataSplit(data) {
	const own = {};
	const system = {};
	for (const [key, value] of Object.entries(data && typeof data === 'object' ? data : {})) {
		if (EDGE_DATA_SYSTEM_KEY_LIST.includes(key)) system[key] = value;
		else own[key] = value;
	}
	return { own, system };
}

// the patch edgeSet takes to make the person's part of the JSON of an edge what was typed: every
// key typed is set, a key that was there and is no longer typed is removed (null). the system's
// keys are never touched
export function edgeDataPatchOf(dataNow, ownTyped) {
	const { own } = edgeDataSplit(dataNow);
	const patch = {};
	for (const key of Object.keys(own)) if (!(key in ownTyped)) patch[key] = null;
	for (const [key, value] of Object.entries(ownTyped)) {
		if (EDGE_DATA_SYSTEM_KEY_LIST.includes(key)) continue;
		if (JSON.stringify(own[key]) !== JSON.stringify(value)) patch[key] = value;
	}
	return patch;
}

// --------------------------------------------------------------------------- sizes

export function sizeTextOf(size) {
	const value = Number(size);
	if (!Number.isFinite(value) || value < 0) return '';
	if (value < 1024) return `${value} B`;
	if (value < 1024 * 1024) return `${(value / 1024).toFixed(value < 10240 ? 1 : 0)} KB`;
	if (value < 1024 * 1024 * 1024) return `${(value / 1024 / 1024).toFixed(1)} MB`;
	return `${(value / 1024 / 1024 / 1024).toFixed(2)} GB`;
}

export const mimeIsImage = (mime) => /^image\//.test(String(mime ?? ''));

// --------------------------------------------------------------------------- times

const pad = (value, width = 2) => String(value).padStart(width, '0');

// a moment as a field of type datetime-local holds it (this machine's zone), and back
export function timeFieldOf(timeMs) {
	const date = new Date(Number(timeMs));
	if (Number.isNaN(date.getTime())) return '';
	return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

export function timeFieldRead(text) {
	const date = new Date(String(text ?? ''));
	return Number.isNaN(date.getTime()) ? null : date.getTime();
}

// when a thing put into the trash at timeMs leaves for good
export const trashEndMsOf = (timeMs, retainDay) => Number(timeMs) + Math.max(0, Number(retainDay) || 0) * 86400000;

// how long until a moment, in words: "in 12 days", "in 3 hours", "any moment now"
export function untilTextOf(timeMs, timeNowMs) {
	const left = Number(timeMs) - Number(timeNowMs);
	if (!(left > 0)) return 'any moment now';
	const day = Math.floor(left / 86400000);
	if (day >= 1) return `in ${day} day${day === 1 ? '' : 's'}`;
	const hour = Math.floor(left / 3600000);
	if (hour >= 1) return `in ${hour} hour${hour === 1 ? '' : 's'}`;
	return 'in less than an hour';
}

// -------------------------------------------------------------------------- events

const named = (one) => (one ? `${kindWordOf(one.kind)} ${one.name ? `“${one.name}”` : one.id}` : 'something');
const versioned = (one) => (one ? `${named(one)}${one.version ? ` (v${one.version})` : ''}` : 'something');
const CHANGE_WORD = { name: 'its name', meta: 'its metadata', content: 'what it holds' };

// one event of a vault, in one sentence
export function eventSaysOf(event) {
	const reason = event?.reason ? ` (${EVENT_REASON_WORD[event.reason] ?? event.reason})` : '';
	switch (event?.type) {
		case 'vaultCreate': return `The vault was made${reason}.`;
		case 'nodeCreate': return `The ${named(event.node)} was made in the ${named(event.container)}${reason}.`;
		case 'nodeVersion': {
			const changeList = (event.changeList ?? []).map((one) => CHANGE_WORD[one] ?? one);
			return `The ${named(event.node)} got version ${event.node?.version ?? '?'}${changeList.length ? `: ${changeList.join(', ')} changed` : ''}${reason}.`;
		}
		case 'nodeEdit': {
			const changeList = (event.changeList ?? []).map((one) => CHANGE_WORD[one] ?? one);
			return `The ${named(event.node)} was saved again in its version ${event.node?.version ?? '?'}${changeList.length ? `: ${changeList.join(', ')} changed` : ''}${reason}.`;
		}
		case 'edgePut': return `The ${versioned(event.src)} now ${event.rel?.name ?? 'names'} the ${versioned(event.dst)}${reason}.`;
		case 'edgeSet': return `What the ${named(event.src)} says of the ${named(event.dst)} (${event.rel?.name ?? ''}) changed${reason}.`;
		case 'edgeEnd': return `The ${named(event.src)} no longer ${event.rel?.name ?? 'names'} the ${named(event.dst)}${reason}.`;
		case 'edgeMove': return `The ${versioned(event.dst)} went from the ${named(event.from)} to the ${named(event.to)}${reason}.`;
		case 'nodePurge': return `The ${kindWordOf(event.node?.kind)} “${event.name ?? event.node?.name ?? ''}” was removed for good${reason}.`;
		default: return `${event?.type ?? 'Something'} happened${reason}.`;
	}
}

const EVENT_REASON_WORD = {
	trash: 'put into the trash', restore: 'taken out of the trash', collect: 'kept by another note', moveUp: 'its topic was removed',
	text: 'from the text of the note', purge: 'its target was removed for good', sweep: 'the retention of the trash ended',
};

// who made a change, in a few words
export function actorTextOf(actor) {
	if (!actor) return '';
	if (actor.system) return 'the daily job';
	if (actor.linkId) return 'a public link';
	return actor.userName || 'the account';
}

// --------------------------------------------------------------------- the package

// the preference of the package (@react-doc/main/doc_page_impl_config.md#package-level-config):
//
//   config:
//     packageConfig:
//       web-note:
//         SharedUrl: https://shared.example/
export const webNoteConfigPackage = Object.freeze({
	name: PACKAGE_NAME,
	label: 'web-note',
	description: 'Where whoever holds a public link of a note is sent.',
	configDefineList: Object.freeze([
		{
			key: 'SharedUrl', type: 'string', valueDefault: '',
			description: 'The address of the page a public link of a note opens (the portal Shared of a page of this package): a link is this address with ?link={key}. Empty: the portal Shared of this page itself, so one page works alone; a page whose portal Notes stands behind a sign-in names the address of a second placement of it that shows the portal Shared to anybody.',
		},
	]),
});

export function webNoteConfigRead(packageConfig) {
	return { SharedUrl: typeof packageConfig?.SharedUrl === 'string' ? packageConfig.SharedUrl.trim() : '' };
}
