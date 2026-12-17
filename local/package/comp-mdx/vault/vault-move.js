// Moving or renaming a file of a vault, as the page reads it (@obsidian-remote/local/doc/
// obsidian-remote-data.md#moving-a-file): what a name may be, the path made of a folder and a name,
// the options of the field choosing a folder, what a plan says, the words of the states. Pure:
// tested by vault-move.test.js.
//
//   nameWhy(name), pathNewWhy(pathOld, pathNew, kind)   '' or why not: the rules of the agent and the
//                                                       provider (remote_protocol.name_why, path_new_why)
//   nameSplit(file)            { base, ext }: what is typed (a note without its .md) and what is kept
//   pathBuild(folder, base, ext)
//   folderTextRead(text)       what is typed in the field of the folder -> a path of the vault ('' the root)
//   folderOptionListOf({ text, hitList, isExactFound })   the options shown under the field:
//                              [{ kind: folder | create, path, label, markList, isDisabled, why }]
//   planSummaryOf(plan, isLinkUpdated)                  { total, writeCount, unchangedCount, leftCount, text }

import { KIND_DIR, KIND_NOTE } from './vault-format.js';

export const NAME_CHAR_FORBIDDEN = '/\\:*?"<>|#^[]';
export const NOTE_EXT = '.md';
export const NAME_BYTE_MAX = 255;

// the states of a move and of a link of it (remote_protocol.py: MOVE_*, LINK_*)
export const MOVE_WAITING = 'waiting';
export const MOVE_MOVING = 'moving';
export const MOVE_LINKING = 'linking';
export const MOVE_PUSHING = 'pushing';
export const MOVE_DONE = 'done';
export const MOVE_FAILED = 'failed';
export const LINK_PENDING = 'pending';
export const LINK_PROCESSING = 'processing';
export const LINK_DONE = 'done';
export const LINK_FAILED = 'failed';
export const LINK_UNCHANGED = 'unchanged';
export const LINK_LEFT = 'left';

export const OPTION_FOLDER = 'folder';
export const OPTION_CREATE = 'create';

export const MOVE_STATE_WORD = {
	[MOVE_WAITING]: 'Waiting for the scan of the vault to end',
	[MOVE_MOVING]: 'Moving the file',
	[MOVE_LINKING]: 'Writing the links anew',
	[MOVE_PUSHING]: 'Writing what changed to the vault index',
	[MOVE_DONE]: 'Moved',
	[MOVE_FAILED]: 'Not moved',
};

export const LINK_STATE_WORD = {
	[LINK_PENDING]: 'to write',
	[LINK_PROCESSING]: 'writing',
	[LINK_DONE]: 'written',
	[LINK_FAILED]: 'not written',
	[LINK_UNCHANGED]: 'still finds it',
	[LINK_LEFT]: 'left as written: no longer finds it',
};

export const moveIsEnded = (move) => move?.state === MOVE_DONE || move?.state === MOVE_FAILED;

// ------------------------------------------------------------------------- names and paths

const utf8Length = (text) => new TextEncoder().encode(text).length;

export function nameWhy(nameInput) {
	const name = String(nameInput ?? '');
	if (!name.trim()) return 'A name is not empty.';
	if (name !== name.trim()) return 'A name does not begin or end with a space.';
	if (name.startsWith('.')) return 'A name does not begin with a dot (such a file is hidden).';
	const found = [...NAME_CHAR_FORBIDDEN].filter((char) => name.includes(char));
	if (found.length > 0) return `A name holds none of ${[...NAME_CHAR_FORBIDDEN].join(' ')} (it holds ${found.join('')}).`;
	if (utf8Length(name) > NAME_BYTE_MAX) return `A name is ${NAME_BYTE_MAX} bytes at most.`;
	return '';
}

export function pathNorm(pathInput) {
	return String(pathInput ?? '').normalize('NFC').replace(/\\/g, '/').split('/').filter((part) => part !== '' && part !== '.').join('/');
}

export const pathKey = (path) => pathNorm(path).toLowerCase();
export const pathParent = (path) => (path.includes('/') ? path.slice(0, path.lastIndexOf('/')) : '');
export const pathName = (path) => path.slice(path.lastIndexOf('/') + 1);

// ".md" of "note.md", '' of a name without one (a name starting with a dot has none)
export function nameExt(name) {
	const index = String(name ?? '').lastIndexOf('.');
	return index > 0 ? name.slice(index) : '';
}

export function pathNewWhy(pathOld, pathNew, kind) {
	if (!pathNew || pathNew !== pathNorm(pathNew)) return 'The new path is a path of the vault: parts joined by /, none empty.';
	for (const part of pathNew.split('/')) {
		const why = nameWhy(part);
		if (why) return `${part}: ${why}`;
	}
	if (kind !== KIND_DIR && nameExt(pathName(pathNew)).toLowerCase() !== nameExt(pathName(pathOld)).toLowerCase()) {
		return `A file keeps its kind: its name ends with ${nameExt(pathName(pathOld)) || 'no suffix'}.`;
	}
	if (pathNew === pathOld) return 'It is already there, under that name.';
	return '';
}

// what is typed of the name, and what is kept: a note is named without its .md (as Obsidian shows
// it), any other file without its suffix too, which stays (a file keeps its kind)
export function nameSplit(file) {
	const name = String(file?.name ?? '');
	const ext = nameExt(name);
	return { base: ext ? name.slice(0, -ext.length) : name, ext };
}

export function pathBuild(folder, base, ext) {
	const name = `${String(base ?? '')}${ext ?? ''}`;
	const folderNorm = pathNorm(folder);
	return folderNorm ? `${folderNorm}/${name}` : name;
}

// ------------------------------------------------------------------------- the folder field

// what is typed: "a/b/", "/a/b", "a\b" -> "a/b"; "/" or nothing -> '' (the root)
export function folderTextRead(text) {
	return pathNorm(text);
}

export const folderLabelOf = (path) => (path ? `${path}/` : '/');

// why a folder of that path cannot be made: '' when it can
export function folderNewWhy(path) {
	if (!path) return 'The root of the vault is there already.';
	for (const part of path.split('/')) {
		const why = nameWhy(part);
		if (why) return `${part}: ${why}`;
	}
	return '';
}

// the options under the field: the root (while nothing is typed, or "/"), the folders found (a part
// anywhere in their path: "a/b" finds "aa/bb/"; always with a slash at the end), and the item making
// a folder of what is typed: there always, greyed out saying why when that folder exists or the text
// is no path of a folder. isExactFound: a folder of exactly that path is known to exist
export function folderOptionListOf({ text, hitList = [], isExactFound = false }) {
	const raw = String(text ?? '');
	const path = folderTextRead(raw);
	const optionList = [];
	if (!path) optionList.push({ kind: OPTION_FOLDER, path: '', label: '/', markList: [], isDisabled: false, why: '' });
	const seen = new Set();
	let isExact = isExactFound;
	for (const hit of hitList) {
		const file = hit?.file;
		if (!file || file.kind !== KIND_DIR || seen.has(file.path)) continue;
		seen.add(file.path);
		if (path && pathKey(file.path) === pathKey(path)) isExact = true;
		optionList.push({ kind: OPTION_FOLDER, path: file.path, label: folderLabelOf(file.path), markList: Array.isArray(hit.markList) ? hit.markList : [], isDisabled: false, why: '' });
	}
	if (path) {
		const why = isExact ? 'This folder exists: choose it in the list.' : folderNewWhy(path);
		optionList.push({ kind: OPTION_CREATE, path, label: `Create folder "${folderLabelOf(path)}"`, markList: [], isDisabled: Boolean(why), why });
	}
	return optionList;
}

// ------------------------------------------------------------------------------ a plan

// what the links of a plan become, in a line a person reads
export function planSummaryOf(plan, isLinkUpdated = true) {
	const linkList = Array.isArray(plan?.linkList) ? plan.linkList : [];
	const count = plan?.countByState && typeof plan.countByState === 'object' ? plan.countByState : null;
	const countOf = (state) => (count ? Number(count[state]) || 0 : linkList.filter((one) => one.state === state).length);
	const unchangedCount = countOf(LINK_UNCHANGED);
	const leftCount = countOf(LINK_LEFT);
	const writeCount = countOf(LINK_PENDING) + countOf(LINK_PROCESSING) + countOf(LINK_DONE) + countOf(LINK_FAILED);
	const total = unchangedCount + leftCount + writeCount;
	const link = (number) => `${number} link${number === 1 ? '' : 's'}`;
	let text;
	if (total === 0) text = 'No link points to it: nothing else is written.';
	else {
		const partList = [];
		if (writeCount) partList.push(isLinkUpdated ? `${writeCount} will be written anew` : `${writeCount} will no longer find it`);
		if (leftCount) partList.push(`${leftCount} will no longer find it (left as written)`);
		if (unchangedCount) partList.push(`${unchangedCount} still find${unchangedCount === 1 ? 's' : ''} it by its name`);
		text = `${link(total)} ${total === 1 ? 'points' : 'point'} to it: ${partList.join(', ')}.`;
	}
	return { total, writeCount, unchangedCount, leftCount, text };
}

// the links of a plan or a move as rows, the ones written anew first in the order they are written
export function linkRowListOf(plan) {
	const linkList = Array.isArray(plan?.linkList) ? plan.linkList : [];
	return linkList.map((link, index) => ({
		id: `${link.src ?? ''}:${link.line ?? 0}:${index}`,
		src: String(link.src ?? ''), srcPath: String(link.srcPath ?? ''), isOwn: link.isOwn === true,
		line: Number(link.line) || 0, raw: String(link.raw ?? ''), rawNew: String(link.rawNew ?? ''),
		linkKind: String(link.linkKind ?? ''), state: String(link.state ?? LINK_PENDING), message: String(link.message ?? ''),
	}));
}

// what the file of a move is: a note, or another file (its title in the dialog)
export const fileIsNote = (file) => file?.kind === KIND_NOTE;
