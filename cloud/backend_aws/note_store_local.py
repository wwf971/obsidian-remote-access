# the provider of web-note on this machine, without aws: the script behind the frame of a
# provider, on a table and a bucket in memory. what test.py runs and local_serve.py
# serves, and the proof that the script needs nothing of aws.
#
#   provider_local_make(config=None, config_patch=None, bucket_url_base="", time_ms_get=None,
#                       subsystem_call=None, index_infra=None, is_index_required=None)
#     -> (provider, resource)
#        provider   aws_utils.service_provider_util.ServiceProvider over the script
#        resource   what the script is handed: table (TableMemory), bucket (BucketMemory), config
#        subsystem_call   how the script reaches the subsystem at the door between subsystems (the
#                   index service): subsystem_call_local_make(subsystem) of
#                   @aws_oa/_doc_page_service/service_store_local.py; None: names are not indexed
#        index_infra, is_index_required   the index service the script names; absent: what the
#                   config says (index.infra, index.is_required)
#   template_local_build(config=None) -> (template name, template, use)
#        what the template is registered with at a subsystem of this machine (audience account)
#   path_local_add(config)      the modules of the provider importable by their top level
#                               names, as its lambda has them
#   manage_local(provider, **event)   an event of whoever runs the backend (the sweep, the registry)
#   package_publish_local(provider, dir_package)   a built package of components (a folder holding
#                               manifest.json and its files) published into the registry in memory

import hashlib
import json
import sys
import time
from pathlib import Path

DIR_SELF = Path(__file__).resolve().parent
sys.path.insert(0, str(DIR_SELF))
from aws_oa_dir import DIR_AWS_OA  # noqa: E402,F401  the repository of the deployment, on the path of python

from config_gen import CONFIG_KEY, DIR_BACKEND, config_load, service_config_build, service_define_path_get, use_build  # noqa: E402

TEMPLATE_DESCRIPTION = "Notes that live in the cloud: MDX notes gathered under topics, with versions, relationships and an ordered history of every change"
BUCKET_NAME_LOCAL = "content"
MANIFEST_FILE_NAME = "manifest.json"


def path_local_add(config=None):
    """the backend of this project, the standalone modules of aws_utils (remote_local_util
    puts those on the path), and service_define.py of react-doc as the module
    "service_define", by their top level names."""
    import aws_utils.remote_local_util  # noqa: F401  for what it puts on the path
    from aws_utils.service_register_util import service_define_load

    if str(DIR_BACKEND) not in sys.path:
        sys.path.insert(0, str(DIR_BACKEND))
    service_define_load(service_define_path_get(config or config_load()).parents[2])


def provider_local_make(config=None, config_patch=None, bucket_url_base="", time_ms_get=None, subsystem_call=None, index_infra=None, is_index_required=None):
    config = config or config_load()
    path_local_add(config)
    from aws_utils import dict_update_deep
    from note_cloud import BucketMemory, TableMemory
    from note_service import service_class_build
    from service_provider_util import ServiceProvider

    service_config = service_config_build(config)
    dict_update_deep(service_config, config_patch or {})
    if index_infra is not None:
        service_config["index"]["infra"] = index_infra
    if is_index_required is not None:
        service_config["index"]["isRequired"] = bool(is_index_required)
    if subsystem_call is None:
        # no way to other services: the script names no index service
        service_config["index"] = {"infra": "", "isRequired": False}
    resource = {"table": TableMemory(), "bucket": BucketMemory(bucket_url_base, BUCKET_NAME_LOCAL), "config": service_config}
    service_class = service_class_build(service_config["index"]["infra"], service_config["index"]["isRequired"])
    return ServiceProvider(service_class, lambda: resource, subsystem_call, time_ms_get or (lambda: int(time.time() * 1000))), resource


def template_local_build(config=None):
    config = config or config_load()
    use = dict(use_build(config), audience="account", nameList=[], roleList=[])
    return config[CONFIG_KEY]["template_name"], {"kind": "app", "description": TEMPLATE_DESCRIPTION, "config": {}}, use


def manage_local(provider, **event):
    from note_space import EVENT_KIND_MANAGE, manage_event

    return manage_event(dict(event, kind=EVENT_KIND_MANAGE), provider)


def package_dir_list_find(dir_given):
    """the built packages a folder names: itself when it holds a manifest, else each folder
    directly in it that does."""
    dir_given = Path(dir_given)
    if (dir_given / MANIFEST_FILE_NAME).is_file():
        return [dir_given]
    return sorted(one for one in dir_given.iterdir() if one.is_dir() and (one / MANIFEST_FILE_NAME).is_file()) if dir_given.is_dir() else []


def manifest_read(dir_package):
    """the manifest of a built package, with every file it names read and checked against it
    -> (manifest, { file name: bytes }). raises ValueError saying what does not fit."""
    dir_package = Path(dir_package)
    path_manifest = dir_package / MANIFEST_FILE_NAME
    if not path_manifest.is_file():
        raise ValueError(f"{dir_package} holds no {MANIFEST_FILE_NAME}: build the package first")
    manifest = json.loads(path_manifest.read_text(encoding="utf-8"))
    data_by_name = {}
    for one in manifest.get("fileList") or []:
        path_file = dir_package / str(one.get("name") or "")
        if not path_file.is_file():
            raise ValueError(f"{dir_package}: the manifest names the file {one.get('name')}, which is not there")
        data = path_file.read_bytes()
        if len(data) != one.get("size") or hashlib.sha256(data).hexdigest() != one.get("hash"):
            raise ValueError(f"{path_file} is not the file its manifest says (its size or its sha256 differs): build the package again")
        data_by_name[one["name"]] = data
    return manifest, data_by_name


def package_publish_local(provider, dir_package, registry_id="system"):
    """a built package published into the registry of a provider of this machine -> the
    package as listed; one that is listed already is left as it is (None)."""
    manifest, data_by_name = manifest_read(dir_package)
    answer = manage_local(provider, op="registryPackagePut", registryId=registry_id, manifest=manifest)
    if answer["code"] == -2:
        return None
    if answer["code"] != 0:
        raise ValueError(f"{dir_package}: {answer.get('message')}")
    bucket = provider.resource_get()["bucket"]
    for name, upload in answer["data"]["uploadByName"].items():
        bucket.put(upload["key"], data_by_name[name], upload["headerByName"]["Content-Type"])
    answer = manage_local(provider, op="registryPackageCommit", registryId=registry_id, name=manifest["name"], version=manifest["version"])
    if answer["code"] != 0:
        raise ValueError(f"{dir_package}: {answer.get('message')}")
    return answer["data"]["package"]
