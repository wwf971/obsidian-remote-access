import test from 'node:test';
import assert from 'node:assert/strict';
import {
	LINK_CLASS_EMBED, LINK_CLASS_LINK, calloutRead, headingTextOf, linkByRawBuild, linkLabelOf, modelLinkGet, noteModelBuild, outlineRead, quoteBodyRead, rawKeyOf,
	targetIsExternal, textHashOf, vaultKeyOf, wikiTargetRead,
} from './vault-markdown.js';

test('what stands inside [[ ]]', () => {
	assert.deepEqual(wikiTargetRead('Note'), { raw: 'Note', target: 'Note', heading: '', alias: '', size: null });
	assert.deepEqual(wikiTargetRead('Folder/Note#A heading|shown'), { raw: 'Folder/Note#A heading', target: 'Folder/Note', heading: 'A heading', alias: 'shown', size: null });
	assert.deepEqual(wikiTargetRead('Note#^block'), { raw: 'Note#^block', target: 'Note', heading: 'block', alias: '', size: null });
	assert.deepEqual(wikiTargetRead('a.png|300'), { raw: 'a.png', target: 'a.png', heading: '', alias: '', size: { width: 300, height: 0 } });
	assert.deepEqual(wikiTargetRead('a.png|300x200').size, { width: 300, height: 200 });
	assert.equal(linkLabelOf(wikiTargetRead('Note#Part')), 'Note > Part');
	assert.equal(linkLabelOf(wikiTargetRead('Note#Part|other')), 'other');
	assert.equal(targetIsExternal('https://example.com'), true);
	assert.equal(targetIsExternal('folder/note.md'), false);
});

test('a target is compared without its alias, its encoding and its case', () => {
	assert.equal(rawKeyOf('Folder/Note|alias'), 'folder/note');
	assert.equal(rawKeyOf('a%20b.md'), 'a b.md');
	assert.equal(rawKeyOf('<a b.md>'), 'a b.md');
	// the two ways a Mac and Windows write "é"
	assert.equal(rawKeyOf('café'), rawKeyOf('café'));
	assert.equal(vaultKeyOf('f1', 'Folder/Note'), vaultKeyOf('f1', 'folder/note|x'));
	assert.notEqual(vaultKeyOf('f1', 'Note'), vaultKeyOf('f2', 'Note'));
	assert.match(vaultKeyOf('f1', 'a "quoted" [name]'), /^f1-[0-9a-z]+$/);
	assert.notEqual(textHashOf('ab'), textHashOf('ba'));
});

test('a link drawn is found among those the service resolved, by its target as written', () => {
	const linkList = [
		{ raw: 'Plan', dst: '', linkKind: 'wiki' },
		{ raw: 'Plan', dst: 'f1', dstFile: { fileId: 'f1', kind: 'note' }, linkKind: 'wiki' },
		{ raw: 'a%20b.png', dst: 'f2', dstFile: { fileId: 'f2', kind: 'file' }, linkKind: 'mdImage' },
		{ raw: 'Gone', dst: '', linkKind: 'wiki' },
	];
	const linkByRaw = linkByRawBuild(linkList);
	// one that leads somewhere is taken before one that does not
	assert.equal(linkByRaw.get('plan').dst, 'f1');
	assert.equal(linkByRaw.get('a b.png').dst, 'f2');
	assert.equal(linkByRaw.get('gone').dst, '');
	assert.equal(linkByRaw.get('never written'), undefined);
});

test('the first line of a quote that is a callout, and what a quote quotes', () => {
	assert.deepEqual(calloutRead('[!note] A title'), { kind: 'note', fold: '', title: 'A title' });
	assert.deepEqual(calloutRead('[!WARNING]-'), { kind: 'warning', fold: '-', title: '' });
	assert.deepEqual(calloutRead('[!tip]+ Open'), { kind: 'tip', fold: '+', title: 'Open' });
	assert.equal(calloutRead('a plain quote'), null);
	assert.equal(calloutRead('[note] no mark'), null);
	assert.equal(quoteBodyRead('> [!note] T\n> line\n\t> in a list\n>\n> > nested'), '[!note] T\nline\nin a list\n\n> nested');
});

test('the headings of a note, each with where it stands', () => {
	const text = [
		'---', 'title: x', '# no heading: a property', '---',
		'# One',
		'',
		'words',
		'',
		'Two words',
		'=====',
		'',
		'```',
		'# in a fenced block',
		'```',
		'## Three **bold** [[Note|shown]] `code` ^id-1',
		'#tag at the start of a line',
		'- an item',
		'-',
		'$$',
		'# in a formula',
		'$$',
		'### Four ###',
	].join('\n');
	const outlineList = outlineRead(text);
	assert.deepEqual(outlineList.map((one) => [one.depth, one.text]), [[1, 'One'], [1, 'Two words'], [2, 'Three bold shown code'], [3, 'Four']]);
	assert.deepEqual(outlineList.map((one) => one.index), [0, 1, 2, 3]);
	// from: where the line of the heading starts
	for (const one of outlineList) assert.equal(text.slice(one.from).split('\n')[0].includes(one.text.split(' ')[0]), true);
	assert.equal(outlineList[0].line, 5);
	assert.equal(headingTextOf('**a** _b_ [c](d.md) ![[e.png]]'), 'a b c e.png');
	assert.deepEqual(outlineRead('no heading\n- item\n---\n'), []);
});

test('the model of a note: its headings, its links as the service listed them, what it shows in place', () => {
	const linkList = [
		{ raw: 'Welcome', dst: 'f1', dstFile: { fileId: 'f1', kind: 'note', name: 'Welcome.md' }, linkKind: 'wiki' },
		{ raw: 'attachments/a.png', dst: 'f2', dstFile: { fileId: 'f2', kind: 'file', name: 'a.png' }, linkKind: 'embed' },
		{ raw: 'Other note', dst: 'f3', dstFile: { fileId: 'f3', kind: 'note', name: 'Other note.md' }, linkKind: 'embed' },
		{ raw: 'Nowhere#Part', dst: '', linkKind: 'wiki' },
		{ raw: 'attachments/a.png', dst: 'f2', dstFile: { fileId: 'f2', kind: 'file', name: 'a.png' }, linkKind: 'mdImage' },
	];
	const model = noteModelBuild({ text: '# Top\n\n[[Welcome]] ![[attachments/a.png]]', linkList });
	assert.deepEqual(model.outlineList.map((one) => one.text), ['Top']);
	assert.deepEqual(model.outgoingList.map((one) => [one.kind, one.target, one.heading, Boolean(one.link.dst)]), [
		[LINK_CLASS_LINK, 'Welcome', '', true], [LINK_CLASS_EMBED, 'attachments/a.png', '', true], [LINK_CLASS_EMBED, 'Other note', '', true],
		[LINK_CLASS_LINK, 'Nowhere', 'Part', false], [LINK_CLASS_EMBED, 'attachments/a.png', '', true],
	]);
	// a note shown in place is no file to ask the bytes of; a file named twice is asked once
	assert.deepEqual(model.embedFileIdList, ['f2']);
	assert.deepEqual(model.resolvedRawList, ['Welcome', 'attachments/a.png', 'Other note', 'attachments/a.png']);
	assert.equal(modelLinkGet(model, 'welcome').dst, 'f1');
	assert.equal(modelLinkGet(model, 'Nowhere#Part').dst, '');
	assert.equal(modelLinkGet(model, 'typed since'), null);
	assert.deepEqual(noteModelBuild({ text: '', linkList: null }).outgoingList, []);
});
