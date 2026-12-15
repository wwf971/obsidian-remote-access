import { makeAutoObservable, observable, runInAction } from 'mobx';
import { refusalOf, scanIsRunning } from '../vault/vault-format.js';
import {
	PLACE_AGENT, PLACE_VAULT, accessOfWay, accessWayListOf, agentStateRead, cacheDraftOf, cachePatchOf, managePlaceBuild, managePlaceRead, manageTreeBuild, nameNextOf,
	settingDraftOf, settingPatchOf,
} from './manage-format.js';

// The state of the portal Manage (../../doc/README.md#the-portal-manage): the agents and the vaults
// of the space of the account, the place shown, what was read of one agent, the dialogs open and
// the questionnaire of a new vault. Nothing else of the portal talks to the service.
//
//   new ManageStore({ api, clipboardWrite? })
//     api   obsidianApiBuild(transportAccountBuild(…)) of ../vault/obsidian-api.js
//
//   the space        status (idle | loading | ready | error), refusal, agentList, vaultList, treeItemList
//   the place        place { kind: '' | agent | vault, id }: the address of the portal (goSet, placeApply)
//   an agent read    agentDetailById { agentId: { state: loading | ready | error, value, message } }:
//                    what agentInfo answered, newer than the state row the space lists
//   a write          busy ('' or what runs), notice { text, isError }: what the last write was told
//   a dialog         dialog { kind, … }: one at a time (install, rename, place, mount, remove, scan)
//   a vault's draft  settingDraft of the vault shown, written once by settingSave
//   a new vault      vaultAdd: the answers of the questionnaire, and the folder being browsed
//
// The space is asked again every few seconds while a scan runs, every half minute otherwise, and
// only while the tab is seen.

const POLL_SCAN_MS = 3000;
const POLL_IDLE_MS = 30000;

export const DIALOG_INSTALL = 'install';
export const DIALOG_RENAME = 'rename';
export const DIALOG_PLACE = 'place';
export const DIALOG_MOUNT = 'mount';
export const DIALOG_REMOVE = 'remove';
export const DIALOG_VAULT_ADD = 'vaultAdd';
export const SIDE_WIDTH_DEFAULT = 260;

export class ManageStore {
	status = 'idle';
	refusal = { reason: '', text: '', isFinal: false, code: 0 };
	agentList = [];
	vaultList = [];
	place = { kind: '', id: '' };
	agentDetailById = {};
	busy = '';
	notice = { text: '', isError: false };
	dialog = null;
	settingDraft = null;
	settingVaultId = '';
	// the setting of the asset cache of an agent being changed, by agent: written once by cacheSave
	cacheDraftByAgentId = {};
	vaultAdd = null;
	// the agents of the tree folded by the reader (an agent is a folder holding its vaults)
	treeFoldedIdList = [];
	sideWidth = SIDE_WIDTH_DEFAULT;

	constructor({ api, clipboardWrite } = {}) {
		this.api = api;
		this.clipboardWrite = clipboardWrite ?? ((text) => globalThis.navigator?.clipboard?.writeText?.(text));
		this.go = null;
		this.pollTimer = null;
		this.pollTime = 0;
		this.isStarted = false;
		this.browseSeq = 0;
		makeAutoObservable(this, {
			api: false, clipboardWrite: false, go: false, pollTimer: false, pollTime: false, isStarted: false, browseSeq: false,
			agentList: observable.ref, vaultList: observable.ref, place: observable.ref, agentDetailById: observable.ref, notice: observable.ref,
			dialog: observable.ref, settingDraft: observable.ref, vaultAdd: observable.ref, refusal: observable.ref, treeFoldedIdList: observable.ref, cacheDraftByAgentId: observable.ref,
		}, { autoBind: true });
	}

	// ------------------------------------------------------------------ what is read

	get treeItemList() {
		return manageTreeBuild(this.agentList, this.vaultList);
	}

	get agentShown() {
		return this.place.kind === PLACE_AGENT ? this.agentList.find((one) => one.agentId === this.place.id) ?? null : null;
	}

	get vaultShown() {
		return this.place.kind === PLACE_VAULT ? this.vaultList.find((one) => one.vaultId === this.place.id) ?? null : null;
	}

	agentGet(agentId) {
		return this.agentList.find((one) => one.agentId === agentId) ?? null;
	}

	vaultListOfAgent(agentId) {
		return this.vaultList.filter((one) => one.agentId === agentId);
	}

	// what an agent said of itself last: what agentInfo answered, else its state row
	agentStateOf(agentId) {
		const detail = this.agentDetailById[agentId];
		if (detail?.state === 'ready' && detail.value) return detail.value;
		return this.agentGet(agentId)?.state ?? null;
	}

	get isScanRunning() {
		return this.vaultList.some((vault) => scanIsRunning(vault.state?.scan));
	}

	get isSettingDirty() {
		const vault = this.vaultShown;
		if (!vault || !this.settingDraft || this.settingVaultId !== vault.vaultId) return false;
		return Object.keys(settingPatchOf(this.settingDraft, vault.setting)).length > 0;
	}

	// ----------------------------------------------------------------- start, stop

	goSet(go) {
		this.go = go;
	}

	start() {
		if (this.isStarted) return;
		this.isStarted = true;
		if (this.status === 'idle') void this.load();
		this.pollTimer = setInterval(() => {
			if (typeof document !== 'undefined' && document.visibilityState !== 'visible') return;
			const wait = this.isScanRunning ? POLL_SCAN_MS : POLL_IDLE_MS;
			if (Date.now() - this.pollTime < wait || this.status === 'loading') return;
			void this.load({ isQuiet: true });
		}, POLL_SCAN_MS);
	}

	stop() {
		this.isStarted = false;
		clearInterval(this.pollTimer);
		this.pollTimer = null;
	}

	// the agents and the vaults of the space. isQuiet: asked again, what is shown stays while it is asked
	async load({ isQuiet = false } = {}) {
		if (!isQuiet) this.status = 'loading';
		this.pollTime = Date.now();
		const result = await this.api.spaceGet();
		runInAction(() => {
			this.pollTime = Date.now();
			if (result.code !== 0) {
				this.refusal = refusalOf(result);
				if (!isQuiet || this.status !== 'ready') this.status = 'error';
				return;
			}
			this.refusal = refusalOf(null);
			this.agentList = result.data?.agentList ?? [];
			this.vaultList = result.data?.vaultList ?? [];
			this.status = 'ready';
			this.settingDraftEnsure();
		});
	}

	// --------------------------------------------------------------------- the place

	placeApply(at) {
		const place = managePlaceRead(at);
		if (place.kind === this.place.kind && place.id === this.place.id) return;
		this.place = place;
		this.settingDraftEnsure({ isReset: true });
		if (place.kind === PLACE_AGENT) void this.agentRead(place.id);
	}

	placeGo(kind = '', id = '') {
		this.go?.(managePlaceBuild(kind, id));
	}

	treeOpen(item) {
		if (item?.kind && item.thing) this.placeGo(item.kind, item.kind === PLACE_AGENT ? item.thing.agentId : item.thing.vaultId);
	}

	sideWidthSet(width) {
		this.sideWidth = width;
	}

	treeFoldedSet(idList) {
		this.treeFoldedIdList = idList;
	}

	noticeSet(text, isError = false) {
		this.notice = { text: String(text ?? ''), isError };
	}

	// one write: the store is busy with it, its refusal said; then the space read again
	async write(busy, run, { textDone = '', isLoaded = true } = {}) {
		if (this.busy) return { code: -1, message: 'Another change is still running.' };
		this.busy = busy;
		this.noticeSet('');
		let result;
		try {
			result = await run();
		} catch (error) {
			result = { code: -9, message: String(error?.message ?? error) };
		}
		runInAction(() => {
			this.busy = '';
			if (result.code !== 0) this.noticeSet(refusalOf(result).text, true);
			else if (textDone) this.noticeSet(textDone);
		});
		if (result.code === 0 && isLoaded) await this.load({ isQuiet: true });
		return result;
	}

	copy(text, what) {
		void Promise.resolve(this.clipboardWrite(text)).then(() => this.noticeSet(`Copied ${what}.`), () => this.noticeSet(`${what} could not be copied.`, true));
	}

	// ------------------------------------------------------------------------ agents

	// what the agent says of itself now (its places, its mounts), asked of it directly
	async agentRead(agentId) {
		const agent = this.agentGet(agentId);
		if (agent && !agent.isOnline) return;
		const before = this.agentDetailById[agentId];
		this.agentDetailById = { ...this.agentDetailById, [agentId]: { state: 'loading', value: before?.value ?? null, message: '' } };
		const result = await this.api.agentInfo(agentId);
		runInAction(() => {
			this.agentDetailById = {
				...this.agentDetailById,
				[agentId]: result.code === 0 ? { state: 'ready', value: result.data ?? null, message: '' } : { state: 'error', value: before?.value ?? null, message: refusalOf(result).text },
			};
		});
	}

	// made at once with the next free name, then the way to install it shown
	async agentAdd() {
		const name = nameNextOf('Agent', this.agentList.map((one) => one.name));
		const result = await this.write('agentAdd', () => this.api.agentCreate(name));
		if (result.code !== 0) return;
		const agent = result.data?.agent;
		runInAction(() => {
			this.dialog = { kind: DIALOG_INSTALL, agentId: agent?.agentId ?? '', joinToken: String(result.data?.joinToken ?? ''), isNew: true };
		});
		if (agent?.agentId) this.placeGo(PLACE_AGENT, agent.agentId);
	}

	async installOpen(agentId) {
		this.dialog = { kind: DIALOG_INSTALL, agentId, joinToken: '', isNew: false };
		const result = await this.api.agentJoinTokenGet(agentId);
		runInAction(() => {
			if (this.dialog?.kind !== DIALOG_INSTALL || this.dialog.agentId !== agentId) return;
			this.dialog = result.code === 0 ? { ...this.dialog, joinToken: String(result.data?.joinToken ?? '') } : { ...this.dialog, message: refusalOf(result).text };
		});
	}

	// a management op of an agent, then what it says of itself read again
	async agentOp(agentId, busy, run, textDone) {
		const result = await this.write(busy, run, { textDone, isLoaded: false });
		if (result.code === 0) await Promise.all([this.agentRead(agentId), this.load({ isQuiet: true })]);
		return result;
	}

	placeSave(agentId, location, isNew) {
		const params = { name: location.name.trim(), host: location.host.trim(), share: location.share.trim(), user: location.user.trim() };
		// a place set again without a password keeps the one it had
		if (location.password) params.password = location.password;
		return this.agentOp(agentId, 'place', () => this.api.locationSet(agentId, params), isNew ? `The place ${params.name} is known to the agent.` : `The place ${params.name} was changed.`);
	}

	placeRemove(agentId, name) {
		return this.agentOp(agentId, 'place', () => this.api.locationRemove(agentId, name), `The place ${name} was forgotten.`);
	}

	mountAdd(agentId, mount) {
		return this.agentOp(agentId, 'mount', () => this.api.mountAdd(agentId, mount), `The share ${mount.name} is mounted.`);
	}

	// a share mounted again, read only or read and write (the agent takes it off and mounts it as asked)
	mountWritableSet(agentId, mount, isWritable) {
		const word = isWritable ? 'read and write' : 'read only';
		return this.agentOp(agentId, 'mount', () => this.api.mountAdd(agentId, { name: mount.name, location: mount.location, isReadOnly: !isWritable }), `The share ${mount.name} is mounted ${word}.`);
	}

	mountRemove(agentId, name) {
		return this.agentOp(agentId, 'mount', () => this.api.mountRemove(agentId, name), `The share ${name} was unmounted.`);
	}

	// ---------------------------------------------------------- the asset cache of an agent

	agentCacheOf(agentId) {
		return agentStateRead(this.agentStateOf(agentId)).cache;
	}

	cacheDraftGet(agentId) {
		return this.cacheDraftByAgentId[agentId] ?? cacheDraftOf(this.agentCacheOf(agentId));
	}

	cacheIsDirty(agentId) {
		const draft = this.cacheDraftByAgentId[agentId];
		return Boolean(draft) && Object.keys(cachePatchOf(draft, this.agentCacheOf(agentId))).length > 0;
	}

	cacheDraftSet(agentId, patch) {
		this.cacheDraftByAgentId = { ...this.cacheDraftByAgentId, [agentId]: { ...this.cacheDraftGet(agentId), ...patch } };
	}

	cacheDraftCancel(agentId) {
		const { [agentId]: _dropped, ...rest } = this.cacheDraftByAgentId;
		this.cacheDraftByAgentId = rest;
	}

	async cacheSave(agentId) {
		const patch = cachePatchOf(this.cacheDraftGet(agentId), this.agentCacheOf(agentId));
		if (Object.keys(patch).length === 0) return;
		const result = await this.agentOp(agentId, 'cache', () => this.api.agentCacheSet(agentId, patch), 'The agent keeps files as now said.');
		if (result.code === 0) this.cacheDraftCancel(agentId);
	}

	cacheClear(agentId) {
		return this.agentOp(agentId, 'cache', () => this.api.agentCacheClear(agentId), 'The cache of the agent is empty: every file is read from the share again.');
	}

	agentSettingSave(agentId, setting) {
		return this.agentOp(agentId, 'agentSetting', () => this.api.agentSettingSet(agentId, setting), 'The agent keeps its new settings.');
	}

	async rename(kind, id, name) {
		const text = String(name ?? '').trim();
		const result = await this.write('rename', () => (kind === PLACE_AGENT ? this.api.agentRename(id, text) : this.api.vaultRename(id, text)), { textDone: `Renamed to ${text}.` });
		if (result.code === 0) this.dialogClose();
		return result;
	}

	async remove(kind, id) {
		const thing = kind === PLACE_AGENT ? this.agentGet(id) : this.vaultList.find((one) => one.vaultId === id);
		const result = await this.write('remove', () => (kind === PLACE_AGENT ? this.api.agentRemove(id) : this.api.vaultRemove(id)), { textDone: `${thing?.name ?? 'It'} was removed.` });
		if (result.code === 0) {
			this.dialogClose();
			if (this.place.kind === kind && this.place.id === id) this.placeGo(kind === PLACE_VAULT && thing?.agentId ? PLACE_AGENT : '', kind === PLACE_VAULT ? thing?.agentId ?? '' : '');
		}
		return result;
	}

	// ------------------------------------------------------------------------ vaults

	vaultScan(vaultId, isFull = false) {
		return this.write('scan', () => this.api.vaultScan(vaultId, isFull), { textDone: isFull ? 'A full scan started: every note is read again.' : 'A scan started.' });
	}

	settingDraftEnsure({ isReset = false } = {}) {
		const vault = this.vaultShown;
		if (!vault) {
			this.settingDraft = null;
			this.settingVaultId = '';
			return;
		}
		// a draft being changed is kept while the space is asked again
		if (!isReset && this.settingVaultId === vault.vaultId && this.settingDraft && this.isSettingDirty) return;
		this.settingDraft = settingDraftOf(vault.setting);
		this.settingVaultId = vault.vaultId;
	}

	settingDraftSet(patch) {
		this.settingDraft = { ...(this.settingDraft ?? settingDraftOf(this.vaultShown?.setting)), ...patch };
	}

	settingDraftCancel() {
		this.settingDraftEnsure({ isReset: true });
	}

	async settingSave() {
		const vault = this.vaultShown;
		if (!vault || !this.settingDraft) return;
		const patch = settingPatchOf(this.settingDraft, vault.setting);
		if (Object.keys(patch).length === 0) return;
		const result = await this.write('setting', () => this.api.vaultSettingSet(vault.vaultId, patch), { textDone: 'The settings are kept with the vault. They hold from its next scan.' });
		if (result.code === 0) runInAction(() => this.settingDraftEnsure({ isReset: true }));
	}

	// ---------------------------------------------------- a new vault, a vault bound again
	//
	// vaultAdd: { vaultId ('' a new vault; else the vault bound again), agentId, wayId, partList (the folder
	//   chosen, below the root of the way), browse { state, entryList, hasObsidian, message }, name,
	//   isContentIndexOn, contentCharMax, isNoteKept }

	vaultAddOpen(vaultId = '') {
		const vault = vaultId ? this.vaultList.find((one) => one.vaultId === vaultId) : null;
		const agentFirst = this.agentList.find((one) => one.isOnline) ?? null;
		this.vaultAdd = {
			vaultId: vault?.vaultId ?? '', agentId: vault ? '' : agentFirst?.agentId ?? '', wayId: '', partList: [],
			browse: { state: 'idle', entryList: [], hasObsidian: false, message: '' },
			name: vault?.name ?? '', isNameTyped: Boolean(vault), isContentIndexOn: true, contentCharMax: 20000, isNoteKept: true,
		};
		this.dialog = { kind: DIALOG_VAULT_ADD };
		if (this.vaultAdd.agentId) void this.agentRead(this.vaultAdd.agentId);
	}

	vaultAddSet(patch) {
		const before = this.vaultAdd;
		if (!before) return;
		const next = { ...before, ...patch };
		// another agent or another way: the folder is chosen again
		if ((patch.agentId !== undefined && patch.agentId !== before.agentId) || (patch.wayId !== undefined && patch.wayId !== before.wayId)) {
			next.partList = [];
			next.browse = { state: 'idle', entryList: [], hasObsidian: false, message: '' };
			if (patch.agentId !== undefined && patch.agentId !== before.agentId) next.wayId = '';
		}
		this.vaultAdd = next;
		if (patch.agentId && patch.agentId !== before.agentId) void this.agentRead(patch.agentId);
	}

	get vaultAddWayList() {
		const add = this.vaultAdd;
		return add?.agentId ? accessWayListOf(this.agentStateOf(add.agentId)) : [];
	}

	get vaultAddWay() {
		return this.vaultAddWayList.find((one) => one.id === this.vaultAdd?.wayId) ?? null;
	}

	// a folder of the way looked into: its folders, and whether it holds a vault of Obsidian
	async browse(partList) {
		const add = this.vaultAdd;
		const way = this.vaultAddWay;
		if (!add || !way) return;
		const seq = ++this.browseSeq;
		this.vaultAdd = { ...add, partList, browse: { ...add.browse, state: 'loading', message: '' } };
		// the root of the way, and the folder below it
		const result = await this.api.agentDirList(add.agentId, way.access, partList.filter(Boolean).join('/'));
		runInAction(() => {
			if (seq !== this.browseSeq || !this.vaultAdd) return;
			const name = partList.length ? partList[partList.length - 1] : this.vaultAdd.name;
			this.vaultAdd = {
				...this.vaultAdd,
				name: this.vaultAdd.isNameTyped ? this.vaultAdd.name : name,
				browse: result.code === 0
					? { state: 'ready', entryList: (result.data?.entryList ?? []).filter((one) => one.isDir), hasObsidian: result.data?.hasObsidian === true, message: result.data?.isMore ? 'Only the first folders are listed.' : '' }
					: { state: 'error', entryList: [], hasObsidian: false, message: refusalOf(result).text },
			};
		});
	}

	async vaultAddFinish() {
		const add = this.vaultAdd;
		const way = this.vaultAddWay;
		if (!add || !way) return { code: -1, message: 'Not every question is answered.' };
		const access = accessOfWay(way, add.partList);
		if (add.vaultId) {
			const result = await this.write('vaultAdd', () => this.api.vaultBind(add.vaultId, add.agentId, access), { textDone: 'The vault is read by its new agent from now on.' });
			if (result.code === 0) runInAction(() => this.dialogClose());
			return result;
		}
		const setting = { contentIndex: { isOn: add.isContentIndexOn, charMax: Math.round(add.contentCharMax) }, isNoteKept: add.isNoteKept };
		const result = await this.write('vaultAdd', () => this.api.vaultCreate({ name: add.name.trim(), agentId: add.agentId, access, setting, isScanStarted: true }), { textDone: 'The vault was made, and its first scan started.' });
		if (result.code === 0) {
			const vaultId = result.data?.vault?.vaultId;
			runInAction(() => this.dialogClose());
			if (vaultId) this.placeGo(PLACE_VAULT, vaultId);
		}
		return result;
	}

	// ------------------------------------------------------------------------ dialogs

	dialogOpen(dialog) {
		this.dialog = dialog;
	}

	dialogClose() {
		this.dialog = null;
		this.vaultAdd = null;
		this.browseSeq += 1;
	}
}
