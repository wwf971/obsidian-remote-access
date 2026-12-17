# Agent guide: web-note, the notes in the cloud (`cloud/`)

This folder is web-note: MDX notes that live in the cloud, gathered under topics instead of folders. Paths below are of this folder. "web-note" is a working name: keep it to the places it is written now (the name of the package, of the service template, the name prefix on AWS).

| folder | what | read |
| --- | --- | --- |
| `doc/` | the design | `doc/web-note.md` (the model: start here), `doc/web-note-data.md` (the table, the bucket, the events, the apis), `doc/web-note-component.md` (components and their registry), `doc/web-note-backend.md` (what is made on AWS, the scripts) |
| `backend_aws/` | the provider on AWS: a sub-project of the deployment whose repository is aws_oa, living outside it | `doc/web-note-backend.md` |
| `package/` | the react-doc package `web-note`: the portals Notes and Shared | `package/doc/README.md` |
| `product.yaml` | the page placed as a product of the remote backend | |

## The rules

- **`doc/web-note-data.md` is the contract of the provider and the page.** An api, a row or a key that changes there changes in `backend_aws/`, in the api module of the package and in that document, in the same change.
- **Every change of a vault goes through the one write procedure** (`doc/web-note-data.md#a-write`): the counter of the vault checked, the events and the rows in one transaction. Nothing writes a row of a vault beside it, or a change would have no event and the rules of the model would be checked against a state that moves.
- **An edge is never rewritten because a node got a new version.** An end follows HEAD or is pinned; what the three ends were at a moment is read from the order of events (`doc/web-note.md#versions-and-edges-do-not-multiply`).
- **CONTAIN, COLLECT and REFER are built in and never change.** REFER is written only from the text of a note when it is saved; CONTAIN only by making, moving, removing and restoring a node.
- **Search is the index service's**, asked by the name the config gives (`index.infra`); the table answers a name by its beginning only. Nothing of an index engine is written here.
- **A component of a registry is code that runs in the page**: the registry of the deployment is written by its operator alone (`backend_aws/registry_publish.py`), and the page compares each file with the hash of its manifest before it runs it.
- **AWS changes only through the scripts of `backend_aws/`**; deploying waits for the user's go. The rules of both parts: `../AGENTS.md`.

## Run and test

```sh
launch-dev web-note-local            # everything in memory: a seeded vault, the index on an engine in memory (45256)
launch-dev web-note                  # the package's page against it (45257)

cd backend_aws && AWS_OA_DIR=/path/to/aws_oa /opt/anaconda3/envs/wwf/bin/python3 test.py
cd package && npm test
```

The component packages of the local stack are those built in Yamd (`node code-mirror/mdx-comp-packages/script/package-build.mjs` in its folder); the stack starts without them when none is built.
