# web-note on this machine, without aws: the backend service subsystem of
# @aws_oa/_doc_page_service in memory with the template "web-note" registered, the
# provider behind it on a table and a bucket in memory, and the index service
# (@aws_oa/_doc_page_index: text-index) beside it on an engine in memory. for a look at the
# portals (../package, served as a doc page: launch-dev web-note) and for developing
# against the real answers.
#
#   python3 local_serve.py [--port 45256] [--seed] [--package-dir DIR ...]
#
#   --seed            the local account holds a space with one vault, "Sample vault", that shows
#                     everything: topics in a tree, a timeline, notes whose texts name each other, a
#                     picture two notes show, side topics, a relationship a person made with JSON
#                     on its edges, a note bound to a version of its topic, versions, things in the
#                     trash (note_seed.py)
#   --package-dir DIR a built package of components (a folder holding manifest.json and its files,
#                     as @Yamd/code-mirror/mdx-comp-packages builds one), or a folder of such folders:
#                     published into the registry "system" when the stack starts; the seeded vault
#                     picks every one of them. given several times for several. none: the registry
#                     is empty, and everything else works
#
# everything is in memory and gone when this stops. nobody signs in: every request is the
# local account (the status of the subsystem says auth.kind "none", so a page asks for no
# session).
#
#   GET /__object/content/{key}   an object of the bucket: what a signed address of s3 answers
#   PUT /__object/content/{key}   an upload to the address assetCreate answered: refused (403) for a
#                                 body of another size or type than it was made for, as s3 does
#   POST /__local/sweep           the daily job, now: { budgetSec? }

import argparse
import json
import signal
import sys
import time
from pathlib import Path
from urllib.parse import unquote

DIR_SELF = Path(__file__).resolve().parent
sys.path.insert(0, str(DIR_SELF))
from aws_oa_dir import DIR_AWS_OA  # noqa: E402  the repository of the deployment, on the path of python

from config_gen import config_load  # noqa: E402
from note_seed import seed  # noqa: E402
from note_store_local import BUCKET_NAME_LOCAL, manage_local, package_dir_list_find, package_publish_local, path_local_add, provider_local_make, template_local_build  # noqa: E402

PORT_DEFAULT = 45256
ROUTE_SWEEP = "/__local/sweep"


def package_list_publish(provider, dir_given_list):
    """the built packages of the folders given, published into the registry in memory -> the picks of them."""
    pick_list = []
    for dir_given in dir_given_list:
        dir_list = package_dir_list_find(dir_given)
        if not dir_list:
            print(f"  (no built package in {dir_given}: a package is a folder holding manifest.json; build it first)")
        for dir_package in dir_list:
            try:
                package = package_publish_local(provider, dir_package)
            except (ValueError, OSError) as error:
                print(f"  (the package of {dir_package} was not published: {error})")
                continue
            if package is not None:
                pick_list.append({"registryId": package["registryId"], "name": package["name"], "version": "latest"})
                print(f"published the package {package['name']} {package['version']} ({', '.join(comp['name'] for comp in package['compList'])}) into the registry {package['registryId']}")
    return pick_list


def main():
    parser = argparse.ArgumentParser(description="web-note on this machine, in memory")
    parser.add_argument("--port", type=int, default=PORT_DEFAULT)
    parser.add_argument("--seed", action="store_true", help="the local account holds a space with a vault that shows everything")
    parser.add_argument("--package-dir", action="append", default=[], help="a built package of components, or a folder of them: published into the registry (several times for several)")
    args = parser.parse_args()

    config = config_load()
    path_local_add(config)
    from aws_utils.remote_local_util import OBJECT_ROUTE, USER_ID_LOCAL, ThreadRunner, claims_local_build, local_serve, sub_module_load

    url_base = f"http://127.0.0.1:{args.port}"
    subsystem_local = sub_module_load(DIR_AWS_OA / "_doc_page_service", "service_store_local")
    runner = ThreadRunner()
    subsystem, _db = subsystem_local.subsystem_local_make(runner=runner)
    runner.service = subsystem

    # the index service, on an engine in memory: what the provider asks by the name of its config
    index_local = sub_module_load(DIR_AWS_OA / "_doc_page_index", "index_store_local")
    index_provider, index_resource = index_local.provider_local_make()
    from index_engine_memory import EngineMemory  # importable once the index service was made

    index_name, index_template, index_use = index_local.template_local_build()
    subsystem_local.template_register_local(subsystem, index_name, index_provider.handle, index_template, index_use)
    index_local.engine_register_local(index_resource, "memory", EngineMemory())

    provider, resource = provider_local_make(
        config, bucket_url_base=f"{url_base}{OBJECT_ROUTE.rstrip('/')}", subsystem_call=subsystem_local.subsystem_call_local_make(subsystem),
        index_infra=index_name, is_index_required=True,
    )
    template_name, template, use = template_local_build(config)
    subsystem_local.template_register_local(subsystem, template_name, provider.handle, template, use)
    claims = claims_local_build(USER_ID_LOCAL, [])
    bucket = resource["bucket"]
    # stopped by a signal (launch-dev, kill), it ends as by Ctrl+C
    signal.signal(signal.SIGTERM, lambda _signum, _frame: sys.exit(0))

    def ask(method, path, call_args):
        _status, answer = subsystem.request(method, path, call_args if method == "GET" else {}, call_args if method == "POST" else {}, claims, {})
        if answer["code"] != 0:
            raise SystemExit(f"{method} {path} {call_args.get('api') or ''} answered {answer['code']}: {answer.get('message')} {answer.get('data') or ''}")
        return answer["data"]

    pick_list = package_list_publish(provider, args.package_dir)
    if args.seed:
        service_id = ask("POST", "/instance/create", {"templateName": template_name})["instance"]["serviceId"]

        def api(api_name, **params):
            return ask("POST", "/api/call", {"target": {"serviceId": service_id}, "api": api_name, "params": {key: value for key, value in params.items() if value is not None}})

        def upload(url, header_by_name, data):
            # the address is of this server, which does not listen yet: the bytes go where a PUT would put them
            key = unquote(url.split(f"{OBJECT_ROUTE}{BUCKET_NAME_LOCAL}/", 1)[1])
            if bucket.put_signed(key, data, header_by_name["Content-Type"]) != 200:
                raise SystemExit(f"the bucket refused the upload of {key}")

        made = seed(api, upload, pick_list, int(time.time() * 1000))
        print(f"seeded the space {service_id}: the vault \"Sample vault\" ({made['vaultId']}), {made['seq']} events, {len(pick_list)} package(s) of components picked")
    else:
        print("no space yet: the page makes one (or run with --seed)")

    def route_extra(url, _header_dict):
        """an object of the bucket in memory, as a signed address of s3 answers it (the text of
        a note lies gzip there: answered with its encoding, so a browser reads the text)."""
        prefix = f"{OBJECT_ROUTE}{BUCKET_NAME_LOCAL}/"
        if not url.path.startswith(prefix):
            return None
        found = bucket.object_get(unquote(url.path[len(prefix):]))
        if found is None:
            return 404, b'{"code":-3,"message":"no such object"}', "application/json; charset=utf-8", {}
        header_dict = {"Content-Encoding": found["contentEncoding"]} if found.get("contentEncoding") else {}
        return 200, found["data"], found.get("contentType") or "application/octet-stream", header_dict

    class SubsystemWithSweep:
        """the subsystem, with one route of this machine before its own: the daily job asked now."""

        def __getattr__(self, name):
            return getattr(subsystem, name)

        def request(self, method, path, query, body, who, header_dict):
            if method == "POST" and path == ROUTE_SWEEP:
                return 200, manage_local(provider, op="sweep", budgetSec=(body or {}).get("budgetSec"))
            return subsystem.request(method, path, query, body, who, header_dict)

    print(f"a doc page names this backend by {url_base} (the backend type remote-service.subsystem) and relies on the template {template_name}")
    print(f"  the daily job, now: curl -X POST {url_base}{ROUTE_SWEEP} -d '{json.dumps({})}'")
    local_serve(SubsystemWithSweep(), claims, args.port, [bucket], "web-note on this machine (the backend service subsystem, the templates web-note and text-index)", route_extra=route_extra)


if __name__ == "__main__":
    main()
