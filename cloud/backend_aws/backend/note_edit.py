# the changes of a vault a person makes: topics, notes and their text, versions,
# relationships and edges, assets. each is one plan handed to the write procedure
# (note_vault.py: VaultCore.write), so each is one transaction with its events.
# the design: @cloud/doc/web-note-data.md#the-apis-of-the-template-web-note.
#
# standalone: the standard library and the modules beside this one.

import re

from note_protocol import (
    CODE_BAD,
    CODE_CONFLICT,
    CODE_LIMIT,
    CODE_NOT_FOUND,
    CODE_NOT_READY,
    CODE_REFUSED,
    CONTAIN_KIND_DICT,
    EVENT_EDGE_SET,
    KIND_ASSET,
    KIND_NOTE,
    KIND_REL,
    KIND_TOPIC,
    KIND_VAULT,
    ORDER_RANK,
    PENDING_REFER,
    PENDING_UPLOAD,
    REASON_BUILTIN,
    REASON_EXISTS,
    REASON_KIND,
    REASON_LOOP,
    REASON_NOT_LIVE,
    REASON_NOT_UPLOADED,
    REASON_REL_RESERVED,
    REASON_SIZE_DIFFERS,
    REASON_TEXT,
    REASON_VERSION_CHANGED,
    REFER_KIND_LIST,
    REL_BUILTIN_LIST,
    REL_CONTAIN,
    REL_KIND_ALLOWED_LIST,
    REL_KIND_DEFAULT_LIST,
    REL_REFER,
    ROLE_ASSET_TRASH,
    ROLE_TRASH,
    STATE_LIVE,
    STATE_PENDING,
    asset_key,
    edge_index_set,
    edge_public,
    node_public,
    note_key,
    note_key_of_version_is,
    pk_node,
    pk_space,
    pk_vault,
    refer_scan,
    rel_builtin_node,
    sk_edge_prefix,
    sk_pending,
    sk_vault,
    text_brief,
)
from note_vault import ROOM_STEP, NoteError, VaultRead, node_ref, text_pack, text_unpack

SAYS_LENGTH_MAX = 2000
COLOR_REGEX = re.compile(r"^(#[0-9a-fA-F]{3,8}|[a-z]{1,20})?$")
MIME_REGEX = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.+-]{0,60}/[A-Za-z0-9][A-Za-z0-9.+-]{0,60}$")
HASH_REGEX = re.compile(r"^[0-9a-f]{64}$")
PICK_NAME_REGEX = re.compile(r"^[a-z][a-z0-9-]{0,39}$")
PICK_VERSION_REGEX = re.compile(r"^(latest|\d{1,6}\.\d{1,6}\.\d{1,6})$")
PICK_COUNT_MAX = 50
RETAIN_DAY_MAX = 3650
# how many assets one save takes out of a note: each is a move of its own in the transaction of the save
ASSET_TRASH_COUNT_MAX = 8
TEXT_TYPE = "text/markdown; charset=utf-8"


def says_read(value, held=""):
    if value is None:
        return held
    if not isinstance(value, str) or len(value) > SAYS_LENGTH_MAX:
        raise NoteError(CODE_BAD, f"says is a text of {SAYS_LENGTH_MAX} characters at most")
    return value


def color_read(value, held=""):
    if value is None:
        return held
    if not isinstance(value, str) or not COLOR_REGEX.match(value):
        raise NoteError(CODE_BAD, "color is a color as css writes it: #rrggbb, or a name")
    return value


class VaultEdit(VaultRead):

    # --------------------------------------------------- what a kind keeps

    def topic_content_build(self, held, patch):
        held = held or {}
        patch = patch or {}
        if not isinstance(patch, dict):
            raise NoteError(CODE_BAD, "content is an object")
        order = held.get("order") or {"by": ORDER_RANK, "isDescending": False}
        if patch.get("order") is not None:
            order = self.order_read(patch["order"], {})
        return {"says": says_read(patch.get("says"), held.get("says") or ""), "order": order, "color": color_read(patch.get("color"), held.get("color") or "")}

    def kind_list_read(self, value, held, what):
        if value is None:
            return list(held)
        if not isinstance(value, list) or not value or any(kind not in REL_KIND_ALLOWED_LIST for kind in value):
            raise NoteError(CODE_BAD, f"{what} names some of {', '.join(REL_KIND_ALLOWED_LIST)}")
        return list(dict.fromkeys(value))

    def rel_content_build(self, held, patch):
        held = held or {}
        patch = patch or {}
        if not isinstance(patch, dict):
            raise NoteError(CODE_BAD, "content is an object")
        name_inverse = held.get("nameInverse") or ""
        if patch.get("nameInverse") is not None:
            name_inverse = self.name_check(patch["nameInverse"], "nameInverse") if patch["nameInverse"] != "" else ""
        return {
            "nameInverse": name_inverse, "says": says_read(patch.get("says"), held.get("says") or ""),
            "srcKindList": self.kind_list_read(patch.get("srcKindList"), held.get("srcKindList") or REL_KIND_DEFAULT_LIST, "srcKindList"),
            "dstKindList": self.kind_list_read(patch.get("dstKindList"), held.get("dstKindList") or REL_KIND_DEFAULT_LIST, "dstKindList"),
            "color": color_read(patch.get("color"), held.get("color") or ""), "isBuiltin": False,
        }

    def setting_default(self):
        return {"trash": {"retainDay": int(self.env.config["trash"]["retainDayDefault"])}, "index": {"isOn": True}, "compPickList": []}

    def setting_build(self, held, patch):
        """the settings of a vault, a patch laid over those held: each key given replaces what it names."""
        setting = dict(self.setting_default(), **(held or {}))
        if patch is None:
            return setting
        if not isinstance(patch, dict) or any(key not in ("trash", "index", "compPickList") for key in patch):
            raise NoteError(CODE_BAD, "setting is { trash?: { retainDay }, index?: { isOn }, compPickList?: [{ registryId, name, version }] }")
        if patch.get("trash") is not None:
            retain = (patch["trash"] or {}).get("retainDay") if isinstance(patch["trash"], dict) else None
            if isinstance(retain, bool) or not isinstance(retain, int) or not 1 <= retain <= RETAIN_DAY_MAX:
                raise NoteError(CODE_BAD, f"setting.trash.retainDay is a number of days, 1 to {RETAIN_DAY_MAX}")
            setting["trash"] = {"retainDay": retain}
        if patch.get("index") is not None:
            if not isinstance(patch["index"], dict) or not isinstance(patch["index"].get("isOn"), bool):
                raise NoteError(CODE_BAD, "setting.index is { isOn }")
            setting["index"] = {"isOn": patch["index"]["isOn"]}
        if patch.get("compPickList") is not None:
            pick_list = patch["compPickList"]
            if not isinstance(pick_list, list) or len(pick_list) > PICK_COUNT_MAX:
                raise NoteError(CODE_BAD, f"setting.compPickList is a list of {PICK_COUNT_MAX} picks at most")
            cleaned = []
            for pick in pick_list:
                if (
                    not isinstance(pick, dict) or not PICK_NAME_REGEX.match(str(pick.get("registryId") or ""))
                    or not PICK_NAME_REGEX.match(str(pick.get("name") or "")) or not PICK_VERSION_REGEX.match(str(pick.get("version") or "latest"))
                ):
                    raise NoteError(CODE_BAD, "a pick is { registryId, name, version }: version a number as 1.2.0, or latest")
                one = {"registryId": pick["registryId"], "name": pick["name"], "version": str(pick.get("version") or "latest")}
                if any(held_one["registryId"] == one["registryId"] and held_one["name"] == one["name"] for held_one in cleaned):
                    raise NoteError(CODE_BAD, f"the package {one['name']} is picked twice")
                cleaned.append(one)
            setting["compPickList"] = cleaned
        return setting

    def version_base_check(self, head, version_base, is_required=False, edit_base=None):
        """the version (and, when given, the last change: editBase, the seqEdit a page read) a
        change was made on is the one the node is at, else -2 versionChanged with the node as it
        is now."""
        if version_base is None and not is_required:
            return
        if isinstance(version_base, bool) or not isinstance(version_base, int):
            raise NoteError(CODE_BAD, "versionBase is the version the change was made on")
        if edit_base is not None and (isinstance(edit_base, bool) or not isinstance(edit_base, int)):
            raise NoteError(CODE_BAD, "editBase is the event of the last change the change was made on (seqEdit of the node)")
        seq_edit = int(head.get("seqEdit") or head.get("seq") or 0)
        if int(head["version"]) != version_base or (edit_base is not None and seq_edit != edit_base):
            raise NoteError(
                CODE_CONFLICT, f"\"{head['name']}\" was changed since: it is at version {head['version']}, changed at event {seq_edit}",
                {"reason": REASON_VERSION_CHANGED, "node": node_public(head)},
            )

    def holder_refuse(self, head, what):
        if head.get("role") in (ROLE_TRASH, ROLE_ASSET_TRASH):
            raise NoteError(CODE_REFUSED, f"{what} the trash: remove it instead", {"reason": REASON_NOT_LIVE})

    def builtin_refuse(self, head, what):
        if head["kind"] == KIND_VAULT or head["nodeId"] in REL_BUILTIN_LIST or head.get("role"):
            raise NoteError(CODE_REFUSED, f"\"{head['name']}\" is part of every vault: it is not {what}", {"reason": REASON_BUILTIN})

    # ------------------------------------------------------------ the vault

    def vault_public(self, head=None):
        row = self.vault_row
        head = head or self.head_get(self.vault_id)
        return {
            "vaultId": self.vault_id, "name": (head or {}).get("name") or row.get("name") or "", "state": row.get("state") or STATE_LIVE,
            "timeCreatedMs": row.get("timeCreatedMs") or 0, "builtin": dict(row.get("builtin") or {}), "node": node_public(head),
        }

    def vault_get(self):
        return {"vault": self.vault_public(), "relList": [node_public(one) for one in self.rel_list()], "seq": self.seq_get()}

    def vault_set(self, version_base=None, name=None, says=None, setting=None):
        name = self.name_check(name) if name is not None else None

        def plan(writer):
            head = writer.head_need(self.vault_id, [KIND_VAULT])
            self.version_base_check(head, version_base)
            held = head.get("content") or {}
            content = {"says": says_read(says, held.get("says") or ""), "setting": self.setting_build(held.get("setting"), setting)}
            head_new = self.node_version(writer, head, name, None, content)
            row = writer.get(pk_space(self.service_id), sk_vault(self.vault_id))
            is_index_on = bool(content["setting"]["index"]["isOn"])
            if row is not None and (row.get("name") != head_new["name"] or bool(row.get("isIndexOn", True)) != is_index_on):
                # what lists the vaults of the space says its name too
                row.update({"name": head_new["name"], "isIndexOn": is_index_on})
                writer.put(row)
                self._vault_row = None
            return head_new

        head = self.write(plan)
        return {"vault": self.vault_public(head)}

    # --------------------------------------------------------------- topics

    def topic_create(self, container_id=None, name=None, says=None, order=None, meta=None, data=None):
        name = self.name_check(name)
        meta = self.meta_check(meta)
        data = self.data_check(data)
        content = self.topic_content_build({}, {"says": says, "order": order})

        def plan(writer):
            container = writer.head_need(container_id or self.vault_id, [KIND_VAULT, KIND_TOPIC], what="container")
            self.holder_refuse(container, "nothing is made in")
            return self.node_create(writer, KIND_TOPIC, name, meta, content, container, data)

        head, edge = self.write(plan)
        return {"node": node_public(head), "edge": edge_public(edge)}

    # ---------------------------------------------------------------- notes

    def text_check(self, text):
        if not isinstance(text, str):
            raise NoteError(CODE_BAD, "text is a text")
        packed, size, digest = text_pack(text)
        if size > self.env.limit("noteTextSizeMax"):
            raise NoteError(CODE_LIMIT, f"the text of a note holds {self.env.limit('noteTextSizeMax')} bytes at most", {"limit": "noteTextSizeMax"})
        return packed, size, digest

    def note_content_put(self, node_id, version, text, packed, size, digest, is_in_place=False):
        """the text of a version put in the bucket, under the number of the version to be made, or
        (is_in_place) of the version it is at, named by its hash: the text the version held stays
        whole until the save is written -> what the version keeps of it."""
        key = note_key(self.vault_id, node_id, version, digest[:16] if is_in_place else "")
        self.bucket.put(key, packed, TEXT_TYPE, "gzip")
        return {"format": "mdx", "textKey": key, "size": size, "hash": digest, "brief": text_brief(text)}

    def note_create(self, topic_id=None, name=None, text=None, meta=None, data=None):
        name = self.name_check(name)
        meta = self.meta_check(meta)
        data = self.data_check(data)
        text = "" if text is None else text
        packed, size, digest = self.text_check(text)
        id_box = [self.env.id_make()]

        def plan(writer):
            topic = writer.head_need(topic_id or self.builtin.get("defaultTopicId"), [KIND_TOPIC], what="topic")
            self.holder_refuse(topic, "nothing is made in")
            if writer.head(id_box[0]) is not None:
                id_box[0] = self.env.id_make()
            content = self.note_content_put(id_box[0], 1, text, packed, size, digest)
            head, edge = self.node_create(writer, KIND_NOTE, name, meta, content, topic, data, node_id=id_box[0])
            refer_list = self.refer_apply(writer, head, text)
            return head, edge, refer_list

        head, edge, refer_list = self.write(plan)
        self.pending_run(head["nodeId"], PENDING_REFER)
        return {"node": node_public(head), "edge": edge_public(edge), "referList": [edge_public(row) for row in refer_list]}

    def note_save(self, note_id, version_base, text=None, name=None, meta=None, asset_trash_list=None, is_new_version=False, edit_base=None):
        """a note saved: by default the version it is at, changed in place (one event); with
        is_new_version, the next version. edit_base: the seqEdit the page read, so a save in
        place over another one made since is refused."""
        name = self.name_check(name) if name is not None else None
        meta = self.meta_check(meta) if meta is not None else None
        packed = None
        if text is not None:
            packed, size, digest = self.text_check(text)
        asset_trash_list = asset_trash_list or []
        if not isinstance(asset_trash_list, list) or any(not isinstance(one, str) for one in asset_trash_list):
            raise NoteError(CODE_BAD, "assetTrashList is a list of the ids of assets")
        if len(asset_trash_list) > ASSET_TRASH_COUNT_MAX:
            raise NoteError(CODE_LIMIT, f"one save takes {ASSET_TRASH_COUNT_MAX} assets out of a note at most: save again for the others", {"limit": "assetTrashCountMax"})
        if not isinstance(is_new_version, bool):
            raise NoteError(CODE_BAD, "isNewVersion is true or false")
        key_before_box = [""]

        def plan(writer):
            head = writer.head_need(note_id, [KIND_NOTE], what="note")
            if head.get("role"):
                self.builtin_refuse(head, "written")
            self.version_base_check(head, version_base, is_required=True, edit_base=edit_base)
            content = None
            if packed is not None and digest != (head.get("content") or {}).get("hash"):
                if is_new_version:
                    content = self.note_content_put(note_id, int(head["version"]) + 1, text, packed, size, digest)
                else:
                    content = self.note_content_put(note_id, int(head["version"]), text, packed, size, digest, is_in_place=True)
            key_before_box[0] = (head.get("content") or {}).get("textKey") or ""
            head_new = (self.node_version if is_new_version else self.node_edit)(writer, head, name, meta, content)
            trashed_list = []
            for asset_id in dict.fromkeys(asset_trash_list):
                asset = writer.head_need(asset_id, [KIND_ASSET], what="asset")
                if asset["containerId"] != note_id:
                    raise NoteError(CODE_REFUSED, f"the asset \"{asset['name']}\" does not belong to this note", {"reason": REASON_KIND})
                trashed_list.append(self.trash_put(writer, asset)[0])
            refer_list = self.refer_apply(writer, head_new, text) if packed is not None else self.edge_out_row_list(note_id, REL_REFER)
            return head_new, refer_list, trashed_list

        head, refer_list, trashed_list = self.write(plan)
        # a text replaced in place: its object, when it was this version's own (a version made by a
        # change of its name alone holds the text of the version before it, which keeps it)
        key_before, key_now = key_before_box[0], (head.get("content") or {}).get("textKey") or ""
        if not is_new_version and key_before and key_before != key_now and note_key_of_version_is(key_before, self.vault_id, note_id, int(head["version"])):
            self.bucket.delete(key_before)
        if self.pending_run(note_id, PENDING_REFER):
            refer_list = self.edge_out_row_list(note_id, REL_REFER)
        return {"node": node_public(head), "referList": [edge_public(row) for row in refer_list], "assetTrashedList": [node_public(one) for one in trashed_list]}

    def note_text_get(self, head):
        key = (head.get("content") or {}).get("textKey")
        return text_unpack(self.bucket.get(key)) or "" if key else ""

    def refer_apply(self, writer, note_head, text=None):
        """the REFER edges of a note made what its text says: an edge for every node of the
        vault the text names, none for what it no longer names. as many as fit in this
        write; when some are left, a row of the vault says so and pending_run goes on.
        -> the REFER edges the note holds after this write."""
        note_id = note_head["nodeId"]
        if text is None:
            text = self.note_text_get(note_head)
        named = {node_id: one for node_id, one in refer_scan(text).items() if node_id != note_id}
        head_by_id = self.head_dict_get(named)
        wanted = {node_id: one for node_id, one in named.items() if node_id in head_by_id and head_by_id[node_id]["kind"] == one["kind"] and one["kind"] in REFER_KIND_LIST}
        held_by_id = {row["dst"]: row for row in self.table.query_all(pk_node(self.vault_id, note_id), sk_prefix=sk_edge_prefix(REL_REFER))}
        rel = rel_builtin_node(self.vault_id, REL_REFER)
        is_left = False
        for node_id, one in wanted.items():
            row = held_by_id.get(node_id)
            if row is None:
                if writer.room() < ROOM_STEP:
                    is_left = True
                    continue
                held_by_id[node_id] = self.edge_state(writer, note_head, rel, head_by_id[node_id], {"count": one["count"]}, reason=REASON_TEXT)
            elif int((row.get("data") or {}).get("count") or 0) != one["count"]:
                if writer.room() < ROOM_STEP:
                    is_left = True
                    continue
                row["data"] = dict(row.get("data") or {}, count=one["count"])
                writer.put(edge_index_set(row, self.vault_id))
        for node_id in [node_id for node_id in held_by_id if node_id not in wanted]:
            if writer.room() < ROOM_STEP:
                is_left = True
                continue
            self.edge_stop(writer, held_by_id.pop(node_id), REASON_TEXT)
        self.pending_set(writer, note_id, PENDING_REFER, is_left)
        return list(held_by_id.values())

    def pending_set(self, writer, node_id, kind, is_left, more=None):
        """the row that says work is left on a node: there while some is, gone when none is."""
        key = (pk_vault(self.vault_id), sk_pending(node_id, kind))
        held = writer.get(*key)
        if is_left and held is None:
            writer.put(dict({"pk": key[0], "sk": key[1], "nodeId": node_id, "kind": kind, "timeMs": self.env.time_ms}, **(more or {})))
        elif not is_left and held is not None:
            writer.delete(*key)

    # ------------------------------------------------------------- versions

    def node_set(self, node_id, version_base=None, name=None, meta=None, content=None):
        name = self.name_check(name) if name is not None else None
        meta = self.meta_check(meta) if meta is not None else None

        def plan(writer):
            head = writer.head_need(node_id)
            self.version_base_check(head, version_base)
            if head["kind"] == KIND_VAULT:
                raise NoteError(CODE_REFUSED, "the vault itself is changed by vaultSet", {"reason": REASON_KIND})
            if head["nodeId"] in REL_BUILTIN_LIST or head.get("role") in (ROLE_TRASH, ROLE_ASSET_TRASH):
                self.builtin_refuse(head, "changed")
            content_new = None
            if content is not None:
                if head["kind"] == KIND_TOPIC:
                    content_new = self.topic_content_build(head.get("content"), content)
                elif head["kind"] == KIND_REL:
                    content_new = self.rel_content_build(head.get("content"), content)
                else:
                    raise NoteError(CODE_BAD, f"what a {head['kind']} keeps is not changed here: the text of a note by noteSave, the bytes of an asset by a new asset")
            return self.node_version(writer, head, name, meta, content_new)

        return {"node": node_public(self.write(plan))}

    # --------------------------------------------------------------- moving

    def loop_check(self, writer, head, target):
        """a topic never goes into itself or into something it contains."""
        seen, walk = set(), target
        while walk is not None:
            if walk["nodeId"] == head["nodeId"]:
                raise NoteError(CODE_REFUSED, f"\"{target['name']}\" is in \"{head['name']}\": a topic does not go into what it contains", {"reason": REASON_LOOP})
            if walk["nodeId"] in seen or not walk.get("containerId"):
                return
            seen.add(walk["nodeId"])
            walk = writer.head(walk["containerId"])

    def contain_kind_check(self, container, head):
        if head["kind"] not in CONTAIN_KIND_DICT.get(container["kind"], []):
            raise NoteError(CODE_REFUSED, f"a {container['kind']} does not contain a {head['kind']}", {"reason": REASON_KIND})

    def node_move(self, node_id, container_id, data=None):
        data = self.data_check(data)

        def plan(writer):
            head = writer.head_need(node_id, [KIND_TOPIC, KIND_NOTE, KIND_ASSET])
            self.builtin_refuse(head, "moved")
            target = writer.head_need(container_id, what="container")
            self.holder_refuse(target, "nothing is moved into")
            self.contain_kind_check(target, head)
            self.loop_check(writer, head, target)
            if target["nodeId"] == head["containerId"]:
                # it is there already: its edge as it is, with what is given laid over its JSON
                edge = writer.edge(head["containerId"], REL_CONTAIN, node_id)
                return head, edge
            return self.contain_move(writer, head, target, data)

        head, edge = self.write(plan)
        return {"node": node_public(head), "edge": edge_public(edge)}

    # ------------------------------------------------ relationships and edges

    def rel_create(self, name, name_inverse=None, says=None, src_kind_list=None, dst_kind_list=None, color=None):
        name = self.name_check(name)
        content = self.rel_content_build({}, {"nameInverse": name_inverse, "says": says, "srcKindList": src_kind_list, "dstKindList": dst_kind_list, "color": color})

        def plan(writer):
            root = writer.head_need(self.vault_id, [KIND_VAULT])
            head, _edge = self.node_create(writer, KIND_REL, name, {}, content, root)
            return head

        return {"node": node_public(self.write(plan))}

    def rel_count_add(self, writer, rel_head, delta):
        """how many edges use a relationship a person made: kept with it, so one that is used is not removed."""
        if rel_head["nodeId"] in REL_BUILTIN_LIST:
            return
        rel_head = dict(rel_head, edgeCount=max(0, int(rel_head.get("edgeCount") or 0) + delta))
        writer.put(rel_head)

    def edge_end_need(self, writer, src_id, rel_id, dst_id):
        if not all(isinstance(one, str) and one for one in (src_id, rel_id, dst_id)):
            raise NoteError(CODE_BAD, "an edge is named by srcId, relId and dstId")
        edge = writer.edge(src_id, rel_id, dst_id)
        if edge is None:
            raise NoteError(CODE_NOT_FOUND, "no such edge")
        return edge

    def edge_put(self, src_id, rel_id, dst_id, data=None, bind=None):
        data = self.data_check(data)
        if rel_id in (REL_CONTAIN, REL_REFER):
            raise NoteError(CODE_REFUSED, f"{rel_id} is not stated by hand: CONTAIN by making or moving a node, REFER by the text of a note", {"reason": REASON_REL_RESERVED})

        def plan(writer):
            rel = writer.head_need(rel_id, [KIND_REL], what="relationship")
            src = writer.head_need(src_id, what="source")
            dst = writer.head_need(dst_id, what="target")
            self.holder_refuse(src, "nothing is stated from")
            self.holder_refuse(dst, "nothing is stated about")
            if src_id == dst_id:
                raise NoteError(CODE_REFUSED, "an edge joins two nodes", {"reason": REASON_KIND})
            define = rel.get("content") or {}
            if src["kind"] not in (define.get("srcKindList") or []) or dst["kind"] not in (define.get("dstKindList") or []):
                raise NoteError(CODE_REFUSED, f"\"{rel['name']}\" does not join a {src['kind']} to a {dst['kind']}", {"reason": REASON_KIND})
            if writer.edge(src_id, rel_id, dst_id) is not None:
                raise NoteError(CODE_CONFLICT, f"\"{src['name']}\" already has this relationship to \"{dst['name']}\"", {"reason": REASON_EXISTS})
            edge = self.edge_state(writer, src, rel, dst, data, bind)
            self.rel_count_add(writer, rel, 1)
            return edge

        return {"edge": edge_public(self.write(plan))}

    def edge_set(self, src_id, rel_id, dst_id, data=None, bind=None):
        if data is not None and not isinstance(data, dict):
            raise NoteError(CODE_BAD, "data is an object: a patch of the JSON on the edge (a key set to null is removed)")
        if rel_id == REL_REFER:
            raise NoteError(CODE_REFUSED, "a REFER edge is written from the text of its note", {"reason": REASON_REL_RESERVED})

        def plan(writer):
            edge = self.edge_end_need(writer, src_id, rel_id, dst_id)
            src, rel, dst = writer.head(src_id), writer.head(rel_id), writer.head(dst_id)
            if src is None or rel is None or dst is None:
                raise NoteError(CODE_NOT_FOUND, "an end of this edge is gone")
            before = {"data": dict(edge.get("data") or {}), "bind": {"src": edge["srcBind"], "rel": edge["relBind"], "dst": edge["dstBind"]}}
            merged = dict(edge.get("data") or {})
            for key, value in (data or {}).items():
                if value is None:
                    merged.pop(key, None)
                else:
                    merged[key] = value
            merged = self.data_check(merged)
            # an edge always says where it stands: its rank and its moment are changed, never taken away
            merged.setdefault("rank", before["data"].get("rank") or self.rank_append(writer, src_id, rel_id))
            merged.setdefault("timeMs", before["data"].get("timeMs") or self.env.time_ms)
            edge["data"] = merged
            edge.update(self.bind_read(bind, src, rel, dst, held=edge))
            after = {"data": dict(merged), "bind": {"src": edge["srcBind"], "rel": edge["relBind"], "dst": edge["dstBind"]}}
            if after == before:
                return edge
            writer.event(
                EVENT_EDGE_SET, {"src": node_ref(src), "rel": node_ref(rel), "dst": node_ref(dst), "before": before, "after": after},
                [("src", src_id), ("rel", rel_id), ("dst", dst_id)],
            )
            writer.put(edge_index_set(edge, self.vault_id))
            return edge

        return {"edge": edge_public(self.write(plan))}

    def edge_end(self, src_id, rel_id, dst_id):
        if rel_id in (REL_CONTAIN, REL_REFER):
            raise NoteError(CODE_REFUSED, f"{rel_id} is not ended by hand: CONTAIN by moving or removing a node, REFER by the text of a note", {"reason": REASON_REL_RESERVED})

        def plan(writer):
            edge = self.edge_end_need(writer, src_id, rel_id, dst_id)
            self.edge_stop(writer, edge)
            rel = writer.head(rel_id)
            if rel is not None:
                self.rel_count_add(writer, rel, -1)

        self.write(plan)
        return {}

    # --------------------------------------------------------------- assets

    def asset_pending_node(self, row):
        """an asset whose bytes are awaited, as a node (it is none yet)."""
        return {
            "vaultId": self.vault_id, "nodeId": row["nodeId"], "kind": KIND_ASSET, "role": "", "name": row["name"], "version": 0, "seq": 0,
            "containerId": row["noteId"], "state": STATE_PENDING, "meta": {},
            "content": {"objectKey": row["objectKey"], "mime": row["mime"], "size": row["size"], "hash": "", "width": 0, "height": 0},
            "timeCreatedMs": row["timeMs"], "timeChangedMs": row["timeMs"], "zoneMin": self.env.zone_min, "actor": row.get("actor") or {},
        }

    def asset_create(self, note_id, name, mime, size):
        """an asset announced: nothing of the vault changes yet. the page PUTs its bytes to the
        address answered, then confirms (asset_commit), which makes the asset."""
        name = self.name_check(name)
        if not isinstance(mime, str) or not MIME_REGEX.match(mime):
            raise NoteError(CODE_BAD, "mime is the type of the file, as image/png")
        if isinstance(size, bool) or not isinstance(size, int) or size < 1:
            raise NoteError(CODE_BAD, "size is the number of bytes of the file, 1 at least")
        if size > self.env.limit("assetSizeMax"):
            raise NoteError(CODE_LIMIT, f"an asset holds {self.env.limit('assetSizeMax')} bytes at most", {"limit": "assetSizeMax"})
        note = self.head_need(note_id, [KIND_NOTE], "note")
        if note.get("state") != STATE_LIVE or note.get("role"):
            raise NoteError(CODE_REFUSED, f"the note \"{note['name']}\" takes no asset", {"reason": REASON_NOT_LIVE})
        id_box = [self.env.id_make()]

        def plan(writer):
            # the row that says an upload is awaited is a row of the vault: written as every row of it is
            while writer.head(id_box[0]) is not None or writer.get(pk_vault(self.vault_id), sk_pending(id_box[0], PENDING_UPLOAD)) is not None:
                id_box[0] = self.env.id_make()
            row = {
                "pk": pk_vault(self.vault_id), "sk": sk_pending(id_box[0], PENDING_UPLOAD), "nodeId": id_box[0], "kind": PENDING_UPLOAD,
                "noteId": note_id, "name": name, "mime": mime, "size": size, "objectKey": asset_key(self.vault_id, id_box[0], 1),
                "timeMs": self.env.time_ms, "actor": dict(self.env.actor),
            }
            writer.put(row, cond=[("absent",)])
            return row

        row = self.write(plan)
        expire_sec = int(self.env.config["url"]["uploadExpireSec"])
        return {
            "node": node_public(self.asset_pending_node(row)),
            "upload": {"url": self.bucket.url_put(row["objectKey"], expire_sec, size, mime), "headerByName": {"Content-Type": mime}, "expireMs": self.env.time_ms + expire_sec * 1000},
        }

    def asset_commit(self, asset_id, digest=None, width=None, height=None):
        """the bytes of an announced asset are in the bucket: the asset is made, in its note."""
        if not isinstance(asset_id, str) or not asset_id:
            raise NoteError(CODE_BAD, "assetId is the id assetCreate answered")
        if digest is not None and (not isinstance(digest, str) or not HASH_REGEX.match(digest)):
            raise NoteError(CODE_BAD, "hash is the sha256 of the bytes, in hex")
        for value, what in ((width, "width"), (height, "height")):
            if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 0):
                raise NoteError(CODE_BAD, f"{what} is a whole number of pixels")
        key = (pk_vault(self.vault_id), sk_pending(asset_id, PENDING_UPLOAD))
        row = self.table.get(*key)
        if row is None:
            head = self.head_get(asset_id)
            if head is not None and head["kind"] == KIND_ASSET:
                return {"node": node_public(head)}
            raise NoteError(CODE_NOT_FOUND, "no such asset is awaited")
        found = self.bucket.head(row["objectKey"])
        if found is None:
            raise NoteError(CODE_NOT_READY, "the bytes of this asset are not in the bucket yet", {"reason": REASON_NOT_UPLOADED})
        if int(found["size"]) != int(row["size"]):
            raise NoteError(CODE_BAD, f"the bytes in the bucket are {found['size']}, not the {row['size']} announced", {"reason": REASON_SIZE_DIFFERS})

        def plan(writer):
            pending = writer.get(*key)
            if pending is None:
                return writer.head_need(asset_id, [KIND_ASSET], is_live=False)
            note = writer.head_need(pending["noteId"], [KIND_NOTE], is_live=False, what="note")
            content = {"objectKey": pending["objectKey"], "mime": pending["mime"], "size": int(pending["size"]), "hash": digest or "", "width": int(width or 0), "height": int(height or 0)}
            head, _edge = self.node_create(writer, KIND_ASSET, pending["name"], {}, content, note, node_id=asset_id)
            writer.delete(*key)
            if note.get("state") != STATE_LIVE:
                # its note went to the trash while it was uploaded: it follows
                head, _edge = self.trash_put(writer, head)
            return head

        return {"node": node_public(self.write(plan))}

    def asset_url_get(self, asset_id_list, is_allowed=None):
        """an address of the bytes of each asset. is_allowed(asset id): whether whoever asks may read it."""
        if not isinstance(asset_id_list, list) or any(not isinstance(one, str) for one in asset_id_list):
            raise NoteError(CODE_BAD, "assetIdList is a list of ids")
        if len(asset_id_list) > self.env.limit("nodeListCountMax"):
            raise NoteError(CODE_LIMIT, f"a call names {self.env.limit('nodeListCountMax')} assets at most", {"limit": "nodeListCountMax"})
        head_by_id = self.head_dict_get(asset_id_list)
        expire_sec = int(self.env.config["url"]["expireSec"])
        url_by_id = {}
        for asset_id in dict.fromkeys(asset_id_list):
            head = head_by_id.get(asset_id)
            if head is None or head["kind"] != KIND_ASSET:
                url_by_id[asset_id] = {"code": CODE_NOT_FOUND, "message": "no such asset"}
            elif is_allowed is not None and not is_allowed(asset_id):
                url_by_id[asset_id] = {"code": CODE_REFUSED, "message": "this asset is not of the note of the link"}
            else:
                content = head.get("content") or {}
                url_by_id[asset_id] = {
                    "url": self.bucket.url_get(content.get("objectKey") or "", expire_sec, content.get("mime") or None, head["name"]),
                    "expireMs": self.env.time_ms + expire_sec * 1000, "node": node_public(head),
                }
        return {"urlById": url_by_id}
