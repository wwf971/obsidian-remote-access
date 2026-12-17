import { createElement, Fragment } from 'react';
import { compDefine, compIconDefine } from '@wwf971/react-doc';
import { webNoteConfigPackage } from '../note/note-format.js';
import { NotePortal } from './NotePortal.jsx';
import { SharedPortal } from './SharedPortal.jsx';

// The portals of a space of web-note (../../type.yaml: portalList of web-note.space;
// @react-doc/main/doc_page_impl_portal.md). Each draws the standard switcher in its own bar.

// a note under a topic
const NotePortalIcon = compIconDefine(createElement(Fragment, null,
	createElement('path', { d: 'M5 4h10l4 4v12H5z' }),
	createElement('path', { d: 'M15 4v4h4M8 12h8M8 16h5' }),
));

// a note handed on
const SharedPortalIcon = compIconDefine(createElement(Fragment, null,
	createElement('circle', { cx: 6, cy: 12, r: 2.5 }),
	createElement('circle', { cx: 18, cy: 6, r: 2.5 }),
	createElement('circle', { cx: 18, cy: 18, r: 2.5 }),
	createElement('path', { d: 'M8.2 10.9 15.8 7.1M8.2 13.1l7.6 3.8' }),
));

export const WebNoteNotePortalDefine = compDefine(NotePortal, {
	placementList: ['portal'],
	expose: {
		meta: {
			label: 'Web Note: the portal Notes',
			description: 'The vaults of the account, in the whole window: topics walked as an explorer or as a graph, notes with their metadata, relationships and text, editing with drafts, the trash, public links.',
			isNotInDoc: true,
			configPackage: webNoteConfigPackage,
		},
		icon: NotePortalIcon,
		portal: { deviceList: ['browser', 'desktop'], switcherPlace: 'own' },
	},
});

export const WebNoteSharedPortalDefine = compDefine(SharedPortal, {
	placementList: ['portal'],
	expose: {
		meta: {
			label: 'Web Note: the portal Shared',
			description: 'One note as a public link opens it, for whoever holds the link: read, or edited where the link gives edit. No account.',
			isNotInDoc: true,
			configPackage: webNoteConfigPackage,
		},
		icon: SharedPortalIcon,
		portal: { deviceList: ['browser', 'desktop'], switcherPlace: 'own' },
	},
});
