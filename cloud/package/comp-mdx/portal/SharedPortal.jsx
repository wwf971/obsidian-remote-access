import { useEffect, useMemo } from 'react';
import { observer } from 'mobx-react-lite';
import { PortalSwitcher, useDocStores } from '@wwf971/react-doc';
import { Button, Chip, CircularProgress } from '@wwf971/react-comp-misc/mui/material.js';
import { draftKeeperCreate } from '../external/live-editor.js';
import { compPackageListLoad } from '../note/note-live.js';
import { linkKeyOfSearchGet, linkKeyRead, placeRead } from '../note/note-nav.js';
import { NoteAccess, SharedApp } from '../note/NoteShell.jsx';
import { NoteStore } from '../note/NoteStore.js';
import { transportLinkBuild, webNoteApiBuild } from '../note/web-note-api.js';
import { DRAFT_KEEPER_NAME } from './NotePortal.jsx';

// The portal Shared of a space (../../doc/README.md#the-portal-shared): one note as a public link
// opens it, for whoever holds the link. No account and no sign-in: everything is asked through the
// public api linkCall of the service, with the key the address carries.
//
// The key is read from the address (?link={serviceId}.{token}) and kept as the place of the portal,
// so the address stays a link of its own and a reload finds it. A link that gives edit writes the
// note as its owner does; what its holder typed and did not save is kept in their browser, apart
// from the drafts of an account and of any other link.

const storeByKey = new Map();

function sharedStoreGet(key, stores) {
	const held = storeByKey.get(key);
	if (held && held.stores === stores) return held.store;
	const api = webNoteApiBuild(transportLinkBuild({
		publicCall: (serviceId, apiName, params) => stores.serviceStore.publicCall(serviceId, apiName, params),
		key,
	}));
	const read = linkKeyRead(key);
	const store = new NoteStore({ api, draftKeeper: draftKeeperCreate({ name: DRAFT_KEEPER_NAME }), draftScope: `link-${read?.token?.slice(0, 12) ?? 'none'}`, compLoad: compPackageListLoad });
	store.placeHeadSet(key);
	storeByKey.set(key, { stores, store });
	return store;
}

export const SharedPortal = observer(function SharedPortal({ config = {} }) {
	const stores = useDocStores();
	const portal = config.portal;
	// the key of the link: what the address was opened with, else the place of the portal
	const keyOfAddress = useMemo(() => (typeof window === 'undefined' ? '' : linkKeyOfSearchGet(window.location.search)), []);
	const at = portal?.at ?? '';
	const key = keyOfAddress || placeRead(at).head;
	const isKey = linkKeyRead(key) !== null;
	const store = useMemo(() => sharedStoreGet(key, stores), [key, stores]);

	useEffect(() => { if (isKey && store.status === 'idle') void store.linkLoad(); }, [store, isKey]);
	// the link is the place of the portal, whatever else the address held
	useEffect(() => { if (isKey && placeRead(at).head !== key) portal?.atSet?.(key, { historyMode: 'replace' }); }, [at, key, isKey, portal]);

	const entry = store.entryActive;
	const isEditable = entry?.access?.isEditable === true;
	let body = null;
	if (!isKey) {
		body = <NoteAccess title="This address opens nothing" says="It holds no key of a public link. Ask whoever gave it to you for the whole address." isError />;
	} else if (store.status === 'idle' || store.status === 'loading') {
		body = <NoteAccess title="Opening the note…"><CircularProgress size={18} /></NoteAccess>;
	} else if (store.status === 'error') {
		body = (
			<NoteAccess title={store.refusal.isFinal ? 'Nothing to read here' : 'The note was not reached'} says={store.refusal.text} isError>
				{store.refusal.isFinal ? null : <Button variant="outlined" size="small" onClick={() => void store.linkLoad()}>Try again</Button>}
			</NoteAccess>
		);
	}
	return (
		<SharedApp
			store={store}
			access={body}
			barLeading={portal?.isSwitcherOffered ? <PortalSwitcher /> : null}
			barTrailing={body ? null : isEditable
				? <Chip size="small" variant="outlined" label="Shared by a link · may edit" title="This public link gives edit: you read this note and may change its text and its metadata, and add files to it. No account is needed" />
				: <Chip size="small" variant="outlined" label="Shared by a link · read only" title="You read this note by a public link: nothing is changed, and no account is needed" />}
		/>
	);
});
