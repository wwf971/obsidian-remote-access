# obsidian-remote as a backend service: a service script of the service layer of
# react-doc (service_define.py: Service, @api), run as a provider of the backend service
# subsystem of the deployment (@aws_oa/_doc_page_service) behind the frame of
# @aws_oa/aws_utils/service_provider_util.py.
#
# AN INSTANCE IS A SPACE: everything one account has here, its agents and its vaults. an
# account holds one (expose.instance.mode single).
#
# the script holds no logic: every api makes the Space of the instance of the event
# (remote_space.py: START READING THERE) and asks it. the apis, their parameters and what
# they answer: @doc/obsidian-remote-data.md#the-apis-of-the-template-obsidian-remote.
#
# what the script is handed (context.resource; lambda_function.py, ../remote_store_local.py):
#   table, bucket   the Table and the Bucket of remote_cloud.py
#   platform        the queue of an agent, the credential of an agent, where the table and the bucket are
#   config          the limits, the waits, where an agent asks agentConnect (config_gen.service_config_build)

from public_link_util import LinkRefusal
from remote_protocol import ACCESS_MOUNT, ACCESS_SMB, MODE_AWS, OP_MANAGE_LIST, SEARCH_KIND_LIST, SEARCH_PATH
from remote_space import LINK_API_EDIT_LIST, LINK_API_LIST, Space, SpaceError, space_all_remove
from service_define import Service, ServiceError, api, param, returns

TEMPLATE_NAME = "obsidian-remote"

VAULT_ID = param("vaultId", "string", "the vault")
FILE_ID = param("fileId", "string", "the file, by its id")
FILE_ID_OR_PATH = [param("fileId", "string", "the file, by its id", default=""), param("path", "string", "or by its path in the vault (folder/note.md)", default="")]
CURSOR = param("cursor", "string", "where the page before ended; absent: from the start", default=None)
ACCESS_SAYS = f"how the agent reaches it: {{ kind: {ACCESS_MOUNT}, path, mountName? }} (a folder of its machine, or below a share it mounted) or {{ kind: {ACCESS_SMB}, location, path }} (a folder of a network place it knows, asked by smb requests)"


def refusal_pass(method):
    """a refusal of the space or of the link book is a refusal of the api, unchanged."""

    def wrapped(self, *args, **kwargs):
        try:
            return method(self, *args, **kwargs)
        except (SpaceError, LinkRefusal) as error:
            raise ServiceError(error.code, error.message, error.data)

    wrapped.__name__ = method.__name__
    wrapped.__doc__ = method.__doc__
    return wrapped


def space_make(resource, service_id, owner_id="", time_ms=None, time_text=None):
    # timeMsGet: the clock of who is away and of when a link ends, where a test sets its own
    return Space(resource["table"], resource["bucket"], resource["platform"], resource["config"], service_id, owner_id, time_ms, time_text, time_ms_get=resource.get("timeMsGet"))


class RemoteService(Service):
    expose = {
        "meta": {
            "label": "Obsidian Remote",
            "description": "Obsidian vaults that lie on disks at home, read from anywhere: local agents that reach, scan and search them, and the vaults themselves (their folders, notes, links and backlinks kept in a table). One instance is the space of an account: its agents and its vaults.",
            "author": "obsidian-remote", "version": "1.0.0", "tagList": ["obsidian", "vault", "note", "agent", "smb"],
        },
        "instance": {"mode": "single", "label": "Space"},
        "lifecycle": {"hookTimeoutSecond": 25},
    }

    # ================================================================ pieces

    @property
    def space(self):
        context = self.context
        return space_make(context.resource, context.service_id, context.owner["userId"], context.time_ms, context.time_text)

    # ================================================================= hooks

    @refusal_pass
    def on_create(self):
        self.space.create(self.context.name or "")

    @refusal_pass
    def on_destroy(self):
        """everything of the space: the queues of its agents, the rows and the objects of its vaults, its links."""
        self.space.remove()

    @staticmethod
    def clear_all(resource):
        """everything the service keeps, of every space (its template is being terminated)."""
        return {"removedCount": space_all_remove(resource["table"], resource["bucket"], resource["platform"], resource["config"])}

    def health(self):
        try:
            found = self.space.space_get()
        except SpaceError as error:
            return {"health": "unhealthy", "message": error.message, "resourceList": []}
        agent_away_list = [agent["name"] for agent in found["agentList"] if not agent["isOnline"]]
        return {
            "health": "degraded" if agent_away_list else "healthy",
            "message": f"away: {', '.join(agent_away_list)}" if agent_away_list else "",
            "resourceList": [
                {"kind": "agent", "label": agent["name"], "state": "online" if agent["isOnline"] else "away", "timeSince": self.context.time_text(agent["timeSeenMs"]), "note": ""}
                for agent in found["agentList"]
            ] + [
                {"kind": "vault", "label": vault["name"], "state": ((vault.get("state") or {}).get("scan") or {}).get("state") or "idle", "timeSince": "", "note": f"{((vault.get('state') or {}).get('count') or {}).get('file', 0)} file(s)"}
                for vault in found["vaultList"]
            ],
        }

    # ============================================================== the space

    @api(kind="query", description="the space: its agents (with what each last said of itself, and whether it is online) and its vaults (with how far the scan of each is)",
         result=returns("object", "{ agentList: [Agent], vaultList: [Vault], timeMs }"))
    @refusal_pass
    def spaceGet(self):
        return self.space.space_get()

    # ================================================================= agents

    @api(kind="command", description="an agent made: its id, its secret, its queue. the join token is what it is installed with on its machine",
         params=[param("name", "string", "what it is called (the machine it runs on)")], result=returns("object", "{ agent, joinToken }"))
    @refusal_pass
    def agentCreate(self, name):
        return self.space.agent_create(name)

    @api(kind="command", description="an agent renamed", params=[param("agentId", "string", "the agent"), param("name", "string", "its new name")], result=returns("object", "{ agent }"))
    @refusal_pass
    def agentSet(self, agentId, name):
        return self.space.agent_set(agentId, name)

    @api(kind="query", description="the join token of an agent, read again (to install it on another machine)",
         params=[param("agentId", "string", "the agent")], result=returns("object", "{ joinToken }"))
    @refusal_pass
    def agentJoinTokenGet(self, agentId):
        return self.space.agent_join_token_get(agentId)

    @api(kind="command", description="an agent removed, with its queue: whether it still runs or not. refused while a vault is bound to it",
         params=[param("agentId", "string", "the agent")], result=returns("object", "{}"))
    @refusal_pass
    def agentRemove(self, agentId):
        return self.space.agent_remove(agentId)

    @api(kind="command", description=f"a management op asked of an agent and waited for: {', '.join(OP_MANAGE_LIST)}. a password goes in secret of the call (or in params): it reaches the agent and is kept in no row",
         params=[param("agentId", "string", "the agent"), param("op", "string", "the op"), param("params", "object", "its parameters", default=None)],
         result=returns("object", "what the agent answered"))
    @refusal_pass
    def agentCall(self, agentId, op, params=None):
        return self.space.agent_call(agentId, op, params, self.context.secret)

    # ================================================================= vaults

    @api(kind="command", description="a vault made and bound to an agent, which is told and (unless isScanStarted is false) starts scanning it. isAgentTold false: the agent was away or slow, and takes the vault up at its next connect",
         params=[param("name", "string", "what it is called"), param("agentId", "string", "the agent it is bound to"), param("access", "object", ACCESS_SAYS),
                 param("setting", "object", "a patch of the setting of a new vault", default=None), param("isScanStarted", "boolean", "a full scan started at once", default=True),
                 param("mode", "string", "aws (aws-managed); agent is reserved", default=MODE_AWS)],
         result=returns("object", "{ vault, isAgentTold, agentMessage }"))
    @refusal_pass
    def vaultCreate(self, name, agentId, access, setting=None, isScanStarted=True, mode=MODE_AWS):
        return self.space.vault_create(name, agentId, access, setting, isScanStarted, mode)

    @api(kind="command", description="the name or the setting of a vault changed. setting is a patch: its keys are replaced, the rest kept (hotkey: { commandId: [key, key] }; isEditable: the vault editable, or read only)",
         params=[VAULT_ID, param("name", "string", "its new name", default=None), param("setting", "object", "a patch of its setting", default=None)],
         result=returns("object", "{ vault, isAgentTold, agentMessage }"))
    @refusal_pass
    def vaultSet(self, vaultId, name=None, setting=None):
        return self.space.vault_set(vaultId, name, setting)

    @api(kind="command", description="a vault bound to another agent, or reached another way. what the table holds of it stays, and the agent it is bound to now takes it up",
         params=[VAULT_ID, param("agentId", "string", "the agent it is bound to from now"), param("access", "object", ACCESS_SAYS)],
         result=returns("object", "{ vault, isAgentTold, agentMessage }"))
    @refusal_pass
    def vaultBind(self, vaultId, agentId, access):
        return self.space.vault_bind(vaultId, agentId, access)

    @api(kind="command", description="a scan of a vault started at its agent (answered at once; how far it is: vaultGet). isFull: every note read again, whatever the agent remembers",
         params=[VAULT_ID, param("isFull", "boolean", "every note read again", default=False)], result=returns("object", "{}"))
    @refusal_pass
    def vaultScan(self, vaultId, isFull=False):
        return self.space.vault_scan(vaultId, isFull)

    @api(kind="command", execution="async", description="a vault removed with everything of it: its rows (files, links), the texts and files kept for it, its public links. the files at home stay as they are",
         params=[VAULT_ID], result=returns("object", "{ vaultId, rowRemovedCount }"))
    @refusal_pass
    def vaultRemove(self, vaultId):
        return self.space.vault_remove(vaultId, self.context.job_progress_set)

    @api(kind="query", description="a vault: its name, mode, agent, access and setting, how far its scan is, whether its agent is online",
         params=[VAULT_ID], result=returns("object", "{ vault }"))
    @refusal_pass
    def vaultGet(self, vaultId):
        return self.space.vault_get(vaultId)

    # ================================================================ reading

    @api(kind="query", description="what a folder of a vault holds: folders first, then files, by name; a page at a time",
         params=[VAULT_ID, param("parentId", "string", "the folder, by its file id; empty: the root", default=""), CURSOR, param("limit", "integer", "how many at most (500 when absent)", default=None)],
         result=returns("object", "{ fileList: [File], cursor }"))
    @refusal_pass
    def dirList(self, vaultId, parentId="", cursor=None, limit=None):
        return self.space.dir_list(vaultId, parentId, cursor, limit)

    @api(kind="query", description="a file or a folder of a vault, by its id or by its path", params=[VAULT_ID] + FILE_ID_OR_PATH, result=returns("object", "{ file }"))
    @refusal_pass
    def fileGet(self, vaultId, fileId="", path=""):
        return self.space.file_get(vaultId, fileId, path)

    @api(kind="query", description="a note: its file, its text (text; textUrl, an address to read it from, for a long one), and its links in the order of the text, each with the file it names (dstFile) when that is found",
         params=[VAULT_ID] + FILE_ID_OR_PATH, result=returns("object", "{ file, text?, textUrl?, linkList: [Link + dstFile?] }"))
    @refusal_pass
    def noteGet(self, vaultId, fileId="", path=""):
        return self.space.note_get(vaultId, fileId, path)

    @api(kind="query", description="the links that name a file, each with the note it is written in (srcFile), its line and the text of that line; a page at a time",
         params=[VAULT_ID, param("fileId", "string", "the file"), CURSOR, param("limit", "integer", "how many at most (200 when absent)", default=None)],
         result=returns("object", "{ linkList: [Link + srcFile], cursor }"))
    @refusal_pass
    def backlinkList(self, vaultId, fileId, cursor=None, limit=None):
        return self.space.backlink_list(vaultId, fileId, cursor, limit)

    @api(kind="query", description="files found by a part of their path, or (mode content) notes by a text inside them, char by char: answered by the agent of the vault (source agent). while it is away, paths are found by their beginning from the table (source table), and a text inside notes is not (-4)",
         params=[VAULT_ID, param("query", "string", "what is looked for"), param("mode", "string", "path | content", default=SEARCH_PATH), param("limit", "integer", "how many hits at most (50 when absent)", default=None),
                 param("kind", "string", f"a search by path narrowed: {' | '.join(SEARCH_KIND_LIST)} (folders alone, files alone)", default=None)],
         result=returns("object", "{ hitList: [{ file, markList, lineList? }], source: agent | table, isMore }"))
    @refusal_pass
    def fileSearch(self, vaultId, query, mode=SEARCH_PATH, limit=None, kind=None):
        return self.space.file_search(vaultId, query, mode, limit, kind)

    @api(kind="query", description="an address a page reads the bytes of each file from (a picture a note shows, a pdf), valid a while. the agent uploads them, from its asset cache or read from the share",
         params=[VAULT_ID, param("fileIdList", "array", "the files, by their ids (50 at most)"),
                 param("isRefreshed", "boolean", "read from the share again, not from the cache of the agent", default=False)],
         result=returns("object", "{ urlByFileId: { fileId: { url, expireMs, isCached } | { code, message } } }"))
    @refusal_pass
    def fileUrlGet(self, vaultId, fileIdList, isRefreshed=False):
        return self.space.file_url_get(vaultId, fileIdList, bool(isRefreshed))

    @api(kind="command", description="a file read again from the share by its agent now, whatever it keeps of it: a note parsed again (its links, its text), the bytes of a file out of the agent's cache",
         params=[VAULT_ID, FILE_ID],
         result=returns("object", "{ isChanged, file }"))
    @refusal_pass
    def fileRefresh(self, vaultId, fileId):
        return self.space.file_refresh(vaultId, fileId)

    # =============================================================== changing

    @api(kind="command", description="a file (a note, or any other file) moved or renamed by the agent of its vault, the links to it written anew in the style they were written (isLinkUpdated). the vault must be editable. isDryRun: what would be done, nothing done. else answered at once; how it goes: moveGet",
         params=[VAULT_ID, FILE_ID, param("pathNew", "string", "where it goes: its path in the vault, its name with the suffix it has (folder/note.md)"),
                 param("isLinkUpdated", "boolean", "the links to it that would no longer find it written anew", default=True),
                 param("isDryRun", "boolean", "the plan alone, nothing done", default=False)],
         result=returns("object", "{ plan } (a dry run), { moveId, plan }"))
    @refusal_pass
    def fileMove(self, vaultId, fileId, pathNew, isLinkUpdated=True, isDryRun=False):
        return self.space.file_move(vaultId, fileId, pathNew, bool(isLinkUpdated), bool(isDryRun))

    @api(kind="command", description="a note written whole by the agent of its vault, which must be editable. hashBase: the hash of the note as the page read it (file.hash of noteGet); the agent compares it with the note on the disk now, and another one is refused (-2 noteChanged, data.file: the note as it is now) unless isForced. answered when it is written: its file with its new hash, its links read again",
         params=[VAULT_ID, FILE_ID, param("text", "string", "the whole text of the note"),
                 param("hashBase", "string", "the hash of the note as it was read; absent: written whatever the disk holds", default=None),
                 param("isForced", "boolean", "written over a note that changed on the disk since it was read", default=False)],
         result=returns("object", "{ file, linkList: [Link + dstFile?], isChanged }"))
    @refusal_pass
    def noteWrite(self, vaultId, fileId, text, hashBase=None, isForced=False):
        return self.space.note_write(vaultId, fileId, text, hashBase, bool(isForced))

    @api(kind="command", description="a note made at a path of a vault that is editable, by its agent: .md is added to a name that has no suffix of a note, the folders of the path that are missing are made, something lying there already is refused (-8 targetExists)",
         params=[VAULT_ID, param("path", "string", "where it lies: its path in the vault (folder/Note)"), param("text", "string", "its text; absent: an empty note", default=None)],
         result=returns("object", "{ file, folderNewList: [File] }"))
    @refusal_pass
    def noteCreate(self, vaultId, path, text=None):
        return self.space.note_create(vaultId, path, text)

    @api(kind="command", description="a folder made at a path of a vault that is editable, by its agent, with the folders above it that are missing. a folder or a file lying there already is refused (-8 targetExists)",
         params=[VAULT_ID, param("path", "string", "its path in the vault (folder/sub)")], result=returns("object", "{ file, folderNewList: [File] }"))
    @refusal_pass
    def folderCreate(self, vaultId, path):
        return self.space.folder_create(vaultId, path)

    @api(kind="query", description="how a move goes, as its agent last wrote it: its state, each link with its own (pending, processing, done, failed, unchanged, left)",
         params=[VAULT_ID, param("moveId", "string", "the move, as fileMove answered it")], result=returns("object", "{ move }"))
    @refusal_pass
    def moveGet(self, vaultId, moveId):
        return self.space.move_get(vaultId, moveId)

    # =========================================================== public links

    @api(kind="query", description="the public links of a vault, the newest first", params=[VAULT_ID], result=returns("object", "{ linkList: [link], describe: { permissionList, durationSec, linkCountMax } }"))
    @refusal_pass
    def linkList(self, vaultId):
        return self.space.link_list(vaultId)

    @api(kind="command", description="a public link of a vault issued: anyone holding it reads the vault (and, with edit, writes its notes, makes notes and folders, moves and renames its files while it is editable), until it ends or is revoked",
         params=[VAULT_ID, param("expire", "any", '"none" for a link without end, or { durationSec } from now'), param("note", "string", "what it is for", default=""),
                 param("permissionList", "array", "what it gives: read (always), edit; read alone when absent", default=None)],
         result=returns("object", "{ link }"))
    @refusal_pass
    def linkCreate(self, vaultId, expire, note="", permissionList=None):
        return self.space.link_create(vaultId, expire, note, permissionList)

    @api(kind="command", description="when a link ends, or its note, changed. a validity set on a link that ended makes it active again",
         params=[VAULT_ID, param("linkId", "string", "its id"), param("expire", "any", '"none", or { durationSec } from now; absent: kept', default=None),
                 param("note", "string", "what it is for", default=None), param("permissionList", "array", "what it gives", default=None)],
         result=returns("object", "{ link }"))
    @refusal_pass
    def linkSet(self, vaultId, linkId, expire=None, note=None, permissionList=None):
        return self.space.link_set(vaultId, linkId, expire, note, permissionList)

    @api(kind="command", description="a link revoked, at once: the next request of whoever holds it is refused", params=[VAULT_ID, param("linkId", "string", "its id")], result=returns("object", "{ link }"))
    @refusal_pass
    def linkRevoke(self, vaultId, linkId):
        return self.space.link_revoke(vaultId, linkId)

    @api(kind="command", description="a link forgotten, in any state", params=[VAULT_ID, param("linkId", "string", "its id")], result=returns("object", "{ linkId }"))
    @refusal_pass
    def linkRemove(self, vaultId, linkId):
        return self.space.link_remove(vaultId, linkId)

    # ==================================================== answered to anybody

    @api(kind="query", callerKindList=["public"], description=f"an api asked by whoever holds a public link of a vault, for the vault of the link and no other: {', '.join(LINK_API_LIST)}; and, by a link that gives edit of a vault that is editable, {', '.join(LINK_API_EDIT_LIST)}. vaultGet answers the vault without where it lies, whether the link may change it (isEditable), and what the link gives and until when",
         params=[param("token", "string", "the token of the link"), param("api", "string", "the api"), param("params", "object", "its parameters (vaultId is the vault of the link, whatever is given)", default=None)],
         result=returns("object", "what the api answers"))
    @refusal_pass
    def linkCall(self, token, api, params=None):
        return self.space.link_call(token, api, params)

    @api(kind="query", callerKindList=["public"], description="an agent of this space asks where its queue, the table and the bucket are, which vaults are bound to it, and a credential for an hour that reaches only those. signed with the secret of the agent (remote_protocol.connect_build)",
         params=[param("agentId", "string", "the agent"), param("timeMs", "integer", "when it was signed"), param("nonce", "string", "a random text"), param("sign", "string", "the signature")],
         result=returns("object", "{ serviceId, agentId, name, region, tableName, bucketName, queueUrl, credential, vaultList, heartbeatSec, timeMs }"))
    @refusal_pass
    def agentConnect(self, agentId, timeMs, nonce, sign):
        return self.space.agent_connect({"agentId": agentId, "timeMs": timeMs, "nonce": nonce, "sign": sign})
