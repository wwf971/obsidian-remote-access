# the table and the bucket of note_cloud.py on aws: dynamodb and s3. thin: every method
# builds one request (the builders are functions of their own, so a test reads what would
# be sent without sending it) and turns the answer into plain python values.
#
#   TableDynamo(client, table_name)   client: the client of a boto3 dynamodb RESOURCE
#                                     (boto3.resource("dynamodb").meta.client), which takes and
#                                     answers plain python values
#   BucketS3(client, bucket_name)     client: a boto3 s3 client signing with signature version 4
#                                     (s3_client_make): a signed PUT fixes the size and the type of its body
#
# standalone beside boto3: the standard library, note_cloud.py, note_protocol.py.

import time
from decimal import Decimal
from urllib.parse import quote

from note_cloud import TRANSACT_ACTION_MAX, TableConflict, cursor_decode, cursor_encode, sk_condition_check

BATCH_WRITE_MAX = 25
BATCH_GET_MAX = 100
BATCH_TRY_MAX = 8
DELETE_OBJECTS_MAX = 1000


def value_plain(value):
    """a value as dynamodb answers it -> plain python."""
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {key: value_plain(one) for key, one in value.items()}
    if isinstance(value, (list, tuple)):
        return [value_plain(one) for one in value]
    return value


def value_dynamo(value):
    """a plain value as dynamodb takes it: a float as a decimal number."""
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {key: value_dynamo(one) for key, one in value.items()}
    if isinstance(value, (list, tuple)):
        return [value_dynamo(one) for one in value]
    return value


def query_params_build(table_name, pk, sk_prefix=None, sk_gt=None, sk_lt=None, sk_between=None, index=None, limit=None, cursor=None, is_reverse=False):
    """the request of one page of a query."""
    sk_condition_check(sk_prefix, sk_gt, sk_lt, sk_between)
    key_pk, key_sk = (f"{index}pk", f"{index}sk") if index else ("pk", "sk")
    name_dict, value_dict = {"#pk": key_pk}, {":pk": pk}
    condition = "#pk = :pk"
    if sk_prefix is not None:
        condition += " AND begins_with(#sk, :sk)"
        value_dict[":sk"] = sk_prefix
    elif sk_gt is not None:
        condition += " AND #sk > :sk"
        value_dict[":sk"] = sk_gt
    elif sk_lt is not None:
        condition += " AND #sk < :sk"
        value_dict[":sk"] = sk_lt
    elif sk_between is not None:
        condition += " AND #sk BETWEEN :low AND :high"
        value_dict[":low"], value_dict[":high"] = sk_between
    if len(value_dict) > 1:
        name_dict["#sk"] = key_sk
    params = {
        "TableName": table_name, "KeyConditionExpression": condition, "ExpressionAttributeNames": name_dict,
        "ExpressionAttributeValues": value_dict, "ScanIndexForward": not is_reverse,
    }
    if index:
        params["IndexName"] = index
    else:
        params["ConsistentRead"] = True
    if limit is not None:
        params["Limit"] = int(limit)
    if cursor:
        params["ExclusiveStartKey"] = cursor_decode(cursor)
    return params


def condition_build(cond_list, name_dict, value_dict):
    """the condition expression of an action; '' when it has none."""
    part_list = []
    for cond in cond_list or []:
        kind = cond[0]
        if kind == "absent":
            name_dict["#pk"] = "pk"
            part_list.append("attribute_not_exists(#pk)")
        elif kind == "exists":
            name_dict["#pk"] = "pk"
            part_list.append("attribute_exists(#pk)")
        elif kind == "eq":
            index = len(value_dict)
            name_dict[f"#c{index}"] = cond[1]
            value_dict[f":c{index}"] = value_dynamo(cond[2])
            part_list.append(f"#c{index} = :c{index}")
        else:
            raise ValueError(f"no such condition: {kind}")
    return " AND ".join(part_list)


def transact_item_build(table_name, action):
    """one action of a transaction as dynamodb takes it."""
    op = action["op"]
    name_dict, value_dict = {}, {}
    condition = condition_build(action.get("cond"), name_dict, value_dict)
    if op == "put":
        item = {"TableName": table_name, "Item": value_dynamo(action["row"])}
        kind = "Put"
    else:
        item = {"TableName": table_name, "Key": {"pk": action["pk"], "sk": action["sk"]}}
        kind = {"delete": "Delete", "check": "ConditionCheck", "update": "Update"}.get(op)
        if kind is None:
            raise ValueError(f"no such action: {op}")
    if op == "update":
        part_list = []
        set_list = []
        for index, (name, value) in enumerate(sorted((action.get("set") or {}).items())):
            name_dict[f"#s{index}"] = name
            value_dict[f":s{index}"] = value_dynamo(value)
            set_list.append(f"#s{index} = :s{index}")
        if set_list:
            part_list.append("SET " + ", ".join(set_list))
        remove_list = []
        for index, name in enumerate(action.get("remove") or []):
            name_dict[f"#r{index}"] = name
            remove_list.append(f"#r{index}")
        if remove_list:
            part_list.append("REMOVE " + ", ".join(remove_list))
        if not part_list:
            raise ValueError("an update sets or removes something")
        item["UpdateExpression"] = " ".join(part_list)
    if op == "check" and not condition:
        raise ValueError("a check has a condition")
    if condition:
        item["ConditionExpression"] = condition
    if name_dict:
        item["ExpressionAttributeNames"] = name_dict
    if value_dict:
        item["ExpressionAttributeValues"] = value_dict
    return {kind: item}


def transact_items_build(table_name, action_list):
    if len(action_list) > TRANSACT_ACTION_MAX:
        raise ValueError(f"a transaction holds {TRANSACT_ACTION_MAX} actions at most: {len(action_list)}")
    return [transact_item_build(table_name, action) for action in action_list]


def conflict_of(error):
    """the TableConflict of a transaction dynamodb cancelled, or None for another failure."""
    response = getattr(error, "response", None) or {}
    if (response.get("Error") or {}).get("Code") not in ("TransactionCanceledException", "TransactionConflictException", "TransactionInProgressException"):
        return None
    reason_list = response.get("CancellationReasons") or []
    return TableConflict([index for index, reason in enumerate(reason_list) if (reason or {}).get("Code") == "ConditionalCheckFailed"])


class TableDynamo:
    def __init__(self, client, table_name):
        self.client = client
        self.table_name = table_name

    def get(self, pk, sk):
        found = self.client.get_item(TableName=self.table_name, Key={"pk": pk, "sk": sk}, ConsistentRead=True).get("Item")
        return value_plain(found) if found else None

    def batch_get(self, key_list):
        row_by_key = {}
        key_list = list(dict.fromkeys(tuple(key) for key in key_list))
        for start in range(0, len(key_list), BATCH_GET_MAX):
            request = {self.table_name: {"Keys": [{"pk": pk, "sk": sk} for pk, sk in key_list[start:start + BATCH_GET_MAX]], "ConsistentRead": True}}
            for attempt in range(BATCH_TRY_MAX):
                answer = self.client.batch_get_item(RequestItems=request)
                for item in (answer.get("Responses") or {}).get(self.table_name) or []:
                    row = value_plain(item)
                    row_by_key[(row["pk"], row["sk"])] = row
                request = answer.get("UnprocessedKeys") or {}
                if not request:
                    break
                time.sleep(min(0.05 * (2 ** attempt), 1.0))
            else:
                raise RuntimeError("the table did not answer every row of a batch")
        return row_by_key

    def query(self, pk, sk_prefix=None, sk_gt=None, sk_lt=None, sk_between=None, index=None, limit=None, cursor=None, is_reverse=False):
        answer = self.client.query(**query_params_build(self.table_name, pk, sk_prefix, sk_gt, sk_lt, sk_between, index, limit, cursor, is_reverse))
        last = answer.get("LastEvaluatedKey")
        return [value_plain(item) for item in answer.get("Items") or []], (cursor_encode(value_plain(last)) if last else None)

    def query_all(self, pk, sk_prefix=None, sk_gt=None, sk_lt=None, sk_between=None, index=None, is_reverse=False):
        row_list, cursor = [], None
        while True:
            page, cursor = self.query(pk, sk_prefix, sk_gt, sk_lt, sk_between, index, None, cursor, is_reverse)
            row_list.extend(page)
            if not cursor:
                return row_list

    def key_scan(self, limit=None, cursor=None):
        params = {"TableName": self.table_name, "ProjectionExpression": "#pk, #sk", "ExpressionAttributeNames": {"#pk": "pk", "#sk": "sk"}}
        if limit is not None:
            params["Limit"] = int(limit)
        if cursor:
            params["ExclusiveStartKey"] = cursor_decode(cursor)
        answer = self.client.scan(**params)
        last = answer.get("LastEvaluatedKey")
        return [(item["pk"], item["sk"]) for item in answer.get("Items") or []], (cursor_encode(value_plain(last)) if last else None)

    def put(self, row):
        self.client.put_item(TableName=self.table_name, Item=value_dynamo(row))

    def delete(self, pk, sk):
        self.client.delete_item(TableName=self.table_name, Key={"pk": pk, "sk": sk})

    def _batch_write(self, request_list):
        for start in range(0, len(request_list), BATCH_WRITE_MAX):
            request = {self.table_name: request_list[start:start + BATCH_WRITE_MAX]}
            for attempt in range(BATCH_TRY_MAX):
                request = self.client.batch_write_item(RequestItems=request).get("UnprocessedItems") or {}
                if not request:
                    break
                time.sleep(min(0.05 * (2 ** attempt), 1.0))
            else:
                raise RuntimeError("the table did not take every row of a batch")

    def batch_put(self, row_list):
        # of two rows of one key the last stands: a batch names a key once
        row_by_key = {(row["pk"], row["sk"]): row for row in row_list}
        self._batch_write([{"PutRequest": {"Item": value_dynamo(row)}} for row in row_by_key.values()])

    def batch_delete(self, key_list):
        self._batch_write([{"DeleteRequest": {"Key": {"pk": pk, "sk": sk}}} for pk, sk in dict.fromkeys(tuple(key) for key in key_list)])

    def transact(self, action_list):
        item_list = transact_items_build(self.table_name, action_list)
        try:
            self.client.transact_write_items(TransactItems=item_list)
        except Exception as error:  # noqa: BLE001  a cancelled transaction is a conflict; anything else is raised
            conflict = conflict_of(error)
            if conflict is None:
                raise
            raise conflict


def s3_client_make(session, region):
    """an s3 client whose signed addresses name the bucket in the host and are signed with
    signature version 4 (a signed PUT then fixes the size and the type of its body)."""
    from botocore.config import Config

    return session.client("s3", region_name=region, config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}))


def disposition_build(file_name):
    """shown in the page, under its name when it is saved. a name of other letters than
    ascii is said twice: plainly where it can be, and encoded (rfc 6266)."""
    name = str(file_name or "").replace("\r", " ").replace("\n", " ").strip()
    if not name:
        return "inline"
    plain = "".join(char if 32 <= ord(char) < 127 and char not in '"\\' else "_" for char in name)
    return f"inline; filename=\"{plain}\"; filename*=UTF-8''{quote(name, safe='')}"


def url_get_params_build(bucket_name, key, content_type=None, file_name=None):
    params = {"Bucket": bucket_name, "Key": key}
    if content_type:
        params["ResponseContentType"] = content_type
    if file_name:
        params["ResponseContentDisposition"] = disposition_build(file_name)
    return params


def url_put_params_build(bucket_name, key, size, content_type):
    return {"Bucket": bucket_name, "Key": key, "ContentLength": int(size), "ContentType": content_type}


class BucketS3:
    def __init__(self, client, bucket_name):
        self.client = client
        self.bucket_name = bucket_name

    def put(self, key, data, content_type="application/octet-stream", content_encoding=None):
        params = {"Bucket": self.bucket_name, "Key": key, "Body": data, "ContentType": content_type}
        if content_encoding:
            params["ContentEncoding"] = content_encoding
        self.client.put_object(**params)

    def _is_missing(self, error):
        return (getattr(error, "response", {}) or {}).get("Error", {}).get("Code") in ("NoSuchKey", "404", "NotFound")

    def get(self, key):
        try:
            return self.client.get_object(Bucket=self.bucket_name, Key=key)["Body"].read()
        except Exception as error:  # noqa: BLE001
            if self._is_missing(error):
                return None
            raise

    def head(self, key):
        try:
            found = self.client.head_object(Bucket=self.bucket_name, Key=key)
        except Exception as error:  # noqa: BLE001
            if self._is_missing(error):
                return None
            raise
        return {"size": int(found.get("ContentLength") or 0), "contentType": found.get("ContentType") or ""}

    def delete(self, key):
        self.client.delete_object(Bucket=self.bucket_name, Key=key)

    def delete_prefix(self, prefix):
        count, token = 0, None
        while True:
            params = {"Bucket": self.bucket_name, "Prefix": prefix, "MaxKeys": DELETE_OBJECTS_MAX}
            if token:
                params["ContinuationToken"] = token
            page = self.client.list_objects_v2(**params)
            key_list = [{"Key": one["Key"]} for one in page.get("Contents") or []]
            if key_list:
                self.client.delete_objects(Bucket=self.bucket_name, Delete={"Objects": key_list, "Quiet": True})
                count += len(key_list)
            token = page.get("NextContinuationToken")
            if not token:
                return count

    def url_get(self, key, expire_sec=3600, content_type=None, file_name=None):
        return self.client.generate_presigned_url("get_object", Params=url_get_params_build(self.bucket_name, key, content_type, file_name), ExpiresIn=int(expire_sec))

    def url_put(self, key, expire_sec, size, content_type):
        """an address to PUT one object to, valid for expire_sec, for a body of exactly that
        size and that type: s3 refuses another one."""
        return self.client.generate_presigned_url("put_object", Params=url_put_params_build(self.bucket_name, key, size, content_type), ExpiresIn=int(expire_sec))
