# a space of web-note: everything one account has here: its vaults, and the public links of
# their notes. also what is of no account: the sweep of the deployment, the registry as
# whoever operates the deployment writes it, and everything removed when the template ends.
# the design: @cloud/doc/web-note.md, @cloud/doc/web-note-data.md.
#
#   Vault    one vault (note_vault.py: how it is written and read; note_edit.py: its changes;
#            note_trash.py: its trash), with what removes it whole
#   Space    the vaults of an instance; links; linkCall
#   manage_event(event, provider)   { kind: "web-note", op }: the sweep, the registry
#
# standalone: the standard library, public_link_util.py and the modules beside this one.

import hashlib
import time

from note_cloud import TableConflict
from note_edit import says_read
from note_protocol import (
    CODE_BAD,
    CODE_LIMIT,
    CODE_NOT_READY,
    CODE_REFUSED,
    EVENT_NODE_CREATE,
    EVENT_VAULT_CREATE,
    KIND_ASSET,
    KIND_NOTE,
    KIND_TOPIC,
    KIND_VAULT,
    LINK_PERMISSION_LIST,
    NAME_ASSET_TRASH_NOTE,
    NAME_DEFAULT_TOPIC,
    NAME_TRASH_TOPIC,
    ORDER_RANK,
    PERMISSION_EDIT,
    PERMISSION_READ,
    PK_SYS_VAULT,
    PENDING_UPLOAD,
    REASON_LINK_API_NOT_ALLOWED,
    REASON_LINK_READ_ONLY,
    REASON_LINK_TARGET,
    REASON_LINK_UNAVAILABLE,
    REASON_LINK_UNKNOWN,
    REASON_REMOVE_UNFINISHED,
    REL_CONTAIN,
    REL_REFER,
    ROLE_ASSET_TRASH,
    ROLE_DEFAULT,
    ROLE_TRASH,
    SK_CLOCK,
    SK_HEAD,
    SK_SPACE,
    SK_VAULT_PREFIX,
    STATE_LIVE,
    VAULT_STATE_REMOVING,
    head_index_set,
    name_key,
    pk_event,
    pk_node,
    pk_space,
    pk_vault,
    sk_pending,
    sk_vault,
)
from note_registry import Registry
from note_trash import DELETE_PAGE, VaultTrash
from note_vault import Env, NoteError, node_ref
from public_link_util import SK_LINK, LinkBook, LinkRefusal

EVENT_KIND_MANAGE = "web-note"
LINK_API_READ_LIST = ["nodeGet", "vaultCompGet", "assetUrlGet", "nodeListGet"]
LINK_API_EDIT_LIST = ["noteSave", "assetCreate", "assetCommit"]


class LinkDb:
    """the table as public_link_util.LinkBook asks it (query answers every row of a prefix)."""

    def __init__(self, table):
        self.table = table

    def get(self, pk, sk):
        return self.table.get(pk, sk)

    def query(self, pk, sk_prefix):
        return self.table.query_all(pk, sk_prefix=sk_prefix)

    def batch_put(self, row_list):
        self.table.batch_put(row_list)

    def batch_delete(self, key_list):
        self.table.batch_delete(key_list)


def link_scope(vault_id, note_id):
    return f"{vault_id}.{note_id}"


class Vault(VaultTrash):
    """one vault, whole."""

    def link_book(self):
        return LinkBook(LinkDb(self.table), LINK_PERMISSION_LIST, self.env.id_make, lambda: self.env.time_ms, self.env.limit("linkCountMax"))

    def link_remove_all(self, note_id=None):
        """the public links of a note of the vault, or of every note of it."""
        if note_id:
            self.link_book().remove_where(pk_space(self.service_id), link_scope(self.vault_id, note_id), lambda _row: True)
            return
        book = self.link_book()
        row_list = self.table.query_all(pk_space(self.service_id), sk_prefix=f"{SK_LINK}{self.vault_id}.")
        for scope in sorted({str(row["sk"])[len(SK_LINK):].split("#", 1)[0] for row in row_list}):
            book.remove_where(pk_space(self.service_id), scope, lambda _row: True)

    def remove_all(self, progress=None):
        """everything of the vault removed: the rows of every node its events name, its
        events, its objects, its links, its index, and its own row LAST, so a removal cut
        short finds the vault again and goes on. -> { vaultId, rowRemovedCount }"""
        row = self.vault_row
        if row.get("state") != VAULT_STATE_REMOVING:
            row = dict(row, state=VAULT_STATE_REMOVING)
            self.table.put(row)
            self._vault_row = row
        count = 0

        def unfinished():
            return NoteError(CODE_NOT_READY, "the vault holds much: part of it is removed, ask again to go on", {"reason": REASON_REMOVE_UNFINISHED, "rowRemovedCount": count})

        cursor = None
        while True:
            event_list, cursor = self.table.query(pk_event(self.vault_id), limit=DELETE_PAGE, cursor=cursor)
            for event in event_list:
                if event.get("type") not in (EVENT_NODE_CREATE, EVENT_VAULT_CREATE):
                    continue
                removed, is_done = self.partition_delete(pk_node(self.vault_id, (event.get("node") or {}).get("id") or ""))
                count += removed
                if not is_done or (removed and self.env.is_late()):
                    raise unfinished()
            if progress is not None:
                progress(0.5, f"{count} rows removed")
            if not cursor:
                break
        for pk in (pk_event(self.vault_id), pk_vault(self.vault_id)):
            removed, is_done = self.partition_delete(pk)
            count += removed
            if not is_done:
                raise unfinished()
        self.bucket.delete_prefix(f"note/{self.vault_id}/")
        self.bucket.delete_prefix(f"asset/{self.vault_id}/")
        self.link_remove_all()
        if self.env.indexer is not None:
            self.env.indexer.index_delete(self.vault_id)
        self.table.batch_delete([(PK_SYS_VAULT, self.vault_id), (pk_space(self.service_id), sk_vault(self.vault_id))])
        return {"vaultId": self.vault_id, "rowRemovedCount": count + 2}


class Space:
    """env: the Env of the call (note_vault.py). service_id: the instance."""

    def __init__(self, env, service_id):
        self.env = env
        self.table = env.table
        self.bucket = env.bucket
        self.service_id = service_id
        self.pk = pk_space(service_id)

    # --------------------------------------------------------------- the space

    def create(self, name=""):
        if self.table.get(self.pk, SK_SPACE) is None:
            self.table.put({"pk": self.pk, "sk": SK_SPACE, "serviceId": self.service_id, "name": name, "timeCreatedMs": self.env.time_ms})

    def remove(self):
        """everything of the space: its vaults with all they hold, its links, its own row."""
        for row in self.vault_row_list(is_removing_included=True):
            Vault(self.env, self.service_id, row["vaultId"], row).remove_all()
        while True:
            row_list, _cursor = self.table.query(self.pk, limit=DELETE_PAGE)
            if not row_list:
                return
            self.table.batch_delete([(row["pk"], row["sk"]) for row in row_list])

    def vault_row_list(self, is_removing_included=False):
        row_list = self.table.query_all(self.pk, sk_prefix=SK_VAULT_PREFIX)
        return [row for row in row_list if is_removing_included or row.get("state") != VAULT_STATE_REMOVING]

    def vault(self, vault_id, is_removing_allowed=False):
        return Vault(self.env, self.service_id, vault_id).open(is_removing_allowed)

    def describe(self):
        limit = self.env.config["limit"]
        return {
            "limit": {key: int(limit[key]) for key in ("vaultCountMax", "nameLengthMax", "metaSizeMax", "edgeDataSizeMax", "noteTextSizeMax", "assetSizeMax", "listLimitMax", "searchLimitMax", "nodeListCountMax")},
            "link": Vault(self.env, self.service_id, "").link_book().describe(),
            "index": {"infra": self.env.config["index"]["infra"], "isOn": self.env.indexer is not None},
        }

    def space_get(self):
        row_list = sorted(self.vault_row_list(), key=lambda row: (row.get("timeCreatedMs") or 0, row["vaultId"]))
        return {"vaultList": [Vault(self.env, self.service_id, row["vaultId"], row).vault_public() for row in row_list], "describe": self.describe()}

    # --------------------------------------------------------------- vaults

    def id_list_make(self, count):
        """ids that differ, none of them taken in the vault being made."""
        made = []
        while len(made) < count:
            one = self.env.id_make()
            if one not in made:
                made.append(one)
        return made

    def vault_create(self, name, says=None):
        """a vault with the things every vault has: the topic Default, the topic Trash, and in
        it the note Asset trash."""
        name = Vault(self.env, self.service_id, "").name_check(name)
        says = says_read(says)
        if len(self.vault_row_list(is_removing_included=True)) >= self.env.limit("vaultCountMax"):
            raise NoteError(CODE_LIMIT, f"a space holds {self.env.limit('vaultCountMax')} vaults at most", {"limit": "vaultCountMax"})
        for _attempt in range(4):
            vault_id, default_id, trash_id, asset_trash_id = self.id_list_make(4)
            clock = {"pk": pk_vault(vault_id), "sk": SK_CLOCK, "seq": 0, "rev": 0, "serviceId": self.service_id, "timeMs": self.env.time_ms}
            try:
                self.table.transact([{"op": "put", "row": clock, "cond": [("absent",)]}])
            except TableConflict:
                continue
            break
        else:
            raise NoteError(CODE_NOT_READY, "no id could be made for the vault: try again")
        vault_row = {
            "pk": self.pk, "sk": sk_vault(vault_id), "vaultId": vault_id, "name": name, "state": STATE_LIVE, "isIndexOn": True, "timeCreatedMs": self.env.time_ms,
            "builtin": {"defaultTopicId": default_id, "trashTopicId": trash_id, "assetTrashNoteId": asset_trash_id},
        }
        vault = Vault(self.env, self.service_id, vault_id, vault_row)

        def plan(writer):
            root = {
                "pk": pk_node(vault_id, vault_id), "sk": SK_HEAD, "vaultId": vault_id, "nodeId": vault_id, "kind": KIND_VAULT, "role": "",
                "name": name, "nameKey": name_key(name), "version": 1, "containerId": "", "state": STATE_LIVE, "meta": {},
                "content": {"says": says, "setting": vault.setting_default()},
                "timeCreatedMs": self.env.time_ms, "timeChangedMs": self.env.time_ms, "zoneMin": self.env.zone_min, "actor": dict(self.env.actor),
            }
            root["seq"] = writer.event(EVENT_VAULT_CREATE, {"node": node_ref(root), "name": name}, [("node", vault_id)])
            writer.put(head_index_set(root), cond=[("absent",)])
            writer.put(vault.version_row_build(root, ["name", "meta", "content"]))
            topic_content = {"says": "", "order": {"by": ORDER_RANK, "isDescending": False}, "color": ""}
            vault.node_create(writer, KIND_TOPIC, NAME_DEFAULT_TOPIC, {}, dict(topic_content, says="where a note goes when no topic is named"), root, role=ROLE_DEFAULT, node_id=default_id)
            trash, _edge = vault.node_create(writer, KIND_TOPIC, NAME_TRASH_TOPIC, {}, dict(topic_content, says="what was removed, kept for the retention of the vault"), root, role=ROLE_TRASH, node_id=trash_id)
            note_content = {"format": "mdx", "textKey": "", "size": 0, "hash": hashlib.sha256(b"").hexdigest(), "brief": ""}
            vault.node_create(writer, KIND_NOTE, NAME_ASSET_TRASH_NOTE, {}, note_content, trash, role=ROLE_ASSET_TRASH, node_id=asset_trash_id)
            writer.put(vault_row, cond=[("absent",)])
            writer.put({"pk": PK_SYS_VAULT, "sk": vault_id, "vaultId": vault_id, "serviceId": self.service_id, "timeCreatedMs": self.env.time_ms})
            return root

        root = vault.write(plan)
        return {"vault": vault.vault_public(root)}

    def vault_remove(self, vault_id, progress=None):
        return self.vault(vault_id, is_removing_allowed=True).remove_all(progress)

    # ----------------------------------------------------------- components

    def registry(self):
        return Registry(self.table, self.bucket, self.env.config, self.env.time_ms)

    def vault_comp_get(self, vault):
        root = vault.head_need(vault.vault_id, [KIND_VAULT])
        pick_list = (((root.get("content") or {}).get("setting") or {}).get("compPickList")) or []
        registry = self.registry()
        return {"packageList": [registry.pick_resolve(pick) for pick in pick_list]}

    # ---------------------------------------------------------- public links

    def link_answer(self, row, time_text):
        target = row.get("target") or {}
        return dict(Vault(self.env, self.service_id, "").link_book().link_public(row, time_text), key=f"{self.service_id}.{row['token']}", vaultId=target.get("vaultId") or "", noteId=target.get("noteId") or "")

    def link_note_need(self, vault_id, note_id):
        vault = self.vault(vault_id)
        note = vault.head_need(note_id, [KIND_NOTE], "note")
        if note.get("role"):
            raise NoteError(CODE_REFUSED, "the asset trash is shared by no link", {"reason": "builtin"})
        return vault, note

    def link_permission_arg(self, permission_list):
        """what a link gives: read always, and edit when asked."""
        if permission_list is None:
            return None
        if not isinstance(permission_list, list) or any(one not in (PERMISSION_READ, PERMISSION_EDIT) for one in permission_list):
            raise NoteError(CODE_BAD, f"permissionList names {PERMISSION_READ} and {PERMISSION_EDIT}")
        return [PERMISSION_READ] + ([PERMISSION_EDIT] if PERMISSION_EDIT in permission_list else [])

    def link_list(self, vault_id, note_id, time_text):
        vault, _note = self.link_note_need(vault_id, note_id)
        book = vault.link_book()
        return {"linkList": [self.link_answer(row, time_text) for row in book.row_list(self.pk, link_scope(vault_id, note_id))], "describe": book.describe()}

    def link_create(self, vault_id, note_id, expire, note, permission_list, time_text):
        vault, note_head = self.link_note_need(vault_id, note_id)
        if note_head.get("state") != STATE_LIVE:
            raise NoteError(CODE_REFUSED, "a note in the trash is shared by no new link", {"reason": "notLive"})
        row = vault.link_book().create(self.pk, link_scope(vault_id, note_id), {"vaultId": vault_id, "noteId": note_id}, self.link_permission_arg(permission_list) or [PERMISSION_READ], expire, note or "")
        return {"link": self.link_answer(row, time_text)}

    def link_set(self, vault_id, note_id, link_id, expire, note, permission_list, time_text):
        vault, _note = self.link_note_need(vault_id, note_id)
        return {"link": self.link_answer(vault.link_book().set(self.pk, link_scope(vault_id, note_id), link_id, self.link_permission_arg(permission_list), expire, note), time_text)}

    def link_revoke(self, vault_id, note_id, link_id, time_text):
        vault, _note = self.link_note_need(vault_id, note_id)
        return {"link": self.link_answer(vault.link_book().revoke(self.pk, link_scope(vault_id, note_id), link_id), time_text)}

    def link_remove(self, vault_id, note_id, link_id):
        vault, _note = self.link_note_need(vault_id, note_id)
        vault.link_book().remove(self.pk, link_scope(vault_id, note_id), link_id)
        return {}

    def link_call(self, token, api, params, time_text):
        """an api asked by whoever holds a link, for the note of the link: the vault and the
        note of the link are forced into what is asked."""
        params = params if isinstance(params, dict) else {}
        book = Vault(self.env, self.service_id, "").link_book()
        row = book.open(token)
        if row.get("pk") != self.pk:
            raise LinkRefusal(CODE_REFUSED, "this link is none: it was removed, or its address is mistyped", {"reason": REASON_LINK_UNKNOWN})
        target = row.get("target") or {}
        vault_id, note_id = target.get("vaultId") or "", target.get("noteId") or ""
        # what a link changes says the link, not an account
        env = Env(
            self.table, self.bucket, self.env.config, self.env.time_ms, self.env.zone_min,
            {"userId": "", "clientInstanceId": self.env.actor.get("clientInstanceId") or "", "linkId": row["linkId"]},
            self.env.id_make, self.env.indexer, self.env.deadline, self.env.log,
        )
        try:
            vault = Vault(env, self.service_id, vault_id).open()
            note = vault.head_need(note_id, [KIND_NOTE], "note")
        except NoteError:
            note = None
        if note is None or note.get("state") != STATE_LIVE:
            raise LinkRefusal(CODE_REFUSED, "the note this link opened is removed", {"reason": REASON_LINK_UNAVAILABLE})
        permission_list = list(row.get("permissionList") or [])
        is_editable = PERMISSION_EDIT in permission_list
        if api in LINK_API_EDIT_LIST and not is_editable:
            raise NoteError(CODE_REFUSED, "this link only reads", {"reason": REASON_LINK_READ_ONLY})
        if api == "nodeGet":
            answer = vault.node_get(note_id, params.get("version"), bool(params.get("isTextIncluded")))
            answer["access"] = dict(book.link_visitor(row, time_text), isEditable=is_editable)
            return answer
        if api == "vaultCompGet":
            return self.vault_comp_get(vault)
        if api in ("assetUrlGet", "nodeListGet"):
            out_list = vault.edge_out_row_list(note_id)
            if api == "assetUrlGet":
                allowed = {edge["dst"] for edge in out_list if edge["dstKind"] == KIND_ASSET and edge["rel"] in (REL_CONTAIN, REL_REFER)}
                return vault.asset_url_get(params.get("assetIdList"), is_allowed=lambda asset_id: asset_id in allowed)
            # the nodes the note names: their names, and nothing else of them
            allowed = {edge["dst"] for edge in out_list if edge["rel"] == REL_REFER} | {note.get("containerId")}
            id_list = params.get("nodeIdList")
            if not isinstance(id_list, list):
                raise NoteError(CODE_BAD, "nodeIdList is a list of ids")
            found = vault.node_list_get([node_id for node_id in id_list if node_id in allowed])["nodeList"]
            return {"nodeList": [{"nodeId": one["nodeId"], "kind": one["kind"], "name": one["name"], "state": one["state"]} for one in found]}
        if api == "noteSave":
            return vault.note_save(
                note_id, params.get("versionBase"), params.get("text"), params.get("name"), params.get("meta"), params.get("assetTrashList"),
                params.get("isNewVersion", False), params.get("editBase"),
            )
        if api == "assetCreate":
            return vault.asset_create(note_id, params.get("name"), params.get("mime"), params.get("size"))
        if api == "assetCommit":
            asset_id = params.get("assetId")
            pending = self.table.get(pk_vault(vault_id), sk_pending(asset_id, PENDING_UPLOAD)) if isinstance(asset_id, str) and asset_id else None
            held = vault.head_get(asset_id) if pending is None else None
            if (pending or {}).get("noteId") != note_id and (held or {}).get("containerId") != note_id:
                raise NoteError(CODE_REFUSED, "this asset is not of the note of the link", {"reason": REASON_LINK_TARGET})
            return vault.asset_commit(asset_id, params.get("hash"), params.get("width"), params.get("height"))
        raise NoteError(CODE_REFUSED, f"a link does not ask {api}", {"reason": REASON_LINK_API_NOT_ALLOWED})


# ------------------------------------------------------ what is of no account


def env_plain_make(resource, time_ms, deadline=None, reason_actor="sweep"):
    """the Env of work nobody asked by a call: the sweep of the deployment."""
    from id_util import id_ms48_generate

    return Env(
        resource["table"], resource["bucket"], resource["config"], time_ms, 0, {"userId": "", "clientInstanceId": "", "system": reason_actor},
        id_ms48_generate, None, deadline, lambda level, message: print(f"[{level}] {message}"),
    )


def sweep_all(resource, time_ms, deadline=None):
    """the sweep of the deployment: every vault of every space: the work requests left
    finished, uploads never confirmed forgotten, the trash emptied of what is older than
    the retention of its vault; a vault whose removal was cut short removed."""
    env = env_plain_make(resource, time_ms, deadline)
    said = {"vaultCount": 0, "purgedCount": 0, "uploadForgottenCount": 0, "pendingCount": 0, "vaultRemovedCount": 0, "isFinished": True}
    for row in resource["table"].query_all(PK_SYS_VAULT):
        if env.is_late():
            said["isFinished"] = False
            break
        vault = Vault(env, row.get("serviceId") or "", row["vaultId"])
        try:
            vault_row = vault.vault_row
        except NoteError:
            # a vault no space names: what is left of it goes
            resource["table"].delete(PK_SYS_VAULT, row["vaultId"])
            continue
        said["vaultCount"] += 1
        try:
            if vault_row.get("state") == VAULT_STATE_REMOVING:
                vault.remove_all()
                said["vaultRemovedCount"] += 1
                continue
            one = vault.sweep()
            for key in ("purgedCount", "uploadForgottenCount", "pendingCount"):
                said[key] += one[key]
        except NoteError as error:
            print(f"[warn] the vault {row['vaultId']} was not swept: {error.message}")
            said["isFinished"] = False
    return said


def manage_event(event, provider):
    """an event of whoever runs the backend, or of the schedule of the deployment:
    { kind: "web-note", op, ... } -> { code, message?, data? }; None for an event that is
    none of these.

      sweep                      the daily job (sweep_all)
      registryPackagePut         { registryId, manifest }       -> { uploadByName, expireMs }
      registryPackageCommit      { registryId, name, version }  -> { package }
      registryPackageWithdraw    { registryId, name, version }  -> { package }
      registryPackageList        { registryId }                 -> { packageList }
      vaultList                  the vaults of the deployment: [{ vaultId, serviceId }]"""
    if not isinstance(event, dict) or event.get("kind") != EVENT_KIND_MANAGE:
        return None
    resource = provider.resource_get()
    time_ms = provider.time_ms_get()
    op = event.get("op")
    try:
        if op == "sweep":
            budget_sec = float(event.get("budgetSec") or resource["config"].get("sweepBudgetSec") or 240)
            said = sweep_all(resource, time_ms, time.monotonic() + budget_sec)
            print(f"sweep: {said}")
            return {"code": 0, "data": said}
        registry = Registry(resource["table"], resource["bucket"], resource["config"], time_ms)
        if op == "registryPackagePut":
            return {"code": 0, "data": registry.package_put(event.get("registryId"), event.get("manifest"))}
        if op == "registryPackageCommit":
            return {"code": 0, "data": registry.package_commit(event.get("registryId"), event.get("name"), event.get("version"))}
        if op == "registryPackageWithdraw":
            return {"code": 0, "data": registry.package_withdraw(event.get("registryId"), event.get("name"), event.get("version"))}
        if op == "registryPackageList":
            return {"code": 0, "data": registry.package_list(event.get("registryId"))}
        if op == "vaultList":
            return {"code": 0, "data": {"vaultList": [{"vaultId": row["vaultId"], "serviceId": row.get("serviceId") or ""} for row in resource["table"].query_all(PK_SYS_VAULT)]}}
    except NoteError as error:
        answer = {"code": error.code, "message": error.message}
        if error.data is not None:
            answer["data"] = error.data
        return answer
    return {"code": CODE_BAD, "message": f"no such op: {op}"}


def space_all_remove(resource):
    """everything the service keeps of every space (its template is being terminated): every
    row but those of the registries, the texts of notes and the assets. -> how many rows."""
    table, bucket = resource["table"], resource["bucket"]
    count, cursor = 0, None
    while True:
        key_list, cursor = table.key_scan(limit=500, cursor=cursor)
        gone_list = [key for key in key_list if not str(key[0]).startswith("r#")]
        if gone_list:
            table.batch_delete(gone_list)
            count += len(gone_list)
        if not cursor:
            break
    bucket.delete_prefix("note/")
    bucket.delete_prefix("asset/")
    return count
