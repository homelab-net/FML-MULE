# COCON and Mule three-node integration pilot

## Next leg: behind-Pi EUD architecture

The [reviewed field EUD plan](cocon-mule-field-eud-test-plan.md) supersedes
implementation detail for the next isolated run, while retaining all historical
evidence below. See [review disposition](cocon-mule-field-eud-test-review.md).
It is plan-only: actual carrier interfaces and safe confinement/cutoff must pass
Gate 0 before setup. Production bridge remains OFF. No new field results are
declared by this documentation update.

## Executed text screening — October 7 Mountain / October 8 UTC

Read [executed results](cocon-mule-text-pilot-results.md) and its receipt first.
The private Fluxer/TAK round trip, duplicate/restart/expiry and raw-frame recipient
checks passed on synthetic clients. An actual forged-sender probe was forwarded:
XML UID is not authenticated origin evidence. Production bridge remains off.
All fixtures were reset; no permanent Mule network/service/source changes were
needed. The milestones below remain the wider qualification plan.

## Corrected purpose and status

Owner authorized SSH inspection and proposed integration testing on the existing
bench, pi-mule-1 and pi-mule-2, with synthetic COCON users and EUDs. This document
contains the broader implementation plan; the separate results document records
only the newly executed synthetic text screening.
COCON and Mule remain distinct services with independent administration, state
and recovery. The existing owner EUD and live community traffic remain preserved.

The owner correctly identified existing three-node Mule testing. The initial
COCON draft checked listeners/source without tracing the active prototype's
October 1–2 evidence. This revision supersedes that draft: reuse the existing
TAK, radio and routed-transit paths before introducing infrastructure. No network,
service, grant, certificate or radio setting changed in this audit. No new
Fluxer-to-TAK connector was deployed.

The owner's desired endpoint experience is one enrollment and one stable TAK
entry across WAN and field LAN. Two preconfigured profiles are an initial
alternative discussed in chat, not an accepted waiver of that single-entry goal.
Prove real native-client roaming separately from protocol-client tests.

## Existing three-node evidence

These records are in the bench's active source at
`/home/mule1/mule-prototype/source/docs/evidence/`, actual Git HEAD `d8c91b1`.
Both Pi source trees are clean at `3262390`. Do not identify the bench revision
from its stale `source-3262390` directory label.

| Record | Observed result | Limits |
| --- | --- | --- |
| `TBR-LINUX-01/2026-10-01-infrastructure-wifi-prototype.md` | Three-node BATMAN overlay over infrastructure Wi-Fi; Pi CoT reached bench | Actual overlay trial, not selected 802.11s formation or reboot persistence |
| `TBR-HA-01/2026-10-01-routed-marker-streaming-host.md` | Forced Pi 2 -> Pi 1 -> bench transit; owner opened the specific forwarded marker in iTAK; transit-drop negative control passed | Pair-specific temporary routes/filter; management independent |
| Same routed-marker record | Pi 1 temporarily hosted SSL worker behind unchanged bench ingress; phone reconnected | Bench SQL/broker and desktop tunnels remained dependencies; moved-worker marker rendering pending; not full OTS takeover |
| `TBR-NET-02/2026-10-02-three-node-lab-boundaries.md` | Actual Pi 1 BLE LoRa -> Pi 2 serial -> Wi-Fi -> bench -> iTAK; phone reply returned over LoRa to a continuously connected synthetic EUD | Desktop-assisted orchestration, temporary route and controlled codec/roster fixtures; one RF hop |
| Same lab-boundaries record | Reverse outward LoRa/TAK delivery and Pi 1 AP/Pi 2 station native chat to bench | Reverse RF return not completed; infrastructure AP trial distinct from BATMAN trial |
| `TBR-HA-01/2026-10-02-supervised-recovery-three-nodes.md` | Native worker/broker recovery on all three; Pi 1 TAK target recovered after reboot | Private recovery policy, not unattended radio startup or field backend takeover |
| `TBR-LINUX-01/2026-10-01-power-ble-followup-node-a.md` | Reboots lost temporary BATMAN overlay; bench DNS/sleep repairs followed | Explains historical success versus today's interface inventory |

Retain these records' original evidence classification and open trades. Successful
laboratory carriage does not qualify an autonomous production gateway or OTS HA.

## Read-only preflight findings

| Host | Observed installation | Intended pilot role |
| --- | --- | --- |
| Bench Mule | Existing seven Podman Mule services and 35 Docker COCON/Chat containers; native OTS TLS 8089 and guarded enrollment 8446 | Existing reachback OTS plus a separate COCON-side bridge |
| pi-mule-1 | Raspberry Pi 4, 8 GB RAM, Debian 13, six rootless Podman services including OTS 1.7.13; LAN 192.168.8.230; source 3262390 clean | First field service/gateway test node |
| pi-mule-2 | Raspberry Pi 4, 8 GB RAM, Debian 13, same six-service OTS 1.7.13 stack; Ethernet 192.168.8.139 and Wi-Fi 192.168.8.140; source 3262390 clean | Synthetic field EUD host, then second field-service test node |

Both Pis have about 45 GB free root storage and about 6.8 GB available RAM at
inspection. These are snapshots, not voice capacity or idle-load results.
Podman container memory readings reported missing cgroup statistics and zero
bytes; those are unavailable readings, not zero consumption.

Both Pi TAK stacks are on isolated rootless bridge networks, with no published
TAK ports. The EUD handler listens internally on plaintext TCP 8088. Host DNS and
local prototype-status/map listeners already exist. Tailscale is not installed
on either Pi. No existing service was stopped or reconfigured by this inspection.
Existing radio artifacts were not executed or ingested into this repository.

Both Pis currently reach bench LAN TCP 8089. Pi 1 also validated the bench server
certificate against the retained public Mule CA with hostname `tak.field`, using
TLS 1.3 without sending an EUD credential. This proves transport/server trust,
not authenticated admission or chat delivery.

Neither Pi currently has `fmlbat0`/`bat0` or the temporary route-hop state.
Ordinary routes use the home LAN. Both system `tak.field` lookups failed; direct
local DNS returned NXDOMAIN and bench LAN DNS probes timed out. Bench DNS binds
AP/Tailscale interfaces. The prototype Ethernet-readiness unit explicitly is not
a mesh gate. These observations do not erase the previous successful mesh trials.

Private retained helpers include `route-hop.py`, `send-wifi-cot.py`,
`rf-eud-mixed-session.py`, `forward-rf-eud.py` and Pi 1's `stream-switch-node.py`.
`send-to-bench.py` still targets old LAN `192.168.8.158`; the overlay sender uses
`10.237.75.1`. Reconcile addresses and today's native SSL deployment before any
rerun. Do not blindly execute historical signing/setup/teardown helpers. Raw RF
logs, real EUD identities and credentials remain private. See the
[sanitized audit receipt](evidence/cocon-mule-three-node-audit.json).

## Ownership clarification: COCON integrates; FML develops infrastructure

The owner explicitly directed that Mule infrastructure development is outside
this COCON task. The persistence audit is an upstream finding, not an instruction
to repair or take ownership of mesh startup, radio management, DNS or OTS HA.
Mesh persistence is not a prerequisite for the COCON-side laboratory connector.
Do not edit FML code or make permanent network/service changes for this pilot.

## Milestone 1: revalidate existing interfaces with reversible test fixtures

Use the current available bench TAK path and temporary synthetic clients on the
Pis. Test-only endpoint overrides may connect to the current bench LAN address
while retaining normal TLS trust and `tak.field` hostname validation. Keep those
overrides in the harness, not the production connector or EUD package. Mule's
finished infrastructure supplies routing/discovery; COCON consumes that interface.

1. Read each device's operating rules, source and active Quadlets. Inventory native
   trust, admission and upstream routing support without exposing credentials.
   Checkpoint existing Pi configuration and persistent state; verify a scoped
   restore. Retain a management path independent of the test network.
2. Reuse existing synthetic TAK clients and upstream recipient routing. Test
   both directions through the current authenticated bench listener with unique
   fake UIDs/correlation IDs and ordinary scoped test credentials. Do not expose
   plaintext 8088, databases, brokers or raw enrollment/admin APIs.
3. Record resolver/prototype target discrepancies as FML findings. Preserve
   `tak.field` and the working owner profile; do not repair global tailnet DNS or
   open LAN DNS for this pilot. Reuse the available route with a test override.
4. Use the documented reversible transit trial only when a carrier/transit test
   needs it, after reconciling commands with current state. Capture before-state,
   use independent management and require the existing negative control. Restore
   only this test's exact routes/filter/sysctls and verify the before-state.
5. Separate current home-LAN delivery, forced routed transit, real EUD rendering
   and actual RF evidence. Prior private fixtures are not a production roster.

Tailscale installation on the Pis is not a prerequisite for this local pilot.
Do not select a new gateway, sidecar or shared backend merely because temporary
overlay state is absent. Register genuinely needed endpoints in the joint port
plan before activation. Reuse existing working capabilities before adding them.

Every temporary client, account, certificate, grant, listener, container, route or
test channel needs a scoped cleanup record. Disable/revoke/remove only identities
and artifacts created by this test. Confirm container IDs, network/profile state
and the owner EUD remain unchanged afterward; never run broad historical teardown.

## Milestone 2: COCON text bridge

1. Create disposable ordinary COCON identities, a dedicated test text channel and
   a least-privilege native Fluxer bot. Verify the REST/Gateway contract against
   the deployed pinned source before implementing it. Do not use owner sessions
   or direct vendor database/queue writes as the bridge identity.
2. Run the connector inside the COCON boundary. It accesses its allowlisted
   Fluxer channel and initiates an approved Mule TAK session. Ordinary Mule nodes
   receive no COCON web, files, identity, Chat or media grants.
3. Translate only new allowlisted text into supported GeoChat fields. Map replies
   using authenticated enrolled-device associations; fake fixture mappings are
   test data, not a parallel production mission roster. Preserve sender labels
   while clearly identifying the bridge as the authenticated forwarding actor.
4. Implement bounded durable queues, expiry, rate limits, stable deduplication,
   origin/hop guards and reconnect handling. Reject unmapped/spoofed recipients.
   Exclude DMs, other channels, historical replay, edits/deletes, attachments and
   voice from initial forwarding. Delivery statuses distinguish queued, accepted
   by TAK and confirmed by a receiving test client; never invent read receipts.
5. Add health checks, audit summaries, protected secrets, encrypted backups,
   representative restore and an immediate bridge-disable/rollback operation.

The retained solution belongs to COCON: a separately managed connector consuming
Mule's approved TAK ingress, trust/admission and native recipient routing. Resolve
the configured service endpoint anew on reconnect, apply bounded retries and
queue expiry, and keep stable mappings/correlation across transport interruption.
Do not depend on desktop tunnels, temporary test prefixes or managing Mule units.
When FML supplies persistent mesh/discovery/recovery, the connector uses that same
interface. Validate backend movement against the service contract when available;
do not invent automatic host selection or authorize an unassigned WAN ingress.

## Milestone 3: one shared uplink and WAN-loss test

Reuse the existing routed-transit controls to assess one shared uplink. If new
namespaces are necessary, isolate synthetic clients rather than remove host
default routes. Prohibit their direct bench/router and alternate-interface bypass;
prove denial with counters and connection attempts. Choose any new Tailscale
reachback endpoint only after the existing local path passes. This is a lab
uplink simulation, not measured Starlink or HaLow behavior.

Disconnect only test reachback. Local Pi TAK messages and positions shall continue;
COCON bridge traffic becomes queued/expired according to policy. Reconnect and
verify no loop, stale flood or duplicate delivery. Test gateway failure separately
from loss of the field OTS backend. Preserve host SSH throughout.

## Milestone 4: enrollment, roaming and state continuity

Exercise a disposable COCON-enrolled EUD's identity on the approved bench and
field service paths without touching the owner's UID. COCON is the entry point;
Mule's authorized enrollment function and selected signed-state distribution own
field authorization (FML-ADR-047/087, CCR-06). Tailnet membership alone is not
offline TAK admission. Never copy EUD private keys or the fleet CA signer to Pis.
Offline admission, validity/time bounds and revocation freshness need explicit tests.

Preserve tak.field and qualify resolver/routing behavior on actual ATAK/iTAK with
Tailscale enabled, WAN available and WAN absent. The existing tailnet field DNS
route points to the bench; two DNS servers or synthetic clients do not prove
automatic local-first selection. TBR-NET-06 remains open.

Retain the prior manual streaming-worker movement as useful evidence. It kept
bench ingress, SQL/broker and desktop dependency tunnels; it was not autonomous
OTS host takeover. Two existing Pi OTS installations are not a demonstrated
replicated failover pair. Classify
mission-critical state, choose synchronization and safe authority/fencing through
TBR-TAK-01/TBR-HA-01, and qualify a disposable primary/standby before a power-loss
demonstration. DNS/proxy switching alone is not state continuity. The selected
FML registry/ingress and automatic-recovery architecture remain the baseline.

## Milestone 5: controlled general-channel rollout and radio extension

After bidirectional text, isolation, outage/reconnect, restore and native-client
tests pass, map COCON General to an approved field group and onboard a small pilot.
Enable only future traffic and provide visible bridge state plus Owner/COMMO
disable controls. COCON account lifecycle and Mule mission privileges remain distinct.

Repeat the existing successful one-hop LoRa/TAK path with fake recipients and the
new connector after the IP leg passes. Reuse working BLE/serial adapters and
upstream GeoChat/Marti routing. Test reconnect, return delivery and unknown
recipients. Inspect the source-supported host MQTT client proxy before selecting
persistent integration; private harnesses are not unattended boot services.
Use approved short text/location filters and measured radio budgets;
do not flood the radio with the entire General channel. Use actual radio hardware
for RF claims. Voice/video require separately selected clients/adapters and an IP
bearer; neither is delivered by this GeoChat bridge.

## Evidence, ownership and handoff

Record exact revisions, non-secret configuration, tested paths, negative tests,
latency/loss/queue behavior, host resource usage and rollback/restore results.
Keep real messages, identities, credentials, radio captures and signing material
out of Git. Source revisions and existing Pi roles shall remain identifiable.

COCON owns its connector, bot and onboarding integration. FML owns generic TAK
ingress, field state/admission, radio translation and service continuity. Proposed
upstream changes serve ADR-031/047/048/049/070/082/086/087 and their open trades;
they are not implemented by editing placeholder services or closing trades in prose.
Preserve the dirty canonical FML planning tree and record integration work first
in this private deployment repository and device continuation pointers.

See [bridge boundaries](cocon-mule-bridge.md),
[field/WAN architecture](mule-field-wan-structure.md), and
[joint port register](ports-and-integration.md).
