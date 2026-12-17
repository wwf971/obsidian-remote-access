<!-- The backend of web-note on AWS: what is made there, how the provider is built and what it asks of other services, the scripts in the order of a deployment, the permissions the deploy user needs, the whole stack on one machine, the tests. Code: /backend_aws. The rows and the apis: web-note-data.md. Parent: web-note.md. -->

# The backend on AWS

The backend is a **provider** of the backend service subsystem of the deployment (`@aws_oa/_doc_page_service`): one Lambda function running a service script of react-doc. It has no address of its own. A page asks the subsystem, the subsystem checks who asks and hands the call to the function as the instance of that account.

```text
 a page (signed in)         the backend service subsystem          the provider (one function)
   POST /api/call    ───►   the account, its instance (a space)  ───►  note_service.py   the apis
                            the api, its parameters                     note_space.py     a space, links
 whoever holds a link       POST /public/api/call                       note_vault.py     a vault: writes, reads
   (no account)      ───►   an api that says it is public        ───►   │
                                                                        ├─ the table    every node, version, edge, event
 the schedule, once a day ──────────────────────────────────────────►   ├─ the bucket   note texts, assets, packages
 whoever runs the backend (registry_publish.py) ────────────────────►   └─ the index service, asked by name
                                                                             through the subsystem
```

It is a sub-project of the deployment that lives in this repository, not in aws_oa: it finds aws_oa by `AWS_OA_DIR`, or `aws_oa_dir` of the git-ignored `backend_aws/config.0.yaml` (`aws_oa_dir.py`), and is named, configured and deployed by aws_oa's rules (`@aws_oa/doc/aws_oa.md`).

## What is made

Every name is `{prefix}--{resource}`, the prefix in `config.yaml` (`name_prefix`; the deployment's own in `config.0.yaml`).

| resource | name | what for |
| --- | --- | --- |
| a table | `--data` | every row of every space (`web-note-data.md#the-table`). Three indexes `gsi1`, `gsi2`, `gsi3`, each answering an edge whole and the id of a head (projection INCLUDE) |
| a bucket | `--content` | the texts of notes, the bytes of assets, the files of component packages. Private; read and written through signed addresses. Nothing in it ends by itself: the provider removes what is removed for good |
| a function, its role | `--provider`, `--provider-role` | the provider |
| a schedule, its group, its role | `--sweep`, `--sweep`, `--scheduler-role` | invokes the function once a day for the daily job |
| a group of the user pool | `product-web-note` | who may hold a space (the audience of the template) |

Nothing costs while nobody asks: a table billed per request, a bucket, a function, one invocation a day.

## The provider

**One instance is one space**: everything one account has here (the template says `instance.mode: single`). The script (`backend/note_service.py`) holds no logic. Each api makes the `Space` of the instance, or the `Vault` it names, and asks it. The logic knows no platform: it works on the table and the bucket of `backend/note_cloud.py`, which are DynamoDB and S3 on AWS (`note_cloud_aws.py`) and plain dictionaries in memory.

| module (`backend/`) | what |
| --- | --- |
| `note_protocol.py` | the keys of the table, the kinds, the built-in relationships, the shapes answered, how a text names nodes |
| `note_rank.py` | ranks, with the same answers as the ranks of a page |
| `note_cloud.py`, `note_cloud_aws.py` | the table (transactions with conditions, ranges, indexes, pages) and the bucket: in memory, on AWS |
| `note_vault.py` | **start reading here**: how a change of a vault is written, and how a vault is read |
| `note_edit.py` | the changes a person makes: topics, notes, versions, relationships, edges, assets |
| `note_trash.py` | the trash, the work a request leaves unfinished, the daily job for one vault |
| `note_space.py` | the vaults of an account, public links, what a link may ask, the daily job, the registry as its operator writes it |
| `note_index.py` | following the names of topics and notes into the index service; search |
| `note_registry.py` | the component registry |
| `note_service.py`, `lambda_function.py` | the apis as the subsystem sees them; the function |

### A write

Every change of a vault goes through one procedure (`note_vault.py`: `Writer`, `VaultCore.write`): read the clock of the vault and the rows the change depends on, check the rules, then write the clock, the events, the rows and the pointers in **one transaction that only applies if the clock was not moved meanwhile**. A write that lost the race reads everything again and tries again (`limit.write_try_max` times, then `-2 busy`). The design, and why it makes the rules safe without a condition per rule: `web-note-data.md#a-write`.

A change too large for one transaction is cut into several writes (`note_trash.py`): the first one leaves a row saying work is left, the request goes on until it is done or 18 seconds have passed, and the daily job finishes what remains.

### What it asks of other services

- **The index service**, by the name the config says (`index.infra`, by default `text-index`; empty for none). The provider asks it through the subsystem, as the account of the call. `index.is_required: true` makes the subsystem give each account an index space of its own together with its space here; the account must then be allowed the index service (its audience is a role of the deployment), or its space is refused. With `false`, nothing is made, and search answers from the table until the account has an index space.
- Nothing else. A write never waits for the index and never fails because of it.

### The daily job

The schedule invokes the function with `{ kind: "web-note", op: "sweep" }` (`note_space.py`: `sweep_all`). For every vault of the deployment it:

1. finishes the work requests left (the rows `pending#…`);
2. forgets uploads that were announced and never confirmed for a day (`trash.upload_pending_hour`), with their bytes;
3. removes for good what has been in the trash longer than the retention of the vault (its setting `trash.retainDay`, 30 days unless set), with its versions, its objects, the edges pointing at it and, for a note, its public links;
4. finishes the removal of a vault that was cut short.

It stops after four minutes and goes on the next day. It runs as no account, so it does not reach the index service: what it removes left the index when it went to the trash, and the index of a vault whose removal it finished stays at the index service until it is removed there.

### Who may what

- A page asks as the account signed in; every row is kept under the space of that account, and a vault is opened only through the row of its space, so no account reaches another's.
- **A public link** opens one note: reading it, and editing it where the link gives `edit` (`web-note-data.md#what-a-link-may-ask`).
- **An account link** of react-doc (a link of a whole account for one app) may ask the reading apis when it gives `read` and the changing ones when it gives `edit`; never the apis of public links, nor `vaultRemove`.
- **The registry of the deployment** is written by whoever may invoke the function (`registry_publish.py`), never by an api of a page.

## Scripts, in the order of a deployment

Run from `cloud/backend_aws/` with the python of the deployment scripts and the repository of the deployment named:

```sh
export AWS_OA_DIR=/path/to/aws_oa          # or aws_oa_dir in config.0.yaml
PY=/opt/anaconda3/envs/wwf/bin/python3      # boto3, yaml; python 3.8 is enough

$PY ensure_architect.py                     # the group, the table, the bucket, the role, the function, the schedule
$PY service_register.py                     # the template registered at the subsystem (who may use it: the first time only)
$PY check_deploy.py                         # the function on aws, with a space of its own, removed again
$PY check_deploy.py flow                    # a throwaway account, the subsystem over https, the index, a link
$PY registry_publish.py --package-dir DIR   # built packages of components into the registry
```

| script | what |
| --- | --- |
| `ensure_architect.py` | everything above, ensured; `--delete all` (asks a confirmation with today's date) removes it; `--assume-prefix` for an old prefix |
| `service_register.py` | registered or registered again; `--show`, `--pause`, `--resume`, `--terminate` (every space let go, then the template removed), `--remove` |
| `check_deploy.py` | the deployed backend checked; everything it makes is removed (`--keep` leaves the space of the check). `orphan [--remove]`: the vaults the table lists that no space names |
| `registry_publish.py` | built packages published (`--package-dir`, several times for several), listed (`--list`), a version withdrawn (`--withdraw NAME VERSION`) (`web-note-component.md#publishing`) |
| `local_serve.py` | everything on one machine (below) |

What no script here makes: the sign-up policy of a product of web-note in the deployment's shared config (`@aws_oa/_doc_page_config`), which gives the role `product-web-note` and, with `index.is_required`, the role the index service asks. An account without the role is refused a space by the subsystem.

**What the deploy user needs**: tables (create, describe, update, query, delete), buckets (create, public access block, lifecycle, cors, tagging, list, objects, delete), IAM roles (create, get, put and delete an inline policy, delete, pass the provider role to Lambda and the scheduler role to the scheduler), Lambda (create, update code and configuration, get, permissions, invoke, delete), log groups (delete), the scheduler (schedule groups and schedules: get, create, update, delete, tag), groups of the user pool (create, get), `sts:GetCallerIdentity`. PowerUserAccess with the IAM actions on roles covers all of it; a denied action is listed at the end of the script with the statement to attach.

## On one machine

`local_serve.py --seed` (`launch-dev web-note-local`, port 45256) runs everything in memory: the subsystem with the template registered (audience `account`: nobody signs in), the provider on a table and a bucket in memory, and the index service on an engine in memory, so search by a part of a name works as deployed.

- `--seed` makes a space with one vault, **Sample vault**, that shows everything: topics in a tree, a timeline, notes whose texts name each other, a picture two notes show, side topics, a relationship a person made with JSON on its edges, a note bound to a version of its topic, a note with three versions, a note and two pictures in the trash (`note_seed.py`).
- `--package-dir DIR` (several times for several) publishes built packages of components into the registry; the seeded vault picks each of them. With none, the registry is empty and everything else works.
- The bucket is read and written over http as a signed address of S3 is: `GET` and `PUT /__object/content/{key}` (a `PUT` of another size or type than announced answers 403).
- `POST /__local/sweep` runs the daily job now.

Either python runs it (the conda python of the deployment scripts, or the `.venv` of the repository).

## Tests

```sh
cd cloud/backend_aws && AWS_OA_DIR=/path/to/aws_oa ../../.venv/bin/python test.py      # every item
```

| item | what |
| --- | --- |
| `protocol` | ranks compared with the answers of the page's rank module; the keys; how a text names nodes |
| `cloud` | the table and the bucket in memory; what the adapter of AWS sends; a whole vault worked through that adapter against a stand-in client that reads its requests |
| `script` | the script behind the frame of a provider: every api and what it refuses, the rules of the model, order by rank and by time, binds, edges, the tree and the graph, events and pointers, assets, everything removed |
| `history` | a recorded history read back as it was at every event |
| `race` | two writers on the clock of one vault: no number twice, none missing; a write that always loses gives up without writing |
| `trash` | the trash; a note with more assets, and a text naming more nodes, than one transaction holds; a topic dissolved; the daily job with the clock moved forward |
| `resume` | where a restored node goes; what a call out of time leaves unfinished and the daily job finishes; a removal of a vault cut short; limits, health, the template terminated |
| `link` | public links: reading, editing, another note, changed, ended, revoked, of another space |
| `registry` | packages published, refused, picked, `latest`, withdrawn |
| `subsystem` | the script registered at the subsystem in memory with the index service beside it: one space per account, another account, anybody, search by a part of a name, the index away and made again, `vaultRemove` as a job |

Nothing is made on AWS by the test; the deployed backend is checked by `check_deploy.py`.
