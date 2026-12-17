// The packages a page of obsidian-remote names by their NAMES and react-doc's package/ folder does
// not hold, as links in one folder a page is given as --package-dir (react-doc dev / build):
//
//   {package}/generated/package-link/
//     obsidian-remote   -> ../..                                     this package: the portals
//     remote-service    -> {react-doc}/backend_remote/service        the client of the backend service subsystem,
//                                                                    and the backend type a page names it by
//     yamd-code-mirror  -> {yamd}/code-mirror                        the editor of notes: the live editor of Yamd,
//                                                                    as it is there now (comp-mdx/external/live-editor.js)
//
// public-link and aws-utils lie in react-doc's package/ folder, where a page finds them by their names.
//
// generated/ is ignored by git; the links are made when they are needed (ensure: made, or left as
// they are). A product is built the same way, from links of its own
// (@aws_oa/_doc_page_deploy/product_make.py: package_link_ensure).
//
//   import { packageLinkEnsure } from './package-link.mjs'
//   node script-page/package-link.mjs [--react-doc DIR] [--yamd DIR]        makes them, prints the folder
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { DIR_PACKAGE, argMapRead, reactDocDirGet, yamdDirGet } from './page-script-util.mjs';

export { DIR_PACKAGE };
export const DIR_PACKAGE_LINK = path.join(DIR_PACKAGE, 'generated', 'package-link');

export function packageLinkEnsure(dirReactDoc, dirYamd) {
	const targetByName = {
		'obsidian-remote': DIR_PACKAGE,
		'remote-service': path.join(dirReactDoc, 'backend_remote', 'service'),
		'yamd-code-mirror': path.join(dirYamd, 'code-mirror'),
	};
	fs.mkdirSync(DIR_PACKAGE_LINK, { recursive: true });
	// a link of an earlier form of this folder
	for (const name of fs.readdirSync(DIR_PACKAGE_LINK)) if (!(name in targetByName)) fs.rmSync(path.join(DIR_PACKAGE_LINK, name), { recursive: true, force: true });
	for (const [name, dirTarget] of Object.entries(targetByName)) {
		if (!fs.existsSync(path.join(dirTarget, 'doc-package.yaml'))) throw new Error(`${dirTarget} is no package of react-doc (the package ${name})`);
		const link = path.join(DIR_PACKAGE_LINK, name);
		const target = path.relative(DIR_PACKAGE_LINK, dirTarget);
		let targetNow = '';
		try {
			targetNow = fs.readlinkSync(link);
		} catch {
			// no link of that name yet
		}
		if (targetNow === target) continue;
		fs.rmSync(link, { recursive: true, force: true });
		fs.symlinkSync(target, link);
	}
	return DIR_PACKAGE_LINK;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
	const argMap = argMapRead(process.argv.slice(2));
	process.stdout.write(`${packageLinkEnsure(reactDocDirGet(argMap), yamdDirGet(argMap))}\n`);
}
