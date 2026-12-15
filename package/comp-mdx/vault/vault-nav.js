// Where a reader is in a vault, as the address of a portal keeps it (config.portal.at), and the key
// a public link's address carries. Pure: tested by vault-nav.test.js.
//
//   the place     {head}/{fileId}     head: the id of the vault (the portal Vault), or the key of the
//                                     link (the portal Shared); fileId: the note or file open, '' for none
//   a link's key  {serviceId}.{token} which space issued the link, and its token: ?link={key}

export const LINK_PARAM = 'link';
const KEY_PATTERN = /^([A-Za-z0-9_-]+)\.([A-Za-z0-9]+)$/;

export function placeBuild(head, fileId = '') {
	const headText = String(head ?? '');
	if (!headText) return '';
	return fileId ? `${headText}/${fileId}` : headText;
}

export function placeRead(at) {
	const text = String(at ?? '').replace(/^\/+/, '');
	const index = text.indexOf('/');
	if (index < 0) return { head: text, fileId: '' };
	return { head: text.slice(0, index), fileId: text.slice(index + 1) };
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
