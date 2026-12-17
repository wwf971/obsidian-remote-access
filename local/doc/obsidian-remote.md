<!-- The root document of obsidian-remote: what it is, its concepts, its three parts and how they work together. Details of each part are in the documents it points to. -->

# obsidian-remote

Reading an Obsidian vault that lies on a disk at home, and editing its notes, from anywhere, in a browser. The vault is read and parsed by this project itself (no Obsidian runs anywhere): its folders, its notes, the links between them.

```text
 a browser, anywhere                 AWS                                      home
┌──────────────────────┐   ┌───────────────────────────────┐   ┌──────────────────────────────┐
│ the doc page         │   │ the backend service subsystem │   │ a local agent                │
│  portal Vault:  read │──►│  (of the deployment)          │   │  reads the vault: a mounted  │
│  portal Manage: the  │   │        │ carries each call    │   │  folder, or smb requests     │
│   agents, the vaults │   │        ▼                      │   │  parses notes, finds links   │
│  portal Shared: a    │   │ the provider (a function)     │   │  keeps a local cache and a   │
│   vault by a link    │   │   the table: vaults, files,   │◄──│  whoosh index                │
└──────────────────────┘   │    links, backlinks           │   │  keeps the table updated     │
                           │   the bucket: note texts,     │◄──│  uploads what a page asks    │
                           │    files on their way         │   │                              │
                           │   a queue per agent ──────────────►  listens to its queue       │
                           └───────────────────────────────┘   └──────────────────────────────┘
                                 the home opens every connection: nothing at home listens to AWS
```

## Concepts

- **A space** is everything one account has here: its agents and its vaults. It is the one instance the account holds of the service template `obsidian-remote`.
- **A local agent** is a program on a machine at home. It reaches files (a folder of its machine, or a share asked by smb requests), can mount a share on its machine, scans vaults and answers what only it can answer (search, the bytes of a file). It listens to **its own queue** for what AWS asks, and is managed from the portal Manage.
- **A vault** is a root folder holding notes (an Obsidian vault). It is **bound** to one agent, which reaches it by an **access** (`mount`: a path of the machine; `smb`: a place and a path in it).
- **A vault is managed in one of two ways**:

  | mode | where what the vault holds is kept | when the agent is lost |
  | --- | --- | --- |
  | `aws` (aws-managed) | the table on AWS is the truth of its files, links and settings; the agent keeps it updated | another agent is installed and the vault is bound to it: nothing of the vault is lost |
  | `agent` (agent-managed, reserved) | the agent holds it and is asked for everything | what it held is lost |

- **Search is always the agent's.** A table of DynamoDB finds a path by its beginning, never by a part in its middle. So in both modes the agent keeps a **whoosh index** on its machine, char by char: `a/b` finds `aa/bb`. It indexes every path, and (when turned on for the vault) the text of each note up to a limit of characters.
- **A public link** of a vault lets anyone holding it read that vault, for the time its owner said, without an account.
- **A vault is read only, or editable.** Read only (the default), nothing of it is changed from a page. Editable, a page writes its notes, makes notes and folders, and moves and renames its files; the agent does it on the disk.

## What happens

**A scan** (the agent, by itself or when asked):

```text
walk the vault            every folder and file: name, size, change time        (the excluded names skipped)
  -> compare with the local cache: what is new, changed, gone
  -> read each new or changed note: its links, its text
  -> find the target of every link (as Obsidian does: a path, or a name anywhere in the vault)
  -> aws-managed: write what changed to the table (files, links) and the bucket (note texts)
  -> update the whoosh index (paths; note texts when turned on)
  -> say how far it is, in the row of the vault's state, all along
```

**A page reads a note** (aws-managed): the provider answers from the table and the bucket alone: the file, its text, its links with their targets; its backlinks from the index of the table. The agent is not asked.

**A page searches**: the provider puts a task into the queue of the vault's agent and waits for its result (a row the agent writes); the agent answers from its whoosh index. While the agent is away, paths are found by their beginning from the table.

**A page shows a picture or opens a file that is no note**: the agent uploads its bytes to the bucket (a place of transfer, emptied after a day), and the page is given a signed address. The agent keeps what it read from the share in an **asset cache** on its own disk, for some days, so a file asked for again is not read from the share again while it did not change there. A note, or one picture, is read again from the share by force when the person asks (its ↻); a note read again so reads every picture and file it shows again too. AWS caches nothing of it yet: `obsidian-remote-TODO.md`.

**A page writes a note** (a vault its owner made editable): the provider puts the text in the bucket and asks the agent, which writes the file on the disk, parses it again, and updates the table, the bucket and its index before it answers. A note that was changed at home since the page read it is not written over: the page is told, and shown the note as it is now. A note or a folder is made the same way, and a file is moved or renamed with the links to it written anew (`obsidian-remote-data.md#writing-a-note`, `#moving-a-file`). Until a note is saved, what was typed is kept in the browser of whoever typed it, and found again after a reload (`@obsidian-remote/local/package/doc/README.md#editing-a-note`).

## The parts

| folder | what | document |
| --- | --- | --- |
| `protocol/` | what the provider and the agent agree on: the rows of the table and their keys, a task and its signature, the ops of an agent; the table, a queue and the bucket as one interface (on AWS, and in memory) | `obsidian-remote-data.md` |
| `backend_aws/` | the provider on AWS: a service script behind the frame of the backend service subsystem, its ensure, register, check and local scripts. Named and deployed as a sub-project of the deployment (`@aws_oa/doc/aws_oa.md`) | `obsidian-remote-backend.md` |
| `agent/` | the local agent: its code, its image, the scripts on its machine (install, clean), and the script that sends it there | `obsidian-remote-agent.md` |
| `package/` | the react-doc package `obsidian-remote`: the portals Vault, Manage and Shared, and the scripts making its pages | `package/doc/README.md` |
| `product.yaml` | the page placed as the product Obsidian Remote of the remote backend | |
| `doc/obsidian-remote-TODO.md` | what is designed but not built |
| `legacy/` | the earlier implementation (Flask, PostgreSQL, Elasticsearch, on top of file-access-smb). Nothing here uses it | `legacy/doc/file-access-smb-obsidian.md` |

## Who may what

- A page asks as the account signed in; everything is kept per space, so no account reaches another's.
- **A task is signed** (hmac) with a secret only the provider and that agent hold: an agent does only what the provider asked of it.
- **An agent holds no key of AWS.** It asks the provider (signed with its secret) for a credential that lasts an hour and reaches only its own queue, its own rows, the rows of the vaults bound to it and their objects.
- A password of a network place is given to the agent and stays there: no row holds it, nothing answers it.
- A public link gives reading one vault, nothing else; where its owner says so, also changing that vault while it is editable.

## Run it on one machine

`backend_aws/local_serve.py --seed` runs everything in memory: the backend service subsystem, the provider, and a real agent on a sample vault in a temporary folder. `launch-dev obsidian-remote-local` starts it, `launch-dev obsidian-remote` serves the package's page against it.
