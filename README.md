# Shared VM infrastructure

This repository tracks the Caddy reverse proxy and Watchtower stack on
`shell.betaporter.dev`. The stack runs from `/opt/shared` and connects Caddy to
application containers over the external Docker network named `web`.

## How the Caddyfile gets to the VM

The shared Caddyfile is deployed manually. The VM has a root-owned
`/opt/shared/Caddyfile` and no Git checkout under `/opt/shared`. Docker mounts
that host file read-only at `/etc/caddy/Caddyfile` in `shared-caddy-1`. On
December 7, 2026, the VM copies of `Caddyfile` and `docker-compose.yml` both
matched the local repository byte for byte. [Compose configuration](docker-compose.yml)

The VM's sudo journal records the Pinvoyager route deployment on October 12,
2026 at 00:55 UTC. The operator validated a staged copy, backed up the live file
to `/opt/shared/Caddyfile.before-pinvoyager`, wrote the staged contents into the
live file, then validated and reloaded Caddy in the running container. Caddy's
log records a successful configuration load.

## Production releases

The VM uses digest pins and disables Watchtower for application and static
site containers. A push to a registry alone does not change those containers.
See [recovery](operations/RECOVERY.md) and [rollout status](operations/SHELL-EFFICIENCY-STATUS.md).
From the project directory, set the reviewed image digest and Watchtower
opt-out in the protected environment file. Run the release helper under
sudo with the normal Compose profiles. For YouDo, use
`sudo env COMPOSE_PROFILES=telemetry bash /path/to/release-service.sh ...`.
For an image transferred via `docker load`, pass `--local` before the service
name. Verify the archive checksum and local digest first. Retain a copy of
each locally loaded archive outside the VM.

Run `ssh shell.betaporter.dev 'sudo -n python3 -' < operations/verify-shell.py`
from this checkout to verify running images, log limits, health checks and
release labels. Then exercise the public routes for the affected services.
Run `deploy/check-web.sh` in Pinvoyager to verify the HTML and a referenced
JavaScript asset after publishing the frontend.

## GitHub Actions and Watchtower

- The GitHub API reported zero workflows and zero workflow runs for
  `brporter/shared`. The VM inspection found no matching Actions runner
  service or scheduled Caddyfile deployment. [Shared repository Actions](https://github.com/brporter/shared/actions)
- Pinvoyager and OneBigHead each have a **Deploy to Production** workflow that
  builds and publishes application images to GitHub Container Registry.
  Watchtower polls every five minutes and updates containers that opt in.
  The workflows publish images. The Caddyfile is deployed through the host bind
  mount. [Pinvoyager workflow](https://github.com/brporter/pinvoyager/actions/workflows/deploy.yml) · [OneBigHead workflow](https://github.com/brporter/onebighead/actions/workflows/deploy.yml)

A GitHub Actions workflow for this repository could run the file deployment
below with OpenSSH. A manually triggered job can validate the checked-out file,
stage it on the VM, and invoke a VM-side deploy command that backs up the live
file and reloads Caddy. It would need an SSH identity authorized for that
command and a pinned VM host key.

## Deploy a Caddyfile update

Run from this repository. Review the diff against the live copy for changes that
need to be carried back into the repository.

```sh
ssh shell.betaporter.dev 'cat /opt/shared/Caddyfile' | diff -u - Caddyfile
```

Stage and validate the candidate before writing to the live file. Write into the
existing file so the running container retains the same file bind mount.

```sh
staged=$(ssh shell.betaporter.dev 'mktemp /tmp/shared-Caddyfile.XXXXXX') &&
scp Caddyfile "shell.betaporter.dev:$staged" &&
ssh shell.betaporter.dev bash -s -- "$staged" <<'REMOTE'
set -eu
staged=$1
live=/opt/shared/Caddyfile
trap 'rm -f "$staged"' EXIT
test -s "$staged"

sudo -n docker exec -i shared-caddy-1 caddy validate \
  --config /dev/stdin --adapter caddyfile < "$staged"

backup=$(sudo -n mktemp /opt/shared/Caddyfile.backup.XXXXXX)
sudo -n cp -p "$live" "$backup"
printf 'Backup saved to %s\n' "$backup"

if sudo -n tee "$live" < "$staged" > /dev/null &&
   sudo -n docker exec shared-caddy-1 caddy validate \
     --config /etc/caddy/Caddyfile --adapter caddyfile &&
   sudo -n docker exec shared-caddy-1 caddy reload \
     --config /etc/caddy/Caddyfile --adapter caddyfile
then
  printf 'Caddy configuration loaded\n'
else
  sudo -n sh -c 'cat "$1" > "$2"' sh "$backup" "$live"
  sudo -n docker exec shared-caddy-1 caddy reload \
    --config /etc/caddy/Caddyfile --adapter caddyfile
  exit 1
fi
REMOTE
```

Verify the changed route over HTTPS. For YouDo, once the application is deployed
on `web` under the alias `youdo` and DNS points to the VM, use
`curl -fsS https://getyoudo.com/ready`. The Azure DNS apex A record for
`getyoudo.com` is an alias to the VM’s `shell-ip` public IP resource.

## YouDo development tunnels

Azure DNS points `local.getyoudo.com` at this VM, and Caddy manages the public
certificate. The Caddyfile maps the first path segment to
`/run/youdo-tunnels/<developer>/app.sock` and strips that segment before
forwarding. The association file at the domain root identifies the signed
YouDo iOS app independently of which tunnels are connected.

Install [youdo-tunnels.conf](youdo-tunnels.conf) on a new VM:

```sh
sudo install -m 0644 youdo-tunnels.conf /etc/tmpfiles.d/youdo-tunnels.conf
sudo systemd-tmpfiles --create /etc/tmpfiles.d/youdo-tunnels.conf
```

To onboard another developer, give them a VM login and add a directory entry
owned by that login with mode `0700`. Apply the updated file with
`systemd-tmpfiles --create`. Developers can then create their own SSH reverse
socket. Caddy uses the same rule for every developer, so it needs no reload.
Register that developer’s complete return URLs with the sign-in providers.
