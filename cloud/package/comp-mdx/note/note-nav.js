// Where a reader is in the portals of web-note, as the address of a portal keeps it
// (config.portal.at), and the key a public link's address carries. Pure: tested by note-nav.test.js.
//
//   the place     {head}                the vault, at its top
//                 {head}/t/{topicId}    a topic of it
//                 {head}/n/{noteId}     a note of it, open
//                 head: the id of the vault (the portal Notes), or the key of the link (the portal Shared)
//   a link's key  {serviceId}.{token}   which space issued the link, and its token: ?link={key}

export const LINK_PARAM = 'link';
export const PLACE_TOPIC = 't';
export const PLACE_NOTE = 'n';
const KEY_PATTERN = /^([A-Za-z0-9_-]+)\.([A-Za-z0-9]+)$/;

export function placeBuild(head, kind = '', id = '') {
	const headText = String(head ?? '');
	if (!headText) return '';
	return (kind === PLACE_TOPIC || kind === PLACE_NOTE) && id ? `${headText}/${kind}/${id}` : headText;
}

export function placeRead(at) {
	const partList = String(at ?? '').replace(/^\/+/, '').split('/');
	const head = partList[0] ?? '';
	const kind = partList[1] === PLACE_TOPIC || partList[1] === PLACE_NOTE ? partList[1] : '';
	const id = kind ? String(partList[2] ?? '') : '';
	return { head, kind: id ? kind : '', id };
}

export function linkKeyRead(key) {
	const match = KEY_PATTERN.exec(String(key ?? '').trim());
	return match ? { serviceId: match[1], token: match[2] } : null;
}

export const linkKeyBuild = (serviceId, token) => (serviceId && token ? `${serviceId}.${token}` : '');

export function linkKeyOfSearchGet(search) {
	try {
		return new URLSearchParams(String(search ?? '')).get(LINK_PARAM) ?? '';
	} catch {
		return '';
	}
}

// the address whoever holds a link opens: the page of the portal Shared, with the key. sharedUrl
// may be relative (to base) and may carry a query of its own (the portal of the page), which is kept
export function sharedUrlBuild(sharedUrl, key, base) {
	if (!key || !sharedUrl) return '';
	let url;
	try {
		url = new URL(String(sharedUrl), base);
	} catch {
		return '';
	}
	url.searchParams.set(LINK_PARAM, key);
	// a place of the portal an earlier reader left in the address is not the visitor's
	url.searchParams.delete('at');
	return url.toString();
}
