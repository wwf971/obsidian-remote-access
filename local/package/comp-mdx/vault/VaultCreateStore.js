import { makeAutoObservable, observable, runInAction } from 'mobx';
import { refusalOf } from './vault-format.js';
import { folderNewWhy, folderLabelOf } from './vault-move.js';
import { folderPathOf, nameNewWhy, notePathOf } from './vault-edit.js';
import { VaultFolderFind } from './VaultFolderFind.js';

// Making a note or a folder in the vault shown (../../doc/README.md#a-new-note-a-new-folder): the
// dialog, the folder it goes to (found as a person types, as in a move), its name, and the making
// itself (noteCreate, folderCreate: the agent of the vault makes it on the disk at home). One store
// beside the store of the reader (VaultStore), its host, which follows once it is made
// (host.createFollow: the tree read again, a new note opened to be written).
//
//   new VaultCreateStore({ host })
//   dialog   null, or { kind: note | folder, nameText, isMaking, message }
//   folder   the field of the folder (VaultFolderFind)

export const CREATE_NOTE = 'note';
export const CREATE_FOLDER = 'folder';

export class VaultCreateStore {
	dialog = null;

	constructor({ host }) {
		this.host = host;
		this.folder = new VaultFolderFind({ host });
		makeAutoObservable(this, { host: false, folder: false, dialog: observable.ref }, { autoBind: true });
	}

	get path() {
		if (!this.dialog) return '';
		return this.dialog.kind === CREATE_NOTE ? notePathOf(this.folder.text, this.dialog.nameText) : folderPathOf(this.folder.text, this.dialog.nameText);
	}

	get nameWhy() {
		if (!this.dialog) return '';
		return nameNewWhy(this.dialog.nameText, this.dialog.kind === CREATE_NOTE ? '.md' : '');
	}

	// why Create is greyed: '' when it is not
	get createWhy() {
		if (!this.dialog) return '';
		if (this.host.editWhy) return this.host.editWhy;
		if (this.nameWhy) return this.nameWhy;
		if (this.folder.path && this.folder.isNew && folderNewWhy(this.folder.path)) return folderNewWhy(this.folder.path);
		if (!this.host.isAgentOnline) return 'The local agent of this vault is away: it is the one that makes it on the disk at home.';
		if (this.dialog.isMaking) return 'It is being made.';
		return '';
	}

	open(kind, folderPath = '') {
		this.dialog = { kind: kind === CREATE_FOLDER ? CREATE_FOLDER : CREATE_NOTE, nameText: '', isMaking: false, message: '' };
		this.folder.reset(folderLabelOf(folderPath));
	}

	close() {
		if (!this.dialog) return;
		this.folder.stop();
		this.dialog = null;
	}

	nameTextSet(text) {
		if (!this.dialog) return;
		this.dialog = { ...this.dialog, nameText: String(text ?? ''), message: '' };
	}

	folderChoose(option) {
		this.folder.choose(option, folderLabelOf);
	}

	async start() {
		if (!this.dialog || this.createWhy) return;
		const { kind } = this.dialog;
		const path = this.path;
		const vaultId = this.host.vaultId;
		this.dialog = { ...this.dialog, isMaking: true, message: '' };
		const result = kind === CREATE_NOTE ? await this.host.api.noteCreate(vaultId, { path }) : await this.host.api.folderCreate(vaultId, path);
		if (vaultId !== this.host.vaultId) return;
		if (result.code !== 0) {
			runInAction(() => {
				if (!this.dialog) return;
				const reason = String(result.data?.reason ?? '');
				const message = reason === 'targetExists' ? `Something lies at ${result.data?.path ?? path} already: give it another name.`
					: reason === 'scanRunning' ? 'The local agent is busy with this vault (a scan or a move): nothing was made. Try again in a moment.'
						: reason === 'accessReadOnly' ? 'The share this vault lies on is mounted read only at the agent: nothing was made. Mount it read and write in the portal Manage.'
							: refusalOf(result).text;
				this.dialog = { ...this.dialog, isMaking: false, message };
			});
			return;
		}
		runInAction(() => { this.dialog = null; });
		this.folder.stop();
		await this.host.createFollow({ kind, file: result.data?.file ?? null, folderNewList: result.data?.folderNewList ?? [] });
	}
}
