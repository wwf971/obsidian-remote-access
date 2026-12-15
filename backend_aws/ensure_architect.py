# ensure all aws resource instances of obsidian-remote, in dependency order:
#   the roles that may hold a space, in the user pool (groups)
#   -> the table (two indexes, rows that end by expireAt)
#   -> the bucket (note texts kept; files on their way removed after some days)
#   -> the provider role -> the agent role (trusted to the provider role)
#   -> the provider function
#
# 'ensure' means: create if missing, update if config differs, never recreate. what was
# made is saved to config_gen.yaml. what every resource is for: @doc/obsidian-remote-backend.md.
#
# NOTHING here costs while nobody asks: a table billed per request, a bucket, a function.
# the queue of an agent is not made here: the provider makes it when an agent is made
# (agentCreate), and removes it with the agent.
#
# the service has no address of its own: it is asked by the backend service subsystem
# (@aws_oa/_doc_page_service) alone, which is told of it by service_register.py (run after
# this script). the public endpoint of the subsystem is read from its config_gen.yaml: an
# agent asks agentConnect there, and every join token carries it.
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
import time
from urllib.parse import unquote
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
    step_try,
    table_ensure,
    table_ttl_ensure,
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
    DIR_PROTOCOL,
    SUB_NAME_AUTH,
    aws_client_make,
    config_gen_load,
    config_gen_save,
    config_load,
    module_shared_list_get,
    names_build,
    service_config_build,
    sub_gen_load,
    subsystem_gen_load,
)

sys.path.insert(0, str(DIR_PROTOCOL))
from remote_protocol import GSI_INCLUDE_LIST, INDEX_LIST  # noqa: E402

GROUP_DESCRIPTION = "A role that may hold a space of obsidian-remote (the audience of its service template), given by the sign-up policy of its product"
TTL_ATTRIBUTE = "expireAt"
STAGE_PREFIX = "stage/"
NOTE_PREFIX = "note/"
# how long the trust of the agent role is tried while iam does not know the provider role yet
TRUST_TRY_SEC = 60
TABLE_ACTION_LIST = [
    "dynamodb:GetItem", "dynamodb:BatchGetItem", "dynamodb:Query", "dynamodb:PutItem",
    "dynamodb:UpdateItem", "dynamodb:DeleteItem", "dynamodb:BatchWriteItem",
]


# ------------------------------------------------------------------ the table


def content_table_ensure(dynamodb, table_name):
    """the one table: pk + sk, the two overloaded indexes (a file by its path and the
    backlinks of a file; what a folder holds), each answering the few attributes a list shows."""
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
    table_ttl_ensure(dynamodb, table_name, TTL_ATTRIBUTE)


# ----------------------------------------------------------------- the bucket


def content_bucket_ensure(s3, bucket_name, region, name_prefix, stage_expire_day):
    """the bucket: private; what lies below stage/ (the bytes of a file on its way to a
    page) is removed after stage_expire_day days, what lies below note/ (the texts of
    notes) is kept; a page of any origin reads a signed address of it."""
    bucket_ensure(s3, bucket_name, region)
    s3.put_bucket_lifecycle_configuration(Bucket=bucket_name, LifecycleConfiguration={"Rules": [
        {"ID": "abort-multipart", "Filter": {"Prefix": ""}, "Status": "Enabled", "AbortIncompleteMultipartUpload": {"DaysAfterInitiation": 1}},
        {"ID": "stage-expire", "Filter": {"Prefix": STAGE_PREFIX}, "Status": "Enabled", "Expiration": {"Days": int(stage_expire_day)}},
    ]})
    print(f"  lifecycle (what lies below {STAGE_PREFIX} removed after {stage_expire_day} day(s); an upload in parts left unfinished after 1 day): ok")
    s3.put_bucket_cors(Bucket=bucket_name, CORSConfiguration={"CORSRules": [
        {"AllowedMethods": ["GET", "HEAD"], "AllowedOrigins": ["*"], "AllowedHeaders": ["*"], "ExposeHeaders": ["ETag", "Content-Length", "Content-Type", "Content-Encoding"], "MaxAgeSeconds": 3000},
    ]})
    print("  cors (GET, HEAD from any origin, by a signed address): ok")
    step_try(
        f"tag the bucket {bucket_name} with its name prefix (identification only, nothing depends on it)",
        s3.put_bucket_tagging, Bucket=bucket_name, Tagging={"TagSet": [{"Key": "name-prefix", "Value": name_prefix}]},
    )


# ------------------------------------------------------------------ the roles


def arn_dict_build(names, region, account_id):
    arn_table = f"arn:aws:dynamodb:{region}:{account_id}:table/{names['table_data']}"
    return {
        "table": arn_table,
        "table_index": f"{arn_table}/index/*",
        "bucket": f"arn:aws:s3:::{names['bucket_content']}",
        "queue": f"arn:aws:sqs:{region}:{account_id}:{names['queue_prefix']}*",
        "agent_role": f"arn:aws:iam::{account_id}:role/{names['agent_role']}",
        "provider_role": f"arn:aws:iam::{account_id}:role/{names['provider_role']}",
    }


def provider_role_policy_build(arn):
    """what the provider does: the rows of the table and its two indexes; the objects of
    the bucket; the queue of every agent (made, removed, sent to); the role of the agents
    assumed, narrowed for one agent each time."""
    return policy_build([
        statement_logs(),
        {"Sid": "DataTable", "Effect": "Allow", "Action": TABLE_ACTION_LIST, "Resource": [arn["table"], arn["table_index"]]},
        {"Sid": "ContentObjects", "Effect": "Allow", "Action": ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"], "Resource": f"{arn['bucket']}/*"},
        {"Sid": "ContentList", "Effect": "Allow", "Action": ["s3:ListBucket"], "Resource": arn["bucket"]},
        {
            "Sid": "AgentQueue", "Effect": "Allow",
            "Action": ["sqs:CreateQueue", "sqs:DeleteQueue", "sqs:SendMessage", "sqs:GetQueueAttributes", "sqs:SetQueueAttributes", "sqs:GetQueueUrl", "sqs:TagQueue"],
            "Resource": arn["queue"],
        },
        {"Sid": "AgentCredential", "Effect": "Allow", "Action": ["sts:AssumeRole"], "Resource": arn["agent_role"]},
    ])


def agent_role_policy_build(arn):
    """what ANY agent may do, with ANY agent's things: the union the session policy of a
    credential narrows to one agent (backend/remote_platform_aws.py: session_policy_build).
    which actions is said here; which resources, there."""
    return policy_build([
        {"Sid": "TaskFetch", "Effect": "Allow", "Action": ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:ChangeMessageVisibility", "sqs:GetQueueAttributes"], "Resource": arn["queue"]},
        {
            # the partitions of agents and of vaults, never those of a space (the secrets of agents, the links)
            "Sid": "AgentRows", "Effect": "Allow", "Action": TABLE_ACTION_LIST, "Resource": arn["table"],
            "Condition": {"ForAllValues:StringLike": {"dynamodb:LeadingKeys": ["a#*", "v#*"]}},
        },
        {"Sid": "VaultObjects", "Effect": "Allow", "Action": ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"], "Resource": [f"{arn['bucket']}/{NOTE_PREFIX}*", f"{arn['bucket']}/{STAGE_PREFIX}*"]},
        {"Sid": "VaultObjectsList", "Effect": "Allow", "Action": ["s3:ListBucket"], "Resource": arn["bucket"]},
    ])


def agent_role_ensure(iam, role_name, provider_role_arn, policy):
    """the role an agent is given a credential of: trusted to the provider role alone, with
    one inline policy named {role_name}-policy (so lambda_role_delete removes it). the trust
    is written again when it differs: a provider role made again has another identity. -> its arn"""
    trust = json.dumps({"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": {"AWS": provider_role_arn}, "Action": "sts:AssumeRole"}]})
    time_end = time.time() + TRUST_TRY_SEC
    while True:
        try:
            try:
                role = iam.get_role(RoleName=role_name)["Role"]
                role_arn = role["Arn"]
                # written again only when it differs (a provider role made again has another identity)
                trust_held = role.get("AssumeRolePolicyDocument") or {}
                if isinstance(trust_held, str):
                    trust_held = json.loads(unquote(trust_held))
                if trust_held.get("Statement") == json.loads(trust)["Statement"]:
                    print(f"role already exists: {role_name} (its trust as it should be)")
                else:
                    iam.update_assume_role_policy(RoleName=role_name, PolicyDocument=trust)
                    print(f"role already exists: {role_name} (its trust written again)")
            except iam.exceptions.NoSuchEntityException:
                role_arn = iam.create_role(RoleName=role_name, AssumeRolePolicyDocument=trust, MaxSessionDuration=3600, Description="what a local agent of obsidian-remote reaches aws as, for an hour, narrowed to its own")["Role"]["Arn"]
                print(f"role created: {role_name}")
            break
        except iam.exceptions.MalformedPolicyDocumentException:
            # iam does not know a role it has just made as a principal yet
            if time.time() >= time_end:
                raise
            print("  waiting for the provider role to be known to iam as a principal...")
            time.sleep(5)
    iam.put_role_policy(RoleName=role_name, PolicyName=f"{role_name}-policy", PolicyDocument=json.dumps(policy))
    print("  role inline policy: ok")
    return role_arn


# ---------------------------------------------------------------- the provider


def provider_env_build(config, names, agent_role_arn, api_url):
    agent = config[CONFIG_KEY]["agent"]
    return {
        "TABLE_DATA": names["table_data"],
        "BUCKET_CONTENT": names["bucket_content"],
        "ROLE_AGENT_ARN": agent_role_arn,
        "QUEUE_PREFIX": names["queue_prefix"],
        "NAME_PREFIX": names["prefix"],
        "SERVICE_CONFIG": json.dumps(service_config_build(config, api_url), separators=(",", ":"), sort_keys=True),
        "QUEUE_ATTRIBUTE": json.dumps({"retentionSec": int(agent["queue_retention_sec"]), "visibilitySec": int(agent["queue_visibility_sec"])}, separators=(",", ":")),
    }


# ----------------------------------------------------------------------- main


def architecture_ensure(config, names):
    region = config["aws"]["region_name"]
    service = config[CONFIG_KEY]
    subsystem_gen = subsystem_gen_load()
    account_id = aws_client_make(config, "sts").get_caller_identity()["Account"]
    arn = arn_dict_build(names, region, account_id)
    iam = aws_client_make(config, "iam")

    # who may hold a space is said by roles (config: use.role_list, kept by the subsystem once the
    # template is registered): each must be a group of the user pool, or nobody can be given it
    role_list = list(service["use"].get("role_list") or [])
    if role_list:
        pool_id = sub_gen_load(SUB_NAME_AUTH, "cognito")["user_pool_id"]
        access_group_list_ensure(aws_client_make(config, "cognito-idp"), pool_id, role_list, GROUP_DESCRIPTION)

    step_try(f"the table {names['table_data']} (indexes {', '.join(INDEX_LIST)}; rows end by {TTL_ATTRIBUTE})", content_table_ensure, aws_client_make(config, "dynamodb"), names["table_data"])
    step_try(
        f"the bucket {names['bucket_content']}", content_bucket_ensure, aws_client_make(config, "s3"), names["bucket_content"], region, names["prefix"],
        int(service["stage"]["expire_day"]),
    )

    zip_bytes = lambda_zip_build(DIR_BACKEND, module_shared_list_get(config))
    print(f"deployment zip of the provider: {len(zip_bytes)} bytes")
    is_role_ok, provider_role_arn = step_try(f"the provider role {names['provider_role']}", lambda_role_ensure, iam, names["provider_role"], provider_role_policy_build(arn))
    is_agent_role_ok, agent_role_arn = (False, None)
    if is_role_ok:
        is_agent_role_ok, agent_role_arn = step_try(
            f"the agent role {names['agent_role']} (what an agent is given a credential of)",
            agent_role_ensure, iam, names["agent_role"], provider_role_arn, agent_role_policy_build(arn),
        )
    provider_arn = None
    if is_role_ok:
        if not is_agent_role_ok:
            print("the agent role is not there: the provider is made all the same, and answers no credential until it is (run again)")
        _is_ok, provider_arn = step_try(
            f"the provider lambda {names['provider_function']}",
            function_ensure, aws_client_make(config, "lambda"), names["provider_function"], service["lambda"]["provider"], provider_role_arn,
            provider_env_build(config, names, arn["agent_role"], subsystem_gen["api_endpoint"]), zip_bytes,
        )

    config_gen = config_gen_load()
    config_gen[CONFIG_KEY] = dict(config_gen.get(CONFIG_KEY) or {}, **{
        "region_name": region,
        "table_data": names["table_data"],
        "bucket_content": names["bucket_content"],
        "provider_function": names["provider_function"],
        "provider_function_arn": provider_arn,
        "provider_role": names["provider_role"],
        "provider_role_arn": provider_role_arn if is_role_ok else None,
        "agent_role": names["agent_role"],
        "agent_role_arn": agent_role_arn if is_agent_role_ok else None,
        "queue_prefix": names["queue_prefix"],
        "subsystem_api_endpoint": subsystem_gen["api_endpoint"],
    })
    config_gen_save(config_gen)
    print("saved to config_gen.yaml")
    print("next: python3 service_register.py (the template registered at the backend service subsystem)")


def queue_list_delete(sqs, queue_prefix):
    """the queue of every agent of this deployment."""
    token = None
    while True:
        params = {"QueueNamePrefix": queue_prefix, "MaxResults": 1000}
        if token:
            params["NextToken"] = token
        page = sqs.list_queues(**params)
        for queue_url in page.get("QueueUrls") or []:
            sqs.delete_queue(QueueUrl=queue_url)
            print(f"queue deleted: {queue_url.rsplit('/', 1)[-1]}")
        token = page.get("NextToken")
        if not token:
            return


def architecture_delete(config, names):
    delete_confirm(
        f"All AWS resources of obsidian-remote with prefix {names['prefix']!r} will be deleted: the space of every account "
        "(its agents, its vaults, their files, links and settings, their public links), the texts of notes kept in the bucket, "
        "the queue of every agent. The vaults at home stay as they are; an agent still running finds nothing to connect to. "
        "The template stays registered at the backend service subsystem until service_register.py --remove (or --terminate, "
        "which lets every instance go first). The groups of the user pool stay."
    )
    iam = aws_client_make(config, "iam")
    lambda_client = aws_client_make(config, "lambda")
    step_try(f"delete the queues {names['queue_prefix']}*", queue_list_delete, aws_client_make(config, "sqs"), names["queue_prefix"])
    step_try(f"delete the lambda {names['provider_function']}", lambda_delete, lambda_client, names["provider_function"])
    step_try(f"delete the log group of the lambda {names['provider_function']}", lambda_log_group_delete, aws_client_make(config, "logs"), names["provider_function"])
    for role_key in ("agent_role", "provider_role"):
        step_try(f"delete the role {names[role_key]}", lambda_role_delete, iam, names[role_key])
    s3 = aws_client_make(config, "s3")
    step_try(f"empty the bucket {names['bucket_content']}", bucket_objects_delete, s3, names["bucket_content"])
    step_try(f"delete the bucket {names['bucket_content']}", bucket_delete, s3, names["bucket_content"])
    step_try(f"delete the table {names['table_data']}", data_table_delete, aws_client_make(config, "dynamodb"), names["table_data"])


def main():
    args = ensure_args_parse("ensure or delete the architecture of obsidian-remote")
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
