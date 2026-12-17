// The live editor as a note of an Obsidian vault is read and written in it: the config of the
// editor of ONE note (@Yamd/code-mirror/doc/README.md#the-config). It adds to the editor's own
// Markdown what Obsidian writes beyond it (obsidian-syntax.js, obsidian-kind.js), and the
// autocomplete of a link: "[[" typed lists the notes and files of the vault as the Quick Switcher
// finds them (store.fileFind: ONE finding for both), and the one chosen is written as a link.
//
//   obsidianLiveConfigGet(store, fileId) -> the config of the note of that file, made once
//
// A config is made per note (its links are named in the page after it, and its autocomplete asks
// the store of its reader) and kept: a new config would make a new editor.

import { liveConfigBuild, slashActionDefine, slashEffect, syntaxDefine, syntaxFrontmatter, syntaxWikiLink } from '../external/live-editor.js';
import { filePathShownOf, fileTitleOf, pathParentOf } from '../vault/vault-format.js';
import { linkParamRead, linkTextOf } from '../vault/vault-edit.js';
import { wikiTargetRead } from '../vault/vault-markdown.js';
import { blockIdSyntax, commentSyntax, embedSyntax, footnoteSyntax, tagSyntax } from './obsidian-syntax.js';
import { obsidianKindListBuild } from './obsidian-kind.js';
import { CalloutWidget, EmbedWidget } from './ObsidianWidget.jsx';

// the names the two actions answer to in the slash menu ("/note", "/embed"), and what types them at once
export const ACTION_LINK = 'note';
export const ACTION_EMBED = 'embed';
const FIND_DEBOUNCE_MS = 140;
const ITEM_SAYS = '__says';

const syntaxListObsidian = [
	syntaxWikiLink,
	syntaxFrontmatter,
	syntaxDefine({ name: 'vaultEmbed', extension: embedSyntax }),
	syntaxDefine({ name: 'vaultTag', extension: tagSyntax }),
	syntaxDefine({ name: 'vaultComment', extension: commentSyntax }),
	syntaxDefine({ name: 'vaultBlockId', extension: blockIdSyntax }),
	syntaxDefine({ name: 'vaultFootnote', extension: footnoteSyntax }),
];

// the items of the menu for what is typed after "[[": the files the ONE finding of the store lists.
// nothing typed: what was opened lately, at once; else asked a moment after the last key
function itemListGet(store, param, context) {
	const { query } = linkParamRead(param);
	const itemListOf = (found) => {
		if (found.code !== 0) return [{ id: ITEM_SAYS, label: 'The vault could not be searched', detail: found.message, isSays: true }];
		const itemList = found.hitList.map((hit) => ({
			id: hit.file.fileId,
			label: fileTitleOf(hit.file),
			detail: found.source === 'recent' ? `${pathParentOf(filePathShownOf(hit.file)) || '/'} · opened lately` : pathParentOf(filePathShownOf(hit.file)) || '/',
			hit, found,
		}));
		// while the agent is away the table answers, by the beginning of a path alone: said in the menu
		if (found.source === 'table') itemList.push({ id: ITEM_SAYS, label: 'The local agent is away', detail: 'only paths that begin with what you type are found', isSays: true });
		return itemList;
	};
	if (!query) {
		const recentList = store.recentHitList;
		// nothing typed and nothing opened lately: the menu says what to do
		if (recentList.length === 0) return [{ id: ITEM_SAYS, label: 'Type a part of a path', detail: 'no other note was opened here lately', isSays: true }];
		return itemListOf({ code: 0, hitList: recentList, source: 'recent', message: '' });
	}
	return new Promise((resolve, reject) => {
		const timer = setTimeout(() => { store.fileFind(query).then((found) => resolve(itemListOf(found)), reject); }, FIND_DEBOUNCE_MS);
		context?.signal?.addEventListener('abort', () => {
			clearTimeout(timer);
			reject(new DOMException('no longer waited for', 'AbortError'));
		});
	});
}

function actionBuild(store, fileId, { name, aliasList, label, description, isEmbed }) {
	return slashActionDefine({
		name, aliasList, label, description,
		isInLine: true,
		param: {
			placeholder: 'a part of its path',
			emptyText: 'No note or file holds that in its path',
			itemListGet: (param, context) => itemListGet(store, param, context),
			itemChoose(item, param) {
				// a line that only says something is no choice: the menu stays
				if (item.isSays) return slashEffect.paramSet(param);
				const { heading, alias } = linkParamRead(param);
				const { file } = item.hit;
				// the name alone where it finds one file; while the list cannot say (the agent away, the
				// notes opened lately), the path, which always finds it
				const text = linkTextOf({ file, hitList: item.found.hitList, isNameSure: item.found.source === 'agent', heading, alias, isEmbed });
				// the page knows where this link leads before the service resolves it at the next save
				store.linkKnownAdd(fileId, wikiTargetRead(text.replace(/^!?\[\[|\]\]$/g, '')).raw, file);
				return slashEffect.replace(text);
			},
		},
	});
}

function configBuild(store, fileId) {
	return liveConfigBuild({
		syntaxList: syntaxListObsidian,
		kindList: obsidianKindListBuild({ entryId: fileId, EmbedWidget, CalloutWidget }),
		slashActionList: [
			actionBuild(store, fileId, { name: ACTION_LINK, aliasList: ['link', 'wikilink'], label: 'Link to a note', description: 'a note or a file of this vault, found by a part of its path', isEmbed: false }),
			actionBuild(store, fileId, { name: ACTION_EMBED, aliasList: ['show'], label: 'Show a file in place', description: 'a picture, a pdf or another note of this vault shown where it is written', isEmbed: true }),
		],
		// "[[" and "![[" typed enter the finding at once, the text after them what is looked for; a
		// closing bracket typed by hand ends it (the link is written out by the person)
		slashTriggerList: [
			{ text: '[[', action: ACTION_LINK, endList: [']'] },
			{ text: '![[', action: ACTION_EMBED, endList: [']'] },
		],
	});
}

const CONFIG_COUNT_MAX = 80;
const configByStore = new WeakMap();

export function obsidianLiveConfigGet(store, fileId) {
	let configByFile = configByStore.get(store);
	if (!configByFile) {
		configByFile = new Map();
		configByStore.set(store, configByFile);
	}
	let config = configByFile.get(fileId);
	if (!config) {
		config = configBuild(store, fileId);
		// the notes read longest ago give their place
		if (configByFile.size >= CONFIG_COUNT_MAX) configByFile.delete(configByFile.keys().next().value);
		configByFile.set(fileId, config);
	}
	return config;
}
