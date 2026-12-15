import { createElement, Fragment } from 'react';
import { compDefine, compIconDefine } from '@wwf971/react-doc';
import { obsidianRemoteConfigPackage } from '../vault/vault-format.js';
import { ManagePortal } from './ManagePortal.jsx';
import { SharedPortal } from './SharedPortal.jsx';
import { VaultPortal } from './VaultPortal.jsx';

// The portals of a space of obsidian-remote (../../type.yaml: portalList of obsidian-remote.space;
// @react-doc/main/doc_page_impl_portal.md). Each draws the standard switcher in its own bar.

// a note with a link leaving it
const VaultPortalIcon = compIconDefine(createElement(Fragment, null,
	createElement('path', { d: 'M6 3h9l4 4v14H6z' }),
	createElement('path', { d: 'M15 3v4h4M9 12h6M9 16h4' }),
));

// a machine and what it holds
const ManagePortalIcon = compIconDefine(createElement(Fragment, null,
	createElement('rect', { x: 3, y: 4, width: 18, height: 7, rx: 1.5 }),
	createElement('rect', { x: 3, y: 13, width: 18, height: 7, rx: 1.5 }),
	createElement('path', { d: 'M7 7.5h.01M7 16.5h.01' }),
));

// a note handed on
const SharedPortalIcon = compIconDefine(createElement(Fragment, null,
	createElement('circle', { cx: 6, cy: 12, r: 2.5 }),
	createElement('circle', { cx: 18, cy: 6, r: 2.5 }),
	createElement('circle', { cx: 18, cy: 18, r: 2.5 }),
	createElement('path', { d: 'M8.2 10.9 15.8 7.1M8.2 13.1l7.6 3.8' }),
));

export const ObsidianRemoteVaultPortalDefine = compDefine(VaultPortal, {
	placementList: ['portal'],
	expose: {
		meta: {
			label: 'Obsidian Remote: the portal Vault',
			description: 'A vault read as Obsidian shows it, in the whole window: the file tree, tabs of notes, links and backlinks, a quick switcher, search, keys.',
			isNotInDoc: true,
			configPackage: obsidianRemoteConfigPackage,
		},
		icon: VaultPortalIcon,
		portal: { deviceList: ['browser', 'desktop'], switcherPlace: 'own' },
	},
});

export const ObsidianRemoteManagePortalDefine = compDefine(ManagePortal, {
	placementList: ['portal'],
	expose: {
		meta: {
			label: 'Obsidian Remote: the portal Manage',
			description: 'The local agents of the account (their network places, what they mounted, their state) and its vaults (how each is reached, its scan, its settings, its public links).',
			isNotInDoc: true,
			configPackage: obsidianRemoteConfigPackage,
		},
		icon: ManagePortalIcon,
		portal: { deviceList: ['browser', 'desktop'], switcherPlace: 'own' },
	},
});

export const ObsidianRemoteSharedPortalDefine = compDefine(SharedPortal, {
	placementList: ['portal'],
	expose: {
		meta: {
			label: 'Obsidian Remote: the portal Shared',
			description: 'One vault as a public link opens it, for whoever holds the link: read only, no account.',
			isNotInDoc: true,
			configPackage: obsidianRemoteConfigPackage,
		},
		icon: SharedPortalIcon,
		portal: { deviceList: ['browser', 'desktop'], switcherPlace: 'own' },
	},
});
