#!/bin/bash
# the local agent of obsidian-remote on its machine: installed, started, stopped, looked at,
# asked. run in the folder of the agent (agent_send.py sends it there). design:
# ../../doc/obsidian-remote-agent.md#on-its-machine
#
#   ./agent-host.sh install          what it runs on is made: an image, or a python environment
#   ./agent-host.sh start | stop | restart
#   ./agent-host.sh status           whether it runs, and what it says of itself
#   ./agent-host.sh log [N]          the last N lines of its log (100)
#   ./agent-host.sh op NAME [JSON|-] one op, through its local api (JSON "-": read from the standard
#                                    input, so a password stands in no process list)
#   ./agent-host.sh join TOKEN|-     the agent given its space: the join token the page made for it
#   ./agent-host.sh uninstall        the container and its image (or the python environment) removed.
#                                    data/ and the shares mounted in mnt/ stay: agent-clean.sh removes all
#
# EVERYTHING OF THE AGENT LIES IN THIS FOLDER:
#   agent/ protocol/ Dockerfile requirements.txt agent-host.sh agent-clean.sh agent.env   the program
#   data/      what it keeps: agent.yaml (who it is, its places, its mounts, its vaults), api.token,
#              state/ (its cache and its index), log/
#   mnt/       the shares it mounted
#   venv/      the python environment (run mode process)
#
# agent.env (written by agent_send.py) says how it runs:
#   RUN_MODE        container: docker, restarted unless stopped | process: a process with a pid file
#   NAME            the name of the container and of its image
#   PORT            the port of its local api (on the loopback address of this machine only)
#   PYTHON          the python a process runs on (process)
#   MOUNT_ALLOWED   1: the agent may mount shares here. the container then runs as root with the
#                   capability to mount, and mnt/ is bound "rshared", so a share it mounts shows on
#                   this machine too. 0: it runs as the user of this machine, and mounts nothing

set -euo pipefail
DIR_SELF="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR_SELF"
# shellcheck disable=SC1091
source ./agent.env
MOUNT_ALLOWED="${MOUNT_ALLOWED:-0}"

DIR_DATA="$DIR_SELF/data"
DIR_MNT="$DIR_SELF/mnt"
DIR_VENV="$DIR_SELF/venv"
PATH_PID="$DIR_DATA/agent.pid"
PATH_LOG="$DIR_DATA/log/agent.log"
mkdir -p "$DIR_DATA/log" "$DIR_MNT"

container_exists() { docker ps -a --format '{{.Names}}' | grep -qx "$NAME"; }
container_runs() { [ "$(docker inspect -f '{{.State.Running}}' "$NAME" 2>/dev/null || true)" = true ]; }
process_pid() { [ -f "$PATH_PID" ] && cat "$PATH_PID" || true; }
process_runs() { local pid; pid="$(process_pid)"; [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; }

# the agent's own command line (agent_main.py), where the agent runs
agent_cli() {
  if [ "$RUN_MODE" = container ]; then
    container_runs || { echo '{"code": -9, "message": "the container of the agent does not run (./agent-host.sh start)"}'; return 1; }
    docker exec -i "$NAME" python3 agent/agent_main.py "$@"
  else
    OBSIDIAN_AGENT_RUN_MODE=process OBSIDIAN_AGENT_API_PORT="$PORT" "$DIR_VENV/bin/python3" "$DIR_SELF/agent/agent_main.py" "$@"
  fi
}

install() {
  case "$RUN_MODE" in
    container)
      # the context of the build is the program ALONE, handed as a tar: never data/ (the config, which
      # the container owns as root) and never mnt/ (the shares mounted there: a build would read a NAS)
      tar -C "$DIR_SELF" -cf - Dockerfile requirements.txt agent protocol | docker build --quiet -t "$NAME" - >/dev/null
      echo "image built: $NAME"
      ;;
    process)
      [ -d "$DIR_VENV" ] || "${PYTHON:-python3}" -m venv "$DIR_VENV"
      "$DIR_VENV/bin/pip" install --quiet -r "$DIR_SELF/requirements.txt"
      echo "python environment ready: $DIR_VENV"
      ;;
    *) echo "RUN_MODE is container or process: $RUN_MODE" >&2; exit 1 ;;
  esac
}

start() {
  case "$RUN_MODE" in
    container)
      container_exists && docker rm -f "$NAME" >/dev/null
      local arg_list=(-d --name "$NAME" --restart unless-stopped --hostname "$(hostname -s)" --stop-timeout 60
        -p "127.0.0.1:$PORT:$PORT"
        -e "OBSIDIAN_AGENT_API_PORT=$PORT" -e "OBSIDIAN_AGENT_HOST_ROOT=/host" -e "OBSIDIAN_AGENT_HOST_DIR=$DIR_SELF"
        -e "OBSIDIAN_AGENT_HOST_UID=$(id -u)" -e "OBSIDIAN_AGENT_HOST_GID=$(id -g)"
        -v "$DIR_DATA:/app/data")
      # the machine, to read a folder of it (read only). a docker of another system (macOS) has no such root
      [ "$(uname -s)" = Linux ] && arg_list+=(-v "/:/host:ro,rslave")
      [ -e /etc/localtime ] && [ "$(uname -s)" = Linux ] && arg_list+=(-v /etc/localtime:/etc/localtime:ro)
      if [ "$MOUNT_ALLOWED" = 1 ]; then
        # as root, with the capability to mount; a mount made in mnt/ shows on this machine too
        arg_list+=(--cap-add SYS_ADMIN --cap-add DAC_READ_SEARCH --security-opt apparmor=unconfined -e OBSIDIAN_AGENT_MOUNT=1
          --mount "type=bind,source=$DIR_MNT,target=/app/mnt,bind-propagation=rshared")
      else
        arg_list+=(--user "$(id -u):$(id -g)" -v "$DIR_MNT:/app/mnt")
      fi
      docker run "${arg_list[@]}" "$NAME" >/dev/null
      echo "container started: $NAME"
      ;;
    process)
      process_runs && { echo "the agent runs already: pid $(process_pid)"; return; }
      OBSIDIAN_AGENT_RUN_MODE=process OBSIDIAN_AGENT_API_PORT="$PORT" PYTHONUNBUFFERED=1 nohup "$DIR_VENV/bin/python3" "$DIR_SELF/agent/agent_main.py" run >> "$PATH_LOG" 2>&1 &
      echo $! > "$PATH_PID"
      echo "process started: pid $(process_pid)"
      ;;
  esac
}

stop() {
  case "$RUN_MODE" in
    container) container_exists && docker stop "$NAME" >/dev/null && echo "container stopped: $NAME" || echo "no container: $NAME" ;;
    process)
      if process_runs; then
        kill -TERM "$(process_pid)"
        for _ in $(seq 1 60); do process_runs || break; sleep 1; done
        process_runs && kill -KILL "$(process_pid)"
        echo "process ended"
      else
        echo "no process"
      fi
      rm -f "$PATH_PID"
      ;;
  esac
}

status() {
  case "$RUN_MODE" in
    container) docker ps -a --filter "name=^${NAME}$" --format 'container {{.Names}}: {{.Status}}' | grep . || echo "no container: $NAME" ;;
    process) process_runs && echo "process: pid $(process_pid)" || echo "no process" ;;
  esac
  agent_cli info || true
}

log() {
  local count="${1:-100}"
  case "$RUN_MODE" in
    container) docker logs --tail "$count" "$NAME" 2>&1 ;;
    process) tail -n "$count" "$PATH_LOG" ;;
  esac
}

uninstall() {
  stop || true
  case "$RUN_MODE" in
    container)
      container_exists && docker rm -f "$NAME" >/dev/null || true
      docker image rm "$NAME" >/dev/null 2>&1 && echo "image removed: $NAME" || true
      ;;
    process) rm -rf "$DIR_VENV"; echo "python environment removed" ;;
  esac
  echo "what the agent keeps stays: $DIR_DATA, and the shares mounted in $DIR_MNT"
  echo "./agent-clean.sh removes the agent whole: its shares unmounted, this folder deleted"
}

case "${1:-}" in
  install) install ;;
  start) start ;;
  stop) stop ;;
  restart) stop; start ;;
  status) status ;;
  log) log "${2:-100}" ;;
  op)
    [ -n "${2:-}" ] || { echo "op NAME [JSON|-]" >&2; exit 1; }
    params="${3:-}"
    [ -n "$params" ] || params='{}'
    if [ "$params" = - ]; then agent_cli op "$2" -; else agent_cli op "$2" "$params" </dev/null; fi
    ;;
  join) agent_cli join "${2:?TOKEN or -}" ;;
  info) agent_cli info ;;
  uninstall) uninstall ;;
  *) echo "usage: $0 install | start | stop | restart | status | log [N] | op NAME [JSON|-] | join TOKEN|- | info | uninstall" >&2; exit 1 ;;
esac
