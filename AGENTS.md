# Agent guide: obsidian-remote

This repository is obsidian-remote: Obsidian vaults kept on a disk at home, read from anywhere in a browser. It has three parts that change together, and the earlier implementation kept aside:

| folder | what | read |
| --- | --- | --- |
| `protocol/` | what the provider and the agent agree on (the rows of the table, tasks, ops), and the table, a queue and the bucket as one interface | `doc/obsidian-remote-data.md` |
| `backend_aws/` | the provider on AWS: a sub-project of the deployment whose repository is aws_oa, living outside it | `doc/obsidian-remote-backend.md` |
| `agent/` | the local agent that runs at home | `doc/obsidian-remote-agent.md` |
| `package/` | the react-doc package `obsidian-remote`: the portals Vault, Manage and Shared | `package/doc/README.md` |
| `product.yaml` | the page placed as the product Obsidian Remote | |
| `legacy/` | the earlier implementation (Flask, PostgreSQL, Elasticsearch). Nothing uses it; leave it as it is | |

Read `doc/obsidian-remote.md` first (the concepts and how the parts work together), then the document of the part you change.

## The rules

- **`protocol/` is the contract of three parts.** A row, a key, an op or an api that changes there changes in the provider, the agent and the api module of the package (`package/comp-mdx/…`) in the same change, and in `doc/obsidian-remote-data.md`.
- **AWS changes only through the scripts of `backend_aws/`** (`ensure_architect.py`, `service_register.py`, `space_manage.py`), never a one-off call; calls that only read are fine. Names of resources follow `@aws_oa/doc/aws_oa.md` (`{prefix}--{resource}`). Deploying waits for the user's go.
- **An agent is removed safely.** `agent/script-host/agent-clean.sh` unmounts every share below the agent's folder and checks that none is left before it deletes anything: a delete over a mounted share would delete the notes of the vault. Keep that order in every change, and keep mounts read-only by default.
- **A password of a network place stays at the agent**: no row, no log, no answer holds it.
- **Search is the agent's** (its whoosh index, char by char); the table answers a path by its beginning only. Do not move substring search to the table.
- The UI is drawn with react-comp-misc's Material UI kit (`@react-comp-misc/mui/README.md#which-component`); what the kit lacks is added there, general.
- Every answer is `{ code, message, data }`; ids are random 0-9 a-z; a time shown carries its zone.

## Run and test

```sh
launch-dev obsidian-remote-local     # everything in memory, a real agent on a sample vault (45251)
launch-dev obsidian-remote           # the package's page against it (45252)

.venv/bin/python agent/test.py                                   # the agent (needs whoosh: the .venv of this folder)
cd backend_aws && AWS_OA_DIR=/path/to/aws_oa ../.venv/bin/python test.py
cd package && npm test
```

`.venv` is a python of this desk with `Whoosh-Reloaded pyyaml boto3 smbprotocol` (`python3 -m venv .venv && .venv/bin/pip install …`); the conda python of the deployment scripts has no whoosh.
