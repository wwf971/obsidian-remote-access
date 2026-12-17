import { useCallback, useEffect, useMemo } from 'react';
import { observer } from 'mobx-react-lite';
import { AuthSessionLine, PortalSwitcher, useDocStores } from '@wwf971/react-doc';
import { Button, CircularProgress } from '@wwf971/react-comp-misc/mui/material.js';
import { draftKeeperCreate } from '../external/live-editor.js';
import { PORTAL_SHARED, TEMPLATE_NAME, webNoteConfigRead } from '../note/note-format.js';
import { compPackageListLoad } from '../note/note-live.js';
import { NoteAccess, NoteApp } from '../note/NoteShell.jsx';
import { NoteStore } from '../note/NoteStore.js';
import { transportAccountBuild, webNoteApiBuild } from '../note/web-note-api.js';

// The portal Notes of a space (../../doc/README.md#the-portal-notes): the vaults of the account
// signed in. What is drawn is NoteApp; here: who is asked (the one instance of the account, through
// the service layer of the page), whether the account is served, and where a public link of a note
// sends its holder (the preference SharedUrl of the package, else the portal Shared of this page).
//
// The store lives as long as the page (one per space and service layer), so the tabs and what was
// typed are still there after a look at another portal. Where one is (the vault, the topic, the
// note) is the place of the portal: its address is a link, and Back and Forward walk it.

export const DRAFT_KEEPER_NAME = 'web-note';
const storeByKey = new Map();

function noteStoreGet(ref, stores) {
	const held = storeByKey.get(ref);
	if (held && held.stores === stores) return held.store;
	const api = webNoteApiBuild(transportAccountBuild({ serviceStore: stores.serviceStore, templateName: TEMPLATE_NAME }));
	const store = new NoteStore({ api, draftKeeper: draftKeeperCreate({ name: DRAFT_KEEPER_NAME }), compLoad: compPackageListLoad });
	storeByKey.set(ref, { stores, store });
	return store;
}

// what the requirement of the page says of the account: null when it may be asked
export function accessOf(require) {
	const status = require?.state?.status ?? 'backendMissing';
	const message = require?.state?.message ?? '';
	if (status === 'met' || status === 'noInstance') return null;
	if (status === 'loading') return { title: 'Reaching the service…', says: '', isWaiting: true };
	if (status === 'signedOut') return { title: 'Sign in to open your vaults', says: 'Your vaults are kept for your account alone. Sign in at the top right.' };
	if (status === 'refused' || status === 'notAllowed') return { title: 'This account is not served here', says: message || 'The account signed in may not use this service.', isError: true };
	if (status === 'templateMissing') return { title: 'The service is not offered to this account', says: message, isError: true };
	if (status === 'down') return { title: 'The service was not reached', says: message || 'Check the connection, then try again.', isError: true };
	return { title: 'This page names no service', says: message || 'The doc page does not say which service keeps the vaults (.doc-page/service.yaml).', isError: true };
}

export const NotePortal = observer(function NotePortal({ data = {}, config = {} }) {
	const stores = useDocStores();
	const portal = config.portal;
	const ref = config.objectFrontend?.ref ?? data.ref ?? '';
	const store = useMemo(() => noteStoreGet(ref, stores), [ref, stores]);
	const serviceStore = stores.serviceStore;
	const require = serviceStore?.requireGet?.(TEMPLATE_NAME);
	const backend = serviceStore?.backendGet?.(require?.state?.backendId);
	const providerRef = serviceStore?.backendProviderRefGet?.(backend) ?? '';
	const access = accessOf(require);
	const isServed = access === null;
	const preference = webNoteConfigRead(config.packageConfig);
	const sharedPortal = (portal?.portalList ?? []).find((one) => one.providerRef === ref && one.name === PORTAL_SHARED);
	const sharedUrlGet = useCallback(() => preference.SharedUrl || (sharedPortal ? stores.portalStore?.hrefGet?.(sharedPortal.id) ?? '' : ''), [preference.SharedUrl, sharedPortal, stores]);

	useEffect(() => { store.goSet((at, option) => portal?.atSet?.(at, option)); }, [store, portal]);
	const at = portal?.at ?? '';
	useEffect(() => { store.placeApply(at); }, [store, at]);
	// the account is served: its vaults are asked (again after a sign-in)
	useEffect(() => {
		if (isServed && (store.status === 'idle' || store.status === 'error')) void store.load();
	}, [store, isServed]);

	let body = null;
	if (access) {
		body = <NoteAccess title={access.title} says={access.says} isError={access.isError}>{access.isWaiting ? <CircularProgress size={18} /> : null}</NoteAccess>;
	} else if (store.status === 'idle' || store.status === 'loading') {
		body = <NoteAccess title="Reading your vaults…"><CircularProgress size={18} /></NoteAccess>;
	} else if (store.status === 'error') {
		body = (
			<NoteAccess title="Your vaults were not read" says={store.refusal.text} isError>
				<Button variant="outlined" size="small" onClick={() => void store.load()}>Try again</Button>
			</NoteAccess>
		);
	}
	return (
		<NoteApp
			store={store}
			access={body}
			sharedUrlGet={sharedUrlGet}
			barLeading={portal?.isSwitcherOffered ? <PortalSwitcher /> : null}
			barTrailing={providerRef ? <AuthSessionLine providerRef={providerRef} isNameShown={false} reason="Your vaults are kept for your account." /> : null}
		/>
	);
});
