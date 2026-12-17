# obsidian-remote: the vaults at home

Obsidian vaults kept on a disk at home, read and edited from anywhere in a browser. No Obsidian runs anywhere: a small agent at home reads the vault (a mounted folder, or a share asked by smb requests), parses its notes and their links, and keeps an index of it on AWS; a page that looks like Obsidian reads it there, and writes its notes through the agent where the vault is editable.

- **Read a vault**: its folders, its notes rendered, the links of a note and its backlinks, a click on a link opens its target.
- **Change a vault** its owner made editable: a note edited in the page (what is typed is kept in the browser until it is saved; `[[` typed lists the notes of the vault to link to), a note or a folder made, a file moved or renamed with the links to it. A vault is read only until then.
- **Find a note** by any part of its path (`a/b` finds `aa/bb`), or by a text inside notes: the agent keeps a whoosh index, char by char.
- **Manage from the page**: agents, the network places they know, shares mounted on their machine, vaults and their scans.
- **Share a vault** by a public link that ends by itself.
- **Keys**: every command has a key that can be changed; Ctrl+Q opens the Quick Switcher.

## Layout

| | |
| --- | --- |
| `doc/` | the design: start with `doc/obsidian-remote.md` |
| `protocol/` | what the provider and the agent agree on |
| `backend_aws/` | the provider on AWS (a provider of the backend service subsystem of the deployment, aws_oa) |
| `agent/` | the local agent |
| `package/` | the react-doc package: the portals Vault, Manage and Shared |
| `product.yaml` | the product Obsidian Remote of the remote backend |

## What it is built on

- **react-doc**, a doc page framework: the page is a package of it.
- **The remote backend of react-doc on AWS** (the repository aws_oa): its backend service subsystem carries every call of the page to the provider. The scripts of `backend_aws/` find that repository by `AWS_OA_DIR`, or `aws_oa_dir` of a git-ignored `backend_aws/config.0.yaml`.
- **The live editor of Yamd** (its folder `code-mirror/`, a react-doc package): a note is read and written in it. The page finds it by its name; where Yamd lies is said by `--yamd DIR` / `YAMD_DIR` (launch-dev hands it) and, for the product, by `state.yamdDir` of the git-ignored `product.0.yaml`. A page built again has the latest editor (`package/doc/README.md#the-editor`).

None of them is part of this repository. How to run it on one machine, test and deploy it: `AGENTS.md`, then the document of each part.
