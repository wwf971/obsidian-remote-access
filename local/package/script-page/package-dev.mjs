// Serves the package alone, as a doc page (launch-dev obsidian-remote): its documents, and its portals
// working the backend service subsystem of THIS machine (launch-dev obsidian-remote-local:
// local_serve.py --seed of ../../backend_aws, which the page names in .doc-page/service.yaml). The
// packages it names by their names are given as a folder of links (package-link.mjs): the client of
// the backend service subsystem, and the editor of notes (Yamd's package code-mirror, as it is now).
//
//   node script-page/package-dev.mjs [--port N] [--host] [--react-doc DIR] [--yamd DIR]
import { spawn } from 'node:child_process';
import path from 'node:path';
import { DIR_PACKAGE, argMapRead, reactDocDirGet, yamdDirGet } from './page-script-util.mjs';
import { packageLinkEnsure } from './package-link.mjs';

const PORT_DEFAULT = 45252;

const argMap = argMapRead(process.argv.slice(2));
const dirReactDoc = reactDocDirGet(argMap);
const dirLink = packageLinkEnsure(dirReactDoc, yamdDirGet(argMap));
const server = spawn(process.execPath, [
	path.join(dirReactDoc, 'main/frontend/cli/doc-cli.js'), 'dev', DIR_PACKAGE, '--port', String(argMap.port ?? PORT_DEFAULT),
	'--package-dir', dirLink, ...(argMap.host ? ['--host'] : []),
], { stdio: 'inherit' });
// Ctrl+C reaches the server too (one process group): this one waits for it to stop
for (const signal of ['SIGINT', 'SIGTERM', 'SIGHUP']) process.on(signal, () => server.kill(signal));
server.on('exit', (code, signal) => process.exit(code ?? (signal ? 0 : 1)));
