#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m unittest discover -s operations
python3 operations/validate.py
export GRAFANA_CLIENT_ID=dummy GRAFANA_TENANT=dummy
image() { docker compose config --images "$1"; }
docker run --rm -v "$PWD/Caddyfile:/etc/caddy/Caddyfile:ro" "$(image caddy)" caddy validate --config /etc/caddy/Caddyfile
docker run --rm -v "$PWD/telemetry/collector.yaml:/collector.yaml:ro" -e SIGNALS_IP=172.31.241.66 "$(image collector)" validate --config=/collector.yaml
docker run --rm --entrypoint promtool -v "$PWD/telemetry/prometheus.yaml:/etc/prometheus/prometheus.yml:ro" -v "$PWD/telemetry/prometheus-rules.yaml:/etc/prometheus/rules.yaml:ro" "$(image prometheus)" check config /etc/prometheus/prometheus.yml
docker run --rm --entrypoint promtool -v "$PWD/operations/alerts.test.yml:/tests/alerts.test.yml:ro" -v "$PWD/telemetry/prometheus-rules.yaml:/tests/prometheus-rules.yaml:ro" "$(image prometheus)" test rules /tests/alerts.test.yml
