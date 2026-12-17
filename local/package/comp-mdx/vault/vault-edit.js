// Editing a note, as the page reads it (../../doc/README.md#editing-a-note): where a draft is kept,
// what a link typed with the autocomplete is written as, what a refusal of a save means, and the
// path of a note or a folder that is made. No state and no React here: VaultStore.js holds the
// state, VaultNote.jsx and VaultEdit.jsx draw it. Pure: tested by vault-edit.test.js.

import { KIND_NOTE, fileTitleOf, filePathShownOf } from './vault-format.js';
import { NOTE_EXT, folderTextRead, nameWhy, pathBuild, pathKey } from './vault-move.js';

// ---------------------------------------------------------------------- drafts

export const DRAFT_KEEPER_NAME = 'obsidian-remote';

// the key a draft is kept under: whose vault (the space of the account, or the link), the vault, the note
export const draftKeyOf = (scope, vaultId, fileId) => `${String(scope || 'account')}/${String(vaultId ?? '')}/${String(fileId ?? '')}`;
export const draftPrefixOf = (scope, vaultId) => `${String(scope || 'account')}/${String(vaultId ?? '')}/`;

// whether a text differs from the note as it was read: what "not saved yet" means. a note read with
// Windows line endings is handed to the editor with plain ones, so the two are compared without them
export const textIsSame = (one, other) => String(one ?? '').replace(/\r\n/g, '\n') === String(other ?? '').replace(/\r\n/g, '\n');

// --------------------------------------------------------------- the autocomplete

// what is typed after "[[": a part of a path, then an optional "#heading" and an optional "|alias",
// which are kept as typed and written into the link
//   "home ser"            -> { query: 'home ser', heading: '', alias: '' }
//   "home#first steps"    -> { query: 'home', heading: 'first steps', alias: '' }
//   "home|the server"     -> { query: 'home', heading: '', alias: 'the server' }
export function linkParamRead(paramInput) {
	const param = String(paramInput ?? '');
	const bar = param.indexOf('|');
	const head = bar < 0 ? param : param.slice(0, bar);
	const alias = bar < 0 ? '' : param.slice(bar + 1);
	const hash = head.indexOf('#');
	return { query: (hash < 0 ? head : head.slice(0, hash)).trim(), heading: hash < 0 ? '' : head.slice(hash + 1).trim(), alias: alias.trim() };
}

// the target of a link to a file, written as Obsidian would (its "shortest path" way): the name
// alone when it finds one file, the path from the root of the vault when another file has that name
//   file       the file chosen
//   hitList    what the search listed with it: where another file of that name would be
//   isNameSure whether the list can be trusted for that (the agent's search finds every path holding
//              what was typed; the table, while the agent is away, only paths that begin with it)
export function linkTargetOf(file, hitList = [], isNameSure = true) {
	const isNote = file?.kind === KIND_NOTE;
	const name = isNote ? fileTitleOf(file) : String(file?.name ?? '');
	const path = isNote ? filePathShownOf(file) : String(file?.path ?? '');
	if (!name) return path;
	if (!isNameSure) return path;
	const nameKey = name.normalize('NFC').toLowerCase();
	const isShared = (hitList ?? []).some((hit) => {
		const other = hit?.file;
		if (!other || other.fileId === file.fileId) return false;
		const otherName = other.kind === KIND_NOTE ? fileTitleOf(other) : String(other.name ?? '');
		return otherName.normalize('NFC').toLowerCase() === nameKey;
	});
	return isShared ? path : name;
}

// the link written into the note: [[target]], with what was typed of a heading and an alias;
// isEmbed: shown in place (![[…]])
export function linkTextOf({ file, hitList, isNameSure = true, heading = '', alias = '', isEmbed = false }) {
	const target = linkTargetOf(file, hitList, isNameSure);
	return `${isEmbed ? '!' : ''}[[${target}${heading ? `#${heading}` : ''}${alias ? `|${alias}` : ''}]]`;
}

// ---------------------------------------------------------------------- a save

export const SAVE_CONFLICT = 'conflict';
export const SAVE_RETRY = 'retry';
export const SAVE_REFUSED = 'refused';

const SAVE_TEXT_BY_REASON = {
	scanRunning: 'The local agent is busy with this vault (a scan or a move): nothing was written. Save again in a moment.',
	agentAway: 'The local agent of this vault is away: it is the one that writes the note. Your changes stay in this browser; save again when it is back.',
	agentTimeout: 'The local agent did not answer in time: nothing was written. Save again.',
	textGone: 'The local agent took too long: nothing was written. Save again.',
	agentOutdated: 'The local agent of this vault is too old to write notes: install its newer version, then save again.',
	vaultReadOnly: 'This vault is read only: nothing was written. Make it editable in the portal Manage (its settings).',
	accessReadOnly: 'The share this vault lies on is mounted read only at the agent: nothing was written. Mount it read and write in the portal Manage.',
	linkReadOnly: 'This link reads the vault: it writes nothing.',
	noteNotText: 'This file is no text the page can write (it is not UTF-8): nothing was written.',
};
const SAVE_RETRY_SET = new Set(['scanRunning', 'agentAway', 'agentTimeout', 'textGone']);

// what an answer of noteWrite that is no success means: { kind, reason, text }
//   conflict   the note on the disk is another one than the page read: the person chooses
//   retry      nothing was written, and saving again may work
//   refused    nothing was written, and saving again will not help
export function saveRefusalOf(result) {
	const code = Number(result?.code);
	const reason = String(result?.data?.reason ?? '');
	if (code === -2 && reason === 'noteChanged') return { kind: SAVE_CONFLICT, reason, text: 'This note was changed on the disk at home since you started: nothing was written.' };
	let text = SAVE_TEXT_BY_REASON[reason] ?? '';
	if (!text && code === -10) text = 'This note is too long to be written from here (2 MB at most): nothing was written.';
	if (!text && code === -7) text = 'Nobody is signed in: sign in, then save again. Your changes stay in this browser.';
	if (!text && code === -9) text = 'The service was not reached: nothing was written. Check the connection and save again.';
	if (!text) text = `${String(result?.message || 'The service refused, without saying why')}: nothing was written.`;
	const isRetry = SAVE_RETRY_SET.has(reason) || code === -9 || code === -7 || code === -4 || code === -6;
	return { kind: isRetry ? SAVE_RETRY : SAVE_REFUSED, reason, text };
}

// ------------------------------------------------------- a note or a folder made

// the path of a note to be made: its folder as typed ("a/b/", "/": the root), its name without ".md"
export function notePathOf(folderText, nameText) {
	return pathBuild(folderTextRead(folderText), String(nameText ?? '').trim(), NOTE_EXT);
}

export function folderPathOf(folderText, nameText) {
	return pathBuild(folderTextRead(folderText), String(nameText ?? '').trim(), '');
}

// why a name typed for a new note or folder is none: '' when it is one
export function nameNewWhy(nameText, ext = NOTE_EXT) {
	const name = String(nameText ?? '').trim();
	if (!name) return 'Give it a name.';
	return nameWhy(`${name}${ext}`);
}

// a name not taken among the names a folder holds: "Untitled", "Untitled 2", …
export function nameFreeOf(base, nameTakenList = [], ext = NOTE_EXT) {
	const takenSet = new Set((nameTakenList ?? []).map((name) => pathKey(String(name ?? ''))));
	for (let count = 1; count < 1000; count += 1) {
		const name = count === 1 ? base : `${base} ${count}`;
		if (!takenSet.has(pathKey(`${name}${ext}`))) return name;
	}
	return base;
}

// ------------------------------------------------------------ two texts compared

const DIFF_GRID_MAX = 4000000;
const DIFF_CONTEXT = 3;

// the lines of two texts compared, as the kit's TextDiff reads a change: the lines kept, those of
// the first text alone (removed), those of the second alone (added), in hunks with a few lines kept
// around each change
//   before, after   the two texts
// answers [{ fromStart, fromCount, toStart, toCount, lineList: [{ kind, text, from?, to? }] }]; [] when
// they hold the same lines
export function lineDiffHunkList(beforeInput, afterInput, contextCount = DIFF_CONTEXT) {
	const before = String(beforeInput ?? '').replace(/\r\n/g, '\n').split('\n');
	const after = String(afterInput ?? '').replace(/\r\n/g, '\n').split('\n');
	let head = 0;
	while (head < before.length && head < after.length && before[head] === after[head]) head += 1;
	let tail = 0;
	while (tail < before.length - head && tail < after.length - head && before[before.length - 1 - tail] === after[after.length - 1 - tail]) tail += 1;
	const one = before.slice(head, before.length - tail);
	const other = after.slice(head, after.length - tail);
	// the middle, by the longest run of lines the two share; two middles too large for that are taken
	// as all changed
	const opList = [];
	if (one.length * other.length <= DIFF_GRID_MAX) {
		const width = other.length + 1;
		const grid = new Uint32Array((one.length + 1) * width);
		for (let i = one.length - 1; i >= 0; i -= 1) {
			for (let j = other.length - 1; j >= 0; j -= 1) {
				grid[i * width + j] = one[i] === other[j] ? grid[(i + 1) * width + j + 1] + 1 : Math.max(grid[(i + 1) * width + j], grid[i * width + j + 1]);
			}
		}
		let i = 0;
		let j = 0;
		while (i < one.length && j < other.length) {
			if (one[i] === other[j]) { opList.push('same'); i += 1; j += 1; }
			else if (grid[(i + 1) * width + j] >= grid[i * width + j + 1]) { opList.push('removed'); i += 1; }
			else { opList.push('added'); j += 1; }
		}
		for (; i < one.length; i += 1) opList.push('removed');
		for (; j < other.length; j += 1) opList.push('added');
	} else {
		for (let i = 0; i < one.length; i += 1) opList.push('removed');
		for (let j = 0; j < other.length; j += 1) opList.push('added');
	}
	// every line of the two texts, in order, each with its numbers
	const lineList = [];
	let from = 1;
	let to = 1;
	const push = (kind, text) => {
		lineList.push({ kind, text, ...(kind !== 'added' ? { from } : {}), ...(kind !== 'removed' ? { to } : {}) });
		if (kind !== 'added') from += 1;
		if (kind !== 'removed') to += 1;
	};
	for (let index = 0; index < head; index += 1) push('same', before[index]);
	let i = head;
	let j = head;
	for (const op of opList) {
		if (op === 'same') { push('same', before[i]); i += 1; j += 1; }
		else if (op === 'removed') { push('removed', before[i]); i += 1; }
		else { push('added', after[j]); j += 1; }
	}
	for (let index = before.length - tail; index < before.length; index += 1) push('same', before[index]);
	// the changes, each with the lines kept around it; changes close to each other in one hunk
	const hunkList = [];
	let hunk = null;
	let lastChange = -Infinity;
	lineList.forEach((line, index) => {
		if (line.kind === 'same') return;
		if (!hunk || index - lastChange > contextCount * 2 + 1) {
			if (hunk) hunk.end = Math.min(lineList.length, lastChange + contextCount + 1);
			hunk = { start: Math.max(0, index - contextCount), end: 0 };
			hunkList.push(hunk);
		}
		lastChange = index;
	});
	if (hunk) hunk.end = Math.min(lineList.length, lastChange + contextCount + 1);
	return hunkList.map(({ start, end }) => {
		const partList = lineList.slice(start, end);
		const firstFrom = partList.find((line) => line.from !== undefined)?.from ?? 0;
		const firstTo = partList.find((line) => line.to !== undefined)?.to ?? 0;
		return {
			fromStart: firstFrom, fromCount: partList.filter((line) => line.kind !== 'added').length,
			toStart: firstTo, toCount: partList.filter((line) => line.kind !== 'removed').length,
			lineList: partList,
		};
	});
}
