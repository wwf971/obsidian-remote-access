// Makes the object the package's own doc page shows its portals of (launch-dev web-note): one
// Space of the type web-note.space in .doc-page/object-frontend/, made by the asset api of
// react-doc as the page would make it. Run once; a page that has one already is left as it is.
//
//   cd {react-doc}/main/frontend
//   node --import tsx --import ./src/lib/node-test-register.js {this folder}/package-space.mjs [--react-doc DIR] [--yamd DIR]
import fs from 'node:fs';
import path from 'node:path';
import { DIR_PACKAGE, argMapRead, pageApiOpen, reactDocDirGet, reactDocLoad, yamdDirGet } from './page-script-util.mjs';
import { packageLinkEnsure } from './package-link.mjs';

const TYPE_SPACE = 'web-note.space';

async function main() {
	const argMap = argMapRead(process.argv.slice(2));
	const dirReactDoc = reactDocDirGet(argMap);
	const reactDoc = await reactDocLoad(dirReactDoc);
	const dirObject = path.join(DIR_PACKAGE, '.doc-page', 'object-frontend');
	const held = fs.existsSync(dirObject) ? fs.readdirSync(dirObject).find((name) => fs.existsSync(path.join(dirObject, name, 'object.yaml'))
		&& fs.readFileSync(path.join(dirObject, name, 'object.yaml'), 'utf-8').includes(TYPE_SPACE)) : undefined;
	if (held) {
		process.stdout.write(`the page has its space already: ${held}\n`);
		return;
	}
	const api = pageApiOpen(reactDoc, DIR_PACKAGE, dirReactDoc, { packageSearchDirList: [packageLinkEnsure(dirReactDoc, yamdDirGet(argMap))] });
	try {
		const created = await api.request('object-frontend/create', {
			docPageAlias: api.docPageAlias, typeId: TYPE_SPACE, name: 'Space of this machine',
			description: 'the vaults of the backend service subsystem of this machine (launch-dev web-note-local)',
		});
		process.stdout.write(`made the space frontend:${created.id} (portals frontend:${created.id}/note, /shared)\n`);
	} finally {
		api.close();
	}
}

main().catch((error) => {
	process.stderr.write(`${error.message}\n`);
	process.exitCode = 1;
});
