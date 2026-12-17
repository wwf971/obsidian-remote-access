// The file tree of a vault as it is drawn (TreeView of the kit): the folders that were opened and
// what was read of each, as one flat list. A folder is read when it is opened, a page at a time
// (dirList), so the tree of a large vault costs what the reader looks at. Pure: tested by
// vault-tree.test.js.
//
//   dirByParent   { parentId ('' the root): { state: loading | ready | error, fileList, cursor, message } }
//   openIdSet     the folders the reader opened
//
//   treeItemListBuild(dirByParent, openIdSet) -> [{ id, parentId, name, isFolder, file?, rowKind? }]
//     rowKind   'more' (the rest of a folder is asked by a click), 'loading', 'error', 'empty': rows that
//               stand for no file

import { KIND_DIR, fileTitleOf } from './vault-format.js';

export const ROW_MORE = 'more';
export const ROW_LOADING = 'loading';
export const ROW_ERROR = 'error';
export const ROW_EMPTY = 'empty';
const ROW_ID_SEPARATOR = ':';

export const rowIdBuild = (rowKind, parentId) => `${rowKind}${ROW_ID_SEPARATOR}${parentId}`;

export function treeItemListBuild(dirByParent, openIdSet) {
	const itemList = [];
	const folderAdd = (parentId) => {
		const dir = dirByParent[parentId];
		const parent = parentId || null;
		if (!dir) return;
		for (const file of dir.fileList ?? []) {
			const isFolder = file.kind === KIND_DIR;
			itemList.push({ id: file.fileId, parentId: parent, name: fileTitleOf(file), isFolder, file });
			if (!isFolder || !openIdSet.has(file.fileId)) continue;
			if (dirByParent[file.fileId]) folderAdd(file.fileId);
			else itemList.push({ id: rowIdBuild(ROW_LOADING, file.fileId), parentId: file.fileId, name: 'Reading…', isFolder: false, rowKind: ROW_LOADING });
		}
		if (dir.state === 'loading' && (dir.fileList ?? []).length === 0) itemList.push({ id: rowIdBuild(ROW_LOADING, parentId), parentId: parent, name: 'Reading…', isFolder: false, rowKind: ROW_LOADING });
		else if (dir.state === 'error') itemList.push({ id: rowIdBuild(ROW_ERROR, parentId), parentId: parent, name: 'Not read: try again', isFolder: false, rowKind: ROW_ERROR, message: dir.message });
		else if (dir.cursor) itemList.push({ id: rowIdBuild(ROW_MORE, parentId), parentId: parent, name: dir.state === 'loading' ? 'Reading…' : 'Show more…', isFolder: false, rowKind: ROW_MORE });
		else if (dir.state === 'ready' && (dir.fileList ?? []).length === 0 && parentId) itemList.push({ id: rowIdBuild(ROW_EMPTY, parentId), parentId: parent, name: 'Empty', isFolder: false, rowKind: ROW_EMPTY });
	};
	folderAdd('');
	return itemList;
}

// the folders drawn folded: every folder of the list the reader has not opened
export function foldedIdListOf(itemList, openIdSet) {
	return itemList.filter((item) => item.isFolder && !openIdSet.has(item.id)).map((item) => item.id);
}

// what a change of the folded folders means: which were opened, which were folded
export function openChangeOf(itemList, openIdSet, foldedIdListNext) {
	const foldedSet = new Set(foldedIdListNext);
	const openedList = [];
	const closedList = [];
	for (const item of itemList) {
		if (!item.isFolder) continue;
		const isOpen = !foldedSet.has(item.id);
		if (isOpen && !openIdSet.has(item.id)) openedList.push(item.id);
		if (!isOpen && openIdSet.has(item.id)) closedList.push(item.id);
	}
	return { openedList, closedList };
}

// the parent of what a row stands for: 'more:abc' -> { rowKind: 'more', parentId: 'abc' }
export function rowIdRead(id) {
	const text = String(id ?? '');
	const index = text.indexOf(ROW_ID_SEPARATOR);
	if (index < 0) return null;
	return { rowKind: text.slice(0, index), parentId: text.slice(index + 1) };
}

// the ids of the folders from the root down to a file, read off the rows known of it:
// fileById { id: file }. a folder not read yet ends the walk (isWhole false)
export function ancestorIdListOf(fileById, file) {
	const idList = [];
	let parentId = file?.parentId ?? '';
	let isWhole = true;
	const seenSet = new Set();
	while (parentId) {
		if (seenSet.has(parentId)) break;
		seenSet.add(parentId);
		idList.unshift(parentId);
		const parent = fileById[parentId];
		if (!parent) {
			isWhole = false;
			break;
		}
		parentId = parent.parentId ?? '';
	}
	return { idList, isWhole };
}
