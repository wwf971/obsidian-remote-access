// Makes the doc page of obsidian-remote as it is SERVED WHILE IT RUNS on this machine against the
// deployed backend (site-dev.mjs: launch-dev aws-obsidian-remote): the same page the product is made
// of (obsidian-page.mjs), with the same objects (the ids of the product page in ../page-id.yaml, so
// the address of a portal is the product's), in generated/ of this package, which git ignores.
//
//   cd {react-doc}/main/frontend
//   node --import tsx --import ./src/lib/node-test-register.js {this folder}/page-create.mjs --aws-oa DIR [--out DIR] [--react-doc DIR] [--yamd DIR]
//
//   --out DIR   the folder of the page, inside generated/ and holding no doc page yet (default generated/site-page)
import path from 'node:path';
import { DIR_PACKAGE, argMapRead, awsOaDirGet, reactDocDirGet, reactDocLoad, yamdDirGet } from './page-script-util.mjs';
import { PORTAL_NAME, backendOfDeploymentRead, obsidianPageCreate } from './obsidian-page.mjs';
import { packageLinkEnsure } from './package-link.mjs';

const DIR_GENERATED = path.join(DIR_PACKAGE, 'generated');
const PAGE_ID_KEY = 'productPage';

async function main() {
	const argMap = argMapRead(process.argv.slice(2));
	const dirReactDoc = reactDocDirGet(argMap);
	const reactDoc = await reactDocLoad(dirReactDoc);
	const dirOut = path.resolve(typeof argMap.out === 'string' ? argMap.out : path.join(DIR_GENERATED, 'site-page'));
	if (!dirOut.startsWith(DIR_GENERATED + path.sep)) throw new Error(`${dirOut}: the page is made inside ${DIR_GENERATED} only, which git ignores`);
	const made = await obsidianPageCreate({
		reactDoc, dirReactDoc, dirOut, dirPackageSearch: packageLinkEnsure(dirReactDoc, yamdDirGet(argMap)),
		backend: backendOfDeploymentRead(reactDoc.yaml, awsOaDirGet(argMap)),
		pageIdKey: PAGE_ID_KEY,
	});
	process.stdout.write(`made ${dirOut}: the account frontend:${made.idAccount}, the space frontend:${made.idSpace} (portal frontend:${made.idSpace}/${PORTAL_NAME})\n`);
}

main().catch((error) => {
	process.stderr.write(`${error.message}\n`);
	process.exitCode = 1;
});
