# the binding of the shared config utilities of the repository of the deployment
# (aws_oa: aws_utils/, found by aws_oa_dir.py): the functions here fix dir_sub to THIS
# folder, so scripts call config_load() etc. without arguments. also holds the names of
# the aws resource instances, the readers of the generated config of the sub-projects
# this one stands on, what the provider is zipped with, and what its script is told of
# the deployment.

import os
import sys
from pathlib import Path

import yaml

DIR_SELF = Path(__file__).resolve().parent
sys.path.insert(0, str(DIR_SELF))
from aws_oa_dir import DIR_AWS_OA  # noqa: E402  the repository of the deployment, on the path of python

import aws_utils  # noqa: E402
from aws_utils import PATH_PUBLIC_LINK_UTIL, PROVIDER_FRAME_PATH_LIST, aws_client_make  # noqa: E402,F401  aws_client_make is re-exported for scripts

CONFIG_KEY = "web_note"
DIR_PROJECT = DIR_SELF.parent
DIR_BACKEND = DIR_SELF / "backend"
PATH_PRODUCT_LOCAL = DIR_PROJECT / "product.0.yaml"

# the sub-projects this one stands on, each with the key of its config_gen.yaml
SUB_NAME_SUBSYSTEM = "_doc_page_service"
CONFIG_KEY_SUBSYSTEM = "doc_page_service"
SUB_NAME_AUTH = "_0_auth_cognito"

# the environment variable the script reads the name of the index service from when it is
# loaded (backend/note_service.py: its declaration names the infra services it relies on)
ENV_INDEX_INFRA = "INDEX_INFRA"
ENV_INDEX_REQUIRED = "INDEX_REQUIRED"


def config_load():
    return aws_utils.config_load(DIR_SELF)


def config_gen_load():
    return aws_utils.config_gen_load(DIR_SELF)


def config_gen_save(config_gen):
    aws_utils.config_gen_save(DIR_SELF, config_gen)


def sub_gen_load(sub_name, key):
    """what the ensure script of another sub-project recorded under key, or
    SystemExit naming the script to run first."""
    path = DIR_AWS_OA / sub_name / "config_gen.yaml"
    value = ((yaml.safe_load(path.read_text()) or {}) if path.exists() else {}).get(key)
    if not value:
        raise SystemExit(f"{path} has no {key}: run the ensure scripts of {sub_name} first")
    return value


def subsystem_gen_load():
    """the backend service subsystem of the deployment: its api endpoint, its functions, its roles."""
    return sub_gen_load(SUB_NAME_SUBSYSTEM, CONFIG_KEY_SUBSYSTEM)


def names_build(config):
    """names of the aws resource instances of the sub-project: {prefix}--{resource-name}
    (@aws_oa/doc/aws_oa.md#sub-project-namespace). a bucket name holds no '_', which the
    time stamp of a test prefix has, so the bucket name writes it as '-'."""
    prefix = config["name_prefix"]
    return {
        "prefix": prefix,
        "table_data": f"{prefix}--data",
        "bucket_content": f"{prefix}--content".replace("_", "-").lower(),
        "provider_role": f"{prefix}--provider-role",
        "provider_function": f"{prefix}--provider",
        # the sweep: a schedule of eventbridge scheduler, its group, and the role it invokes the function with
        "schedule_group": f"{prefix}--sweep",
        "schedule_sweep": f"{prefix}--sweep",
        "scheduler_role": f"{prefix}--scheduler-role",
    }


def react_doc_dir_get(config):
    """the react-doc checkout whose service_define.py the provider is declared with:
    react_doc_dir of config.0.yaml (relative to this folder), else REACT_DOC_DIR."""
    given = str(config[CONFIG_KEY].get("react_doc_dir") or "") or os.environ.get("REACT_DOC_DIR", "")
    if not given:
        raise SystemExit("where react-doc lies is not said: web_note.react_doc_dir of config.0.yaml, or REACT_DOC_DIR")
    path = Path(given)
    return (path if path.is_absolute() else DIR_SELF / path).resolve()


def service_define_path_get(config):
    """service_define.py of react-doc: what a service script is declared with (Service, @api)."""
    return react_doc_dir_get(config) / "main" / "service-backend" / "service_define.py"


def module_shared_list_get(config):
    """the files zipped into the provider beside backend/*.py, and put on the path of a
    script that runs the service on this machine."""
    return list(PROVIDER_FRAME_PATH_LIST) + [service_define_path_get(config), PATH_PUBLIC_LINK_UTIL]


def use_build(config):
    """who may hold a space, as the template is first registered."""
    use = config[CONFIG_KEY]["use"]
    return {
        "audience": use["audience"],
        "nameList": list(use.get("name_list") or []),
        "roleList": list(use.get("role_list") or []),
        "instanceCountMax": int(use["instance_count_max"]),
    }


def index_env_build(config):
    """the index service the script names in its declaration, as the environment of
    its function says it (read when the script is loaded)."""
    index = config[CONFIG_KEY].get("index") or {}
    return {ENV_INDEX_INFRA: str(index.get("infra") or ""), ENV_INDEX_REQUIRED: "1" if index.get("is_required") else ""}


def service_config_build(config):
    """what the script is told of the deployment, as one json value
    (context.resource["config"]). keys are in the camelCase of the contract."""
    service = config[CONFIG_KEY]
    limit = service["limit"]
    index = service.get("index") or {}
    return {
        "limit": {
            "vaultCountMax": int(limit["vault_count_max"]),
            "nameLengthMax": int(limit["name_length_max"]),
            "metaSizeMax": int(limit["meta_size_max"]),
            "edgeDataSizeMax": int(limit["edge_data_size_max"]),
            "noteTextSizeMax": int(limit["note_text_size_max"]),
            "assetSizeMax": int(limit["asset_size_max"]),
            "linkCountMax": int(limit["link_count_max"]),
            "listLimitDefault": int(limit["list_limit_default"]),
            "listLimitMax": int(limit["list_limit_max"]),
            "searchLimitMax": int(limit["search_limit_max"]),
            "nodeListCountMax": int(limit["node_list_count_max"]),
            "graphNodeCountMax": int(limit["graph_node_count_max"]),
            "treeDepthMax": int(limit["tree_depth_max"]),
            "graphDepthMax": int(limit["graph_depth_max"]),
            "writeTryMax": int(limit["write_try_max"]),
            "registryFileSizeMax": int(limit["registry_file_size_max"]),
            "registryFileCountMax": int(limit["registry_file_count_max"]),
        },
        "note": {"textInlineMax": int(service["note"]["text_inline_max"])},
        "url": {"expireSec": int(service["url"]["expire_sec"]), "uploadExpireSec": int(service["url"]["upload_expire_sec"])},
        "trash": {"retainDayDefault": int(service["trash"]["retain_day_default"]), "uploadPendingHour": int(service["trash"]["upload_pending_hour"])},
        "index": {"infra": str(index.get("infra") or ""), "isRequired": bool(index.get("is_required"))},
    }


def operator_user_id_get():
    """the operator account of this deployment: operator.userId of ../product.0.yaml
    (git-ignored), '' when it is not said."""
    if not PATH_PRODUCT_LOCAL.is_file():
        return ""
    held = yaml.safe_load(PATH_PRODUCT_LOCAL.read_text(encoding="utf-8")) or {}
    return str((held.get("operator") or {}).get("userId") or "")
