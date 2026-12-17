# shares the agent mounts on its machine, asked from the management console.
# design: ../doc/obsidian-remote-agent.md#mounts
#
# a mount is the share of a network place the agent knows (its locationList), mounted at
# {dir}/mnt/{name}: always there, so everything the agent put on the machine lies in its own
# folder and agent-clean.sh finds every mount to take off again. read-only unless asked.
#
# START READING HERE: MountManager.
#   add(name, location, is_read_only)   recorded in the config and mounted now
#   remove(name)                        unmounted and forgotten
#   ensure_all()                        every recorded mount that is not mounted, or is mounted and dead,
#                                       is mounted again (at start, and every minute: after a reboot, a lost
#                                       share, a container replaced)
#   release_all()                       every mount taken off: the agent stops (a mount is the agent's own)
#
# A MOUNT DIES WITH ITS CONTAINER. a share mounted by cifs talks through the network of whoever mounted
# it: when the container is stopped or replaced, its mount stays on the machine (shared to it by the
# bind) but answers "Host is down". so an agent takes its mounts off when it stops, and one that finds a
# mount of its folder that does not answer takes it off and mounts it again.
#   list() / capability()               what the agent says of them
#
# HOW IT MOUNTS: `mount -t cifs` with a credentials file (0600: no password in a process list).
#   in a container   the container was started with the capability to mount and {dir}/mnt bound
#                    "rshared" (script-host/agent-host.sh, when the machine allows it: MOUNT_ALLOWED):
#                    a mount made inside shows on the machine too, and stays after the container ends
#   as a process     as root, or through `sudo -n` when that asks no password
# where neither holds, capability() says why and add() refuses with the same words.

import os
import re
import shutil
import subprocess
import threading

from agent_config import ENV_HOST_GID, ENV_HOST_UID, ENV_MOUNT
from agent_error import CODE_BAD, CODE_NOT_FOUND, CODE_NOT_READY, CODE_REFUSED, AgentError

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
STATE_MOUNTED = "mounted"
STATE_FAILED = "failed"
STATE_UNMOUNTED = "unmounted"
COMMAND_TIMEOUT_SEC = 40
# how long a mount may take to answer a listing before it is held dead
ALIVE_WAIT_SEC = 10
# how long the kernel trusts what it read of a file: a walk stats every file right after listing it
OPTION_BASE_LIST = ["iocharset=utf8", "actimeo=30", "soft", "noperm"]
VERSION_TRY_LIST = ["vers=3.0", "vers=default"]


def mountinfo_point_list():
    """every mount point of this machine as this process sees it."""
    try:
        with open("/proc/self/mountinfo", "r", encoding="utf-8", errors="replace") as file:
            line_list = file.readlines()
    except OSError:
        return []
    point_list = []
    for line in line_list:
        part_list = line.split(" ")
        if len(part_list) > 4:
            # a space in a path is written \040
            point_list.append(re.sub(r"\\([0-7]{3})", lambda one: chr(int(one.group(1), 8)), part_list[4]))
    return point_list


class MountManager:
    def __init__(self, config):
        self.config = config
        self.dir_mnt = config.dir_mnt
        self.dir_credential = config.dir_state / "mount"
        self.lock = threading.RLock()
        # name -> { state, message }: what the last try of each mount ended as
        self.state_by_name = {}
        self.capability_kept = None

    # ------------------------------------------------------------ capability

    def command_prefix(self):
        """what a mount command is run through: [] as root, sudo when it asks nothing; None when neither."""
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            return []
        if shutil.which("sudo") and subprocess.run(["sudo", "-n", "true"], capture_output=True).returncode == 0:
            return ["sudo", "-n"]
        return None

    def capability(self):
        if self.capability_kept is None:
            self.capability_kept = self.capability_find()
        return self.capability_kept

    def capability_find(self):
        if not os.path.exists("/proc/self/mountinfo"):
            return {"isSupported": False, "why": "this machine is no Linux: the agent mounts shares on Linux alone"}
        if not shutil.which("mount.cifs"):
            return {"isSupported": False, "why": "mount.cifs is not installed where the agent runs (the package cifs-utils)"}
        if self.config.run_mode == "container" and os.environ.get(ENV_MOUNT) != "1":
            return {"isSupported": False, "why": "the container of the agent was started without the right to mount: set host.is_mount_allowed for this agent and install it again"}
        if self.command_prefix() is None:
            return {"isSupported": False, "why": "the agent does not run as root, and sudo asks a password"}
        return {"isSupported": True, "why": ""}

    # ----------------------------------------------------------------- parts

    def point_get(self, name):
        return self.dir_mnt / name

    def point_shown(self, name):
        """the mount point as the machine names it."""
        return os.path.join(self.config.host_dir, "mnt", name) if self.config.host_dir else str(self.point_get(name))

    def is_mounted(self, name):
        return str(self.point_get(name)) in mountinfo_point_list()

    def is_alive(self, name):
        """whether a mount answers: its folder listed within ALIVE_WAIT_SEC (a dead cifs mount answers
        an error, "Host is down", or hangs)."""
        answer = {}

        def listing():
            try:
                os.listdir(str(self.point_get(name)))
                answer["isAlive"] = True
            except OSError as error:
                answer["error"] = error

        thread = threading.Thread(target=listing, daemon=True)
        thread.start()
        thread.join(ALIVE_WAIT_SEC)
        return answer.get("isAlive") is True

    def run(self, argument_list):
        prefix = self.command_prefix()
        if prefix is None:
            raise AgentError(CODE_NOT_READY, self.capability()["why"], {"reason": "mountUnsupported"})
        try:
            done = subprocess.run(prefix + argument_list, capture_output=True, text=True, timeout=COMMAND_TIMEOUT_SEC)
        except subprocess.TimeoutExpired:
            return 124, f"no answer in {COMMAND_TIMEOUT_SEC} s"
        return done.returncode, (done.stderr or done.stdout or "").strip()

    def credential_write(self, name, location):
        self.dir_credential.mkdir(parents=True, exist_ok=True)
        path = self.dir_credential / f"{name}.cred"
        with open(os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as file:
            file.write(f"username={location.get('user') or 'guest'}\npassword={location.get('password') or ''}\n")
        return path

    def mount_do(self, mount):
        """one recorded mount put on the machine -> (state, message)."""
        name = mount["name"]
        capability = self.capability()
        if not capability["isSupported"]:
            return STATE_FAILED, capability["why"]
        if self.is_mounted(name):
            if self.is_alive(name):
                return STATE_MOUNTED, ""
            # mounted and dead (a container before this one made it): taken off, and mounted again
            code, text = self.run(["umount", "-l", str(self.point_get(name))])
            if self.is_mounted(name):
                return STATE_FAILED, f"a mount that no longer answers could not be taken off: umount answered {code}: {text or 'nothing'}"
        location = self.config.location_get(mount.get("location"))
        if location is None:
            return STATE_FAILED, f"the agent knows no network place named {mount.get('location')}"
        point = self.point_get(name)
        point.mkdir(parents=True, exist_ok=True)
        credential = self.credential_write(name, location)
        option_list = [f"credentials={credential}", "ro" if mount.get("isReadOnly", True) else "rw"] + OPTION_BASE_LIST
        option_list += [f"uid={os.environ.get(ENV_HOST_UID) or os.getuid()}", f"gid={os.environ.get(ENV_HOST_GID) or os.getgid()}"]
        if int(location.get("port") or 445) != 445:
            option_list.append(f"port={int(location['port'])}")
        source = f"//{location['host']}/{str(location['share']).strip('/')}"
        message_list = []
        for version in VERSION_TRY_LIST:
            code, text = self.run(["mount", "-t", "cifs", source, str(point), "-o", ",".join(option_list + [version])])
            if code == 0 and self.is_mounted(name):
                return STATE_MOUNTED, ""
            message_list.append(f"mount -t cifs {source} ({version}) answered {code}: {text or 'nothing'}")
        return STATE_FAILED, "; ".join(message_list)

    # ------------------------------------------------------------------- ops

    def add(self, name, location_name, is_read_only=True):
        name = str(name or "")
        if not NAME_RE.match(name):
            raise AgentError(CODE_BAD, "the name of a mount is 1 to 40 of a-z 0-9 - _ (it is the name of its folder)")
        location = self.config.location_get(location_name)
        if location is None:
            raise AgentError(CODE_NOT_FOUND, f"the agent knows no network place named {location_name}", {"reason": "locationUnknown"})
        capability = self.capability()
        if not capability["isSupported"]:
            raise AgentError(CODE_NOT_READY, capability["why"], {"reason": "mountUnsupported"})
        with self.lock:
            known = self.config.mount_get(name)
            if known is not None and (known.get("location") != location_name or bool(known.get("isReadOnly", True)) != bool(is_read_only)) and self.is_mounted(name):
                # mounted another way: taken off first, so it is what was asked
                self.unmount_do(name)
            mount = {"name": name, "location": location_name, "isReadOnly": bool(is_read_only)}
            state, message = self.mount_do(mount)
            if state != STATE_MOUNTED:
                if known is None:
                    self.point_remove(name)
                raise AgentError(CODE_NOT_READY, f"the share was not mounted: {message}", {"reason": "mountFailed"})
            self.config.list_item_set("mountList", "name", mount)
            self.state_by_name[name] = {"state": state, "message": message}
        return self.public(mount)

    def unmount_do(self, name):
        point = str(self.point_get(name))
        code, text = self.run(["umount", point])
        if code != 0 and self.is_mounted(name):
            code, text = self.run(["umount", "-l", point])
        if self.is_mounted(name):
            raise AgentError(CODE_NOT_READY, f"the share was not unmounted: umount answered {code}: {text or 'nothing'}", {"reason": "unmountFailed"})

    def point_remove(self, name):
        """the empty folder of a mount removed: never a folder something is mounted on."""
        point = self.point_get(name)
        if not self.is_mounted(name) and point.is_dir():
            try:
                point.rmdir()
            except OSError:
                pass
        try:
            (self.dir_credential / f"{name}.cred").unlink()
        except OSError:
            pass

    def remove(self, name):
        with self.lock:
            if self.config.mount_get(name) is None:
                raise AgentError(CODE_NOT_FOUND, f"the agent mounted no share named {name}", {"reason": "mountUnknown"})
            used = [vault.get("name") or vault.get("vaultId") for vault in self.config.value["vaultList"] if (vault.get("access") or {}).get("mountName") == name]
            if used:
                raise AgentError(CODE_REFUSED, f"the mount is where the vault {used[0]} lies: bind the vault another way or remove it first", {"reason": "mountUsed"})
            if self.is_mounted(name):
                self.unmount_do(name)
            self.config.list_item_remove("mountList", "name", name)
            self.state_by_name.pop(name, None)
            self.point_remove(name)

    def ensure_all(self):
        """-> whether the state of a mount changed."""
        is_changed = False
        with self.lock:
            for mount in list(self.config.value["mountList"]):
                state, message = self.mount_do(mount)
                held = {"state": state, "message": message}
                if self.state_by_name.get(mount["name"]) != held:
                    self.state_by_name[mount["name"]] = held
                    is_changed = True
        return is_changed

    def release_all(self):
        """every recorded mount taken off (the agent stops): none is left dead on the machine. a mount
        that does not come off is said in the log of the agent, and taken off by the next agent."""
        message_list = []
        with self.lock:
            if self.command_prefix() is None:
                return message_list
            for mount in list(self.config.value["mountList"]):
                if not self.is_mounted(mount["name"]):
                    continue
                try:
                    self.unmount_do(mount["name"])
                    self.state_by_name[mount["name"]] = {"state": STATE_UNMOUNTED, "message": "taken off when the agent stopped"}
                except AgentError as error:
                    message_list.append(f"{mount['name']}: {error.message}")
        return message_list

    def public(self, mount):
        held = self.state_by_name.get(mount["name"]) or {"state": STATE_MOUNTED if self.is_mounted(mount["name"]) else STATE_UNMOUNTED, "message": ""}
        return {
            "name": mount["name"], "location": mount.get("location") or "", "path": self.point_shown(mount["name"]),
            "isReadOnly": bool(mount.get("isReadOnly", True)), "state": held["state"], "message": held["message"],
        }

    def list(self):
        return [self.public(mount) for mount in self.config.value["mountList"]]
