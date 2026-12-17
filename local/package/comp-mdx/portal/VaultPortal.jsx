import { useEffect, useMemo } from 'react';
import { observer } from 'mobx-react-lite';
import { Settings2 } from 'lucide-react';
import { AuthSessionLine, PortalSwitcher, useDocStores } from '@wwf971/react-doc';
import { Button, CircularProgress, Tooltip, Typography } from '@wwf971/react-comp-misc/mui/material.js';
import { draftKeeperCreate } from '../external/live-editor.js';
import { obsidianApiBuild, transportAccountBuild } from '../vault/obsidian-api.js';
import { DRAFT_KEEPER_NAME } from '../vault/vault-edit.js';
import { PORTAL_MANAGE, TEMPLATE_NAME } from '../vault/vault-format.js';
import { VaultAccess, VaultReader } from '../vault/VaultReader.jsx';
import { VaultStore } from '../vault/VaultStore.js';

// The portal Vault of a space (../../doc/README.md#the-portal-vault): the vaults of the account
// signed in, read as Obsidian shows one. The reading itself is VaultReader, which the portal Shared
// draws too; here: who is asked (the one instance of the account, through the service layer of the
// page), whether the account is served, and the way to the portal Manage.
//
// The store lives as long as the page (one per space and service layer), so the tabs and the
// folders opened are still there after a look at another portal. Where the reader is (the vault,
// the note) is the place of the portal: its address is a link, Back and Forward walk the notes read.

const storeByKey = new Map();

function vaultStoreGet(ref, stores) {
	const key = ref;
	const held = storeByKey.get(key);
	if (held && held.stores === stores) return held.store;
	const api = obsidianApiBuild(transportAccountBuild({ serviceStore: stores.serviceStore, templateName: TEMPLATE_NAME }));
	// what is typed and not saved yet is kept in this browser (the draft keeper of the editor)
	const store = new VaultStore({ api, draftKeeper: draftKeeperCreate({ name: DRAFT_KEEPER_NAME }) });
	storeByKey.set(key, { stores, store });
	return store;
}

// what the requirement of the page says of the account: '' when it may be asked
export function accessOf(require) {
	const status = require?.state?.status ?? 'backendMissing';
	const message = require?.state?.message ?? '';
	if (status === 'met' || status === 'noInstance') return null;
	if (status === 'loading') return { title: 'Reaching the service…', says: '', isWaiting: true };
	if (status === 'signedOut') return { title: 'Sign in to read your vaults', says: 'Your vaults are kept for your account alone. Sign in at the top right.' };
	if (status === 'refused' || status === 'notAllowed') return { title: 'This account is not served here', says: message || 'The account signed in may not use this service.', isError: true };
	if (status === 'templateMissing') return { title: 'The service is not offered to this account', says: message, isError: true };
	if (status === 'down') return { title: 'The service was not reached', says: message || 'Check the connection, then try again.', isError: true };
	return { title: 'This page names no service', says: message || 'The doc page does not say which service keeps the vaults (.doc-page/service.yaml).', isError: true };
}

export const VaultPortal = observer(function VaultPortal({ data = {}, config = {} }) {
	const stores = useDocStores();
	const portal = config.portal;
	const ref = config.objectFrontend?.ref ?? data.ref ?? '';
	const store = useMemo(() => vaultStoreGet(ref, stores), [ref, stores]);
	const serviceStore = stores.serviceStore;
	const require = serviceStore?.requireGet?.(TEMPLATE_NAME);
	const backend = serviceStore?.backendGet?.(require?.state?.backendId);
	const providerRef = serviceStore?.backendProviderRefGet?.(backend) ?? '';
	const access = accessOf(require);
	const isServed = access === null;

	useEffect(() => { store.goSet((at, option) => portal?.atSet?.(at, option)); }, [store, portal]);
	// the account is served: its vaults are asked (again after a sign-in)
	useEffect(() => {
		if (!isServed) return undefined;
		if (store.status === 'idle' || store.status === 'error') void store.load();
		store.start();
		return () => store.stop();
	}, [store, isServed]);
	const at = portal?.at ?? '';
	useEffect(() => { store.placeApply(at); }, [store, at]);

	const managePortal = (portal?.portalList ?? []).find((one) => one.providerRef === ref && one.name === PORTAL_MANAGE);
	const manageOpen = () => { if (managePortal) portal?.open?.(managePortal.id); };
	let body = null;
	if (access) {
		body = <VaultAccess title={access.title} says={access.says} isError={access.isError}>{access.isWaiting ? <CircularProgress size={18} /> : null}</VaultAccess>;
	} else if (store.status === 'idle' || store.status === 'loading') {
		body = <VaultAccess title="Reading your vaults…"><CircularProgress size={18} /></VaultAccess>;
	} else if (store.status === 'error') {
		body = (
			<VaultAccess title="Your vaults were not read" says={store.refusal.text} isError>
				<Button variant="outlined" size="small" onClick={() => void store.load()}>Try again</Button>
			</VaultAccess>
		);
	} else if (store.vaultList.length === 0) {
		body = (
			<VaultAccess title="No vault yet" says="A vault is a folder of notes on a disk at home, read by a local agent you install there. Add an agent, then a vault, in Manage.">
				{managePortal ? <Button variant="contained" size="small" startIcon={<Settings2 size={14} />} onClick={manageOpen}>Open Manage</Button> : null}
			</VaultAccess>
		);
	}
	return (
		<VaultReader
			store={store}
			access={body}
			barLeading={portal?.isSwitcherOffered ? <PortalSwitcher /> : null}
			barTrailing={(
				<>
					{managePortal ? (
						<Tooltip title="The agents and the vaults of your account">
							<Button variant="text" size="small" startIcon={<Settings2 size={14} />} onClick={manageOpen}><Typography component="span" variant="body2">Manage</Typography></Button>
						</Tooltip>
					) : null}
					{providerRef ? <AuthSessionLine providerRef={providerRef} isNameShown={false} reason="Your vaults are kept for your account." /> : null}
				</>
			)}
		/>
	);
});
