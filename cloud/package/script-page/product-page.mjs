// Makes the doc page the PRODUCT Web Note is made of (product_make.py of the deployment
// service, @aws_oa/_doc_page_deploy/product_make.py, runs this as ../../product.yaml says, pushes the
// page to a vault as a version, and makes a template, a product and the placement of the portal
// Shared of it). What the page is: web-note-page.mjs. It is made where it is pushed from, then
// removed: a folder OUTSIDE any git work tree (react-doc remote push sends what git would track),
// named by --out.
//
//   cd {react-doc}/main/frontend
//   node --import tsx --import ./src/lib/node-test-register.js {this folder}/product-page.mjs --out DIR --package-dir DIR --aws-oa DIR [--shared-url URL] [--react-doc DIR]
//
//   --out DIR           the folder of the page: empty or not there yet
//   --package-dir DIR   a folder where the packages web-note, remote-service and yamd-code-mirror are found by
//                       their names (links to them), as the builder finds them
//   --aws-oa DIR        the repository of the backends whose addresses the page names
//   --shared-url URL    the address of the placement showing the portal Shared to anybody (the
//                       placement "Shared note" of product.yaml): a public link is it with ?link={key}.
//                       absent: the portal Shared of this page itself, which stands behind the way in of
//                       the product, so a holder without an account is turned away (the first make:
//                       the placement is made after the page; upgrade then names it)
import path from 'node:path';
import { argMapRead, awsOaDirGet, reactDocDirGet, reactDocLoad } from './page-script-util.mjs';
import { PORTAL_NAME, backendOfDeploymentRead, webNotePageCreate } from './web-note-page.mjs';

// the ids of the objects of the page, in ../page-id.yaml
const PAGE_ID_KEY = 'productPage';

async function main() {
	const argMap = argMapRead(process.argv.slice(2));
	if (typeof argMap.out !== 'string' || typeof argMap['package-dir'] !== 'string') throw new Error('give --out DIR (the folder of the page) and --package-dir DIR (where the packages are found by their names)');
	const dirReactDoc = reactDocDirGet(argMap);
	const reactDoc = await reactDocLoad(dirReactDoc);
	const made = await webNotePageCreate({
		reactDoc, dirReactDoc, dirOut: path.resolve(argMap.out), dirPackageSearch: path.resolve(argMap['package-dir']),
		backend: backendOfDeploymentRead(reactDoc.yaml, awsOaDirGet(argMap)),
		pageIdKey: PAGE_ID_KEY, sharedUrl: typeof argMap['shared-url'] === 'string' ? argMap['shared-url'].trim() : '',
	});
	process.stdout.write(`made ${argMap.out}: the account frontend:${made.idAccount}, the space frontend:${made.idSpace} (portal frontend:${made.idSpace}/${PORTAL_NAME})\n`);
}

main().catch((error) => {
	process.stderr.write(`${error.message}\n`);
	process.exitCode = 1;
});
