# how the agent reaches files: one small interface, two ways.
#
#   MountAccess   a folder of this machine (a disk, a share the agent or somebody else mounted)
#   SmbAccess     a folder of a share of the local network, asked by smb requests: nothing is
#                 mounted, so it works in a plain container and without root
#
# an access is rooted at one folder (the root of a vault, or a folder looked around in);
# every path given to it is relative to that root, "/" between its parts, and never leaves it.
#
#   list(rel) -> [{ name, isDir, size, mtimeMs }]     one folder, WITHOUT a request per file:
#                                                     what a scan walks with
#   stat(rel) -> { size, mtimeMs, isDir } | None      read(rel) -> bytes        is_dir(rel)
#   describe() -> what it is, without anything secret
#
# what changes a vault (a vault in editable mode: agent_move.py), the same way for both:
#   writable_why() -> '' | why the agent may not write there (a share mounted read only, the
#                     machine seen read only from a container)
#   mkdir(rel)        a folder, and the folders above it that are missing
#   rename(old, new)  refused when something is at new already; a rename that changes only the
#                     case of a name goes through a temporary name (a disk that ignores case)
#   write(rel, data)  whole, never half: written to a temporary file beside it, renamed over it
#
# START READING HERE: access_make(spec, config) turns the access a vault names into one of the two.
#
#   { kind: mount, path }              an absolute path of the machine. in a container the machine
#                                      is seen below config.host_root ("/host")
#   { kind: mount, mountName, path }   a path inside a share the agent mounted ({dir}/mnt/{mountName})
#   { kind: smb, location, path }      a path inside the share of a network place the agent knows by
#                                      name (its config: locationList); a request carries no password

import errno
import os
import secrets
import stat as stat_module
import threading

from agent_error import CODE_BAD, CODE_NOT_FOUND, CODE_NOT_READY, AgentError
from remote_protocol import ACCESS_MOUNT, ACCESS_SMB

SMB_TIMEOUT_SEC = 12
ERRNO_MISSING_LIST = (errno.ENOENT, errno.ENOTDIR)


def temp_name_of(name):
    """a name beside a file for a moment: hidden (a scan leaves a dot name out), never one in use."""
    return f".{name}.obsidian-remote-{secrets.token_hex(4)}.tmp"


def is_case_rename(rel_old, rel_new):
    """the same path but for the case of its letters."""
    return rel_old != rel_new and rel_old.lower() == rel_new.lower()


def rel_part_list(rel):
    """a relative path as given -> its parts; one that leaves the root is refused."""
    part_list = [part for part in str(rel or "").replace("\\", "/").split("/") if part not in ("", ".")]
    if any(part == ".." or "\x00" in part for part in part_list):
        raise AgentError(CODE_BAD, "a path never leaves the folder it is of")
    return part_list


class MountAccess:
    kind = ACCESS_MOUNT

    def __init__(self, root, shown=None, read_only_why=""):
        """root: the folder as this process reads it. shown: as the machine names it.
        read_only_why: why it is known not to be written (a share the agent mounted read only)."""
        if not root or not os.path.isabs(str(root)):
            raise AgentError(CODE_BAD, "the path of a folder of the machine is absolute")
        self.root = os.path.normpath(str(root))
        self.shown = shown or self.root
        self.read_only_why = read_only_why

    def describe(self):
        return {"kind": ACCESS_MOUNT, "path": self.shown}

    def full(self, rel):
        return os.path.join(self.root, *rel_part_list(rel))

    def stat(self, rel=""):
        try:
            found = os.stat(self.full(rel))
        except OSError as error:
            if error.errno in ERRNO_MISSING_LIST:
                return None
            raise
        return {"size": found.st_size, "mtimeMs": int(found.st_mtime * 1000), "isDir": stat_module.S_ISDIR(found.st_mode)}

    def is_dir(self, rel=""):
        found = self.stat(rel)
        return bool(found and found["isDir"])

    def list(self, rel=""):
        result = []
        with os.scandir(self.full(rel)) as entry_list:
            for entry in entry_list:
                try:
                    # a link is followed: a folder linked into a vault is read as a folder
                    found = entry.stat()
                except OSError:
                    continue
                is_dir = stat_module.S_ISDIR(found.st_mode)
                result.append({"name": entry.name, "isDir": is_dir, "size": 0 if is_dir else found.st_size, "mtimeMs": int(found.st_mtime * 1000)})
        return result

    def read(self, rel):
        with open(self.full(rel), "rb") as file:
            return file.read()

    # ----------------------------------------------------------------- write

    def writable_why(self):
        if self.read_only_why:
            return self.read_only_why
        if hasattr(os, "statvfs") and hasattr(os, "ST_RDONLY"):
            try:
                if os.statvfs(self.root).f_flag & os.ST_RDONLY:
                    return f"{self.shown} lies on a disk mounted read only"
            except OSError as error:
                return f"{self.shown} is not reached: {error.strerror or error}"
        if not os.access(self.root, os.W_OK):
            return f"the agent may not write in {self.shown}"
        return ""

    def mkdir(self, rel):
        os.makedirs(self.full(rel), exist_ok=True)

    def rename(self, rel_old, rel_new):
        old, new = self.full(rel_old), self.full(rel_new)
        if not os.path.lexists(old):
            raise AgentError(CODE_NOT_FOUND, f"{rel_old} is not there")
        is_same = os.path.lexists(new) and os.path.samefile(old, new)
        if os.path.lexists(new) and not is_same:
            raise AgentError(CODE_BAD, f"something is at {rel_new} already", {"reason": "targetExists"})
        if is_same or is_case_rename(rel_old, rel_new):
            # a disk that ignores case: the name is changed through another one
            temp = os.path.join(os.path.dirname(old), temp_name_of(os.path.basename(old)))
            os.rename(old, temp)
            os.rename(temp, new)
            return
        os.rename(old, new)

    def write(self, rel, data):
        full = self.full(rel)
        temp = os.path.join(os.path.dirname(full), temp_name_of(os.path.basename(full)))
        try:
            with open(temp, "wb") as file:
                file.write(data)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temp, full)
        except BaseException:
            try:
                os.remove(temp)
            except OSError:
                pass
            raise


SMB_LOCK = threading.Lock()
SMB_SESSION_SET = set()


class SmbAccess:
    """a folder of a share, asked by smb requests (the library smbprotocol)."""

    kind = ACCESS_SMB

    def __init__(self, host, share, path="", user="", password="", port=445, location=""):
        if not host or not share:
            raise AgentError(CODE_BAD, "a folder of a share names its host and its share")
        self.host = str(host)
        self.share = str(share).strip("/\\")
        self.path_list = rel_part_list(path)
        self.user = str(user or "")
        self.password = str(password or "")
        self.port = int(port or 445)
        self.location = location

    def describe(self):
        return {"kind": ACCESS_SMB, "location": self.location, "host": self.host, "share": self.share, "path": "/".join(self.path_list), "user": self.user}

    def client(self):
        """the library, with a session of this host: made once, and again after it was lost."""
        try:
            import smbclient
        except ImportError:
            raise AgentError(CODE_NOT_READY, "this agent was installed without smb requests (the library smbprotocol)", {"reason": "smbMissing"})
        key = (self.host, self.port, self.user)
        with SMB_LOCK:
            if key not in SMB_SESSION_SET:
                try:
                    smbclient.register_session(self.host, username=self.user or None, password=self.password or None, port=self.port, connection_timeout=SMB_TIMEOUT_SEC)
                except Exception as error:  # noqa: BLE001  the host is away, or the account is refused
                    raise AgentError(CODE_NOT_READY, f"the share //{self.host}/{self.share} was not reached: {type(error).__name__}: {error}", {"reason": "shareUnreachable"})
                SMB_SESSION_SET.add(key)
        return smbclient

    def session_drop(self):
        with SMB_LOCK:
            SMB_SESSION_SET.discard((self.host, self.port, self.user))

    def unc(self, rel=""):
        return "\\\\" + "\\".join([self.host, self.share] + self.path_list + rel_part_list(rel))

    def ask(self, call):
        """one request; a session that was lost is made again, once."""
        client = self.client()
        try:
            return call(client)
        except OSError as error:
            if getattr(error, "errno", None) in (errno.ENOENT, errno.ENOTDIR, errno.EACCES):
                raise
            self.session_drop()
            try:
                client.reset_connection_cache()
            except Exception:  # noqa: BLE001
                pass
            return call(self.client())

    def stat(self, rel=""):
        try:
            found = self.ask(lambda client: client.stat(self.unc(rel)))
        except OSError as error:
            if getattr(error, "errno", None) in ERRNO_MISSING_LIST:
                return None
            raise
        return {"size": found.st_size, "mtimeMs": int(found.st_mtime * 1000), "isDir": stat_module.S_ISDIR(found.st_mode)}

    def is_dir(self, rel=""):
        found = self.stat(rel)
        return bool(found and found["isDir"])

    def list(self, rel=""):
        def run(client):
            result = []
            # an entry of smbclient.scandir carries what the folder answered: its stat asks nothing more
            for entry in client.scandir(self.unc(rel)):
                found = entry.stat()
                is_dir = entry.is_dir()
                result.append({"name": entry.name, "isDir": is_dir, "size": 0 if is_dir else found.st_size, "mtimeMs": int(found.st_mtime * 1000)})
            return result

        return self.ask(run)

    def read(self, rel):
        def run(client):
            with client.open_file(self.unc(rel), mode="rb", share_access="rwd") as file:
                return file.read()

        return self.ask(run)

    # ----------------------------------------------------------------- write

    def writable_why(self):
        """what the share allows is known only when it is asked: a refusal is said by the change itself."""
        return ""

    def mkdir(self, rel):
        self.ask(lambda client: client.makedirs(self.unc(rel), exist_ok=True))

    def rename(self, rel_old, rel_new):
        if self.stat(rel_old) is None:
            raise AgentError(CODE_NOT_FOUND, f"{rel_old} is not there")
        is_case = is_case_rename(rel_old, rel_new)
        if not is_case and self.stat(rel_new) is not None:
            raise AgentError(CODE_BAD, f"something is at {rel_new} already", {"reason": "targetExists"})

        def run(client):
            if is_case:
                part_list = rel_part_list(rel_old)
                temp = "/".join(part_list[:-1] + [temp_name_of(part_list[-1])])
                client.rename(self.unc(rel_old), self.unc(temp))
                client.rename(self.unc(temp), self.unc(rel_new))
            else:
                client.rename(self.unc(rel_old), self.unc(rel_new))

        self.ask(run)

    def write(self, rel, data):
        part_list = rel_part_list(rel)
        temp = "/".join(part_list[:-1] + [temp_name_of(part_list[-1])])

        def run(client):
            with client.open_file(self.unc(temp), mode="wb") as file:
                file.write(data)
            client.replace(self.unc(temp), self.unc(rel))

        try:
            self.ask(run)
        except BaseException:
            try:
                self.ask(lambda client: client.remove(self.unc(temp)))
            except Exception:  # noqa: BLE001
                pass
            raise


def access_make(spec, config):
    """the access a vault (or a look around) names -> MountAccess | SmbAccess."""
    if not isinstance(spec, dict):
        raise AgentError(CODE_BAD, "an access is { kind: mount, path }, { kind: mount, mountName, path } or { kind: smb, location, path }")
    kind = spec.get("kind")
    path = str(spec.get("path") or "")
    if kind == ACCESS_MOUNT and spec.get("mountName"):
        mount = config.mount_get(spec["mountName"])
        if mount is None:
            raise AgentError(CODE_NOT_FOUND, f"the agent mounted no share named {spec['mountName']}", {"reason": "mountUnknown"})
        root = os.path.join(str(config.dir_mnt / mount["name"]), *rel_part_list(path))
        shown = os.path.join(config.host_dir, "mnt", mount["name"], *rel_part_list(path)) if config.host_dir else root
        read_only_why = f"the share {mount['name']} is mounted read only: mount it read and write in Manage" if mount.get("isReadOnly", True) else ""
        return MountAccess(root, shown, read_only_why)
    if kind == ACCESS_MOUNT:
        if not path.startswith("/"):
            raise AgentError(CODE_BAD, "the path of a folder of the machine is absolute")
        # in a container the machine is bound read only below host_root: the agent reads it, never writes it
        read_only_why = (
            f"the agent runs in a container and sees {os.path.normpath(path)} of its machine read only: put the vault on a share the agent mounts read and write"
            if config.host_root else ""
        )
        return MountAccess(config.host_root + os.path.normpath(path) if config.host_root else path, os.path.normpath(path), read_only_why)
    if kind == ACCESS_SMB:
        location = config.location_get(spec.get("location"))
        if location is None:
            raise AgentError(CODE_NOT_FOUND, f"the agent knows no network place named {spec.get('location')}", {"reason": "locationUnknown"})
        return SmbAccess(location.get("host"), location.get("share"), path, location.get("user") or "", location.get("password") or "", location.get("port") or 445, location.get("name") or "")
    raise AgentError(CODE_BAD, f"no such kind of access: {kind}")


def access_reach_check(access):
    """the root of an access looked at once -> None, or why it is not reached."""
    try:
        found = access.stat("")
    except AgentError as error:
        return error.message
    except OSError as error:
        return f"{type(error).__name__}: {error}"
    if found is None:
        return "there is no such folder"
    if not found["isDir"]:
        return "it is a file, not a folder"
    return None
