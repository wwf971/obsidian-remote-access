# topics and notes found by any part of their names: kept in an index of an index service
# the provider is told BY NAME (config: index.infra; @aws_oa/_doc_page_index, its consumer
# contract index_contract.md). the provider keeps no index itself.
#
#   the index      one per vault, named vault-{vaultId}. a document per topic and per note, its id
#                  the id of the node: { name, kind, containerId, timeChangedMs, text: { says } }.
#                  kind "char": every character is a term, so any part of a name finds it
#   following      after a write of a vault, the documents of the nodes it touched are written
#                  or removed, NOT waited for, with the event number as their version (an older
#                  write never replaces a newer one). a write never fails because the index is
#                  away: the table is the truth, and sync makes the documents again from it
#   searching      a hit is answered only while the table still holds its node, live
#
# the index service is asked through ask(api, params), which answers the data of the call
# or raises IndexAway(code, message, data): the service script binds it to the infra
# client of its context (note_service.py), a test to whatever it likes.
#
# standalone: the standard library and note_protocol.py.

from note_protocol import (
    KIND_INDEXED_LIST,
    REASON_INDEX_AWAY,
    REASON_INDEX_OFF,
    ROLE_ASSET_TRASH,
    ROLE_TRASH,
    STATE_LIVE,
    gsi_kind_pk,
    node_public,
)

INDEX_SCHEMA = {
    "kind": "char",
    "fieldList": [
        {"name": "name", "type": "text"}, {"name": "kind", "type": "keyword"},
        {"name": "containerId", "type": "keyword"}, {"name": "timeChangedMs", "type": "long"},
    ],
    # text.says now; text.body is where the text of notes will go
    "fieldGroupList": [{"name": "text", "type": "text"}],
}
SEARCH_FIELD_LIST = ["name", "text.*"]
SYNC_PAGE = 50
SAYS_TEXT_MAX = 4000
CODE_NO_INDEX = -3
CODE_BAD = -1


class IndexAway(Exception):
    """a call of the index service that was refused, or not answered."""

    def __init__(self, code, message, data=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


def index_name(vault_id):
    return f"vault-{vault_id}"


def doc_build(head):
    # the line about a topic; nothing of the text of a note yet (text.body is where it will go)
    says = str((head.get("content") or {}).get("says") or "")[:SAYS_TEXT_MAX]
    doc = {"name": head["name"], "kind": head["kind"], "containerId": head.get("containerId") or "", "timeChangedMs": int(head.get("timeChangedMs") or 0)}
    if says:
        doc["text"] = {"says": says}
    return doc


def head_is_indexed(head):
    return head is not None and head.get("state") == STATE_LIVE and head["kind"] in KIND_INDEXED_LIST and head.get("role") not in (ROLE_TRASH, ROLE_ASSET_TRASH)


class NoteIndexer:
    """ask(api, params) -> data, or raises IndexAway. log(level, message)."""

    def __init__(self, ask, log=None):
        self.ask_raw = ask
        self.log = log or (lambda level, message: None)

    def ask(self, vault_id, api, params):
        """one call of the index service; an index not there yet is made, and the call asked
        again. a write the schema of the index refuses (an index made before its schema had
        a field) extends the index, and is asked again once."""
        try:
            return self.ask_raw(api, params)
        except IndexAway as error:
            is_write = api in ("docPut", "docPutBatch")
            if not (error.code == CODE_NO_INDEX and api not in ("search", "indexEnsure", "indexDelete")) and not (error.code == CODE_BAD and is_write):
                raise
        self.ask_raw("indexEnsure", {"name": index_name(vault_id), "schema": INDEX_SCHEMA})
        return self.ask_raw(api, params)

    def is_on(self, vault):
        return vault.vault_row.get("isIndexOn", True) is not False

    def follow(self, vault, node_id_list, seq):
        """the documents of some nodes made what the nodes are now. never raises."""
        if not self.is_on(vault) or not node_id_list:
            return
        name = index_name(vault.vault_id)
        try:
            head_by_id = vault.head_dict_get(node_id_list)
            put_list = [{"docId": node_id, "doc": doc_build(head_by_id[node_id]), "version": int(seq)} for node_id in node_id_list if head_is_indexed(head_by_id.get(node_id))]
            gone_list = [node_id for node_id in node_id_list if not head_is_indexed(head_by_id.get(node_id))]
            if len(put_list) == 1:
                self.ask(vault.vault_id, "docPut", dict(put_list[0], index=name, isWaited=False))
            elif put_list:
                self.ask(vault.vault_id, "docPutBatch", {"index": name, "docList": put_list, "isWaited": False})
            if len(gone_list) == 1:
                self.ask(vault.vault_id, "docDelete", {"index": name, "docId": gone_list[0], "isWaited": False})
            elif gone_list:
                self.ask(vault.vault_id, "docDeleteBatch", {"index": name, "docIdList": gone_list, "isWaited": False})
        except IndexAway as error:
            self.log("warn", f"the index of the vault {vault.vault_id} was not followed ({error.code}): {error.message}")
        except Exception as error:  # noqa: BLE001  the table is the truth: the write is done
            self.log("warn", f"the index of the vault {vault.vault_id} was not followed: {type(error).__name__}: {error}")

    def search(self, vault, query, kind_list, limit):
        """-> { hitList: [{ node, markList }] }, or { reason, message } when the index does not answer."""
        if not self.is_on(vault):
            return {"reason": REASON_INDEX_OFF, "message": "this vault is not indexed (its setting index.isOn): names are found by their beginning"}
        params = {"index": index_name(vault.vault_id), "query": query, "fieldList": SEARCH_FIELD_LIST, "filter": {"kind": list(kind_list)}, "limit": int(limit)}
        try:
            found = self.ask_raw("search", params)
        except IndexAway as error:
            if error.code == CODE_NO_INDEX:
                return {"reason": REASON_INDEX_AWAY, "message": "nothing was written into the index of this vault yet (indexSync writes it): names are found by their beginning"}
            return {"reason": REASON_INDEX_AWAY, "message": f"the index service did not answer ({error.code}: {error.message}): names are found by their beginning"}
        hit_list = found.get("hitList") or []
        head_by_id = vault.head_dict_get([hit["docId"] for hit in hit_list])
        answer = []
        for hit in hit_list:
            head = head_by_id.get(hit["docId"])
            if not head_is_indexed(head):
                continue
            mark_list = [[int(match["start"]), int(match["end"])] for match in hit.get("matchList") or [] if match.get("field") == "name"]
            answer.append({"node": node_public(head), "markList": mark_list})
        return {"hitList": answer}

    def sync(self, vault, cursor=None):
        """the documents of a page of the topics and notes of a vault made again, waited for
        -> { count, cursor }: asked again with the cursor until it is empty."""
        kind_index, _sep, cursor_kind = str(cursor or "0:").partition(":")
        if not kind_index.isdigit() or int(kind_index) >= len(KIND_INDEXED_LIST):
            raise ValueError("this cursor is none of indexSync")
        kind = KIND_INDEXED_LIST[int(kind_index)]
        row_list, cursor_next = vault.table.query(gsi_kind_pk(vault.vault_id, kind), index="gsi2", limit=SYNC_PAGE, cursor=cursor_kind or None)
        head_by_id = vault.head_dict_get([row["nodeId"] for row in row_list])
        seq = vault.seq_get()
        doc_list = [{"docId": node_id, "doc": doc_build(head), "version": seq} for node_id, head in head_by_id.items() if head_is_indexed(head)]
        if doc_list:
            self.ask(vault.vault_id, "docPutBatch", {"index": index_name(vault.vault_id), "docList": doc_list, "isWaited": True})
        if cursor_next:
            cursor_answer = f"{kind_index}:{cursor_next}"
        elif int(kind_index) + 1 < len(KIND_INDEXED_LIST):
            cursor_answer = f"{int(kind_index) + 1}:"
        else:
            cursor_answer = ""
        return {"count": len(doc_list), "cursor": cursor_answer}

    def index_delete(self, vault_id):
        """the index of a vault that is removed. never raises."""
        try:
            self.ask_raw("indexDelete", {"name": index_name(vault_id)})
        except IndexAway as error:
            if error.code != CODE_NO_INDEX:
                self.log("warn", f"the index of the vault {vault_id} was not removed ({error.code}): {error.message}")
        except Exception as error:  # noqa: BLE001
            self.log("warn", f"the index of the vault {vault_id} was not removed: {type(error).__name__}: {error}")
