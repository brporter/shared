# Shell observability

[Open Grafana](https://telemetry.betaporter.dev) using Microsoft Entra.
The overview links to Todini, OneBigHead, PinVoyager, Phosphor, the VM and
Caddy. Each dashboard is provisioned from this repository. Edit the JSON
here to change it. Event-driven panels can be empty until activity occurs.

## Sign-in and recovery

The single-tenant Shell Grafana application requires assignment. Its web
redirect URI is `https://telemetry.betaporter.dev/login/azuread`. Assign
the Viewer or GrafanaAdmin application role in Enterprise Applications.
Viewers can query both shared data sources across all projects. Restrict
access to trusted operators. Enforce MFA through tenant policy.

Keep GRAFANA_TENANT and GRAFANA_CLIENT_ID in the root-only /opt/shared/.env.
Under /opt/shared/secrets (root, mode 0700) install three files owned by
472:472 with mode 0400. Use the application secret value for `entra`,
a random persistent signing key for `grafana_key` and an independent random
initial admin password for `recovery`. Protect these with encrypted backups.
Rotate the Entra credential before 15 December 2027. Append a replacement,
replace the mounted file, recreate Grafana and verify a fresh sign-in before
removing the old credential.

Local login and HTTP Basic are disabled. For emergency recovery, remove
the public reverse proxy first, serve a maintenance response and verify it.
From SSH only, temporarily enable GF_AUTH_BASIC_ENABLED on Grafana and use
the local admin over the host's private bridge at 172.31.241.99:3000.
Recreate without the override and check anonymous API denial before
restoring the public route. Keep recovery credentials out of shell history.

## Production deployment

Install inventory.json, docker-compose.yml, Caddyfile and this directory under /opt/shared.
Use root-owned files and preserve the existing protected environment and
volumes. Reserve 172.31.241.0/25 for the internal bridges. The external
Docker network web must exist. Start Shared before deploying producers.

```sh
cd /opt/shared
install -d -m 0755 telemetry/container-stats
install -m 0644 telemetry/shell-container-metrics.* /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now shell-container-metrics.timer
docker compose config -q
docker compose up -d
```

Recreate affected services after replacing file bind mounts. Follow the
[Caddy reload procedure](../README.md) for route changes. Caddy requests
P-384 keys for new certificates. The certificate panel reads expiry from
the local Caddy volume. Verify the served chain separately after rotation.

Each application uses its own shell-PROJECT network and the DNS alias
shell-collector on port 4318. Each receiver has a dedicated Prometheus
scrape job. Only Todini sends traces. The collector restricts metric labels
and trace attributes. The query services and Caddy metrics endpoint have
no published ports. The host sampler reads Docker state, Linux counters
and aggregate database statistics every 15 seconds. Only its text output
is mounted into the metrics exporter. Prometheus keeps up to seven days
or 1 GB, and Tempo keeps 24 hours. Local alert rules have no external
notification channel.

Allow two minutes after startup. Run both installed checks.

```sh
ssh shell.betaporter.dev 'sudo -n python3 /opt/shared/operations/verify-shell.py'
ssh shell.betaporter.dev 'sudo -n python3 /opt/shared/operations/verify-telemetry.py'
```

Check a fresh browser sign-in, the overview links and a recent Todini
request ID. Anonymous Grafana API calls should return 401. The former
todini.app/admin/telemetry route should return 404.
