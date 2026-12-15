# the local agent of obsidian-remote as a container (python 3.12, linux/arm64 or amd64).
#
# the build context is the folder of the agent on its machine (agent_send.py sends it):
# agent/ and protocol/ (the modules, flat), requirements.txt. what the agent keeps (data/)
# and the shares it mounts (mnt/) are folders of the machine beside it, bound in by
# agent-host.sh: the image holds neither.
#
# cifs-utils: mount.cifs, for the shares the agent mounts when its machine lets it
# (agent-host.sh starts the container with the capability then, and as root).
FROM python:3.12-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends cifs-utils \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY protocol/*.py ./protocol/
COPY agent/*.py ./agent/
ENV OBSIDIAN_AGENT_DATA=/app/data \
    OBSIDIAN_AGENT_MNT=/app/mnt \
    OBSIDIAN_AGENT_RUN_MODE=container \
    OBSIDIAN_AGENT_API_HOST=0.0.0.0 \
    PYTHONUNBUFFERED=1
STOPSIGNAL SIGTERM
CMD ["python3", "agent/agent_main.py", "run"]
