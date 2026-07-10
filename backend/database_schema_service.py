from __future__ import annotations

from contextlib import closing
from typing import Any

from psycopg import connect

from db import _to_runtime_db_config, get_dir_base, init_schema


SCHEMA_TABLE_DEFINITIONS: dict[str, list[str]] = {
    "vault": [
        "vaultid",
        "name",
        "description",
        "fileaccesssmbendpointid",
        "fileaccesspointid",
        "fileaccesspointname",
        "pathroot",
        "metadata",
        "isdeleted",
        "createat",
        "createattimezone",
        "updateat",
        "updateattimezone",
    ],
    "obj_tag": [
        "tagid",
        "name",
        "tagkind",
        "createat",
        "createattimezone",
        "updateat",
        "updateattimezone",
    ],
    "obj": [
        "objid",
        "vaultid",
        "parentobjid",
        "name",
        "isdir",
        "isbinary",
        "suffix",
        "sizebytes",
        "modifiedat",
        "modifiedattimezone",
        "contenthash",
        "objversion",
        "indexversion",
        "indexstatus",
        "indexerrortext",
        "isdeleted",
        "createat",
        "createattimezone",
        "updateat",
        "updateattimezone",
    ],
    "obj_tag_map": [
        "objid",
        "tagid",
        "createat",
        "createattimezone",
    ],
    "obj_index_message": [
        "objid",
        "vaultid",
        "messageoperationtype",
        "messageversion",
        "messagestatus",
        "attemptcount",
        "claimversion",
        "leaseownerid",
        "leaseexpireat",
        "leaseexpireattimezone",
        "errortext",
        "createat",
        "createattimezone",
        "updateat",
        "updateattimezone",
    ],
    "task": [
        "taskid",
        "vaultid",
        "tasktype",
        "taskstatus",
        "taskstatustext",
        "taskinfo",
        "createat",
        "createattimezone",
        "updateat",
        "updateattimezone",
        "startedat",
        "startedattimezone",
        "finishedat",
        "finishedattimezone",
    ],
}


def _check_table_has_columns(cursor, table_name: str, required_column_names: list[str]):
    cursor.execute(
        """
        select column_name
        from information_schema.columns
        where table_schema = current_schema()
          and table_name = %s
        """,
        (table_name,),
    )
    row_list = cursor.fetchall() or []
    existing_column_name_set = {str(row[0] or "") for row in row_list}
    missing_column_names = [
        column_name for column_name in required_column_names if column_name not in existing_column_name_set
    ]
    return {
        "tableName": table_name,
        "isTableFound": bool(existing_column_name_set),
        "missingColumnNames": missing_column_names,
        "isOk": bool(existing_column_name_set) and len(missing_column_names) == 0,
    }


def _build_table_issue_text_list(failed_items: list[dict[str, Any]]):
    issue_text_list: list[str] = []
    for item in failed_items:
        table_name = str(item.get("tableName") or "")
        is_table_found = item.get("isTableFound") is True
        missing_column_names = item.get("missingColumnNames") or []
        if not is_table_found:
            issue_text_list.append(f"{table_name}: table not found")
            continue
        if len(missing_column_names) > 0:
            issue_text_list.append(
                f"{table_name}: missing columns [{', '.join(str(name) for name in missing_column_names)}]"
            )
            continue
        issue_text_list.append(f"{table_name}: unknown issue")
    return issue_text_list


def check_database_schema():
    with connect(**_to_runtime_db_config()) as db:
        db.autocommit = True
        with closing(db.cursor()) as cursor:
            check_items = [
                _check_table_has_columns(cursor, table_name, column_names)
                for table_name, column_names in SCHEMA_TABLE_DEFINITIONS.items()
            ]
    failed_items = [item for item in check_items if item.get("isOk") is not True]
    issue_text_list = _build_table_issue_text_list(failed_items)
    is_schema_ok = len(failed_items) == 0
    message_text = "database schema ok" if is_schema_ok else f"database schema check failed: {' | '.join(issue_text_list)}"
    return {
        "isSchemaOk": is_schema_ok,
        "messageText": message_text,
        "tableCheckItems": check_items,
        "failedTableCheckItems": failed_items,
        "issueTextList": issue_text_list,
    }


def reinit_database():
    dir_base = get_dir_base()
    sql_files = [
        dir_base / "database" / "init_db.sql",
        dir_base / "database" / "event_push.sql",
    ]
    for sql_file in sql_files:
        if not sql_file.is_file():
            raise RuntimeError(f"sql file not found: {sql_file}")
    init_schema()
    return {
        "isInitDbSuccess": True,
        "messageText": "database re-initialized (init_db.sql + event_push.sql)",
        "sqlFiles": [str(path.name) for path in sql_files],
    }
