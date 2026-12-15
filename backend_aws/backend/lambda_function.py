# the provider of obsidian-remote in lambda: the script (remote_service.RemoteService)
# behind the frame of a provider (@aws_oa/aws_utils/service_provider_util.py, zipped in
# beside this file), handed the table, the bucket and the platform adapter of aws.
#
# its events are those of the backend service subsystem alone:
#   { kind: "service", op, ... }   what the template exposes, a hook of an instance (a space made,
#                                  removed), an api call, its health, the clear of a terminated template
#
# the function has no address of its own: it is invoked by the subsystem (its roles are let
# in by a permission on this function: ../service_register.py).
#
# environment (../ensure_architect.py):
#   TABLE_DATA        the one table
#   BUCKET_CONTENT    the bucket of note texts and of files on their way
#   ROLE_AGENT_ARN    the role an agent is given a credential of
#   QUEUE_PREFIX      the queue of an agent is named {this}{agentId}
#   NAME_PREFIX       the name prefix of the sub-project (a tag of the queues)
#   SERVICE_CONFIG    json: the limits, the waits, where an agent asks agentConnect (config_gen.service_config_build)
#   QUEUE_ATTRIBUTE   json: { retentionSec, visibilitySec }

import json
import os

from remote_service import RemoteService
from service_provider_util import provider_build


def resource_make():
    """what the script is handed as context.resource."""
    import boto3
    from botocore.config import Config

    from remote_cloud_aws import BucketS3, TableDynamo, s3_client_make
    from remote_platform_aws import PlatformAws

    region = os.environ["AWS_REGION"]
    role_agent_arn = os.environ["ROLE_AGENT_ARN"]
    session = boto3.Session(region_name=region)
    # the regional endpoint of sts: a credential is issued where the function runs
    sts = session.client("sts", region_name=region, endpoint_url=f"https://sts.{region}.amazonaws.com", config=Config(connect_timeout=5, read_timeout=10))
    platform = PlatformAws(
        session.client("sqs"), sts, region, role_agent_arn.split(":")[4], os.environ["TABLE_DATA"], os.environ["BUCKET_CONTENT"],
        os.environ["QUEUE_PREFIX"], role_agent_arn, os.environ.get("NAME_PREFIX", ""), json.loads(os.environ.get("QUEUE_ATTRIBUTE") or "{}"),
    )
    return {
        "table": TableDynamo(session.resource("dynamodb", config=Config(max_pool_connections=40)).meta.client, os.environ["TABLE_DATA"]),
        "bucket": BucketS3(s3_client_make(session, region), os.environ["BUCKET_CONTENT"]),
        "platform": platform,
        "config": json.loads(os.environ["SERVICE_CONFIG"]),
    }


lambda_handler = provider_build(RemoteService, resource_make)
