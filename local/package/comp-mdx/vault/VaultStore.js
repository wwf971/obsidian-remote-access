import { makeAutoObservable, observable, runInAction } from 'mobx';
import { KIND_DIR, KIND_NOTE, SEARCH_CONTENT, SEARCH_PATH, filePathShownOf, fileTitleOf, refusalOf, scanIsRunning } from './vault-format.js';
import { COMMAND_LIST, commandByKeyBuild, keyHasModifier, keyIsOptionOnly, keyListByCommandBuild, keyListByCommandSet, keyOfEvent, overrideOf, overrideRead } from './vault-hotkey.js';
import { modelLinkGet, noteModelBuild, rawKeyOf, vaultKeyOf, wikiTargetRead } from './vault-markdown.js';
import { SAVE_CONFLICT, draftKeyOf, saveRefusalOf, textIsSame } from './vault-edit.js';
import { FILE_URL_COUNT_MAX } from './obsidian-api.js';
import { VaultCreateStore } from './VaultCreateStore.js';
import { VaultMoveStore } from './VaultMoveStore.js';
import { LINK_DONE, MOVE_FAILED } from './vault-move.js';
import { placeBuild, placeRead } from './vault-nav.js';
import { tabBackListShown, tabForwardListShown, tabGo, tabJump, tabKeepOf, tabMake, tabRead, tabStepOf } from './vault-tab-history.js';
import { ROW_ERROR, ROW_MORE, foldedIdListOf, openChangeOf, rowIdRead, treeItemListBuild } from './vault-tree.js';

// The state of reading a vault (../../doc/README.md#the-stores): what the portals Vault and Shared
// draw, and nothing else talks to the service. One store per portal shown; it lives as long as
// the page, so the tabs and the folders opened are kept while another portal is looked at.
//
//   new VaultStore({ api, storage?, clipboardWrite?, draftKeeper?, draftScope? })
//     api          obsidianApiBuild(transport) of obsidian-api.js: the account signed in, or a link
//     storage      where the looks of the reader are kept (the local storage of the browser)
//     draftKeeper  where what is typed and not saved yet is kept (the draft keeper of the editor);
//                  none: a draft lives as long as the page
//     draftScope   whose drafts these are, where one browser holds several (a link: its key)
//
//   the vault        vaultList, vaultId, vault (with its state: the scan, whether its agent is online)
//   the files        dirByParent (what was read of each folder), openIdSet, treeItemList
//   the tabs         tabList [{ tabId, fileId, backList, forwardList }], tabIdActive: each tab goes back
//                    and forward on its own (vault-tab-history.js); an entry per file opened: entryById
//   an entry         { state, file, text, linkList, model, backlink, urlByFileId, message, edit, linkKnown }:
//                    a note with its links resolved by the service, or a file shown by its bytes
//   editing          entry.edit { isEditing, isDirty, hashBase, isSaving, isFound, timeMs, isBaseChanged }, the
//                    text as typed (textShownOf), editAsk (what a dialog asks: a discard, a conflict)
//   the panels       isLeftOpen, isRightOpen, leftMode (files | search), sideMode (backlink | outgoing | outline)
//   finding          switcher (the Quick Switcher), search (paths and note texts)
//   the keys         keyListByCommand (the defaults with what the vault keeps), hotkeyDraft while they are changed
//
// WHERE THE READER IS is the address of the portal: the store says where to go (goSet: the atSet of
// the portal) and is told where it is (placeApply), so Back and Forward of the browser walk the
// notes read. A NOTE IS WRITTEN where the vault is editable for this page (editWhy): what is typed is
// kept in the browser (the draft keeper) until it is saved (editSave: noteWrite, with the hash of the
// note as it was read) or given up (editDiscard). THE TEXT AS TYPED is not observed (editTextByFileId):
// the editor holds it while it is typed, and the store is told; what the panels draw of it (the model:
// the outline) follows a moment later. A FILE IS MOVED OR RENAMED, A NOTE OR A FOLDER MADE the same
// way: by the stores beside this one, move (VaultMoveStore.js) and create (VaultCreateStore.js), which
// this store follows once they are done (moveFollow, createFollow).

const DIR_PAGE_SIZE = 200;
const SWITCHER_LIMIT = 30;
const SEARCH_LIMIT = 50;
const SWITCHER_DEBOUNCE_MS = 140;
const SEARCH_DEBOUNCE_MS = 260;
const RECENT_COUNT_MAX = 30;
const CLOSED_COUNT_MAX = 20;
const STATE_POLL_MS = 30000;
const STATE_POLL_SCAN_MS = 4000;
const STORAGE_PREFIX = 'obsidian-remote.vault';
const DRAFT_KEEP_MS = 500;
const MODEL_REFRESH_MS = 350;
export const LEFT_WIDTH_DEFAULT = 280;
export const RIGHT_WIDTH_DEFAULT = 300;

export const SIDE_BACKLINK = 'backlink';
export const SIDE_OUTGOING = 'outgoing';
export const SIDE_OUTLINE = 'outline';
export const LEFT_FILES = 'files';
export const LEFT_SEARCH = 'search';

function storageGet() {
	try {
		return typeof globalThis.localStorage?.getItem === 'function' ? globalThis.localStorage : null;
	} catch {
		return null;
	}
}

let tabSeq = 0;
const tabIdMake = () => `t${++tabSeq}`;

export class VaultStore {
	// idle | loading | ready | error: the vaults of the account (or the vault of the link) were asked
	status = 'idle';
	refusal = { reason: '', text: '', isFinal: false, code: 0 };
	vaultList = [];
	vaultId = '';
	vault = null;
	vaultStatus = 'idle';
	isStateReading = false;

	dirByParent = {};
	openIdSet = new Set();
	// every file row read, by its id: what a folder holds, a target of a link, a hit of a search
	fileById = {};

	tabList = [];
	tabIdActive = '';
	tabClosedList = [];
	entryById = {};

	isLeftOpen = true;
	isRightOpen = true;
	leftWidth = LEFT_WIDTH_DEFAULT;
	rightWidth = RIGHT_WIDTH_DEFAULT;
	leftMode = LEFT_FILES;
	sideMode = SIDE_BACKLINK;
	// asked to take the keyboard: a number that changes (the tree, the field of the search)
	treeFocusAsk = 0;
	searchFocusAsk = 0;
	// a heading asked to be shown: { fileId, index, ask }
	headingAsk = null;
	// how far down a tab's note is shown, asked of the note view: { tabId, fileId, scrollTop, ask }
	// (Go back and Go forward, a tab shown again)
	scrollAsk = null;

	switcher = { isOpen: false, query: '', hitList: [], index: 0, state: 'idle', source: '', message: '' };
	search = { query: '', mode: SEARCH_CONTENT, hitList: [], state: 'idle', source: '', message: '', isMore: false };
	recentList = [];

	hotkeyDraft = null;
	hotkeyState = { isSaving: false, message: '' };
	// what the last thing done was told: shown in the status line until the next
	notice = { text: '', isError: false };
	// what a dialog of editing asks: null, { kind: 'discard', fileId } or
	// { kind: 'conflict', fileId, file (the note as it is on the disk now), textTheirs, state, message }
	editAsk = null;

	constructor({ api, storage, clipboardWrite, draftKeeper = null, draftScope = '' } = {}) {
		this.api = api;
		this.draftKeeper = draftKeeper;
		this.draftScope = draftScope;
		// the text of each note as it is typed, by its file: held beside what is observed, so a key
		// typed draws nothing but the editor
		this.editTextByFileId = {};
		this.draftTimerByFileId = {};
		this.modelTimerByFileId = {};
		this.storage = storage === undefined ? storageGet() : storage;
		this.clipboardWrite = clipboardWrite ?? ((text) => globalThis.navigator?.clipboard?.writeText?.(text));
		this.go = null;
		this.pollTimer = null;
		this.switcherTimer = null;
		this.searchTimer = null;
		this.switcherSeq = 0;
		this.searchSeq = 0;
		this.placeWanted = null;
		this.isStarted = false;
		// how far down the note of each tab was read, told by the note view as it scrolls (no drawing follows it)
		this.scrollTopByTabId = {};
		// moving or renaming a file: its dialog, its dry run, the move watched until it ends
		this.move = new VaultMoveStore({ host: this });
		// a note or a folder made: its dialog
		this.create = new VaultCreateStore({ host: this });
		makeAutoObservable(this, {
			embedAskedSet: false, pageLeaveListener: false,
			api: false, storage: false, clipboardWrite: false, go: false, pollTimer: false, switcherTimer: false, searchTimer: false,
			switcherSeq: false, searchSeq: false, placeWanted: false, isStarted: false, stateReadTime: false, placeHead: false, scrollTopByTabId: false, move: false, create: false,
			draftKeeper: false, draftScope: false, editTextByFileId: false, draftTimerByFileId: false, modelTimerByFileId: false, editAsk: observable.ref,
			vaultList: observable.ref, vault: observable.ref, refusal: observable.ref, dirByParent: observable.ref, fileById: observable.ref,
			entryById: observable.ref, tabList: observable.ref, tabClosedList: observable.ref, switcher: observable.ref, search: observable.ref,
			recentList: observable.ref, hotkeyDraft: observable.ref, hotkeyState: observable.ref, notice: observable.ref, headingAsk: observable.ref, scrollAsk: observable.ref, posAsk: observable.ref,
		}, { autoBind: true });
		this.lookRead();
	}

	// ------------------------------------------------------------------ what is read

	get isLink() {
		return this.api?.isLink === true;
	}

	// whether this page may change the vault shown: its owner where the vault is editable, a public
	// link where it gives edit and the vault is editable (what vaultGet of a link says)
	get isEditable() {
		if (!this.vault) return false;
		return this.isLink ? this.vault.isEditable === true : this.vault.setting?.isEditable === true;
	}

	// why this page moves no file of the vault shown: '' when it may
	get moveWhy() {
		if (!this.vault) return 'No vault is shown.';
		if (this.isEditable) return '';
		return this.isLink ? 'This link reads the vault: it moves and renames nothing.'
			: 'This vault is read only: make it editable in the portal Manage (its settings) to move and rename its files.';
	}

	// why this page writes no note of the vault shown: '' when it may
	get editWhy() {
		if (!this.vault) return 'No vault is shown.';
		if (this.isEditable) return '';
		return this.isLink ? 'This link reads the vault: it writes nothing.'
			: 'This vault is read only: make it editable in the portal Manage (its settings) to write its notes.';
	}

	get isEditAllowed() {
		return this.editWhy === '';
	}

	get isMoveAllowed() {
		return this.moveWhy === '';
	}

	get isHotkeyWritable() {
		return !this.isLink && Boolean(this.vault);
	}

	get treeItemList() {
		return treeItemListBuild(this.dirByParent, this.openIdSet);
	}

	get treeFoldedIdList() {
		return foldedIdListOf(this.treeItemList, this.openIdSet);
	}

	get tabActive() {
		return this.tabList.find((tab) => tab.tabId === this.tabIdActive) ?? null;
	}

	get fileIdActive() {
		return this.tabActive?.fileId ?? '';
	}

	// where the tab shown can go back and forward to, the nearest first: { fileId, file, title }
	get tabBackStepList() {
		return this.tabActive ? tabBackListShown(this.tabActive).map((step) => this.stepShownOf(step)) : [];
	}

	get tabForwardStepList() {
		return this.tabActive ? tabForwardListShown(this.tabActive).map((step) => this.stepShownOf(step)) : [];
	}

	stepShownOf(step) {
		const file = this.fileGet(step.fileId);
		return { fileId: step.fileId, file, title: file ? fileTitleOf(file) : 'A note not read yet' };
	}

	get entryActive() {
		return this.fileIdActive ? this.entryById[this.fileIdActive] ?? null : null;
	}

	get keyListByCommand() {
		return keyListByCommandBuild(this.vault?.setting?.hotkey);
	}

	get commandByKey() {
		return commandByKeyBuild(this.keyListByCommand);
	}

	get scan() {
		return this.vault?.state?.scan ?? null;
	}

	get isAgentOnline() {
		return this.vault?.isAgentOnline === true;
	}

	fileGet(fileId) {
		return this.fileById[fileId] ?? this.entryById[fileId]?.file ?? null;
	}

	tabTitleOf(tab) {
		const file = this.fileGet(tab.fileId);
		// a note with changes not saved yet says so in its tab
		return file ? `${this.dirtyIs(tab.fileId) ? '● ' : ''}${fileTitleOf(file)}` : 'Opening…';
	}

	// ------------------------------------------------------------------ start, stop

	goSet(go) {
		this.go = go;
	}

	start() {
		if (this.isStarted) return;
		this.isStarted = true;
		if (this.status === 'idle') void this.load();
		this.pollTimer = setInterval(() => {
			if (typeof document !== 'undefined' && document.visibilityState !== 'visible') return;
			void this.vaultStateRead();
		}, STATE_POLL_SCAN_MS);
		// what was typed a moment ago is kept when the page is hidden or left
		if (typeof window !== 'undefined' && !this.pageLeaveListener) {
			this.pageLeaveListener = () => { if (document.visibilityState !== 'visible') this.draftFlush(); };
			document.addEventListener('visibilitychange', this.pageLeaveListener);
			window.addEventListener('pagehide', this.pageLeaveListener);
		}
	}

	stop() {
		this.isStarted = false;
		clearInterval(this.pollTimer);
		this.pollTimer = null;
		// what was typed a moment ago is kept before the portal goes
		this.draftFlush();
		if (this.pageLeaveListener) {
			document.removeEventListener('visibilitychange', this.pageLeaveListener);
			window.removeEventListener('pagehide', this.pageLeaveListener);
			this.pageLeaveListener = null;
		}
	}

	// the vaults of the account (a link: its one vault), then the vault of the place
	async load() {
		this.status = 'loading';
		if (this.isLink) {
			const result = await this.api.vaultGet('');
			runInAction(() => {
				if (result.code !== 0) {
					this.refusal = refusalOf(result);
					this.status = 'error';
					return;
				}
				const vault = result.data?.vault ?? null;
				this.vaultList = vault ? [vault] : [];
				this.refusal = refusalOf(null);
				this.status = 'ready';
				if (vault) this.vaultShow(vault);
			});
			return;
		}
		const result = await this.api.spaceGet();
		runInAction(() => {
			if (result.code !== 0) {
				this.refusal = refusalOf(result);
				this.status = 'error';
				return;
			}
			this.refusal = refusalOf(null);
			this.vaultList = result.data?.vaultList ?? [];
			this.status = 'ready';
			const wanted = this.placeWanted?.head || this.vaultId || this.lookGet('last') || '';
			const vault = this.vaultList.find((one) => one.vaultId === wanted) ?? this.vaultList[0] ?? null;
			if (vault) this.vaultShow(vault);
		});
	}

	// ---------------------------------------------------------------------- the vault

	// a vault shown: what was read of another is dropped, its tabs come back as they were left
	vaultShow(vault) {
		const isSame = vault.vaultId === this.vaultId;
		this.vault = vault;
		this.vaultId = vault.vaultId;
		this.vaultStatus = 'ready';
		if (!this.isLink) this.lookSet('last', vault.vaultId);
		if (isSame) return;
		this.move.vaultLeft();
		this.create.close();
		this.draftFlush();
		this.editTextByFileId = {};
		this.editAsk = null;
		this.dirByParent = {};
		this.openIdSet = new Set();
		this.fileById = {};
		this.entryById = {};
		this.tabList = [];
		this.tabIdActive = '';
		this.tabClosedList = [];
		this.search = { ...this.search, hitList: [], state: 'idle', message: '' };
		this.recentList = this.lookJsonGet(`recent.${vault.vaultId}`, []);
		void this.dirLoad('');
		const wanted = this.placeWanted;
		this.placeWanted = null;
		const tabsKept = this.lookJsonGet(`tab.${vault.vaultId}`, null);
		if (wanted?.fileId && (!wanted.head || wanted.head === (this.placeHead || vault.vaultId))) {
			this.tabsRestore(tabsKept, wanted.fileId);
			void this.fileOpen(wanted.fileId, { isPlaceKept: true });
		} else if (tabsKept?.tabList?.length || tabsKept?.fileIdList?.length) {
			this.tabsRestore(tabsKept, '');
			const fileId = this.fileIdActive;
			if (fileId) {
				void this.entryEnsure(fileId);
				this.placeSay(fileId, 'replace');
			}
		} else this.placeSay('', 'replace');
		void this.vaultStateRead();
	}

	// the head of the place: the vault, or (a link) what the portal says its key is
	placeHead = '';

	placeHeadSet(head) {
		this.placeHead = String(head ?? '');
	}

	vaultChoose(vaultId) {
		const vault = this.vaultList.find((one) => one.vaultId === vaultId);
		if (!vault || vaultId === this.vaultId) return;
		this.vaultShow(vault);
	}

	// the vault asked again: its scan, its agent, its keys
	async vaultStateRead({ isForced = false } = {}) {
		if (!this.vaultId || this.isStateReading) return;
		// asked often while a scan runs, seldom otherwise
		const now = Date.now();
		if (!isForced && !scanIsRunning(this.scan) && now - (this.stateReadTime ?? 0) < STATE_POLL_MS) return;
		this.stateReadTime = now;
		this.isStateReading = true;
		const vaultId = this.vaultId;
		const wasRunning = scanIsRunning(this.scan);
		const result = await this.api.vaultGet(this.isLink ? '' : vaultId);
		runInAction(() => {
			this.isStateReading = false;
			if (vaultId !== this.vaultId) return;
			if (result.code !== 0) {
				const refusal = refusalOf(result);
				if (refusal.isFinal) {
					this.refusal = refusal;
					this.status = 'error';
				}
				return;
			}
			const vault = result.data?.vault;
			if (!vault) return;
			this.vault = vault;
			// a scan that just ended changed what the folders hold: the tree is read again
			if (wasRunning && !scanIsRunning(vault.state?.scan)) void this.treeReload();
		});
	}

	stateReadTime = 0;

	async refresh() {
		this.noticeSet('');
		await Promise.all([this.vaultStateRead({ isForced: true }), this.treeReload(), this.fileIdActive ? this.entryReload(this.fileIdActive) : null]);
	}

	// ----------------------------------------------------------------------- the files

	filesKeep(fileList) {
		const added = {};
		for (const file of fileList ?? []) if (file?.fileId) added[file.fileId] = file;
		if (Object.keys(added).length > 0) this.fileById = { ...this.fileById, ...added };
	}

	// what a folder holds, a page of it: the first, or (isMore) the next
	async dirLoad(parentId, { isMore = false } = {}) {
		const vaultId = this.vaultId;
		const before = this.dirByParent[parentId];
		if (before?.state === 'loading') return;
		if (isMore && !before?.cursor) return;
		const cursor = isMore ? before.cursor : null;
		this.dirByParent = { ...this.dirByParent, [parentId]: { state: 'loading', fileList: isMore ? before.fileList : before?.fileList ?? [], cursor: isMore ? before.cursor : null, message: '' } };
		const result = await this.api.dirList(vaultId, parentId, cursor, DIR_PAGE_SIZE);
		runInAction(() => {
			if (vaultId !== this.vaultId) return;
			if (result.code !== 0) {
				this.dirByParent = { ...this.dirByParent, [parentId]: { state: 'error', fileList: isMore ? before.fileList : [], cursor: isMore ? before.cursor : null, message: refusalOf(result).text } };
				return;
			}
			const pageList = result.data?.fileList ?? [];
			this.filesKeep(pageList);
			this.dirByParent = { ...this.dirByParent, [parentId]: { state: 'ready', fileList: isMore ? [...before.fileList, ...pageList] : pageList, cursor: result.data?.cursor ?? null, message: '' } };
		});
	}

	// every folder that was read is read again (a refresh, the end of a scan)
	async treeReload() {
		const parentIdList = Object.keys(this.dirByParent).filter((parentId) => parentId === '' || this.openIdSet.has(parentId));
		this.dirByParent = Object.fromEntries(parentIdList.map((parentId) => [parentId, this.dirByParent[parentId]]));
		await Promise.all(parentIdList.map((parentId) => this.dirLoad(parentId)));
	}

	// the tree said which folders are folded now
	treeFoldedChange(foldedIdListNext) {
		const { openedList, closedList } = openChangeOf(this.treeItemList, this.openIdSet, foldedIdListNext);
		if (openedList.length === 0 && closedList.length === 0) return;
		const next = new Set(this.openIdSet);
		for (const id of closedList) next.delete(id);
		for (const id of openedList) next.add(id);
		this.openIdSet = next;
		for (const id of openedList) if (!this.dirByParent[id]) void this.dirLoad(id);
	}

	// a row of the tree opened: a file, or a row that stands for none (the rest of a folder, a retry)
	treeItemOpen(item, { isNewTab = false } = {}) {
		if (item.rowKind) {
			const row = rowIdRead(item.id);
			if (item.rowKind === ROW_MORE) void this.dirLoad(row.parentId, { isMore: true });
			if (item.rowKind === ROW_ERROR) void this.dirLoad(row.parentId);
			return;
		}
		if (item.file) void this.fileOpen(item.file.fileId, { isNewTab, file: item.file });
	}

	// the folders above the note shown opened, so the tree marks it
	async treeReveal(fileIdInput) {
		const fileId = fileIdInput || this.fileIdActive;
		const file = this.fileGet(fileId);
		if (!file) return;
		this.isLeftOpen = true;
		this.leftMode = LEFT_FILES;
		// the folders above it are read from the root down: each row read says the next
		const idList = [];
		let parentId = file.parentId ?? '';
		for (let depth = 0; parentId && depth < 64; depth++) {
			idList.unshift(parentId);
			let parent = this.fileById[parentId];
			if (!parent) {
				const result = await this.api.fileGet(this.vaultId, { fileId: parentId });
				parent = result.code === 0 ? result.data?.file : null;
				if (!parent) break;
				runInAction(() => this.filesKeep([parent]));
			}
			parentId = parent.parentId ?? '';
		}
		runInAction(() => { this.openIdSet = new Set([...this.openIdSet, ...idList]); });
		for (const id of idList) if (!this.dirByParent[id]) await this.dirLoad(id);
		runInAction(() => { this.treeFocusAsk += 1; });
	}

	// ------------------------------------------------------------------------ the tabs

	// the tabs with their histories, kept in the browser for the next visit
	tabsKeep() {
		if (!this.vaultId) return;
		this.lookJsonSet(`tab.${this.vaultId}`, { tabList: this.tabList.map(tabKeepOf), fileIdActive: this.fileIdActive });
	}

	tabsRestore(kept, fileIdWanted) {
		// fileIdList: what a visit kept before tabs had a history
		const keptList = Array.isArray(kept?.tabList) ? kept.tabList : (kept?.fileIdList ?? []);
		this.tabList = keptList.map((one) => tabRead(one, tabIdMake())).filter(Boolean).slice(0, 30);
		const active = this.tabList.find((tab) => tab.fileId === (fileIdWanted || kept?.fileIdActive)) ?? this.tabList[0];
		this.tabIdActive = active?.tabId ?? '';
	}

	tabSet(tab) {
		this.tabList = this.tabList.map((one) => (one.tabId === tab.tabId ? tab : one));
	}

	// told by the note view as it scrolls
	tabScrollSet(tabId, scrollTop) {
		if (tabId) this.scrollTopByTabId[tabId] = scrollTop;
	}

	scrollTopOf(tabId) {
		return this.scrollTopByTabId[tabId] ?? 0;
	}

	// the note of a tab shown as far down as it was read
	scrollRestore(tab, scrollTop) {
		this.scrollTopByTabId[tab.tabId] = scrollTop;
		this.scrollAsk = { tabId: tab.tabId, fileId: tab.fileId, scrollTop, ask: (this.scrollAsk?.ask ?? 0) + 1 };
	}

	// Go back, Go forward, or a step chosen in the menu of an arrow, in the tab shown.
	//   side   'back' | 'forward';   index   in the list as the menu shows it, the nearest first
	tabHistoryGo(side, index = 0, { isPlaceKept = false } = {}) {
		const tab = this.tabActive;
		if (!tab) return;
		const moved = tabJump(tab, side, index, this.scrollTopOf(tab.tabId));
		if (!moved) return;
		this.tabSet(moved.tab);
		this.scrollRestore(moved.tab, moved.step.scrollTop);
		this.tabsKeep();
		if (!isPlaceKept) this.placeSay(moved.step.fileId);
		void this.entryEnsure(moved.step.fileId).then(() => {
			const entry = this.entryById[moved.step.fileId];
			if (entry?.file) this.recentAdd(entry.file);
		});
	}

	// where the reader is, said to the address
	placeSay(fileId, historyMode = 'push') {
		this.go?.(placeBuild(this.placeHead || this.vaultId, fileId), { historyMode });
	}

	// the address changed (a link followed, Back, Forward, a reload)
	placeApply(at) {
		const place = placeRead(at);
		if (this.status !== 'ready' || !this.vaultId) {
			this.placeWanted = place;
			return;
		}
		if (!this.isLink && place.head && place.head !== this.vaultId) {
			const vault = this.vaultList.find((one) => one.vaultId === place.head);
			if (vault) {
				this.placeWanted = place;
				this.vaultShow(vault);
			}
			return;
		}
		if (!place.fileId || place.fileId === this.fileIdActive) return;
		// the browser's own Back and Forward: a step of the tab shown when it is the one just before or after
		const side = tabStepOf(this.tabActive, place.fileId);
		if (side) {
			this.tabHistoryGo(side, 0, { isPlaceKept: true });
			return;
		}
		void this.fileOpen(place.fileId, { isPlaceKept: true, isTabHoldingShown: true });
	}

	// a file shown in the tab shown, which keeps where it was to go back to (isNewTab: in a tab of its own)
	//   file                its row, when the caller has it (a row of the tree, a target of a link)
	//   isPlaceKept         the address says it already (it was followed there): nothing is said back
	//   isTabHoldingShown   a tab that shows it already is shown instead (an address opened, a reload)
	async fileOpen(fileId, { isNewTab = false, file = null, isPlaceKept = false, isTabHoldingShown = false } = {}) {
		if (!fileId) return;
		if (file) this.filesKeep([file]);
		const tabHolding = isTabHoldingShown ? this.tabList.find((tab) => tab.fileId === fileId) : null;
		if (tabHolding) {
			if (tabHolding.tabId !== this.tabIdActive) {
				this.tabIdActive = tabHolding.tabId;
				this.scrollRestore(tabHolding, this.scrollTopOf(tabHolding.tabId));
			}
		} else if (isNewTab || !this.tabActive) {
			const tab = tabMake(tabIdMake(), fileId);
			const index = this.tabList.findIndex((one) => one.tabId === this.tabIdActive);
			this.tabList = [...this.tabList.slice(0, index + 1), tab, ...this.tabList.slice(index + 1)];
			this.tabIdActive = tab.tabId;
		} else if (this.fileIdActive !== fileId) {
			const tab = this.tabActive;
			this.tabSet(tabGo(tab, fileId, this.scrollTopOf(tab.tabId)));
			this.scrollTopByTabId[tab.tabId] = 0;
		}
		this.tabsKeep();
		if (!isPlaceKept) this.placeSay(fileId);
		await this.entryEnsure(fileId);
		const entry = this.entryById[fileId];
		if (entry?.file) this.recentAdd(entry.file);
	}

	tabActivate(tabId) {
		const tab = this.tabList.find((one) => one.tabId === tabId);
		if (!tab || tabId === this.tabIdActive) return;
		this.tabIdActive = tabId;
		this.scrollRestore(tab, this.scrollTopOf(tabId));
		this.tabsKeep();
		this.placeSay(tab.fileId);
		void this.entryEnsure(tab.fileId);
	}

	tabClose(tabIdInput) {
		const tabId = tabIdInput || this.tabIdActive;
		const index = this.tabList.findIndex((one) => one.tabId === tabId);
		if (index < 0) return;
		const closed = this.tabList[index];
		// what was typed of its note and not saved stays in the browser: the note opened again has it
		if (this.dirtyIs(closed.fileId) && !this.tabList.some((one) => one.tabId !== tabId && one.fileId === closed.fileId)) {
			void this.draftKeep(closed.fileId);
			const file = this.fileGet(closed.fileId);
			this.noticeSet(`The changes of ${file ? fileTitleOf(file) : 'the note'} are not saved: they are kept in this browser, and shown when it is opened again.`);
		}
		// a closed tab is kept with its history: reopened, it goes back as it did
		this.tabClosedList = [tabKeepOf(closed), ...this.tabClosedList.filter((one) => one.fileId !== closed.fileId)].slice(0, CLOSED_COUNT_MAX);
		this.tabList = this.tabList.filter((one) => one.tabId !== tabId);
		delete this.scrollTopByTabId[tabId];
		if (tabId === this.tabIdActive) {
			const next = this.tabList[Math.min(index, this.tabList.length - 1)] ?? null;
			this.tabIdActive = next?.tabId ?? '';
			if (next) this.scrollRestore(next, this.scrollTopOf(next.tabId));
			this.placeSay(next?.fileId ?? '');
			if (next) void this.entryEnsure(next.fileId);
		}
		this.tabsKeep();
	}

	tabCloseOthers(tabId) {
		const kept = this.tabList.find((one) => one.tabId === tabId);
		if (!kept) return;
		this.tabClosedList = [...this.tabList.filter((one) => one.tabId !== tabId).map(tabKeepOf), ...this.tabClosedList].slice(0, CLOSED_COUNT_MAX);
		this.tabList = [kept];
		if (this.tabIdActive !== tabId) {
			this.tabIdActive = tabId;
			this.scrollRestore(kept, this.scrollTopOf(tabId));
			this.placeSay(kept.fileId);
		}
		this.tabsKeep();
	}

	tabStep(step) {
		if (this.tabList.length < 2) return;
		const index = this.tabList.findIndex((one) => one.tabId === this.tabIdActive);
		const next = this.tabList[(index + step + this.tabList.length) % this.tabList.length];
		this.tabActivate(next.tabId);
	}

	tabReopen() {
		const tab = tabRead(this.tabClosedList[0], tabIdMake());
		this.tabClosedList = this.tabClosedList.slice(1);
		if (!tab) return;
		const index = this.tabList.findIndex((one) => one.tabId === this.tabIdActive);
		this.tabList = [...this.tabList.slice(0, index + 1), tab, ...this.tabList.slice(index + 1)];
		this.tabIdActive = tab.tabId;
		this.tabsKeep();
		this.placeSay(tab.fileId);
		void this.entryEnsure(tab.fileId);
	}

	tabReorder(tabId, index) {
		const from = this.tabList.findIndex((one) => one.tabId === tabId);
		if (from < 0) return;
		const next = this.tabList.filter((one) => one.tabId !== tabId);
		next.splice(Math.max(0, Math.min(index, next.length)), 0, this.tabList[from]);
		this.tabList = next;
		this.tabsKeep();
	}

	// ----------------------------------------------------------------------- an entry

	entrySet(fileId, patch) {
		this.entryById = { ...this.entryById, [fileId]: { ...(this.entryById[fileId] ?? { state: 'idle', file: null, text: '', linkList: [], model: null, urlByFileId: {}, backlink: null, message: '', edit: null, linkKnown: {} }), ...patch } };
	}

	// what a tab shows of a file, read once: a note with its links, or the address of its bytes
	async entryEnsure(fileId) {
		const before = this.entryById[fileId];
		if (before && (before.state === 'ready' || before.state === 'loading')) return;
		await this.entryLoad(fileId);
	}

	entryReload(fileId) {
		return this.entryLoad(fileId);
	}

	// whether this page may have files read again from the disk at home (the owner's: not a public link)
	get isRefreshAllowed() {
		return !this.isLink && Boolean(this.vault);
	}

	// a note (or a file) read again from the disk at home, whatever was kept of it: the agent reads and
	// parses it again, and every picture and file it shows is read again, not taken from its cache
	async entryRefresh(fileId) {
		if (!fileId) return;
		if (!this.isRefreshAllowed) {
			await this.entryLoad(fileId);
			return;
		}
		const vaultId = this.vaultId;
		this.entrySet(fileId, { isRefreshing: true });
		const result = await this.api.fileRefresh(vaultId, fileId);
		if (vaultId !== this.vaultId) return;
		runInAction(() => {
			if (result.code === 0 && result.data?.file) this.filesKeep([result.data.file]);
			this.entrySet(fileId, { isRefreshing: false });
		});
		if (result.code !== 0) {
			this.noticeSet(`It was not read again from the disk at home: ${refusalOf(result).text}`, true);
			if (result.code === -3) await this.entryLoad(fileId);
			return;
		}
		await this.entryLoad(fileId, { isRefreshed: true });
		const name = this.fileGet(fileId) ? fileTitleOf(this.fileGet(fileId)) : 'The note';
		this.noticeSet(result.data?.isChanged ? `${name} was read again from the disk at home: it had changed.` : `${name} was read again from the disk at home, with its pictures and files.`);
	}

	// one picture or file an entry shows read again from the disk at home (not from the cache of the agent)
	async assetRefresh(entryFileId, fileId) {
		const entry = this.entryById[entryFileId];
		if (!entry || !fileId || !this.isRefreshAllowed) return;
		const urlByFileId = { ...entry.urlByFileId };
		delete urlByFileId[fileId];
		this.entrySet(entryFileId, { urlByFileId });
		await this.urlsLoad(entryFileId, [fileId], { isRefreshed: true });
	}

	async entryLoad(fileId, { isRefreshed = false } = {}) {
		const vaultId = this.vaultId;
		const isCurrent = () => vaultId === this.vaultId;
		this.entrySet(fileId, { state: 'loading', message: '' });
		let file = this.fileById[fileId] ?? null;
		if (!file) {
			const got = await this.api.fileGet(vaultId, { fileId });
			if (!isCurrent()) return;
			if (got.code !== 0 || !got.data?.file) {
				runInAction(() => this.entrySet(fileId, { state: 'error', message: got.code === -3 ? 'This file is not in the vault any more.' : refusalOf(got).text }));
				return;
			}
			file = got.data.file;
			runInAction(() => this.filesKeep([file]));
		}
		if (file.kind === KIND_DIR) {
			runInAction(() => this.entrySet(fileId, { state: 'error', file, message: 'This is a folder: open it in the files at the left.' }));
			return;
		}
		if (file.kind !== KIND_NOTE) {
			runInAction(() => this.entrySet(fileId, { state: 'ready', file, text: '', model: null }));
			void this.backlinkLoad(fileId);
			await this.urlsLoad(fileId, [fileId], { isRefreshed });
			return;
		}
		const result = await this.api.noteGet(vaultId, { fileId });
		if (!isCurrent()) return;
		if (result.code !== 0) {
			runInAction(() => this.entrySet(fileId, { state: 'error', file, message: refusalOf(result).text }));
			return;
		}
		let text = typeof result.data?.text === 'string' ? result.data.text : null;
		if (text === null && result.data?.textUrl) {
			try {
				const response = await fetch(result.data.textUrl);
				text = response.ok ? await response.text() : null;
			} catch {
				text = null;
			}
		}
		if (!isCurrent()) return;
		if (text === null) {
			runInAction(() => this.entrySet(fileId, { state: 'error', file: result.data?.file ?? file, message: 'The text of this note could not be read.' }));
			return;
		}
		const linkList = result.data?.linkList ?? [];
		const fileNow = result.data?.file ?? file;
		// what was typed of it and not saved (in this page, or kept in the browser by an earlier visit)
		const draft = await this.draftRead(fileId, fileNow, text);
		if (!isCurrent()) return;
		const model = noteModelBuild({ text: draft ? draft.text : text, linkList });
		runInAction(() => {
			this.filesKeep([fileNow, ...linkList.map((link) => link.dstFile).filter(Boolean)]);
			const before = this.entryById[fileId]?.edit ?? null;
			let edit = before;
			if (draft) {
				this.editTextByFileId[fileId] = draft.text;
				edit = {
					isEditing: before ? before.isEditing : this.isEditAllowed, isDirty: true, isSaving: false,
					hashBase: draft.base || fileNow.hash || '', isFound: before ? before.isFound : draft.isKept, timeMs: draft.timeMs,
					// the note on the disk is another one than the draft was typed over: a save will ask
					isBaseChanged: Boolean(draft.base && fileNow.hash && draft.base !== fileNow.hash),
				};
			} else if (before) {
				delete this.editTextByFileId[fileId];
				edit = { ...before, isDirty: false, hashBase: fileNow.hash || '', isFound: false, isBaseChanged: false };
			}
			const linkKnown = draft?.linkKnown ? { ...draft.linkKnown, ...(this.entryById[fileId]?.linkKnown ?? {}) } : this.entryById[fileId]?.linkKnown ?? {};
			this.filesKeep(Object.values(linkKnown));
			this.entrySet(fileId, { state: 'ready', file: fileNow, text, model, linkList, message: '', edit, linkKnown });
		});
		void this.backlinkLoad(fileId);
		if (model.embedFileIdList.length > 0) {
			if (isRefreshed) runInAction(() => this.entrySet(fileId, { urlByFileId: {} }));
			void this.urlsLoad(fileId, model.embedFileIdList, { isRefreshed });
		}
	}

	// the addresses of the bytes of files an entry shows: asked in parts of FILE_URL_COUNT_MAX (what one
	// request may name), side by side; each part shown as it is answered. isRefreshed: read from the
	// disk at home again, not from the cache of the agent
	async urlsLoad(fileId, fileIdList, { isRefreshed = false } = {}) {
		const vaultId = this.vaultId;
		const idList = [...new Set(fileIdList)];
		const partList = [];
		for (let index = 0; index < idList.length; index += FILE_URL_COUNT_MAX) partList.push(idList.slice(index, index + FILE_URL_COUNT_MAX));
		await Promise.all(partList.map(async (part) => {
			const result = await this.api.fileUrlGet(vaultId, part, { isRefreshed });
			runInAction(() => {
				if (vaultId !== this.vaultId || !this.entryById[fileId]) return;
				const urlByFileId = { ...this.entryById[fileId].urlByFileId };
				if (result.code !== 0) for (const id of part) urlByFileId[id] = { code: result.code, message: refusalOf(result).text };
				else for (const id of part) urlByFileId[id] = result.data?.urlByFileId?.[id] ?? { code: -3, message: 'not answered' };
				this.entrySet(fileId, { urlByFileId });
			});
		}));
	}

	// the notes that link to a file: the first page, or (isMore) the next
	async backlinkLoad(fileId, { isMore = false } = {}) {
		const vaultId = this.vaultId;
		const before = this.entryById[fileId]?.backlink;
		if (before?.state === 'loading' || (isMore && !before?.cursor)) return;
		this.entrySet(fileId, { backlink: { state: 'loading', linkList: isMore ? before.linkList : before?.linkList ?? [], cursor: null, message: '' } });
		const result = await this.api.backlinkList(vaultId, fileId, isMore ? before.cursor : null);
		runInAction(() => {
			if (vaultId !== this.vaultId || !this.entryById[fileId]) return;
			if (result.code !== 0) {
				this.entrySet(fileId, { backlink: { state: 'error', linkList: isMore ? before.linkList : [], cursor: null, message: refusalOf(result).text } });
				return;
			}
			const pageList = result.data?.linkList ?? [];
			this.filesKeep(pageList.map((link) => link.srcFile).filter(Boolean));
			this.entrySet(fileId, { backlink: { state: 'ready', linkList: isMore ? [...before.linkList, ...pageList] : pageList, cursor: result.data?.cursor ?? null, message: '' } });
		});
	}

	// the file a target as written leads to, in a note: what the service resolved it to, or what the
	// page knows of a link put since the note was saved (the autocomplete). null: it leads nowhere
	linkOfRaw(entryFileId, raw) {
		const entry = this.entryById[entryFileId];
		const link = modelLinkGet(entry?.model, raw);
		if (link?.dst) return link;
		const known = entry?.linkKnown?.[rawKeyOf(raw)];
		if (known) return { raw: String(raw ?? ''), dst: known.fileId, dstFile: known, linkKind: 'wiki' };
		return link ?? null;
	}

	// a link put into a note by the page itself (the autocomplete): its file is known before the
	// service resolves it at the next save
	linkKnownAdd(entryFileId, raw, file) {
		const entry = this.entryById[entryFileId];
		if (!entry || !file?.fileId) return;
		this.filesKeep([file]);
		const row = { fileId: file.fileId, path: file.path, name: file.name, kind: file.kind, ext: file.ext, parentId: file.parentId ?? '', size: file.size ?? 0 };
		this.entrySet(entryFileId, { linkKnown: { ...entry.linkKnown, [rawKeyOf(raw)]: row } });
	}

	// the names in the page of the links of a note that lead somewhere (data-vault-key): what gives
	// such a link its look (VaultNote.jsx writes the rule)
	resolvedKeyListOf(entryFileId) {
		const entry = this.entryById[entryFileId];
		if (!entry?.model) return [];
		const rawList = [...entry.model.resolvedRawList, ...Object.keys(entry.linkKnown ?? {})];
		return [...new Set(rawList.map((raw) => vaultKeyOf(entryFileId, raw)))];
	}

	// a link of a note followed by its target as written (a press on it in the text)
	linkFollowRaw(entryFileId, raw, { isNewTab = false } = {}) {
		const read = wikiTargetRead(raw);
		this.linkFollow({ raw: read.raw, heading: read.heading, link: this.linkOfRaw(entryFileId, raw) }, { isNewTab });
	}

	// a picture or a file a note shows in place and the service has not been asked for yet (shown by
	// a link put since the note was saved): asked once
	embedEnsure(entryFileId, fileId) {
		const entry = this.entryById[entryFileId];
		if (!entry || !fileId || entry.urlByFileId?.[fileId] || this.embedAskedSet.has(`${entryFileId}/${fileId}`)) return;
		this.embedAskedSet.add(`${entryFileId}/${fileId}`);
		void this.urlsLoad(entryFileId, [fileId]);
	}

	embedAskedSet = new Set();

	// a link of a note followed: what the service resolved it to, or said that it leads nowhere
	linkFollow(linkRender, { isNewTab = false } = {}) {
		const file = linkRender?.link?.dstFile ?? (linkRender?.link?.dst ? this.fileGet(linkRender.link.dst) : null);
		const fileId = file?.fileId ?? linkRender?.link?.dst ?? '';
		if (!fileId) {
			this.noticeSet(`"${linkRender?.raw ?? ''}" is not in this vault: the link leads nowhere yet.`, true);
			return;
		}
		if (file?.kind === KIND_DIR) {
			void this.treeReveal(fileId);
			return;
		}
		void this.fileOpen(fileId, { isNewTab, file }).then(() => {
			if (linkRender.heading) this.headingShowByText(fileId, linkRender.heading);
		});
	}

	// a place of the text of a note asked to be shown (where a footnote is written): { fileId, pos, ask }
	posAsk = null;

	posShow(fileId, pos) {
		this.posAsk = { fileId, pos, ask: (this.posAsk?.ask ?? 0) + 1 };
	}

	// what was asked to be shown was shown: it is not shown again when its note is drawn anew
	askTake() {
		this.headingAsk = null;
		this.posAsk = null;
	}

	headingShow(fileId, index) {
		this.headingAsk = { fileId, index, ask: (this.headingAsk?.ask ?? 0) + 1 };
	}

	headingShowByText(fileId, heading) {
		const want = String(heading).trim().toLowerCase();
		const found = (this.entryById[fileId]?.model?.outlineList ?? []).find((one) => one.text.toLowerCase() === want);
		if (found) this.headingShow(fileId, found.index);
	}

	// ------------------------------------------------------------------------- recent

	recentAdd(file) {
		if (!file?.fileId || file.kind === KIND_DIR) return;
		const row = { fileId: file.fileId, path: file.path, name: file.name, kind: file.kind, ext: file.ext };
		this.recentList = [row, ...this.recentList.filter((one) => one.fileId !== file.fileId)].slice(0, RECENT_COUNT_MAX);
		this.lookJsonSet(`recent.${this.vaultId}`, this.recentList);
	}

	// ---------------------------------------------------------------- the Quick Switcher

	switcherOpen() {
		this.switcher = { isOpen: true, query: '', hitList: this.recentHitList, index: 0, state: 'idle', source: '', message: '' };
	}

	switcherClose() {
		clearTimeout(this.switcherTimer);
		this.switcherSeq += 1;
		this.switcher = { ...this.switcher, isOpen: false };
	}

	get recentHitList() {
		return this.recentList.filter((one) => one.fileId !== this.fileIdActive).map((file) => ({ file, markList: [] }));
	}

	// what is typed: asked a moment after the last key, and only the answer of the latest asking is kept
	switcherQuerySet(query) {
		clearTimeout(this.switcherTimer);
		const seq = ++this.switcherSeq;
		const text = String(query ?? '');
		if (!text.trim()) {
			this.switcher = { ...this.switcher, query: text, hitList: this.recentHitList, index: 0, state: 'idle', source: '', message: '' };
			return;
		}
		this.switcher = { ...this.switcher, query: text, state: 'loading' };
		this.switcherTimer = setTimeout(async () => {
			const found = await this.fileFind(text);
			runInAction(() => {
				if (seq !== this.switcherSeq || !this.switcher.isOpen) return;
				if (found.code !== 0) {
					this.switcher = { ...this.switcher, hitList: [], index: 0, state: 'error', message: found.message };
					return;
				}
				this.switcher = { ...this.switcher, hitList: found.hitList, index: 0, state: 'ready', source: found.source, message: '' };
			});
		}, SWITCHER_DEBOUNCE_MS);
	}

	// THE ONE FINDING of a note or a file by a part of its path: what the Quick Switcher lists, and
	// what the autocomplete of a link lists while "[[" is typed in a note.
	//   nothing typed   the notes and files opened lately
	//   something       what holds it in its path (the agent's search: "a/b" finds aa/bb); while the
	//                   agent is away, paths that begin with it (source: table)
	// answers { code, hitList: [{ file, markList }], source: recent | agent | table, message }
	async fileFind(queryInput) {
		const query = String(queryInput ?? '').trim();
		if (!query) return { code: 0, hitList: this.recentHitList, source: 'recent', message: '' };
		const vaultId = this.vaultId;
		const result = await this.api.fileSearch(vaultId, query, SEARCH_PATH, SWITCHER_LIMIT);
		if (result.code !== 0) return { code: result.code, hitList: [], source: '', message: refusalOf(result).text };
		const hitList = (result.data?.hitList ?? []).filter((hit) => hit?.file && hit.file.kind !== KIND_DIR);
		runInAction(() => { if (vaultId === this.vaultId) this.filesKeep(hitList.map((hit) => hit.file)); });
		return { code: 0, hitList, source: String(result.data?.source ?? ''), message: '' };
	}

	switcherStep(step) {
		const count = this.switcher.hitList.length;
		if (count === 0) return;
		this.switcher = { ...this.switcher, index: (this.switcher.index + step + count) % count };
	}

	switcherIndexSet(index) {
		if (index !== this.switcher.index) this.switcher = { ...this.switcher, index };
	}

	switcherChoose(indexInput, { isNewTab = false } = {}) {
		const hit = this.switcher.hitList[indexInput ?? this.switcher.index];
		if (!hit) return;
		this.switcherClose();
		void this.fileOpen(hit.file.fileId, { isNewTab, file: hit.file });
	}

	// ------------------------------------------------------------------------ search

	searchShow() {
		this.isLeftOpen = true;
		this.leftMode = LEFT_SEARCH;
		this.searchFocusAsk += 1;
	}

	leftModeSet(mode) {
		this.leftMode = mode;
		this.isLeftOpen = true;
	}

	searchModeSet(mode) {
		if (mode === this.search.mode) return;
		this.search = { ...this.search, mode };
		this.searchRun(0);
	}

	searchQuerySet(query) {
		this.search = { ...this.search, query: String(query ?? '') };
		this.searchRun(SEARCH_DEBOUNCE_MS);
	}

	searchRun(delay = 0) {
		clearTimeout(this.searchTimer);
		const seq = ++this.searchSeq;
		const { query, mode } = this.search;
		if (!query.trim()) {
			this.search = { ...this.search, hitList: [], state: 'idle', source: '', message: '', isMore: false };
			return;
		}
		this.search = { ...this.search, state: 'loading' };
		this.searchTimer = setTimeout(async () => {
			const result = await this.api.fileSearch(this.vaultId, query.trim(), mode, SEARCH_LIMIT);
			runInAction(() => {
				if (seq !== this.searchSeq) return;
				if (result.code !== 0) {
					this.search = { ...this.search, hitList: [], state: 'error', message: refusalOf(result).text, isMore: false };
					return;
				}
				const hitList = (result.data?.hitList ?? []).filter((hit) => hit?.file);
				this.filesKeep(hitList.map((hit) => hit.file));
				this.search = { ...this.search, hitList, state: 'ready', source: String(result.data?.source ?? ''), message: '', isMore: result.data?.isMore === true };
			});
		}, delay);
	}

	// ----------------------------------------------------------------------- the panels

	leftToggle() {
		this.isLeftOpen = !this.isLeftOpen;
		this.lookSave();
	}

	rightToggle() {
		this.isRightOpen = !this.isRightOpen;
		this.lookSave();
	}

	sideModeSet(mode) {
		this.sideMode = mode;
		this.isRightOpen = true;
		this.lookSave();
	}

	leftWidthSet(width) {
		this.leftWidth = width;
		this.lookSave();
	}

	rightWidthSet(width) {
		this.rightWidth = width;
		this.lookSave();
	}

	noticeSet(text, isError = false) {
		this.notice = { text: String(text ?? ''), isError };
	}

	// -------------------------------------------------------------------------- moving

	// the dialog of moving or renaming a file (the key, the bar of a tab, the menu of the tree)
	moveOpen(fileId) {
		if (!this.isMoveAllowed) {
			this.noticeSet(this.moveWhy, true);
			return;
		}
		if (!fileId) {
			this.noticeSet('Open a note or a file first: it is what is moved.', true);
			return;
		}
		this.move.open(fileId);
	}

	// a move ended: its file read again where it is now, the folders it left and went to, the notes
	// whose links were written, its backlinks; the status line says how it went
	async moveFollow(job) {
		if (!job || job.vaultId !== this.vaultId) return;
		const move = job.move ?? {};
		if (move.state === MOVE_FAILED) {
			this.noticeSet(`Not moved: ${move.message || 'the agent said no more'}.`, true);
		} else {
			const failedCount = (move.linkList ?? []).filter((one) => one.state === 'failed').length;
			this.noticeSet(`Moved to ${move.pathNew || job.pathNew}${failedCount ? `; ${failedCount} link${failedCount === 1 ? '' : 's'} could not be written` : ''}.`, failedCount > 0);
		}
		const got = await this.api.fileGet(this.vaultId, { fileId: job.fileId });
		if (got.code === 0 && got.data?.file) {
			runInAction(() => {
				const file = got.data.file;
				this.filesKeep([file]);
				this.recentList = this.recentList.map((one) => (one.fileId === file.fileId ? { ...one, path: file.path, name: file.name } : one));
			});
		}
		await this.treeReload();
		const changedIdSet = new Set([job.fileId, ...(move.linkList ?? []).filter((one) => one.state === LINK_DONE).map((one) => one.src)]);
		for (const fileId of Object.keys(this.entryById)) if (changedIdSet.has(fileId)) void this.entryReload(fileId);
		void this.vaultStateRead({ isForced: true });
		if (job.fileId === this.fileIdActive) void this.treeReveal(job.fileId);
	}

	// ------------------------------------------------------------------------- editing

	// the text of a note as it is shown: as it is typed when it was changed here, else as it was read
	textShownOf(fileId) {
		return this.editTextByFileId[fileId] ?? this.entryById[fileId]?.text ?? '';
	}

	dirtyIs(fileId) {
		return this.entryById[fileId]?.edit?.isDirty === true;
	}

	editIs(fileId) {
		return this.entryById[fileId]?.edit?.isEditing === true && this.isEditAllowed;
	}

	editSet(fileId, patch) {
		const entry = this.entryById[fileId];
		if (!entry) return;
		const before = entry.edit ?? { isEditing: false, isDirty: false, isSaving: false, hashBase: entry.file?.hash || '', isFound: false, timeMs: 0, isBaseChanged: false };
		this.entrySet(fileId, { edit: { ...before, ...patch } });
	}

	// Reading | Editing of the note of a tab
	editModeSet(fileId, isEditing) {
		const entry = this.entryById[fileId];
		if (!entry || entry.state !== 'ready' || entry.file?.kind !== KIND_NOTE) return;
		if (isEditing && !this.isEditAllowed) {
			this.noticeSet(this.editWhy, true);
			return;
		}
		this.editSet(fileId, { isEditing: Boolean(isEditing) });
	}

	editToggle(fileIdInput) {
		const fileId = fileIdInput || this.fileIdActive;
		if (fileId) this.editModeSet(fileId, !this.editIs(fileId));
	}

	// what the editor reports as it is typed. nothing observed changes with a key but the first one
	// that makes the note differ from what was read (and the one that makes it the same again)
	editTextSet(fileId, textInput) {
		const entry = this.entryById[fileId];
		if (!entry || entry.state !== 'ready') return;
		const text = String(textInput ?? '');
		const isDirty = !textIsSame(text, entry.text);
		if (isDirty) this.editTextByFileId[fileId] = text;
		else delete this.editTextByFileId[fileId];
		if (isDirty !== (entry.edit?.isDirty === true)) this.editSet(fileId, { isDirty, ...(isDirty ? {} : { isFound: false, isBaseChanged: false }) });
		// kept in the browser a moment after the last key; the outline follows the same way
		clearTimeout(this.draftTimerByFileId[fileId]);
		this.draftTimerByFileId[fileId] = setTimeout(() => { void this.draftKeep(fileId); }, DRAFT_KEEP_MS);
		clearTimeout(this.modelTimerByFileId[fileId]);
		this.modelTimerByFileId[fileId] = setTimeout(() => this.modelRefresh(fileId), MODEL_REFRESH_MS);
	}

	// the outline and the links of a note read again from its text as it is shown
	modelRefresh(fileId) {
		const entry = this.entryById[fileId];
		if (!entry || entry.state !== 'ready' || entry.file?.kind !== KIND_NOTE) return;
		this.entrySet(fileId, { model: noteModelBuild({ text: this.textShownOf(fileId), linkList: entry.linkList }) });
	}

	draftKeyGet(fileId) {
		return draftKeyOf(this.draftScope, this.vaultId, fileId);
	}

	// what is typed of a note kept in the browser, or taken out of it once the note is as it was read
	async draftKeep(fileId) {
		clearTimeout(this.draftTimerByFileId[fileId]);
		delete this.draftTimerByFileId[fileId];
		const entry = this.entryById[fileId];
		if (!this.draftKeeper || !entry) return;
		const text = this.editTextByFileId[fileId];
		try {
			if (text === undefined) await this.draftKeeper.remove(this.draftKeyGet(fileId));
			else {
				// with the draft: where the note lies (said when drafts are listed), and where the links put
				// by the autocomplete lead, so a draft found again draws them as it did
				await this.draftKeeper.set(this.draftKeyGet(fileId), { text, base: entry.edit?.hashBase || entry.file?.hash || '', extra: { path: entry.file?.path ?? '', linkKnown: entry.linkKnown ?? {} } });
			}
		} catch {
			// a browser that keeps nothing: the draft lives as long as the page
		}
	}

	// every draft still waiting for its moment is kept now (the page is hidden or left, a vault is left)
	draftFlush() {
		for (const fileId of Object.keys(this.draftTimerByFileId)) void this.draftKeep(fileId);
	}

	// what was typed of a note and not saved, when the note is read: in this page, else kept in the
	// browser by an earlier visit (isKept). null: nothing, or the same text as the note holds
	async draftRead(fileId, file, text) {
		const typed = this.editTextByFileId[fileId];
		if (typed !== undefined) {
			if (!textIsSame(typed, text)) return { text: typed, base: this.entryById[fileId]?.edit?.hashBase || '', timeMs: Date.now(), isKept: false };
			delete this.editTextByFileId[fileId];
		}
		if (!this.draftKeeper) return null;
		let draft = null;
		try {
			draft = await this.draftKeeper.get(this.draftKeyGet(fileId));
		} catch {
			draft = null;
		}
		if (!draft || typeof draft.text !== 'string') return null;
		if (textIsSame(draft.text, text)) {
			void Promise.resolve(this.draftKeeper.remove(this.draftKeyGet(fileId))).catch(() => {});
			return null;
		}
		const linkKnown = draft.extra?.linkKnown && typeof draft.extra.linkKnown === 'object' ? draft.extra.linkKnown : {};
		return { text: draft.text, base: String(draft.base ?? ''), timeMs: Number(draft.timeMs) || 0, isKept: true, linkKnown };
	}

	// the note written as it is typed (noteWrite): with the hash of the note as it was read, so a
	// note changed on the disk since is not written over without asking (isForced: it is)
	async editSave(fileIdInput, { isForced = false } = {}) {
		const fileId = fileIdInput || this.fileIdActive;
		const entry = this.entryById[fileId];
		if (!entry || entry.state !== 'ready' || entry.file?.kind !== KIND_NOTE) return;
		if (!this.isEditAllowed) {
			this.noticeSet(this.editWhy, true);
			return;
		}
		if (entry.edit?.isSaving) return;
		if (!this.dirtyIs(fileId) && !isForced) {
			this.noticeSet(`${fileTitleOf(entry.file)} has no change to save.`);
			return;
		}
		const vaultId = this.vaultId;
		const text = this.textShownOf(fileId);
		const hashBase = entry.edit?.hashBase || entry.file?.hash || '';
		this.editSet(fileId, { isSaving: true });
		const result = await this.api.noteWrite(vaultId, { fileId, text, hashBase, isForced });
		if (vaultId !== this.vaultId) return;
		if (result.code !== 0) {
			const refusal = saveRefusalOf(result);
			runInAction(() => {
				this.editSet(fileId, { isSaving: false });
				if (refusal.kind === SAVE_CONFLICT) this.conflictOpen(fileId, result.data?.file ?? null);
				this.noticeSet(refusal.text, true);
			});
			return;
		}
		const file = result.data?.file ?? entry.file;
		const linkList = result.data?.linkList ?? entry.linkList;
		// what was typed while the save was on its way stays a change not saved
		const textNow = this.textShownOf(fileId);
		const isDirty = !textIsSame(textNow, text);
		runInAction(() => {
			if (!isDirty) delete this.editTextByFileId[fileId];
			this.filesKeep([file, ...linkList.map((link) => link.dstFile).filter(Boolean)]);
			const model = noteModelBuild({ text: textNow, linkList });
			this.entrySet(fileId, { file, text, linkList, model, linkKnown: {} });
			this.editSet(fileId, { isSaving: false, isDirty, hashBase: file.hash || '', isFound: false, isBaseChanged: false, timeMs: 0 });
			if (this.editAsk?.fileId === fileId) this.editAsk = null;
			this.noticeSet(result.data?.message ? `${fileTitleOf(file)} is saved. ${result.data.message}` : `${fileTitleOf(file)} is saved.`);
			const idList = model.embedFileIdList.filter((id) => !this.entryById[fileId]?.urlByFileId?.[id]);
			if (idList.length > 0) void this.urlsLoad(fileId, idList);
		});
		void this.draftKeep(fileId);
		void this.backlinkLoad(fileId);
	}

	// giving up what was typed: asked first (an app dialog), then done
	editDiscardAsk(fileIdInput) {
		const fileId = fileIdInput || this.fileIdActive;
		if (!fileId || !this.dirtyIs(fileId)) return;
		this.editAsk = { kind: 'discard', fileId };
	}

	editAskClose() {
		this.editAsk = null;
	}

	editDiscard(fileId) {
		const entry = this.entryById[fileId];
		if (!entry) return;
		delete this.editTextByFileId[fileId];
		clearTimeout(this.modelTimerByFileId[fileId]);
		this.entrySet(fileId, { model: noteModelBuild({ text: entry.text, linkList: entry.linkList }), linkKnown: {} });
		this.editSet(fileId, { isDirty: false, isFound: false, isBaseChanged: false, hashBase: entry.file?.hash || '', discardCount: (entry.edit?.discardCount ?? 0) + 1 });
		if (this.editAsk?.fileId === fileId) this.editAsk = null;
		void this.draftKeep(fileId);
		this.noticeSet(`The changes of ${fileTitleOf(entry.file)} were given up: it is as it was saved.`);
	}

	// the note on the disk is another one than the page read: both are shown, and the person chooses
	// (conflictKeepMine: written over it; conflictTakeTheirs: what was typed given up)
	conflictOpen(fileId, fileNow) {
		this.editAsk = { kind: 'conflict', fileId, file: fileNow, textTheirs: null, state: 'loading', message: '' };
		void this.conflictTheirsLoad(fileId);
	}

	async conflictTheirsLoad(fileId) {
		const vaultId = this.vaultId;
		const result = await this.api.noteGet(vaultId, { fileId });
		let text = typeof result.data?.text === 'string' ? result.data.text : null;
		if (result.code === 0 && text === null && result.data?.textUrl) {
			try {
				const response = await fetch(result.data.textUrl);
				text = response.ok ? await response.text() : null;
			} catch {
				text = null;
			}
		}
		runInAction(() => {
			if (this.editAsk?.kind !== 'conflict' || this.editAsk.fileId !== fileId) return;
			if (result.code !== 0 || text === null) {
				this.editAsk = { ...this.editAsk, state: 'error', message: result.code !== 0 ? refusalOf(result).text : 'The note as it is on the disk now could not be read.' };
				return;
			}
			this.editAsk = { ...this.editAsk, state: 'ready', textTheirs: text, file: result.data?.file ?? this.editAsk.file, linkList: result.data?.linkList ?? [] };
		});
	}

	// the conflict asked about again, for a note whose draft was typed over another note than the disk holds
	conflictAsk(fileIdInput) {
		const fileId = fileIdInput || this.fileIdActive;
		const entry = this.entryById[fileId];
		if (entry) this.conflictOpen(fileId, entry.file);
	}

	async conflictKeepMine() {
		const ask = this.editAsk;
		if (ask?.kind !== 'conflict') return;
		await this.editSave(ask.fileId, { isForced: true });
	}

	conflictTakeTheirs() {
		const ask = this.editAsk;
		if (ask?.kind !== 'conflict') return;
		const { fileId } = ask;
		delete this.editTextByFileId[fileId];
		this.editAsk = null;
		void this.draftKeep(fileId);
		const entry = this.entryById[fileId];
		if (entry) this.editSet(fileId, { isDirty: false, isFound: false, isBaseChanged: false, discardCount: (entry.edit?.discardCount ?? 0) + 1 });
		void this.entryLoad(fileId).then(() => this.noticeSet('The note is as it is on the disk at home now: what was typed here was given up.'));
	}

	// ----------------------------------------------------------------- making a note, a folder

	// the dialog of a new note or a new folder, in a folder (a row of the tree; else where the note shown lies)
	createOpen(kind, parentIdInput) {
		if (!this.isEditAllowed) {
			this.noticeSet(this.editWhy, true);
			return;
		}
		let folderPath = '';
		if (parentIdInput !== undefined) folderPath = parentIdInput ? this.fileGet(parentIdInput)?.path ?? '' : '';
		else {
			const file = this.fileGet(this.fileIdActive);
			folderPath = file ? (file.path.includes('/') ? file.path.slice(0, file.path.lastIndexOf('/')) : '') : '';
		}
		this.create.open(kind, folderPath);
	}

	// a note or a folder was made: the folders it lies in read again and opened, a note opened to be written
	async createFollow({ kind, file, folderNewList = [] }) {
		if (!file) return;
		this.filesKeep([file, ...folderNewList]);
		this.noticeSet(kind === 'note' ? `${fileTitleOf(file)} was made.` : `The folder ${file.path}/ was made.`);
		await this.treeReload();
		if (kind === 'note') {
			await this.fileOpen(file.fileId, { file });
			runInAction(() => this.editModeSet(file.fileId, true));
		}
		void this.treeReveal(file.fileId);
		void this.vaultStateRead({ isForced: true });
	}

	// --------------------------------------------------------------------------- keys

	// a key pressed in the window: the command it runs, when it is one. a key without ctrl, alt or
	// meta is the text's own while a field has the keyboard
	//   isTextFocused   a field has the keyboard
	//   isNoteTyped     the note being edited has it: there, on a Mac, a key with Option alone is the
	//                   text's (it types a letter, or moves by a word), as a key without a modifier is
	keyDown(event, { isTextFocused = false, isNoteTyped = false, isMac = false } = {}) {
		// the dialog of a move has the keyboard
		if (event.defaultPrevented || this.hotkeyDraft || this.move.dialog || this.create.dialog || this.editAsk) return false;
		const key = keyOfEvent(event);
		if (!key) return false;
		if (isTextFocused && !keyHasModifier(key)) return false;
		if (isNoteTyped && isMac && keyIsOptionOnly(key)) return false;
		const commandId = this.commandByKey[key];
		if (!commandId) return false;
		event.preventDefault();
		event.stopPropagation();
		this.commandRun(commandId);
		return true;
	}

	commandRun(id) {
		const fileId = this.fileIdActive;
		switch (id) {
			case 'quickSwitcher': return this.switcher.isOpen ? this.switcherClose() : this.switcherOpen();
			case 'search': return this.searchShow();
			case 'navBack': return this.tabHistoryGo('back');
			case 'navForward': return this.tabHistoryGo('forward');
			case 'treeReveal': return void this.treeReveal();
			case 'treeFocus': {
				this.isLeftOpen = true;
				this.leftMode = LEFT_FILES;
				this.treeFocusAsk += 1;
				return undefined;
			}
			case 'tabClose': return this.tabClose();
			case 'tabNext': return this.tabStep(1);
			case 'tabPrevious': return this.tabStep(-1);
			case 'tabReopen': return this.tabReopen();
			case 'sideLeftToggle': return this.leftToggle();
			case 'sideRightToggle': return this.rightToggle();
			case 'sideBacklink': return this.sideModeSet(SIDE_BACKLINK);
			case 'sideOutgoing': return this.sideModeSet(SIDE_OUTGOING);
			case 'sideOutline': return this.sideModeSet(SIDE_OUTLINE);
			case 'noteReload': return fileId ? void this.entryRefresh(fileId) : undefined;
			case 'notePathCopy': {
				const file = this.fileGet(fileId);
				if (!file) return undefined;
				void Promise.resolve(this.clipboardWrite(file.path)).then(() => this.noticeSet(`Copied: ${filePathShownOf(file)}`), () => this.noticeSet('The path could not be copied.', true));
				return undefined;
			}
			case 'hotkeyOpen': return this.hotkeyOpen();
			case 'fileMove': return this.moveOpen(fileId);
			case 'noteEditToggle': return this.editToggle(fileId);
			case 'noteSave': return fileId ? void this.editSave(fileId) : undefined;
			case 'noteDiscard': return this.editDiscardAsk(fileId);
			case 'noteNew': return this.createOpen('note');
			case 'folderNew': return this.createOpen('folder');
			default: return undefined;
		}
	}

	get commandList() {
		return COMMAND_LIST;
	}

	hotkeyOpen() {
		this.hotkeyDraft = { ...this.keyListByCommand };
		this.hotkeyState = { isSaving: false, message: '' };
	}

	hotkeyClose() {
		this.hotkeyDraft = null;
	}

	hotkeyKeySet(id, index, key) {
		if (!this.hotkeyDraft) return;
		this.hotkeyDraft = keyListByCommandSet(this.hotkeyDraft, id, index, key);
	}

	hotkeyReset() {
		this.hotkeyDraft = keyListByCommandBuild({});
	}

	get isHotkeyDirty() {
		if (!this.hotkeyDraft) return false;
		return JSON.stringify(overrideOf(this.hotkeyDraft)) !== JSON.stringify(overrideOf(this.keyListByCommand));
	}

	// the keys kept with the vault (its setting hotkey), written once
	async hotkeySave() {
		if (!this.hotkeyDraft || !this.isHotkeyWritable) return;
		const override = overrideRead(overrideOf(this.hotkeyDraft));
		this.hotkeyState = { isSaving: true, message: '' };
		const result = await this.api.vaultSettingSet(this.vaultId, { hotkey: override });
		runInAction(() => {
			if (result.code !== 0) {
				this.hotkeyState = { isSaving: false, message: refusalOf(result).text };
				return;
			}
			const vault = result.data?.vault;
			this.vault = vault ? { ...this.vault, ...vault, state: vault.state ?? this.vault?.state, isAgentOnline: vault.isAgentOnline ?? this.vault?.isAgentOnline } : { ...this.vault, setting: { ...(this.vault?.setting ?? {}), hotkey: override } };
			this.hotkeyState = { isSaving: false, message: '' };
			this.hotkeyDraft = null;
			this.noticeSet('The keys are kept with the vault.');
		});
	}

	// ------------------------------------------------------- the looks of the reader

	lookGet(name) {
		try {
			return this.storage?.getItem(`${STORAGE_PREFIX}.${name}`) ?? '';
		} catch {
			return '';
		}
	}

	lookSet(name, value) {
		try {
			this.storage?.setItem(`${STORAGE_PREFIX}.${name}`, String(value));
		} catch {
			// a storage that is closed: the look lives as long as the page
		}
	}

	lookJsonGet(name, fallback) {
		try {
			const text = this.lookGet(name);
			return text ? JSON.parse(text) : fallback;
		} catch {
			return fallback;
		}
	}

	lookJsonSet(name, value) {
		// a link leaves nothing in the browser of whoever holds it but the widths of its panels
		if (this.isLink && name !== 'look') return;
		this.lookSet(name, JSON.stringify(value));
	}

	lookRead() {
		const look = this.lookJsonGet('look', {});
		if (typeof look.isLeftOpen === 'boolean') this.isLeftOpen = look.isLeftOpen;
		if (typeof look.isRightOpen === 'boolean') this.isRightOpen = look.isRightOpen;
		if (Number(look.leftWidth) > 0) this.leftWidth = Number(look.leftWidth);
		if (Number(look.rightWidth) > 0) this.rightWidth = Number(look.rightWidth);
		if ([SIDE_BACKLINK, SIDE_OUTGOING, SIDE_OUTLINE].includes(look.sideMode)) this.sideMode = look.sideMode;
	}

	lookSave() {
		this.lookJsonSet('look', { isLeftOpen: this.isLeftOpen, isRightOpen: this.isRightOpen, leftWidth: this.leftWidth, rightWidth: this.rightWidth, sideMode: this.sideMode });
	}
}

