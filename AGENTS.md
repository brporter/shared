# Production release instructions

This repository is the only place that selects application versions for
shell.betaporter.dev. It validates configuration and publishes no image.
Application repositories independently test, build and publish to GHCR.
Do not add callbacks, deployment credentials or production manifests to them.

## Every change

- Fetch origin/main and start a feature branch from that commit. Keep unrelated
  work intact. Open a PR to main. Never push to main or bypass required checks.
- Use the requesting human’s verified name and GitHub account. Include a line
  such as `Responsible: Bryan Porter (@brporter)` in the PR body. Use the actual
  requester for each change. The named person owns the decisions,
  review and impact of the change. The PR description may explain which AI
  tools were used and how. Reserve authorship, signatures and sign-off for
  people. Keep tool names out of the title and commit attribution.
- Run `bash operations/check.sh`. For changes to operational scripts, also run
  `python3 -m unittest discover -s operations` locally. CI requires configuration
  validation and attribution. There is no unit coverage threshold here.
- Leave merging to the authorized operator unless explicitly asked to merge.
  Closing without merging does nothing.

## Release an image

1. Verify the originating PR merged and its **Publish** run succeeded. Take
   the exact registry reference from the run summary. Independently compare it
   with the digest of the merge SHA tag using
   `docker buildx imagetools inspect ghcr.io/brporter/IMAGE:COMMIT --format '{{.Manifest.Digest}}'`.
   Confirm linux/amd64 support. Never select a moving tag.
2. Check migrations, backups, schema compatibility with the previous version
   and downtime. Preserve previous digests. Check the API and web compatibility
   window for PinVoyager. A Phosphor relay restart disrupts live sessions.
3. Change only intended keys in images.json. Match each service to inventory.json.
   Include source run links, previous and new digests, verification and rollback
   steps in the PR. Keep platform changes in a separate PR.
4. After merge record the merge SHA. The VM polls main about every 90 seconds.
   Compare that SHA with the latest merged change to images.json. A later
   manifest can supersede an intermediate release. A documentation-only merge
   does not advance the applied release SHA.

## Verify on the VM

Run these read-only checks via SSH on shell.betaporter.dev.

```sh
sudo systemctl status shell-release.timer
sudo journalctl -u shell-release.service -n 100 --no-pager
sudo cat /var/lib/shell-release/applied
sudo python3 /opt/shared/operations/verify-shell.py
sudo python3 /opt/shared/operations/verify-telemetry.py
```

Compare the applied SHA and /opt/shared/images.json with the approved manifest.
Verify live digests, HTTPS probes in inventory.json, frontend assets and changed
user paths. Report remaining failures or untested paths. Never print secrets,
full Docker inspection results or rendered environment values.

If a check fails, inspect the journal and /var/lib/shell-release/failed.
A failed service may roll back independently. Inspect every affected service.
Do not retry an incompatible schema or delete state. Follow the
[recovery instructions](README.md#failure-and-rollback) and restore compatible
pins via another PR. Platform changes require an explicit reviewed installation
following [the installation guide](README.md#ownership-and-installation).
