# web-note as a backend service: a service script of the service layer of react-doc
# (service_define.py: Service, @api), run as a provider of the backend service subsystem
# of the deployment (@aws_oa/_doc_page_service) behind the frame of
# @aws_oa/aws_utils/service_provider_util.py.
#
# AN INSTANCE IS A SPACE: everything one account has here, its vaults. an account holds
# one (expose.instance.mode single).
#
# the script holds no logic: every api makes the Space of the instance of the event
# (note_space.py), or the Vault it names (note_vault.py: START READING THERE), and asks
# it. the apis, their parameters and what they answer:
# @cloud/doc/web-note-data.md#the-apis-of-the-template-web-note.
#
# what the script is handed (context.resource; lambda_function.py, ../note_store_local.py):
#   table, bucket   the Table and the Bucket of note_cloud.py
#   config          the limits and the like (config_gen.service_config_build)
#
# THE INDEX SERVICE is named in the declaration of the script (the infra services it
# relies on), so the class of the script is made for one name: service_class_build(infra,
# is_required). a deployment says the name in its config (index.infra); "" for none.

import time

from note_index import IndexAway, NoteIndexer
from note_protocol import KIND_VAULT
from note_registry import Registry
from note_space import Space, manage_event, space_all_remove  # noqa: F401  manage_event is what the lambda hands the frame
from note_vault import Env, NoteError
from public_link_util import LinkRefusal
from service_define import Service, ServiceError, api, param, returns

TEMPLATE_NAME = "web-note"
# how long a call of a page works before it says that work is left (the subsystem waits 25 s
# for a provider), and how long a job does
CALL_BUDGET_SEC = 18
JOB_BUDGET_SEC = 240

VAULT_ID = param("vaultId", "string", "the vault")
NODE_ID = param("nodeId", "string", "the node, by its id")
NOTE_ID = param("noteId", "string", "the note, by its id")
CURSOR = param("cursor", "string", "where the page before ended; absent: from the start", default=None)
LIMIT = param("limit", "integer", "how many a page holds at most", default=None)
VERSION_BASE = param("versionBase", "integer", "the version the change was made on: refused (-2 versionChanged) when the node is no longer at it; absent: not asked", default=None)
META = param("meta", "object", "the metadata object: free JSON", default=None)
DATA = param("data", "object", "the JSON on the edge: free, with rank (a lexorank) and timeMs (a moment) read by the system", default=None)
EDGE_END_LIST = [param("srcId", "string", "the source"), param("relId", "string", "the relationship"), param("dstId", "string", "the target")]
BIND = param("bind", "object", "{ src?, rel?, dst? }: 0 (follows HEAD) or the version that end is pinned to", default=None)
EXPIRE_SAYS = 'how long it lasts: "none" for a link without end, or { durationSec }'


def refusal_pass(method):
    """a refusal of the logic or of the link book is a refusal of the api, unchanged."""

    def wrapped(self, *args, **kwargs):
        try:
            return method(self, *args, **kwargs)
        except (NoteError, LinkRefusal) as error:
            raise ServiceError(error.code, error.message, error.data)
        except IndexAway as error:
            raise ServiceError(error.code, error.message, error.data)

    wrapped.__name__ = method.__name__
    wrapped.__doc__ = method.__doc__
    return wrapped


class NoteService(Service):
    # the infra service asked for search by a part of a name ("" for none), and whether an
    # account gets an index space of its own with its space here: set by service_class_build
    INDEX_INFRA = ""

    expose = {
        "meta": {
            "label": "Web Note",
            "description": "Notes that live in the cloud: MDX notes gathered under topics instead of folders, with versions, relationships between things and an ordered history of every change. One instance is the space of an account: its vaults.",
            "author": "web-note", "version": "1.0.0", "tagList": ["note", "mdx", "topic", "vault", "version"],
        },
        "dependencyList": [],
        "instance": {"mode": "single", "label": "Space"},
        "lifecycle": {"hookTimeoutSecond": 25},
    }

    # ================================================================ pieces

    def indexer_get(self):
        """what follows the names of topics and notes into the index service, or None: none is
        named, the call is of no instance, or this provider has no way to other services."""
        context = self.context
        if not self.INDEX_INFRA or not context.service_id or not (context.resource.get("config") or {}).get("index", {}).get("infra"):
            return None
        if getattr(getattr(context, "_provider", None), "subsystem_call", None) is None:
            return None
        try:
            infra = context.infra(self.INDEX_INFRA)
        except ServiceError:
            # an instance made without the index service among what it relies on (made before the
            # script named it): its names are found from the table
            return None

        def ask(api_name, params):
            try:
                return infra.call(api_name, params)
            except ServiceError as error:
                raise IndexAway(error.code, error.message, getattr(error, "data", None))

        return NoteIndexer(ask, lambda level, message: context.log(level, "index", message))

    def env_make(self, budget_sec=CALL_BUDGET_SEC):
        context = self.context
        caller = context.caller
        user = (getattr(caller, "user", None) or {}) if caller is not None else {}
        actor = {"userId": str(user.get("userId") or ""), "clientInstanceId": str(getattr(caller, "client_instance_id", "") or "")}
        return Env(
            context.resource["table"], context.resource["bucket"], context.resource["config"], context.time_ms, context.zone_min, actor,
            context.id_make, self.indexer_get(), time.monotonic() + budget_sec, lambda level, message: context.log(level, "note", message),
        )

    @property
    def space(self):
        return Space(self.env_make(), self.context.service_id)

    def vault(self, vault_id):
        return self.space.vault(vault_id)

    # ================================================================= hooks

    @refusal_pass
    def on_create(self):
        self.space.create(self.context.name or "")

    @refusal_pass
    def on_destroy(self):
        """everything of the space: its vaults with all they hold, their links."""
        self.space.remove()

    @staticmethod
    def clear_all(resource):
        """everything the service keeps, of every space (its template is being terminated)."""
        return {"removedCount": space_all_remove(resource)}

    def health(self):
        try:
            found = self.space.space_get()
        except NoteError as error:
            return {"health": "unhealthy", "message": error.message, "resourceList": []}
        return {
            "health": "healthy", "message": "",
            "resourceList": [{"kind": KIND_VAULT, "label": vault["name"], "state": vault["state"], "timeSince": self.context.time_text(vault["timeCreatedMs"]), "note": ""} for vault in found["vaultList"]],
        }

    # ============================================================= the space

    @api(kind="query", linkAccess="read", description="the space of the account: its vaults, and what the service says of itself (its limits, what a public link may be, whether names are indexed)",
         result=returns("object", "{ vaultList: [Vault], describe: { limit, link, index } }"))
    @refusal_pass
    def spaceGet(self):
        return self.space.space_get()

    # ================================================================ vaults

    @api(kind="command", linkAccess="edit", description="a vault made, with the things every vault has: the topic Default, the topic Trash, the note Asset trash",
         params=[param("name", "string", "its name"), param("says", "string", "a line about it", default=None)], result=returns("object", "{ vault }"))
    @refusal_pass
    def vaultCreate(self, name, says=None):
        return self.space.vault_create(name, says)

    @api(kind="query", linkAccess="read", description="a vault: itself as a node (its settings), its relationships (the built-in ones and those made), the number of its last event",
         params=[VAULT_ID], result=returns("object", "{ vault, relList: [Node], seq }"))
    @refusal_pass
    def vaultGet(self, vaultId):
        return self.vault(vaultId).vault_get()

    @api(kind="command", linkAccess="edit", description="a new version of the vault: its name, a line about it, its settings (a patch: each key given replaces what it names)",
         params=[VAULT_ID, VERSION_BASE, param("name", "string", "its name", default=None), param("says", "string", "a line about it", default=None),
                 param("setting", "object", "{ trash?: { retainDay }, index?: { isOn }, compPickList?: [{ registryId, name, version }] }", default=None)],
         result=returns("object", "{ vault }"))
    @refusal_pass
    def vaultSet(self, vaultId, versionBase=None, name=None, says=None, setting=None):
        return self.vault(vaultId).vault_set(versionBase, name, says, setting)

    @api(kind="command", execution="async", description="a vault removed with everything of it: every node and its versions, the events, the texts of notes and the assets, the public links, the index. asked again, a removal cut short goes on",
         params=[VAULT_ID], result=returns("object", "{ vaultId, rowRemovedCount }"))
    @refusal_pass
    def vaultRemove(self, vaultId):
        return Space(self.env_make(JOB_BUDGET_SEC), self.context.service_id).vault_remove(vaultId, self.context.job_progress_set)

    # =============================================================== reading

    @api(kind="query", linkAccess="read", description="a node as it is now, or as one of its versions was; the text of a note when asked (a long one as an address instead)",
         params=[VAULT_ID, NODE_ID, param("version", "integer", "one of its versions; absent: HEAD", default=None), param("isTextIncluded", "boolean", "the text of a note with it", default=False)],
         result=returns("object", "{ node, text?, textUrl? }"))
    @refusal_pass
    def nodeGet(self, vaultId, nodeId, version=None, isTextIncluded=False):
        return self.vault(vaultId).node_get(nodeId, version, bool(isTextIncluded))

    @api(kind="query", linkAccess="read", description="nodes by their ids (those that are there), 100 at most",
         params=[VAULT_ID, param("nodeIdList", "array", "the ids")], result=returns("object", "{ nodeList }"))
    @refusal_pass
    def nodeListGet(self, vaultId, nodeIdList):
        return self.vault(vaultId).node_list_get(nodeIdList)

    @api(kind="query", linkAccess="read", description="what a node holds by one relationship, in order, a page at a time: each its edge and its node",
         params=[VAULT_ID, NODE_ID, param("relId", "string", "the relationship; absent: CONTAIN", default=None),
                 param("order", "any", "{ by: rank | time, isDescending }, or rank | time; absent: the order the node says", default=None), CURSOR, LIMIT],
         result=returns("object", "{ itemList: [{ edge, node }], cursor, order }"))
    @refusal_pass
    def childList(self, vaultId, nodeId, relId=None, order=None, cursor=None, limit=None):
        return self.vault(vaultId).child_list(nodeId, relId, order, cursor, limit)

    @api(kind="query", linkAccess="read", description="the edges of a node: those it states (outList) and those pointing at it (inList), each with the node at its other end",
         params=[VAULT_ID, NODE_ID, param("direction", "string", "out | in | both; absent: both", default=None)],
         result=returns("object", "{ outList: [{ edge, node }], inList: [{ edge, node }] }"))
    @refusal_pass
    def edgeList(self, vaultId, nodeId, direction=None):
        return self.vault(vaultId).edge_list(nodeId, direction)

    @api(kind="query", linkAccess="read", description="from the vault down to a node: what contains it, and what contains that",
         params=[VAULT_ID, NODE_ID], result=returns("object", "{ nodeList }"))
    @refusal_pass
    def pathGet(self, vaultId, nodeId):
        return self.vault(vaultId).path_get(nodeId)

    @api(kind="query", linkAccess="read", description="the topics below a node (the vault when none is named), as deep as asked; a topic at that depth has childList null: not read",
         params=[VAULT_ID, param("nodeId", "string", "a topic, or the vault; absent: the vault", default=None), param("depth", "integer", "how deep; absent: 2", default=None)],
         result=returns("object", "{ node, childList: [Tree] }"))
    @refusal_pass
    def treeGet(self, vaultId, nodeId=None, depth=None):
        return self.vault(vaultId).tree_get(nodeId, depth)

    @api(kind="query", linkAccess="read", description="the nodes around a node (the vault when none is named) and the edges among them, as far as asked, up to a number of nodes",
         params=[VAULT_ID, param("centerId", "string", "the node in the middle; absent: the vault", default=None), param("depth", "integer", "how many steps; absent: 2", default=None),
                 param("relIdList", "array", "the relationships followed; absent: all", default=None), param("kindList", "array", "the kinds shown; absent: vault and topic", default=None), LIMIT],
         result=returns("object", "{ nodeList, edgeList, isMore }"))
    @refusal_pass
    def graphGet(self, vaultId, centerId=None, depth=None, relIdList=None, kindList=None, limit=None):
        return self.vault(vaultId).graph_get(centerId, depth, relIdList, kindList, limit)

    @api(kind="query", linkAccess="read", description="topics and notes by any part of their names (the index service), each with where the text matched; while no index answers, by the beginning of their names (source table, with why)",
         params=[VAULT_ID, param("query", "string", "the text looked for"), param("kindList", "array", "topic, note; absent: both", default=None), LIMIT],
         result=returns("object", "{ hitList: [{ node, markList: [[from, to]] }], source: index | table, reason?, message? }"))
    @refusal_pass
    def nodeSearch(self, vaultId, query, kindList=None, limit=None):
        return self.vault(vaultId).node_search(query, kindList, limit)

    @api(kind="query", linkAccess="read", description="the nodes of a kind changed lately, the last first",
         params=[VAULT_ID, param("kind", "string", "topic | note | asset | rel; absent: note", default=None), LIMIT], result=returns("object", "{ nodeList }"))
    @refusal_pass
    def recentList(self, vaultId, kind=None, limit=None):
        return self.vault(vaultId).recent_list(kind, limit)

    @api(kind="query", linkAccess="read", description="the versions of a node, the newest first",
         params=[VAULT_ID, NODE_ID, CURSOR, LIMIT], result=returns("object", "{ versionList, cursor }"))
    @refusal_pass
    def versionList(self, vaultId, nodeId, cursor=None, limit=None):
        return self.vault(vaultId).version_list(nodeId, cursor, limit)

    @api(kind="query", linkAccess="read", description="the events of the vault (after a number: in their order, what a page asks to see what changed elsewhere; else the newest first), or of one node (the newest first)",
         params=[VAULT_ID, param("nodeId", "string", "the events of this node alone", default=None), param("seqAfter", "integer", "the events after this number", default=None), CURSOR, LIMIT],
         result=returns("object", "{ eventList, cursor, seq }"))
    @refusal_pass
    def eventList(self, vaultId, nodeId=None, seqAfter=None, cursor=None, limit=None):
        return self.vault(vaultId).event_list(nodeId, seqAfter, cursor, limit)

    @api(kind="query", linkAccess="read", description="a node as it was at an event, with the edges it stated then, each with the node at its other end as that was then",
         params=[VAULT_ID, NODE_ID, param("seq", "integer", "the number of the event")], result=returns("object", "{ node, outList: [{ edge, node }], seq }"))
    @refusal_pass
    def asOfGet(self, vaultId, nodeId, seq):
        return self.vault(vaultId).as_of_get(nodeId, seq)

    # ======================================================== changing nodes

    @api(kind="command", linkAccess="edit", description="a topic made in a container (a topic, or the vault when none is named)",
         params=[VAULT_ID, param("containerId", "string", "the topic it is made in; absent: the vault", default=None), param("name", "string", "its name"),
                 param("says", "string", "a line about it", default=None), param("order", "any", "how its things are ordered: { by: rank | time, isDescending }", default=None), META, DATA],
         result=returns("object", "{ node, edge }"))
    @refusal_pass
    def topicCreate(self, vaultId, name, containerId=None, says=None, order=None, meta=None, data=None):
        return self.vault(vaultId).topic_create(containerId, name, says, order, meta, data)

    @api(kind="command", linkAccess="edit", description="a note made in a topic (Default when none is named), with its first text",
         params=[VAULT_ID, param("topicId", "string", "the topic it is made in; absent: Default", default=None), param("name", "string", "its name"),
                 param("text", "string", "its text (MDX)", default=None), META, DATA],
         result=returns("object", "{ node, edge, referList }"))
    @refusal_pass
    def noteCreate(self, vaultId, name, topicId=None, text=None, meta=None, data=None):
        return self.vault(vaultId).note_create(topicId, name, text, meta, data)

    @api(kind="command", linkAccess="edit", description="a note saved for what differs (its text, its name, its metadata): the version it is at changed in place (one event nodeEdit), or the next version (isNewVersion); its REFER edges written from the text, assets taken out of it moved to the trash",
         params=[VAULT_ID, NOTE_ID, param("versionBase", "integer", "the version the change was made on"),
                 param("editBase", "integer", "the seqEdit of the note the change was made on: a save made since refuses it; absent: the version alone is checked", default=None),
                 param("isNewVersion", "boolean", "true: the next version; false (the default): the version it is at, changed in place", default=False),
                 param("text", "string", "its text; absent: kept", default=None),
                 param("name", "string", "its name; absent: kept", default=None), META, param("assetTrashList", "array", "assets of this note to move to the trash, 8 at most", default=None)],
         result=returns("object", "{ node, referList: [Edge], assetTrashedList: [Node] }"))
    @refusal_pass
    def noteSave(self, vaultId, noteId, versionBase, editBase=None, isNewVersion=False, text=None, name=None, meta=None, assetTrashList=None):
        return self.vault(vaultId).note_save(noteId, versionBase, text, name, meta, assetTrashList, isNewVersion, editBase)

    @api(kind="command", linkAccess="edit", description="a new version of a node for what differs: its name, its metadata, what its kind keeps (a topic: says, order, color; a relationship: nameInverse, says, srcKindList, dstKindList, color)",
         params=[VAULT_ID, NODE_ID, VERSION_BASE, param("name", "string", "its name; absent: kept", default=None), META, param("content", "object", "a patch of what its kind keeps", default=None)],
         result=returns("object", "{ node }"))
    @refusal_pass
    def nodeSet(self, vaultId, nodeId, versionBase=None, name=None, meta=None, content=None):
        return self.vault(vaultId).node_set(nodeId, versionBase, name, meta, content)

    @api(kind="command", linkAccess="edit", description="a node moved to another container: its CONTAIN edge ended there and stated here",
         params=[VAULT_ID, NODE_ID, param("containerId", "string", "where it goes"), DATA], result=returns("object", "{ node, edge }"))
    @refusal_pass
    def nodeMove(self, vaultId, nodeId, containerId, data=None):
        return self.vault(vaultId).node_move(nodeId, containerId, data)

    @api(kind="command", linkAccess="edit", description="a node moved to the trash (a note with its assets). a topic that holds something is refused, unless its things are to be moved to its container",
         params=[VAULT_ID, NODE_ID, param("isChildMovedUp", "boolean", "a topic: what it holds goes to its container first", default=False)],
         result=returns("object", "{ node, assetTrashedList }"))
    @refusal_pass
    def nodeRemove(self, vaultId, nodeId, isChildMovedUp=False):
        return self.vault(vaultId).node_remove(nodeId, bool(isChildMovedUp))

    @api(kind="command", linkAccess="edit", description="a node taken out of the trash: back where it lay, or where it is told to; a note takes back those of its assets still in the trash",
         params=[VAULT_ID, NODE_ID, param("containerId", "string", "where it goes; absent: where it lay", default=None)], result=returns("object", "{ node, edge }"))
    @refusal_pass
    def nodeRestore(self, vaultId, nodeId, containerId=None):
        return self.vault(vaultId).node_restore(nodeId, containerId)

    @api(kind="command", linkAccess="edit", description="a node of the trash removed for good: its versions, its objects, the edges pointing at it",
         params=[VAULT_ID, NODE_ID], result=returns("object", "{}"))
    @refusal_pass
    def nodePurge(self, vaultId, nodeId):
        return self.vault(vaultId).node_purge(nodeId)

    @api(kind="query", linkAccess="read", description="what is in the trash, the last removed first: topics, notes, relationships and assets as one list, with how long the vault keeps them",
         params=[VAULT_ID, CURSOR, LIMIT], result=returns("object", "{ itemList: [{ edge, node }], cursor, retainDay }"))
    @refusal_pass
    def trashList(self, vaultId, cursor=None, limit=None):
        return self.vault(vaultId).trash_list(cursor, limit)

    # ============================================== relationships and edges

    @api(kind="command", linkAccess="edit", description="a relationship made: a named kind of link between two nodes, with the name of its other direction and the kinds it joins",
         params=[VAULT_ID, param("name", "string", "its name, read from the source: is part of"), param("nameInverse", "string", "its name read from the target: has part", default=None),
                 param("says", "string", "a line about it", default=None), param("srcKindList", "array", "the kinds it may start at; absent: topic, note", default=None),
                 param("dstKindList", "array", "the kinds it may point at; absent: topic, note", default=None), param("color", "string", "its color in a graph", default=None)],
         result=returns("object", "{ node }"))
    @refusal_pass
    def relCreate(self, vaultId, name, nameInverse=None, says=None, srcKindList=None, dstKindList=None, color=None):
        return self.vault(vaultId).rel_create(name, nameInverse, says, srcKindList, dstKindList, color)

    @api(kind="command", linkAccess="edit", description="an edge stated: the source has this relationship to the target (COLLECT, or a relationship that was made; CONTAIN and REFER are refused)",
         params=[VAULT_ID] + EDGE_END_LIST + [DATA, BIND], result=returns("object", "{ edge }"))
    @refusal_pass
    def edgePut(self, vaultId, srcId, relId, dstId, data=None, bind=None):
        return self.vault(vaultId).edge_put(srcId, relId, dstId, data, bind)

    @api(kind="command", linkAccess="edit", description="the JSON of an edge changed (a patch: a key set to null is removed), or its binds; of a CONTAIN edge too (where a thing stands in its topic), never of a REFER edge",
         params=[VAULT_ID] + EDGE_END_LIST + [DATA, BIND], result=returns("object", "{ edge }"))
    @refusal_pass
    def edgeSet(self, vaultId, srcId, relId, dstId, data=None, bind=None):
        return self.vault(vaultId).edge_set(srcId, relId, dstId, data, bind)

    @api(kind="command", linkAccess="edit", description="an edge ended (CONTAIN and REFER are refused: a node is moved or removed, a text is saved)",
         params=[VAULT_ID] + EDGE_END_LIST, result=returns("object", "{}"))
    @refusal_pass
    def edgeEnd(self, vaultId, srcId, relId, dstId):
        return self.vault(vaultId).edge_end(srcId, relId, dstId)

    # ================================================================ assets

    @api(kind="command", linkAccess="edit", description="an asset announced for a note: answers where its bytes are PUT (with the headers to send). the asset is made when the upload is confirmed (assetCommit)",
         params=[VAULT_ID, NOTE_ID, param("name", "string", "its name: the name of the file"), param("mime", "string", "its type, as image/png"), param("size", "integer", "its bytes")],
         result=returns("object", "{ node (state pending), upload: { url, headerByName, expireMs } }"))
    @refusal_pass
    def assetCreate(self, vaultId, noteId, name, mime, size):
        return self.vault(vaultId).asset_create(noteId, name, mime, size)

    @api(kind="command", linkAccess="edit", description="the bytes of an announced asset are in the bucket: the asset is made, in its note",
         params=[VAULT_ID, param("assetId", "string", "the id assetCreate answered"), param("hash", "string", "the sha256 of its bytes, in hex", default=None),
                 param("width", "integer", "a picture: its width in pixels", default=None), param("height", "integer", "a picture: its height in pixels", default=None)],
         result=returns("object", "{ node }"))
    @refusal_pass
    def assetCommit(self, vaultId, assetId, hash=None, width=None, height=None):  # noqa: A002  the name of the parameter on the wire
        return self.vault(vaultId).asset_commit(assetId, hash, width, height)

    @api(kind="query", linkAccess="read", description="an address of the bytes of each asset named, for a while",
         params=[VAULT_ID, param("assetIdList", "array", "the ids, 100 at most")], result=returns("object", "{ urlById: { id: { url, expireMs, node } | { code, message } } }"))
    @refusal_pass
    def assetUrlGet(self, vaultId, assetIdList):
        return self.vault(vaultId).asset_url_get(assetIdList)

    @api(kind="command", linkAccess="edit", description="an asset in the trash taken over by a note, which becomes the note it belongs to",
         params=[VAULT_ID, param("assetId", "string", "the asset"), NOTE_ID], result=returns("object", "{ node, edge }"))
    @refusal_pass
    def assetCollect(self, vaultId, assetId, noteId):
        return self.vault(vaultId).asset_collect(assetId, noteId)

    # ============================================================ components

    @api(kind="query", scope="account", linkAccess="read", description="the component registries the account may read",
         result=returns("object", "{ registryList: [{ registryId, label, says, isWritable, packageCount }] }"))
    @refusal_pass
    def registryList(self):
        return self.registry.registry_list()

    @api(kind="query", scope="account", linkAccess="read", description="the packages of a registry: each at its newest version, with the versions it has",
         params=[param("registryId", "string", "the registry")], result=returns("object", "{ packageList: [Package] }"))
    @refusal_pass
    def registryPackageList(self, registryId):
        return self.registry.package_list(registryId)

    @property
    def registry(self):
        resource = self.context.resource
        return Registry(resource["table"], resource["bucket"], resource["config"], self.context.time_ms)

    @api(kind="query", linkAccess="read", description="the packages a vault picked: each its manifest and an address of each of its files; a pick whose package is gone says so (problem)",
         params=[VAULT_ID], result=returns("object", "{ packageList: [{ pick, package, fileUrlByName, problem? }] }"))
    @refusal_pass
    def vaultCompGet(self, vaultId):
        space = self.space
        return space.vault_comp_get(space.vault(vaultId))

    # ================================================================= index

    @api(kind="command", linkAccess="edit", description="the documents of a page of the topics and notes of a vault written into the index again; asked again with the cursor answered until it is empty",
         params=[VAULT_ID, CURSOR], result=returns("object", "{ count, cursor }"))
    @refusal_pass
    def indexSync(self, vaultId, cursor=None):
        vault = self.vault(vaultId)
        if vault.env.indexer is None:
            raise ServiceError(-4, "no index service is configured, or it is not reached", {"reason": "indexOff"})
        try:
            return vault.env.indexer.sync(vault, cursor)
        except ValueError as error:
            raise ServiceError(-1, str(error))

    # ========================================================== public links

    @api(kind="query", description="the public links of a note, and what a link of this service may be (its permissions, how long it may last)",
         params=[VAULT_ID, NOTE_ID], result=returns("object", "{ linkList, describe }"))
    @refusal_pass
    def linkList(self, vaultId, noteId):
        return self.space.link_list(vaultId, noteId, self.context.time_text)

    @api(kind="command", description="a public link of a note issued: whoever holds it opens that note without an account, reading it, and editing it when the link gives edit",
         params=[VAULT_ID, NOTE_ID, param("expire", "any", EXPIRE_SAYS), param("note", "string", "a note of its owner about it", default=""),
                 param("permissionList", "array", "read, edit; absent: read", default=None)],
         result=returns("object", "{ link }: with key ({serviceId}.{token}), what the address of the link carries"))
    @refusal_pass
    def linkCreate(self, vaultId, noteId, expire, note="", permissionList=None):
        return self.space.link_create(vaultId, noteId, expire, note, permissionList, self.context.time_text)

    @api(kind="command", description="a public link changed: how long it lasts, its note, what it gives",
         params=[VAULT_ID, NOTE_ID, param("linkId", "string", "the link"), param("expire", "any", f"{EXPIRE_SAYS}; absent: kept", default=None),
                 param("note", "string", "absent: kept", default=None), param("permissionList", "array", "absent: kept", default=None)],
         result=returns("object", "{ link }"))
    @refusal_pass
    def linkSet(self, vaultId, noteId, linkId, expire=None, note=None, permissionList=None):
        return self.space.link_set(vaultId, noteId, linkId, expire, note, permissionList, self.context.time_text)

    @api(kind="command", description="a public link revoked: it opens nothing any more, at once",
         params=[VAULT_ID, NOTE_ID, param("linkId", "string", "the link")], result=returns("object", "{ link }"))
    @refusal_pass
    def linkRevoke(self, vaultId, noteId, linkId):
        return self.space.link_revoke(vaultId, noteId, linkId, self.context.time_text)

    @api(kind="command", description="a public link forgotten",
         params=[VAULT_ID, NOTE_ID, param("linkId", "string", "the link")], result=returns("object", "{}"))
    @refusal_pass
    def linkRemove(self, vaultId, noteId, linkId):
        return self.space.link_remove(vaultId, noteId, linkId)

    @api(kind="query", callerKindList=["public"], description="an api asked by whoever holds a public link, for the note of the link: nodeGet, vaultCompGet, assetUrlGet, nodeListGet; noteSave, assetCreate, assetCommit when the link gives edit",
         params=[param("token", "string", "the token of the link"), param("api", "string", "the api asked"), param("params", "object", "its parameters", default=None)],
         result=returns("any", "what the api answers"))
    @refusal_pass
    def linkCall(self, token, api, params=None):  # noqa: A002
        return self.space.link_call(token, api, params, self.context.time_text)


def service_class_build(index_infra="", is_index_required=False):
    """the class of the script for one index service: its declaration names the infra
    service it relies on ("" for none: names are then found by their beginning alone)."""
    index_infra = str(index_infra or "")
    expose = dict(NoteService.expose)
    expose["dependencyList"] = [{"name": index_infra, "isRequired": bool(is_index_required), "onUnavailable": "report"}] if index_infra else []
    return type("NoteService", (NoteService,), {"expose": expose, "INDEX_INFRA": index_infra, "__module__": NoteService.__module__})
