import { makeAutoObservable, observable, runInAction } from 'mobx';
import { KIND_DIR, refusalOf } from './vault-format.js';
import { folderOptionListOf, folderTextRead, pathKey } from './vault-move.js';

// The folders of a vault found as a person types where something goes: the state behind the field
// of a folder (VaultFolderField.jsx) of a dialog that makes a note or a folder. A part of a path
// anywhere in it finds a folder ("a/b" finds aa/bb/), as in the dialog of a move, whose store keeps
// the same state its own way (VaultMoveStore.js).
//
//   new VaultFolderFind({ host })     host: the VaultStore (api, vaultId)
//   text         what the field holds ("a/b/", "/": the root)
//   path         the folder it names ('' the root)
//   isNew        that folder is not there yet (typed and not found, or chosen as "Create folder")
//   optionList   what the field offers (vault-move.js: folderOptionListOf)

const FOLDER_DEBOUNCE_MS = 160;
const FOLDER_LIMIT = 30;

export class VaultFolderFind {
	text = '/';
	isNewChosen = false;
	found = { hitList: [], state: 'idle', message: '', isExactFound: false };

	constructor({ host }) {
		this.host = host;
		this.seq = 0;
		this.timer = null;
		makeAutoObservable(this, { host: false, seq: false, timer: false, found: observable.ref }, { autoBind: true });
	}

	get path() {
		return folderTextRead(this.text);
	}

	get isNew() {
		if (!this.path) return false;
		if (this.isNewChosen) return true;
		return this.found.state === 'ready' && !this.found.isExactFound
			&& !this.found.hitList.some((hit) => hit.file?.kind === KIND_DIR && pathKey(hit.file.path) === pathKey(this.path));
	}

	get optionList() {
		return folderOptionListOf({ text: this.text, hitList: this.found.hitList, isExactFound: this.found.isExactFound });
	}

	// whether the folder typed is known to be there, or to be new: false while it is still looked for
	get isKnown() {
		return !this.path || this.found.state === 'ready';
	}

	reset(text = '/') {
		this.text = text;
		this.isNewChosen = false;
		this.search(0);
	}

	stop() {
		clearTimeout(this.timer);
		this.seq += 1;
	}

	textSet(textInput) {
		const text = String(textInput ?? '');
		if (text === this.text) return;
		this.text = text;
		this.isNewChosen = false;
		this.search(FOLDER_DEBOUNCE_MS);
	}

	choose(option, labelOf) {
		if (!option || option.isDisabled) return;
		this.text = labelOf(option.path);
		this.isNewChosen = option.kind === 'create';
		this.search(0);
	}

	search(delay) {
		clearTimeout(this.timer);
		const seq = ++this.seq;
		const path = this.path;
		if (!path) {
			this.found = { hitList: [], state: 'ready', message: '', isExactFound: false };
			return;
		}
		this.found = { ...this.found, state: 'loading' };
		const vaultId = this.host.vaultId;
		this.timer = setTimeout(async () => {
			const [found, exact] = await Promise.all([
				this.host.api.fileSearch(vaultId, path, 'path', FOLDER_LIMIT, { kind: KIND_DIR }),
				this.host.api.fileGet(vaultId, { path }),
			]);
			runInAction(() => {
				if (seq !== this.seq) return;
				const isExactFound = exact.code === 0 && exact.data?.file?.kind === KIND_DIR;
				if (found.code !== 0) {
					this.found = { hitList: [], state: 'error', message: refusalOf(found).text, isExactFound };
					return;
				}
				this.found = { hitList: (found.data?.hitList ?? []).filter((hit) => hit?.file?.kind === KIND_DIR), state: 'ready', message: '', isExactFound };
			});
		}, delay);
	}
}
