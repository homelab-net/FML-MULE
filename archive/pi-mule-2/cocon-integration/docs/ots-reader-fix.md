# Bench OTS reader fix — October 8, 2026 Mountain

The bench native TLS reader is patched and running on its existing TCP 8089
listener. The isolated candidate delivered 36/36 synthetic messages through
native mutual TLS, OTS ingestion, broker routing and the receiving EUD. The
real deployed listener repeated 36/36. The unchanged-image framing control
delivered 24/27: B was absent in all three complete-plus-partial repetitions.
The unchanged reader also terminated a synthetic sender on a split UTF-8
character. All 48 repository checks passed after deployment.

This closes the reproduced native framing defect. It does not identify the exact
cause of the historical six missing Pi 2 returns, rewrite that failed evidence,
or qualify the production COCON/Mule bridge. Reliable connector outbox/ACK/retry,
authenticated original-actor binding and mission-roster authorization remain
independent blockers. The production bridge stays OFF.

## Actual deployed change

Only `fml-eud_ssl` was replaced. Six other required Mule containers and all
35 COCON containers retain their prior IDs. Native configuration, PostgreSQL,
RabbitMQ, CA custody, enrollment, DNS, Tailscale grants, radios and physical
network settings were preserved. Both Pis were untouched by this trial.

The source FML checkout remains `d8c91b16c5715b896c4608d0ffb64591125f44ab`.
This custom bench image and PIDFile drop-in are a **local deployment deviation**
requiring a provider/FML handoff; they are not an upstream release or a change
pushed to FML main. Cameron authorized the reader correction after the previous
diagnostic. That scoped instruction supersedes the earlier no-native-patch
checkpoint for this correction only.

| Artifact | SHA-256 / identity |
|---|---|
| Original image ID | `d9cc5c5e2c4e396bb34c18389640187977386ca52ff6786a692099eb9fc72efa` |
| Patched image ID | `f577363687a12d3784cbdf71b3619ad3d5a9300327342367ac49352bce73a76b` |
| Original raw EudHandler.py | `8f6337302c38a11d3435583d68ba091eb14575eab772a63f23513166a346a208` |
| Patched raw EudHandler.py | `86df105c08d91383bccf760ab0d96eaeed8149664dbd586c6505d8e439313902` |
| Original handle method | `8daafc1f4275004bff94248117d3270bbc45e10e58daac47fa0fd0e3fcf805e1` |

The original raw file matched both the live container and an extraction from
the original pinned image. Its method hash matches the previous diagnostic.
The previous whole-file receipt contains a different hash; preserve that receipt
and do not infer an unexplained historical source change or alter old results.
The deployment guard uses the currently verified raw bytes.

The replacement retains incomplete **bytes**, dispatches only complete XML
frames, and therefore handles UTF-8 boundaries correctly. It preserves native
authentication, CoT handling and outbound routing. Complete malformed frames are
discarded without consuming the next frame or logging authentication content.
Frames above 16 MiB close the connection; ordinary CoT is supported, while this
reader is not a file-transfer interface. The lexical closing-tag convention is
retained; arbitrary XML stream dialects are not newly qualified.

The existing unit `container-fml-eud_ssl.service` starts the new container under
the same live name. An owned drop-in changes only its generated container PIDFile:

`/etc/systemd/system/container-fml-eud_ssl.service.d/99-cocon-reader-pid.conf`

Its original container is retained, stopped, as
`fml-eud_ssl-reader-rollback-c16ac913`. The manager's broker `Upholds` relationship
required temporarily masking only this listener during the swap. The owned
runtime mask was removed. Broker and target configuration were not edited.
The service remains enabled through its existing systemd arrangement. No machine
reboot was performed in this leg.

## Evidence and limits

Read [isolated candidate](evidence/ots-reader-fix/isolated.json),
[fresh negative control](evidence/ots-reader-fix/control.json),
[deployed listener](evidence/ots-reader-fix/production.json) and
[rollout/reset](evidence/ots-reader-fix/rollout-reset.json).

Each message has a fresh synthetic ID and independent payload hash, with matched
native ingestion, native routing and recipient readback. Cases cover whole
frames, an independently split frame, a complete frame followed by a partial
frame, and UTF-8 fragmentation. Three repetitions use A/B/C in each mode.
The original control excludes UTF-8 after its separate connection crash, so it
has 27 cases; the candidate and deployed trials each have 36.

The native trial is a loopback protocol/routing test using two ordinary, temporary
TAK accounts. It is not a behind-Pi replay, Fluxer readback, RF, WAN, camera,
voice, 50-user load, roaming or OTS backend-failover test. The prior behind-Pi
tests remain separate evidence. No new public or tailnet listener was added;
isolated listeners used loopback port zero and were destroyed.

The TLS restart closed the owner's old socket. Account/UID bindings and CA/leaf
material were preserved, but the owner stream had not reappeared in the final
server-side audit. Physical iTAK reconnect is **PENDING**; reopen iTAK with
Tailscale connected and confirm Connected. Do not call this uninterrupted service.

Four exact synthetic queues were removed only after verifying zero consumers.
Two contained accumulated broadcast copies from the earlier fixture; no content
was inspected or published. Ordinary queues were untouched. New disposable
credentials lost fresh native admission after their accounts were removed, and
all temporary client private keys were destroyed. The older fixture's leaves
had already expired. The original reset script reports all Mule IDs unchanged
as false because of the authorized reader replacement; the independent rollout
receipt confirms the six other Mule IDs and all COCON IDs match.

Setup/calibration failures are retained in protected bench logs: missing staging
directory, stale whole-file hash guard, fixture directory permissions, missing
OTS_DATA_FOLDER in the isolated container, a certificate-expired control after
the continuation delay, and rejected Podman clones. Podman clone changed host
networking, environment and limits. The final deployment replays the original
protected argv with a pinned image/name substitution and explicitly retained
limits/annotations/HOSTNAME, then compares environment, command, user, mounts and
runtime configuration before stopping the original. These failed setup attempts
are not delivery acceptance cases.

## Rebuild and rollback

All recovery material is private under
`/opt/cocon-server/.runtime/ots-reader-fix/` (root access only). The repository
contains the replacement function, exact-version AST patcher, pinned Containerfile,
guarded deployment/rollback script, native trial and regression tests. The patcher
refuses unknown native bytes and refuses in-place output replacement.

To stage on a compatible restored bench, extract the original EudHandler.py from
the pinned original image into a new private build directory. Run
`scripts/patch-ots-stream-reader.py ORIGINAL BUILD/EudHandler.py`, copy
`config/mule/Containerfile.ots-reader` into that directory as `Containerfile`, and
build with `podman build --pull=never`. A newly built image may have a different
ID because image creation metadata changes: qualify it and deliberately update
the image pin before using the guarded deployment tool. Never replace the live
image by a mutable tag.

For this exact deployed release, run as bench root:

```sh
python3 /opt/cocon-server/scripts/deploy-ots-stream-reader.py rollback
```

Rollback verifies container identities and the owned drop-in, restores the stopped
original to the live name, removes only the owned PIDFile override, unmasks the
owned temporary mask and starts the original unit. It does not roll back databases,
user state, DNS, policy or other services. It also interrupts active native TLS
streams. Actual rollback of the live deployment was not exercised after the
passing trial; the original image/container remains available.

The pinned original and patched OCI image exports are retained under the private
runtime directory for the existing encrypted daily backup. Source, runtime and
protected launch/rollback metadata are included by that backup procedure. Check
the image-archive receipt and the next successful off-device snapshot before
pruning images or declaring full disaster-recovery qualification. No private CA
key is placed in the Git repository or the image exports.

The local archive check verified all 17 original and 18 patched content-addressed
blobs and loaded both exports back into Podman with the expected image IDs.
Fifteen shared blobs were hard-linked within the protected archive directory,
keeping the recovery images at about 783 MB of distinct compressed content.
The targeted encrypted Windows backup also completed: snapshot `327bd2b1` in
`F:/COCON-Backups/restic`, with about 783.5 MB added through deduplication. A real
restore of four representative artifacts matched the originals byte for byte:
the patched reader, protected deployment record, OCI index and image config.
Read [backup/restore receipt](evidence/ots-reader-fix/backup.json). No application
was stopped for this targeted recovery snapshot; it is not a new application-data
snapshot or a full replacement-host/live rollback qualification.

Next: qualify the COCON reliable outbox and acknowledged delivery contract using
fresh behind-Pi fixtures; obtain an authenticated Mule actor/roster interface
before exposing any community chat bridge. Send the narrowly scoped native reader
fix to provider/FML development only through a separately authorized handoff.
