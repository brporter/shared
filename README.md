# Shell production

This repository owns production on shell.betaporter.dev. Application CI publishes
Linux amd64 candidates. Only a merged pull request selecting immutable image
digests in [images.json](images.json) promotes application versions.

See [the release checklist](AGENTS.md) for attribution, approval and verification.

## Promote an application

1. Select the successful application build. Copy its full GHCR reference from
   the workflow summary. Check the commit and any schema or data migration.
2. Change the intended value in images.json on a branch. Keep the release PR
   separate from infrastructure edits. Include the build link, compatibility
   check and rollback digest. Run `bash operations/check.sh`.
3. Merge the PR to main after **Validate Shell** and **Verify** pass. Closing without merging
   has no effect. The VM checks main every 90 seconds. It verifies that the
   most recent first-parent commit affecting images.json is a merged PR to
   this repository. No Actions runner has production credentials.
4. Check `sudo journalctl -u shell-release.service -n 60` on the VM.
   Confirm the applied commit in `/var/lib/shell-release/applied` and verify
   the affected user path. A green GitHub check validates the configuration.
   The VM records the deployment outcome separately.

The VM converges to the latest merged manifest. Rapid merges can skip intermediate
versions. A host lock serializes releases. The installer uses root-owned templates,
pulls only changed digests, recreates one service at a time without dependencies,
verifies the image ID and probes HTTPS. Brief interruptions are possible.
PostgreSQL, volumes, Caddy and observability stay independent. Keep previous images available for rollback.

## Failure and rollback

Only promote versions compatible with the previous schema. Back up state and
complete required manual migrations first. A failed start or probe attempts
to restore that service's previous image. Already successful services remain
updated. No schema or volume is rolled back. Merge a PR restoring compatible
pins to reverse a release. If a pull or restart fails, inspect the journal,
fix the cause and merge corrected pins. To retry the same approved commit
after repair, remove `/var/lib/shell-release/failed` and start
`shell-release.service`. Stop the timer before manual recovery and confirm the
oneshot has finished. See [recovery](operations/RECOVERY.md).

## Ownership and installation

- [inventory.json](inventory.json) lists projects, probes, private receivers,
  image repositories and databases. Phosphor Redis is observed separately.
- [applications](applications) contains the production Compose templates.
  Each project keeps its existing directory, networks and volumes. Install
  protected environment files under `/opt/PROJECT/.env` with mode 0600.
- [Telemetry](telemetry/README.md) owns the single collector, dashboards,
  shared data sources and local alerts. Dashboard UIDs stay stable across folders.
- [Caddyfile](Caddyfile) owns all production routes. App repos own local
  Compose, application code, migration tooling, instrumentation and image builds.

From a reviewed checkout install Caddyfile, docker-compose.yml, inventory.json,
applications, operations and telemetry under /opt/shared as root. Preserve
secrets, container-stats and volumes. On first setup initialize /opt/shared/images.json
with the actual running pins. This file tracks verified state on the VM.
Never overwrite it with a candidate during a configuration update. Install the
platform first. For each project, render its stack from the installed files,
then validate with its own environment. For example, as root:

```sh
cd /opt/shared
python3 operations/release.py --render todini > /opt/todini/docker-compose.yml
docker compose -f /opt/todini/docker-compose.yml config -q
install -m 0644 operations/shell-release.{timer,service} /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now shell-release.timer
systemctl start shell-release.service
```

The VM needs Python 3.12, Git, Docker Compose, public GitHub access and read
access to the packages. The bare fetch never checks out remote scripts.
Configuration drift blocks promotion and raises a local alert. Install reviewed
infrastructure changes explicitly, reload affected services and run both
[verification scripts](telemetry/README.md). The release timer checks rendered
stacks and running images, and publishes its status to Prometheus. No
external notification channel is configured.

## First Todini deployment

Schedule a maintenance window for the platform and image changes together.
Stop the release timer and wait for the service to exit before merging
the platform change. The service key changes without promoting an image.
Never start the previous image with the new template. Keep its matching
stack, database, credentials and digest together for recovery.

1. Verify the [launch settings](https://github.com/brporter/todini/blob/main/docs/todini-setup.md).
   Confirm a full restore, drain edits and stop application writers.
   Save the installed configuration and release state outside the checkout.
2. Review and merge the separate image selection. Check its digest.
   Install the reviewed platform and tunnel directories. Recreate Caddy
   for the changed mount. Retain its TLS volumes. The new telemetry
   network reuses the previous subnet. Disconnect the old stack and
   collector before replacing that network. Verify other services.
3. Prepare `/opt/todini/.env`, the signing key and a fresh database volume.
   Render from the reviewed release checkout for staging. Keep the installed
   image ledger unchanged until the new stack passes its checks.
   Follow the [data transfer](https://github.com/brporter/todini/blob/main/deploy/vm/TRANSFER.md).
   Never reuse the previous PostgreSQL volume with the new image.
4. Check the production host, developer association file, both sign-in
   paths, live sync, invitations and telemetry. Confirm every running digest
   matches the approved manifest. Record the verified new service key and
   digest in the installed ledger, restart reconciliation and verify
   the applied merge. Resume traffic only after all checks pass.

If verification fails before writes resume, restore the previous stack,
network, routes and release state together. Keep reconciliation stopped
until the matching configuration and pins have been restored by review.
After new writes, freeze traffic and reconcile data before rollback.

## Todini Microsoft sign-in

Before installing the template, set `TODINI_MICROSOFT_API_CLIENT_ID` in
`/opt/todini/.env` to the production API registration's application ID,
without `api://`. Keep `TODINI_MICROSOFT_CLIENT_ID` and
`TODINI_MICROSOFT_IOS_CLIENT_ID` equal to the client registration's ID.
The client needs the API's delegated `Todini.SignIn` permission.

Render and validate the stack with the current image before promoting
the new image. After promotion, check that the Microsoft iOS entry in
`/api/session` lists the client ID as `client` and the API ID as `server`.
Test sign-in with Authenticator and the browser on the updated iOS app.

## Todini Apple sign-in

Before installing the Todini template, set `TODINI_APPLE_TEAM_ID` and
`TODINI_APPLE_KEY_ID` in `/opt/todini/.env`. Use `app.todini.web` and
`app.todini.ios`. Register both the production and developer callbacks
on the shared Services ID. Use a separate production signing key.

Install the matching private key outside Git. Compose mounts it read-only
for the app. The app runs as UID 10001 and needs read access.

```sh
sudo chmod 0400 /opt/todini/secrets/apple-signin.p8
sudo chown 10001:10001 /opt/todini/secrets/apple-signin.p8
```

Follow [Ownership and installation](#ownership-and-installation) to install
the reviewed template and render the stack with the current image pins.
From `/opt/todini`, run `sudo docker compose config -q` before running
`sudo docker compose up -d --no-deps --force-recreate app`.
Check readiness and test Apple sign-in on web and iOS. Repeat after five
minutes to verify renewal. For rollback, restore the previous template
with valid static secrets, render it again and recreate the app.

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

Verify the changed route over HTTPS. For Todini, once the application is deployed
on `web` under the alias `todini` and DNS points to the VM, use
`curl -fsS https://todini.app/ready`. Verify the apex and www records point
to the VM before switching traffic.

## Todini development tunnels

Azure DNS points `local.todini.app` at this VM, and Caddy manages the public
certificate. The Caddyfile maps the first path segment to
`/run/todini-tunnels/<developer>/app.sock` and strips that segment before
forwarding. The association file at the domain root identifies the signed
Todini iOS app independently of which tunnels are connected.

Install [todini-tunnels.conf](todini-tunnels.conf) on a new VM:

```sh
sudo install -m 0644 todini-tunnels.conf /etc/tmpfiles.d/todini-tunnels.conf
sudo systemd-tmpfiles --create /etc/tmpfiles.d/todini-tunnels.conf
```

To onboard another developer, give them a VM login and add a directory entry
owned by that login with mode `0700`. Apply the updated file with
`systemd-tmpfiles --create`. Developers can then create their own SSH reverse
socket. Caddy uses the same rule for every developer, so it needs no reload.
Register that developer’s complete return URLs with the sign-in providers.
