// What the portal Manage works out that is no state (../../doc/README.md#the-portal-manage): where the
// reader is, the tree of agents and their vaults, the next free name, the ways an agent reaches a
// folder, the settings of a vault as a draft, the words a state is said in. Pure: tested by
// manage-format.test.js.

import { countTextOf } from '../vault/vault-format.js';

// ------------------------------------------------------------------------- the place
//
//   ''                  the overview: every agent with the vaults it reads
//   agent/{agentId}     one agent: its state, its network places, its mounted shares, its vaults
//   vault/{vaultId}     one vault: its scan, what it holds, where it lies, its settings, its links

export const PLACE_AGENT = 'agent';
export const PLACE_VAULT = 'vault';

export function managePlaceRead(at) {
	const text = String(at ?? '').replace(/^\/+|\/+$/g, '');
	const index = text.indexOf('/');
	if (index < 0) return { kind: '', id: '' };
	const kind = text.slice(0, index);
	const id = text.slice(index + 1);
	return kind === PLACE_AGENT || kind === PLACE_VAULT ? { kind, id } : { kind: '', id: '' };
}

export const managePlaceBuild = (kind = '', id = '') => (kind && id ? `${kind}/${id}` : '');

// ---------------------------------------------------------------------- the tree
//
// the side of the portal: each agent a folder holding the vaults it reads, each thing once, in the
// order the overview lists them (agents by name, the vaults of one agent by name). A vault whose
// agent is not in the space (it was removed elsewhere) stands at the top level.
//   -> [{ id, parentId, name, isFolder, kind: agent | vault, thing }]

const byName = (one, other) => String(one.name ?? '').localeCompare(String(other.name ?? ''), undefined, { sensitivity: 'base', numeric: true });

export function manageTreeBuild(agentList, vaultList) {
	const itemList = [];
	const agentIdSet = new Set((agentList ?? []).map((agent) => agent.agentId));
	for (const agent of [...(agentList ?? [])].sort(byName)) {
		itemList.push({ id: `${PLACE_AGENT}/${agent.agentId}`, parentId: null, name: agent.name || 'Agent', isFolder: true, kind: PLACE_AGENT, thing: agent });
		for (const vault of (vaultList ?? []).filter((one) => one.agentId === agent.agentId).sort(byName)) {
			itemList.push({ id: `${PLACE_VAULT}/${vault.vaultId}`, parentId: `${PLACE_AGENT}/${agent.agentId}`, name: vault.name || 'Vault', isFolder: false, kind: PLACE_VAULT, thing: vault });
		}
	}
	for (const vault of (vaultList ?? []).filter((one) => !agentIdSet.has(one.agentId)).sort(byName)) {
		itemList.push({ id: `${PLACE_VAULT}/${vault.vaultId}`, parentId: null, name: vault.name || 'Vault', isFolder: false, kind: PLACE_VAULT, thing: vault });
	}
	return itemList;
}

// the name a new thing gets: its word, then its word with the first number no other name has
export function nameNextOf(word, nameList) {
	const taken = new Set((nameList ?? []).map((one) => String(one).toLowerCase()));
	if (!taken.has(word.toLowerCase())) return word;
	for (let count = 2; ; count++) if (!taken.has(`${word} ${count}`.toLowerCase())) return `${word} ${count}`;
}

// --------------------------------------------------------------------- an agent

// how an agent is, in a few words: { label, tone, says }
export function agentSaysOf(agent, nowMs = Date.now()) {
	if (!agent?.timeSeenMs) return { label: 'Never connected', tone: 'warning', says: 'It was made here but has not been installed on a machine yet, or never reached the service.' };
	if (agent.isOnline) return { label: 'Online', tone: 'success', says: 'It answers: scans, search and files work.' };
	return { label: 'Away', tone: 'warning', says: `It was last heard ${agoText(agent.timeSeenMs, nowMs)}. What it holds is still read; search and files wait for it.` };
}

function agoText(timeMs, nowMs) {
	const sec = Math.max(0, Math.round((nowMs - Number(timeMs)) / 1000));
	if (sec < 60) return `${sec} s ago`;
	if (sec < 3600) return `${Math.round(sec / 60)} min ago`;
	if (sec < 86400) return `${Math.round(sec / 3600)} h ago`;
	return `${Math.round(sec / 86400)} d ago`;
}

// what an agent said of itself last (its state row, or what agentInfo answered), read safely
export function agentStateRead(state) {
	const value = state && typeof state === 'object' ? state : {};
	return {
		version: String(value.version ?? ''),
		label: String(value.label ?? ''),
		zone: String(value.zone ?? ''),
		hostName: String(value.host?.name ?? ''),
		platform: String(value.host?.platform ?? ''),
		runMode: String(value.runMode ?? ''),
		heartbeatSec: Number(value.heartbeatSec) || 0,
		capabilityMount: { isSupported: value.capability?.mount?.isSupported === true, why: String(value.capability?.mount?.why ?? '') },
		capabilitySmb: { isSupported: value.capability?.smb?.isSupported === true, why: String(value.capability?.smb?.why ?? '') },
		locationList: Array.isArray(value.locationList) ? value.locationList : [],
		mountList: Array.isArray(value.mountList) ? value.mountList : [],
		cloudMessage: String(value.cloud?.message ?? ''),
		cache: cacheStateRead(value.cache),
	};
}

// ------------------------------------------------------------- the asset cache of an agent
//
// the bytes of the pictures and files a page asked for, kept on the disk of the agent for a while
// (agent/agent_cache.py): what it holds, and its setting, as the agent says them

export const CACHE_TTL_HOUR_RANGE = [1, 24 * 365];
export const CACHE_SIZE_MAX_MB_RANGE = [16, 1024 * 1024];

export function cacheStateRead(cache) {
	const value = cache && typeof cache === 'object' ? cache : null;
	return {
		isKnown: value !== null,
		entryCount: Number(value?.entryCount) || 0,
		byteCount: Number(value?.byteCount) || 0,
		ttlHour: Number(value?.setting?.ttlHour) || 0,
		sizeMaxMb: Number(value?.setting?.sizeMaxMb) || 0,
		timeCleanLastMs: Number(value?.timeCleanLastMs) || 0,
	};
}

// "7 days", "36 hours", "1 hour"
export function durationHourTextOf(hour) {
	const count = Math.max(0, Math.round(Number(hour) || 0));
	if (count >= 48 && count % 24 === 0) return `${count / 24} days`;
	return `${count} hour${count === 1 ? '' : 's'}`;
}

export const cacheDraftOf = (cacheState) => ({ ttlHour: cacheState.ttlHour, sizeMaxMb: cacheState.sizeMaxMb });

// what of the draft differs from what the agent says: the patch of settingSet { cache }
export function cachePatchOf(draft, cacheState) {
	const patch = {};
	if (Number(draft.ttlHour) !== cacheState.ttlHour) patch.ttlHour = Number(draft.ttlHour);
	if (Number(draft.sizeMaxMb) !== cacheState.sizeMaxMb) patch.sizeMaxMb = Number(draft.sizeMaxMb);
	return patch;
}

// '' when the draft may be saved, else why not
export function cacheWhyOf(draft) {
	const [ttlLow, ttlHigh] = CACHE_TTL_HOUR_RANGE;
	const [sizeLow, sizeHigh] = CACHE_SIZE_MAX_MB_RANGE;
	if (!Number.isInteger(Number(draft.ttlHour)) || Number(draft.ttlHour) < ttlLow || Number(draft.ttlHour) > ttlHigh) return `A file is kept from ${ttlLow} hour to ${ttlHigh / 24} days.`;
	if (!Number.isInteger(Number(draft.sizeMaxMb)) || Number(draft.sizeMaxMb) < sizeLow || Number(draft.sizeMaxMb) > sizeHigh) return `The cache holds from ${sizeLow} MB to ${sizeHigh / 1024} GB.`;
	return '';
}

const RUN_MODE_TEXT = { container: 'a container (docker)', service: 'a service of the machine', process: 'a process' };
export const runModeTextOf = (runMode) => RUN_MODE_TEXT[runMode] ?? (runMode || 'not said');

// the name of a mount: what its folder is called on the machine (agent_mount.py: a-z 0-9 - _, 1 to 40)
const MOUNT_NAME_PATTERN = /^[a-z0-9_-]{1,40}$/;
export const mountNameIsValid = (name) => MOUNT_NAME_PATTERN.test(String(name ?? ''));
export function mountNameOf(text) {
	const name = String(text ?? '').toLowerCase().replace(/[^a-z0-9_-]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 40);
	return name || 'share';
}

// a network place as it is typed: what is missing, '' when it may be kept
export function locationWhyOf(location, { isNew, nameList }) {
	const name = String(location.name ?? '').trim();
	if (!name) return 'Give the place a name.';
	if (name.length > 60) return 'The name is at most 60 characters.';
	if (isNew && (nameList ?? []).includes(name)) return 'The agent knows a place of this name already.';
	if (!String(location.host ?? '').trim()) return 'Say the address of the machine that shares (192.168.1.4, nas.local).';
	if (!String(location.share ?? '').trim().replace(/^[/\\]+|[/\\]+$/g, '')) return 'Say the name of the share (Data, media).';
	if (isNew && !String(location.password ?? '')) return 'Type the password of the account (it stays at the agent).';
	return '';
}

// ----------------------------------------------- how an agent reaches a folder
//
// the ways an agent may reach the folder of a vault, as the questionnaire offers them:
//   { id, kind: mount | smb | machine, label, says, access (with path ''), isDisabled, why }

export const WAY_MACHINE = 'machine';

export function accessWayListOf(state) {
	const read = agentStateRead(state);
	const wayList = [];
	for (const mount of read.mountList) {
		const isMounted = mount.state === 'mounted';
		wayList.push({
			id: `mount:${mount.name}`, kind: 'mount', label: `The share ${mount.name}`, says: `Mounted on the machine at ${mount.path || '…'}${mount.location ? `, from the place ${mount.location}` : ''}. Read as a folder: the fastest way.`,
			access: { kind: 'mount', mountName: mount.name, path: '' },
			isDisabled: !isMounted, why: isMounted ? '' : `It is not mounted now${mount.message ? `: ${mount.message}` : ''}.`,
		});
	}
	for (const location of read.locationList) {
		wayList.push({
			id: `smb:${location.name}`, kind: 'smb', label: `The place ${location.name}`, says: `//${location.host}/${location.share}, asked by smb requests: nothing is mounted. Slower than a mounted share for a large vault.`,
			access: { kind: 'smb', location: location.name, path: '' },
			isDisabled: !read.capabilitySmb.isSupported, why: read.capabilitySmb.isSupported ? '' : read.capabilitySmb.why || 'This agent cannot make smb requests.',
		});
	}
	// a way the agent has none of yet is offered all the same, greyed, saying how it is had
	if (read.mountList.length === 0) {
		wayList.push({
			id: 'mount:', kind: 'mount', label: 'A share it mounted', says: 'A share of a network place, mounted on the machine of the agent: the fastest way.',
			access: null, isDisabled: true, why: read.capabilityMount.isSupported ? 'It mounted no share yet: mount one on the page of the agent (Mounted shares).' : `It cannot mount shares: ${read.capabilityMount.why || 'not on this machine'}.`,
		});
	}
	if (read.locationList.length === 0) {
		wayList.push({
			id: 'smb:', kind: 'smb', label: 'A network place, by smb requests', says: 'A share of another machine (a NAS), asked file by file: nothing is mounted.',
			access: null, isDisabled: true, why: 'It knows no network place yet: add one on the page of the agent (Network places).',
		});
	}
	wayList.push({ id: WAY_MACHINE, kind: 'mount', label: 'A folder of the machine', says: 'A path of the machine the agent runs on (/srv/notes), a disk of its own or one mounted by its system.', access: { kind: 'mount', path: '/' }, isDisabled: false, why: '' });
	return wayList;
}

// the access of a vault: the way, and the folder chosen inside it (parts below the root of the way)
export function accessOfWay(way, partList) {
	const rest = (partList ?? []).filter(Boolean).join('/');
	if (way.id === WAY_MACHINE) return { kind: 'mount', path: `/${rest}` };
	return { ...way.access, path: rest };
}

// how a vault is reached, in a line a person reads
export function accessLineOf(access) {
	if (!access || typeof access !== 'object') return '';
	if (access.kind === 'smb') return `the place ${access.location || '?'} › ${access.path || '(its root)'}, by smb requests`;
	if (access.mountName) return `the share ${access.mountName} › ${access.path || '(its root)'}, mounted`;
	return `${access.path || '/'} on the machine`;
}

// --------------------------------------------------------------- vault settings
//
// what the portal lets a person change of a vault's setting, as a draft of plain fields, and the
// patch vaultSet takes (only what differs)

export const CONTENT_CHAR_MIN = 200;
export const CONTENT_CHAR_MAX = 2000000;

export function settingDraftOf(setting) {
	const value = setting && typeof setting === 'object' ? setting : {};
	return {
		isContentIndexOn: value.contentIndex?.isOn !== false,
		contentCharMax: Number(value.contentIndex?.charMax) || 20000,
		isNoteKept: value.isNoteKept !== false,
		noteKeepMb: Math.max(1, Math.round((Number(value.noteKeepSizeMax) || 2 * 1024 * 1024) / (1024 * 1024))),
		scanIntervalMin: Number.isFinite(Number(value.scanIntervalMin)) ? Number(value.scanIntervalMin) : 30,
		excludeText: (Array.isArray(value.excludeNameList) ? value.excludeNameList : []).join(', '),
		// read only (false) or editable: whether a page may move and rename its files
		isEditable: value.isEditable === true,
	};
}

export const excludeListOf = (text) => [...new Set(String(text ?? '').split(/[,\n]/).map((one) => one.trim()).filter(Boolean))];

export function settingPatchOf(draft, setting) {
	const before = settingDraftOf(setting);
	const patch = {};
	if (draft.isContentIndexOn !== before.isContentIndexOn || draft.contentCharMax !== before.contentCharMax) {
		patch.contentIndex = { ...(setting?.contentIndex ?? {}), isOn: draft.isContentIndexOn, charMax: Math.round(draft.contentCharMax) };
	}
	if (draft.isNoteKept !== before.isNoteKept) patch.isNoteKept = draft.isNoteKept;
	if (draft.noteKeepMb !== before.noteKeepMb) patch.noteKeepSizeMax = Math.round(draft.noteKeepMb) * 1024 * 1024;
	if (draft.scanIntervalMin !== before.scanIntervalMin) patch.scanIntervalMin = Math.round(draft.scanIntervalMin);
	const excludeList = excludeListOf(draft.excludeText);
	if (excludeList.join('\n') !== excludeListOf(before.excludeText).join('\n')) patch.excludeNameList = excludeList;
	if (draft.isEditable !== before.isEditable) patch.isEditable = draft.isEditable;
	return patch;
}

// a vault that is (or is about to be) editable, lying on a share its agent mounted read only: that
// mount (the agent refuses every change there), else null. agentState: what the agent says of itself
export function vaultMountReadOnlyOf(vault, agentState) {
	const mountName = vault?.access?.kind === 'mount' ? String(vault.access.mountName ?? '') : '';
	if (!mountName) return null;
	const mount = agentStateRead(agentState).mountList.find((one) => one.name === mountName);
	return mount && mount.isReadOnly !== false ? mount : null;
}

export function settingWhyOf(draft) {
	if (draft.isContentIndexOn && (draft.contentCharMax < CONTENT_CHAR_MIN || draft.contentCharMax > CONTENT_CHAR_MAX)) return `The characters indexed of a note are ${countTextOf(CONTENT_CHAR_MIN)} to ${countTextOf(CONTENT_CHAR_MAX)}.`;
	if (draft.noteKeepMb < 1 || draft.noteKeepMb > 64) return 'The largest note kept is 1 to 64 MB.';
	if (draft.scanIntervalMin < 0 || draft.scanIntervalMin > 7 * 24 * 60) return 'Scans by themselves are 0 (never) to 10,080 minutes (a week) apart.';
	return '';
}

// ---------------------------------------------------------------- installing

// what is run to install an agent, given its join token: [{ title, says, code }]
export function installStepListOf(joinToken, agentName) {
	const token = String(joinToken ?? '');
	const name = String(agentName ?? '').toLowerCase().replace(/[^a-z0-9_-]+/g, '-').replace(/^-+|-+$/g, '') || 'home';
	return [
		{
			title: 'From the computer holding obsidian-remote',
			says: `Name the machine in agent/config.0.yaml (agent_by_name.${name}: its ssh address, the folder the agent lies in, container or process, whether it may mount shares), then send the agent there. Everything it keeps lies beside it, in that folder.`,
			code: `python3 agent/agent_send.py ${name} install --token-stdin <<< '${token}'`,
		},
		{
			title: 'Or on the machine itself',
			says: 'With the folders agent/ and protocol/ of obsidian-remote copied there and the agent running (agent_main.py run), give it its token.',
			code: `python3 agent/agent_main.py join ${token}`,
		},
	];
}

// ------------------------------------------------------------------ the scan

export const scanFractionOf = (scanSays) => (scanSays?.fraction === null || scanSays?.fraction === undefined ? null : Math.max(0, Math.min(1, scanSays.fraction)));

// the counts of a vault as tiles: [{ caption, main, sub }]
export function vaultCountTileListOf(state) {
	const count = state?.count ?? {};
	const index = state?.index ?? {};
	return [
		{ id: 'note', caption: 'Notes', main: countTextOf(count.note), sub: `${countTextOf(count.file)} other files` },
		{ id: 'dir', caption: 'Folders', main: countTextOf(count.dir), sub: '' },
		{ id: 'link', caption: 'Links', main: countTextOf(count.link), sub: `${countTextOf(count.linkUnresolved)} lead to nothing yet` },
		{
			id: 'index', caption: 'Searchable at the agent', main: `${countTextOf(index.pathCount)} paths`,
			sub: index.isContentOn ? `${countTextOf(index.contentCount)} notes by their text (up to ${countTextOf(index.contentCharMax)} characters each)` : 'the text of notes is not indexed',
		},
	];
}
