## Guarded renewal state — October 7, 2026

Daily scripts/backup-push.py already archives protected .runtime/config/scripts,
private AppData/registry and native Mule SQL while holding the enrollment lock.
This includes new per-EUD password hashes/credentials, renewal certificate history
and the private renewal server-leaf generations. The original Mule CA signer
remains outside COCON backup custody. Recreate the owned units from templates.
For a non-disruptive configuration/enrollment checkpoint paired with full app
snapshots, run scripts/checkpoint-mule-renewal.py. It verifies actual byte-identical
restores of protected authority/leaf and source/unit files. Preserve current
revocations when restoring; never enable an old authority from snapshot alone.
The actual checkpoint result is in evidence/mule-renewal-backup.json when present.

# Backup and restore

`scripts/backup.sh` uses Nextcloud maintenance mode, stops writers, dumps both
PostgreSQL databases, cleanly stops databases, and snapshots ALL COCON volumes.
Kuma SQLite state is copied only while its service is stopped;
WAL/signing/TLS/configuration material stays in the same snapshots.

It includes configuration, protected secrets and enrollment mappings, app data,
Nextcloud data/database/custom apps, Matrix database/media/signing key, private Caddy
state/config volumes and protected Tailscale policy/roster snapshots, and custom image archives. Redis cache/locks are ephemeral.
Selected `TLS_MODE=mule` preserves the dedicated web issuer and leaf generations,
the pinned public root and serving configuration. Caddy holds no signing key.
The original Mule root signer stays in its separate custodian backup procedure;
do not copy it into COCON. `export-ca.sh` publishes only the verified public Mule
root for optional client trust. The independent Caddy PKI path is fixture-only.
Operator automation explicitly trusts the public root independently of friend setup.
Checksums are inside an age-encrypted archive; the backup recipient is public and
the private identity must remain off the production server.

Schedule the backup during a short announced outage. It temporarily stops the
COCON application writers; it never stops the shared Tailscale daemon or Mule stack. It resumes services on error and
reports if maintenance mode needs manual correction. Failed plaintext working
directories are deliberately retained mode 0700 for recovery; resolve failures and
securely handle them. Use an encrypted backup filesystem, enough free space for a
full staging copy, and a separate/off-device copy. A backup on the server disk alone
does not protect against disk failure.

Suggested retention: daily/weekly/monthly copies sized to actual storage. Do not
automatically delete old snapshots until off-device replication and a restore test
are verified. Secrets backups require the same care as live credentials.

## Restore representative database

On an isolated recovery host, decrypt the archive using an offline age identity,
extract into a protected empty directory, and run `sha256sum -c SHA256SUMS`.
Run `scripts/restore-test.sh <nextcloud.dump> nextcloud` or the Matrix equivalent.
It creates a throwaway PostgreSQL instance with no ports and `--network none`;
temporary trust authentication is restricted to that isolated test container.

Then verify matching files/calendar state or Matrix history/media against the volume
snapshots. A logical dump importing successfully proves DB recovery only, not a
working full application or 50-user service. Record the result in `restore-test.md`.

## Full restore

1. Keep the old production service down/isolated. Verify source checksum and backup age.
2. Restore non-secret repository/configuration into the approved new host; restore
   `secrets/` and `.runtime/` mode 0700, preserving service-readable individual mounts.
3. Load custom image archives with `docker load`; pull the pinned upstream images.
4. Create `cocon_*` volumes and extract each matching `.tar` while services are down.
   Preserve numeric ownership. Restore raw DB volumes only with the same pinned
   PostgreSQL major/version layout, or use a fresh DB and the logical dumps.
5. Restore Matrix signing key/database/media together and Caddy TLS state. Never
   mix keys and unrelated database snapshots. Reconcile protected policy/roster
   snapshots with current live Tailscale state; do not overwrite live Mule policy.
6. Restore the replacement host's own Tailscale state from a separately protected host
   backup or deliberately re-enroll/reconcile node address and DNS. It is not in a
   Docker volume; this script currently captures `/var/lib/tailscale` as protected
   host material when present. Never run a restored clone with that same identity
   alongside the live node. Deliberate replacement enrollment/reconciliation may
   be preferable. Copying/reusing one node identity simultaneously is unsafe.
7. Update approved host IP/listener/firewall values, verify keys/TLS and ownership,
   recover the existing overlay, then start only COCON apps; disable Nextcloud maintenance mode.
8. Verify A/B files/calendar, chat/history/media, revocation, DNS, VPN disconnect and
   monitoring. Preserve the previous host/backup until the recovery is accepted.

## Actual Home and selected daily storage

Home-only recovery uses `backup-home.py --recipient-file
/opt/cocon-server/secrets/backup-recipient.txt`; never invoke the full-app age
script against missing databases. Its actual encrypted checkpoint is copied,
hash-verified and restored from Windows F:. See `windows-backups.md` and
`restore-test.md`.

The selected daily path is `backup-push.py`, compressed encrypted Restic v2
storage on F: through a backup-only Tailscale receiver. It copies a consistent
Home-only snapshot while clearance is no. Its full-app path is prepared but
requires validation against real apps before clearance: stop writers, dump DBs,
stop DBs, tar volumes/configuration, resume with explicit `up --no-deps`, then
transfer encrypted chunks. It checks destination before stopping services and
staging headroom before copying. The original Mule signer and original host
Tailscale identity are excluded; retain their separate Mule recovery procedure.
Cameron explicitly authorized the root-only producer password; it is installed
mode 0600 root:root. Daily timer, real systemd service transfer, actual snapshot
restore and full repository read-data check passed. See `windows-backups.md` for
cache custody, receiver restart and the measured backup-only TCP sizing fix.

## Current daily production path

The installed timer invokes scripts/backup-push.py at 03:00 Denver, up to ten
minutes jitter. DEPLOYMENT_CLEARED=yes now requires exactly all nine active COCON
services; partial inventory is rejected. The actual first full-app snapshot is
fc216a2476a48db6bacb8e59730915c10cde4c1f96c43bd53c854a07fb1bcba5.
It processed 1,413,092,890 bytes and added 1,131,879,730 encrypted/deduplicated bytes
to F:/COCON-Backups/restic. Original Mule signer and Tailscale host identity are
excluded. Separate source signing/host recovery custody remains necessary.

Snapshot content includes protected source/runtime/secrets, Caddy state/config and
web material, separate PostgreSQL logical nextcloud.sql/matrix.sql dumps, stopped
raw DB volumes, Nextcloud html/user data, Matrix signing/media data and Kuma data.
Writers/DBs are quiesced; proxy restarts before app endpoints, maintenance clears
before health wait. Backups briefly interrupt only COCON; Mule roles are checked
before/after. Failure retains old snapshots and protected diagnostic/staging data.

For real representative restore on Windows WSL, use:
python3 scripts/restore-app-test.py --snapshot <exact-full-app-snapshot-id>
It verifies Restic restore, imports actual Nextcloud SQL into a fresh pinned PG
container, restores html/data/config, and starts pinned Nextcloud plus Redis in a
private rootless network with no published ports. It checks actual shared file
checksum across three accounts, personal-file denial and shared calendar event.
Its enabling of synthetic accounts affects only the restored copy. Plaintext,
containers and network are deleted afterward; record actual result in restore-test.
This does not qualify complete Matrix recovery or host/Tailscale/Mule disaster recovery.

Actual full-app Nextcloud recovery from the Windows snapshot passed on October 4
(32.74 seconds); see restore-test.md and evidence/windows-app-restore.json.
The installer-created PostgreSQL application role must exist before dump import.
New full backups include both databases' globals/roles alongside their SQL dumps;
these contain password hashes and remain encrypted/protected, never Git evidence.
The legacy snapshot helper obtains its application role only from protected
restored config. Matrix data/signing material are backed up, but a full Matrix
service restore has not yet been executed.

## Common-account recovery, October 4

Identity is active. Full daily backups now also contain identity.sql,
identity-roles.sql, identity-db/data volumes, secret key, native app client
configuration and signing credentials. These are protected/encrypted, never Git
evidence. Actual logical identity restore and seven-name proxy/bootstrap restore
passed against snapshot 111eaca3db351396cbe10a4d676dd572d1c69c9901706f143b9d9f52841f6cc7.
Read common-account-runbook.md, evidence/identity-restore.json and the latest
agent-handoff.md. Preserve UUIDs/client secrets/signing keys and explicit owner
mapping; do not rerun fresh model provisioning over restored accounts. Before
restored identity services start, ensure the owned firewall set/persistence
includes 172.30.18/19/20 using ensure-identity-boundary.py. Complete replacement-host
browser/Matrix recovery and reboot remain pending, despite this representative
restore. Windows must remain awake and signed in for the daily receiver.

Final follow-up, October 4 23:33 UTC: full snapshot c247c2aba9700c2c95eab228f3a07acac71ae70204115273c7f07d77dfc39243 includes the persistent identity subnet boundary and final implementation source. Actual identity ORM/key and proxy/Home/seven-name/bootstrap restoration both passed from this final checkpoint. See evidence/n150-identity-final-backup.json, identity-restore.json, windows-push-restore.json. Complete Matrix/host/mobile/external acceptance remains pending.

## Native Mule enrollment recovery, October 7

The encrypted daily full backup now includes `mule-ots.sql`, private enrollment
AppData/installed extension, root custodian records/client packages and worker
registry. Small `enrollment-recovery/` files allow representative restore without
streaming the entire Files archive. The worker lock prevents issuance/revocation
from racing this snapshot; native Mule services remain running during their
logical PostgreSQL dump. Keep these files protected and out of Git.

Snapshot `d695576a43e8f6d47e1dc73c07c4679ea08759fafb68b1ed640b3134913981ee`
passed `scripts/restore-mule-enrollment-test.py`: actual native SQL imported into
a disposable network-none database, one representative certificate row restored,
private package matched exactly and revoked AppData state survived. The test
container/anonymous volumes were removed. Read the enrollment evidence/runbook.

The original Mule CA signer remains in its existing custodian location and is
not exported into COCON backups. Its separate recovery procedure remains required
for full disaster recovery. A restored registry is not permission to reactivate
revoked devices: reconcile current identity, grants and native credential state.
## Native OTS reader recovery — October 8 Mountain

Read [reader rollout](ots-reader-fix.md) and its image-archive receipt. Protected
`.runtime/ots-reader-fix/images/` retains the original/patched OCI exports;
all blobs and image IDs passed a local load check. Shared blobs are hard-linked.
The existing encrypted daily configuration backup includes this runtime directory,
the protected native launch/unit/rollback metadata and the committed patch tools.
Verify an off-device snapshot before image pruning. Local image verification is
not a full replacement-host or live rollback acceptance test. The original Mule
signer remains outside these image exports and under its existing custodian.

Targeted recovery snapshot `327bd2b1` succeeded on the Windows repository without
stopping applications. Four restored representative artifacts matched byte for
byte. Read [receipt](evidence/ots-reader-fix/backup.json). This snapshot covers the
native reader image/configuration recovery material, not a replacement for the
scheduled full application-data backup.
