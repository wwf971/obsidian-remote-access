import { useEffect, useMemo } from 'react';
import { observer } from 'mobx-react-lite';
import { PortalSwitcher, useDocStores } from '@wwf971/react-doc';
import { Button, Chip, CircularProgress } from '@wwf971/react-comp-misc/mui/material.js';
import { draftKeeperCreate } from '../external/live-editor.js';
import { obsidianApiBuild, transportLinkBuild } from '../vault/obsidian-api.js';
import { DRAFT_KEEPER_NAME } from '../vault/vault-edit.js';
import { textHashOf } from '../vault/vault-markdown.js';
import { linkKeyOfSearchGet, linkKeyRead, placeRead } from '../vault/vault-nav.js';
import { VaultAccess, VaultReader } from '../vault/VaultReader.jsx';
import { VaultStore } from '../vault/VaultStore.js';

// The portal Shared of a space (../../doc/README.md#the-portal-shared): one vault as a public link
// opens it, for whoever holds the link. No account and no sign-in: every reading api is asked
// through the public api linkCall of the service, with the key the address carries.
//
// The key is read from the address (?link={serviceId}.{token}) and kept as the head of the place of
// the portal ({key}/{the note open}), so the address stays a link of its own and a reload finds it.
// The keys of the vault are read, not written. A link that gives edit writes the notes of an
// editable vault as its owner does (the same reader); what its holder typed and did not save is kept
// in their browser, with the widths of the panels and nothing else.

const storeByKey = new Map();

function sharedStoreGet(key, stores) {
	const held = storeByKey.get(key);
	if (held && held.stores === stores) return held.store;
	const api = obsidianApiBuild(transportLinkBuild({
		publicCall: (serviceId, apiName, params) => stores.serviceStore.publicCall(serviceId, apiName, params),
		key,
	}));
	// a link that gives edit writes notes: what is typed is kept in the browser of its holder, apart
	// from the drafts of an account and of any other link
	const store = new VaultStore({ api, draftKeeper: draftKeeperCreate({ name: DRAFT_KEEPER_NAME }), draftScope: `link-${textHashOf(key)}` });
	store.placeHeadSet(key);
	storeByKey.set(key, { stores, store });
	return store;
}

export const SharedPortal = observer(function SharedPortal({ config = {} }) {
	const stores = useDocStores();
	const portal = config.portal;
	// the key of the link: what the address was opened with, else the head of the place of the portal
	const keyOfAddress = useMemo(() => (typeof window === 'undefined' ? '' : linkKeyOfSearchGet(window.location.search)), []);
	const at = portal?.at ?? '';
	const key = keyOfAddress || placeRead(at).head;
	const isKey = linkKeyRead(key) !== null;
	const store = useMemo(() => sharedStoreGet(key, stores), [key, stores]);

	useEffect(() => { store.goSet((place, option) => portal?.atSet?.(place, option)); }, [store, portal]);
	useEffect(() => {
		if (!isKey) return undefined;
		if (store.status === 'idle') void store.load();
		store.start();
		return () => store.stop();
	}, [store, isKey]);
	useEffect(() => {
		// the link is the place of the portal, whatever else the address held
		if (isKey && placeRead(at).head !== key) portal?.atSet?.(key, { historyMode: 'replace' });
		else store.placeApply(at);
	}, [store, at, key, isKey, portal]);

	let body = null;
	if (!isKey) {
		body = <VaultAccess title="This address opens nothing" says="It holds no key of a public link. Ask whoever gave it to you for the whole address." isError />;
	} else if (store.status === 'idle' || store.status === 'loading') {
		body = <VaultAccess title="Opening the vault…"><CircularProgress size={18} /></VaultAccess>;
	} else if (store.status === 'error') {
		body = (
			<VaultAccess title={store.refusal.isFinal ? 'Nothing to read here' : 'The vault was not reached'} says={store.refusal.text} isError>
				{store.refusal.isFinal ? null : <Button variant="outlined" size="small" onClick={() => void store.load()}>Try again</Button>}
			</VaultAccess>
		);
	}
	return (
		<VaultReader
			store={store}
			access={body}
			barLeading={portal?.isSwitcherOffered ? <PortalSwitcher /> : null}
			barTrailing={store.isEditAllowed
				? <Chip size="small" variant="outlined" label="Shared by a link · may edit" title="This public link gives edit: you read this vault, and may write its notes, make new ones, and move and rename its files. No account is needed" />
				: <Chip size="small" variant="outlined" label="Shared by a link · read only" title="You read this vault by a public link: nothing is changed, and no account is needed" />}
		/>
	);
});
