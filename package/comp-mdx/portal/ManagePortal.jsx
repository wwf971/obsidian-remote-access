import { useCallback, useEffect, useMemo } from 'react';
import { observer } from 'mobx-react-lite';
import { BookOpen } from 'lucide-react';
import { AuthSessionLine, PortalSwitcher, useDocStores } from '@wwf971/react-doc';
import { Button, CircularProgress, Tooltip } from '@wwf971/react-comp-misc/mui/material.js';
import { ManageStore } from '../manage/ManageStore.js';
import { ManageView } from '../manage/ManageView.jsx';
import { obsidianApiBuild, transportAccountBuild } from '../vault/obsidian-api.js';
import { PORTAL_SHARED, PORTAL_VAULT, TEMPLATE_NAME, preferenceGet } from '../vault/vault-format.js';
import { placeBuild } from '../vault/vault-nav.js';
import { VaultAccess } from '../vault/VaultReader.jsx';
import { accessOf } from './VaultPortal.jsx';

// The portal Manage of a space (../../doc/README.md#the-portal-manage): the local agents of the
// account signed in and the vaults each reads. What it draws is ManageView; here: who is asked (the
// one instance of the account, through the service layer of the page), whether the account is
// served, the address of a public link of a vault (packageConfig SharedUrl, else the portal Shared
// of this page), and the way to the portal Vault.
//
// The store lives as long as the page; the place shown (the overview, an agent, a vault) is the
// place of the portal, so Back and Forward walk it.

const storeByKey = new Map();

function manageStoreGet(ref, stores) {
	const held = storeByKey.get(ref);
	if (held && held.stores === stores) return held.store;
	const store = new ManageStore({ api: obsidianApiBuild(transportAccountBuild({ serviceStore: stores.serviceStore, templateName: TEMPLATE_NAME })) });
	storeByKey.set(ref, { stores, store });
	return store;
}

export const ManagePortal = observer(function ManagePortal({ data = {}, config = {} }) {
	const stores = useDocStores();
	const portal = config.portal;
	const ref = config.objectFrontend?.ref ?? data.ref ?? '';
	const store = useMemo(() => manageStoreGet(ref, stores), [ref, stores]);
	const serviceStore = stores.serviceStore;
	const require = serviceStore?.requireGet?.(TEMPLATE_NAME);
	const backend = serviceStore?.backendGet?.(require?.state?.backendId);
	const providerRef = serviceStore?.backendProviderRefGet?.(backend) ?? '';
	const access = accessOf(require);
	const isServed = access === null;
	const preference = preferenceGet(config.packageConfig);
	const portalOf = (name) => (portal?.portalList ?? []).find((one) => one.providerRef === ref && one.name === name);
	const vaultPortal = portalOf(PORTAL_VAULT);
	const sharedPortal = portalOf(PORTAL_SHARED);
	// where whoever holds a link is sent: the address the page is configured with, else the portal Shared of this page
	const sharedUrlGet = useCallback(() => preference.SharedUrl || (sharedPortal ? stores.portalStore?.hrefGet?.(sharedPortal.id) ?? '' : ''), [preference.SharedUrl, sharedPortal, stores]);

	useEffect(() => { store.goSet((at, option) => portal?.atSet?.(at, option)); }, [store, portal]);
	useEffect(() => {
		if (!isServed) return undefined;
		if (store.status === 'idle' || store.status === 'error') void store.load();
		store.start();
		return () => store.stop();
	}, [store, isServed]);
	const at = portal?.at ?? '';
	useEffect(() => { store.placeApply(at); }, [store, at]);

	const vaultRead = (vaultId) => { if (vaultPortal) portal?.open?.(vaultPortal.id, { at: placeBuild(vaultId) }); };
	let body = null;
	if (access) {
		body = <VaultAccess title={access.title.replace('read your vaults', 'manage your vaults')} says={access.says} isError={access.isError}>{access.isWaiting ? <CircularProgress size={18} /> : null}</VaultAccess>;
	} else if (store.status === 'idle' || (store.status === 'loading' && store.agentList.length === 0 && store.vaultList.length === 0)) {
		body = <VaultAccess title="Reading your agents and vaults…"><CircularProgress size={18} /></VaultAccess>;
	} else if (store.status === 'error') {
		body = (
			<VaultAccess title="Your agents and vaults were not read" says={store.refusal.text} isError>
				<Button variant="outlined" size="small" onClick={() => void store.load()}>Try again</Button>
			</VaultAccess>
		);
	}
	return (
		<ManageView
			store={store}
			access={body}
			sharedUrlGet={sharedUrlGet}
			onVaultRead={vaultPortal ? vaultRead : undefined}
			barLeading={portal?.isSwitcherOffered ? <PortalSwitcher /> : null}
			barTrailing={(
				<>
					{vaultPortal ? (
						<Tooltip title="Read your vaults as Obsidian shows them">
							<Button variant="text" size="small" startIcon={<BookOpen size={14} />} onClick={() => portal?.open?.(vaultPortal.id)}>Vault</Button>
						</Tooltip>
					) : null}
					{providerRef ? <AuthSessionLine providerRef={providerRef} isNameShown={false} reason="Your agents and vaults are kept for your account." /> : null}
				</>
			)}
		/>
	);
});
