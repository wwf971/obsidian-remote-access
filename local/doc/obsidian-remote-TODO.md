<!-- What obsidian-remote is meant to have and does not have yet, each with what it would take. Parent: obsidian-remote.md. -->

# Not built yet

## An AWS side cache

The bytes of pictures and files a page shows are cached by the agent alone ([its asset cache](obsidian-remote-agent.md#the-asset-cache)). Every ask still goes to the agent, which uploads them again: a note of many pictures costs a round trip through the queue and the upload of each picture, every time it is opened in a new session (the page keeps the addresses it was given for as long as it is open).

An AWS side cache would answer what the bucket still holds without asking the agent:

- **what it needs to decide**: for how long an object of `stage/` is trusted (its key names the state of the file it was read in, as the table last knew it: a file changed since the last scan would be answered old), how a forced read (↻) passes it (it does already: `isRefreshed` asks the agent), and how its expiry stands to the agent's (the bucket removes `stage/` after a day now, a lifecycle rule of S3 counts in days);
- **what is there already**: the provider signs an object of `stage/` without asking the agent when `cache.is_aws_on` of `backend_aws/config.yaml` is true (off: not designed). The agent could then skip an upload whose object the bucket holds (`head`), as it did before the cache moved to it;
- **further**: CloudFront in front of the bucket, so a picture is answered at the edge and kept by the browser (a signed address of S3 differs at every ask, so the browser keeps nothing now).

## What is left of editing

A page writes a note, makes a note and makes a folder (`obsidian-remote-data.md#writing-a-note`), and moves and renames files. Not built:

- **Removing** a note, a file or a folder, and **moving a folder**.
- **Writing a file that is no note**: a picture pasted into a note has nowhere to go yet. It would travel the way the text of a write does, through the bucket.
- **Merging**: a note changed in two places is refused to the second (`noteChanged`), who chooses one of the two. Nothing merges them line by line.
- **Writing while the agent is away**: a write needs the agent at that moment. Keeping it at AWS until the agent is back would need the same care as merging.
- **In the page**: the headings of a note are not listed while a link to one is typed (`[[Note#` keeps what is typed after `#` as it is); a link to a heading reads `Note#Heading` as written, not `Note > Heading`; the tags of the properties at the top are text, not pressed to search them; a draft kept in one browser is not seen from another (it lives in the browser until it is saved).

## Agent-managed vaults

The mode `agent` (the agent holds what a vault holds, and is asked for everything) is reserved: `vaultCreate` refuses it.
