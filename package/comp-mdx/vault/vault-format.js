// What the portals of the package share that is no state: its names, the group of its config, and
// the words a file, a scan and a refusal are said in. Pure: tested by vault-format.test.js.

export const PACKAGE_NAME = 'obsidian-remote';
// the name of the service template the page relies on (.doc-page/service.yaml: requireList)
export const TEMPLATE_NAME = 'obsidian-remote';
// the names of the portals of the type (../../type.yaml)
export const PORTAL_VAULT = 'vault';
export const PORTAL_MANAGE = 'manage';
export const PORTAL_SHARED = 'shared';

export const KIND_DIR = 'dir';
export const KIND_NOTE = 'note';
export const KIND_FILE = 'file';

export const SEARCH_PATH = 'path';
export const SEARCH_CONTENT = 'content';

// The config of the package (../../doc/README.md#config): one group of the package-level config of
// the page (@react-doc/main/doc_page_impl_config.md#package-level-config), carried by the portals
// (expose.meta.configPackage).
//
//   config:
//     packageConfig:
//       obsidian-remote:
//         SharedUrl: https://shared.example/
export const obsidianRemoteConfigPackage = Object.freeze({
	name: PACKAGE_NAME,
	label: 'obsidian-remote',
	description: 'Where whoever holds a public link of a vault is sent.',
	configDefineList: Object.freeze([
		{
			key: 'SharedUrl', type: 'string', valueDefault: '',
			description: 'The address of the page a public link of a vault opens (the portal Shared of a page of this package): a link is this address with ?link={key}. Empty: the portal Shared of this page itself, so one page works alone; a page whose portal Vault stands behind a sign-in names the address of a second placement of it that shows the portal Shared to anybody.',
		},
	]),
});

export function preferenceGet(packageConfig) {
	return { SharedUrl: typeof packageConfig?.SharedUrl === 'string' ? packageConfig.SharedUrl.trim() : '' };
}

const IMAGE_EXT_LIST = ['.png', '.jpg', '.jpeg', '.gif', '.webp', '.svg', '.bmp', '.avif', '.ico'];
const AUDIO_EXT_LIST = ['.mp3', '.wav', '.ogg', '.m4a', '.flac', '.aac', '.3gp'];
const VIDEO_EXT_LIST = ['.mp4', '.webm', '.ogv', '.mov', '.mkv'];

// how the bytes of a file are shown: image | pdf | audio | video | other
export function fileShowKindOf(file) {
	const ext = String(file?.ext ?? '').toLowerCase();
	if (IMAGE_EXT_LIST.includes(ext)) return 'image';
	if (ext === '.pdf') return 'pdf';
	if (AUDIO_EXT_LIST.includes(ext)) return 'audio';
	if (VIDEO_EXT_LIST.includes(ext)) return 'video';
	return 'other';
}

// what a file is called where it is read: a note without its suffix, anything else as it is named
export function fileTitleOf(file) {
	const name = String(file?.name ?? '');
	if (file?.kind !== KIND_NOTE) return name;
	const ext = String(file?.ext ?? '');
	return ext && name.toLowerCase().endsWith(ext.toLowerCase()) ? name.slice(0, name.length - ext.length) : name;
}

// the path of a file as it is read: that of a note without its suffix
export function filePathShownOf(file) {
	const path = String(file?.path ?? '');
	if (file?.kind !== KIND_NOTE) return path;
	const ext = String(file?.ext ?? '');
	return ext && path.toLowerCase().endsWith(ext.toLowerCase()) ? path.slice(0, path.length - ext.length) : path;
}

export function pathParentOf(path) {
	const text = String(path ?? '');
	const index = text.lastIndexOf('/');
	return index < 0 ? '' : text.slice(0, index);
}

// marks of a search clipped to the part of a text that is shown: [[from, to]] within [0, length)
export function markListClip(markList, length, offset = 0) {
	const out = [];
	for (const mark of markList ?? []) {
		const from = Math.max(0, Number(mark?.[0]) - offset);
		const to = Math.min(length, Number(mark?.[1]) - offset);
		if (Number.isFinite(from) && Number.isFinite(to) && to > from) out.push([from, to]);
	}
	return out;
}

const FIGURE_UNIT_LIST = ['B', 'KB', 'MB', 'GB', 'TB'];

export function sizeTextOf(sizeInput) {
	let size = Number(sizeInput) || 0;
	let unit = 0;
	while (size >= 1024 && unit < FIGURE_UNIT_LIST.length - 1) {
		size /= 1024;
		unit += 1;
	}
	return `${unit === 0 || size >= 100 ? Math.round(size) : size.toFixed(1)} ${FIGURE_UNIT_LIST[unit]}`;
}

export const countTextOf = (count) => (Number(count) || 0).toLocaleString('en-US');

// how long ago a moment was, in a few words ("5 min ago"): a span, so it needs no zone
export function agoTextOf(timeMs, nowMs = Date.now()) {
	const time = Number(timeMs) || 0;
	if (!time) return 'never';
	const sec = Math.max(0, Math.round((nowMs - time) / 1000));
	if (sec < 10) return 'just now';
	if (sec < 60) return `${sec} s ago`;
	if (sec < 3600) return `${Math.round(sec / 60)} min ago`;
	if (sec < 86400) return `${Math.round(sec / 3600)} h ago`;
	return `${Math.round(sec / 86400)} d ago`;
}

// the stages of a scan, in the order they run, each in the words a person reads
export const SCAN_STAGE_LIST = [
	{ state: 'walk', label: 'Looking at the files' },
	{ state: 'parse', label: 'Reading the notes' },
	{ state: 'push', label: 'Writing what changed' },
	{ state: 'index', label: 'Updating the search index' },
];
const SCAN_RUNNING_SET = new Set(SCAN_STAGE_LIST.map((one) => one.state));

export const scanIsRunning = (scan) => SCAN_RUNNING_SET.has(String(scan?.state ?? ''));

// a scan as it is said: { isRunning, isFailed, label, detail, fraction (0..1, null when not known) }
export function scanSaysOf(scan, nowMs = Date.now()) {
	const state = String(scan?.state ?? '');
	if (!state) return { isRunning: false, isFailed: false, label: 'Never scanned', detail: '', fraction: null };
	if (state === 'failed') return { isRunning: false, isFailed: true, label: 'The last scan failed', detail: String(scan?.message ?? ''), fraction: null };
	if (!SCAN_RUNNING_SET.has(state)) {
		const end = Number(scan?.timeEndMs) || 0;
		return { isRunning: false, isFailed: false, label: end ? `Scanned ${agoTextOf(end, nowMs)}` : 'Not scanned yet', detail: '', fraction: null };
	}
	const index = SCAN_STAGE_LIST.findIndex((one) => one.state === state);
	const stage = SCAN_STAGE_LIST[index];
	const seen = Number(scan?.fileSeen) || 0;
	const parsed = Number(scan?.noteParsed) || 0;
	const pushed = Number(scan?.rowPushed) || 0;
	const total = Number(scan?.rowTotal) || 0;
	let detail = '';
	let part = null;
	if (state === 'walk') detail = `${countTextOf(seen)} seen`;
	else if (state === 'parse') detail = `${countTextOf(parsed)} notes read`;
	else if (state === 'push') {
		detail = total ? `${countTextOf(pushed)} of ${countTextOf(total)}` : `${countTextOf(pushed)} written`;
		part = total ? Math.min(1, pushed / total) : null;
	}
	// each stage a quarter of the bar; inside the one that counts against a total, its part
	const fraction = (index + (part ?? 0.5)) / SCAN_STAGE_LIST.length;
	return { isRunning: true, isFailed: false, label: `${stage.label} (${index + 1} of ${SCAN_STAGE_LIST.length})`, detail, fraction };
}

// how a vault is reached, in a line
export function accessTextOf(access, mountPathOf) {
	if (!access || typeof access !== 'object') return '';
	if (access.kind === 'smb') return `${access.location || 'a network place'} › ${access.path || '/'} (smb requests)`;
	if (access.mountName) return `${access.mountName} › ${access.path || '/'} (mounted share)`;
	return `${mountPathOf?.(access) ?? access.path ?? ''} (a folder of the machine)`;
}

const REFUSAL_TEXT_BY_REASON = {
	linkUnknown: 'This link opens nothing: it is not known. Ask whoever gave it to you for a new one.',
	linkExpired: 'This link has ended: its time has passed. Ask whoever gave it to you for a new one.',
	linkRevoked: 'This link was revoked by whoever issued it.',
	permissionMissing: 'This link does not give that.',
	agentAway: 'The local agent of this vault is away: what only it answers (search inside notes, pictures and files) waits until it is back.',
	agentTimeout: 'The local agent of this vault did not answer in time. Try again in a moment.',
	noKey: 'The address holds no key of a link.',
};
const REFUSAL_FINAL_SET = new Set(['linkUnknown', 'linkExpired', 'linkRevoked', 'noKey']);

// what an answer that is no success means: { reason, text, isFinal } (text '' for a success)
export function refusalOf(result) {
	if (!result || result.code === 0) return { reason: '', text: '', isFinal: false, code: 0 };
	const reason = String(result.data?.reason ?? '');
	const code = Number(result.code);
	let text = REFUSAL_TEXT_BY_REASON[reason] ?? '';
	if (!text && code === -7) text = 'Nobody is signed in. Sign in to read your vaults.';
	if (!text && code === -9) text = 'The service was not reached. Check the connection and try again.';
	if (!text) text = String(result.message || 'The service refused, without saying why.');
	return { reason, text, isFinal: REFUSAL_FINAL_SET.has(reason), code };
}
