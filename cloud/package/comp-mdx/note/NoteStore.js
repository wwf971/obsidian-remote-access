import { makeAutoObservable, observable, runInAction } from 'mobx';
import { rankBetween, rankMove } from '@wwf971/react-comp-misc/mui/rank.js';
import {
	KIND_ASSET, KIND_NOTE, KIND_REL, KIND_TOPIC, KIND_VAULT, ORDER_RANK, ORDER_TIME, REL_COLLECT, REL_CONTAIN, REL_REFER, ROLE_ASSET_TRASH, ROLE_TRASH, STATE_LIVE,
	edgeDataPatchOf, jsonObjectRead, jsonTextOf, nameDefaultGet, orderOf, refusalOf,
} from './note-format.js';
import { PLACE_NOTE, PLACE_TOPIC, placeBuild, placeRead } from './note-nav.js';
import { assetDroppedListGet, assetIdListOf, nodeHrefRead, referListOf } from './note-refer.js';
import { ASSET_URL_COUNT_MAX, NODE_LIST_COUNT_MAX } from './web-note-api.js';

// The state of the portals of web-note (../../doc/README.md#the-stores): the vaults of the account,
// the vault open, where one is in it (a topic, in one of the views), the notes open in tabs with
// what was typed and not saved, the dialogs, the trash, the graph, the components of the vault.
// The components draw it and say what the person did; nothing is kept in a component.
//
//   new NoteStore({ api, draftKeeper, draftScope })
//     api           webNoteApiBuild(transport): the account's, or a link's (the portal Shared)
//     draftKeeper   the draft keeper of the editor: what is typed and not saved, kept in the browser
//     draftScope    a word that keeps the drafts of an account apart from those of a link
//
// START READING AT: load (the vaults), vaultOpen (one vault), topicOpen (where one is), noteOpen and
// entryRead (a note in a tab), draftSet and noteSave (editing), then the changes (nodeCreate,
// nodeMove, nodeRemove, edge*), each of which asks the service and reads again what it touched.

export const VIEW_EXPLORER = 'explorer';
export const VIEW_GRAPH = 'graph';
// a tab shows a note, or the browser of topics at a topic of its own (the view chosen walks it):
//   { tabId: 'n:{noteId}', noteId }      { tabId: 'b:{n}', kind: 'browse', topicId }
export const TAB_KIND_BROWSE = 'browse';
export const LEFT_WIDTH_DEFAULT = 260;

export const DIALOG_CREATE = 'create';
export const DIALOG_MOVE = 'move';
export const DIALOG_REMOVE = 'remove';
export const DIALOG_REL = 'rel';
export const DIALOG_EDGE = 'edge';
export const DIALOG_EDGE_DATA = 'edgeData';
export const DIALOG_META = 'meta';
export const DIALOG_NOTE_META = 'noteMeta';
export const DIALOG_SETTING = 'setting';
export const DIALOG_CONFLICT = 'conflict';
export const DIALOG_TRASH = 'trash';
export const DIALOG_VAULT_REMOVE = 'vaultRemove';
export const DIALOG_PICK = 'pick';
export const DIALOG_AS_OF = 'asOf';
export const DIALOG_TIME = 'time';
export const DIALOG_PICTURE_REMOVE = 'pictureRemove';

const UI_KEY = 'web-note.ui';
const DRAFT_KEEP_MS = 400;
const TREE_DEPTH = 6;
const LIST_LIMIT = 200;
const SEARCH_LIMIT = 30;
const SEARCH_WAIT_MS = 160;

function uiRead() {
	try {
		return JSON.parse(globalThis.localStorage?.getItem(UI_KEY) ?? '{}') ?? {};
	} catch {
		return {};
	}
}

function uiWrite(patch) {
	try {
		globalThis.localStorage?.setItem(UI_KEY, JSON.stringify({ ...uiRead(), ...patch }));
	} catch {
		// a browser that keeps nothing: the looks are those of this visit
	}
}

const entryNew = (noteId) => ({
	noteId, state: 'loading', message: '', node: null, text: '', outList: [], inList: [],
	isEditing: false, draft: null, isDraftFound: false, isSaving: false, saveMessage: '',
	assetAskList: [], versionShown: null, access: null,
});

// the event of the last change of a node: a new version, or a save in place (a node of before: its version's)
export const seqEditOf = (node) => Number(node?.seqEdit ?? node?.seq ?? 0);

export class NoteStore {
	status = 'idle';
	refusal = { text: '', isFinal: false };
	vaultList = [];
	describe = null;
	vaultId = '';
	vault = null;
	relList = [];
	seq = 0;
	notice = { text: '', isError: false };
	busy = '';

	view = VIEW_EXPLORER;
	topicId = '';
	pathList = [];
	tree = { state: 'idle', root: null };
	treeFoldedIdList = [];
	topic = { state: 'idle', message: '', node: null, itemList: [], collectList: [], outList: [], inList: [] };
	tabList = [];
	// '' while no tab is open
	tabIdActive = '';
	// the browser tab last shown: a topic chosen while a note is shown goes there
	browseTabIdLast = '';
	browseTabCount = 0;
	// the answer the editor waits for, while the question of a picture's Remove is open
	pictureRemoveWait = null;
	entryById = {};
	nodeInfoById = {};
	about = { nodeId: '', part: '', state: 'idle', versionList: [], eventList: [] };

	// the lines of what a text names (REFER) are many: they are drawn when their chip is pressed
	graph = { state: 'idle', message: '', depth: 2, relIdOffList: [REL_REFER], isNoteIncluded: true, nodeList: [], edgeList: [], isMore: false, selectedId: '', centerId: '' };
	trash = { state: 'idle', message: '', itemList: [], retainDay: 30 };
	quick = { isOpen: false, query: '', hitList: [], index: 0, state: 'idle', source: '', message: '' };
	dialog = null;
	comp = { state: 'idle', loadedList: [], problemList: [], version: 0 };
	registry = { state: 'idle', message: '', registryList: [], packageListById: {} };

	isLeftOpen = true;
	leftWidth = LEFT_WIDTH_DEFAULT;
	timeNowMs = Date.now();

	constructor({ api, draftKeeper, draftScope = 'account', compLoad = null }) {
		this.api = api;
		this.draftKeeper = draftKeeper;
		this.draftScope = draftScope;
		// (packageList of vaultCompGet) -> Promise<{ loadedList, problemList }>: the components of the
		// vault loaded into the page (note-live.js); the store keeps what came of it
		this.compLoadRun = compLoad;
		this.go = () => {};
		this.placeHead = '';
		this.assetUrlById = new Map();
		this.assetWaitById = new Map();
		this.draftTimerById = new Map();
		this.searchToken = 0;
		this.placeAsked = '';
		this.assetTimer = null;
		const ui = uiRead();
		this.view = ui.view === VIEW_GRAPH ? VIEW_GRAPH : VIEW_EXPLORER;
		this.isLeftOpen = ui.isLeftOpen !== false;
		this.leftWidth = Number(ui.leftWidth) > 0 ? Number(ui.leftWidth) : LEFT_WIDTH_DEFAULT;
		makeAutoObservable(this, {
			api: false, draftKeeper: false, draftScope: false, compLoadRun: false, go: false, placeHead: false,
			assetUrlById: false, assetWaitById: false, draftTimerById: false, searchToken: false, placeAsked: false, assetTimer: false, pictureRemoveWait: false,
			entryById: observable.shallow, nodeInfoById: observable.shallow, comp: observable.ref, tree: observable.ref,
		}, { autoBind: true });
	}

	// ------------------------------------------------------------------ small things

	get isLink() { return this.api.isLink; }
	get relById() { return Object.fromEntries(this.relList.map((rel) => [rel.nodeId, rel])); }
	get relMadeList() { return this.relList.filter((rel) => !rel.content?.isBuiltin); }
	get builtin() { return this.vault?.builtin ?? {}; }
	get retainDay() { return Number(this.vault?.node?.content?.setting?.trash?.retainDay ?? 30); }
	get tabActive() { return this.tabList.find((tab) => tab.tabId === this.tabIdActive) ?? null; }
	get isBrowseActive() { return this.tabActive?.kind === TAB_KIND_BROWSE; }
	get entryActive() { return this.noteIdActive ? this.entryById[this.noteIdActive] ?? null : null; }
	get noteIdActive() { return this.tabList.find((tab) => tab.tabId === this.tabIdActive)?.noteId ?? ''; }
	get topicNode() { return this.topic.node; }
	get isTrashTopic() { return this.topic.node?.role === ROLE_TRASH; }

	noticeSet(text, isError = false) { this.notice = { text: String(text ?? ''), isError }; }
	failSay(result, lead = '') { this.noticeSet(`${lead ? `${lead}: ` : ''}${refusalOf(result).text}`, true); }
	goSet(go) { this.go = go ?? (() => {}); }
	placeHeadSet(head) { this.placeHead = head; }
	dialogOpen(dialog) { this.dialog = dialog; }
	dialogClose() {
		// a question of the editor waiting for its answer is answered no
		if (this.dialog?.kind === DIALOG_PICTURE_REMOVE) this.pictureRemoveResolve(false);
		this.dialog = null;
	}
	dialogPatch(patch) { if (this.dialog) this.dialog = { ...this.dialog, ...patch }; }
	leftToggle() { this.isLeftOpen = !this.isLeftOpen; uiWrite({ isLeftOpen: this.isLeftOpen }); }
	leftWidthSet(width) { this.leftWidth = width; uiWrite({ leftWidth: width }); }
	clockTick() { this.timeNowMs = Date.now(); }

	// what the store knows of a node by its id (its name, kind, state): of the tree, the topic shown,
	// the notes open, and what was asked for the names in texts
	nodeInfoGet(nodeId) {
		if (!nodeId) return null;
		if (nodeId === this.vaultId) return this.vault?.node ?? null;
		return this.nodeInfoById[nodeId] ?? this.relList.find((rel) => rel.nodeId === nodeId) ?? null;
	}

	// the things a thing lies in, from the vault down to it (as far as the store knows them)
	pathOf(nodeId) {
		const list = [];
		let id = nodeId;
		for (let guard = 0; id && guard < 64; guard++) {
			const node = this.nodeInfoGet(id);
			if (!node) break;
			list.unshift(node);
			if (id === this.vaultId) break;
			id = node.containerId;
		}
		return list;
	}

	nodeInfoKeep(nodeList) {
		const next = { ...this.nodeInfoById };
		let isChanged = false;
		for (const node of nodeList) {
			if (!node?.nodeId) continue;
			const held = next[node.nodeId];
			if (held && held.version === node.version && held.state === node.state && held.name === node.name && held.containerId === node.containerId) continue;
			next[node.nodeId] = node;
			isChanged = true;
		}
		if (isChanged) this.nodeInfoById = next;
	}

	// the names of the things a text names that the store does not know yet (a note asks for them when
	// it is shown): one ask for many
	async nodeInfoEnsure(idList) {
		const wantList = [...new Set(idList)].filter((id) => id && !this.nodeInfoById[id] && id !== this.vaultId);
		for (let at = 0; at < wantList.length; at += NODE_LIST_COUNT_MAX) {
			const part = wantList.slice(at, at + NODE_LIST_COUNT_MAX);
			const result = await this.api.nodeListGet(this.vaultId, part);
			if (result.code !== 0) return;
			const foundList = result.data?.nodeList ?? [];
			const foundSet = new Set(foundList.map((node) => node.nodeId));
			// what is not there is known as gone, so it is not asked again and a link to it says so
			runInAction(() => this.nodeInfoKeep([...foundList, ...part.filter((id) => !foundSet.has(id)).map((id) => ({ nodeId: id, kind: '', name: '', state: 'gone', version: 0, containerId: '' }))]));
		}
	}

	// ------------------------------------------------------------------- the vaults

	async load() {
		this.status = 'loading';
		const result = await this.api.spaceGet();
		if (result.code !== 0) {
			runInAction(() => { this.status = 'error'; this.refusal = refusalOf(result); });
			return;
		}
		runInAction(() => {
			this.vaultList = result.data?.vaultList ?? [];
			this.describe = result.data?.describe ?? null;
			this.status = 'ready';
		});
		const place = placeRead(this.placeAsked ?? '');
		const wanted = [place.head, uiRead().vaultId, this.vaultList[0]?.vaultId].find((id) => id && this.vaultList.some((vault) => vault.vaultId === id));
		if (wanted) await this.vaultOpen(wanted, { place });
	}

	async vaultOpen(vaultId, { place = null } = {}) {
		if (this.hasDraftUnkept) await this.draftKeepAll();
		this.vaultId = vaultId;
		this.vault = this.vaultList.find((vault) => vault.vaultId === vaultId) ?? null;
		const browseTab = this.browseTabMake(vaultId);
		this.tabList = [browseTab];
		this.tabIdActive = browseTab.tabId;
		this.browseTabIdLast = browseTab.tabId;
		this.entryById = {};
		this.nodeInfoById = {};
		this.assetUrlById.clear();
		this.topic = { state: 'idle', message: '', node: null, itemList: [], collectList: [], outList: [], inList: [] };
		this.tree = { state: 'idle', root: null };
		this.treeFoldedIdList = uiRead().foldedById?.[vaultId] ?? [];
		this.graph = { ...this.graph, state: 'idle', nodeList: [], edgeList: [], selectedId: '', centerId: '' };
		this.trash = { state: 'idle', message: '', itemList: [], retainDay: 30 };
		uiWrite({ vaultId });
		const result = await this.api.vaultGet(vaultId);
		if (result.code !== 0) {
			this.failSay(result, 'The vault was not read');
			return;
		}
		runInAction(() => {
			this.vault = result.data.vault;
			this.vaultList = this.vaultList.map((vault) => (vault.vaultId === vaultId ? result.data.vault : vault));
			this.relList = result.data.relList ?? [];
			this.seq = Number(result.data.seq ?? 0);
		});
		void this.compRead();
		void this.treeRead();
		const isNotePlace = place?.head === vaultId && place.kind === PLACE_NOTE;
		const topicId = place?.head === vaultId && place.kind === PLACE_TOPIC ? place.id : vaultId;
		if (isNotePlace) {
			// a note opened by its address: the browser of topics stands at the topic it lives in
			await this.noteOpen(place.id, { isPlaceKept: true });
			await this.topicOpen(this.entryById[place.id]?.node?.containerId || vaultId, { isPlaceKept: true, isTabKept: true });
		} else {
			await this.topicOpen(topicId, { isPlaceKept: true });
			this.placeSay();
		}
		void this.draftListRead();
	}

	async vaultRead() {
		const result = await this.api.vaultGet(this.vaultId);
		if (result.code !== 0) return;
		runInAction(() => {
			this.vault = result.data.vault;
			this.vaultList = this.vaultList.map((vault) => (vault.vaultId === this.vaultId ? result.data.vault : vault));
			this.relList = result.data.relList ?? [];
			this.seq = Number(result.data.seq ?? 0);
		});
	}

	async vaultCreate() {
		this.busy = 'vaultCreate';
		const result = await this.api.vaultCreate({ name: nameDefaultGet(KIND_VAULT, this.vaultList.map((vault) => vault.name)) });
		runInAction(() => { this.busy = ''; });
		if (result.code !== 0) return this.failSay(result, 'The vault was not made');
		runInAction(() => { this.vaultList = [...this.vaultList, result.data.vault]; });
		await this.vaultOpen(result.data.vault.vaultId);
		this.noticeSet(`Made the vault “${result.data.vault.name}”. Rename it in its settings.`);
		return undefined;
	}

	async vaultRemove(vaultId) {
		this.busy = 'vaultRemove';
		const result = await this.api.vaultRemove(vaultId);
		runInAction(() => { this.busy = ''; });
		if (result.code !== 0) return this.failSay(result, 'The vault was not removed');
		const name = this.vaultList.find((vault) => vault.vaultId === vaultId)?.name ?? '';
		runInAction(() => {
			this.vaultList = this.vaultList.filter((vault) => vault.vaultId !== vaultId);
			this.dialog = null;
			if (this.vaultId === vaultId) {
				this.vaultId = '';
				this.vault = null;
				this.tabList = [];
				this.tabIdActive = '';
			}
		});
		this.noticeSet(`Removed the vault “${name}”.`);
		if (!this.vaultId && this.vaultList[0]) await this.vaultOpen(this.vaultList[0].vaultId);
		else this.placeSay();
		return undefined;
	}

	// ---------------------------------------------------- the settings of the vault

	async settingOpen() {
		const node = this.vault?.node;
		if (!node) return;
		const setting = node.content?.setting ?? {};
		this.dialog = {
			kind: DIALOG_SETTING, name: node.name, says: node.content?.says ?? '',
			retainDay: Number(setting.trash?.retainDay ?? 30), isIndexOn: setting.index?.isOn !== false,
			pickList: (setting.compPickList ?? []).map((pick) => ({ ...pick })), isSaving: false, message: '', indexSays: '',
		};
		this.registry = { ...this.registry, state: 'loading', message: '' };
		const result = await this.api.registryList();
		if (result.code !== 0) {
			runInAction(() => { this.registry = { ...this.registry, state: 'error', message: refusalOf(result).text }; });
			return;
		}
		const registryList = result.data?.registryList ?? [];
		const packageListById = {};
		for (const registry of registryList) {
			const listed = await this.api.registryPackageList(registry.registryId);
			packageListById[registry.registryId] = listed.code === 0 ? listed.data?.packageList ?? [] : [];
		}
		runInAction(() => { this.registry = { state: 'ready', message: '', registryList, packageListById }; });
	}

	settingPickSet(registryId, name, version) {
		if (this.dialog?.kind !== DIALOG_SETTING) return;
		const restList = this.dialog.pickList.filter((pick) => !(pick.registryId === registryId && pick.name === name));
		this.dialog = { ...this.dialog, pickList: version ? [...restList, { registryId, name, version }] : restList };
	}

	async settingSave() {
		const draft = this.dialog;
		if (draft?.kind !== DIALOG_SETTING) return;
		this.dialog = { ...draft, isSaving: true, message: '' };
		const node = this.vault.node;
		const result = await this.api.vaultSet(this.vaultId, {
			versionBase: node.version,
			name: draft.name.trim() !== node.name ? draft.name.trim() : undefined,
			says: draft.says !== (node.content?.says ?? '') ? draft.says : undefined,
			setting: { trash: { retainDay: draft.retainDay }, index: { isOn: draft.isIndexOn }, compPickList: draft.pickList },
		});
		if (result.code !== 0) {
			runInAction(() => { if (this.dialog?.kind === DIALOG_SETTING) this.dialog = { ...this.dialog, isSaving: false, message: refusalOf(result).text }; });
			return;
		}
		runInAction(() => { this.dialog = null; });
		await this.vaultRead();
		void this.treeRead();
		void this.compRead();
		this.noticeSet('Saved the settings of the vault.');
	}

	// every topic and note of the vault put into the index again, a page at a time
	async indexSync() {
		if (this.dialog?.kind !== DIALOG_SETTING) return;
		this.dialogPatch({ indexSays: 'Putting every topic and note into the index again…' });
		let cursor = '';
		let count = 0;
		for (;;) {
			const result = await this.api.indexSync(this.vaultId, cursor);
			if (result.code !== 0) {
				this.dialogPatch({ indexSays: `The index was not written: ${refusalOf(result).text}` });
				return;
			}
			count += Number(result.data?.count ?? 0);
			cursor = result.data?.cursor ?? '';
			if (!cursor) break;
		}
		this.dialogPatch({ indexSays: `${count} topics and notes are in the index again.` });
	}

	// ------------------------------------------------- the components of the vault

	async compRead() {
		if (!this.compLoadRun || !this.vaultId) return;
		const vaultId = this.vaultId;
		runInAction(() => { this.comp = { ...this.comp, state: 'loading' }; });
		const result = await this.api.vaultCompGet(vaultId);
		if (vaultId !== this.vaultId) return;
		if (result.code !== 0) {
			runInAction(() => { this.comp = { state: 'error', loadedList: [], problemList: [refusalOf(result).text], version: this.comp.version + 1 }; });
			return;
		}
		const { loadedList, problemList } = await this.compLoadRun(result.data?.packageList ?? []);
		if (vaultId !== this.vaultId) return;
		runInAction(() => { this.comp = { state: 'ready', loadedList, problemList, version: this.comp.version + 1 }; });
		if (problemList.length) this.noticeSet(`A component package was not loaded: ${problemList[0]}`, true);
	}

	// ----------------------------------------------------------- where one is

	// what the address of the portal says (config.portal.at)
	placeApply(at) {
		this.placeAsked = at;
		if (this.status !== 'ready' || this.isLink) return;
		const place = placeRead(at);
		if (!place.head || place.head === this.placeHeadOf()) {
			if (place.head !== this.vaultId) return;
			if (place.kind === PLACE_NOTE) {
				if (this.noteIdActive !== place.id) void this.noteOpen(place.id, { isPlaceKept: true });
			} else {
				const topicId = place.kind === PLACE_TOPIC ? place.id : this.vaultId;
				if (topicId !== this.topicId || !this.isBrowseActive) void this.topicOpen(topicId, { isPlaceKept: true });
			}
			return;
		}
		if (this.vaultList.some((vault) => vault.vaultId === place.head) && place.head !== this.vaultId) void this.vaultOpen(place.head, { place });
	}

	placeHeadOf() { return this.vaultId; }

	placeNow() {
		if (!this.vaultId) return '';
		if (this.noteIdActive) return placeBuild(this.vaultId, PLACE_NOTE, this.noteIdActive);
		return this.topicId && this.topicId !== this.vaultId ? placeBuild(this.vaultId, PLACE_TOPIC, this.topicId) : placeBuild(this.vaultId);
	}

	placeSay(option) {
		if (this.isLink) return;
		const at = this.placeNow();
		this.placeAsked = at;
		this.go(at, option);
	}

	viewSet(view) {
		this.view = view === VIEW_GRAPH ? VIEW_GRAPH : VIEW_EXPLORER;
		uiWrite({ view: this.view });
		if (this.view === VIEW_GRAPH) void this.graphRead();
	}

	// ------------------------------------------------------------------- the tree

	async treeRead() {
		const vaultId = this.vaultId;
		const result = await this.api.treeGet(vaultId, { depth: TREE_DEPTH });
		if (vaultId !== this.vaultId) return;
		if (result.code !== 0) {
			runInAction(() => { this.tree = { state: 'error', root: null }; });
			return;
		}
		runInAction(() => {
			this.tree = { state: 'ready', root: result.data };
			const nodeList = [];
			const walk = (tree) => { nodeList.push(tree.node); for (const child of tree.childList ?? []) walk(child); };
			walk(result.data);
			this.nodeInfoKeep(nodeList.filter((node) => node.nodeId !== vaultId));
		});
	}

	// the topics of the vault as rows of a tree: [{ id, parentId, name, isFolder, node }]
	get treeItemList() {
		const root = this.tree.root;
		if (!root) return [];
		const itemList = [];
		const walk = (tree, parentId) => {
			for (const child of tree.childList ?? []) {
				itemList.push({ id: child.node.nodeId, parentId, name: child.node.name, isFolder: (child.childList ?? []).length > 0, node: child.node });
				walk(child, child.node.nodeId);
			}
		};
		walk(root, null);
		return itemList;
	}

	treeFoldedChange(idList) {
		this.treeFoldedIdList = idList;
		uiWrite({ foldedById: { ...(uiRead().foldedById ?? {}), [this.vaultId]: idList } });
	}

	// a topic dragged in the tree: into another topic (or to the top of the vault), and to a place among
	// those it then stands with (before or after one of them)
	async treeMove(nodeId, { parentId, beforeId, afterId }) {
		const node = this.nodeInfoGet(nodeId);
		if (!node) return undefined;
		const containerId = parentId ?? this.vaultId;
		if (containerId !== node.containerId) {
			const moved = await this.api.nodeMove(this.vaultId, nodeId, containerId);
			if (moved.code !== 0) return this.failSay(moved, `“${node.name}” was not moved`);
			runInAction(() => this.nodeInfoKeep([moved.data.node]));
		}
		if (beforeId || afterId) {
			// its rank between its new neighbours, read from what its container holds now
			const listed = await this.api.childList(this.vaultId, containerId, { order: ORDER_RANK, limit: LIST_LIMIT });
			const itemList = (listed.code === 0 ? listed.data?.itemList ?? [] : []).filter((item) => item.node.nodeId !== nodeId);
			const at = itemList.findIndex((item) => item.node.nodeId === (beforeId || afterId));
			if (at >= 0) {
				const index = beforeId ? at : at + 1;
				const rankBefore = itemList[index - 1]?.edge?.data?.rank ?? '';
				const rankAfter = itemList[index]?.edge?.data?.rank ?? '';
				const between = rankBefore !== rankAfter ? rankBetween(rankBefore, rankAfter) : { code: -1 };
				if (between.code === 0) {
					const set = await this.api.edgeSet(this.vaultId, { srcId: containerId, relId: REL_CONTAIN, dstId: nodeId, data: { rank: between.data } });
					if (set.code !== 0) this.failSay(set, 'Its place was not kept');
				}
			}
		}
		await this.changedRead({ isTree: true });
		this.noticeSet(`Moved “${node.name}”.`);
		return undefined;
	}

	// ------------------------------------------------------------------ a topic

	async topicOpen(topicId, { isPlaceKept = false, isTabKept = false, historyMode } = {}) {
		const id = topicId || this.vaultId;
		const isSame = id === this.topicId && this.topic.state === 'ready';
		this.topicId = id;
		// the browser tab that stands at it: the one shown; else, kept on a note, the one last shown;
		// else that one shown again (or a new one when every browser tab was closed)
		const browseTab = this.isBrowseActive ? this.tabActive : isTabKept ? this.browseTabLastGet() : this.browseTabShow();
		if (browseTab && browseTab.topicId !== id) this.tabList = this.tabList.map((tab) => (tab.tabId === browseTab.tabId ? { ...tab, topicId: id } : tab));
		if (!isSame) this.topic = { ...this.topic, state: 'loading', message: '' };
		if (!isPlaceKept) this.placeSay(historyMode ? { historyMode } : undefined);
		await this.topicRead();
		if (this.view === VIEW_GRAPH) void this.graphRead();
	}

	async topicRead() {
		const vaultId = this.vaultId;
		const topicId = this.topicId;
		if (!vaultId || !topicId) return;
		const [got, contained, collected, edges, path] = await Promise.all([
			this.api.nodeGet(vaultId, topicId),
			this.api.childList(vaultId, topicId, { limit: LIST_LIMIT }),
			topicId === vaultId ? Promise.resolve({ code: 0, data: { itemList: [] } }) : this.api.childList(vaultId, topicId, { relId: REL_COLLECT, limit: LIST_LIMIT }),
			this.api.edgeList(vaultId, topicId),
			this.api.pathGet(vaultId, topicId),
		]);
		if (vaultId !== this.vaultId || topicId !== this.topicId) return;
		if (got.code !== 0 || contained.code !== 0) {
			const refused = refusalOf(got.code !== 0 ? got : contained);
			runInAction(() => { this.topic = { state: 'error', message: refused.text, node: null, itemList: [], collectList: [], outList: [], inList: [] }; });
			return;
		}
		runInAction(() => {
			const itemList = contained.data?.itemList ?? [];
			const collectList = collected.code === 0 ? collected.data?.itemList ?? [] : [];
			this.topic = {
				state: 'ready', message: '', node: got.data.node, itemList, collectList, isMore: Boolean(contained.data?.cursor),
				outList: edges.code === 0 ? edges.data?.outList ?? [] : [], inList: edges.code === 0 ? edges.data?.inList ?? [] : [],
			};
			this.pathList = path.code === 0 ? path.data?.nodeList ?? [] : [];
			this.nodeInfoKeep([got.data.node, ...itemList.map((item) => item.node), ...collectList.map((item) => item.node), ...this.pathList,
				...(edges.data?.outList ?? []).map((item) => item.node), ...(edges.data?.inList ?? []).map((item) => item.node)].filter(Boolean));
		});
	}

	// what the topic shown holds, as the rows of its list: what it contains in its order, then what it
	// collects (rows marked so)
	get topicRowList() {
		const { itemList, collectList, node } = this.topic;
		const isVault = node?.kind === KIND_VAULT;
		const rowOf = (item, isCollected) => ({ id: `${isCollected ? 'c' : 'o'}:${item.node.nodeId}`, node: item.node, edge: item.edge, isCollected });
		return [
			...itemList.filter((item) => !(isVault && (item.node.kind === KIND_REL || item.node.role === ROLE_TRASH))).map((item) => rowOf(item, false)),
			...collectList.map((item) => rowOf(item, true)),
		];
	}

	// a row dragged to another place among those the topic contains (order by rank): the ranks that
	// have to change are written, as few as can be
	async topicRowMove(rowListNext, { row }) {
		const topic = this.topic.node;
		if (!topic || orderOf(topic).by !== ORDER_RANK) return;
		const relId = row.isCollected ? REL_COLLECT : REL_CONTAIN;
		const sameList = rowListNext.filter((one) => one.isCollected === row.isCollected);
		const index = sameList.findIndex((one) => one.id === row.id);
		const before = this.topicRowList.filter((one) => one.isCollected === row.isCollected);
		const rankOf = (id) => before.find((one) => one.node.nodeId === id)?.edge?.data?.rank ?? '';
		const moved = rankMove({ idList: before.map((one) => one.node.nodeId), rankOf, movedIdList: [row.node.nodeId], index });
		if (moved.code !== 0) return this.noticeSet(moved.message, true);
		// shown at once in its new place; the ranks follow
		runInAction(() => {
			const rankById = moved.data.rankById;
			const patch = (list) => list.map((item) => (rankById[item.node.nodeId] ? { ...item, edge: { ...item.edge, data: { ...item.edge.data, rank: rankById[item.node.nodeId] } } } : item))
				.sort((a, b) => String(a.edge.data?.rank ?? '').localeCompare(String(b.edge.data?.rank ?? '')) || (a.node.nodeId < b.node.nodeId ? -1 : 1));
			if (row.isCollected) this.topic = { ...this.topic, collectList: patch(this.topic.collectList) };
			else this.topic = { ...this.topic, itemList: patch(this.topic.itemList) };
		});
		for (const [dstId, rank] of Object.entries(moved.data.rankById)) {
			const result = await this.api.edgeSet(this.vaultId, { srcId: topic.nodeId, relId, dstId, data: { rank } });
			if (result.code !== 0) {
				this.failSay(result, 'The order was not kept');
				await this.topicRead();
				return undefined;
			}
		}
		this.noticeSet(`Moved “${row.node.name}”.`);
		void this.vaultRead();
		if (!row.isCollected && row.node.kind === KIND_TOPIC) void this.treeRead();
		return undefined;
	}

	// the moment an entry of a timeline is about
	async edgeTimeSet(srcId, relId, dstId, timeMs) {
		const result = await this.api.edgeSet(this.vaultId, { srcId, relId, dstId, data: { timeMs } });
		if (result.code !== 0) return this.failSay(result, 'The moment was not kept');
		runInAction(() => { this.dialog = null; });
		await this.changedRead({ topicIdList: [srcId] });
		this.noticeSet('Set the moment of the entry.');
		return undefined;
	}

	// how the topic orders what it holds
	async topicOrderSet(order) {
		const node = this.topic.node;
		if (!node || node.kind !== KIND_TOPIC) return;
		const result = await this.api.nodeSet(this.vaultId, node.nodeId, { versionBase: node.version, content: { order } });
		if (result.code !== 0) return this.failSay(result, 'The order was not changed');
		await this.topicRead();
		this.noticeSet(order.by === ORDER_TIME ? 'This topic is a timeline now: its entries stand in the order of time.' : 'This topic is in your own order now: drag its rows.');
		return undefined;
	}

	// ------------------------------------------------- versions, history, as it was

	async aboutOpen(nodeId, part) {
		if (this.about.nodeId === nodeId && this.about.part === part) {
			this.about = { ...this.about, part: '' };
			return;
		}
		this.about = { nodeId, part, state: 'loading', versionList: [], eventList: [] };
		const result = part === 'version' ? await this.api.versionList(this.vaultId, nodeId, { limit: 50 }) : await this.api.eventList(this.vaultId, { nodeId, limit: 50 });
		if (this.about.nodeId !== nodeId || this.about.part !== part) return;
		runInAction(() => {
			if (result.code !== 0) this.about = { ...this.about, state: 'error', message: refusalOf(result).text };
			else this.about = { ...this.about, state: 'ready', versionList: result.data?.versionList ?? [], eventList: result.data?.eventList ?? [] };
		});
	}

	// a node as it was at an event: its version then, and what it stated then
	async asOfOpen(nodeId, seq) {
		this.dialog = { kind: DIALOG_AS_OF, nodeId, seq, state: 'loading', node: null, outList: [], message: '' };
		const result = await this.api.asOfGet(this.vaultId, nodeId, seq);
		runInAction(() => {
			if (this.dialog?.kind !== DIALOG_AS_OF) return;
			if (result.code !== 0) this.dialog = { ...this.dialog, state: 'error', message: refusalOf(result).text };
			else this.dialog = { ...this.dialog, state: 'ready', node: result.data.node, outList: result.data.outList ?? [] };
		});
	}

	// ------------------------------------------------------------------- the graph

	graphOptionSet(patch) {
		this.graph = { ...this.graph, ...patch };
		if ('depth' in patch || 'isNoteIncluded' in patch) void this.graphRead();
	}

	// a relationship followed, or no longer followed, by the graph: it is read again, since what is
	// reached through that relationship alone comes or goes with it
	graphRelToggle(relId) {
		const off = this.graph.relIdOffList;
		this.graph = { ...this.graph, relIdOffList: off.includes(relId) ? off.filter((one) => one !== relId) : [...off, relId] };
		void this.graphRead();
	}

	async graphRead() {
		const vaultId = this.vaultId;
		const centerId = this.topicId || vaultId;
		this.graph = { ...this.graph, state: this.graph.nodeList.length ? this.graph.state : 'loading', message: '' };
		const result = await this.api.graphGet(vaultId, {
			centerId, depth: this.graph.depth, kindList: [KIND_VAULT, KIND_TOPIC, ...(this.graph.isNoteIncluded ? [KIND_NOTE] : [])], limit: 300,
			relIdList: this.relList.map((rel) => rel.nodeId).filter((relId) => !this.graph.relIdOffList.includes(relId)),
		});
		if (vaultId !== this.vaultId || centerId !== (this.topicId || vaultId)) return;
		runInAction(() => {
			if (result.code !== 0) this.graph = { ...this.graph, state: 'error', message: refusalOf(result).text };
			else {
				this.graph = {
					...this.graph, state: 'ready', centerId, nodeList: result.data?.nodeList ?? [], edgeList: result.data?.edgeList ?? [], isMore: Boolean(result.data?.isMore),
					selectedId: (result.data?.nodeList ?? []).some((node) => node.nodeId === this.graph.selectedId) ? this.graph.selectedId : '',
				};
				this.nodeInfoKeep(result.data?.nodeList ?? []);
			}
		});
	}

	graphSelect(nodeId) { this.graph = { ...this.graph, selectedId: nodeId }; }

	// going to a thing, wherever it is named: a topic is entered, a note opened
	nodeGo(node, { isNewTab = false } = {}) {
		if (!node) return;
		if (node.kind === KIND_NOTE) void this.noteOpen(node.nodeId, { isNewTab });
		else if (node.kind === KIND_TOPIC || node.kind === KIND_VAULT) void this.topicOpen(node.nodeId);
		else if (node.kind === KIND_ASSET && node.containerId) void this.noteOpen(node.containerId, { isNewTab });
	}

	// a link of a text followed (the editor says its address)
	hrefGo(href, { isNewTab = false } = {}) {
		const named = nodeHrefRead(href);
		if (!named) return false;
		if (this.isLink) {
			this.noticeSet('This link opens one note: the things it names are not shared with it.');
			return true;
		}
		const info = this.nodeInfoGet(named.id);
		if (info?.state === 'gone') this.noticeSet('What this link names is no longer there.', true);
		else if (named.kind === KIND_ASSET) void this.assetOpen(named.id);
		else this.nodeGo({ nodeId: named.id, kind: named.kind }, { isNewTab });
		return true;
	}

	// ------------------------------------------------------------------ the notes

	async noteOpen(noteId, { isNewTab = false, isPlaceKept = false, isEditing = false } = {}) {
		if (!noteId) return;
		const held = this.tabList.find((tab) => tab.noteId === noteId);
		if (held) this.tabIdActive = held.tabId;
		else {
			const tab = { tabId: `n:${noteId}`, noteId };
			const at = this.tabList.findIndex((one) => one.tabId === this.tabIdActive);
			// in the tab shown unless a new one is asked for: a tab whose note has nothing typed is replaced
			// (a browser tab never is)
			const active = at >= 0 && this.tabList[at].noteId ? this.tabList[at] : null;
			const isReplaced = !isNewTab && active && !this.entryById[active.noteId]?.draft && !this.entryById[active.noteId]?.isEditing;
			this.tabList = isReplaced ? this.tabList.map((one) => (one.tabId === active.tabId ? tab : one)) : [...this.tabList, tab];
			this.tabIdActive = tab.tabId;
		}
		if (!isPlaceKept) this.placeSay();
		await this.entryEnsure(noteId);
		if (isEditing) this.editSet(noteId, true);
	}

	tabActivate(tabId) {
		const tab = this.tabList.find((one) => one.tabId === tabId);
		if (!tab) return;
		this.tabIdActive = tabId;
		if (tab.kind === TAB_KIND_BROWSE) {
			this.browseTabIdLast = tabId;
			// a browser tab shows its own topic
			if (tab.topicId !== this.topicId || this.topic.state !== 'ready') {
				void this.topicOpen(tab.topicId, { isTabKept: true });
				return;
			}
		}
		this.placeSay();
	}

	browseTabMake(topicId) {
		this.browseTabCount += 1;
		return { tabId: `b:${this.browseTabCount}`, kind: TAB_KIND_BROWSE, topicId: topicId || this.vaultId };
	}

	browseTabLastGet() {
		const browseList = this.tabList.filter((tab) => tab.kind === TAB_KIND_BROWSE);
		return browseList.find((tab) => tab.tabId === this.browseTabIdLast) ?? browseList[0] ?? null;
	}

	// a browser tab shown: the one last shown, or a new one at the end when there is none
	browseTabShow() {
		let tab = this.browseTabLastGet();
		if (!tab) {
			tab = this.browseTabMake(this.topicId);
			this.tabList = [...this.tabList, tab];
		}
		this.tabIdActive = tab.tabId;
		this.browseTabIdLast = tab.tabId;
		return tab;
	}

	// the + after the tabs: a new browser tab, at the top of the vault
	tabNew() {
		if (!this.vaultId) return;
		const tab = this.browseTabMake(this.vaultId);
		this.tabList = [...this.tabList, tab];
		this.tabIdActive = tab.tabId;
		this.browseTabIdLast = tab.tabId;
		void this.topicOpen(this.vaultId, { isTabKept: true });
	}

	tabClose(tabId) {
		const at = this.tabList.findIndex((tab) => tab.tabId === tabId);
		if (at < 0) return;
		this.tabList = this.tabList.filter((tab) => tab.tabId !== tabId);
		if (this.tabIdActive === tabId) {
			// the tab beside it is shown; no tab left: the place of the vault, nothing open
			const next = this.tabList[at] ?? this.tabList[at - 1];
			if (next) {
				this.tabActivate(next.tabId);
				return;
			}
			this.tabIdActive = '';
		}
		this.placeSay();
	}

	tabReorder(tabId, index) {
		const tab = this.tabList.find((one) => one.tabId === tabId);
		if (!tab) return;
		const rest = this.tabList.filter((one) => one.tabId !== tabId);
		rest.splice(Math.max(0, index), 0, tab);
		this.tabList = rest;
	}

	draftKeyOf(noteId) { return `${this.draftScope}/${this.vaultId || this.placeHead}/${noteId}`; }

	async entryEnsure(noteId) {
		if (this.entryById[noteId] && this.entryById[noteId].state !== 'error') return;
		await this.entryRead(noteId);
	}

	// a note read: its head, its text, what it states and what points at it, and what was typed and
	// not saved (found again in the browser)
	async entryRead(noteId, { isDraftKept = true } = {}) {
		const vaultId = this.vaultId;
		const before = this.entryById[noteId];
		if (!before) this.entryById = { ...this.entryById, [noteId]: entryNew(noteId) };
		const [got, edges, draftKept] = await Promise.all([
			this.api.nodeGet(vaultId, noteId, { isTextIncluded: true }),
			this.isLink ? Promise.resolve({ code: 0, data: { outList: [], inList: [] } }) : this.api.edgeList(vaultId, noteId),
			before?.draft ? Promise.resolve(null) : this.draftKeeper.get(this.draftKeyOf(noteId)).catch(() => null),
		]);
		if (vaultId !== this.vaultId) return;
		if (got.code !== 0) {
			runInAction(() => { this.entryById = { ...this.entryById, [noteId]: { ...(this.entryById[noteId] ?? entryNew(noteId)), state: 'error', message: refusalOf(got).text, refusal: refusalOf(got) } }; });
			return;
		}
		let text = got.data.text ?? '';
		if (got.data.textUrl && got.data.text === undefined) {
			try {
				text = await (await fetch(got.data.textUrl)).text();
			} catch (error) {
				text = '';
				this.noticeSet(`The text of the note was not read: ${String(error?.message ?? error)}`, true);
			}
		}
		runInAction(() => {
			const held = this.entryById[noteId] ?? entryNew(noteId);
			const node = got.data.node;
			let draft = isDraftKept ? held.draft : null;
			let isDraftFound = held.isDraftFound;
			if (!draft && isDraftKept && draftKept && typeof draftKept.text === 'string') {
				draft = {
					text: draftKept.text, base: Number(draftKept.base ?? node.version), timeMs: draftKept.timeMs ?? 0,
					// the last change the draft was begun on (a draft kept before it was kept: the version alone is checked)
					editBase: Number.isInteger(draftKept.extra?.editBase) ? draftKept.extra.editBase : undefined,
					name: draftKept.extra?.name ?? node.name, metaText: draftKept.extra?.metaText ?? jsonTextOf(node.meta),
					assetTrashList: draftKept.extra?.assetTrashList ?? [], assetKeepList: draftKept.extra?.assetKeepList ?? [],
				};
				isDraftFound = true;
			}
			const access = got.data.access ?? null;
			this.entryById = {
				...this.entryById,
				[noteId]: {
					...held, state: 'ready', message: '', node, text, access,
					outList: edges.code === 0 ? edges.data?.outList ?? [] : held.outList, inList: edges.code === 0 ? edges.data?.inList ?? [] : held.inList,
					draft, isDraftFound, isEditing: held.isEditing || (Boolean(draft) && this.editWhyOf({ node, access }) === ''),
				},
			};
			this.nodeInfoKeep([node, ...(edges.data?.outList ?? []).map((item) => item.node), ...(edges.data?.inList ?? []).map((item) => item.node)].filter(Boolean));
		});
		void this.nodeInfoEnsure(referListOf(this.entryById[noteId]?.draft?.text ?? text).map((one) => one.id));
		if (this.isLink) void this.linkNamesRead(noteId);
	}

	// a link reads the names of what its note names, and of its topic, and nothing else of them
	async linkNamesRead(noteId) {
		const entry = this.entryById[noteId];
		if (!entry?.node) return;
		const idList = [...new Set([entry.node.containerId, ...referListOf(entry.text).map((one) => one.id)])].filter(Boolean);
		if (!idList.length) return;
		const result = await this.api.nodeListGet('', idList.slice(0, NODE_LIST_COUNT_MAX));
		if (result.code === 0) runInAction(() => this.nodeInfoKeep((result.data?.nodeList ?? []).map((node) => ({ version: 0, containerId: '', ...node }))));
	}

	// why this page may not change a note ('' when it may)
	editWhyOf(entry) {
		const node = entry?.node;
		if (!node) return 'The note is not read yet.';
		if (this.isLink) return entry.access?.isEditable ? '' : 'This link reads only: whoever gave it to you did not give edit.';
		if (node.state !== STATE_LIVE) return 'This note is in the trash. Restore it to change it.';
		if (node.role === ROLE_ASSET_TRASH) return 'This note keeps the files of removed notes. It is not written.';
		return '';
	}

	isDirtyOf(entry) {
		const draft = entry?.draft;
		if (!draft || !entry.node) return false;
		return draft.text !== entry.text || draft.name !== entry.node.name || draft.metaText !== jsonTextOf(entry.node.meta) || draft.assetTrashList.length > 0;
	}

	get hasDraftUnkept() { return this.draftTimerById.size > 0; }

	editSet(noteId, isEditing) {
		const entry = this.entryById[noteId];
		if (!entry || entry.state !== 'ready') return;
		if (isEditing && this.editWhyOf(entry)) return this.noticeSet(this.editWhyOf(entry), true);
		this.entryPatch(noteId, { isEditing, versionShown: isEditing ? null : entry.versionShown });
		return undefined;
	}

	entryPatch(noteId, patch) {
		const entry = this.entryById[noteId];
		if (entry) this.entryById = { ...this.entryById, [noteId]: { ...entry, ...patch } };
	}

	// something typed: the text, the name or the metadata of a note. kept in the browser a moment
	// later; an asset of the note taken out of its text is asked about at once
	draftSet(noteId, patch) {
		const entry = this.entryById[noteId];
		if (!entry?.node) return;
		const before = entry.draft ?? {
			text: entry.text, name: entry.node.name, metaText: jsonTextOf(entry.node.meta), base: entry.node.version, editBase: seqEditOf(entry.node),
			timeMs: 0, assetTrashList: [], assetKeepList: [],
		};
		const draft = { ...before, ...patch, timeMs: Date.now() };
		let assetAskList = entry.assetAskList;
		// what was answered before the text changed (a picture's Remove): held by the draft from now on
		const decided = entry.assetDecidedById ?? {};
		if (Object.keys(decided).length) {
			draft.assetTrashList = [...new Set([...draft.assetTrashList, ...Object.keys(decided).filter((id) => decided[id] === 'trash')])];
			draft.assetKeepList = [...new Set([...draft.assetKeepList, ...Object.keys(decided).filter((id) => decided[id] !== 'trash')])];
		}
		if ('text' in patch && patch.text !== before.text) {
			const containedIdList = entry.outList.filter((item) => item.edge.rel === REL_CONTAIN && item.node?.state === STATE_LIVE).map((item) => item.edge.dst);
			const droppedList = assetDroppedListGet({ textBefore: before.text, textNow: draft.text, containedIdList, decidedIdList: [...draft.assetTrashList, ...draft.assetKeepList, ...assetAskList] });
			// an asset put back into the text is no longer asked about, nor put into the trash
			const nowSet = new Set(assetIdListOf(draft.text));
			assetAskList = [...assetAskList.filter((id) => !nowSet.has(id)), ...droppedList];
			draft.assetTrashList = draft.assetTrashList.filter((id) => !nowSet.has(id));
			draft.assetKeepList = draft.assetKeepList.filter((id) => !nowSet.has(id));
		}
		const next = { ...entry, draft, assetAskList, assetDecidedById: {}, isDraftFound: false, saveMessage: '' };
		// typed back to what is saved: there is nothing to keep
		if (!this.isDirtyOf(next)) {
			this.entryById = { ...this.entryById, [noteId]: { ...next, draft: null, assetAskList: [] } };
			this.draftIdList = this.draftIdList.filter((id) => id !== noteId);
			this.draftForget(noteId);
			return;
		}
		this.entryById = { ...this.entryById, [noteId]: next };
		if (!this.draftIdList.includes(noteId)) this.draftIdList = [...this.draftIdList, noteId];
		this.draftKeepSoon(noteId);
		if ('text' in patch) void this.nodeInfoEnsure(referListOf(draft.text).map((one) => one.id));
	}

	// what an asset taken out of the text becomes: 'trash' (with the save) or 'keep' (attached, not shown)
	// the editor asks before a picture is taken out of the text (its Remove): one question, which for a
	// file of the note also says what becomes of the file, so it is not asked again once the text
	// changes. -> Promise<boolean>: true, the editor takes the picture out
	pictureRemoveAsk({ src, alt }) {
		this.pictureRemoveResolve(false);
		const noteId = this.noteIdActive;
		const named = nodeHrefRead(src);
		const asset = named?.kind === KIND_ASSET ? this.nodeInfoGet(named.id) : null;
		const isOwn = Boolean(asset && asset.containerId === noteId);
		return new Promise((resolve) => {
			this.pictureRemoveWait = resolve;
			this.dialog = { kind: DIALOG_PICTURE_REMOVE, noteId, assetId: isOwn ? named.id : '', name: alt || asset?.name || src };
		});
	}

	// the answer: 'trash' | 'keep' (a file of the note), 'remove' (anything else), or '' (not removed)
	pictureRemoveAnswer(answer) {
		const dialog = this.dialog;
		if (dialog?.kind !== DIALOG_PICTURE_REMOVE) return;
		const entry = this.entryById[dialog.noteId];
		if (answer && dialog.assetId && entry) {
			// held on the note until the text changes, which the editor does next: the draft takes it then
			if (entry.draft) this.assetAskAnswer(dialog.noteId, dialog.assetId, answer === 'trash' ? 'trash' : 'keep');
			else this.entryById = { ...this.entryById, [dialog.noteId]: { ...entry, assetDecidedById: { ...(entry.assetDecidedById ?? {}), [dialog.assetId]: answer === 'trash' ? 'trash' : 'keep' } } };
		}
		this.dialog = null;
		this.pictureRemoveResolve(Boolean(answer));
	}

	pictureRemoveResolve(isRemoved) {
		const resolve = this.pictureRemoveWait;
		this.pictureRemoveWait = null;
		resolve?.(isRemoved);
	}

	assetAskAnswer(noteId, assetId, answer) {
		const entry = this.entryById[noteId];
		if (!entry?.draft) return;
		const draft = { ...entry.draft };
		if (answer === 'trash') draft.assetTrashList = [...new Set([...draft.assetTrashList, assetId])];
		else draft.assetKeepList = [...new Set([...draft.assetKeepList, assetId])];
		this.entryById = { ...this.entryById, [noteId]: { ...entry, draft, assetAskList: entry.assetAskList.filter((id) => id !== assetId) } };
		this.draftKeepSoon(noteId);
	}

	draftKeepSoon(noteId) {
		clearTimeout(this.draftTimerById.get(noteId));
		this.draftTimerById.set(noteId, setTimeout(() => { void this.draftKeep(noteId); }, DRAFT_KEEP_MS));
	}

	async draftKeep(noteId) {
		clearTimeout(this.draftTimerById.get(noteId));
		this.draftTimerById.delete(noteId);
		const draft = this.entryById[noteId]?.draft;
		if (!draft) return;
		try {
			await this.draftKeeper.set(this.draftKeyOf(noteId), {
				text: draft.text, base: draft.base, timeMs: draft.timeMs,
				extra: { name: draft.name, metaText: draft.metaText, assetTrashList: [...draft.assetTrashList], assetKeepList: [...draft.assetKeepList], editBase: draft.editBase },
			});
		} catch (error) {
			this.noticeSet(`What you typed could not be kept in this browser: ${String(error?.message ?? error)}`, true);
		}
	}

	async draftKeepAll() { await Promise.all([...this.draftTimerById.keys()].map((noteId) => this.draftKeep(noteId))); }

	draftForget(noteId) {
		clearTimeout(this.draftTimerById.get(noteId));
		this.draftTimerById.delete(noteId);
		void this.draftKeeper.remove(this.draftKeyOf(noteId)).catch(() => {});
	}

	draftDiscard(noteId) {
		const entry = this.entryById[noteId];
		if (!entry) return;
		this.entryById = { ...this.entryById, [noteId]: { ...entry, draft: null, isDraftFound: false, assetAskList: [], saveMessage: '' } };
		this.draftIdList = this.draftIdList.filter((id) => id !== noteId);
		this.draftForget(noteId);
		this.noticeSet(`Gave up what was typed in “${entry.node?.name ?? ''}”.`);
	}

	// the notes of the vault that hold something typed and not saved (kept in this browser)
	draftIdList = [];

	async draftListRead() {
		if (this.isLink || !this.vaultId) return;
		try {
			const prefix = `${this.draftScope}/${this.vaultId}/`;
			const list = await this.draftKeeper.list(prefix);
			runInAction(() => { this.draftIdList = list.map((one) => String(one.key ?? '').slice(prefix.length)).filter(Boolean); });
		} catch {
			// a browser that keeps nothing
		}
	}

	// saved in place by default: the version the note is at holds what was typed; isNewVersion: the next version,
	// the one it is at staying as it was last saved. versionBase, editBase: what it is saved over (the draft's)
	async noteSave(noteId, { versionBase, editBase, isNewVersion = false } = {}) {
		const entry = this.entryById[noteId];
		const draft = entry?.draft;
		if (!entry?.node || !draft || entry.isSaving) return undefined;
		const metaRead = jsonObjectRead(draft.metaText);
		if (metaRead.message) return this.entryPatch(noteId, { saveMessage: `The metadata is not saved: ${metaRead.message}` });
		const name = draft.name.trim();
		if (!name) return this.entryPatch(noteId, { saveMessage: 'A note has a name.' });
		if (entry.assetAskList.length) return this.entryPatch(noteId, { saveMessage: 'Say first what becomes of the file taken out of the text (above).' });
		this.entryPatch(noteId, { isSaving: true, saveMessage: '' });
		await this.draftKeep(noteId);
		const result = await this.api.noteSave(this.vaultId, noteId, {
			versionBase: versionBase ?? draft.base,
			editBase: editBase ?? draft.editBase,
			isNewVersion,
			text: draft.text !== entry.text || versionBase !== undefined ? draft.text : undefined,
			name: name !== entry.node.name ? name : undefined,
			meta: draft.metaText !== jsonTextOf(entry.node.meta) ? metaRead.value : undefined,
			assetTrashList: draft.assetTrashList.length ? draft.assetTrashList : undefined,
		});
		if (result.code === -2 && result.data?.reason === 'versionChanged') {
			// changed elsewhere since it was read: what is there now is read, and the person chooses
			const theirs = await this.api.nodeGet(this.vaultId, noteId, { isTextIncluded: true });
			runInAction(() => {
				this.entryPatch(noteId, { isSaving: false });
				this.dialog = { kind: DIALOG_CONFLICT, noteId, node: theirs.data?.node ?? result.data.node, textTheirs: theirs.data?.text ?? '', isBothShown: false, isNewVersion };
			});
			return undefined;
		}
		if (result.code !== 0) return this.entryPatch(noteId, { isSaving: false, saveMessage: refusalOf(result).text });
		const isNamed = name !== entry.node.name;
		runInAction(() => {
			const held = this.entryById[noteId];
			this.entryById = { ...this.entryById, [noteId]: { ...held, node: result.data.node, text: draft.text, draft: null, isDraftFound: false, isSaving: false, saveMessage: '', assetAskList: [] } };
			this.nodeInfoKeep([result.data.node]);
			this.seq = Math.max(this.seq, seqEditOf(result.data.node));
			this.draftIdList = this.draftIdList.filter((id) => id !== noteId);
		});
		this.draftForget(noteId);
		const trashedCount = (result.data.assetTrashedList ?? []).length;
		const savedSays = isNewVersion ? `Saved “${result.data.node.name}” as version ${result.data.node.version}` : `Saved “${result.data.node.name}”`;
		this.noticeSet(`${savedSays}${trashedCount ? `; ${trashedCount} file${trashedCount === 1 ? '' : 's'} moved to the trash` : ''}.`);
		if (!this.isLink) {
			void this.vaultRead();
			void this.entryEdgesRead(noteId);
			if (isNamed || this.topic.itemList.some((item) => item.node.nodeId === noteId) || this.topic.collectList.some((item) => item.node.nodeId === noteId)) void this.topicRead();
		}
		return undefined;
	}

	async entryEdgesRead(noteId) {
		const result = await this.api.edgeList(this.vaultId, noteId);
		if (result.code !== 0) return;
		runInAction(() => {
			this.entryPatch(noteId, { outList: result.data?.outList ?? [], inList: result.data?.inList ?? [] });
			this.nodeInfoKeep([...(result.data?.outList ?? []), ...(result.data?.inList ?? [])].map((item) => item.node).filter(Boolean));
		});
	}

	// the three answers to a note changed elsewhere
	async conflictAnswer(answer) {
		const dialog = this.dialog;
		if (dialog?.kind !== DIALOG_CONFLICT) return;
		const { noteId, node, isNewVersion } = dialog;
		if (answer === 'both') return this.dialogPatch({ isBothShown: !dialog.isBothShown });
		this.dialog = null;
		if (answer === 'mine') {
			// what is there now becomes the version this one is saved over
			const entry = this.entryById[noteId];
			this.entryById = { ...this.entryById, [noteId]: { ...entry, node, text: dialog.textTheirs, draft: { ...entry.draft, base: node.version, editBase: seqEditOf(node) } } };
			await this.noteSave(noteId, { versionBase: node.version, editBase: seqEditOf(node), isNewVersion });
		} else if (answer === 'theirs') {
			this.draftForget(noteId);
			this.entryPatch(noteId, { draft: null, isDraftFound: false, assetAskList: [] });
			await this.entryRead(noteId, { isDraftKept: false });
			this.noticeSet('Took the note as it was changed elsewhere; what you typed is given up.');
		}
		return undefined;
	}

	// an older version of a note read (read only), or back to the newest
	async versionShow(noteId, version) {
		if (!version) return this.entryPatch(noteId, { versionShown: null });
		const result = await this.api.nodeGet(this.vaultId, noteId, { version, isTextIncluded: true });
		if (result.code !== 0) return this.failSay(result, 'The version was not read');
		runInAction(() => this.entryPatch(noteId, { versionShown: { version, node: result.data.node, text: result.data.text ?? '' }, isEditing: false }));
		return undefined;
	}

	// --------------------------------------------------------------------- assets

	// where an address of a text lies: asset:{id} asked of the service (many at once), any other as it is
	assetUrlGet(src) {
		const named = nodeHrefRead(src);
		if (!named || named.kind !== KIND_ASSET) return src;
		const held = this.assetUrlById.get(named.id);
		if (held && held.expireMs - Date.now() > 60000) return held.url;
		const waiting = this.assetWaitById.get(named.id);
		if (waiting) return waiting.promise;
		let resolve;
		let reject;
		const promise = new Promise((res, rej) => { resolve = res; reject = rej; });
		this.assetWaitById.set(named.id, { promise, resolve, reject });
		if (!this.assetTimer) this.assetTimer = setTimeout(() => { this.assetTimer = null; void this.assetUrlFlush(); }, 20);
		return promise;
	}

	async assetUrlFlush() {
		const waitList = [...this.assetWaitById.entries()];
		this.assetWaitById = new Map();
		for (let at = 0; at < waitList.length; at += ASSET_URL_COUNT_MAX) {
			const part = waitList.slice(at, at + ASSET_URL_COUNT_MAX);
			const result = await this.api.assetUrlGet(this.vaultId, part.map(([id]) => id));
			for (const [id, wait] of part) {
				const answer = result.code === 0 ? result.data?.urlById?.[id] : null;
				if (answer?.url) {
					this.assetUrlById.set(id, { url: answer.url, expireMs: Number(answer.expireMs ?? Date.now() + 300000) });
					if (answer.node) runInAction(() => this.nodeInfoKeep([answer.node]));
					wait.resolve(answer.url);
				} else wait.reject(new Error(answer?.message || (result.code === 0 ? 'the file is not there' : refusalOf(result).text)));
			}
		}
	}

	async assetOpen(assetId) {
		try {
			const url = await this.assetUrlGet(`asset:${assetId}`);
			globalThis.open?.(url, '_blank', 'noopener');
		} catch (error) {
			this.noticeSet(`The file was not opened: ${String(error?.message ?? error)}`, true);
		}
	}

	// a file given to a note (pasted, dropped, picked): announced, sent straight to the bucket, confirmed.
	// answers the asset, or null (said in the status line)
	async assetUpload(noteId, file) {
		const name = file.name || `pasted-${Date.now()}.${String(file.type).split('/')[1] || 'bin'}`;
		const mime = file.type || 'application/octet-stream';
		this.noticeSet(`Sending “${name}”…`);
		const created = await this.api.assetCreate(this.vaultId, noteId, { name, mime, size: file.size });
		if (created.code !== 0) {
			this.failSay(created, `“${name}” was not sent`);
			return null;
		}
		const { node, upload } = created.data;
		try {
			const sent = await fetch(upload.url, { method: 'PUT', headers: upload.headerByName ?? {}, body: file });
			if (!sent.ok) throw new Error(`the storage answered ${sent.status}`);
		} catch (error) {
			this.noticeSet(`“${name}” was not sent: ${String(error?.message ?? error)}`, true);
			return null;
		}
		const size = await imageSizeRead(file);
		const committed = await this.api.assetCommit(this.vaultId, node.nodeId, size ?? {});
		if (committed.code !== 0) {
			this.failSay(committed, `“${name}” did not arrive`);
			return null;
		}
		runInAction(() => this.nodeInfoKeep([committed.data.node]));
		if (!this.isLink) { void this.entryEdgesRead(noteId); void this.vaultRead(); }
		this.noticeSet(`Added “${name}” to the note.`);
		return committed.data.node;
	}

	// an asset in the trash kept: the note becomes the note it belongs to
	async assetCollect(assetId, noteId) {
		const result = await this.api.assetCollect(this.vaultId, assetId, noteId);
		if (result.code !== 0) return this.failSay(result, 'The file was not kept');
		runInAction(() => { this.nodeInfoKeep([result.data.node]); if (this.dialog?.kind === DIALOG_PICK) this.dialog = null; });
		await this.changedRead({ noteIdList: [noteId], isTrash: true });
		this.noticeSet(`“${result.data.node.name}” belongs to this note now.`);
		return undefined;
	}

	// ------------------------------------------------------- making and changing

	// what was changed is read again where it shows: the tree, the topic shown, notes open, the trash
	async changedRead({ topicIdList = [], noteIdList = [], isTree = false, isTrash = false, isVault = false } = {}) {
		// the vault is read with every change: the number of its last event is said in the status line
		const waitList = [this.vaultRead()];
		if (isTree) waitList.push(this.treeRead());
		if (topicIdList.includes(this.topicId) || topicIdList.length === 0) waitList.push(this.topicRead());
		for (const noteId of noteIdList) if (this.entryById[noteId]) waitList.push(this.entryRead(noteId));
		if (isTrash && (this.trash.state === 'ready' || this.dialog?.kind === DIALOG_TRASH)) waitList.push(this.trashRead());
		if (this.view === VIEW_GRAPH) waitList.push(this.graphRead());
		await Promise.all(waitList);
	}

	// a new note or topic, in the topic one is in (or the one named): made at once with a name nobody
	// has there, which is then typed in its place
	async nodeCreate(kind, { containerId, isOpened = true } = {}) {
		if (this.busy) return undefined;
		const inId = containerId ?? (this.isTrashTopic ? this.vaultId : this.topicId || this.vaultId);
		const container = this.nodeInfoGet(inId) ?? this.vault?.node;
		const siblingList = inId === this.topicId ? this.topic.itemList.map((item) => item.node.name) : this.treeItemList.filter((item) => item.parentId === (inId === this.vaultId ? null : inId)).map((item) => item.name);
		const name = nameDefaultGet(kind, siblingList);
		this.busy = 'create';
		let result;
		if (kind === KIND_TOPIC) result = await this.api.topicCreate(this.vaultId, { containerId: inId, name });
		else {
			// a note lives in a topic: at the top of the vault it goes to Default
			const topicId = container?.kind === KIND_TOPIC ? inId : this.builtin.defaultTopicId;
			result = await this.api.noteCreate(this.vaultId, { topicId, name });
		}
		runInAction(() => { this.busy = ''; });
		if (result.code !== 0) return this.failSay(result, `The ${kind} was not made`);
		const node = result.data.node;
		runInAction(() => this.nodeInfoKeep([node]));
		await this.changedRead({ topicIdList: [node.containerId], isTree: kind === KIND_TOPIC });
		const inName = this.nodeInfoGet(node.containerId)?.name ?? '';
		this.noticeSet(`Made the ${kind} “${node.name}”${inName ? ` in “${inName}”` : ''}.`);
		if (kind === KIND_NOTE && isOpened) await this.noteOpen(node.nodeId, { isNewTab: true, isEditing: true });
		else if (kind === KIND_TOPIC) runInAction(() => { this.renameAskId = node.nodeId; });
		return node;
	}

	// a topic made at the top of the vault with the name typed where a topic is chosen (a picker of a
	// dialog), then chosen there -> the node, or undefined when it was not made (said where it was asked)
	async topicCreateNamed(name) {
		const typed = String(name ?? '').trim();
		const nameMade = typed || nameDefaultGet(KIND_TOPIC, this.treeItemList.filter((item) => item.parentId === null).map((item) => item.name));
		const result = await this.api.topicCreate(this.vaultId, { containerId: this.vaultId, name: nameMade });
		if (result.code !== 0) {
			if (this.dialog) this.dialogPatch({ message: refusalOf(result).text });
			else this.failSay(result, 'The topic was not made');
			return undefined;
		}
		const node = result.data.node;
		runInAction(() => this.nodeInfoKeep([node]));
		void this.changedRead({ topicIdList: [this.vaultId], isTree: true });
		return node;
	}

	renameAskId = '';
	renameAskEnd() { this.renameAskId = ''; }

	// a topic, a relationship or an asset renamed (a note is renamed in its own page, with its save)
	async nodeRename(nodeId, name) {
		const node = this.nodeInfoGet(nodeId);
		const next = String(name ?? '').trim();
		if (!node || !next || next === node.name) return undefined;
		const result = node.kind === KIND_NOTE
			? await this.api.noteSave(this.vaultId, nodeId, { versionBase: node.version, editBase: seqEditOf(node), name: next })
			: await this.api.nodeSet(this.vaultId, nodeId, { versionBase: node.version, name: next });
		if (result.code !== 0) return this.failSay(result, 'It was not renamed');
		runInAction(() => this.nodeInfoKeep([result.data.node]));
		await this.changedRead({ isTree: node.kind === KIND_TOPIC, noteIdList: node.kind === KIND_NOTE ? [nodeId] : [], isVault: node.kind === KIND_REL });
		this.noticeSet(`Renamed “${node.name}” to “${next}”.`);
		return undefined;
	}

	// the metadata, the description or what else a version of a topic or a relationship holds
	async nodeContentSet(nodeId, { meta, content, name }) {
		const node = this.nodeInfoGet(nodeId) ?? (this.topic.node?.nodeId === nodeId ? this.topic.node : null);
		if (!node) return false;
		const result = await this.api.nodeSet(this.vaultId, nodeId, { versionBase: node.version, meta, content, name });
		if (result.code !== 0) {
			if (this.dialog) this.dialogPatch({ message: refusalOf(result).text, isSaving: false });
			else this.failSay(result, 'It was not changed');
			return false;
		}
		runInAction(() => { this.nodeInfoKeep([result.data.node]); this.dialog = null; });
		await this.changedRead({ isTree: node.kind === KIND_TOPIC && name !== undefined, isVault: node.kind === KIND_REL });
		this.noticeSet(`Changed “${result.data.node.name}” (version ${result.data.node.version}).`);
		return true;
	}

	async nodeMove(nodeId, containerId) {
		const node = this.nodeInfoGet(nodeId);
		if (!node || node.containerId === containerId) return undefined;
		const result = await this.api.nodeMove(this.vaultId, nodeId, containerId);
		if (result.code !== 0) {
			if (this.dialog?.kind === DIALOG_MOVE) this.dialogPatch({ message: refusalOf(result).text });
			else this.failSay(result, `“${node.name}” was not moved`);
			return undefined;
		}
		runInAction(() => { this.nodeInfoKeep([result.data.node]); this.dialog = null; });
		await this.changedRead({ isTree: node.kind === KIND_TOPIC, noteIdList: node.kind === KIND_NOTE ? [nodeId] : node.kind === KIND_ASSET ? [node.containerId, containerId] : [] });
		this.noticeSet(`Moved “${node.name}” to “${this.nodeInfoGet(containerId)?.name ?? ''}”.`);
		return undefined;
	}

	// what removing a thing asks first: a topic that holds things says so
	removeOpen(nodeId) {
		const node = this.nodeInfoGet(nodeId);
		if (!node) return;
		this.dialog = { kind: DIALOG_REMOVE, node, count: 0, isChildMovedUp: false, message: '', isRunning: false };
		if (node.kind === KIND_TOPIC) {
			void Promise.all([this.api.childList(this.vaultId, nodeId, { limit: LIST_LIMIT })]).then(([result]) => runInAction(() => {
				if (this.dialog?.kind === DIALOG_REMOVE && this.dialog.node.nodeId === nodeId && result.code === 0) this.dialogPatch({ count: (result.data?.itemList ?? []).length, isCounted: true });
			}));
		}
	}

	async nodeRemove() {
		const dialog = this.dialog;
		if (dialog?.kind !== DIALOG_REMOVE) return;
		const { node } = dialog;
		this.dialogPatch({ isRunning: true, message: '' });
		const result = await this.api.nodeRemove(this.vaultId, node.nodeId, { isChildMovedUp: dialog.isChildMovedUp });
		if (result.code !== 0) {
			runInAction(() => this.dialogPatch({ isRunning: false, message: refusalOf(result).text, count: Number(result.data?.count ?? dialog.count) }));
			return;
		}
		runInAction(() => {
			this.dialog = null;
			this.nodeInfoKeep([result.data.node]);
			const tab = this.tabList.find((one) => one.noteId === node.nodeId);
			if (tab) {
				this.draftForget(node.nodeId);
				this.tabList = this.tabList.filter((one) => one !== tab);
				if (this.tabIdActive === tab.tabId) {
					const next = this.browseTabLastGet() ?? this.tabList[0];
					if (next) this.tabActivate(next.tabId);
					else this.tabIdActive = '';
				}
				const { [node.nodeId]: gone, ...rest } = this.entryById;
				this.entryById = rest;
			}
		});
		if (node.kind === KIND_TOPIC && (this.topicId === node.nodeId || this.pathList.some((one) => one.nodeId === node.nodeId))) await this.topicOpen(node.containerId || this.vaultId);
		await this.changedRead({ isTree: node.kind === KIND_TOPIC, isTrash: true, isVault: node.kind === KIND_REL });
		const assetCount = (result.data.assetTrashedList ?? []).length;
		this.noticeSet(`Moved “${node.name}” to the trash${assetCount ? `, with ${assetCount} file${assetCount === 1 ? '' : 's'} of it` : ''}. It stays there ${this.retainDay} days.`);
	}

	// ------------------------------------------------- relationships and edges

	async relCreate() {
		const draft = this.dialog;
		if (draft?.kind !== DIALOG_REL) return;
		const name = draft.name.trim() || nameDefaultGet(KIND_REL, this.relList.map((rel) => rel.name));
		this.dialogPatch({ isSaving: true, message: '' });
		const fields = { name, nameInverse: draft.nameInverse.trim() || undefined, says: draft.says.trim() || undefined, srcKindList: draft.srcKindList, dstKindList: draft.dstKindList, color: draft.color || undefined };
		const result = draft.relId
			? await this.api.nodeSet(this.vaultId, draft.relId, { name, content: { nameInverse: draft.nameInverse.trim(), says: draft.says.trim(), srcKindList: draft.srcKindList, dstKindList: draft.dstKindList, color: draft.color } })
			: await this.api.relCreate(this.vaultId, fields);
		if (result.code !== 0) return this.dialogPatch({ isSaving: false, message: refusalOf(result).text });
		const then = draft.then;
		await this.vaultRead();
		runInAction(() => { this.dialog = then ? { ...then, relId: result.data.node.nodeId } : null; });
		void this.topicRead();
		this.noticeSet(draft.relId ? `Changed the relationship “${name}”.` : `Made the relationship “${name}”.`);
		return undefined;
	}

	// an edge stated between two things, with its JSON
	async edgePut() {
		const draft = this.dialog;
		if (draft?.kind !== DIALOG_EDGE) return;
		const read = jsonObjectRead(draft.dataText);
		if (read.message) return this.dialogPatch({ message: read.message });
		if (!draft.relId || !draft.other) return this.dialogPatch({ message: 'Choose the relationship and the other thing first.' });
		const srcId = draft.isInverse ? draft.other.nodeId : draft.nodeId;
		const dstId = draft.isInverse ? draft.nodeId : draft.other.nodeId;
		this.dialogPatch({ isSaving: true, message: '' });
		const result = await this.api.edgePut(this.vaultId, { srcId, relId: draft.relId, dstId, data: read.value });
		if (result.code !== 0) return this.dialogPatch({ isSaving: false, message: refusalOf(result).text });
		runInAction(() => { this.dialog = null; });
		await this.changedRead({ topicIdList: [srcId, dstId], noteIdList: [srcId, dstId] });
		this.noticeSet('Stated the relationship.');
		return undefined;
	}

	// the JSON on an edge as it was typed (the person's part), and what its ends are bound to
	async edgeDataSave() {
		const draft = this.dialog;
		if (draft?.kind !== DIALOG_EDGE_DATA) return;
		const read = jsonObjectRead(draft.dataText);
		if (read.message) return this.dialogPatch({ message: read.message });
		const { edge } = draft;
		const patch = edgeDataPatchOf(edge.data, read.value);
		const bind = {};
		for (const end of ['src', 'rel', 'dst']) if (Number(draft.bind[end]) !== Number(edge[`${end}Bind`])) bind[end] = Number(draft.bind[end]) || 0;
		if (Object.keys(patch).length === 0 && Object.keys(bind).length === 0) return this.dialogClose();
		this.dialogPatch({ isSaving: true, message: '' });
		const result = await this.api.edgeSet(this.vaultId, {
			srcId: edge.src, relId: edge.rel, dstId: edge.dst,
			data: Object.keys(patch).length ? patch : undefined, bind: Object.keys(bind).length ? bind : undefined,
		});
		if (result.code !== 0) return this.dialogPatch({ isSaving: false, message: refusalOf(result).text });
		runInAction(() => { this.dialog = null; });
		await this.changedRead({ topicIdList: [edge.src, edge.dst], noteIdList: [edge.src, edge.dst] });
		this.noticeSet('Changed what the relationship says.');
		return undefined;
	}

	async edgeEnd(edge) {
		const result = await this.api.edgeEnd(this.vaultId, { srcId: edge.src, relId: edge.rel, dstId: edge.dst });
		if (result.code !== 0) return this.failSay(result, 'The relationship was not ended');
		await this.changedRead({ topicIdList: [edge.src, edge.dst], noteIdList: [edge.src, edge.dst] });
		this.noticeSet('Ended the relationship.');
		return undefined;
	}

	// a topic collects a thing that lives elsewhere (a side topic of a note)
	async collectPut(topicId, dstId) {
		const result = await this.api.edgePut(this.vaultId, { srcId: topicId, relId: REL_COLLECT, dstId });
		if (result.code !== 0) {
			if (this.dialog?.kind === DIALOG_PICK) this.dialogPatch({ message: refusalOf(result).text });
			else this.failSay(result, 'It was not collected');
			return undefined;
		}
		runInAction(() => { this.dialog = null; });
		await this.changedRead({ topicIdList: [topicId], noteIdList: [dstId] });
		this.noticeSet(`“${this.nodeInfoGet(topicId)?.name ?? 'The topic'}” collects “${this.nodeInfoGet(dstId)?.name ?? 'it'}” now.`);
		return undefined;
	}

	// ------------------------------------------------------------------ the trash

	async trashOpen() {
		this.dialog = { kind: DIALOG_TRASH };
		await this.trashRead();
	}

	async trashRead() {
		const vaultId = this.vaultId;
		this.trash = { ...this.trash, state: this.trash.itemList.length ? 'ready' : 'loading', message: '' };
		const result = await this.api.trashList(vaultId, { limit: LIST_LIMIT });
		if (vaultId !== this.vaultId) return;
		runInAction(() => {
			this.timeNowMs = Date.now();
			if (result.code !== 0) this.trash = { state: 'error', message: refusalOf(result).text, itemList: [], retainDay: this.retainDay };
			else this.trash = { state: 'ready', message: '', itemList: result.data?.itemList ?? [], retainDay: Number(result.data?.retainDay ?? this.retainDay) };
		});
	}

	async nodeRestore(node) {
		const result = await this.api.nodeRestore(this.vaultId, node.nodeId);
		if (result.code !== 0) return this.failSay(result, `“${node.name}” was not restored`);
		runInAction(() => this.nodeInfoKeep([result.data.node]));
		await this.changedRead({ isTree: node.kind === KIND_TOPIC, isTrash: true, noteIdList: [node.nodeId, result.data.node.containerId] });
		this.noticeSet(`Restored “${node.name}” to “${this.nodeInfoGet(result.data.node.containerId)?.name ?? 'where it lay'}”.`);
		return undefined;
	}

	async nodePurge(node) {
		const result = await this.api.nodePurge(this.vaultId, node.nodeId);
		if (result.code !== 0 && result.data?.reason !== 'removeUnfinished') return this.failSay(result, `“${node.name}” was not removed`);
		runInAction(() => { if (this.dialog?.kind === DIALOG_REMOVE) this.dialog = { kind: DIALOG_TRASH }; });
		await this.changedRead({ isTrash: true });
		this.noticeSet(`Removed “${node.name}” for good.`);
		return undefined;
	}

	// ----------------------------------------------------------------- finding

	// names found by a part of them: what the quick open, the "[[" of the editor and every picker of
	// a thing ask. with nothing typed: the notes changed lately. -> { hitList, source, reason, message }
	async searchRun(query, { kindList = [KIND_NOTE, KIND_TOPIC], limit = SEARCH_LIMIT } = {}) {
		const text = String(query ?? '').trim();
		if (!this.vaultId) return { hitList: [], source: '', message: '' };
		if (text === '') {
			const result = await this.api.recentList(this.vaultId, { kind: kindList.includes(KIND_NOTE) ? KIND_NOTE : kindList[0], limit: 12 });
			if (result.code !== 0) return { hitList: [], source: '', message: refusalOf(result).text, isError: true };
			return { hitList: (result.data?.nodeList ?? []).map((node) => ({ node, markList: [] })), source: 'recent', message: '' };
		}
		const result = await this.api.nodeSearch(this.vaultId, text, { kindList, limit });
		if (result.code !== 0) return { hitList: [], source: '', message: refusalOf(result).text, isError: true };
		runInAction(() => this.nodeInfoKeep((result.data?.hitList ?? []).map((hit) => hit.node)));
		return {
			hitList: result.data?.hitList ?? [], source: result.data?.source ?? 'index', reason: result.data?.reason ?? '',
			message: result.data?.source === 'table' ? 'Only names that begin with what you type are found: the index does not answer now.' : '',
		};
	}

	quickOpen() {
		if (!this.vaultId) return;
		this.quick = { isOpen: true, query: '', hitList: [], index: 0, state: 'loading', source: '', message: '' };
		void this.quickRun('');
	}

	quickClose() { this.quick = { ...this.quick, isOpen: false }; }

	quickQuerySet(query) {
		this.quick = { ...this.quick, query, state: 'loading' };
		const token = ++this.searchToken;
		setTimeout(() => { if (token === this.searchToken) void this.quickRun(query, token); }, query.trim() ? SEARCH_WAIT_MS : 0);
	}

	async quickRun(query, token = ++this.searchToken) {
		const found = await this.searchRun(query);
		if (token !== this.searchToken) return;
		runInAction(() => { this.quick = { ...this.quick, hitList: found.hitList, index: 0, state: found.isError ? 'error' : 'ready', source: found.source, message: found.message }; });
	}

	quickStep(step) {
		const count = this.quick.hitList.length;
		if (count) this.quick = { ...this.quick, index: (this.quick.index + step + count) % count };
	}

	quickIndexSet(index) { if (index !== this.quick.index) this.quick = { ...this.quick, index }; }

	quickChoose(index = this.quick.index, { isNewTab = false } = {}) {
		const hit = this.quick.hitList[index];
		if (!hit) return;
		this.quick = { ...this.quick, isOpen: false };
		this.nodeGo(hit.node, { isNewTab });
	}

	// ----------------------------------------------- what changed elsewhere

	// the window is shown again: the events of the vault after the number known say what to read again
	async changeLook() {
		if (this.isLink || !this.vaultId || this.status !== 'ready') return;
		const vaultId = this.vaultId;
		const result = await this.api.eventList(vaultId, { seqAfter: this.seq, limit: 200 });
		if (result.code !== 0 || vaultId !== this.vaultId) return;
		const eventList = result.data?.eventList ?? [];
		const seq = Number(result.data?.seq ?? this.seq);
		if (eventList.length === 0) {
			runInAction(() => { this.seq = Math.max(this.seq, seq); });
			return;
		}
		const idSet = new Set();
		for (const event of eventList) for (const key of ['node', 'container', 'src', 'dst', 'from', 'to']) if (event[key]?.id) idSet.add(event[key].id);
		const noteIdList = Object.keys(this.entryById).filter((noteId) => idSet.has(noteId));
		runInAction(() => { this.seq = Math.max(this.seq, seq); });
		// a note open with nothing typed is read again; one with a draft keeps it, and its save will say
		// that it changed elsewhere
		await Promise.all([
			this.vaultRead(), this.treeRead(), this.topicRead(),
			...noteIdList.filter((noteId) => !this.entryById[noteId]?.draft).map((noteId) => this.entryRead(noteId)),
			...(this.view === VIEW_GRAPH ? [this.graphRead()] : []),
		]);
		const waiting = noteIdList.filter((noteId) => this.entryById[noteId]?.draft).length;
		this.noticeSet(`${eventList.length} change${eventList.length === 1 ? '' : 's'} made elsewhere ${eventList.length === 1 ? 'was' : 'were'} read${waiting ? `; ${waiting} note${waiting === 1 ? '' : 's'} you are writing changed too` : ''}.`);
	}

	async refresh() {
		await Promise.all([this.vaultRead(), this.treeRead(), this.topicRead(), ...(this.entryActive && !this.entryActive.draft ? [this.entryRead(this.entryActive.noteId)] : [])]);
		this.noticeSet('Read the vault again.');
	}

	// ------------------------------------------------------------ a note by a link

	// the portal Shared: the one note of the link, with what the link may do
	async linkLoad() {
		this.status = 'loading';
		const got = await this.api.nodeGet('', '', { isTextIncluded: true });
		if (got.code !== 0) {
			runInAction(() => { this.status = 'error'; this.refusal = refusalOf(got); });
			return;
		}
		const node = got.data.node;
		runInAction(() => {
			this.vaultId = node.vaultId;
			this.status = 'ready';
			this.tabList = [{ tabId: `n:${node.nodeId}`, noteId: node.nodeId }];
			this.tabIdActive = `n:${node.nodeId}`;
		});
		void this.compRead();
		await this.entryRead(node.nodeId);
	}

	// ---------------------------------------------------------------------- keys

	// the keys of the portal (one handler at the window). a key typed in a field is the field's unless
	// it holds Ctrl or ⌘
	keyDown(event, { isTextFocused }) {
		const isMod = event.ctrlKey || event.metaKey;
		const key = String(event.key ?? '').toLowerCase();
		const take = () => { event.preventDefault(); event.stopPropagation(); };
		if (isMod && !event.shiftKey && !event.altKey && key === 's') {
			take();
			const entry = this.entryActive;
			if (entry?.draft) void this.noteSave(entry.noteId);
			else if (entry) this.noticeSet('Nothing to save: nothing was typed.');
			return;
		}
		if (this.dialog || this.quick.isOpen) return;
		if (isMod && !event.shiftKey && !event.altKey && key === 'e') {
			const entry = this.entryActive;
			if (entry) { take(); this.editSet(entry.noteId, !entry.isEditing); }
			return;
		}
		if (this.isLink) return;
		if (isMod && !event.shiftKey && !event.altKey && key === 'q') { take(); this.quickOpen(); return; }
		// Ctrl+N is the browser's own (a new window) in most browsers: Alt+N makes a note everywhere
		if (((isMod && !event.shiftKey) || (event.altKey && !isMod)) && key === 'n' && !isTextFocused) { take(); void this.nodeCreate(KIND_NOTE); }
	}

	dispose() {
		for (const timer of this.draftTimerById.values()) clearTimeout(timer);
	}
}

// the width and height of a picture, read in the page (kept with the asset)
function imageSizeRead(file) {
	if (!/^image\//.test(String(file?.type ?? '')) || typeof globalThis.createImageBitmap !== 'function') return Promise.resolve(null);
	return globalThis.createImageBitmap(file).then((bitmap) => {
		const size = { width: bitmap.width, height: bitmap.height };
		bitmap.close?.();
		return size;
	}, () => null);
}

// the kinds a picker of a thing offers, by what is asked for
export const PICK_KIND_TOPIC = Object.freeze([KIND_TOPIC]);
export const PICK_KIND_ANY = Object.freeze([KIND_NOTE, KIND_TOPIC]);
export { REL_REFER };
