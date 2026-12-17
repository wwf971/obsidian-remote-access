// The keys of the portal Vault (../../doc/README.md#keys): the commands, their default keys, how a
// key is written, and how the keys a person changed are kept. Pure: tested by vault-hotkey.test.js.
//
//   a key        "alt+q", "ctrl+shift+f": modifiers (ctrl, shift, alt, meta, in this order) and one
//                key, joined by "+", as react-doc writes its keys (main/doc_page_impl_api_hotkey.md).
//                the key is read from the PLACE of the key on the keyboard (event.code), so alt+q is
//                alt+q on a Mac too, where it types "œ"
//   a command    { id, group, label, says, keyList: [its default keys] }
//   an override  { commandId: [key, key] }: the keys of the commands that differ from their
//                defaults, and nothing else. this is what a vault keeps (vault.setting.hotkey)

export const MODIFIER_LIST = ['ctrl', 'shift', 'alt', 'meta'];
export const KEY_COUNT = 2;

const KEY_BY_CODE = {
	Escape: 'escape', Enter: 'enter', NumpadEnter: 'enter', Space: 'space', Tab: 'tab', Backspace: 'backspace', Delete: 'delete', Insert: 'insert',
	ArrowUp: 'up', ArrowDown: 'down', ArrowLeft: 'left', ArrowRight: 'right', Home: 'home', End: 'end', PageUp: 'pageup', PageDown: 'pagedown',
	Backquote: '`', Minus: '-', Equal: '=', BracketLeft: '[', BracketRight: ']', Backslash: '\\', Semicolon: ';', Quote: "'", Comma: ',', Period: '.', Slash: '/',
};
const LABEL_BY_KEY = {
	escape: 'Esc', enter: 'Enter', space: 'Space', tab: 'Tab', backspace: 'Backspace', delete: 'Delete', insert: 'Insert',
	up: '↑', down: '↓', left: '←', right: '→', home: 'Home', end: 'End', pageup: 'Page Up', pagedown: 'Page Down',
};
const MODIFIER_LABEL = { ctrl: 'Ctrl', shift: 'Shift', alt: 'Alt', meta: 'Win' };
const MODIFIER_LABEL_MAC = { ctrl: '⌃', shift: '⇧', alt: '⌥', meta: '⌘' };
const MODIFIER_ALIAS = { control: 'ctrl', ctrl: 'ctrl', shift: 'shift', alt: 'alt', option: 'alt', opt: 'alt', meta: 'meta', cmd: 'meta', command: 'meta', win: 'meta', super: 'meta' };
const KEY_ALIAS = { esc: 'escape', return: 'enter', spacebar: 'space', del: 'delete', ins: 'insert', arrowup: 'up', arrowdown: 'down', arrowleft: 'left', arrowright: 'right', pgup: 'pageup', pgdn: 'pagedown' };
const KEY_NAME_SET = new Set([...Object.values(KEY_BY_CODE)]);

// the key of a place of the keyboard, '' for a key that is none of the grammar (a modifier alone)
function keyOfCode(code) {
	const text = String(code ?? '');
	if (/^Key[A-Z]$/.test(text)) return text.slice(3).toLowerCase();
	if (/^Digit[0-9]$/.test(text)) return text.slice(5);
	if (/^Numpad[0-9]$/.test(text)) return text.slice(6);
	if (/^F([1-9]|1[0-9]|2[0-4])$/.test(text)) return text.toLowerCase();
	return KEY_BY_CODE[text] ?? '';
}

// the key a keyboard event stands for, '' when it is none (a modifier alone, a key being composed)
export function keyOfEvent(event) {
	if (!event || event.isComposing) return '';
	const key = keyOfCode(event.code);
	if (!key) return '';
	const modifierList = [];
	if (event.ctrlKey) modifierList.push('ctrl');
	if (event.shiftKey) modifierList.push('shift');
	if (event.altKey) modifierList.push('alt');
	if (event.metaKey) modifierList.push('meta');
	return [...modifierList, key].join('+');
}

// whether a key holds ctrl, alt or meta: one that does not is a key of the text while a field has the keyboard
export function keyHasModifier(key) {
	const partList = String(key ?? '').split('+');
	return partList.slice(0, -1).some((part) => part === 'ctrl' || part === 'alt' || part === 'meta') || /^f([1-9]|1[0-9]|2[0-4])$/.test(partList[partList.length - 1]);
}

// whether a key holds alt and neither ctrl nor meta ("alt+q", "alt+shift+left"): on a Mac such a key
// types a letter of its own or moves the caret by a word, so it is the text's while a note is typed
export function keyIsOptionOnly(key) {
	const modifierList = String(key ?? '').split('+').slice(0, -1);
	return modifierList.includes('alt') && !modifierList.includes('ctrl') && !modifierList.includes('meta');
}

// a text read as a key: "Ctrl+Shift+T", "ctrl shift t", "⌥Q" -> "ctrl+shift+t"; '' when it is none
export function keyCanonical(textInput) {
	let text = String(textInput ?? '').trim().toLowerCase();
	if (!text) return '';
	text = text.replace(/⌃/g, 'ctrl+').replace(/⇧/g, 'shift+').replace(/⌥/g, 'alt+').replace(/⌘/g, 'meta+');
	// a "+" that is the key itself is written last: "ctrl++"
	const partList = text === '+' ? ['+'] : text.replace(/\+\+$/, '+plus').split(/[\s+]+/).filter(Boolean).map((part) => (part === 'plus' ? '=' : part));
	const modifierSet = new Set();
	let key = '';
	for (const part of partList) {
		if (MODIFIER_ALIAS[part]) {
			modifierSet.add(MODIFIER_ALIAS[part]);
			continue;
		}
		if (key) return '';
		const name = KEY_ALIAS[part] ?? part;
		if (/^[a-z0-9]$/.test(name) || /^f([1-9]|1[0-9]|2[0-4])$/.test(name) || KEY_NAME_SET.has(name)) key = name;
		else if (name === '←') key = 'left';
		else if (name === '→') key = 'right';
		else if (name === '↑') key = 'up';
		else if (name === '↓') key = 'down';
		else return '';
	}
	if (!key) return '';
	return [...MODIFIER_LIST.filter((one) => modifierSet.has(one)), key].join('+');
}

// a key as a person reads it: "Alt+Q"; on a Mac "⌥Q"
export function labelOf(key, isMac = false) {
	const partList = String(key ?? '').split('+').filter(Boolean);
	if (String(key ?? '').endsWith('++')) partList.push('+');
	if (partList.length === 0) return '';
	const name = partList[partList.length - 1];
	const nameLabel = LABEL_BY_KEY[name] ?? (/^f\d+$/.test(name) ? name.toUpperCase() : name.length === 1 ? name.toUpperCase() : name);
	const modifierList = partList.slice(0, -1);
	if (isMac) return `${modifierList.map((one) => MODIFIER_LABEL_MAC[one] ?? one).join('')}${nameLabel}`;
	return [...modifierList.map((one) => MODIFIER_LABEL[one] ?? one), nameLabel].join('+');
}

export function platformIsMac(navigatorValue = typeof navigator === 'undefined' ? undefined : navigator) {
	return /mac|iphone|ipad/i.test(String(navigatorValue?.userAgentData?.platform ?? navigatorValue?.platform ?? ''));
}

const GROUP_FIND = 'Find';
const GROUP_GO = 'Go';
const GROUP_TAB = 'Tabs';
const GROUP_PANEL = 'Panels';
const GROUP_NOTE = 'Note';
const GROUP_EDIT = 'Write';

// THE COMMANDS of the portal, with their default keys. browsers keep some keys to themselves
// (ctrl+t, ctrl+w, ctrl+n, ctrl+tab): no first default is one of them. Ctrl+N is the second key of
// "New note": it works where the page runs in a window of its own (a desktop app), and a browser
// that keeps it opens its own new window; Alt+N works everywhere. the keys of the editor itself
// (Ctrl+B bold, Ctrl+I italic, Ctrl+E code, Ctrl+K a link, …) are left to it: no default takes one
// (written as they are read; kept in the order of the grammar)
export const COMMAND_LIST = Object.freeze([
	{ id: 'quickSwitcher', group: GROUP_FIND, label: 'Quick Switcher', says: 'Open a note by a part of its path', keyList: ['ctrl+q', 'ctrl+o'] },
	{ id: 'search', group: GROUP_FIND, label: 'Search in the vault', says: 'Find paths and the text of notes', keyList: ['ctrl+shift+f'] },
	{ id: 'navBack', group: GROUP_GO, label: 'Go back', says: 'The note this tab showed before this one', keyList: ['alt+left'] },
	{ id: 'navForward', group: GROUP_GO, label: 'Go forward', says: 'The note this tab left by Go back', keyList: ['alt+right'] },
	{ id: 'treeReveal', group: GROUP_GO, label: 'Show this note in the files', says: 'Open its folders and mark it', keyList: ['alt+shift+e'] },
	{ id: 'treeFocus', group: GROUP_GO, label: 'Go to the files', says: 'The keyboard goes to the file tree', keyList: ['alt+e'] },
	{ id: 'tabClose', group: GROUP_TAB, label: 'Close this tab', says: '', keyList: ['alt+w'] },
	{ id: 'tabNext', group: GROUP_TAB, label: 'Next tab', says: '', keyList: ['alt+shift+right'] },
	{ id: 'tabPrevious', group: GROUP_TAB, label: 'Previous tab', says: '', keyList: ['alt+shift+left'] },
	{ id: 'tabReopen', group: GROUP_TAB, label: 'Open the tab closed last', says: '', keyList: ['alt+shift+t'] },
	{ id: 'sideLeftToggle', group: GROUP_PANEL, label: 'Show or hide the files', says: 'The panel at the left', keyList: ['alt+l'] },
	{ id: 'sideRightToggle', group: GROUP_PANEL, label: 'Show or hide the links', says: 'The panel at the right', keyList: ['alt+r'] },
	{ id: 'sideBacklink', group: GROUP_PANEL, label: 'Show the backlinks', says: 'The notes that link to this one', keyList: ['alt+b'] },
	{ id: 'sideOutgoing', group: GROUP_PANEL, label: 'Show the outgoing links', says: 'What this note links to', keyList: ['alt+o'] },
	{ id: 'sideOutline', group: GROUP_PANEL, label: 'Show the outline', says: 'The headings of this note', keyList: ['alt+u'] },
	{ id: 'noteReload', group: GROUP_NOTE, label: 'Read this note again', says: 'From the disk at home, with every picture and file it shows (not what the agent kept)', keyList: ['alt+shift+r'] },
	{ id: 'notePathCopy', group: GROUP_NOTE, label: 'Copy the path of this note', says: '', keyList: ['alt+c'] },
	{ id: 'fileMove', group: GROUP_NOTE, label: 'Move or rename…', says: 'This note or file: another folder, another name; the links to it written anew (a vault that is editable)', keyList: ['ctrl+m'] },
	{ id: 'hotkeyOpen', group: GROUP_NOTE, label: 'Keys…', says: 'This table', keyList: ['alt+k'] },
	{ id: 'noteEditToggle', group: GROUP_EDIT, label: 'Reading or editing', says: 'Switch the note shown between reading and editing (a vault that is editable)', keyList: ['ctrl+shift+e'] },
	{ id: 'noteSave', group: GROUP_EDIT, label: 'Save this note', says: 'Write what was typed to the disk at home; until then it is kept in this browser', keyList: ['ctrl+s'] },
	{ id: 'noteDiscard', group: GROUP_EDIT, label: 'Discard the changes…', says: 'Give up what was typed since the note was saved', keyList: [] },
	{ id: 'noteNew', group: GROUP_EDIT, label: 'New note…', says: 'A note made in a folder, then written', keyList: ['alt+n', 'ctrl+n'] },
	{ id: 'folderNew', group: GROUP_EDIT, label: 'New folder…', says: '', keyList: ['alt+shift+n'] },
].map((command) => Object.freeze({ ...command, keyList: Object.freeze(command.keyList.map((key) => keyCanonical(key))) })));

const COMMAND_BY_ID = Object.fromEntries(COMMAND_LIST.map((one) => [one.id, one]));

// what an override holds that reads: known commands, each with keys of the grammar
export function overrideRead(overrideInput) {
	const override = {};
	if (!overrideInput || typeof overrideInput !== 'object') return override;
	for (const [id, keyListInput] of Object.entries(overrideInput)) {
		if (!COMMAND_BY_ID[id] || !Array.isArray(keyListInput)) continue;
		const keyList = [];
		for (const one of keyListInput.slice(0, KEY_COUNT)) {
			const key = keyCanonical(one);
			if (key && !keyList.includes(key)) keyList.push(key);
		}
		override[id] = keyList;
	}
	return override;
}

// the keys of each command now: its default, or what the override says
export function keyListByCommandBuild(overrideInput) {
	const override = overrideRead(overrideInput);
	return Object.fromEntries(COMMAND_LIST.map((command) => [command.id, [...(override[command.id] ?? command.keyList)]]));
}

// the rows of the table of keys (HotkeyTable of the kit)
export function rowListBuild(keyListByCommand) {
	return COMMAND_LIST.map((command) => ({
		id: command.id, group: command.group, label: command.label, nameList: [command.id, command.says].filter(Boolean),
		keyList: Array.from({ length: KEY_COUNT }, (_, index) => keyListByCommand[command.id]?.[index] ?? ''),
	}));
}

// one key of one command set ('' cleared): a cleared first key gives its place to the second
export function keyListByCommandSet(keyListByCommand, id, index, keyInput) {
	const key = keyCanonical(keyInput);
	const keyList = Array.from({ length: KEY_COUNT }, (_, at) => keyListByCommand[id]?.[at] ?? '');
	keyList[index] = key;
	const kept = keyList.filter((one, at) => one && keyList.indexOf(one) === at);
	return { ...keyListByCommand, [id]: kept };
}

// what is kept of the keys: only the commands that differ from their defaults
export function overrideOf(keyListByCommand) {
	const override = {};
	for (const command of COMMAND_LIST) {
		const keyList = (keyListByCommand[command.id] ?? command.keyList).filter(Boolean);
		if (keyList.length !== command.keyList.length || keyList.some((key, index) => key !== command.keyList[index])) override[command.id] = keyList;
	}
	return override;
}

// the command each key runs: { key: commandId }. a key given to two commands runs the first
export function commandByKeyBuild(keyListByCommand) {
	const commandByKey = {};
	for (const command of COMMAND_LIST) for (const key of keyListByCommand[command.id] ?? []) if (key && !commandByKey[key]) commandByKey[key] = command.id;
	return commandByKey;
}

// the first key of a command, as it is read (for a tooltip, a menu entry): '' when it has none
export function commandKeyLabelOf(keyListByCommand, id, isMac = false) {
	const key = keyListByCommand?.[id]?.[0] ?? '';
	return key ? labelOf(key, isMac) : '';
}

export const overrideIsSame = (one, other) => JSON.stringify(overrideOf(keyListByCommandBuild(one))) === JSON.stringify(overrideOf(keyListByCommandBuild(other)));
