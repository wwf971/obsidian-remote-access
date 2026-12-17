<!-- The local agent of obsidian-remote: what it is, where it keeps things on its machine, how it reaches files, what it does when asked, a scan, its index, its asset cache, moving a file, writing a note, the shares it mounts, how it reaches AWS, how it is sent, installed and removed, how fast it is, its tests. Code: /agent. Parent: obsidian-remote.md. The rows it writes: obsidian-remote-data.md. -->

# The local agent

One program at home. It reads vaults (a folder of its machine, or a share of the network), keeps what they hold updated on AWS and in an index of its own, and does what the provider asks of it. Nothing at home listens to AWS: the agent opens every connection.

```text
                         the provider (AWS)
     its queue ──────────────┐         ▲ the table: results of tasks, its state,
     (signed tasks)          │         │ the files and links of its vaults
                             ▼         │ the bucket: note texts, files on their way
┌──────────────────────────────────────┴─────────────────────────────────┐
│ the agent                                                              │
│   task loop     takes a task, checks its signature, does the op,       │
│                 writes its result                                      │
│   beat          connects (again before its credential ends), settles   │
│                 its vaults, mounts again what fell off, starts scans   │
│                 that are due, says how it is                           │
│   scan          one at a time per vault: walk, parse, push, index      │
│   local api     the same ops, on the loopback address of its machine   │
│                                                                        │
│   data/state/   the cache (sqlite) and the whoosh index of each vault  │
│   data/cache/   the asset cache: bytes of files a page asked for       │
└────────────────────────────┬───────────────────────────────────────────┘
                             ▼
        a vault: a folder of the machine, a share it mounted, or a share
        asked by smb requests
```

**Every op is named in one place** (`Agent.OP_TABLE` of `agent_loop.py`) and is done the same way whether a task of the provider or the local api asks it.

## On its machine

Everything of the agent lies in one folder, never under a user folder, so it is removed whole by deleting that folder (after its shares are unmounted: [Removing an agent](#removing-an-agent)).

```text
~/project/.cache/obsidian-remote-agent/
  agent/ protocol/            the program (sent by agent_send.py; replaced at every install)
  Dockerfile requirements.txt
  agent-host.sh agent-clean.sh
  agent.env                   how it runs here: RUN_MODE, NAME, PORT, MOUNT_ALLOWED
  data/                       what it keeps (never sent, never replaced)
    agent.yaml                who it is, its places, its mounts, its vaults
    api.token                 the token of its local api
    state/                    cache.sqlite, index/{vaultId}/, mount/ (credential files of mounts)
    cache/asset/              the asset cache: index.sqlite, {vaultId}/{fileId} (the bytes)
    log/
  mnt/{name}/                 the shares it mounted
  venv/                       run mode process only
```

**Only `data/agent.yaml` matters to keep.** Everything in `state/` is made again by a scan, and `cache/` by use. For an aws-managed vault even the cache is not needed: a new agent takes the ids of the files back from the table.

`agent.yaml` holds:

| key | what |
| --- | --- |
| `agent` | the parts of its join token: `apiUrl`, `serviceId`, `agentId`, `secret` |
| `label`, `zone`, `heartbeatSec`, `scanIntervalMin` | its settings |
| `cache` | the setting of its asset cache: `ttlHour`, `sizeMaxMb`, `itemSizeMaxMb`, `cleanIntervalMin` ([The asset cache](#the-asset-cache)) |
| `locationList` | the network places it knows: `{ name, host, share, user, password }`. The password is written here and nowhere else: no answer, no row, no log carries it |
| `mountList` | the shares it keeps mounted: `{ name, location, isReadOnly }` |
| `vaultList` | the vaults bound to it, as the provider said them |

It is written whole at every change, readable by its owner alone.

**Who it is comes from its join token.** The page makes an agent and shows its join token once; it is handed to the agent (`agent_send.py NAME join -`, or `agent_main.py join -` on the machine) through the standard input, so it stands in no process list.

## Reaching files

One small interface (`agent_access.py`: `list`, `stat`, `read`; and, to change a vault, `writable_why`, `mkdir`, `rename`, `write`), three ways of naming a folder:

| access | means | when |
| --- | --- | --- |
| `{ kind: mount, mountName, path }` | a path inside a share the agent mounted itself | the fast way to a share: a walk of the real vault (29,000 files) takes about 5 s |
| `{ kind: mount, path }` | an absolute path of the machine (in a container, read through `/host`) | a local disk, a share mounted by somebody else |
| `{ kind: smb, location, path }` | a path inside the share of a network place, asked by smb requests | nothing can be mounted: a container without the capability, a machine without root |

`dirList` lists one folder of any access (folders first, names starting with a dot hidden) and says whether it holds `.obsidian`: this is how the portal Manage lets a person walk to the root of a vault.

**Writing** is asked only by what changes a vault ([Moving a file](#moving-a-file), [Writing a note](#writing-a-note)), and only in a vault that is editable. `writable_why` says first whether the agent may write there at all: a share the agent mounted read only says so and where to change it ("the share nas-data is mounted read only: mount it read and write in Manage"); a path of the machine seen from a container is read only (the machine is bound at `/host` read only); a disk mounted read only, or a folder the agent may not write, says so. A share asked by smb requests answers only when it is written: its refusal is the message. A file is written whole (a temporary file beside it, renamed over it), and a rename that changes only the case of a name goes through a temporary name, for a disk that ignores case.

## A scan

A scan compares the vault with what the agent saw last time, and carries only what changed.

```text
scan_run(vault)
  walk     every folder listed, a pool of threads over folders (no request per file)
  diff     against the cache: new, changed (size or change time), moved, gone
           a file gone here and new there with the same name, size and time was MOVED:
           it keeps its id, so links to it hold
  parse    new and changed notes read in a pool of 64 threads: sha1, links, text;
           the text of a note kept in the bucket (gzip) from the same thread
           the target of every link found; when files came or went, of every link again
  push     aws-managed: file rows, link rows, removals, in 16 threads of batches of 25
  index    whoosh: new paths, changed texts
  -> the state row of the vault says how far it is every 2 s, and at its end how long
     each stage took (scan.stageMs)
```

- **What was not carried is not lost.** The cache flags, per file, what the table, the bucket and the index already have. A scan that failed or was stopped leaves the flags, and the next scan carries the rest.
- **A note whose bytes did not change is not parsed again** (its sha1 says so). A full scan (`isFull`) reads every note again.
- **A setting that changed is applied at the next scan**: note texts no longer kept leave the bucket; the content index turned off is removed; another limit of characters indexes every note again.
- **When scans run**: when asked (`vaultScan`), and every `scanIntervalMin` of the vault (30 by default). A vault this agent never scanned is due at once (it was bound while the agent was away, or came from another agent). `scanIntervalMin: 0` means it is never scanned by itself.
- `fileRefresh` is a scan of one file, now: what a page asks when it opens a note it wants to be sure of.

### Links

The target of a link is found as Obsidian finds it (`agent_parse.py`):

```text
[[Welcome#Start|alias]]  ->  the #heading and |alias are no part of the name
"/a/b"                   ->  from the root, nowhere else
"./b", "../b"            ->  relative to the folder of the note, nowhere else
"a/b" or "b"             ->  from the root, then relative to the note, then by name anywhere
                             ("b" is b.md; several of one name: the one in the note's own
                             folder, else the shortest path)
```

Names are compared whatever their case and their unicode form (a Mac writes names decomposed). A folder is never a target. Links in code blocks and inline code are not links; links to the web are not kept as links of the vault.

The parser also says where the target of each link stands in its line (`targetStart`, `targetEnd`): of a wiki link its file part (without `#heading` and `|alias`), of a markdown link its whole target as written (`<…>`, `%20`, `#part`). This is what a move replaces.

### Adopting a vault

When an aws-managed vault is bound to an agent whose cache holds nothing of it, the agent first takes the rows the table has into its cache. Its first scan then finds every file where the table says it is, with the id the table knows, and writes nothing again; only its own index is built.

## The index

Search is the agent's: a table of DynamoDB finds a path by its beginning, never by a part in its middle.

```text
indexed      every path, and the first charMax characters of every note (when the vault
             turns the content index on), as their n-grams of 1 and 2 characters
             (whoosh NGRAM, of the text in NFC and lowercase)
a word       the AND of its 2-grams names the candidates
asked        -> each candidate is looked at for the word itself
             -> exact at any length: "a/b" finds "aa/bb", "习/反" finds 研究/深度学习/反向传播.md
```

- 1- and 2-grams, not up to 3: the index is about 4 times smaller and built 2.5 times faster, and after the check the answer is the same.
- Several words: every word, in any order. Paths are ranked with every word in the name first, then a word in the name, then words only in the folders; then the shorter path. Text hits come newest note first, each with up to three of its lines and where the words stand in them.
- **Shards**: each index is split into as many shards as the machine has cores (up to 4); a large batch is written by one process per shard at once (whoosh is pure python). 32,000 paths: 14 s in one process, 2.6 s in four.
- The text the content index holds is also kept in the cache (`note_text`): what a hit is checked in, and where its lines come from.
- A search by path may be narrowed to folders or to files (`fileSearch { kind: dir | file }`): the folders a move may go to are found so, `a/b` finding `aa/bb`.

## The asset cache

A page shows pictures and files of a vault (a picture in a note, a pdf opened in a tab). Their bytes are uploaded by the agent to the bucket, which is **only a place of transfer**: what it holds is not answered again (an AWS side cache is not built: `obsidian-remote-TODO.md`). So the agent keeps the bytes it read on its own disk for a while, and a file asked for again is not read from the share again. `agent_cache.py` does it alone: it knows a file by two ids and the state it was read in, nothing of vaults, scans or the cloud.

```text
fileStage { vaultId, fileIdList, isRefreshed? }        a page asked for the bytes of files
  -> for each file, eight side by side
       its state on the share now (stat)                 its time and size
       the cache holds it in that state, not expired?    -> its bytes from the cache          (isCached)
       else, or isRefreshed                              -> read from the share, kept in the cache
       -> uploaded to the bucket                         stage/{vault}/{file}-{time}-{size}
  -> a file whose state is not the one the vault knew (changed since the last scan): looked at again
```

- **An entry is the bytes of one file in one state.** It answers only while the file on the share has the same time and size; bytes of a newer state replace it. A file has one entry at most.
- **It expires** `ttlHour` after it was read (7 days by default), however much it was used: a file changed on the share without its time or size changing is read again at the latest then. **It is kept under a size**: past `sizeMaxMb` (2 GB) the least lately used go first; a file larger than `itemSizeMaxMb` (100 MB) is not kept.
- **A cleaner** (a thread of the cache) removes what expired every `cleanIntervalMin` (an hour), and logs what it removed.
- **Read again by force.** `fileStage` with `isRefreshed` reads the share whatever the cache holds (a picture's ↻ in the portal Vault). `fileRefresh` with `isForced` drops the file from the cache and, for a note, reads and parses it again even when its time and size did not change: its links, its text in the bucket (a note's ↻, which then reads every picture and file it shows with `isRefreshed`).
- **Seen and set from the portal Manage**: the agent's state says what the cache holds (`cache: { entryCount, byteCount, setting, hitCount, missCount, timeCleanLastMs }`); `settingSet { cache }` changes its setting (kept in `agent.yaml`), `cacheClear` empties it (`{ vaultId }`: one vault's). A vault unbound takes its entries with it.

## Moving a file

A file of an **editable** vault (`setting.isEditable`; read only is the default) is moved or renamed by the agent (`fileMove`; `agent_move.py`), and the links to it are written anew. Its id is kept, so its backlinks, its kept text and its rows follow it.

```text
fileMove { fileId, pathNew, isLinkUpdated, isDryRun }
  refused: the vault read only (vaultReadOnly); the agent may not write there (accessReadOnly); the name
           (remote_protocol.path_new_why: no / \ : * ? " < > | # ^ [ ], no dot first, the same suffix);
           a name the vault leaves out; something there already (targetExists); a move running (moveRunning)
  the plan, from the cache:  every link to the file, and a note's own links, each looked at as Obsidian
                             would find it once the file has moved
                               still found as written  -> unchanged
                               not found               -> pending (isLinkUpdated) | left
                             the folders to make
  isDryRun -> the plan, nothing done
  else -> { moveId, plan } at once; in a thread of its own, the row move#{moveId} said at each step:
    waiting   a scan holds the vault: the move waits for its end (the plan is made again then)
    moving    the folders made, the file renamed on the disk, its row of the cache moved (its id kept)
    linking   note by note: read from the disk, parsed again, each pending link written anew in its style
              (processing -> done | failed), the note written whole
    pushing   the rows of the table, the link rows, the index: scan_tail on the files touched
    done | failed
```

- **A link keeps the style it was written in** (`agent_link_edit.py`): a name alone stays a name, and a path from the root is written only where the name would find another file (as Obsidian's "shortest path"); a path from the root stays one; `./` `../` stay relative to the note; `/a/b` stays absolute; `#heading`, `|alias`, `!`, `.md` written or not, `<…>` and the percent-encoding of a markdown link are kept (a space is `%20` where there are no `<…>`).
- **A name alone that still finds the file is not written**: a note moved to another folder under its name is still found by it. A rename that changes only the case of a name changes no link (names are found whatever their case).
- **A note moved writes its own links** that no longer find their files from its new folder (`./Sibling` becomes `../Target/Sibling`).
- **A note is edited as the disk has it at that moment**, not as the last scan saw it: it is parsed again, its links matched to the plan in their order, and a link written into it since the last scan is written too (listed with its own line). An edit is made only where the line still holds what the parse found; a note that is no UTF-8 text is left as it was (`failed`, said why).
- **What was done stays consistent when something fails**: once renamed, the file is moved whatever the links do; a link not written says why (`failed`), and the move ends `done` saying how many were not written. A failure before the rename leaves everything as it was.
- One move at a time in a vault; a scan does not start while a move holds the vault. The row is written at each step and as links are written (every 0.3 s at most, the end always), and ends a day after (`expireAt`).

## Writing a note

In an **editable** vault a page writes a note, makes a note, and makes a folder (`noteWrite`, `noteCreate`, `folderCreate`; `agent_write.py`). Unlike a move, each is answered when it is done: the page waits for the answer.

```text
noteWrite { fileId, textKey, textHash, hashBase?, isForced? }
  refused before anything is read: the vault read only (vaultReadOnly); the agent may not write there
           (accessReadOnly); a scan or a move holds the vault for more than 8 s (scanRunning)
  the text    read from the bucket, at the key the task names; refused when it is gone (textGone) or is
              not the text the task says (its sha256)
  the note    read from the disk as it is NOW: its bytes, their sha1
  the bytes to write: the text, with the byte order mark the file had and the line endings most of
              its lines have
    the same bytes as on the disk     nothing is written                       -> { isChanged: false, file }
    hashBase said, and not the sha1   -2 noteChanged, with the note as it is now  (unless isForced)
    else      written whole (a temporary file renamed over it), then what the vault keeps of it is
              settled: parsed again, its row and links in the table, its text in the bucket, its
              entry in the index                                               -> { isChanged: true, file }

noteCreate { path, textKey?, textHash? }   -> { file, folderNewList }
folderCreate { path }                      -> { file, folderNewList }
  the folders of the path that are missing are made; something lying there already, in the cache or on
  the disk, is refused (targetExists)
```

- **The text does not ride in the task.** A queue takes 256 KB, and a note may be longer. The provider puts the text in the bucket (`stage/{vaultId}/write/{writeId}`, which the credential of the agent reaches already) and the task carries its key and its sha256. The task is signed, so the agent writes the text the provider meant and no other.
- **A write starts from the note the page read.** `hashBase` is the sha1 of the note when the page read it (`file.hash`). When the disk holds another note (it was edited at home, or by another page), nothing is written: the agent first takes up what the disk holds (its row, its links, its kept text), then answers `-2 noteChanged` with the note as it is now, so the page can read it again and show both. `isForced` writes over it. Without `hashBase` the note is written whatever the disk holds.
- **What a page never sees of a file is kept.** A page reads a note without its byte order mark and edits it with plain line breaks. The agent writes it back with the byte order mark the file had and with `\r\n` where most of its lines ended so. A new note has plain line breaks and no mark.
- **A note that is no UTF-8 text is never written** (`noteNotText`): the page read it with replacement characters, and writing those back would destroy it.
- **A write asked twice does no harm.** The bytes the disk has already are not written again (`isChanged: false`). So a page that was told the agent did not answer, and asks again, gets the right answer whether the first write went through or not.
- **A write that waited is not done.** The provider removes the text from the bucket as soon as it stops waiting, so a task taken up later finds no text. A write (or a note or folder to make) that waited more than two minutes in the queue is dropped unread.
- **A scan and a write do not run at once.** A write waits up to 8 s for a scan or a move that holds the vault, then answers `-4 scanRunning`; the page keeps what was typed and saves again. A scan that is due while a write holds the vault starts a few seconds later.
- **Written on the disk is what counts.** When the note is written but the table could not be reached, the answer still says it was written, with a `message`: the next scan carries what is missing.
- **A new note is found at once**: its row, its links, its entry in the index; and every link of the vault is looked at again, so a link that named the note before it existed finds it now.

## Mounts

A share of a network place the agent knows can be mounted on its machine from the portal Manage (`mountAdd { name, location, isReadOnly }`). It is mounted at `{dir}/mnt/{name}`, **read-only unless asked**, by `mount -t cifs` with a credentials file (no password in a process list).

| run mode | how it mounts | needs |
| --- | --- | --- |
| container | inside the container, as root with `SYS_ADMIN` and apparmor unconfined; `mnt/` is bound `rshared`, so the mount shows on the machine too and stays after the container ends | `host.is_mount_allowed: true` (`MOUNT_ALLOWED=1`) |
| process | as root, or by `sudo -n` | root, or sudo without a password |

Where neither holds, `capability.mount` says why, and `mountAdd` refuses with the same words. Mounts are recorded in `agent.yaml` and mounted again by the beat (after a reboot, a share that fell off). A mount a vault is reached through cannot be removed.

## Reaching AWS

The agent holds no key of AWS. It asks the provider (the public api `agentConnect`, signed with its secret) and is answered where its queue, the table and the bucket are, the vaults bound to it, and a credential for an hour that reaches only its queue, its own rows, the rows of its vaults and their objects. It connects again ten minutes before the credential ends, and at once when told its bindings changed (`credentialRefresh`).

**The provider is the truth of which vaults are bound here**: at every connect the agent binds what is listed and missing, and drops the cache of what is no longer listed (the rows stay: they are the vault's).

A task is checked before anything is done: signed with its secret, for this agent, unchanged. A task that only reads and waited more than five minutes is not answered (whoever asked is gone). A task that writes a note, or makes a note or a folder, and waited more than two minutes is not done ([Writing a note](#writing-a-note)). Its result is a row that ends by itself after an hour.

## Sending an agent to its machine

From this machine, by ssh with a key (`agent/agent_send.py`; the machines are in `agent/config.yaml` and the git-ignored `agent/config.0.yaml`):

```text
python3 agent/agent_send.py raspi5 install          the program sent (never data/ or mnt/), built, started
python3 agent/agent_send.py raspi5 join - <<< TOKEN  given its space: the join token of the page
python3 agent/agent_send.py raspi5 status | log [-n N] | start | stop | restart
python3 agent/agent_send.py raspi5 op OP [JSON | -]  one op, through its local api ON ITS MACHINE
python3 agent/agent_send.py raspi5 uninstall         container and image removed; data/ and mounts stay
python3 agent/agent_send.py raspi5 clean [--yes]     removed whole (agent-clean.sh there)
```

The local api is asked on the machine itself (`agent-host.sh op`, by `docker exec` in a container), so this machine never needs its port and its token never leaves the machine.

`agent-host.sh` on the machine does the same with `install | start | stop | restart | status | log | op | join | uninstall`. A container is started with `--restart unless-stopped`, its api published on the loopback address only, the root of the machine read-only at `/host`.

## Removing an agent

`agent-clean.sh` removes the agent whole even when it is broken: it needs bash, coreutils and docker, nothing of the agent's code.

```text
stop      the container removed / the process ended: nothing mounts anything again
unmount   every mount at or below the folder, deepest first (as root, by sudo -n, or by a
          helper container with the capability)
CHECK     the mounts of the machine read again: anything still mounted there
          -> it stops, deleting NOTHING (exit 3)
delete    the folder, never crossing into another file system (rm --one-file-system);
          files the container wrote as root deleted by a helper container the same way
image     removed last
```

The order is what keeps the vaults safe: a share of the NAS mounted in `mnt/` holds the notes themselves, and deleting the folder while it is mounted would delete them. What the agent has on AWS (its row, its queue) is removed from the portal Manage; its vaults keep everything they hold there and can be bound to another agent.

## How fast

Measured by `test.py speed` on a vault of 30,000 files (21,040 notes of 1 to 3 KB, 94,588 links), the table and the bucket answering as slowly as AWS from home (25 and 30 ms a call):

| | time |
| --- | --- |
| first scan (this Mac, 10 cores) | 38 s: walk 1.7, parse 13 (the bucket's uploads), push 4.0 (126,587 rows), index 19 |
| first scan of 8,000 files in the image, 4 cores | 8.2 s |
| a scan when nothing changed | 0.8 s |
| a search of paths or of texts | 15 to 125 ms |

On the NAS, the walk of the real vault through a mounted share takes about 5 s. The index is the part bound by the processor; on the four slower cores of a Raspberry Pi expect it to take about twice as long as on this Mac.

## Tests

```sh
.venv/bin/python local/agent/test.py              # 221 checks, no AWS: a home in a temporary folder, a real agent
.venv/bin/python local/agent/test.py container    # the image built; the same checks in it (python 3.12, linux);
                                            # agent-clean.sh with a share really mounted in the folder
.venv/bin/python local/agent/test.py speed 30000  # the numbers above
```

The items: parsing and finding targets, a scan and the rows it writes, a scan after changes (only what changed is written; a moved file keeps its id), the content index turned off and on, search, staging files, one file looked at again, the asset cache, links written anew in their style (`link-edit`), moving and renaming files in an editable vault with their links (`move`: every style of link, a rename, a name another file has, a note's own links, a case-only rename, a space in a name, links not updated, a picture, refusals, a move waiting for a scan), writing a note and making notes and folders (`write`: a note written with its row, links, kept text and index entry; the same text twice; a note changed at home since it was read, then forced; line endings and a byte order mark kept; a note that is no text; a text gone from the bucket; a scan holding the vault; a note made that an older link finds; a folder made; a write that waited too long), adopting a vault and purging it, tasks (forged, of another agent, too old), the local api, places and mounts, and `agent-clean.sh` refusing to delete while something is mounted. `backend_aws/test.py` runs a real agent too, through the provider.
