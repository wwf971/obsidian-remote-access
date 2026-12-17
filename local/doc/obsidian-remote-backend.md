<!-- The backend of obsidian-remote on AWS: what it is made of, what the provider answers itself and what it asks an agent, how an agent is given a credential, public links, the scripts in the order of a deployment, the permissions the deploy user needs, the tests. Code: /backend_aws. The rows and the apis: obsidian-remote-data.md. Parent: obsidian-remote.md. -->

# The backend on AWS

The backend is a **provider** of the backend service subsystem of the deployment (`@aws_oa/_doc_page_service`): one Lambda function running a service script of react-doc. It has no address of its own. A page asks the subsystem, the subsystem checks who asks and hands the call to the function as the instance of that account.

```text
 a page (signed in)        the backend service subsystem          the provider (one function)
   POST /api/call   ───►   the account, its instance (a space)  ───►  remote_service.py   the apis
                           the api, its parameters                      remote_space.py     the logic
 an agent, a link          POST /public/api/call                         │
   (no account)     ───►   an api that says it is public        ───►    ├─ the table    (rows, two indexes)
                                                                         ├─ the bucket   (note texts, files on their way)
                                                                         ├─ a queue per agent   ──►  the agent at home
                                                                         └─ sts: a credential for an agent
```

It is a sub-project of the deployment that lives in this repository, not in aws_oa: it finds aws_oa by `AWS_OA_DIR`, or `aws_oa_dir` of the git-ignored `backend_aws/config.0.yaml` (`aws_oa_dir.py`), and is named, configured and deployed by aws_oa's rules (`@aws_oa/doc/aws_oa.md`).

## What is made

Every name is `{prefix}--{resource}`, the prefix in `config.yaml` (`name_prefix`, the deployment's in `config.0.yaml`: `wwf971-2026-obsidian-remote`).

| resource | name | what for |
| --- | --- | --- |
| a table | `--data` | every row of every space: agents, vaults, files, links, results of tasks (`obsidian-remote-data.md`). Two indexes `gsi1`, `gsi2` (projection INCLUDE); rows with `expireAt` end by themselves |
| a bucket | `--content` | `note/{vault}/{file}`: the text of a note, kept; `stage/{vault}/…`: what is on its way, removed after a day: the bytes of a file a page asked for, and the text of a note being written (`stage/{vault}/write/…`). Private; read only by signed addresses |
| a function, its role | `--provider`, `--provider-role` | the provider |
| a role | `--agent-role` | what an agent is given a credential of (below). Trusted to the provider role alone |
| a queue per agent | `--agent-{agentId}` | the tasks of one agent. Made by the provider when the agent is made, removed with it |
| a group of the user pool | `product-obsidian-remote` | who may hold a space (the audience of the template) |

Nothing costs while nobody asks: a table billed per request, a bucket, a function, queues.

## The provider

**One instance is one space**: everything one account has here (the template says `instance.mode: single`). The script (`backend/remote_service.py`) holds no logic: each api makes the `Space` of the instance (`backend/remote_space.py`, START READING HERE) and asks it. `Space` knows no platform: it works on the table and the bucket of `protocol/remote_cloud.py` and on a platform adapter for the queues and the credentials (`backend/remote_platform_aws.py` on AWS, `remote_store_local.py` in memory).

**What it answers itself**, from the table and the bucket (an aws-managed vault):

| api | read |
| --- | --- |
| `dirList` | `gsi2`: what a folder holds, folders first, a page at a time |
| `fileGet` | the row; by a path: `gsi1` (the key of the path), then the row |
| `noteGet` | the row; its text from the bucket (a long one: a signed address instead); its links in their order, their targets in one batch |
| `backlinkList` | `gsi1` (the backlinks of the file), then the notes they are written in, in one batch |
| `spaceGet`, `vaultGet` | the rows of the space, each with the state its agent wrote |

**What it asks the agent of the vault**: a search (its whoosh index), the bytes of every file a page asks for that is no kept note text (`fileUrlGet`: the agent answers from its asset cache or reads the share; `isRefreshed` makes it read the share), a file read again by force (`fileRefresh`), and management (`agentCall`). What the bucket still holds of a file is not answered again: the AWS side cache is a switch of the config, `cache.is_aws_on`, off (`obsidian-remote-TODO.md#an-aws-side-cache`). A public link asks neither `isRefreshed` nor `fileRefresh`. A search by path may be narrowed to folders (`kind: dir`, what a page chooses a folder with) or to files (`kind: file`). While the agent is away, a search by path is answered from the table, by the beginning of the path only (`source: table`, the kind filtered there); a search inside notes is refused.

**Writes that concern an agent** (a vault made, bound to another agent, its setting changed, a scan asked) are written first, then the agent is told and waited for a few seconds. An agent that is away or slow does not stop the call: the answer says `isAgentTold: false`, and the agent settles at its next connect. A change of the hotkeys alone is not the agent's concern and is not told.

## Read only, or editable

A vault is read only until its owner makes it editable (`vaultSet` with `setting.isEditable`; its agent is told, as of any setting of its own). The provider is the gate: every api that changes a vault (`fileMove`, `noteWrite`, `noteCreate`, `folderCreate`) asks `vault_editable_get` first, and a read-only vault answers `-8 vaultReadOnly` before any agent is asked. A vault answers `isEditable` beside its setting: what holds for whoever reads it (the owner: the setting; a link: the setting and the link's `edit`, below). Whether the agent can write where the vault lies (a share mounted read only) is the agent's to say (`-8 accessReadOnly`).

## Moving a file

`fileMove` checks what it can without the disk, then asks the agent of the vault (`OP_FILE_MOVE`), which does the work and keeps the truth of it:

```text
fileMove { vaultId, fileId, pathNew, isLinkUpdated, isDryRun }
  -> the vault editable                                        -8 vaultReadOnly
  -> the file in the table, no folder                          -3, -1
  -> pathNew normalized (NFC, no / at either end), checked
     by remote_protocol.path_new_why: its names, its suffix     -1
  -> gsi1: another file at that path (any case)                -8 targetExists
  -> the agent asked (a moveId made here for a real move)      -4 agentAway, what it refuses
  -> a dry run: { plan };  a move: { moveId, plan }, answered as soon as the agent took it up
moveGet { vaultId, moveId } -> the row v#{vault} / move#{moveId}, as the agent last wrote it
```

The provider never writes the row of a move: the agent writes it at each step, and it ends a day later by itself (`expireAt`). What the plan holds and what each state of a link means: `obsidian-remote-data.md#moving-a-file`.

## Writing a note

`noteWrite`, `noteCreate` and `folderCreate` are done by the agent of the vault and answered when they are done (`OP_NOTE_WRITE`, `OP_NOTE_CREATE`, `OP_FOLDER_CREATE`). The provider checks what it can without the disk, hands the text over, and waits (`wait.agent_sec`).

```text
noteWrite { vaultId, fileId, text, hashBase, isForced }
  -> the vault editable                                        -8 vaultReadOnly
  -> the file in the table, a note                             -3, -1
  -> the text no longer than note.write_size_max (2 MB)        -10 noteWriteSizeMax
  -> the agent online, of a version that writes notes          -4 agentAway, -4 agentOutdated
  -> write_ask: the text put in the bucket, gzip               stage/{vaultId}/write/{writeId}
       the agent asked { fileId, textKey, textHash, hashBase, isForced }
       the text removed from the bucket, however the call ended
  -> what the agent refused is the refusal of the call         -2 noteChanged (data.file), -4 scanRunning, …
  -> { file (as the agent read it back), linkList (the table, read consistently), isChanged }
noteCreate { vaultId, path, text }    the path given ".md" (remote_protocol.note_path_get) and checked
                                      (path_why); gsi1: something at that path, in any case: -8 targetExists;
                                      then the agent, the text handed the same way
folderCreate { vaultId, path }        the same checks; no text
```

- **The text goes through the bucket** because a task goes through a queue, which takes 256 KB. Nothing new is needed for it on AWS: the object lies below `stage/`, which the role of the provider writes, the credential of an agent reads for its own vaults, and the bucket empties after a day.
- **A write given up is never done later.** A page that was told `-4 agentTimeout` must be able to trust that nothing will be written behind its back. The provider removes the text when it stops waiting, so the agent, should it take the task up later, finds nothing to write. The agent also drops a write that waited more than two minutes in its queue.
- **The agent decides whether the note changed** (`hashBase`), because only it reads the disk. The hash in the table is the hash of the last scan; a note edited at home since then has another one on the disk, and the write is refused with the note as it is now, which the agent has taken up before it answers.
- **`file` of the answer is the agent's**, not the table's: when the note was written and the table could not be reached, the hash the page keeps for its next write is still the right one, and the answer carries a `message`.

**Removing a vault, or a whole space, is resumable.** A vault holds tens of thousands of rows, more than a request has time to remove (a hook of the subsystem waits 25 s; the job `vaultRemove` runs in the function, up to its 300 s):

```text
vault_purge(vault)
  -> its row marked isRemoving and bound to no agent        a page no longer sees it; its agent is told to
                                                            let it go, and its next credential cannot reach it
  -> its rows, a page at a time, many batches side by side
       out of time between two pages?  -4 removeUnfinished: asked again, it goes on from what is left
  -> its objects (note/, stage/), its public links
  -> its row, LAST                                           so a removal cut short always finds it again
```

Deleting a space (its instance at the subsystem) runs the same for each vault, then removes its agents with their queues. What is left of a vault or an agent that no space names any more is listed by `check_deploy.py orphan`, and removed with `--remove`.

## Asking an agent

```text
agent_ask(agent, op, params, wait)
  -> its state row older than 150 s?          -4 agentAway, at once
  -> a task signed with its secret            remote_protocol.task_build
  -> into its queue
  -> its result row a#{agent} / task#{task}   read every 150 ms
  -> found: what the agent answered           { code, message, data }
     not within wait: -4 agentTimeout
```

The waits (`config.yaml: wait`) stay under what the subsystem waits for a provider: 20 s for management, 12 s for a search or for telling, 22 s for bytes to be uploaded.

## The credential of an agent

An agent holds no key of AWS. It holds its id and its secret (in its join token), and asks the public api `agentConnect`, signed with the secret. The provider answers where its queue, the table and the bucket are, the vaults bound to it, and **a credential for an hour**:

```text
the provider role ──sts:AssumeRole──► the agent role, with a SESSION POLICY naming only:
                                        its queue                       receive, delete, visibility
                                        the table, leading keys a#{agent} and v#{each vault bound to it}
                                        the bucket, */{each vault}/*     (note/ and stage/)
```

- The agent role says **which actions** any agent may do on any agent's things; the session policy says **which resources** this agent's are. A session may do only what both allow. No IAM user is made for an agent.
- The rows of a space (`s#…`: the secrets of agents, the links) are reachable by no agent.
- When the vaults bound to an agent change, the provider tells it `credentialRefresh`, and the agent connects again.
- A session policy holds at most 2048 characters, so one agent is bound at most `limit.agent_vault_count_max` vaults (12).
- A role assumed by a role lasts an hour at most: the agent asks again before it ends.

## Public links of a vault

The links are those of every service of the deployment (`@aws_oa/aws_utils/public_link_util.py`): rows of the space, a validity and a revocation that hold at the next request. A link gives `read` always, and `edit` where its owner says so (`permissionList` of `linkCreate`, `linkSet`; `read` is added to whatever is asked). Whoever holds a link asks `linkCall { token, api, params }` at the public door, and the vault of the link is forced into the parameters:

| a link asks | answered |
| --- | --- |
| the reading apis | always (`vaultGet` without where the vault lies and which agent reaches it, with `isEditable` as it holds for the link); never `isRefreshed`, never `fileRefresh` |
| `fileMove`, `moveGet`, `noteWrite`, `noteCreate`, `folderCreate` | when the link gives `edit` (else `-8 linkReadOnly`) and the vault is editable (else `-8 vaultReadOnly`) |
| anything else | `-8 linkApiNotAllowed` |

So a vault made editable is still read only to every link of reading alone, and a link that gives `edit` changes nothing while its vault is read only.

## Scripts, in the order of a deployment

Run from `backend_aws/` with the python of the deployment scripts and the repository of the deployment named:

```sh
export AWS_OA_DIR=/path/to/aws_oa          # or aws_oa_dir in config.0.yaml
PY=/opt/anaconda3/envs/wwf/bin/python3      # boto3, yaml; python 3.8 is enough

$PY ensure_architect.py                     # the group, the table, the bucket, the two roles, the function
$PY service_register.py                     # the template registered at the subsystem (who may use it: the first time only)
$PY check_deploy.py                         # the function on aws, with a stand-in agent on a real credential
$PY check_deploy.py flow                    # a throwaway account, the subsystem over https, the public door
$PY space_manage.py agent-create raspi5     # an agent of the space: prints its join token
```

| script | what |
| --- | --- |
| `ensure_architect.py` | everything above, ensured; `--delete all` (asks a confirmation with today's date) removes it with every queue of an agent; `--assume-prefix` for an old prefix |
| `service_register.py` | registered or registered again; `--show`, `--pause`, `--resume`, `--terminate` (every space let go, then the template removed), `--remove` |
| `check_deploy.py` | the deployed backend checked; everything it makes is removed (`--keep` leaves the space of the check). `orphan [--remove]`: what the table and the bucket hold of a vault or an agent no space names |
| `space_manage.py` | the space of one account worked from this machine, through the maintenance door of the subsystem: agents, `agent-call` (a password typed at a prompt, `--password-ask`), vaults, scans (`--watch`), `space-remove` (asks a confirmation with today's date). The account: `--user-id`, else `space.userId` of `../product.0.yaml`, else its operator. An agent of a space that was removed keeps its places and mounts: it is joined to another space with a new token (`agent/agent_send.py NAME join -`) |
| `local_serve.py` | everything on one machine (below) |

What no script here makes: the sign-up policy `obsidian-remote` of the deployment's shared config (`@aws_oa/_doc_page_config`), and the role of the product given to an account that did not register through the product (an account admin, or the policy taken by `POST /me/policy/take`). An account without the role is refused a space by the subsystem.

**What the deploy user needs**: tables (create, describe, update, time to live, query, delete), buckets (create, public access block, lifecycle, cors, tagging, list, objects, delete), IAM roles (create, get, update trust, put / delete an inline policy, delete, pass the provider role to Lambda), Lambda (create, update code and configuration, get, permissions, invoke, delete), log groups (delete), SQS (get the url of a queue, list, delete), groups of the user pool (create, get), `sts:GetCallerIdentity`. PowerUserAccess with the IAM actions on roles covers all of it; a denied action is listed at the end of the script with the statement to attach.

## On one machine

`local_serve.py --seed` (`launch-dev obsidian-remote-local`, port 45251): the subsystem in memory with the template registered (audience `account`: nobody signs in), the provider on a table, a bucket and queues in memory, and **a real agent in the same process** on a sample vault written into a temporary folder (`sample_vault.py`), bound, scanned and **editable** (its files may be moved there: the folder is a copy, gone when the stack stops). An agent made in the portal Manage is started there too. The bucket is read at `GET /__local/object/{key}`. Run it with the python of the project's `.venv` (it has whoosh); with another python a stand-in agent (`remote_store_local.AgentStub`) answers from the sample vault kept in memory, and says so.

## Tests

```sh
cd local/backend_aws && AWS_OA_DIR=/path/to/aws_oa ../../.venv/bin/python test.py      # script, policy, subsystem, agent
```

| item | what |
| --- | --- |
| `script` | the script behind the frame of a provider, with a stand-in agent: every api, refusals (another vault, an agent away, an op a page may not ask, a link revoked or ended), a password kept in no row, an agent connecting with a wrong signature or an old time, folders found by a part of their path, a vault read only then editable, a file moved (a dry run, its links written anew, its backlinks kept by its id), a note written (its text handed through the bucket and removed after, a note changed since it was read, forced, an agent of an older version, an agent that does not answer), a note and a folder made, links that give edit or reading alone, a vault bound to another agent, everything removed |
| `policy` | the session policy of a credential, and what a provider on AWS hands sts and sqs |
| `subsystem` | the script registered at the subsystem in memory: one space per account, another account reaches nothing, calls as a page and as anybody, `vaultRemove` as a job |
| `agent` | a real agent of this process on the sample vault: bound, scanned, read, searched char by char, a picture fetched, a second scan, a note renamed (the notes naming it written anew on the disk, its backlinks found by its id), a note written on the disk and found by its new text, a note changed at home refused, a note and a folder made, the vault removed. Skipped, saying why, with a python without whoosh |

Nothing is made on AWS by the test; the deployed backend is checked by `check_deploy.py`.
