# ensure all aws resource instances of web-note, in dependency order:
#   the roles that may hold a space, in the user pool (groups)
#   -> the table (three indexes)
#   -> the bucket (note texts, assets, component packages)
#   -> the provider role -> the provider function
#   -> the sweep: a schedule group, the role the scheduler invokes the function with, one schedule
#
# 'ensure' means: create if missing, update if config differs, never recreate. what was
# made is saved to config_gen.yaml. what every resource is for: @cloud/doc/web-note-backend.md.
#
# NOTHING here costs while nobody asks: a table billed per request, a bucket, a function,
# a schedule that invokes it once a day.
#
# the service has no address of its own: it is asked by the backend service subsystem
# (@aws_oa/_doc_page_service) alone, which is told of it by service_register.py (run after
# this script).
#
# an aws call denied to the deploying iam user does not stop the script: it is recorded,
# the steps that do not depend on it go on, and the list is printed at the end with the
# iam statements to attach (exit code 2); then run again.
#
# ensure everything:            python3 ensure_architect.py
# delete everything:            python3 ensure_architect.py --delete all
# delete under an old prefix:   python3 ensure_architect.py --delete all --assume-prefix xxx

import json
import sys
from pathlib import Path

DIR_SELF = Path(__file__).resolve().parent
sys.path.insert(0, str(DIR_SELF))
from aws_oa_dir import DIR_AWS_OA  # noqa: E402,F401  the repository of the deployment, on the path of python

from aws_utils import (  # noqa: E402
    bucket_delete,
    bucket_ensure,
    bucket_objects_delete,
    delete_confirm,
    denied_report,
    lambda_delete,
    lambda_log_group_delete,
    lambda_role_delete,
    lambda_role_ensure,
    lambda_zip_build,
    schedule_group_delete,
    schedule_group_ensure,
    schedule_repeat_ensure,
    scheduler_role_ensure,
    step_try,
    table_ensure,
)
from aws_utils.service_architect_util import (  # noqa: E402
    access_group_list_ensure,
    data_table_delete,
    ensure_args_parse,
    function_ensure,
    policy_build,
    statement_logs,
)
from config_gen import (  # noqa: E402
    CONFIG_KEY,
    DIR_BACKEND,
    SUB_NAME_AUTH,
    aws_client_make,
    config_gen_load,
    config_gen_save,
    config_load,
    index_env_build,
    module_shared_list_get,
    names_build,
    service_config_build,
    sub_gen_load,
    subsystem_gen_load,
)

sys.path.insert(0, str(DIR_BACKEND))
from note_protocol import GSI_INCLUDE_LIST, INDEX_LIST  # noqa: E402

GROUP_DESCRIPTION = "A role that may hold a space of web-note (the audience of its service template), given by the sign-up policy of its product"
# the event the schedule of the deployment invokes the function with (backend/note_space.py: manage_event)
SWEEP_EVENT = {"kind": "web-note", "op": "sweep"}
TABLE_ACTION_LIST = [
    "dynamodb:GetItem", "dynamodb:BatchGetItem", "dynamodb:Query", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:DeleteItem",
    "dynamodb:BatchWriteItem",
    # a write of a vault is a transaction with conditions: its rows are put, updated, deleted and checked together
    "dynamodb:ConditionCheckItem",
    # every key of the table, when the template is terminated (clear_all)
    "dynamodb:Scan",
]


# ------------------------------------------------------------------ the table


def content_table_ensure(dynamodb, table_name):
    """the one table: pk + sk, and the three overloaded indexes (who points at a node; what a
    node holds by rank, the nodes of a kind by name; the same by time), each answering the
    attributes a list shows (@cloud/doc/web-note-data.md#indexes)."""
    attribute_list = [{"AttributeName": name, "AttributeType": "S"} for name in ["pk", "sk"] + [f"{index}{part}" for index in INDEX_LIST for part in ("pk", "sk")]]
    gsi_list = [
        {
            "IndexName": index,
            "KeySchema": [{"AttributeName": f"{index}pk", "KeyType": "HASH"}, {"AttributeName": f"{index}sk", "KeyType": "RANGE"}],
            "Projection": {"ProjectionType": "INCLUDE", "NonKeyAttributes": list(GSI_INCLUDE_LIST)},
        }
        for index in INDEX_LIST
    ]
    table_ensure(dynamodb, table_name, attribute_list, [{"AttributeName": "pk", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}], gsi_list)


# ----------------------------------------------------------------- the bucket


def content_bucket_ensure(s3, bucket_name, region, name_prefix):
    """the bucket: private. what lies in it (the texts of notes, assets, the files of
    component packages) is kept until the provider removes it. a page of any origin reads a
    signed address of it, and PUTs the bytes of an asset to one."""
    bucket_ensure(s3, bucket_name, region)
    s3.put_bucket_lifecycle_configuration(Bucket=bucket_name, LifecycleConfiguration={"Rules": [
        {"ID": "abort-multipart", "Filter": {"Prefix": ""}, "Status": "Enabled", "AbortIncompleteMultipartUpload": {"DaysAfterInitiation": 1}},
    ]})
    print("  lifecycle (an upload in parts left unfinished removed after 1 day; nothing else ends by itself): ok")
    s3.put_bucket_cors(Bucket=bucket_name, CORSConfiguration={"CORSRules": [
        {
            "AllowedMethods": ["GET", "HEAD", "PUT"], "AllowedOrigins": ["*"], "AllowedHeaders": ["*"],
            "ExposeHeaders": ["ETag", "Content-Length", "Content-Type", "Content-Encoding"], "MaxAgeSeconds": 3000,
        },
    ]})
    print("  cors (GET, HEAD and PUT from any origin, by a signed address): ok")
    step_try(
        f"tag the bucket {bucket_name} with its name prefix (identification only, nothing depends on it)",
        s3.put_bucket_tagging, Bucket=bucket_name, Tagging={"TagSet": [{"Key": "name-prefix", "Value": name_prefix}]},
    )


# ------------------------------------------------------------------ the role


def arn_dict_build(names, region, account_id):
    arn_table = f"arn:aws:dynamodb:{region}:{account_id}:table/{names['table_data']}"
    return {"table": arn_table, "table_index": f"{arn_table}/index/*", "bucket": f"arn:aws:s3:::{names['bucket_content']}"}


def provider_role_policy_build(arn):
    """what the provider does: the rows of the table and its three indexes; the objects of
    the bucket. it asks the index service through the backend service subsystem, whose
    functions let its role in (service_register.py), so nothing of that is said here."""
    return policy_build([
        statement_logs(),
        {"Sid": "DataTable", "Effect": "Allow", "Action": TABLE_ACTION_LIST, "Resource": [arn["table"], arn["table_index"]]},
        {"Sid": "ContentObjects", "Effect": "Allow", "Action": ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"], "Resource": f"{arn['bucket']}/*"},
        {"Sid": "ContentList", "Effect": "Allow", "Action": ["s3:ListBucket"], "Resource": arn["bucket"]},
    ])


# ---------------------------------------------------------------- the provider


def provider_env_build(config, names, subsystem_gen):
    env = {
        "TABLE_DATA": names["table_data"],
        "BUCKET_CONTENT": names["bucket_content"],
        "SERVICE_CONFIG": json.dumps(service_config_build(config), separators=(",", ":"), sort_keys=True),
        # the door between subsystems: how the provider asks the index service for its account (backend/note_index.py)
        "FUNCTION_SUBSYSTEM": subsystem_gen["api_function"],
        "FUNCTION_SUBSYSTEM_LONG": subsystem_gen["worker_function"],
    }
    env.update(index_env_build(config))
    return env


# ------------------------------------------------------------------ the sweep


def sweep_ensure(config, names, account_id, provider_arn):
    """the schedule that, once a day, empties the trash of every vault of what is older than
    its retention, forgets uploads never confirmed and finishes what a request left
    unfinished. without it nothing is removed for good unless a person does it."""
    sweep = config[CONFIG_KEY].get("sweep") or {}
    scheduler = aws_client_make(config, "scheduler")
    is_group_ok, _value = step_try(
        f"the schedule group {names['schedule_group']}", schedule_group_ensure, scheduler, names["schedule_group"], {"name-prefix": config["name_prefix"]},
        action_also_list=["scheduler:GetScheduleGroup", "scheduler:CreateScheduleGroup", "scheduler:TagResource", "scheduler:DeleteScheduleGroup"],
    )
    is_role_ok, scheduler_role_arn = step_try(
        f"the role {names['scheduler_role']} the scheduler invokes the provider with",
        scheduler_role_ensure, aws_client_make(config, "iam"), names["scheduler_role"], account_id, [provider_arn],
        action_also_list=["iam:GetRole", "iam:CreateRole", "iam:PutRolePolicy", "iam:PassRole"],
    )
    if not (is_group_ok and is_role_ok):
        print("the sweep is not scheduled until the steps denied above are done: the trash is emptied by hand until then")
        return False
    # a schedule names the role the scheduler invokes its target with, so whoever makes it must be
    # allowed to hand that role on (iam:PassRole on the scheduler role)
    is_ok, _value = step_try(
        f"the schedule {names['schedule_group']}/{names['schedule_sweep']} ({sweep.get('schedule')})",
        schedule_repeat_ensure, scheduler, names["schedule_group"], names["schedule_sweep"], sweep["schedule"], provider_arn, scheduler_role_arn, SWEEP_EVENT,
        bool(sweep.get("enabled")),
    )
    return is_ok


# ----------------------------------------------------------------------- main


def architecture_ensure(config, names):
    region = config["aws"]["region_name"]
    service = config[CONFIG_KEY]
    subsystem_gen = subsystem_gen_load()
    if not subsystem_gen.get("worker_function"):
        raise SystemExit("the config_gen.yaml of @aws_oa/_doc_page_service names no worker function: run its ensure_architect.py first")
    account_id = aws_client_make(config, "sts").get_caller_identity()["Account"]
    arn = arn_dict_build(names, region, account_id)

    # who may hold a space is said by roles (config: use.role_list, kept by the subsystem once the
    # template is registered): each must be a group of the user pool, or nobody can be given it
    role_list = list(service["use"].get("role_list") or [])
    if role_list:
        pool_id = sub_gen_load(SUB_NAME_AUTH, "cognito")["user_pool_id"]
        access_group_list_ensure(aws_client_make(config, "cognito-idp"), pool_id, role_list, GROUP_DESCRIPTION)

    step_try(f"the table {names['table_data']} (indexes {', '.join(INDEX_LIST)})", content_table_ensure, aws_client_make(config, "dynamodb"), names["table_data"])
    step_try(f"the bucket {names['bucket_content']}", content_bucket_ensure, aws_client_make(config, "s3"), names["bucket_content"], region, names["prefix"])

    zip_bytes = lambda_zip_build(DIR_BACKEND, module_shared_list_get(config))
    print(f"deployment zip of the provider: {len(zip_bytes)} bytes")
    is_role_ok, provider_role_arn = step_try(f"the provider role {names['provider_role']}", lambda_role_ensure, aws_client_make(config, "iam"), names["provider_role"], provider_role_policy_build(arn))
    provider_arn = None
    if is_role_ok:
        _is_ok, provider_arn = step_try(
            f"the provider lambda {names['provider_function']}",
            function_ensure, aws_client_make(config, "lambda"), names["provider_function"], service["lambda"]["provider"], provider_role_arn,
            provider_env_build(config, names, subsystem_gen), zip_bytes,
        )
    is_sweep_ok = bool(provider_arn) and sweep_ensure(config, names, account_id, provider_arn)

    config_gen = config_gen_load()
    config_gen[CONFIG_KEY] = dict(config_gen.get(CONFIG_KEY) or {}, **{
        "region_name": region,
        "table_data": names["table_data"],
        "bucket_content": names["bucket_content"],
        "provider_function": names["provider_function"],
        "provider_function_arn": provider_arn,
        "provider_role": names["provider_role"],
        "provider_role_arn": provider_role_arn if is_role_ok else None,
        "schedule_group": names["schedule_group"],
        "schedule_sweep": names["schedule_sweep"] if is_sweep_ok else None,
        "index_infra": str((service.get("index") or {}).get("infra") or ""),
    })
    config_gen_save(config_gen)
    print("saved to config_gen.yaml")
    print("next: python3 service_register.py (the template registered at the backend service subsystem)")


def architecture_delete(config, names):
    delete_confirm(
        f"All AWS resources of web-note with prefix {names['prefix']!r} will be deleted: the space of every account "
        "(its vaults: every topic, note, asset and relationship with their versions, the events, the public links), the texts of "
        "notes and the assets kept in the bucket, and the registry of components with every package published to it. "
        "The template stays registered at the backend service subsystem until service_register.py --remove (or --terminate, "
        "which lets every instance go first). The indexes of the vaults at the index service stay. The groups of the user pool stay."
    )
    iam = aws_client_make(config, "iam")
    step_try(f"delete the schedule group {names['schedule_group']} (its schedule goes with it)", schedule_group_delete, aws_client_make(config, "scheduler"), names["schedule_group"])
    step_try(f"delete the role {names['scheduler_role']}", lambda_role_delete, iam, names["scheduler_role"])
    step_try(f"delete the lambda {names['provider_function']}", lambda_delete, aws_client_make(config, "lambda"), names["provider_function"])
    step_try(f"delete the log group of the lambda {names['provider_function']}", lambda_log_group_delete, aws_client_make(config, "logs"), names["provider_function"])
    step_try(f"delete the role {names['provider_role']}", lambda_role_delete, iam, names["provider_role"])
    s3 = aws_client_make(config, "s3")
    step_try(f"empty the bucket {names['bucket_content']}", bucket_objects_delete, s3, names["bucket_content"])
    step_try(f"delete the bucket {names['bucket_content']}", bucket_delete, s3, names["bucket_content"])
    step_try(f"delete the table {names['table_data']}", data_table_delete, aws_client_make(config, "dynamodb"), names["table_data"])


def main():
    args = ensure_args_parse("ensure or delete the architecture of web-note")
    config = config_load()
    if args.assume_prefix is not None:
        config["name_prefix"] = args.assume_prefix
    names = names_build(config)
    if args.delete == "all":
        architecture_delete(config, names)
    else:
        architecture_ensure(config, names)
    if denied_report():
        raise SystemExit(2)


if __name__ == "__main__":
    main()
