#!/bin/bash
# the local agent of obsidian-remote removed from its machine WHOLE, even when it is broken:
# its container (or its process), the shares it mounted, its image, and its folder with
# everything it kept. needs bash, coreutils and docker (when it ran as a container); nothing
# of the agent's own code. design: ../../doc/obsidian-remote-agent.md#removing-an-agent
#
#   ./agent-clean.sh                 asks before it removes anything
#   ./agent-clean.sh --yes           asks nothing
#   ./agent-clean.sh --dry-run       says what it would remove, removes nothing
#   agent-clean.sh --dir DIR         the agent in another folder (this script run from elsewhere)
#
# THE ORDER IS WHAT KEEPS THE VAULTS SAFE. a share of the NAS mounted in mnt/ holds the notes
# themselves: deleting the folder while a share is mounted in it would delete the notes. so:
#
#   stop        the container removed / the process ended: nothing mounts anything again
#   unmount     every mount at or below the folder, deepest first (as root, by sudo -n, or by a
#               helper container with the capability: the user need not be root)
#   CHECK       the mounts of the machine read again: ANYTHING still mounted at or below the
#               folder and the script stops here, deleting nothing (exit 3)
#   delete      the folder, never crossing into another file system (rm --one-file-system):
#               a mount that appeared after the check is still not entered. files the
#               container wrote as root are deleted by a helper container the same way
#   image       removed last (it served as the helper)
#
# what the agent has on AWS (its row, its queue) is not here: remove the agent from the
# portal Manage of the page (its vaults keep their rows: bind them to another agent).

set -uo pipefail

DIR=""
IS_YES=0
IS_DRY=0
while [ $# -gt 0 ]; do
  case "$1" in
    --yes) IS_YES=1 ;;
    --dry-run) IS_DRY=1 ;;
    --dir) DIR="${2:-}"; shift ;;
    *) echo "usage: $0 [--yes] [--dry-run] [--dir DIR]" >&2; exit 1 ;;
  esac
  shift
done
[ -n "$DIR" ] || DIR="$(dirname "$0")"
[ -d "$DIR" ] || { echo "no such folder: $DIR" >&2; exit 1; }
DIR="$(cd "$DIR" && pwd -P)"

# ------------------------------------------------------------------ is it an agent

if [ "$DIR" = / ] || [ "$DIR" = "${HOME:-/nonexistent}" ] || [ "$(echo "$DIR" | tr -cd / | wc -c)" -lt 2 ]; then
  echo "refused: $DIR is no folder of an agent (too near the root)" >&2
  exit 1
fi
if [ ! -f "$DIR/agent.env" ] && [ ! -f "$DIR/agent/agent_main.py" ] && [ ! -f "$DIR/data/agent.yaml" ]; then
  echo "refused: $DIR holds no agent (no agent.env, agent/agent_main.py or data/agent.yaml)" >&2
  exit 1
fi

NAME="obsidian-remote-agent"
RUN_MODE=""
if [ -f "$DIR/agent.env" ]; then
  # shellcheck disable=SC1091
  source "$DIR/agent.env"
fi
HAS_DOCKER=0
command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1 && HAS_DOCKER=1

# ------------------------------------------------------------------------ mounts

# every mount point of this machine, one a line
mount_point_all() {
  if [ -r /proc/self/mountinfo ]; then
    # the fifth field; a space and others are written \040: made \0040 for printf %b
    awk '{ print $5 }' /proc/self/mountinfo | while IFS= read -r point; do
      printf '%b\n' "$(printf '%s' "$point" | sed 's/\\\([0-7][0-7][0-7]\)/\\0\1/g')"
    done
  else
    # a machine without /proc (macOS): "source on /point (type, options)"
    mount | sed -n 's/^.* on \(.*\) (.*$/\1/p'
  fi
  # for the test of this script alone: points taken as mounted (it can only make the script stop)
  if [ -n "${OBSIDIAN_AGENT_CLEAN_TEST_MOUNTED:-}" ]; then
    printf '%s\n' "$OBSIDIAN_AGENT_CLEAN_TEST_MOUNTED" | tr ':' '\n'
  fi
}

# the mount points at or below the folder, deepest first
mount_below() {
  mount_point_all | awk -v dir="$DIR" 'length($0) > 0 && ($0 == dir || index($0, dir "/") == 1) { print length($0) "\t" $0 }' | sort -rn | cut -f2- | uniq
}

helper_image() {
  if docker image inspect "$NAME" >/dev/null 2>&1; then echo "$NAME"
  else echo "python:3.12-slim"
  fi
}

unmount_one() {
  local point="$1" rel
  if [ "$(id -u)" = 0 ]; then
    umount "$point" 2>/dev/null || umount -l "$point"
    return
  fi
  if command -v sudo >/dev/null 2>&1 && sudo -n true 2>/dev/null; then
    sudo -n umount "$point" 2>/dev/null || sudo -n umount -l "$point"
    return
  fi
  if [ "$HAS_DOCKER" = 1 ] && [ "$point" != "$DIR" ]; then
    # a helper container sees the folder with what is mounted in it, and unmounts there: the
    # folder is bound "rshared", so the mount goes on this machine too
    rel="${point#"$DIR"/}"
    docker run --rm --cap-add SYS_ADMIN --security-opt apparmor=unconfined \
      --mount "type=bind,source=$DIR,target=/x,bind-propagation=rshared" \
      "$(helper_image)" sh -c 'umount "$1" 2>/dev/null || umount -l "$1"' umount "/x/$rel"
    return
  fi
  echo "  cannot unmount $point: not root, sudo asks a password, and no docker to do it" >&2
  return 1
}

# ------------------------------------------------------------------------- plan

MOUNT_LIST="$(mount_below)"
echo "the agent in $DIR"
if [ "$HAS_DOCKER" = 1 ] && docker ps -a --format '{{.Names}}' | grep -qx "$NAME"; then
  echo "  container      $NAME ($(docker inspect -f '{{.State.Status}}' "$NAME" 2>/dev/null))"
fi
[ "$HAS_DOCKER" = 1 ] && docker image inspect "$NAME" >/dev/null 2>&1 && echo "  image          $NAME"
[ -f "$DIR/data/agent.pid" ] && echo "  process        pid $(cat "$DIR/data/agent.pid")"
if [ -n "$MOUNT_LIST" ]; then
  echo "$MOUNT_LIST" | sed 's/^/  mounted share  /'
else
  echo "  mounted share  none"
fi
echo "  folder         $DIR ($(du -sh "$DIR" 2>/dev/null | cut -f1) on this disk)"
if [ "$IS_DRY" = 1 ]; then
  echo "dry run: nothing removed"
  exit 0
fi
if [ "$IS_YES" != 1 ]; then
  printf 'remove all of it? the shares are unmounted first, the vaults on them are not touched. type yes: '
  read -r answer
  [ "$answer" = yes ] || { echo "nothing removed"; exit 1; }
fi

# ------------------------------------------------------------------------- stop

if [ "$HAS_DOCKER" = 1 ] && docker ps -a --format '{{.Names}}' | grep -qx "$NAME"; then
  docker rm -f "$NAME" >/dev/null && echo "container removed: $NAME"
fi
if [ -f "$DIR/data/agent.pid" ]; then
  pid="$(cat "$DIR/data/agent.pid")"
  if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
    kill -TERM "$pid" 2>/dev/null
    for _ in $(seq 1 30); do kill -0 "$pid" 2>/dev/null || break; sleep 1; done
    kill -0 "$pid" 2>/dev/null && kill -KILL "$pid" 2>/dev/null
    echo "process ended: $pid"
  fi
fi

# ---------------------------------------------------------------------- unmount

if [ -n "$MOUNT_LIST" ]; then
  while IFS= read -r point; do
    [ -n "$point" ] || continue
    if printf '%s\n' "${OBSIDIAN_AGENT_CLEAN_TEST_MOUNTED:-}" | tr ':' '\n' | grep -qxF -- "$point"; then
      echo "taken as mounted by the test, not unmounted: $point"
      continue
    fi
    if unmount_one "$point"; then echo "unmounted: $point"; else echo "NOT unmounted: $point" >&2; fi
  done <<< "$MOUNT_LIST"
fi

# ------------------------------------------------------------------------ CHECK

check_nothing_mounted() {
  local left
  left="$(mount_below)"
  if [ -n "$left" ]; then
    echo "" >&2
    echo "STOPPED: something is still mounted in the folder of the agent, and deleting the folder would" >&2
    echo "delete what lies on it (the notes of a vault). NOTHING WAS DELETED. still mounted:" >&2
    echo "$left" | sed 's/^/  /' >&2
    echo "unmount it (sudo umount POINT), then run this script again." >&2
    exit 3
  fi
}
check_nothing_mounted

# ----------------------------------------------------------------------- delete

rm_tree() {
  # never into another file system: GNU rm --one-file-system, BSD rm -x
  if rm --version >/dev/null 2>&1; then rm -rf --one-file-system -- "$1" 2>/dev/null
  else rm -rf -x -- "$1" 2>/dev/null
  fi
}

check_nothing_mounted
rm_tree "$DIR"
if [ -e "$DIR" ] && [ "$HAS_DOCKER" = 1 ]; then
  # what the container wrote as root: deleted by a helper container, never crossing a file system
  check_nothing_mounted
  docker run --rm -v "$DIR:/x" "$(helper_image)" sh -c 'find /x -xdev -mindepth 1 -delete' 2>/dev/null
  rm_tree "$DIR"
fi
if [ -e "$DIR" ]; then
  echo "the folder was not deleted whole: what is left of $DIR is not yours to delete (sudo rm -rf --one-file-system $DIR)" >&2
  exit 1
fi
echo "folder deleted: $DIR"

if [ "$HAS_DOCKER" = 1 ] && docker image inspect "$NAME" >/dev/null 2>&1; then
  docker image rm "$NAME" >/dev/null 2>&1 && echo "image removed: $NAME"
fi
echo "the agent is gone from this machine. on AWS it is still listed: remove it in the portal Manage of the page"
echo "(its vaults keep everything they hold there: bind them to another agent)"
