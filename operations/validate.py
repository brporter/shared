"""Validate production templates using dummy credentials, without starting services."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import release as r

root = r.ROOT
telemetry = root / "telemetry"
pins = r.pins((root / "images.json").read_text())
collector = (telemetry / "collector.yaml").read_text()
scrapes = (telemetry / "prometheus.yaml").read_text()
os.environ.update(GRAFANA_CLIENT_ID="dummy", GRAFANA_TENANT="dummy", POSTGRES_PASSWORD="dummy")


todini_sign_in = {
    "TODINI_MICROSOFT_CLIENT_ID": "example.client",
    "TODINI_MICROSOFT_IOS_CLIENT_ID": "example.client",
    "TODINI_MICROSOFT_API_CLIENT_ID": "example.api",
    "TODINI_APPLE_TEAM_ID": "TEAM123456",
    "TODINI_APPLE_KEY_ID": "KEY1234567",
    "TODINI_APPLE_CLIENT_ID": "example.web",
    "TODINI_APPLE_IOS_CLIENT_ID": "example.ios",
}
os.environ.update(todini_sign_in)


def compose(path):
    return json.loads(subprocess.check_output(
        ["docker", "compose", "-f", path, "config", "--format", "json"]))


platform = compose(root / "docker-compose.yml")
assert set(platform["services"]) == set(r.INVENTORY["shared"]["services"])
assert all("@sha256:" in s["image"] for s in platform["services"].values())
assert "watchtower" not in json.dumps(platform).lower()
addresses, ports = set(), set()
for project, spec in r.INVENTORY.items():
    if "images" not in spec:
        continue
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "docker-compose.yml"
        path.write_text(r.render(project, pins))
        (path.parent / ".env").touch()
        app = compose(path)
    assert app["name"] == project
    assert set(app["services"]) == set(spec["services"])
    assert all("@sha256:" in s["image"] for s in app["services"].values())
    for service in spec["images"]:
        assert app["services"][service]["image"] == pins[f"{project}.{service}"]
    if project == "todini":
        service = app["services"]["app"]
        for key, value in todini_sign_in.items():
            assert service["environment"][key] == value

        # Only the app should receive the Apple signing key.
        assert app["secrets"]["apple-signin"]["file"] == "/opt/todini/secrets/apple-signin.p8"
        signing = next(item for item in service["secrets"] if item["source"] == "apple-signin")
        assert service["environment"]["TODINI_APPLE_PRIVATE_KEY_PATH"] == "/run/secrets/" + signing["target"]
        assert all(item["source"] != "apple-signin" for item in app["services"]["db"].get("secrets", []))
    if "receiver" in spec:
        ip, port = spec["receiver"], spec["port"]
        assert ip not in addresses and port not in ports
        addresses.add(ip)
        ports.add(port)
        assert platform["networks"][project]["name"] == app["networks"]["ingest"]["name"] == spec["network"]
        network = platform["services"]["collector"]["networks"][project]
        assert ip == network["ipv4_address"] and "shell-collector" in network["aliases"]
        assert f"endpoint: {ip}:4318" in collector and f"SIGNALS_IP}}:{port}" in collector
        assert f'job_name: {project}\n    static_configs:\n      - targets: ["collector:{port}"]' in scrapes
        assert "http://shell-collector:4318" in json.dumps(app["services"])
print("Validated all Compose projects and private receivers")
