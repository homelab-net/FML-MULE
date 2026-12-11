# COCON ↔ Mule text pilot — executed and reset

Executed October 7 Mountain / October 8, 2026 UTC, fixture `670be1a3de`.
See [sanitized receipt](evidence/cocon-mule-text-pilot.json).

The protocol round trip works over the existing bench TAK service. Production
activation remains **off**: an actual impersonation probe showed that ordinary
forwarded CoT does not provide authenticated original-sender evidence to this
connector. This is an observed release gate, not a claim that Mule integration
is impossible. No Mule mesh/DNS/recovery/radio implementation was changed.

## Topology actually tested

```text
Synthetic Basic COCON account ↔ private native Fluxer bot DM
                                       ↕ COCON-side temporary connector
                               existing bench OTS TLS :8089
                                       ↕
                         Pi 1 ALPHA      Pi 2 CHARLIE
                         synthetic EUDs on the existing home LAN
```

The bot was outside the live community. Fluxer denies messages between unrelated
users and bots without a relationship or mutual community membership. The pilot
used the native friendly-bot setting and a synthetic-account friendship; it did
not relax community messaging policy. Creating a separate fixture guild was
denied by the configured single-community policy, which was preserved.

The private DM is an isolated test channel, **not** activation of General or a
policy to forward member DMs. Production shall forward only explicitly approved
community channels. Synthetic mapping is test data, not a mission roster.

Both Pis ran unprivileged Python clients under `mule_admin`. Their private keys
were generated and retained locally. Only public CSRs returned to the existing
bench CA custodian; only public certificates/CA returned to the Pis. Three
ordinary native TAK accounts had six-hour `clientAuth` leaves. The bench test
connector ran as a temporary root fixture; a production service must instead
have a dedicated unprivileged identity with no CA signer, Docker socket, native
database or admin credentials. No application/container port was opened.

The fixture connected to current LAN `192.168.8.170` while validating the Mule
root and TLS hostname `tak.field`. This address override remained in private
harness configuration. It did not change EUD packages, system DNS, Tailscale
policy or Mule discovery. This run is LAN/TLS evidence, not a new WAN, BATMAN,
LoRa, HaLow, voice, video, roaming or OTS failover qualification.

The synthetic EUDs ran **on the Pis**, using each Pi's current home-LAN route
directly to bench TAK. They were not EUDs behind a Pi AP, field TAK backend or
RF gateway. Do not use this receipt to claim that an off-WAN EUD can already
reach COCON through either Pi. Follow-up process inspection found no running
Meshtastic/RF-forwarder fixture on either Pi; the supervised historical helpers
remain on disk, and Pi 2's serial radio is present. Presence of that radio or
old successful RF receipts is not a newly executed COCON carrier test.

The next carrier qualification must put the fake EUD on the field side of the
existing Mule gateway, prove it has no direct bench/WAN bypass, and observe
COCON → bench → Mule → EUD plus return traffic. Reuse the approved existing
supervised radio/path fixture and restore it afterward; do not install mesh,
DNS or failover infrastructure as part of the COCON connector task. Keep IP,
actual LoRa, HaLow and native phone results distinct.

## Results

| Test | Observation |
| --- | --- |
| Common synthetic sign-in | Actual Authentik → Home → native Fluxer SSO completed without a second password prompt |
| Bot boundary | Private fixture messages readable; live community channel enumeration returned HTTP 403 |
| Outbound intended recipient | First Fluxer message received once by ALPHA on Pi 1; CHARLIE on Pi 2 received none |
| Return path | ALPHA reply appeared once in the same private Fluxer channel |
| Duplicate reply | Repeated GeoChat message ID produced one Chat message, including after connector restart |
| Unapproved sender | CHARLIE's ordinary claimed UID was rejected by the connector allowlist |
| Unknown destination | Synthetic unknown-recipient message did not appear on either receiving test client |
| Connector interruption | Only connector transport paused; queued message expired after the pilot's 12-second lifetime and was not delivered afterward |
| Native continuity | ALPHA → CHARLIE native TAK chat arrived while connector transport was paused; observed before CHARLIE's later adversarial-client restart |
| Reconnect | Fresh Fluxer message arrived once on ALPHA; expired message did not arrive |
| Queue recovery | Restart retained SQLite cursor/dedup state; SQLite backup restored identical queue/incoming rows |
| Original-sender binding | **Failed:** CHARLIE's authenticated TLS client inserted ALPHA in the GeoChat sender field; connector forwarded the forged synthetic reply |

Socket acceptance is not an end-user receipt. Intended delivery here was proven
by receiving-client observations. Pilot polling was every two seconds, outbound
rate at most one message per second, pending queue bounded to 32, text bounded to
512 characters, and parser buffers bounded. Overflow/rate stress, REST ambiguous
commit recovery and long-term dedup storage bounds were not qualified. The pilot
return path has no production-grade retry/outbox guarantee. Do not promote this
screening script as a finished reliable gateway.

The first receiver implementation filtered on its own destination UID before
counting, making its negative-recipient counts insufficient. That measurement
was corrected and independently repeated on fresh native credentials: each
observer counted every synthetic GeoChat frame regardless of destination. ALPHA
received exactly `raw-isolation`, CHARLIE exactly its independently addressed
`raw-positive-control`, and BRIDGE none. The unknown-destination probe appeared
on none. Fresh fixtures were removed and reset checks repeated. This second run
qualifies native recipient isolation; it did not recreate the deleted Fluxer bot.

Native OTS authenticates the connecting client, but its routed XML forwarded to
another ordinary TAK client does not carry a verified original actor. Reading a
known UID from `chatgrp` is not proof. Source inspection corroborated the live
probe: the EUD handler accepts client presence UID, and the CoT parser routes
the event without adding an authenticated origin envelope to the client stream.
This receipt does not assert that every OTS endpoint or every FML release has
the same behavior.

## Required before real community activation

COCON owns its connector and policy; FML owns transport, discovery, admission and
the signed Mule mission roster. Resolve the return-path actor contract before
forwarding field-origin messages into real COCON channels. Use an approved Mule
interface that conveys authenticated enrolled actor/UID association or verified
signed messages from an authorized gateway. Validate the binding against the
existing signed roster; callsigns, MAC addresses and XML UID alone grant nothing.
Repeat the actual forged-sender test and require rejection. Do not solve this by
granting Mule nodes access to COCON management, sharing an owner token, reading
the native broker/database as the production connector, or patching Mule routing
silently. An outbound-only pilot would be a separately labeled limited mode.

Then qualify a private guild channel, recipient authorization/roster changes,
durable return outbox, replay windows, rate/queue stress, per-channel disable,
restore and ordinary Mule → COCON denials. Repeat through the existing supervised
LoRa path with synthetic recipients; separately qualify HaLow/IP media and native
EUD rendering. This run did not alter or rerun those radio trials.

## Differences from public FML-MULE main

Reference checked with `git ls-remote`: main/HEAD
`987f6459e9926a88a3aeed32d55ceb2ae2770a54`.
The [pinned public Quadlet baseline](https://github.com/homelab-net/FML-MULE/blob/987f6459e9926a88a3aeed32d55ceb2ae2770a54/services/quadlets/README.md)
keeps TAK units disabled and enables only Martin in that increment.

| Area | Already deployed before this test | Changes required by this test |
| --- | --- | --- |
| Source | Bench active prototype `d8c91b1`; Pi prototypes `3262390`; canonical bench planning checkout has existing local changes | None in FML source; COCON pilot source/docs only |
| TAK | Private prototype OTS 1.7.13 candidate deployment; seven bench rootful / six per-Pi rootless Mule containers; native bench SSL listener | Three temporary ordinary TAK identities/credentials; removed |
| Recovery | Private recovery/drop-in policies already installed; public baseline leaves restart handling open | None; no services stopped/replaced |
| Maps/state | Private home/prototype state paths and enabled prototype units differ from public mission-map path/conventions | None |
| DNS/mesh | Current Pis do not resolve `tak.field`; historical runtime overlay absent; existing AP/DNS and home-LAN routes preserved | Private test address override only; no hosts/DNS/mesh edits |
| Pi test clients | None from this run before setup | Temporary directory, key/CSR/public certificate/CA, client and command/state files; all removed |
| COCON | Separately co-located production services outside generic FML main | Synthetic common identity, private bot/DM and temporary connector; identity removed and native credentials revoked |

Detailed pre-existing recovery/mesh history is retained in
[persistence audit](mule-mesh-persistence-audit.md) and the
[three-node inspection](evidence/cocon-mule-three-node-audit.json).
These differences are disclosures, not authorization to repair or promote the
prototype configuration into public FML main. No permanent Pi/bench Mule
configuration divergence was introduced for this test.

## Reset evidence and retained artifacts

All three test processes stopped. Pi route/address and container-ID snapshots
matched after removing lifetime counters from address comparison. Both Pi test
directories were removed. Existing seven Mule and 35 COCON running container IDs
matched the bench before-state. Exact synthetic TAK accounts/EUDs/certificates
and test chatrooms were removed using native models; unrelated EUD account
bindings remained identical (36 non-pilot records at cleanup).

Native Fluxer application deletion and synthetic account deletion returned 204;
subsequent bot/user-token requests were denied. Authentik synthetic account was
removed. No corresponding Nextcloud account was present. Native application
audit/deletion tombstones may remain according to Fluxer's lifecycle; this is
credential revocation/reset, not a claim of byte-identical database restoration.
No real owner account, package, enrollment, grant or EUD UID was changed.

Synthetic keys/tokens/session/browser-state and queue/restore copies were removed
from the bench and Windows. Retained artifacts are the credential-free receipt,
COCON pilot source, preparation/cleanup source and device continuation docs.
Pi reset receipts are under `~/cocon-integration/docs/evidence/`.
The connector has no installed unit/autostart and is not running.
