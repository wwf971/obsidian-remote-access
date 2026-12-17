// The history of a tab, as Obsidian keeps it: each tab goes back and forward on its own. Pure:
// tested by vault-tab-history.test.js.
//
//   a tab        { tabId, fileId, backList, forwardList }
//   a step       { fileId, scrollTop }: a file the tab showed, and how far down it was read
//                backList: the oldest first, the one just before at its end
//                forwardList: the one Go forward shows first at its start
//
//   tabGo(tab, fileId, scrollTop)     the tab shows another file: where it was is kept to go back to,
//                                     and what Go back had left to go forward to is dropped
//   tabBack(tab, scrollTop)           -> { tab, step } the step shown now, or null: nothing before
//   tabForward(tab, scrollTop)        -> { tab, step }, or null: nothing after
//   tabJump(tab, side, index, scrollTop)   a step of either list chosen (the menu of an arrow):
//                                     side 'back' | 'forward', index in that list as it is listed
//   tabStepOf(tab, fileId)            'back' | 'forward' | '': whether fileId is the step just before
//                                     or just after (the address walked by the browser's own Back)
//   tabKeepOf(tab), tabRead(kept, tabId)   what the browser's storage keeps of a tab, and back

export const TAB_HISTORY_MAX = 50;

const stepMake = (fileId, scrollTop) => ({ fileId, scrollTop: Math.max(0, Math.round(Number(scrollTop) || 0)) });

export function tabMake(tabId, fileId) {
	return { tabId, fileId, backList: [], forwardList: [] };
}

export function tabGo(tab, fileId, scrollTop = 0) {
	if (!fileId || fileId === tab.fileId) return tab;
	const backList = tab.fileId ? [...tab.backList, stepMake(tab.fileId, scrollTop)].slice(-TAB_HISTORY_MAX) : tab.backList;
	return { ...tab, fileId, backList, forwardList: [] };
}

export function tabBack(tab, scrollTop = 0) {
	return tabJump(tab, 'back', 0, scrollTop);
}

export function tabForward(tab, scrollTop = 0) {
	return tabJump(tab, 'forward', 0, scrollTop);
}

// the lists as the menu of an arrow shows them: the nearest first
export const tabBackListShown = (tab) => [...tab.backList].reverse();
export const tabForwardListShown = (tab) => tab.forwardList;

export function tabJump(tab, side, index, scrollTop = 0) {
	const here = stepMake(tab.fileId, scrollTop);
	if (side === 'back') {
		const count = tab.backList.length;
		if (index < 0 || index >= count) return null;
		// the nearest is the end of backList: index 0 of the list as shown
		const at = count - 1 - index;
		const step = tab.backList[at];
		// what lay between, nearest to the step first: the order Go forward walks them in
		const passed = tab.backList.slice(at + 1);
		return {
			tab: { ...tab, fileId: step.fileId, backList: tab.backList.slice(0, at), forwardList: [...passed, here, ...tab.forwardList].slice(0, TAB_HISTORY_MAX) },
			step,
		};
	}
	if (side === 'forward') {
		if (index < 0 || index >= tab.forwardList.length) return null;
		const step = tab.forwardList[index];
		const passed = tab.forwardList.slice(0, index);
		return {
			tab: { ...tab, fileId: step.fileId, backList: [...tab.backList, here, ...passed].slice(-TAB_HISTORY_MAX), forwardList: tab.forwardList.slice(index + 1) },
			step,
		};
	}
	return null;
}

export function tabStepOf(tab, fileId) {
	if (!tab || !fileId) return '';
	if (tab.backList.length && tab.backList[tab.backList.length - 1].fileId === fileId) return 'back';
	if (tab.forwardList.length && tab.forwardList[0].fileId === fileId) return 'forward';
	return '';
}

export function tabKeepOf(tab) {
	return { fileId: tab.fileId, backList: tab.backList, forwardList: tab.forwardList };
}

// a tab kept by an earlier visit: a file id alone (kept before tabs had a history), or what tabKeepOf kept
export function tabRead(kept, tabId) {
	const stepListRead = (list) => (Array.isArray(list) ? list : [])
		.filter((one) => one && typeof one.fileId === 'string' && one.fileId)
		.map((one) => stepMake(one.fileId, one.scrollTop))
		.slice(0, TAB_HISTORY_MAX);
	if (typeof kept === 'string') return kept ? tabMake(tabId, kept) : null;
	if (!kept || typeof kept.fileId !== 'string' || !kept.fileId) return null;
	return { tabId, fileId: kept.fileId, backList: stepListRead(kept.backList), forwardList: stepListRead(kept.forwardList) };
}
