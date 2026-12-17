# Agent guide: obsidian-remote

Two parts that do not depend on each other. Read the guide of the part you change:

| folder | what | guide |
| --- | --- | --- |
| `local/` | Obsidian vaults kept on a disk at home, read and edited in a browser: a local agent, a provider on AWS, a page | `local/AGENTS.md`, then `local/doc/obsidian-remote.md` |
| `cloud/` | web-note: MDX notes that live in the cloud, gathered under topics: a provider on AWS, a page | `cloud/AGENTS.md`, then `cloud/doc/web-note.md` |
| `legacy/` | the earlier implementation. Nothing uses it; leave it as it is | |

## What holds for both

- **AWS changes only through the scripts of a part's `backend_aws/`** (`ensure_architect.py`, `service_register.py`), never a one-off call; calls that only read are fine. Names of resources follow `@aws_oa/doc/aws_oa.md` (`{prefix}--{resource}`). Deploying waits for the user's go.
- Every answer of an api is `{ code, message, data }`; ids are made as `@ai-skills/app-dev/references/id-format.md` says; a time shown carries its zone.
- The UI is drawn with react-comp-misc's Material UI kit (`@react-comp-misc/mui/README.md#which-component`); what the kit lacks is added there, general.
- **The editor of notes is Yamd's live editor** (`@Yamd/code-mirror/doc/README.md`), a react-doc package named `yamd-code-mirror`. A page imports it through ONE file of its package (`comp-mdx/external/live-editor.js`), and finds it by its name, never by a path: where Yamd lies is said by launch-dev (`--yamd DIR`, `YAMD_DIR`) and by the git-ignored `product.0.yaml` of a product. What an editor of Markdown needs in general is added to Yamd; what only Obsidian, or only web-note, means is written in the package here, with Yamd's public api.
- `.venv`, at the root, is a python of this desk with `Whoosh-Reloaded pyyaml boto3 smbprotocol` (`python3 -m venv .venv && .venv/bin/pip install …`); the conda python of the deployment scripts has no whoosh.

## Run

```sh
launch-dev obsidian-remote-local     # local/: everything in memory, a real agent on a sample vault (45251)
launch-dev obsidian-remote           # local/: the page against it (45252)
launch-dev web-note-local            # cloud/: everything in memory (45256)
launch-dev web-note                  # cloud/: the page against it (45257)
```
