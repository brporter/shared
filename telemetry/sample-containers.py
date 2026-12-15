#!/usr/bin/env python3
"""Publish host, PostgreSQL and Compose resource counters."""

import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import contextlib
import http.client
import json
import os
from pathlib import Path
import re
import socket
import sys
import tempfile
import time
import ssl
import subprocess

API_VERSION = "/v1.44"
PROJECT_LABEL = "com.docker.compose.project"
SERVICE_LABEL = "com.docker.compose.service"
PROJECTS = {"youdo", "onebighead", "phosphor", "pinvoyager", "shared", "bryanporter", "ragbrai"}
SOCKET_TIMEOUT = 4
NANOSECONDS_PER_SECOND = 1_000_000_000
PREFIX = "shell_container_"
METRICS = {
    "running": ("gauge", "Container running and not paused."),
    "unhealthy": ("gauge", "Docker health check failing."),
    "restarts_total": ("counter", "Docker restarts since creation."),
    "oom": ("gauge", "Docker OOM killed flag."),
    "cpu_seconds_total": ("counter", "CPU time consumed by all processes in the container."),
    "memory_bytes": ("gauge", "Memory charged to the container, including filesystem cache."),
    "memory_working_set_bytes": ("gauge", "Charged memory excluding inactive file cache."),
    "memory_limit_bytes": ("gauge", "Effective memory limit, including the host limit for uncapped containers."),
    "network_receive_bytes_total": ("counter", "Bytes received across the container network interfaces."),
    "network_transmit_bytes_total": ("counter", "Bytes sent across the container network interfaces."),
    "disk_read_bytes_total": ("counter", "Bytes read from block devices."),
    "disk_write_bytes_total": ("counter", "Bytes written to block devices."),
    "sample_timestamp_seconds": ("gauge", "Unix time of the last successful container sample."),
}


class DockerConnection(http.client.HTTPConnection):
    def __init__(self, socket_path):
        super().__init__("localhost", timeout=SOCKET_TIMEOUT)
        self.socket_path = socket_path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.socket_path)


def docker_get(socket_path, path):
    with contextlib.closing(DockerConnection(socket_path)) as connection:
        connection.request("GET", API_VERSION + path)
        response = connection.getresponse()
        if response.status != http.HTTPStatus.OK:
            raise OSError(f"Docker stats request returned HTTP {response.status}")
        return json.load(response)


def resource_values(container, stats):
    # Docker reports cumulative CPU nanoseconds and memory in bytes.
    cpu = stats.get("cpu_stats", {}).get("cpu_usage", {}).get("total_usage")
    if cpu is not None:
        yield "cpu_seconds_total", cpu / NANOSECONDS_PER_SECOND

    memory = stats.get("memory_stats", {})
    if "usage" in memory:
        usage = memory["usage"]
        cache = memory.get("stats", {})
        inactive = cache.get("total_inactive_file", cache.get("inactive_file", 0))
        yield "memory_bytes", usage
        yield "memory_working_set_bytes", max(usage - inactive, 0)
    if "limit" in memory:
        yield "memory_limit_bytes", memory["limit"]

    # A sidecar sharing another container's network would double-count traffic.
    interfaces = stats.get("networks", {})
    mode = container.get("HostConfig", {}).get("NetworkMode", "")
    if interfaces and mode not in ("host", "none") and not mode.startswith("container:"):
        yield "network_receive_bytes_total", sum(net["rx_bytes"] for net in interfaces.values())
        yield "network_transmit_bytes_total", sum(net["tx_bytes"] for net in interfaces.values())

    block = stats.get("blkio_stats") or {}
    if "io_service_bytes_recursive" in block:
        # Docker encodes an idle Linux cgroup's empty list as null.
        io = block["io_service_bytes_recursive"] or []
        yield "disk_read_bytes_total", sum(entry["value"] for entry in io if entry["op"].lower() == "read")
        yield "disk_write_bytes_total", sum(entry["value"] for entry in io if entry["op"].lower() == "write")


def take_sample(socket_path, container):
    cid = container["Id"]
    service = container["Labels"][SERVICE_LABEL]
    if not re.fullmatch(r"[a-f0-9]{64}", cid):
        raise ValueError("Unexpected Docker container ID")

    project = container["Labels"][PROJECT_LABEL]
    labels = f'project="{project}",service="{service}",container_id="{cid[:12]}"'
    values = {}
    try:
        info = docker_get(socket_path, f"/containers/{cid}/json")
        state = info["State"]
        values.update(running=int(state["Status"] == "running"),
                      unhealthy=int(state.get("Health", {}).get("Status") == "unhealthy"),
                      restarts_total=info["RestartCount"], oom=int(state["OOMKilled"]))
        if values["running"]:
            stats = docker_get(socket_path, f"/containers/{cid}/stats?stream=false&one-shot=true")
            values.update(resource_values(container, stats))
            values["sample_timestamp_seconds"] = time.time()
    except (OSError, http.client.HTTPException) as error:
        print(f"{service}: {error}", file=sys.stderr)
    return labels, values


def collect(socket_path):
    containers = docker_get(socket_path, "/containers/json?all=true")
    selected = [
        container for container in containers
        if container.get("Labels", {}).get(PROJECT_LABEL) in PROJECTS
        and re.fullmatch(r"[a-z0-9_-]+", container["Labels"].get(SERVICE_LABEL, ""))
        and container["Labels"].get("com.docker.compose.oneoff", "").lower() != "true"
    ]

    # Concurrent requests keep a slow Docker stats response from blocking the project.
    series = defaultdict(list)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = pool.map(lambda container: take_sample(socket_path, container), selected)
        for labels, values in results:
            for metric, value in values.items():
                series[metric].append(f"{PREFIX}{metric}{{{labels}}} {value}")
    return series


def publish(folder, series):
    # The exporter should see complete snapshots even during a concurrent scrape.
    with tempfile.NamedTemporaryFile(mode="w", dir=folder, delete=False) as output:
        source = Path(output.name)
        try:
            for metric, rows in sorted(series.items()):
                kind, description = METRICS[metric]
                output.write(f"# HELP {PREFIX}{metric} {description}\n")
                output.write(f"# TYPE {PREFIX}{metric} {kind}\n")
                output.write("\n".join(sorted(rows)) + "\n")
            for line in host_metrics():
                output.write(line + "\n")
            output.flush()
            source.chmod(0o644)
            source.replace(folder / "containers.prom")
        finally:
            source.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--socket", default="/var/run/docker.sock")
    parser.add_argument("--interval", type=int, default=0)
    parser.add_argument("directory", type=Path)
    arguments = parser.parse_args()
    while True:
        publish(arguments.directory, collect(arguments.socket))
        if arguments.interval <= 0:
            return
        time.sleep(arguments.interval)


def host_metrics():
    yield f"shell_sample_timestamp_seconds {time.time()}"
    yield f"shell_uptime_seconds {Path('/proc/uptime').read_text().split()[0]}"
    yield f"shell_load1 {Path('/proc/loadavg').read_text().split()[0]}"
    cpu = Path("/proc/stat").read_text().splitlines()[0].split()[1:9]
    for mode, value in zip("user nice system idle iowait irq softirq steal".split(), cpu):
        yield f'shell_cpu_seconds_total{{mode="{mode}"}} {int(value) / os.sysconf("SC_CLK_TCK")}'
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, value, *_ = line.split()
        if key in {"MemAvailable:", "MemTotal:", "SwapFree:", "SwapTotal:"}:
            yield f"shell_{key[:-1].lower()}_bytes {int(value)*1024}"
    disk = os.statvfs("/")
    yield f"shell_disk_available_bytes {disk.f_bavail * disk.f_frsize}"
    yield f"shell_disk_total_bytes {disk.f_blocks * disk.f_frsize}"
    yield f"shell_inodes_available {disk.f_favail}"
    for line in Path("/proc/net/dev").read_text().splitlines()[2:]:
        interface, data = line.split(":")
        if interface.strip().startswith(("eth", "en")):
            for direction, pos in (("receive", 0), ("transmit", 8)):
                yield f'shell_network_{direction}_bytes_total{{interface="{interface.strip()}"}} {data.split()[pos]}'
    directory = Path("/var/lib/docker/volumes/shared_caddy-data/_data/caddy/certificates")
    domains = set(re.findall(r"^([a-z0-9.-]+) \{", Path("/opt/shared/Caddyfile").read_text(), re.M))
    for cert in directory.glob("*/*/*.crt"):
        if cert.stem not in domains:
            continue
        try:
            expiry = ssl._ssl._test_decode_cert(str(cert))["notAfter"]
            yield f'shell_cert_expiry_seconds{{host="{cert.stem}"}} {ssl.cert_time_to_seconds(expiry)}'
        except (OSError, ValueError):
            print("Certificate unavailable", file=sys.stderr)
    for project, service in (("phosphor", "postgres"), ("onebighead", "postgres"),
                             ("pinvoyager", "db"), ("youdo", "db")):
        query = ("SELECT numbackends,xact_commit,xact_rollback,deadlocks,blks_hit,blks_read "
                 "FROM pg_stat_database WHERE datname=current_database()")
        try:
            result = subprocess.run(
                ["docker", "exec", f"{project}-{service}-1", "sh", "-c",
                 'exec psql -XAt -U "$POSTGRES_USER" -d "${POSTGRES_DB:-$POSTGRES_USER}" -c "$1"',
                 "stats", query], capture_output=True, check=True, timeout=3, text=True)
            names = "connections commits_total rollbacks_total deadlocks_total hits_total reads_total".split()
            for key, value in zip(names, result.stdout.strip().split("|"), strict=True):
                yield f'shell_pg_{key}{{project="{project}"}} {int(value)}'
        except (subprocess.SubprocessError, ValueError):
            print(f"{project} database stats unavailable", file=sys.stderr)


if __name__ == "__main__":
    main()
