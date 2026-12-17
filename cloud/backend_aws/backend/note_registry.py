# the component registries of web-note: named sets of published packages of components
# (@cloud/doc/web-note-component.md). a package is built elsewhere into files and a
# manifest (@Yamd/code-mirror/doc/comp-package.md); a registry keeps each version: its
# manifest in a row, its files in the bucket.
#
#   rows      r#{registryId} / registry               the registry
#             r#{registryId} / pkg#{name}             a package: its newest listed version, its versions
#             r#{registryId} / pkg#{name}#v#{version} a version: its manifest, its state
#   objects   registry/{registryId}/{name}/{version}/{file}
#
#   a version is  pending   announced (package_put): its files are being uploaded
#                 listed    its files are there, each of the size and the sha256 its manifest says
#                           (package_commit): a page may load it. IT NEVER CHANGES
#                 withdrawn taken out (package_withdraw): a vault that picked it is told it is gone
#
# the registry of the deployment ("system") is the one registry for now: read by every
# account, written by whoever operates the deployment (note_space.manage_event).
#
# standalone: the standard library, note_protocol.py.

import hashlib
import json
import re

from note_protocol import (
    CODE_BAD,
    CODE_CONFLICT,
    CODE_LIMIT,
    CODE_NOT_FOUND,
    CODE_NOT_READY,
    CODE_REFUSED,
    REASON_EXISTS,
    REASON_HASH_DIFFERS,
    REASON_NOT_UPLOADED,
    REASON_PACKAGE_GONE,
    REASON_SIZE_DIFFERS,
    SK_PACKAGE_PREFIX,
    SK_REGISTRY,
    pk_registry,
    registry_key,
    sk_package,
    sk_package_version,
)
from note_vault import NoteError

REGISTRY_SYSTEM = "system"
REGISTRY_SYSTEM_LABEL = "Components of the deployment"
REGISTRY_SYSTEM_SAYS = "the packages of components whoever operates this deployment published: every account may pick from them"

STATE_PENDING = "pending"
STATE_LISTED = "listed"
STATE_WITHDRAWN = "withdrawn"

FORMAT_VERSION = 1
NAME_REGEX = re.compile(r"^[a-z][a-z0-9-]{0,39}$")
VERSION_REGEX = re.compile(r"^\d{1,6}\.\d{1,6}\.\d{1,6}$")
COMP_NAME_REGEX = re.compile(r"^[A-Z][A-Za-z0-9]{0,59}$")
FILE_NAME_REGEX = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
HASH_REGEX = re.compile(r"^[0-9a-f]{64}$")
ROLE_MODULE = "module"
ROLE_STYLE = "style"
TYPE_BY_ROLE = {ROLE_MODULE: "text/javascript; charset=utf-8", ROLE_STYLE: "text/css; charset=utf-8"}
MANIFEST_SIZE_MAX = 65536
COMP_COUNT_MAX = 100
VERSION_LATEST = "latest"


def version_key(version):
    return tuple(int(part) for part in version.split("."))


def manifest_check(manifest, file_size_max, file_count_max):
    """a manifest as given -> as kept; raises NoteError for one that does not read."""
    if not isinstance(manifest, dict):
        raise NoteError(CODE_BAD, "manifest is an object")
    if manifest.get("formatVersion") != FORMAT_VERSION:
        raise NoteError(CODE_BAD, f"the manifest is of format {manifest.get('formatVersion')}: this registry reads format {FORMAT_VERSION}")
    if not NAME_REGEX.match(str(manifest.get("name") or "")):
        raise NoteError(CODE_BAD, "the name of a package is lowercase letters, digits and hyphens, a letter first")
    if not VERSION_REGEX.match(str(manifest.get("version") or "")):
        raise NoteError(CODE_BAD, "the version of a package is three numbers, as 1.2.0")
    if len(json.dumps(manifest, ensure_ascii=False).encode("utf-8")) > MANIFEST_SIZE_MAX:
        raise NoteError(CODE_LIMIT, f"a manifest holds {MANIFEST_SIZE_MAX} bytes at most", {"limit": "manifestSizeMax"})
    comp_list = manifest.get("compList")
    if not isinstance(comp_list, list) or not comp_list or len(comp_list) > COMP_COUNT_MAX:
        raise NoteError(CODE_BAD, f"compList names the components of the package: 1 to {COMP_COUNT_MAX}")
    for comp in comp_list:
        if not isinstance(comp, dict) or not COMP_NAME_REGEX.match(str(comp.get("name") or "")):
            raise NoteError(CODE_BAD, "a component is named as its tag is written: letters and digits, a capital first")
    if len({comp["name"] for comp in comp_list}) != len(comp_list):
        raise NoteError(CODE_BAD, "two components of the package have one name")
    file_list = manifest.get("fileList")
    if not isinstance(file_list, list) or not file_list or len(file_list) > file_count_max:
        raise NoteError(CODE_BAD, f"fileList names the files of the package: 1 to {file_count_max}")
    for one in file_list:
        if (
            not isinstance(one, dict) or not FILE_NAME_REGEX.match(str(one.get("name") or "")) or one.get("role") not in TYPE_BY_ROLE
            or isinstance(one.get("size"), bool) or not isinstance(one.get("size"), int) or one["size"] < 1 or not HASH_REGEX.match(str(one.get("hash") or ""))
        ):
            raise NoteError(CODE_BAD, f"a file of a package is {{ name, role: {ROLE_MODULE} | {ROLE_STYLE}, size, hash }}: hash the sha256 of its bytes, in hex")
        if one["size"] > file_size_max:
            raise NoteError(CODE_LIMIT, f"a file of a package holds {file_size_max} bytes at most: {one['name']}", {"limit": "registryFileSizeMax"})
    if len({one["name"] for one in file_list}) != len(file_list):
        raise NoteError(CODE_BAD, "two files of the package have one name")
    if len([one for one in file_list if one["role"] == ROLE_MODULE]) != 1:
        raise NoteError(CODE_BAD, "a package has exactly one module")
    kept = dict(manifest)
    kept["label"] = str(manifest.get("label") or manifest["name"])
    kept["says"] = str(manifest.get("says") or "")
    kept["hostApiVersion"] = int(manifest.get("hostApiVersion") or 1)
    return kept


def package_public(row, version_list=None):
    """a version of a package as a page reads it."""
    manifest = row.get("manifest") or {}
    package = {
        "registryId": row["registryId"], "name": row["name"], "version": row["version"], "state": row.get("state") or STATE_LISTED,
        "label": manifest.get("label") or row["name"], "says": manifest.get("says") or "",
        "formatVersion": manifest.get("formatVersion") or FORMAT_VERSION, "hostApiVersion": manifest.get("hostApiVersion") or 1,
        "compList": list(manifest.get("compList") or []), "fileList": list(manifest.get("fileList") or []), "timeMs": row.get("timeMs") or 0,
    }
    if version_list is not None:
        package["versionList"] = list(version_list)
    return package


class Registry:
    """table, bucket: of note_cloud.py. config: the limits and how long an address holds."""

    def __init__(self, table, bucket, config, time_ms):
        self.table = table
        self.bucket = bucket
        self.config = config
        self.time_ms = int(time_ms)

    # ---------------------------------------------------------------- reading

    def registry_check(self, registry_id):
        if registry_id != REGISTRY_SYSTEM:
            raise NoteError(CODE_NOT_FOUND, "no such registry")
        return registry_id

    def registry_list(self):
        row = self.table.get(pk_registry(REGISTRY_SYSTEM), SK_REGISTRY) or {}
        head_list = self.head_row_list(REGISTRY_SYSTEM)
        return {"registryList": [{
            "registryId": REGISTRY_SYSTEM, "label": row.get("label") or REGISTRY_SYSTEM_LABEL, "says": row.get("says") or REGISTRY_SYSTEM_SAYS,
            "isWritable": False, "packageCount": len([head for head in head_list if head.get("version")]),
        }]}

    def head_row_list(self, registry_id):
        return [row for row in self.table.query_all(pk_registry(registry_id), sk_prefix=SK_PACKAGE_PREFIX) if "#v#" not in row["sk"]]

    def package_list(self, registry_id):
        """the packages of a registry: each at its newest listed version, with the versions it has."""
        self.registry_check(registry_id)
        head_list = [head for head in self.head_row_list(registry_id) if head.get("version")]
        row_by_key = self.table.batch_get([(pk_registry(registry_id), sk_package_version(head["name"], head["version"])) for head in head_list])
        package_list = []
        for head in sorted(head_list, key=lambda head: head["name"]):
            row = row_by_key.get((pk_registry(registry_id), sk_package_version(head["name"], head["version"])))
            if row is not None:
                package_list.append(package_public(row, head.get("versionList") or []))
        return {"packageList": package_list}

    def version_row_get(self, registry_id, name, version):
        return self.table.get(pk_registry(registry_id), sk_package_version(name, version))

    def pick_resolve(self, pick):
        """a pick of a vault ({ registryId, name, version }) -> { pick, package, fileUrlByName },
        or { pick, package: None, fileUrlByName: {}, problem } when what it names is gone."""
        registry_id, name, version = pick.get("registryId"), pick.get("name"), pick.get("version") or VERSION_LATEST

        def gone(message):
            return {"pick": dict(pick), "package": None, "fileUrlByName": {}, "problem": {"code": CODE_NOT_FOUND, "reason": REASON_PACKAGE_GONE, "message": message}}

        if registry_id != REGISTRY_SYSTEM:
            return gone(f"the registry {registry_id} is not there")
        if version == VERSION_LATEST:
            head = self.table.get(pk_registry(registry_id), sk_package(name)) or {}
            version = head.get("version") or ""
            if not version:
                return gone(f"the registry has no package {name}")
        row = self.version_row_get(registry_id, name, version)
        if row is None or row.get("state") != STATE_LISTED:
            return gone(f"the version {version} of the package {name} was withdrawn" if row is not None and row.get("state") == STATE_WITHDRAWN else f"the registry has no version {version} of the package {name}")
        expire_sec = int(self.config["url"]["expireSec"])
        url_by_name = {
            one["name"]: self.bucket.url_get(registry_key(registry_id, name, version, one["name"]), expire_sec, TYPE_BY_ROLE.get(one["role"]))
            for one in (row.get("manifest") or {}).get("fileList") or []
        }
        return {"pick": dict(pick), "package": package_public(row), "fileUrlByName": url_by_name}

    # ------------------------------------------------------------- publishing

    def package_put(self, registry_id, manifest):
        """a version announced -> where each of its files is PUT. a version that is listed is
        refused: a version, once published, does not change."""
        self.registry_check(registry_id)
        limit = self.config["limit"]
        manifest = manifest_check(manifest, int(limit["registryFileSizeMax"]), int(limit["registryFileCountMax"]))
        name, version = manifest["name"], manifest["version"]
        held = self.version_row_get(registry_id, name, version)
        if held is not None and held.get("state") in (STATE_LISTED, STATE_WITHDRAWN):
            raise NoteError(CODE_CONFLICT, f"the version {version} of the package {name} was published: a version does not change, publish the next one", {"reason": REASON_EXISTS})
        self.table.put({
            "pk": pk_registry(registry_id), "sk": sk_package_version(name, version), "registryId": registry_id, "name": name, "version": version,
            "state": STATE_PENDING, "manifest": manifest, "timeMs": self.time_ms,
        })
        if self.table.get(pk_registry(registry_id), SK_REGISTRY) is None:
            self.table.put({"pk": pk_registry(registry_id), "sk": SK_REGISTRY, "registryId": registry_id, "label": REGISTRY_SYSTEM_LABEL, "says": REGISTRY_SYSTEM_SAYS, "timeMs": self.time_ms})
        expire_sec = int(self.config["url"]["uploadExpireSec"])
        upload_by_name = {}
        for one in manifest["fileList"]:
            content_type = TYPE_BY_ROLE[one["role"]]
            upload_by_name[one["name"]] = {
                "url": self.bucket.url_put(registry_key(registry_id, name, version, one["name"]), expire_sec, one["size"], content_type),
                "headerByName": {"Content-Type": content_type}, "key": registry_key(registry_id, name, version, one["name"]),
            }
        return {"uploadByName": upload_by_name, "expireMs": self.time_ms + expire_sec * 1000}

    def package_commit(self, registry_id, name, version):
        """the files of an announced version are in the bucket: each read and compared with the
        size and the sha256 its manifest says, then the version is listed."""
        self.registry_check(registry_id)
        row = self.version_row_get(registry_id, name, version) if isinstance(name, str) and isinstance(version, str) else None
        if row is None:
            raise NoteError(CODE_NOT_FOUND, "no such version of a package was announced")
        if row.get("state") == STATE_LISTED:
            return {"package": package_public(row)}
        if row.get("state") == STATE_WITHDRAWN:
            raise NoteError(CODE_REFUSED, f"the version {version} of the package {name} was withdrawn", {"reason": REASON_PACKAGE_GONE})
        for one in row["manifest"]["fileList"]:
            data = self.bucket.get(registry_key(registry_id, name, version, one["name"]))
            if data is None:
                raise NoteError(CODE_NOT_READY, f"the file {one['name']} is not in the bucket yet", {"reason": REASON_NOT_UPLOADED, "file": one["name"]})
            if len(data) != one["size"]:
                raise NoteError(CODE_BAD, f"the file {one['name']} holds {len(data)} bytes, its manifest says {one['size']}", {"reason": REASON_SIZE_DIFFERS, "file": one["name"]})
            if hashlib.sha256(data).hexdigest() != one["hash"]:
                raise NoteError(CODE_BAD, f"the sha256 of the file {one['name']} is not the one its manifest says", {"reason": REASON_HASH_DIFFERS, "file": one["name"]})
        row.update({"state": STATE_LISTED, "timeMs": self.time_ms})
        self.table.put(row)
        self.head_settle(registry_id, name)
        return {"package": package_public(row)}

    def package_withdraw(self, registry_id, name, version):
        self.registry_check(registry_id)
        row = self.version_row_get(registry_id, name, version) if isinstance(name, str) and isinstance(version, str) else None
        if row is None:
            raise NoteError(CODE_NOT_FOUND, "no such version of a package")
        row.update({"state": STATE_WITHDRAWN, "timeWithdrawnMs": self.time_ms})
        self.table.put(row)
        for one in (row.get("manifest") or {}).get("fileList") or []:
            self.bucket.delete(registry_key(registry_id, name, version, one["name"]))
        self.head_settle(registry_id, name)
        return {"package": package_public(row)}

    def head_settle(self, registry_id, name):
        """the row of a package made what its versions say: its listed versions, the newest first."""
        row_list = self.table.query_all(pk_registry(registry_id), sk_prefix=f"{sk_package(name)}#v#")
        listed = sorted([row["version"] for row in row_list if row.get("state") == STATE_LISTED], key=version_key, reverse=True)
        manifest = next((row.get("manifest") or {} for row in row_list if listed and row["version"] == listed[0]), {})
        self.table.put({
            "pk": pk_registry(registry_id), "sk": sk_package(name), "registryId": registry_id, "name": name, "version": listed[0] if listed else "",
            "versionList": listed, "label": manifest.get("label") or name, "says": manifest.get("says") or "", "timeMs": self.time_ms,
        })
