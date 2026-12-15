# Shell efficiency rollout status

15 December 2026, UTC. Candidate changes are on local review branches. Production
inspection used read-only commands. The VM retains its current 2 vCPU plan
and four independent PostgreSQL clusters. Host-wide metrics use the private
operator report. Existing YouDo dashboard permissions and storage stay within
its existing audience.

## Baseline and recovery

- T00 recorded 20 running containers, 1,636 MiB available memory, 13 GiB free
  on root, 95% free inodes, zero swap, and 2.7 GiB of journals. The private
  workstation collector began its seven-day run at 15:28 UTC. It takes samples
  every minute, rotates files at UTC midnight, and polls Redis about hourly.
  Workstation sleep or disconnection can leave gaps. Mark the deployment,
  maintenance, and photo import windows before comparing results.
- T01 recorded running image IDs and registry digests. YouDo's Collector
  (384 MiB) and Grafana (1 GiB) limits account for the Compose drift. The
  reconciled file has the same SHA-256 as the live file. The installed
  metrics timer and service also matched the release sources. The matching
  release archive and its checksums passed verification.
- The OneBigHead Linux image started and ran the EF bundle twice. The
  disposable PostgreSQL restore matched seven migration records, a fixture
  row digest, and an identity sequence. The visible backups for OneBigHead and
  YouDo establish local file presence. Verify off-host recovery for all four
  databases and their associated data before booking a database recreation.
  The encrypted backup tool also passed a disposable checksum, role archive,
  and PostgreSQL restore rehearsal. The off-host repository and recipient
  must be set before transferring production data.
- The shared branch includes the deployed Caddyfile, developer tunnel mount,
  and tmpfiles policy as a separate reconciliation commit. Their checksums
  matched the VM copies before staging. Caddy 2.11.4 validated the file and
  the disposable routing fixture covered upstream selection, redirects,
  developer prefix rewriting and the offline response after a socket stopped.
- A one-hour journal snapshot included 1,550 systemd entries, 864 platform
  monitoring entries, 527 authentication entries, and 363 Phosphor entries.
  Confirm retention and forwarding with the operator before applying the
  journald drop-in.

Keep private evidence outside the repositories. The sampler can also run
once from a workstation:

```sh
umask 077
ssh -T -o BatchMode=yes shell.betaporter.dev 'sudo -n python3 - --redis' \
  < operations/shell-baseline.py > snapshot.json
```

Use `started_ticks` and host uptime to reset counter deltas after container
replacements and host restarts. Subtract the Redis observation command from
command deltas. The connected client count includes the observer. Treat
missing samples as unavailable.

The operator-only summary reports CPU cores, charged peak and working
memory, restart counts, observed OOM kills, and disk runway. Run
`python3 operations/capacity-report.py /protected/baseline/*.jsonl` against
each comparable window.

## Local review branches

| Repository | Branch |
| --- | --- |
| Shared VM configuration and operations | `shell-efficiency/operations` |
| OneBigHead | `shell-efficiency/onebighead` |
| Pinvoyager | `shell-efficiency/pinvoyager` |
| YouDo | `shell-efficiency/youdo` |
| Phosphor | `shell-efficiency/phosphor` |
| Bryanporter.com | `shell-efficiency/bryanporter` |
| RAGBRAI | `shell-efficiency/ragbrai` |

Each branch is under the workstation's `.shell-efficiency` directory.
The original Shared and OneBigHead working directories still hold their
separate work. Review by comparing each branch with its `origin/main`.

## Candidate releases

| Work | Candidate and verification | Pending rollout evidence |
| --- | --- | --- |
| T01 release control | All six app and static services accept a pinned image and a Watchtower opt-out. OneBigHead manual builds publish a SHA tag by default. | Pin the running digest and disable Watchtower for the selected service before publishing a candidate. Pair Pinvoyager API and web digests. Record the old and new digests and rehearse rollback. |
| T02 probes | Four PostgreSQL configurations passed cold and existing-data startup checks in Docker. Slow initialization reproduced an early Unix socket response. The loopback TCP probes kept the containers in startup until the final listener was available. Pinvoyager has 60-second API and web health checks. The nginx fixture showed a quiet loopback probe, a logged external probe, SPA fallback, and a missing-asset 404. | Verify failure detection and Pinvoyager `/ready` in a release rehearsal. Measure health event counts, DB sessions, CPU, and log bytes. |
| T03 disk | Seven Compose projects have bounded 10 MiB × 2 JSON logs for their general services. YouDo telemetry keeps 5 MiB × 2. A disposable container rotated logs and served the retained tail. The journald drop-in is staged. Pinvoyager estimates in-flight and durable pending writes and returns a retryable 507 before staging when space is insufficient. | Confirm forwarding, rotate with planned service recreations, and repeat the disk test with a maximum-size import. |
| T04 orphan discovery | Minute maintenance and hourly discovery are separate changes. Discovery batches up to 256 hashes, queries references, and repeats the check under lock before each removal. The healthy fixtures used 4 queries for 1,924 paths and 40 for 20,000 paths, with zero locked rechecks. Tests cover adoption after the batch read, symlinks, SQL failure, shared hashes, and stale versus recent files. | Roll out cadence before batching and compare scans, locked checks, scheduled deletions, and foreground latency against the probe baseline. |
| T05 conversions | The Pinvoyager VM candidate allows one conversion at a time. Recovery and live uploads now share one in-process claim per photo. The workstation Release rehearsal used one worker and captured 54 resize and encode measurements across JPEG, HEIC, and transparent PNG inputs. Three measured batches of three 12–24 MP photos took 2.38–2.49 seconds each. | Verify host peak memory with legal maximum-size inputs and queue age through a 50-photo import. Queue depth, byte-budget trials, pool limits, and precompression depend on those measurements. |
| T06 Linux publish | The matched portable and Linux x64 publish directories measured 454 MiB and 28 MiB before adding the same frontend, seeds, and EF bundle. Both Docker builds used the same base image. Local Docker-reported image size fell from 322 MB to 176 MB. The runtime image retains the EF bundle. Linux x64 codec tests found a missing fontconfig dependency. The fixed review image resolves Skia's native dependencies and all 26 Linux codec tests passed with fontconfig installed. | Rehearse migration from the current production revision before release. Keep the manual bundle until a separate delivery rehearsal succeeds. |
| T07 OneBigHead | Eight pending bulk jobs and one worker. Collection-scoped admissions are atomic within the workspace. Full queues return 503 with retry guidance. Shutdown drains within the host deadline. Image uploads share one pre-binding permit and one original-byte buffer. Bulk enqueue bodies are capped at 2 MiB. Skia probes sizes before allocation and samples supported large formats. A Release publish property selects the workstation GC experiment. Backend and frontend suites met 100% coverage thresholds. | Compare GC and checkout waits under matched load. Treat EF query tuning as conditional on profiles. |
| T08 YouDo sync | Opt-in browser telemetry counts visible and hidden scheduled wakes, reads, and unchanged results. A default-off build switch backs off only clean hidden personal reads after an unchanged result. Visible recovery, hidden edits, and shared-list revocation passed the fixture checks. Web coverage passed at 100% for lines and functions. | Use observed empty reads and the product's revocation target to decide whether to enable the switch. |
| T09 observability | Three component self-scrapes use 60 seconds. Application and container scrapes use 15 seconds. Collector error counts use a four-minute query window. Private Prometheus rules warn on 6,000 active series and failed scrapes. Pinned promtool and all six dashboard smoke tests passed, including request lookup, revocation, and exporter outage behavior. | Measure real sample rate, series count, retained trace lookup, and cold-start and query memory. Keep the dashboard continuously available pending an operator decision. |
| T10 telemetry access | Use the private operator capacity report for cross-project data. Pinvoyager and OneBigHead support optional metrics-only HTTP/protobuf exports. OneBigHead has no public production scrape route. Receiver settings default to unset. | Keep new series out of YouDo. Connecting a producer requires an independently authorized private receiver. |
| T11 PostgreSQL | Keep four clusters. All four Compose database role names currently have bootstrap privileges. Phosphor's pgx default is at least four connections and uses the available CPU count if higher. | Measure pool waits and verify runtime roles. Trial independent tuning first. A shared cluster has no demonstrated capacity benefit at the required threshold and is out of this release. |
| T12 remaining services | Redis baseline collection is running. Redis references in the current Phosphor checkout are historical. No current deployment manifest or systemd unit in the checked paths references it, and it has no host port mapping. Public smoke checks returned 200 for OneBigHead health, Pinvoyager readiness, YouDo readiness, RAGBRAI JSON, the personal homepage, and Phosphor HTTPS. Anonymous dashboard access was denied. | Verify Redis dependency history, persistence recovery, and a relay reconnect within the observation window. Both static images passed local HTTP and cache checks. Phosphor's synthetic relay kept the same SSH host key after recreation. Keep the current static hosting and edge topology. |
| T13 capacity | Compare against the 2 vCPU host and the 1 GiB busy-memory target. | Record seven matched post-release days, joint cold starts, largest photo bursts, and independent recovery. |

## Release order

1. Complete backup and restore checks, establish the maintenance window, and
   reconcile the pending live files and previous digests.
2. Apply one service change per window. The staged release helper holds a
   host-wide lock across the targeted pull, recreate and smoke check. It
   checks the selected digest and Watchtower opt-out before pulling.
   From the reviewed Pinvoyager project directory, for example:

   ```sh
   sudo -n bash /path/to/operations/release-service.sh api IMAGE@sha256:DIGEST -- \
     curl -fsS --max-time 10 https://pinvoyager.com/ready
   ```

   Use the same reviewed lock for a rollback.
3. Run Compose with its production profiles and overrides, validate the
   candidate, and recreate only the intended service. Verify readiness, digest,
   mounts, and the affected product path. Save sanitized results alongside the
   private release record.
4. Roll back by restoring the reviewed configuration and previous compatible
   digest. Time this in staging first. A database or media migration requires
   its own tested recovery procedure.
