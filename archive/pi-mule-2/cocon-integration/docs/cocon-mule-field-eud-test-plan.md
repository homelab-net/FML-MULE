# Next-leg architecture: EUDs behind the Mules

Execution follow-up: [October 8 results](cocon-mule-field-eud-test-results.md).
Track A ran; Pi 2 extended recovery failed. Other tracks remain NOT RUN.
This planning/review document does not declare deployment acceptance.

Planning date: October 8, 2026, America/Denver. **Plan only; not executed.**
Prior evidence: [text pilot](cocon-mule-text-pilot-results.md).
COCON and FML-MULE remain independent systems, joined only through approved
service interfaces. Preserve the owner's live EUD and all required services.

## Claims and separate verdicts

| Track | What a pass proves | What it does not prove |
| --- | --- | --- |
| A: routed IP | A synthetic field EUD's native TAK TLS traffic must traverse its Pi before reaching bench OTS | A Pi application gateway translated/authorized that message; physical Wi-Fi/HaLow; real WAN |
| B: application gateway | An EUD restricted to the selected Mule field interface exchanges text through that exact gateway and bench TAK | Authenticated original actor unless independently established; physical LoRa |
| C: physical LoRa | Approved text crosses the actual radios/adapter in both directions with EUD IP bypass unavailable | Simultaneous independent endpoints behind both Pis, if only two radios exist; voice/video |
| D: origin and authorization | Original enrolled actor, recipient and scope are verified against the approved Mule authority; spoof/replay/revocation probes are rejected | Automatic roaming, MTS distribution, OTS failover or media capacity |

Report each Pi/direction/control independently as PASS, FAIL or NOT RUN with
evidence. A or C can pass while D fails. The known forwarded-UID impersonation
probe already failed in the prior pilot. **Production bridging stays off.**
Do not close FML trades or interpret a planned signed roster as an implemented
wire protocol. A test fixture registry is not a new production roster.

## Physical and logical topology

Use a private synthetic Fluxer channel, initially the previously validated bot
DM fixture. No live General messages, real accounts, positions or owner UID.
Later native community-channel scope needs a separately isolated guild channel.

```text
COCON synthetic account â†” private Fluxer channel
                              â†• COCON-owned unprivileged connector
                         bench native TAK TLS
                              â†• approved existing Mule service/carrier
                      selected Pi gateway or transit path
                              â†• explicit field-side boundary
                         synthetic EUD ALPHA
```

Repeat independently with Pi 1 and Pi 2. An unauthorized observer CHARLIE gets
its own isolated field boundary and a positive control in every negative-test
window. Logical observers sharing one radio are not independent RF recipients.
Record their sharing and defer RF recipient-isolation qualification if the
available hardware cannot distinguish actual delivery devices.

Track A uses one disposable EUD network namespace on each Pi, linked only to
that Pi through a private veth pair. Bench-destined TLS goes through the Pi's
scoped forwarding path, retaining `tak.field` certificate validation. This is
synthetic local field attachment and current laboratory uplink, not a physical
AP/HaLow or WAN demonstration. No Pi Tailscale installation is required for A.

Track B replaces routed bench reachability with **only** the selected actual
Mule field-service endpoint. Direct bench LAN/overlay routes are denied here.
The gateway's native upstream session supplies the bench leg. A pass requires
observations from that actual component, not a newly written COCON proxy.

Track C uses a radio-only EUD boundary: no routable IP interface/default route,
no Tailscale, no inherited proxy or Internet socket. The EUD semantics run there;
the permitted attachment is a serial device or narrowly scoped radio-only IPC.
If BLE needs a host BlueZ helper, isolate and audit that helper too: it cannot
open bench/web sockets or accept arbitrary network destinations. Ordinary host
Unix sockets, Docker/Tailscale management sockets and ambient credentials are
unavailable to the EUD runner. A host relay with WAN access invalidates the
no-bypass claim even if its nominal EUD process is isolated.

Gate 0 must select a working confinement implementation before setup: a private
network namespace plus a private mount/filesystem view, dedicated unprivileged
UID with no capabilities, sanitized environment and closed inherited descriptors.
Expose only fixture code/state and the exact serial device or radio-only helper
socket. Hide host homes, credential paths, management sockets and system D-Bus.
If a privileged BLE helper is necessary, audit its code and enforce the narrow
operations/allowed device, filesystem and IP-denial boundary separately; do not
give the EUD general BlueZ/system-bus authority. Record allowed serial,
AF_BLUETOOTH or radio-only AF_UNIX descriptors explicitly. Reject arbitrary
destination requests and descriptor passing that could transfer IP sockets.
Probe denied filesystem/IPC/socket paths from the actual EUD and helper PIDs.
Network namespaces alone do not isolate pathname Unix sockets or host files;
Unix IPC can transfer descriptors. See the Linux manuals for
[network namespaces](https://man7.org/linux/man-pages/man7/network_namespaces.7.html)
and [Unix sockets](https://man7.org/linux/man-pages/man7/unix.7.html).

With only the historical RAK/T1000 pair available, run two **sequential** physical
fixtures: radio-attached EUD at Pi 1 â†’ gateway at Pi 2, then swap their roles.
Prove both directions in each fixture. This is not concurrent EUDs behind two
independent Mule gateways. Confirm both radios' attachment modes and each Pi's
actual capabilities before promising the role swap; an unsupported reverse
fixture is NOT RUN. Capture fresh inventory before selecting hardware.

## Gate 0: fresh interface inventory and exact implementation selection

Prior inspection found no running RF-forwarder on either Pi. Historical helpers
and a serial device are starting points, not a current gateway inventory.

Record on each host: source SHA/dirty-file hashes; relevant running unit/container
IDs; gateway executable, version and PID/cgroup; field/upstream listeners and
socket owners; route/interface/IPv6 state; native TLS identity; radio attachment,
firmware, adapter and approved region/channel/payload/pacing configuration.
Check existing COCON grants, bench guard and owner EUD connection without logging
private IDs, messages or credentials. Verify independent SSH management.

Select and record **one concrete existing Mule component** for B/C, including
its native input/output contract and supervised helper dependencies. Inspect the
historical `rf-eud-mixed-session.py`, `forward-rf-eud.py` and current FML codec
before reuse. Older helpers target stale addresses/plaintext listeners; do not
execute their setup/teardown blindly or publish plaintext 8088. Reuse the current
mutual-TLS native TAK interface. Reject helpers that synthesize a message from
the expected test plan instead of decoding the actual received packet.

A temporary supervised harness may drive a source-inspected existing component
and observe its output. It may not replace the gateway's transformation/routing,
fabricate authenticated actor data, bypass native admission or make a new
production daemon. No direct vendor DB/RabbitMQ forwarding path. Read-only scoped
native state may corroborate receipts, never generate them.

If no suitable existing interface is ready, mark B/C NOT RUN with the exact
missing interface and observed evidence. Continue independent A/protocol work.
Do not repair mesh boot, install MTS, change radio firmware/configuration or
implement HA to make a carrier test green. Document FML dependencies separately.

Before issuing credentials, identify the exact per-fixture admission and
established-session cutoff mechanism. Prior overlay enrollment cutoff does not
prove cutoff for a Pi LAN/radio path. Account disable/delete is not proof that a
CA-issued leaf or existing TAK session is invalidated. Record leaf expiry,
supported revocation/admission enforcement and residual reachability separately.
Use exact owned session termination and removal of fixture-only access for safe
cleanup where native cutoff is unavailable. This is cleanup, not a revocation
acceptance pass. Never change global CA trust, listeners or unrelated grants.
Missing actor/session enforcement leaves D NOT RUN or FAIL as observed while
isolated carrier screening may proceed with the residual authority documented.

## Fixture isolation and allowed changes

Before mutation, create a protected per-run manifest containing exact object
IDs, TTLs, ownership, pre-state hashes and rollback operations. Use a new run ID.
Every new artifact is recorded before creation, and its outcome afterward.

| Host | Permitted scoped fixture changes | Preserve |
| --- | --- | --- |
| COCON/bench | Synthetic common account, private bot/channel, ordinary TAK credentials, temporary connector/observers and protected test state | Live identity/General/owner EUD, CA signer custody, application config and required containers |
| Each Pi | New test namespace/veth, exact flow rules/counters, synthetic client/radio observation files, selected supervised fixture process | Physical NIC ownership, default routes, production firewall tables, Mule source and persistent units |
| Native Mule state | Exact disposable enrolled actors/devices and test-scoped admission supported by the existing interface | Real mission/role/credential state, no duplicate authoritative roster |

Check free RAM/disk and reserve an explicit small CPU/memory/process/disk budget
for each fixture before starting it. No realtime scheduling or unbounded capture.
Use a dedicated unprivileged connector/client; root only performs scoped setup
and credential custody. EUD private keys stay in their own boundary, gateway and
connector credentials stay separate, and all secrets remain outside Git/web roots.

Select unused test subnets only after overlap checks on all three hosts and
register them in the private run manifest. Prefer existing forwarding behavior.
If host forwarding must change, first prove the existing global policy continues
to deny non-fixture paths, journal the exact sysctl and restore it conditionally.
Do not enable broad forwarding as an incidental shortcut. Avoid changes to
physical NICs or host default routes. No public port, subnet advertisement,
ordinary-Mule-to-COCON grant or shared enrollment key.

For A, scoped rules allow only the synthetic flow through its Pi to selected
bench TAK ingress and reply traffic. For B, the EUD can reach only its selected
field endpoint; the gateway can initiate only its approved native upstream path.
For C, radio IPC grants only bounded radio send/receive, not arbitrary URLs/TCP.
Handle IPv4 and IPv6 explicitly and record every inherited interface/socket.

Before-state includes container IDs (not counts), relevant unit health, namespace
and socket inventory, routes/rules/sysctls, source hashes and exact protected
owner/unrelated-EUD invariants. Do not take a broad live packet capture or restore
an entire older database over concurrent legitimate activity.

## Harness and evidence implementation

Use distinct roles: coordinator, COCON sender/observer, gateway observer and
field EUD receiver/sender. Coordinate through independent SSH management; those
management channels cannot inject application traffic or deliver payloads to
receiver observation files. Generate fresh unpredictable payload nonce at the
actual sending endpoint after each state change, not from a shared expected
message file read by the gateway/receiver. Compare observations after collection.

Freeze an immutable per-run allowlist of synthetic accounts, actors, channels,
destinations and credentials. Refuse every identifier outside it, including real
community IDs. Fixture labels do not replace the private exact-ID allowlist.

Each endpoint receipt records run/case/correlation ID, direction, synthetic
actor/recipient labels, payload hash, namespace inode, process/cgroup, observed
transport ownership (socket/interface for IP; serial device, Bluetooth peer or
radio-only IPC descriptor for RF), wall and monotonic times, and delivery stage.
Record clock-offset uncertainty before computing cross-host one-way latency;
otherwise report same-host monotonic round-trip latency and receipt order only.
Never subtract monotonic timestamps from different hosts. Store actual
fixture IDs privately. Source contains schema/examples, not tokens or real data.
Every observer counts **all synthetic frames before recipient/UI filtering**;
it ignores unrelated live payloads without saving them. Validate observer liveness
with positive controls before and after every recipient-denial window. During
an intentional gateway/upstream outage, use independent management observer
heartbeats and local readiness instead of demanding a positive control through
the deliberately blocked path; repeat end-to-end controls after recovery.

Instrument native boundary callbacks and selected socket/interface counters.
Encrypted packet captures alone do not identify message contents: correlate
their exact fixture flow with application hashes/IDs and endpoint receipts.
For RF capture physical receive metadata and adapter decode results, excluding
MQTT/Internet-transport packets. Enforce the approved measured radio payload and
airtime budget; count encoded bytes, not characters. No arbitrary community flood.

Proposed implementation artifacts, not yet created:

- `scripts/cocon-mule-field-test.py`: lifecycle coordinator, exact mutation
  journal, immutable allowlist, receipt collector and independent validator.
- `config/templates/cocon-mule-field-test.example.json`: credential-free host,
  selected-interface, resource budget, workload/window and reset declarations;
  no automatic gateway fallback or hard-coded production IDs.
- `docs/evidence/cocon-mule-field-test/<run-id>/`: sanitized per-case receipts,
  prerequisite/verdict matrix, evidence hashes and reset report.
- `.runtime/field-test/<run-id>/`: protected manifest, actual IDs, secrets and
  bounded diagnostics, excluded from Git and included in encrypted recovery.

Lifecycle commands to implement in the COCON harness:

`inventory â†’ dry-run â†’ prepare â†’ controls â†’ exercise â†’ collect â†’ validate â†’ reset`

`reset` is independently resumable after any partial failure. `validate` consumes
receipts and predeclared criteria; it cannot synthesize missing PASS evidence.
Keep the old hard-coded pilot as historical screening source, not the new runner.
Do not claim exactly-once delivery under ambiguous commits: include a durable
return outbox/idempotency reconciliation test and report residual duplicate/loss
risk if the native API cannot guarantee it.

## Ordered cases and decisive controls

Run baseline and fault cases independently per Pi and direction. Generate fault
messages only after the fault is confirmed; retry with fresh connection/message
IDs where relevant. A control failure invalidates dependent successes.

| Case | Action and required observation |
| --- | --- |
| 01 observer readiness | Positive message reaches each intended observer; record raw frame and correct namespace/socket/process ownership |
| 02 no bypass | A: remove only fixture Pi forwarding; fresh bench TLS/exchange fails. B: direct bench LAN/overlay, other gateways, COCON web/admin and alternate IPv4/IPv6 paths fail from EUD; field endpoint succeeds. C: IP attempts fail from EUD and radio helper; audit open descriptors. Record counters and routes |
| 03 both directions | Fresh COCON message reaches field-side EUD; separately generated EUD reply reaches private COCON channel. Require causal gateway ingress/egress and actual endpoint receipt |
| 04 intended/unknown recipient | ALPHA only receives its message; CHARLIE gets its independent positive control but no ALPHA message. Unknown/malformed/unauthorized destinations cause no unintended application delivery; observe raw synthetic frames and decisions. Independent physical RF recipient isolation is NOT RUN with shared two-radio hardware; software filtering cannot substitute for an independent receiving EUD. RF energy/metadata reception is distinct from decoded application delivery |
| 05 gateway necessity | Stop/block only owned gateway fixture leg; fresh exchanges fail both directions while other required services/SSH remain healthy. Restore and fresh exchanges recover. A uses transit cut and is labeled transit, not gateway proof |
| 06 reachback loss | Cut only approved test upstream flow; an independently operating existing local field service/fixture exchange continues. COCON traffic queues/expires within declared bounds; restore without stale flood, loops or duplicates. If field traffic depends on the same disconnected bench backend, local continuity is NOT RUN, not a claimed pass from host ping or an injected local message |
| 07 restart and ambiguity | Restart only connector/fixture, retry duplicate message IDs and simulate successful remote acceptance with lost API response. Verify durable cursor/outbox/reconciliation and measured duplicates/loss |
| 08 bounds and expiry | Test declared pending/history queue and storage bounds, encoded payload limits, rate budget and overflow policy; stalled receiver cannot exhaust host resources. Radio pacing never exceeds approved RF limits |
| 09 provenance attacks | CHARLIE claims ALPHA, contradictory sender/link/remarks fields, forged gateway assertion, changed recipient/channel, expired/mismatched authority and replay. A gateway signing claimed XML alone must not pass D |
| 10 dedup poisoning | Unauthorized input uses an ID later used by legitimate input; rejection must not suppress the legitimate message. Scope dedup keys by approved origin/channel/recipient and validate before reserving IDs |
| 11 revocation | Revoke only synthetic actor/device/scope; fresh and existing fixture sessions lose bridge authority while other synthetic actors retain it. Report offline validity/revocation window without promising instant partitioned removal |
| 12 RF causal proof | Require fresh actual physical receive provenance, matching decoded payload and MQTT excluded in both directions. Stop only the owned radio adapter path, preserve IP/upstream and require fresh delivery to stop/recover; label this adapter necessity. A separate safe fixture RF-only interruption proves RF dependence if available; otherwise that subcase is NOT RUN. Do not alter persistent radio settings or live shared links |
| 13 restore | Backup/restore protected connector mapping/outbox/state into an isolated fixture; validate equivalent authorized recovery and reject stale/foreign state, preserving observed duplicate/loss semantics |
| 14 reset | Stop forwarding; revoke supported fixture authority, close exact owned sessions and remove fixture-only reachability. Test available native/token/session denial and report residual cryptographic leaf validity distinctly. Remove exact artifacts and compare before-state/invariants; verify required services and owner EUD remain healthy |

Freeze thresholds in the run manifest after baseline calibration and before fault
cases. Initial lab defaults: ten fresh messages per direction per Pi for IP,
three per direction per physical RF fixture, a 30-second observation window for
IP and 120 seconds for RF, excluding measured startup time. These are screening
targets, not a capacity promise. Reduce/pause RF runs if the approved radio/region
budget requires it; declare the adjusted count/window before traffic and rerun
controls under that same window. Report every sequence's loss and latency, not
just one favorable sample. Never retroactively change criteria to create PASS.

The immutable manifest must declare actual PASS thresholds, not just workloads:

| Verdict | Initial screening criterion |
| --- | --- |
| Normal IP delivery | All 10/10 fresh messages each direction/Pi arrive within 30 seconds each; zero corrupted or unintended messages |
| Normal RF delivery | All 3/3 fresh messages each direction/available physical fixture arrive within 120 seconds each; zero corrupted or unintended decoded application deliveries |
| Connector reliability | Zero application duplicates and zero unexplained loss across restart/retry/recovery; carrier carriage and a failed reliability subcase receive separate verdicts |
| Denial/fault | Zero prohibited application deliveries throughout the full declared observation window; independent observers remain live. Confirm restoration with the full normal workload |
| Expiry | Zero expired messages after recovery for at least two observation windows; an unexpired control must recover. Record the selected queue TTL and test both sides of its boundary |
| Resource bounds | Never exceed the predeclared memory/process/disk/queue/rate caps, no protected-service health regression; overflow matches the declared drop/reject policy |
| Startup | Readiness completes within 60 seconds for IP or 180 seconds for RF before the delivery timer starts; failure cannot be hidden as unlimited excluded startup time |
| Reset | Attempt exact reset within 10 minutes, report every unresolved artifact/authority and preserve protected-service invariants; timeout never authorizes broad deletion |

Gate 0 sets feasible RF pacing and concrete budgets/TTL from the selected existing
interface before traffic. Change the initial workload/window only through a new
recorded calibration declaration before the run, retaining failed earlier runs.
If a required receipt is missing, mark that subcase NOT RUN/unproven; if an
attempted exchange or functioning negative control violates its criterion, FAIL.

Prerequisites are explicit: A needs isolated field IP and transit counters;
B additionally needs an actual inspected gateway and native callback receipts;
C needs supported physical attachments, decoded RF provenance and radio-only
confinement; D needs implemented authoritative actor binding and scoped cutoff.
Unavailable D never converts a carrier result into authenticated delivery.

## Original actor gate

Transport-authenticated gateway != authenticated EUD. D requires the selected
Mule contract to bind an enrolled original actor to the message, recipient,
scope, freshness and replay identity, validated against its actual authority.
Signing arbitrary forwarded XML does not meet that contract. Synthetic signatures
can screen a candidate but cannot prove the deployed Mule implements it.

Carrier-only return traffic stays in a private synthetic channel, clearly labeled
`UNVERIFIED ORIGIN â€” TEST ONLY`; it grants no person/position/mission privilege.
The harness must refuse real channel/actor/destination IDs. No production flag
can bypass D. Native community scope, verified authority and connector reliability
must pass separately before any General-to-field rollout.

## Reset, deliverables and FML-main disclosure

Reset exact per-run processes/cgroups, namespace/veth names, rules/handles,
files, account/credential IDs and conditional sysctls. No global firewall flush,
broad pkill, NIC moves, reboot, required-container restart or old database restore.
If state changed concurrently, stop that conflicting cleanup step and report the
exact artifact instead of overwriting another owner's changes. After supported
revocation and exact owned session/reachability removal, secrets can be destroyed
when cutoff is verified; otherwise quarantine necessary residual material in
protected encrypted recovery with expiry and explicit remediation ownership.
Do not keep runnable fixture forwarding alive while waiting for certificate
expiry. Native lifecycle audit tombstones, residual CA-valid leaves and active
leftover admission authority are three separate findings.

Hand back the selected interface/source versions, topology actually executed,
temporary-change manifest versus freshly checked public FML main, controls and
per-case/per-Pi receipts, latency/loss/resource samples, restore/reset results and
remaining gates. Publish a credential-free summary plus hashes; retain protected
diagnostics under the encrypted backup boundary. Failure cannot be replaced by
a route diagram or historical receipt.

The proposed changes are temporary COCON test fixtures only. Persistent FML
mesh/DNS/HA/radio/enrollment-distribution work remains outside this test. Record
any additional dependency before using it. Physical AP/native-phone rendering,
actual WAN/shared-uplink, HaLow/media, DNS roaming and backend takeover each need
their own later qualification. No such capability is declared by this plan.

## Review status

Fresh independent red-team review completed and its required corrections were
incorporated; see [review notes](cocon-mule-field-eud-test-review.md). Gate 0 still
must select and verify actual interfaces before execution. No service, network,
radio, credential or live test configuration was changed in developing this plan.
