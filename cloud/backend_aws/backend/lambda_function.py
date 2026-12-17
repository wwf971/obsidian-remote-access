# the provider of web-note in lambda: the script (note_service.NoteService) behind the
# frame of a provider (@aws_oa/aws_utils/service_provider_util.py, zipped in beside this
# file), handed the table and the bucket of aws.
#
# its events:
#   { kind: "service", op, ... }    the backend service subsystem: what the template exposes, a hook of an
#                                   instance (a space made, removed), an api call, its health, the clear of a
#                                   terminated template
#   { kind: "web-note", op, ... }   whoever runs the backend, and the schedule of the deployment: the sweep
#                                   (the trash emptied, work left finished), the registry of components
#                                   written (note_space.manage_event)
#
# the function has no address of its own: it is invoked by the subsystem (its roles are let
# in by a permission on this function: ../service_register.py), by the schedule of the
# deployment, and by whoever may invoke it by name (../registry_publish.py).
#
# it asks the index service through the subsystem, at the door between subsystems
# (FUNCTION_SUBSYSTEM, FUNCTION_SUBSYSTEM_LONG).
#
# environment (../ensure_architect.py):
#   TABLE_DATA               the one table
#   BUCKET_CONTENT           the bucket of note texts, assets and component packages
#   SERVICE_CONFIG           json: the limits and the like (config_gen.service_config_build)
#   INDEX_INFRA              the infra service asked for search by a part of a name; "" for none
#   INDEX_REQUIRED           "1": an account gets an index space of its own with its space here
#   FUNCTION_SUBSYSTEM       the api function of the backend service subsystem
#   FUNCTION_SUBSYSTEM_LONG  its worker function

import json
import os

from note_service import manage_event, service_class_build
from service_provider_util import provider_build


def resource_make():
    """what the script is handed as context.resource."""
    import boto3
    from botocore.config import Config

    from note_cloud_aws import BucketS3, TableDynamo, s3_client_make

    region = os.environ["AWS_REGION"]
    session = boto3.Session(region_name=region)
    return {
        "table": TableDynamo(session.resource("dynamodb", config=Config(max_pool_connections=40)).meta.client, os.environ["TABLE_DATA"]),
        "bucket": BucketS3(s3_client_make(session, region), os.environ["BUCKET_CONTENT"]),
        "config": json.loads(os.environ["SERVICE_CONFIG"]),
    }


SERVICE_CLASS = service_class_build(os.environ.get("INDEX_INFRA", ""), bool(os.environ.get("INDEX_REQUIRED")))
lambda_handler = provider_build(SERVICE_CLASS, resource_make, event_other=manage_event)
