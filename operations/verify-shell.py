#!/usr/bin/env python3
"""Check the single-replica VM deployment without printing private configuration."""
import json
import release
import subprocess
from pathlib import Path

PROJECTS = json.loads((Path(__file__).resolve().parents[1] / "inventory.json").read_text())


def docker(*args, cwd=None):
    return subprocess.check_output(["docker", *args], cwd=cwd, text=True, timeout=30).strip()


def verify(project, service, expected):
    ids = docker("ps", "-q", "--filter", f"label=com.docker.compose.project={project}",
                 "--filter", f"label=com.docker.compose.service={service}").split()
    if len(ids) != 1:
        return ["expected one running container"]
    info, = json.loads(docker("inspect", ids[0]))
    state = info["State"]
    config = info["Config"]
    problems = []
    if state.get("Health", {}).get("Status", "healthy") != "healthy":
        problems.append("health check")
    if state["OOMKilled"] or info["RestartCount"]:
        problems.append("OOM or restart")
    if expected is None:
        if service not in PROJECTS[project].get("unmanaged", []):
            problems.append("service missing from Compose")
        return problems
    image = expected["image"]
    if info["Image"] != docker("image", "inspect", "--format", "{{.Id}}", image):
        problems.append("image mismatch")
    if "@sha256:" not in image:
        problems.append("missing digest")
    log = info["HostConfig"]["LogConfig"]
    wanted = expected["logging"]
    if log["Type"] != wanted["driver"] or any(
            log["Config"].get(k) != v for k, v in wanted["options"].items()):
        problems.append("log settings")
    if "healthcheck" in expected:
        probe = config.get("Healthcheck", {})
        seconds = 30 if service in ("postgres", "db") else 60
        if probe.get("Interval") != seconds * 10**9 or probe.get("StartInterval") != 5 * 10**9:
            problems.append("probe interval")
    return problems


def main():
    failed = False
    selection = release.pins((release.ROOT / "images.json").read_text())
    if docker("image", "ls", "--format", "{{.Repository}}").count("watchtower"):
        print("Unexpected Watchtower image")
        failed = True
    for project, spec in PROJECTS.items():
        if "images" in spec and (Path("/opt") / project / "docker-compose.yml").read_text() != release.render(project, selection):
            print(f"{project} Compose drift")
            failed = True
        services = spec["services"] + spec.get("unmanaged", [])
        config = json.loads(docker("compose", "config",
                                   "--format", "json", cwd="/opt/" + project))
        for service in services:
            problems = verify(project, service, config["services"].get(service))
            print(f"{project}/{service}", ", ".join(problems) or "OK")
            failed |= bool(problems)
    raise SystemExit(int(failed))


if __name__ == "__main__":
    main()
