import { makeAutoObservable, observable, runInAction } from 'mobx';
import { KIND_DIR, refusalOf } from './vault-format.js';
import {
	LINK_DONE, LINK_FAILED, LINK_PENDING, LINK_PROCESSING, MOVE_DONE, MOVE_FAILED, MOVE_WAITING, OPTION_CREATE,
	folderLabelOf, folderOptionListOf, folderTextRead, linkRowListOf, moveIsEnded, nameSplit, nameWhy, pathBuild, pathKey, pathNewWhy, pathParent, planSummaryOf,
} from './vault-move.js';

// Moving or renaming a file of the vault shown (../../doc/README.md#moving-a-file): the dialog, the
// folders found as a person types, what the move would do (a dry run, asked as the path changes), and
// the move itself while the agent does it (polled until it ends). One store beside the store of the
// reader (VaultStore), which it is handed as its host and asks for the vault, the api and what follows
// a move (the tree, the tabs, the notes read again).
//
//   new VaultMoveStore({ host })
//     host   the VaultStore: api, vaultId, isAgentOnline, isMoveAllowed / moveWhy, fileGet, filesKeep,
//            noticeSet, moveFollow(job) (what the reader reads again once a move ended)
//
//   dialog   null, or the move being made ready (view form) or watched (view progress):
//            { fileId, kind, pathOld, ext, nameText, folderText, isFolderNew, isLinkUpdated, view }
//   folder   the folders found for what is typed: { hitList, state, message, isExactFound }
//   plan     the dry run of the move as it stands in the dialog: { state, pathNew, value, message, reason }
//   job      the move made (one at a time): { vaultId, moveId, fileId, pathOld, pathNew, move, message }
//            kept after it ended until another starts, so the status line says how it went

const FOLDER_DEBOUNCE_MS = 160;
const FOLDER_LIMIT = 30;
const PLAN_DEBOUNCE_MS = 350;
const POLL_MS = 700;
const VIEW_FORM = 'form';
export const VIEW_PROGRESS = 'progress';

export class VaultMoveStore {
	dialog = null;
	folder = { hitList: [], state: 'idle', message: '', isExactFound: false };
	plan = { state: 'idle', pathNew: '', value: null, message: '', reason: '' };
	job = null;
	isStarting = false;

	constructor({ host }) {
		this.host = host;
		this.folderSeq = 0;
		this.planSeq = 0;
		this.folderTimer = null;
		this.planTimer = null;
		this.pollTimer = null;
		makeAutoObservable(this, {
			host: false, folderSeq: false, planSeq: false, folderTimer: false, planTimer: false, pollTimer: false,
			dialog: observable.ref, folder: observable.ref, plan: observable.ref, job: observable.ref,
		}, { autoBind: true });
	}

	// ---------------------------------------------------------------- what is read

	get api() {
		return this.host.api;
	}

	get folderPath() {
		return this.dialog ? folderTextRead(this.dialog.folderText) : '';
	}

	get pathNew() {
		return this.dialog ? pathBuild(this.folderPath, this.dialog.nameText, this.dialog.ext) : '';
	}

	get nameWhy() {
		return this.dialog ? nameWhy(`${this.dialog.nameText}${this.dialog.ext}`) : '';
	}

	get pathWhy() {
		if (!this.dialog) return '';
		if (this.nameWhy) return this.nameWhy;
		return pathNewWhy(this.dialog.pathOld, this.pathNew, this.dialog.kind);
	}

	// the folder chosen is a new one: typed and not found (or chosen as "Create folder")
	get isFolderNew() {
		if (!this.dialog || !this.folderPath) return false;
		if (this.dialog.isFolderNew) return true;
		return this.folder.state === 'ready' && !this.folder.isExactFound
			&& !this.folder.hitList.some((hit) => hit.file?.kind === KIND_DIR && pathKey(hit.file.path) === pathKey(this.folderPath));
	}

	get folderOptionList() {
		return folderOptionListOf({ text: this.dialog?.folderText ?? '', hitList: this.folder.hitList, isExactFound: this.folder.isExactFound });
	}

	get planSummary() {
		return planSummaryOf(this.plan.value, this.dialog?.isLinkUpdated !== false);
	}

	get planRowList() {
		return linkRowListOf(this.plan.value);
	}

	// why Move is greyed: '' when it is not
	get moveWhy() {
		if (!this.dialog) return '';
		if (this.host.moveWhy) return this.host.moveWhy;
		if (this.job && !moveIsEnded(this.job.move)) return 'Another move of this vault is running: wait until it ends.';
		if (this.pathWhy) return this.pathWhy;
		if (!this.host.isAgentOnline) return 'The agent of this vault is away: it is the one moving the file.';
		if (this.plan.pathNew !== this.pathNew || this.plan.state === 'loading' || this.plan.state === 'idle') return 'Looking at what the move would change…';
		if (this.plan.state === 'error') return this.plan.message || 'The move would not be made.';
		if (this.isStarting) return 'Starting…';
		return '';
	}

	get jobRowList() {
		return linkRowListOf(this.job?.move);
	}

	// how far the links of the move are: { writeCount, doneCount, failedCount, processingCount }
	get jobCount() {
		const rowList = this.jobRowList;
		const countOf = (state) => rowList.filter((row) => row.state === state).length;
		const count = this.job?.move?.countByState;
		const of = (state) => (count && typeof count === 'object' ? Number(count[state]) || 0 : countOf(state));
		const doneCount = of(LINK_DONE);
		const failedCount = of(LINK_FAILED);
		const processingCount = of(LINK_PROCESSING);
		const writeCount = doneCount + failedCount + processingCount + of(LINK_PENDING);
		return { writeCount, doneCount, failedCount, processingCount };
	}

	get isJobRunning() {
		return Boolean(this.job) && !moveIsEnded(this.job.move);
	}

	// ------------------------------------------------------------------ the dialog

	open(fileId) {
		if (this.isJobRunning) {
			this.panelOpen();
			return;
		}
		const file = this.host.fileGet(fileId);
		if (!file || file.kind === KIND_DIR) {
			this.host.noticeSet('Only a note or a file is moved here, not a folder.', true);
			return;
		}
		const { base, ext } = nameSplit(file);
		const folderPath = pathParent(file.path);
		this.dialog = {
			fileId: file.fileId, kind: file.kind, pathOld: file.path, ext, nameText: base,
			folderText: folderLabelOf(folderPath), isFolderNew: false, isLinkUpdated: true, view: VIEW_FORM,
		};
		this.plan = { state: 'idle', pathNew: '', value: null, message: '', reason: '' };
		this.folderSearch(0);
	}

	close() {
		if (!this.dialog) return;
		clearTimeout(this.folderTimer);
		clearTimeout(this.planTimer);
		this.folderSeq += 1;
		this.planSeq += 1;
		this.dialog = null;
	}

	nameTextSet(text) {
		if (!this.dialog) return;
		this.dialog = { ...this.dialog, nameText: String(text ?? '') };
		this.planAsk();
	}

	// what is typed in the field of the folder
	folderTextSet(text) {
		if (!this.dialog) return;
		const folderText = String(text ?? '');
		if (folderText === this.dialog.folderText) return;
		this.dialog = { ...this.dialog, folderText, isFolderNew: false };
		this.folderSearch(FOLDER_DEBOUNCE_MS);
		this.planAsk();
	}

	// an option of the field chosen: a folder found, or "Create folder"
	folderChoose(option) {
		if (!this.dialog || !option || option.isDisabled) return;
		this.dialog = { ...this.dialog, folderText: folderLabelOf(option.path), isFolderNew: option.kind === OPTION_CREATE };
		this.planAsk();
	}

	linkUpdateSet(isLinkUpdated) {
		if (!this.dialog) return;
		this.dialog = { ...this.dialog, isLinkUpdated: Boolean(isLinkUpdated) };
		this.planAsk(0);
	}

	// the folders holding what is typed, a part anywhere in their path ("a/b" finds "aa/bb"), and
	// whether a folder of exactly that path is there. the answer of the latest asking alone is kept
	folderSearch(delay = FOLDER_DEBOUNCE_MS) {
		clearTimeout(this.folderTimer);
		const seq = ++this.folderSeq;
		const path = this.folderPath;
		if (!path) {
			this.folder = { hitList: [], state: 'ready', message: '', isExactFound: false };
			return;
		}
		this.folder = { ...this.folder, state: 'loading' };
		const vaultId = this.host.vaultId;
		this.folderTimer = setTimeout(async () => {
			const [found, exact] = await Promise.all([
				this.api.fileSearch(vaultId, path, 'path', FOLDER_LIMIT, { kind: KIND_DIR }),
				this.api.fileGet(vaultId, { path }),
			]);
			runInAction(() => {
				if (seq !== this.folderSeq || !this.dialog) return;
				const isExactFound = exact.code === 0 && exact.data?.file?.kind === KIND_DIR;
				if (found.code !== 0) {
					this.folder = { hitList: [], state: 'error', message: refusalOf(found).text, isExactFound };
					return;
				}
				const hitList = (found.data?.hitList ?? []).filter((hit) => hit?.file?.kind === KIND_DIR);
				this.folder = { hitList, state: 'ready', message: '', isExactFound };
			});
		}, delay);
	}

	// what the move would do as it now stands (a dry run), a moment after the last change
	planAsk(delay = PLAN_DEBOUNCE_MS) {
		clearTimeout(this.planTimer);
		const seq = ++this.planSeq;
		if (!this.dialog || this.pathWhy) {
			this.plan = { state: 'idle', pathNew: this.pathNew, value: null, message: '', reason: '' };
			return;
		}
		const pathNew = this.pathNew;
		const { fileId, isLinkUpdated } = this.dialog;
		this.plan = { ...this.plan, state: 'loading', pathNew };
		const vaultId = this.host.vaultId;
		this.planTimer = setTimeout(async () => {
			const result = await this.api.fileMove(vaultId, { fileId, pathNew, isLinkUpdated, isDryRun: true });
			runInAction(() => {
				if (seq !== this.planSeq || !this.dialog) return;
				if (result.code !== 0) {
					this.plan = { state: 'error', pathNew, value: null, message: refusalOf(result).text, reason: String(result.data?.reason ?? '') };
					return;
				}
				this.plan = { state: 'ready', pathNew, value: result.data?.plan ?? null, message: '', reason: '' };
			});
		}, delay);
	}

	// ------------------------------------------------------------------- the move

	async start() {
		if (!this.dialog || this.moveWhy) return;
		const { fileId, pathOld, isLinkUpdated } = this.dialog;
		const pathNew = this.pathNew;
		const vaultId = this.host.vaultId;
		this.isStarting = true;
		const result = await this.api.fileMove(vaultId, { fileId, pathNew, isLinkUpdated, isDryRun: false });
		runInAction(() => {
			this.isStarting = false;
			if (result.code !== 0) {
				this.plan = { state: 'error', pathNew, value: this.plan.value, message: refusalOf(result).text, reason: String(result.data?.reason ?? '') };
				return;
			}
			const moveId = String(result.data?.moveId ?? '');
			const plan = result.data?.plan ?? this.plan.value ?? {};
			this.job = { vaultId, moveId, fileId, pathOld, pathNew, move: { ...plan, moveId, state: MOVE_WAITING }, message: '' };
			this.dialog = { ...this.dialog, view: VIEW_PROGRESS };
		});
		if (result.code === 0) this.poll();
	}

	poll() {
		clearTimeout(this.pollTimer);
		this.pollTimer = setTimeout(async () => {
			const job = this.job;
			if (!job || moveIsEnded(job.move)) return;
			const result = await this.api.moveGet(job.vaultId, job.moveId);
			runInAction(() => {
				if (this.job?.moveId !== job.moveId) return;
				if (result.code === 0 && result.data?.move) this.job = { ...this.job, move: result.data.move, message: '' };
				else if (result.code !== 0) this.job = { ...this.job, message: refusalOf(result).text };
			});
			if (moveIsEnded(this.job?.move)) {
				this.host.moveFollow(this.job);
				return;
			}
			this.poll();
		}, POLL_MS);
	}

	// the panel of the move shown again (the status line, the key once more)
	panelOpen() {
		const job = this.job;
		if (!job) return;
		this.dialog = { fileId: job.fileId, kind: '', pathOld: job.pathOld, ext: '', nameText: '', folderText: '', isFolderNew: false, isLinkUpdated: job.move?.isLinkUpdated !== false, view: VIEW_PROGRESS };
	}

	// the vault shown changed: the dialog goes, a move running goes on and is still watched
	vaultLeft() {
		this.close();
	}

	stop() {
		clearTimeout(this.pollTimer);
		clearTimeout(this.folderTimer);
		clearTimeout(this.planTimer);
	}

	get isJobFailed() {
		return this.job?.move?.state === MOVE_FAILED;
	}

	get isJobDone() {
		return this.job?.move?.state === MOVE_DONE;
	}
}
