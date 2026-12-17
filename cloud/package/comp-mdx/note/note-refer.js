// How the text of a note names the things of its vault (a note, a topic, an asset: kind and id,
// wherever an address stands), read and written by the page. The provider reads the same tokens
// when a note is saved and writes its REFER edges from them
// (@obsidian-remote/cloud/doc/web-note-data.md#how-a-note-names-things-in-its-text). Pure: tested
// by note-refer.test.js.
//
//   [Maxwell's equations](note:w7q3k1x9d2a)      a link to a note
//   [Physics](topic:w7q3k0p4m8z)                 a link to a topic
//   ![the curl of a field](asset:w7q3k2b6c5n)    a picture of the vault
//   <Video src="asset:w7q3k2f0h1j" />            an asset handed to a component

const TOKEN_PATTERN = /(?<![0-9A-Za-z_])(note|topic|asset):([0-9a-z]{6,32})(?![0-9a-z])/g;
const HREF_PATTERN = /^(note|topic|asset):([0-9a-z]{6,32})$/;

// an address of the text as { kind, id }, or null for any other address
export function nodeHrefRead(href) {
	const match = HREF_PATTERN.exec(String(href ?? '').trim());
	return match ? { kind: match[1], id: match[2] } : null;
}

export const nodeHrefBuild = (kind, id) => `${kind}:${id}`;

// every thing a text names: [{ kind, id, count }], in the order each is first named
export function referListOf(text) {
	const byKey = new Map();
	for (const match of String(text ?? '').matchAll(TOKEN_PATTERN)) {
		const key = `${match[1]}:${match[2]}`;
		const held = byKey.get(key);
		if (held) held.count += 1;
		else byKey.set(key, { kind: match[1], id: match[2], count: 1 });
	}
	return [...byKey.values()];
}

export const assetIdListOf = (text) => referListOf(text).filter((one) => one.kind === 'asset').map((one) => one.id);

// the assets a note contains that its text named before and names no longer: what taking a picture
// out of a note asks about (move it to the trash, or keep it attached)
//   containedIdList   the assets the note contains
//   decidedIdList     those already answered (kept attached, or to be put into the trash at the save)
export function assetDroppedListGet({ textBefore, textNow, containedIdList = [], decidedIdList = [] }) {
	const before = new Set(assetIdListOf(textBefore));
	const now = new Set(assetIdListOf(textNow));
	const decided = new Set(decidedIdList);
	return containedIdList.filter((id) => before.has(id) && !now.has(id) && !decided.has(id));
}

// the words of a link as Markdown reads them: no bracket ends them early
const labelOf = (name) => String(name ?? '').replace(/([\[\]\\])/g, '\\$1').replace(/\s+/g, ' ').trim() || 'untitled';

// a link to a note or a topic, as it is written into a text
export const linkTextBuild = (node) => `[${labelOf(node?.name)}](${nodeHrefBuild(node?.kind === 'topic' ? 'topic' : 'note', node?.nodeId ?? '')})`;

// an asset as it is written into a text: a picture shown in place, any other file as a link
export function assetTextBuild(node) {
	const isImage = /^image\//.test(String(node?.content?.mime ?? ''));
	return `${isImage ? '!' : ''}[${labelOf(node?.name)}](${nodeHrefBuild('asset', node?.nodeId ?? '')})`;
}
