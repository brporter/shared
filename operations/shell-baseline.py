#!/usr/bin/env python3
"""Collect one aggregate snapshot on the VM and write it to stdout."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import time


PROJECTS = {"shared", "onebighead", "pinvoyager", "todini", "phosphor", "bryanporter", "ragbrai"}
CGROUP = Path("/sys/fs/cgroup")
FORMAT = (
    '{{.Id}} {{.State.Pid}} {{.RestartCount}} '
    '{{index .Config.Labels "com.docker.compose.project"}} '
    '{{index .Config.Labels "com.docker.compose.service"}} '
    '{{index .Config.Labels "com.docker.compose.oneoff"}}'
)


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True, timeout=15)


def fields(path):
    return {key: int(value) for key, value in
            (line.split() for line in path.read_text().splitlines())}


def cgroup(pid, container):
    if pid == "0":
        raise ValueError("container has stopped")
    unified = next((line[3:] for line in Path(f"/proc/{pid}/cgroup").read_text().splitlines()
                    if line.startswith("0::")), "")
    if container not in unified or ".." in Path(unified).parts:
        raise ValueError("container changed")
    return CGROUP / unified.lstrip("/")


def get_containers():
    ids = docker("ps", "-q", "--filter", "label=com.docker.compose.project").split()
    if not ids:
        return []
    # A container can be replaced between listing and inspection.
    result = subprocess.run(["docker", "inspect", "--format", FORMAT, *ids],
                            text=True, capture_output=True, timeout=15)
    rows = [line.split() for line in result.stdout.splitlines()]
    return [row for row in rows if len(row) == 6 and row[3] in PROJECTS
            and row[5].lower() == "false"]


def get_sample(row):
    container, pid, restarts, project, service, _ = row
    try:
        group = cgroup(pid, container)
        sample = {
            "project": project,
            "service": service,
            "container_id": container[:12],
            "restarts": int(restarts),
            "memory_current": int((group / "memory.current").read_text()),
            "memory_peak": int((group / "memory.peak").read_text()),
            "inactive_file": fields(group / "memory.stat")["inactive_file"],
            "memory_events": fields(group / "memory.events"),
            "cpu": fields(group / "cpu.stat"),
            "io": (group / "io.stat").read_text().splitlines(),
            "started_ticks": int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[19]),
        }
        if cgroup(pid, container) == group:
            return sample
    except (OSError, ValueError, KeyError, IndexError):
        pass
    return None


def snapshot(include_redis):
    rows = get_containers()
    replicas = Counter((row[3], row[4]) for row in rows)
    disk = os.statvfs("/")
    available = next(line for line in Path("/proc/meminfo").read_text().splitlines()
                     if line.startswith("MemAvailable:"))
    result = {
        "utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "host_uptime_seconds": int(Path("/proc/uptime").read_text().split(".")[0]),
        "memory_available_bytes": int(available.split()[1]) * 1024,
        "root_available_bytes": disk.f_bavail * disk.f_frsize,
        "root_available_inodes": disk.f_favail,
        "pressure": {kind: Path(f"/proc/pressure/{kind}").read_text().splitlines()
                     for kind in ("cpu", "io", "memory")},
        "services": [sample for row in rows if replicas[(row[3], row[4])] == 1
                     if (sample := get_sample(row)) is not None],
    }
    redis = [row[0] for row in rows if row[3:5] == ["phosphor", "redis"]]
    if include_redis and len(redis) == 1:
        counters = {"connected_clients", "total_commands_processed", "rdb_last_bgsave_status",
                    "aof_enabled", "uptime_in_seconds"}
        try:
            result["redis"] = {key: value for key, _, value in
                               (line.partition(":") for line in
                                docker("exec", redis[0], "redis-cli", "INFO").splitlines())
                               if key in counters}
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            result["redis"] = None
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--redis", action="store_true", help="sample aggregate Redis counters")
    parser.add_argument("--count", type=int, default=1, choices=range(1, 1441),
                        metavar="1..1440", help="number of samples at 60-second intervals")
    args = parser.parse_args()
    for index in range(args.count):
        start = time.monotonic()
        try:
            result = snapshot(args.redis and index % 60 == 0)
        except (OSError, subprocess.SubprocessError):
            result = {"utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                      "status": "unavailable"}
        print(json.dumps(result, sort_keys=True), flush=True)
        if index + 1 < args.count:
            time.sleep(max(0, 60 - (time.monotonic() - start)))


if __name__ == "__main__":
    main()
