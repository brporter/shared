# Shell recovery rehearsal

Use the seven daily and four weekly restore points as the proposed retention
window. The working recovery objectives are 24 hours of data loss for an
ordinary incident, two hours to restore, and zero acknowledged writes lost
during a planned move. Record the off-host storage, its owner, and the
off-host monitor for missing or late backups in the private operations log.

## Produce and verify PostgreSQL backups

Run `backup-postgres.sh` from the service's production Compose directory
with its usual project name, files, and profiles. Pass the database service,
authorized role, database name, `age` recipients file, and a protected
backup directory. The recipients file contains public encryption keys. Keep
decryption identities at the recovery destination.

```sh
bash /path/to/operations/backup-postgres.sh db app_role app_db recipients.txt /protected/backup
```

The script encrypts a custom-format logical dump and the role definitions
directly from the containers. Role definitions can include password hashes.
The script publishes the local backup directory only after both commands
complete. Copy the encrypted directory off-host, download it into protected
storage, and run `sha256sum -c SHA256SUMS` there. A timer or a local directory
listing cannot prove that this step worked.

Run `age --decrypt -i IDENTITY database.dump.age | pg_restore --list` to
verify archive readability. Restore to a fresh test instance with the same
PostgreSQL major version, locale, and extensions using
`pg_restore --exit-on-error`. Set the intended roles and grants explicitly
before restoring application objects. Review role definitions before applying
them and keep emergency credentials out of the applications.

After restoring, run `ANALYZE` and compare migration history, constraints,
rows, sequence values, and sampled content digests. Record recovery time and
bytes transferred. Run product checks with disposable users and write fixtures.
[Age usage](https://github.com/FiloSottile/age#usage) · [PostgreSQL backup and restore](https://www.postgresql.org/docs/17/backup.html)

## Keep data and files at the same point in time

- **Pinvoyager.** Pre-copy the photo volume to a private staging directory.
  Fence writes and drain the API and its conversion worker. Copy the changed
  originals and variants and dump the database within that same freeze.
  Preserve pending conversions and cleanup records. Record a manifest with a
  checksum per canonical file. Resume the original service once the
  consistent copies are secured. On the isolated restore, match original
  hashes to their bytes, check each expected variant and test private denial
  and authorized photo delivery.
- **RAGBRAI.** Record the image digest that carries the map JSON and copy the
  photo bind mount while the photo release is fenced. On restore, verify the
  route, the map's referenced files and their response headers.
- **Phosphor.** Preserve the SSH identity volume with the database and the
  protected runtime configuration. Check the documented host fingerprint
  and reconnect a disposable enrolled client. Preserve Redis separately
  until the dependency observation and retirement review are complete.
- **Todini.** Restore the app database and configure the private Shared OTLP
  network. Check the old dashboard URL returns 404.
- **Shared observability.** Preserve the protected environment, Grafana key,
  recovery password and Entra credential. Use SQLite online backup or a
  stopped copy for Grafana. Restore the [provisioning files](../telemetry/README.md),
  check Microsoft sign-in and test a recent Todini request ID.
- **Shared edge.** Preserve the active Caddy files, volumes, the developer
  tunnel directory policy, network aliases, and the deployed image digests.

Encrypt file backups before sending them off-host. Keep dumps and media
manifests from a freeze together and retain the previous compatible images
for the rollback rehearsal.
