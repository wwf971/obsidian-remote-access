# obsidian-remote

Notes read and written from anywhere in a browser. Two parts that do not depend on each other, and an earlier implementation kept aside:

| folder | what | start with |
| --- | --- | --- |
| `local/` | **Obsidian vaults kept on a disk at home.** A small agent at home reads a vault and keeps an index of it on AWS; a page that looks like Obsidian reads and edits it there | `local/README.md`, `local/doc/obsidian-remote.md` |
| `cloud/` | **web-note: notes that live in the cloud.** MDX notes gathered under topics instead of folders, with versions, relationships and an ordered history of every change | `cloud/doc/web-note.md` |
| `legacy/` | the earlier implementation (Flask, PostgreSQL, Elasticsearch). Nothing uses it | `legacy/doc/file-access-smb-obsidian.md` |

Both parts are built the same way:

- **A page**: a package of react-doc, a doc page framework, shown through its portals.
- **A backend**: a provider of the backend service subsystem of react-doc's remote backend on AWS (the repository aws_oa). It lives here, and finds that repository by `AWS_OA_DIR`, or `aws_oa_dir` of a git-ignored `config.0.yaml` beside its scripts.
- **The editor of notes**: the live editor of Yamd (`@Yamd/code-mirror`), taken as it is when a page is built, so a page built again has its latest version.

Neither react-doc, aws_oa nor Yamd is part of this repository. How to run, test and deploy: `AGENTS.md`.
