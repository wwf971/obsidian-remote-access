# a built package of components published to the registry of the deployment
# (@cloud/doc/web-note-component.md#publishing). the package is built elsewhere
# (@Yamd/code-mirror/mdx-comp-packages: a folder holding manifest.json and the files it
# names); here it is handed to the provider, which keeps it.
#
#   python3 registry_publish.py --package-dir DIR [--package-dir DIR ...]
#                                      each DIR: a built package, or a folder of built packages.
#                                      for each: its files are read and compared with its manifest (size,
#                                      sha256); the version is announced to the provider, which answers
#                                      where each file is PUT; the files are uploaded; the provider reads
#                                      them back, compares them with the manifest, and lists the version.
#                                      a version that is listed already is left as it is (a version, once
#                                      published, does not change: publish the next one)
#   python3 registry_publish.py --list                    the packages of the registry
#   python3 registry_publish.py --withdraw NAME VERSION   a version taken out: its files removed; a vault
#                                                         that picked it is told that it is gone
#   --registry ID                      the registry; absent: system, the registry of the deployment
#
# the provider is asked by invoking its function ({ kind: "web-note", op }: backend/note_space.py,
# manage_event), as whoever may invoke it: the deploy user. no account of the user pool can
# write the registry of the deployment. run after ensure_architect.py.

import argparse
import json
import sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

DIR_SELF = Path(__file__).resolve().parent
sys.path.insert(0, str(DIR_SELF))
from aws_oa_dir import DIR_AWS_OA  # noqa: E402,F401  the repository of the deployment, on the path of python

from config_gen import CONFIG_KEY, aws_client_make, config_gen_load, config_load  # noqa: E402
from note_store_local import manifest_read, package_dir_list_find  # noqa: E402

REGISTRY_DEFAULT = "system"
CODE_EXISTS = -2


class Provider:
    """the provider function, asked as whoever runs the backend asks it."""

    def __init__(self, config, function_name):
        self.client = aws_client_make(config, "lambda")
        self.function_name = function_name

    def manage(self, op, **more):
        answer = self.client.invoke(FunctionName=self.function_name, InvocationType="RequestResponse", Payload=json.dumps(dict({"kind": "web-note", "op": op}, **more)).encode("utf-8"))
        payload = json.loads(answer["Payload"].read().decode("utf-8"))
        if answer.get("FunctionError") or not isinstance(payload, dict) or "code" not in payload:
            raise SystemExit(f"the function failed at {op}: {json.dumps(payload)[:400]}")
        return payload

    def data(self, op, **more):
        answer = self.manage(op, **more)
        if answer["code"] != 0:
            raise SystemExit(f"{op} answered {answer['code']}: {answer.get('message')} {json.dumps(answer.get('data'), ensure_ascii=False) if answer.get('data') else ''}")
        return answer["data"]


def file_put(url, header_by_name, data):
    try:
        with urlopen(Request(url, data=data, headers=dict(header_by_name), method="PUT"), timeout=120) as answer:
            return answer.status
    except HTTPError as error:
        return error.code


def package_publish(provider, registry_id, dir_package):
    """-> the package as listed; None when that version is listed already."""
    try:
        manifest, data_by_name = manifest_read(dir_package)
    except (ValueError, OSError) as error:
        raise SystemExit(str(error))
    print(f"{manifest.get('name')} {manifest.get('version')} ({dir_package})")
    answer = provider.manage("registryPackagePut", registryId=registry_id, manifest=manifest)
    if answer["code"] == CODE_EXISTS:
        print(f"  left as it is: {answer.get('message')}")
        return None
    if answer["code"] != 0:
        raise SystemExit(f"  not announced ({answer['code']}): {answer.get('message')}")
    for name, upload in answer["data"]["uploadByName"].items():
        status = file_put(upload["url"], upload["headerByName"], data_by_name[name])
        if status != 200:
            raise SystemExit(f"  the bucket answered {status} to the upload of {name}: nothing is listed")
        print(f"  uploaded {name} ({len(data_by_name[name])} bytes)")
    package = provider.data("registryPackageCommit", registryId=registry_id, name=manifest["name"], version=manifest["version"])["package"]
    print(f"  listed: {', '.join(comp['name'] for comp in package['compList'])}")
    return package


def main():
    parser = argparse.ArgumentParser(description="publish built packages of components to the registry of the deployment")
    parser.add_argument("--package-dir", action="append", default=[], help="a built package (a folder holding manifest.json), or a folder of them; several times for several")
    parser.add_argument("--list", action="store_true", help="the packages of the registry")
    parser.add_argument("--withdraw", nargs=2, metavar=("NAME", "VERSION"), help="take a version out of the registry")
    parser.add_argument("--registry", default=REGISTRY_DEFAULT, help=f"the registry ({REGISTRY_DEFAULT})")
    args = parser.parse_args()
    if not (args.package_dir or args.list or args.withdraw):
        parser.error("say what to do: --package-dir DIR, --list, or --withdraw NAME VERSION")
    gen = config_gen_load().get(CONFIG_KEY) or {}
    if not gen.get("provider_function_arn"):
        raise SystemExit("config_gen.yaml has no provider function: run ensure_architect.py first")
    provider = Provider(config_load(), gen["provider_function"])
    if args.withdraw:
        package = provider.data("registryPackageWithdraw", registryId=args.registry, name=args.withdraw[0], version=args.withdraw[1])["package"]
        print(f"withdrawn: {package['name']} {package['version']}")
    for dir_given in args.package_dir:
        dir_list = package_dir_list_find(dir_given)
        if not dir_list:
            raise SystemExit(f"no built package in {dir_given}: a package is a folder holding manifest.json (build it first)")
        for dir_package in dir_list:
            package_publish(provider, args.registry, dir_package)
    if args.list or args.package_dir or args.withdraw:
        for package in provider.data("registryPackageList", registryId=args.registry)["packageList"]:
            print(f"{package['name']}  {package['version']}  ({', '.join(package.get('versionList') or [])})  {', '.join(comp['name'] for comp in package['compList'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
