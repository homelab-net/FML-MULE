# FTX bearer acceptance

Program Owner direction, 2026-12-16: first prove all available bearers
function under nominal conditions. Only then characterize interruption,
degradation and missing hardware. This is an experimental verification
plan, not evidence or authorization to transmit. Use synthetic disaster
response traffic, permitted RF configuration and disposable nodes.

## Exercise decision and record

Program Owner direction, 2026-12-16. The two Pi 4 nodes require all
three paths for the winter exercise. HaLow, Alfa and LoRa are separate
acceptance items. Any reduced exercise requires explicit owner approval
and a repeat of the applicable nominal cases. Keep the original cases
open. The regional profile stays unchanged pending owner input. Synthetic
settings belong only in the lab.

- **Through January 6, 2027** engineering records the candidate commit,
  isolated workload, access cutoff, recovery results and open defects.
  Review the development roadmap after software acceptance. Keep the
  revision 4 findings and V-01 through V-18 open pending reconciliation.
- **From January 7** the owner and bench lead plan for O-1, O-15 and
  O-3 through O-5. Run N1–N9 before deliberate degradation, including
  the interruption portion of O-4. Then execute D1–D8, O-6 through
  O-13 and O-16 through O-22. O-2 and O-14 are superseded.
- **Seven days before the exercise** the exercise lead rehearses the
  [cards](EXERCISE-CARDS.md) from provisioning through teardown.
  Repeat affected cases after fixes. Freeze the tested configuration
  four days before the exercise and review it with the owner the day
  before. Apply the separate B-29 tag gate in the [register][register].

Each physical row starts as NOT RUN. Record each attempt privately with
the scenario ID, time, role, revision, environment, expected and observed
behavior, result, sanitized evidence reference and retest owner. Keep
equipment inventory private. Do not accept the affected configuration
with continued unauthorized access, conflicting authorities, missing
required offline service or failed recovery. Record an owner decision
for any exercise with less scope. Epic 5 stays open until demonstrated.

[register]: VERIFICATION-AND-BACKLOG.md
[alfa-card]: ../../evidence/TBR-RF-01/2026-10-10-awus036acm-one-hop-mesh-card.md

## Acceptance layers

| Layer | Execution | Evidence |
| --- | --- | --- |
| Renderer | Hosted Python tests | HaLow and Wi-Fi together, either alone, neither |
| IP mesh | Hosted WAN-independent data-flow CI | BATMAN_IV, two virtual links, real service traffic |
| LoRa protocol | Hosted LoRa probe | Pinned simulated daemon and packet encoding |
| Radio association | Existing mesh-hwsim VM | 802.11s, networkd, AP and mesh membership, simulated |
| Physical | Two provisioned Pi 4 nodes and EUDs | Actual installed radios, native clients and browser |
| Degraded operation | Same physical bench after nominal acceptance | Measured failures, recovery and explicit limitations |

B-13, B-14, B-24, B-26 and B-28 remain open until their existing
verification gates are met. Existing owner tests O-1, O-3, O-4 through
O-10, O-15 through O-22 continue to apply.

## Physical prerequisites

- Two provisioned Pi 4 nodes, one authority and one access node.
- Both Heltec HC01P V2 HaLow HATs, both RAK Meshtastic radios, and
  both Alfa AWUS036ACM adapters; distinct EUD access interfaces.
- Approved regional settings for the actual card, antenna, channel
  and operating power. Do not change unresolved region fields merely
  to make a test run. HaLow O-15 and the B-24 mesh-channel decision
  are prerequisites, not bypasses.
- Record actual commit, image revision, installed driver/firmware
  versions, interface mapping and radio inventory. Use the existing
  setup/join path and stage one synthetic map on both nodes.
- Check the configured driver as well as interface presence. An adapter
  replacement can reuse the same Linux interface name. For B-24 compare
  against the [adapter card][alfa-card] and check mesh point support
  under supported interface modes. A frame-type listing is insufficient.
  Resolve absent or unknown readings before counting N1. On a clean
  install compare the rendered networkd driver with the bound driver
  and the manifest module with sysfs. For O-15 confirm both the proposed
  SPI driver (`morse_spi`) and module (`morse`) on the HAT. After a swap
  verify the old supplicant has stopped. Check that a wrong driver leaves
  the instance inactive even after a start request. Record whether a
  compatible replacement requires intervention. Verify an established
  peer and fresh traffic over that link alone. A successful start request
  can still mean systemd skipped the service.
- Disconnect the Internet uplink and EUD cellular data after
  provisioning. Verify both IPv4 and IPv6 paths; no default route to
  WAN and no alternative uplink. Use local console access if needed.

## Phase 1 — nominal functional acceptance

| Case | Required observation |
| --- | --- |
| N1 All hardware present | Each configured interface detected and healthy |
| N2 HaLow path | Actual 802.11s peer, bat0 membership and bidirectional local IP traffic |
| N3 Alfa path | Actual conventional Wi-Fi mesh peer, bat0 membership and local IP traffic |
| N4 LoRa path | Both physical radios exchange synthetic position and text, independently verified |
| N5 All available paths | No duplicate group messages, loops or conflicting authorities |
| N6 Native TAK | Both EUDs enroll, exchange positions, group and direct messages |
| N7 Local service flow | Map, tile, status, account and browser reads work without WAN |
| N8 Persistence | Native message records persist; location-free records have no fake point |
| N9 Soak | Record local throughput, loss, latency and service health, without claiming a range |

Check N2 and N3 using hard-interface counters and peer evidence,
not merely the existence of a working alternate path. For N4 the
access gateway's standby behavior is intentional while IP is healthy;
verify independent radio exchange without forcing duplicate TAK relay.
Separate application success from link-layer success. Capture the
nominal state before disrupting any interface.

## Phase 2 — controlled degradation

Proceed only once Phase 1 is demonstrated for the available hardware.

| Case | Condition | Required observation |
| --- | --- | --- |
| D1 | HaLow interrupted | Alfa IP path remains; native TAK and maps continue |
| D2 | Alfa interrupted | HaLow IP path remains; native TAK and maps continue |
| D3 | Both IP links interrupted | LoRa fallback carries supported positions and chat; no assumed IP services |
| D4 | LoRa unplugged with IP available | IP operation continues, radio reported unavailable |
| D5 | One optional radio absent at boot | Available links operate; absent hardware is explicit, not falsely healthy |
| D6 | Increasing separation | Record per-bearer measured loss and application behavior, no inferred threshold |
| D7 | Restore each missing link | Observe rejoin, reconnect, no duplicate relay, and status recovery |
| D8 | Authority loss | Existing O-22 takeover and credential-continuity procedure |

A LoRa-only interval does not imply access to remote tiles, files,
web login, or new certificate enrollment. Local pre-staged maps may
remain available. A missing radio must not cause false health or
unsafe automatic authority promotion.

## Evidence and closure

Record PASS, FAIL or NOT RUN for each scenario; preserve actual
observations and timestamps, and record the failing stage. Do not
convert simulated evidence into physical evidence. Do not upload
credentials, private keys, raw exercise locations or participant data.
Use the existing private collector and the evidence policy in
[../../evidence/README.md](../../evidence/README.md).

No physical scenario has been executed by this PR. B-24 is still a
development backlog item; full automatic detection/join is B-28.
The existing renderer supports explicit conventional Wi-Fi mesh
configuration when a region channel is decided. Do not declare the
three-bearer physical baseline complete before those gaps are resolved.
