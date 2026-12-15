# obsidian-remote

Obsidian vaults kept on a disk at home, read from anywhere in a browser. No Obsidian runs anywhere: a small agent at home reads the vault (a mounted folder, or a share asked by smb requests), parses its notes and their links, and keeps an index of it on AWS; a page that looks like Obsidian reads it there.

- **Read a vault**: its folders, its notes rendered, the links of a note and its backlinks, a click on a link opens its target.
- **Find a note** by any part of its path (`a/b` finds `aa/bb`), or by a text inside notes: the agent keeps a whoosh index, char by char.
- **Manage from the page**: agents, the network places they know, shares mounted on their machine, vaults and their scans.
- **Share a vault** by a public link that ends by itself.
- **Keys**: every command has a key that can be changed; Ctrl+Q opens the Quick Switcher.

Reading only, for the time being.

## Layout

| | |
| --- | --- |
| `doc/` | the design: start with `doc/obsidian-remote.md` |
| `protocol/` | what the provider and the agent agree on |
| `backend_aws/` | the provider on AWS (a provider of the backend service subsystem of the deployment, aws_oa) |
| `agent/` | the local agent |
| `package/` | the react-doc package: the portals Vault, Manage and Shared |
| `product.yaml` | the product Obsidian Remote of the remote backend |
| `legacy/` | the earlier implementation, kept aside |

## What it is built on

- **react-doc**, a doc page framework: the page is a package of it.
- **The remote backend of react-doc on AWS** (the repository aws_oa): its backend service subsystem carries every call of the page to the provider. The scripts of `backend_aws/` find that repository by `AWS_OA_DIR`, or `aws_oa_dir` of a git-ignored `backend_aws/config.0.yaml`.

Neither is part of this repository. How to run it on one machine, test and deploy it: `AGENTS.md`, then the document of each part.
