// Makes a doc page of web-note: the portal Notes for whoever signs in with the user pool of a
// deployment, and the portal Shared for whoever holds a public link of a note. The page the PRODUCT
// is made of (product-page.mjs) and the page served while it runs against the deployed backend
// (page-create.mjs, site-dev.mjs) are this one page.
//
//   entry                 the packages web-note, remote-service and yamd-code-mirror (by their names) and
//                         aws-utils; the portal Notes opens the page (PortalDefault); where a public
//                         link sends its holder (packageConfig web-note SharedUrl, from sharedUrl)
//   .doc-page/service.yaml   ONE address of a backend: the backend service subsystem of the deployment
//                         (@aws_oa/_doc_page_service), asked as the person signed in, and that the page
//                         relies on the service template "web-note". where the service runs is nowhere
//                         in the page
//   object Account        the auth provider of the deployment (the user pool)
//   object Space          of the type web-note.space: it keeps nothing, every account that opens the
//                         page has a space of its own at the service
//   documents             README.md (what this is, the first note in four steps), account.md
//
// The values come from the config_gen.yaml the ensure scripts of the backends wrote, in the
// repository of the backends a script is given (--aws-oa; _doc_page_service: where the subsystem
// is; _0_auth_cognito: the auth provider). The page is the same every time: its two objects are
// made with the ids the first run recorded in ../page-id.yaml, so the address of a portal
// (…?portal=frontend:{spaceId}/note) and what a deployment shows stay.
import fs from 'node:fs';
import path from 'node:path';
import { DIR_PACKAGE, pageApiOpen } from './page-script-util.mjs';

export const FILE_PAGE_ID = path.join(DIR_PACKAGE, 'page-id.yaml');

const TYPE_SPACE = 'web-note.space';
const TYPE_ACCOUNT = 'aws-utils.auth-cognito';
export const PORTAL_NAME = 'note';
const TEMPLATE_NAME = 'web-note';
const PACKAGE_NAME = 'web-note';
const BACKEND_ID = 'cloud';
const BACKEND_TYPE = 'remote-service.subsystem';
// the packages the page needs that react-doc's package/ folder does not hold, by the name of their
// folder among the packages given (package-link.mjs, or the links of the product)
// (yamd-code-mirror: the editor of notes, which the package web-note needs)
const PACKAGE_BY_FOLDER = { 'web-note': 'web-note', 'remote-service': 'remote-service', 'yamd-code-mirror': 'yamd-code-mirror' };

const block = (object, mode) => ['<!--renderComp=ObjectFrontend-->', '```yaml', `object: frontend:${object}`, `mode: ${mode}`, '```'].join('\n');

function genRead(yaml, dirAwsOa, subName, key) {
	const file = path.join(dirAwsOa, subName, 'config_gen.yaml');
	if (!fs.existsSync(file)) throw new Error(`${file} is not there: run the ensure scripts of ${subName} first`);
	const value = (yaml.parse(fs.readFileSync(file, 'utf-8')) ?? {})[key];
	if (!value) throw new Error(`${file} has no ${key}: run the ensure scripts of ${subName} first`);
	return value;
}

// the ids of the objects of a page, kept in ../page-id.yaml under a key of that page
export function pageIdRead(yaml, key) {
	const held = fs.existsSync(FILE_PAGE_ID) ? yaml.parse(fs.readFileSync(FILE_PAGE_ID, 'utf-8')) ?? {} : {};
	return { accountObjectId: String(held[key]?.accountObjectId ?? ''), spaceObjectId: String(held[key]?.spaceObjectId ?? '') };
}

function pageIdWrite(yaml, key, value) {
	const held = fs.existsSync(FILE_PAGE_ID) ? yaml.parse(fs.readFileSync(FILE_PAGE_ID, 'utf-8')) ?? {} : {};
	const text = [
		'# The ids of the objects of the doc pages of web-note (script-page/web-note-page.mjs), written',
		'# by the first page made and used by every page made after: the address of a portal',
		'# (…?portal=frontend:{spaceObjectId}/note), and what a deployment of the product shows, name the',
		'# space by its id. No data is filed under them (every account has its space at the service, under',
		'# its own user id). Kept in git: an id is no secret.',
		yaml.stringify({ ...held, [key]: value }).trimEnd(),
		'',
	].join('\n');
	fs.writeFileSync(FILE_PAGE_ID, text);
}

// what a page is made with: { subsystemUrl, auth } of the deployment of the backends in dirAwsOa
export function backendOfDeploymentRead(yaml, dirAwsOa) {
	const provider = genRead(yaml, dirAwsOa, '_0_auth_cognito', 'auth_provider');
	const auth = { region: provider.region, userPoolId: provider.userPoolId, clientId: provider.clientId, accountApiUrl: provider.accountApiUrl };
	const missing = Object.entries(auth).filter(([, one]) => !one).map(([key]) => `auth_provider.${key}`);
	if (provider.federated) auth.federated = provider.federated;
	const subsystemUrl = genRead(yaml, dirAwsOa, '_doc_page_service', 'doc_page_service').api_endpoint;
	if (!subsystemUrl) missing.push('doc_page_service.api_endpoint');
	if (missing.length) throw new Error(`missing in the config_gen.yaml of the backends: ${missing.join(', ')}`);
	return { subsystemUrl, auth };
}

// the page made in dirOut.
//   reactDoc, dirReactDoc   reactDocLoad() of the page scripts, and the checkout
//   dirPackageSearch        a folder where the packages are found by their names
//   backend                 { subsystemUrl, auth }
//   pageIdKey               the key of ../page-id.yaml the ids of this page are kept under
//   sharedUrl               the address a public link sends its holder to ('' the portal Shared of this page)
export async function webNotePageCreate({ reactDoc, dirReactDoc, dirOut, dirPackageSearch, backend, pageIdKey, title = 'Web Note', sharedUrl = '' }) {
	const { yaml } = reactDoc;
	const dirMeta = path.join(dirOut, '.doc-page');
	if (fs.existsSync(dirMeta)) throw new Error(`${dirOut} holds a doc page already: name another folder, or remove it first`);
	for (const [folder, name] of Object.entries(PACKAGE_BY_FOLDER)) {
		const file = path.join(dirPackageSearch, folder, 'doc-package.yaml');
		if (!fs.existsSync(file) || yaml.parse(fs.readFileSync(file, 'utf-8'))?.name !== name) throw new Error(`${dirPackageSearch}: no package ${name} in it (as the folder ${folder})`);
	}
	if (sharedUrl && !/^https?:\/\//.test(sharedUrl)) throw new Error(`the address of the portal Shared is an address of the web: ${sharedUrl}`);
	const idKept = pageIdRead(yaml, pageIdKey);
	const alias = path.basename(dirOut).replace(/[^a-z0-9-]/gi, '-').toLowerCase();

	fs.mkdirSync(dirMeta, { recursive: true });
	const entryWrite = (spaceId) => fs.writeFileSync(path.join(dirMeta, 'entry.yaml'), [
		'# The doc page Web Note (@obsidian-remote/cloud/package/doc/README.md): notes that live in the cloud,',
		'# gathered under topics. Made by script-page/web-note-page.mjs of the package web-note.',
		'docEntry:',
		`  title: ${title}`,
		`  homeDoc: ~${alias}/README.md`,
		'# web-note: the space and its portals; remote-service: the type of the service backend the page',
		'# names (service.yaml); aws-utils: the auth kind cognito, with the session of its provider',
		'packageList:',
		`  - name: ${PACKAGE_NAME}`,
		'  - name: remote-service',
		'  - name: aws-utils',
		'source:',
		'  - action: addFolder',
		`    alias: ${alias}`,
		'    path: ..',
		'    collect: recursive',
		'sidePanelById:',
		'  main:',
		'    tree:',
		`      - doc: ~${alias}/README.md`,
		`        text: ${title}`,
		`      - doc: ~${alias}/account.md`,
		'        text: Account',
		...(spaceId ? [
			'# the address of the site opens the portal Notes; a link to a document still opens the document.',
			'# SharedUrl: where the holder of a public link of a note is sent (a placement of this page showing',
			'# the portal Shared to anybody); empty: the portal Shared of this page',
			'config:',
			`  PortalDefault: frontend:${spaceId}/${PORTAL_NAME}`,
			'  packageConfig:',
			`    ${PACKAGE_NAME}:`,
			`      SharedUrl: ${JSON.stringify(sharedUrl)}`,
		] : []),
		'',
	].join('\n'));
	const serviceWrite = (providerRef) => fs.writeFileSync(path.join(dirMeta, 'service.yaml'), [
		'# The service backends of this doc page, and the service it relies on',
		'# (@react-doc/main/doc_page_impl_service_dashboard.md#service-backends-of-a-page).',
		'#',
		`# ${BACKEND_ID}: the backend service subsystem of this deployment, asked as the person signed in. it is the one`,
		'# address of a backend this page knows: web-note is asked there, by the name of its template,',
		'# and the subsystem carries the call to whoever provides it.',
		'backendList:',
		`  - id: ${BACKEND_ID}`,
		`    type: ${BACKEND_TYPE}`,
		'    label: Cloud',
		`    config: { url: ${JSON.stringify(backend.subsystemUrl)} }`,
		`    auth: { provider: ${JSON.stringify(providerRef)} }`,
		'requireList:',
		`  - template: ${TEMPLATE_NAME}`,
		`    backend: ${BACKEND_ID}`,
		'    isRequired: true',
		'    note: the vaults of the portal Notes (the one instance of the account signed in)',
		'',
	].join('\n'));
	entryWrite('');
	const api = pageApiOpen(reactDoc, dirOut, dirReactDoc, { packageSearchDirList: [dirPackageSearch] });
	let idAccount;
	let idSpace;
	try {
		// an object with the id recorded (the same object again), or a new one
		const objectCreate = async (typeId, name, description, metadata, id) => {
			const created = await api.request('object-frontend/create', { docPageAlias: api.docPageAlias, typeId, name, description, ...(id ? { id } : {}) });
			if (metadata) await api.request('object-frontend/meta/set', { id: created.id, metadata });
			return created.id;
		};
		idAccount = await objectCreate(TYPE_ACCOUNT, 'Account', 'signs people in with the Cognito user pool of this deployment', { auth: backend.auth }, idKept.accountObjectId);
		idSpace = await objectCreate(TYPE_SPACE, 'Space', 'the vaults of the account signed in, at the service this page relies on', null, idKept.spaceObjectId);
	} finally {
		api.close();
	}
	serviceWrite(`frontend:${idAccount}`);
	entryWrite(idSpace);
	if (idAccount !== idKept.accountObjectId || idSpace !== idKept.spaceObjectId) pageIdWrite(yaml, pageIdKey, { accountObjectId: idAccount, spaceObjectId: idSpace });

	fs.writeFileSync(path.join(dirOut, 'README.md'), [
		`# ${title}`,
		'',
		'Notes that live in the cloud. A note is gathered under a **topic** instead of lying in a folder: it lives in one topic, and any number of other topics may collect it too. Topics are related to each other, every change is kept as a version, and the whole history of a vault can be read. Open the portal **Notes** (the switcher at the top left).',
		'',
		block(idAccount, 'session'),
		'',
		'## The first note, in four steps',
		'',
		'1. **Make a vault.** A vault is a set of notes with its own topics. The first one is offered when you open Notes.',
		'2. **Make a topic.** A topic is what notes are gathered under. Every vault has the topic Default, where a note goes when you name no topic.',
		'3. **Write a note.** New note (Ctrl+N) makes one in the topic you are in. Switch to Editing, write, and Save (Ctrl+S): what you type is kept in this browser until you save.',
		'4. **Find it again.** Walk the topics as an explorer or as a graph, or open any note by a part of its name (Ctrl+Q).',
		'',
		'A note is shared by a **public link** (Share, on the note): whoever holds it reads the note, or edits it where the link says so, without an account, until it ends.',
		'',
	].join('\n'));
	fs.writeFileSync(path.join(dirOut, 'account.md'), [
		'# Account',
		'',
		'Who is signed in, the password, the authenticator app. The vaults are kept for the account signed in, and for nobody else.',
		'',
		block(idAccount, 'session'),
		'',
	].join('\n'));
	return { idAccount, idSpace, alias };
}
