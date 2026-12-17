// The editor of notes as web-note configures it (../../doc/README.md#the-editor): what a note of
// a vault is drawn and typed with. Everything here is said with the public api of the live editor
// (../external/live-editor.js); nothing of the editor is changed.
//
//   the components   the editor's own (the formula, the table, the code block), and those of the
//                    packages the vault picked, loaded from the registry (compPackageListLoad)
//   links to things  [name](note:{id}), [name](topic:{id}), [name](asset:{id}): drawn as links of the
//                    vault (a kind of this package beside the editor's own link), each carrying what
//                    it names, so that the page marks one whose target is gone or in the trash and
//                    says its present name (NodeLinkStyle of NoteEntry.jsx)
//   pictures         ![name](asset:{id}): the editor's own picture, its address asked of the service
//                    (assetUrlGet, which answers a Promise)
//   "[["             the direct trigger of the editor over the search of the vault (the same one
//                    the quick open asks): choosing writes a link to the note or topic chosen
//
// The host is the store of the page, reached through a small object the config carries
// (config.noteHost), so two notes of two vaults on one page ask their own.

import {
	KIND_LAYER_INLINE, compHostInstall, compPackageListMerge, compPackageLoad, compPackageStyleApply, kindDefine, liveConfigBuild, part, slashActionDefine, slashEffect,
} from '../external/live-editor.js';
import { assetTextBuild, linkTextBuild, nodeHrefRead } from './note-refer.js';
import { kindWordOf } from './note-format.js';

export const LINK_KIND_NODE = 'node';

// a link whose address names a thing of the vault. it is asked before the editor's own link (a kind
// given later is asked first) and answers nothing for any other address, which the editor's own
// kind then draws
const kindNodeLink = kindDefine({
	name: 'webNoteNodeLink',
	layer: KIND_LAYER_INLINE,
	nodeList: ['Link'],
	read(node, context) {
		const markList = node.node.getChildren('LinkMark');
		const url = node.node.getChild('URL');
		if (!url || markList.length < 2) return undefined;
		const href = context.textGet(url.from, url.to).replace(/^<|>$/g, '');
		const named = nodeHrefRead(href);
		if (!named) return undefined;
		const textFrom = markList[0].to;
		const textTo = markList[1].from;
		if (textTo <= textFrom) return undefined;
		return { textFrom, textTo, href, hrefFrom: url.from, hrefTo: url.to, named, label: context.textGet(textFrom, textTo) };
	},
	frame: (thing) => ({ partList: [[thing.from, thing.data.textFrom], [thing.data.textTo, thing.to]], contentFrom: thing.data.textFrom, contentTo: thing.data.textTo }),
	link: (thing) => ({ href: thing.data.href, hrefFrom: thing.data.hrefFrom, hrefTo: thing.data.hrefTo, linkKind: LINK_KIND_NODE }),
	draw(thing) {
		const { textFrom, textTo, href, named, label } = thing.data;
		return [
			part.hide(thing.from, textFrom),
			part.mark(textFrom, textTo, {
				class: 'lv-link wn-node-link',
				attributes: { 'data-href': href, 'data-link-kind': LINK_KIND_NODE, 'data-node-kind': named.kind, 'data-node-id': named.id, 'data-label': label.replace(/\\([\[\]\\])/g, '$1') },
			}),
			part.hide(textTo, thing.to),
		];
	},
});

// "[[" and /link: the notes and topics of the vault found by a part of their name, as it is typed
// (the list arrives later: the search is the service's). choosing writes a link to it
const linkAction = slashActionDefine({
	name: 'link',
	aliasList: ['note', 'topic'],
	label: 'Link to a note or a topic',
	description: 'find it by a part of its name; a link to it is written',
	isInLine: true,
	isOffered: (context) => typeof context.config?.noteHost?.searchRun === 'function',
	param: {
		placeholder: 'type a part of a name',
		emptyText: 'No note or topic has that in its name',
		async itemListGet(param, context) {
			const host = context.config.noteHost;
			const found = await host.searchRun(param, { signal: context.signal });
			if (context.signal?.aborted) return [];
			return (found.hitList ?? []).map((hit) => ({
				id: hit.node.nodeId,
				label: hit.node.name,
				detail: `${kindWordOf(hit.node.kind)}${hit.where ? ` in ${hit.where}` : ''}${found.source === 'recent' ? ' · changed lately' : found.source === 'table' ? ' · by the beginning of its name' : ''}`,
				node: hit.node,
			}));
		},
		itemChoose: (item) => slashEffect.replace(`${linkTextBuild(item.node)} `),
	},
});

// the options of the editor of a vault.
//   loadedList   the packages of components the vault picked, loaded (compPackageListLoad)
//   host         { searchRun(query, { signal }) -> Promise<{ hitList, source }>, assetUrlGet(src) -> url | Promise<url>,
//                  pictureRemoveConfirm({ src, alt }) -> Promise<boolean> }
//                searchRun absent: nothing is found by "[[" (a note opened by a link). pictureRemoveConfirm: the
//                question the Remove of a picture asks, the page's (for a file of the note, it says what becomes
//                of the file too); absent: the editor's own
export function noteLiveConfigBuild({ loadedList = [], host }) {
	return liveConfigBuild(compPackageListMerge(loadedList, {
		kindList: [kindNodeLink],
		slashActionList: [linkAction],
		slashTriggerList: [{ text: '[[', action: 'link', endList: [']'] }],
		assetUrlGet: (src) => host.assetUrlGet(src),
		...(host.pictureRemoveConfirm ? { pictureRemoveConfirm: (picture) => host.pictureRemoveConfirm(picture) } : {}),
		noteHost: host,
	}));
}

// the packages a vault picked (vaultCompGet: [{ pick, package, fileUrlByName, problem }]) loaded into
// the page: each file fetched from its signed address and compared with the hash of its manifest by
// the editor's loader, its stylesheet put into the page.
// -> { loadedList, problemList: [words] }: a package that fails is said, and the others are loaded
export async function compPackageListLoad(packageList, { fetchRun = (url) => fetch(url) } = {}) {
	compHostInstall();
	const loadedList = [];
	const problemList = [];
	for (const item of packageList) {
		const name = item.pick?.name ?? item.package?.name ?? 'a package';
		if (!item.package) {
			problemList.push(`${name}: ${item.problem?.message || 'it is no longer in the registry'}`);
			continue;
		}
		try {
			const loaded = await compPackageLoad({
				manifest: item.package,
				fileGet: async (fileName) => {
					const url = item.fileUrlByName?.[fileName];
					if (!url) throw new Error(`the registry answered no address for ${fileName}`);
					const answer = await fetchRun(url);
					if (!answer.ok) throw new Error(`${fileName} was not read (${answer.status})`);
					return new Uint8Array(await answer.arrayBuffer());
				},
			});
			compPackageStyleApply(loaded);
			loadedList.push(loaded);
		} catch (error) {
			problemList.push(`${name}: ${String(error?.message ?? error)}`);
		}
	}
	return { loadedList, problemList };
}

// what a file given to a note is written as in its text
export { assetTextBuild };
