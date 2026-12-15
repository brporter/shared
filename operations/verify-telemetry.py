#!/usr/bin/env python3
"""Run on the VM as root. Check the private targets and query every Prometheus panel."""
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import urlencode
from urllib.request import urlopen

inspect = subprocess.check_output(["docker", "inspect", "shared-prometheus-1"])
address = json.loads(inspect)[0]["NetworkSettings"]["Networks"]["shared_queries"]["IPAddress"]


def get(path):
    with urlopen(f"http://{address}:9090/api/v1/{path}", timeout=20) as response:
        return json.load(response)["data"]


def query(expr):
    return get("query?" + urlencode({"query": expr}))["result"]


targets = get("targets")["activeTargets"]
if len(targets) != 9 or not all(x["health"] == "up" for x in targets):
    raise SystemExit("Missing or unhealthy Prometheus target")
for metric in ("youdo_telemetry_heartbeat_seconds", "http_server_request_duration_seconds_count",
               "pinvoyager_photos_pending", "phosphor_machines", "shell_container_running",
               "shell_pg_connections", "caddy_http_requests_total"):
    if not query(metric):
        raise SystemExit("No samples for " + metric)
if not query("time() - shell_sample_timestamp_seconds < 60"):
    raise SystemExit("Host metrics are stale")

dashboards = list(Path("/opt/shared/telemetry/grafana/dashboards").glob("*.json"))
if len(dashboards) != 7:
    raise SystemExit("Expected seven dashboards")
for path in sorted(dashboards):
    count = populated = 0
    for panel in json.loads(path.read_text())["panels"]:
        for target in panel.get("targets", []):
            if not target.get("expr"):
                continue
            expression = re.sub(r"\$(operation|protocol|result|action)", ".*", target["expr"])
            expression = expression.replace("$__range", "1h").replace("$__rate_interval", "5m")
            try:
                populated += bool(query(expression))
            except Exception:
                print(path.stem, panel["title"], target["refId"])
                raise
            count += 1
    print(f"{path.stem}: {count} valid queries, {populated} with recent activity")
