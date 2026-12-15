#!/usr/bin/env python3
"""Check the single-replica VM deployment without printing private configuration."""
import json
import subprocess

PROJECTS = {
    "shared": ("caddy", "watchtower"),
    "phosphor": ("relay", "postgres", "redis"),
    "onebighead": ("app", "postgres"),
    "pinvoyager": ("api", "frontend", "db"),
    "youdo": ("app", "db", "collector", "container-metrics", "prometheus", "tempo",
              "grafana", "dashboard-gate"),
    "ragbrai": ("ragbrai",),
    "bryanporter": ("bryanporter",),
}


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
        if (project, service) != ("phosphor", "redis"):
            problems.append("service missing from Compose")
        return problems
    image = expected["image"]
    if info["Image"] != docker("image", "inspect", "--format", "{{.Id}}", image):
        problems.append("image mismatch")
    if service in ("app", "api", "frontend", "relay", "bryanporter", "ragbrai"):
        if "@sha256:" not in image or config["Labels"].get("com.centurylinklabs.watchtower.enable") != "false":
            problems.append("release pin or Watchtower opt-out")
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
    for project, services in PROJECTS.items():
        config = json.loads(docker("compose", "--profile", "telemetry", "config",
                                   "--format", "json", cwd="/opt/" + project))
        for service in services:
            problems = verify(project, service, config["services"].get(service))
            print(f"{project}/{service}", ", ".join(problems) or "OK")
            failed |= bool(problems)
    raise SystemExit(int(failed))


if __name__ == "__main__":
    main()
