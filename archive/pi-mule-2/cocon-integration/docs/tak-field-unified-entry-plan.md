# One TAK entry across COCON WAN and MULE field networks

Planning date: October 9, 2026, America/Denver. **Plan only; parked by owner.**

October 9 decision: retain this plan for later; no new integration experiments or
rollout until Cameron resumes. Continue existing COCON operations and the working
bench TAK enrollment. Resume criteria and independent backlog are in
[cocon-independent-backlog.md](cocon-independent-backlog.md).
**Red-team disposition: research plan only; not production-ready.**
See [independent review and accepted findings](tak-field-unified-entry-review.md).
All seven findings are accepted. Requirements below are gates, not claims that
missing FML or client capabilities already exist.

No DNS, route, port, certificate, EUD profile or running service is changed by
this plan. The owner personal iTAK connection remains the verified bench pilot.

## Outcome and separation contract

An enrolled EUD keeps one TAK server entry, `tak.field:8089`, its actual TAK UID
and its attributable personal credential. Remote access uses an optional approved
WAN ingress; local field access uses MULE's local ingress. An eligible host change
must not require a new client package or a server-settings edit.

COCON supplies common accounts, community applications, enrollment integration
and an optional remote gateway. MULE supplies field networking, local discovery,
mission/device admission and service authority. MULE must run without a COCON
server, COCON IdP, COCON DNS or COCON API, and without Internet/Tailscale control
plane access during qualified offline operation. Deployment-time exchange of
approved enrollment/mission state is allowed; an online COCON check for every
field connection is not.

The shared **MULE CA root** is a trust anchor, not one shared client identity.
Each EUD retains its own client certificate/key; each eligible service host has
its own server key and leaf valid for `tak.field`. Do not copy a fleet private
key, export the root signer to COCON applications, or use the `.cocon` web issuer
to mint `tak.field` or EUD certificates. Root trust alone does not grant admission.

MULE field authority remains authoritative. COCON consumes its selected interfaces
and approved signed admission state; it must not create a competing roster,
promote a TAK host independently or hard-code a COCON endpoint into FML-MULE.
COCON applications remain unreachable from Mule infrastructure. Replies on an
authorized TAK session are allowed. No general subnet/mesh/management bridge.

## Baseline and limits

- COCON checkpoint `af3b83f`: owner iTAK 2.12.3.651 Connected, one phone TLS
  stream, active personal account/UID and ready private enrollment. Scheduled
  reconciliation preserves access. Existing credentials/package unchanged.
- Current package still targets bench overlay IP `<n150-tailscale-ip>`. Adopting
  `tak.field` will require a **one-time pilot profile update** after the bounded native-client feasibility experiment and production
  gates pass. Future enrollees receive the stable name from the start.
- Bench native OTS reader correction is deployed locally; its rollback image
  and before-state remain retained. That correction does not establish OTS HA.
- Last inspected bench active FML source is clean at `d8c91b1`; planning tree
  `/home/mule1/FML-MULE` is `2e87b14` with four existing dirty files. Preserve them.
- Prior Pi inventory: two 8-GB Pi 4s, source `3262390`, rootless OTS stacks,
  internal plaintext handler and no published TAK listener or Tailscale install.
  Refresh this inventory before selecting an endpoint; LAN reachability is not
  proof of a persistent mesh, physical AP, HaLow or LoRa path.
- Tailnet restricted DNS sends `.field` to the bench. Local resolver selection
  while Tailscale is enabled is unresolved. Automatic field assignment is false
  in current COCON configuration. Both are implementation gates, not capabilities.
- The production COCON Chat/MULE bridge stays OFF. Forged-origin, durable outbox,
  acknowledgements and radio/media work retain their separate acceptance gates.

Read [field/WAN structure](mule-field-wan-structure.md),
[reconnect evidence](evidence/owner-itak-reconnect-restored.json),
[existing three-node evidence](cocon-mule-three-node-pilot.md) and
[bridge identity contract](cocon-mule-bridge.md).

## Target paths

```text
Remote EUD: tak.field:8089
    -> approved bench WAN ingress
    -> authorized Tailscale/MULE IP path
    -> authoritative field OTS

Local EUD: the same tak.field:8089
    -> local MULE ingress over the field IP bearer
    -> authoritative field OTS

COCON unavailable / field WAN unavailable
    -> local MULE DNS, ingress, admission and TAK continue independently
```

The bench ingress can also select its own OTS when that is the approved service
host. This is explicit routing for an approved service/mission, not a search of
arbitrary Mules. Different independent missions cannot be selected from a hostname
alone. The first gateway experiment has exactly one explicitly authorized baseline
mission and fixed backend. It admits only fixture nodes authorized for that mission;
a reachable server or shared CA does not qualify it. This limits the laboratory
proof; it does not implement automatic host selection or multiple missions.

Opaque TLS passthrough selects its backend before the backend authenticates the
client certificate. In TLS 1.3 the certificate handshake is encrypted
([RFC 8446](https://www.rfc-editor.org/rfc/rfc8446.html#section-1.2)).
A certificate-aware backend selector cannot be assumed without terminating TLS.
Before multiple missions, specify a selector using the freshly verified incoming
tailnet node, observed source binding and authoritative mission assignment. Deny
unknown nodes, expired assignments, address reuse, ambiguous scope and assignment
changes that have not been acknowledged. Never select from client-supplied SNI,
claimed CN/UID, a callsign or an unverified source address alone. The gateway
must not silently fall back to an unrelated but reachable TAK server.

## Implementation stages and gates

### 0. Refresh inventory and protect recovery

Inventory the three devices, current source/units/listeners, service identity,
native dependencies, resolver behavior, available memory/disk, routing and
independent management paths. Record container IDs and existing owner bindings.
Compare against active configuration and FML main before changing anything.
Retain the existing encrypted backup/restore procedure and protected checkpoints.
Validate representative configuration/admission recovery before any live cutover.

Assign unique test accounts/UIDs, disposable storage, addresses and a test-run
identifier. No live community channel or owner credential in synthetic fixtures.
Every test modification has an ownership marker, before-state and exact undo.
Stop if a required role would be displaced or a safe independent management path
is unavailable. Do not fix mesh/radio infrastructure as part of this task.

**Exit:** reproducible baseline, port ledger, protected restore proof and exact
list of temporary deviations from each node's deployed FML source.

### 1. Bound and prove stock-phone path selection

Use a disposable stock iTAK phone with its own actual UID and synthetic admission
first. If unavailable, use a guarded reversible owner-phone experiment only after
checkpointing the working profile/binding and confirming prototype stays disabled.
Never run two profiles concurrently with the same UID. This early experiment is
separate from production migration in Stage 7. Synthetic DNS/TCP clients can screen
candidates but cannot qualify native app caching or reconnect behavior.

Screen path selection against the existing bench service before building a full
independent field stack. Local DNS/path probes are provisional until a native
session succeeds on both local and remote paths. Limit this first experiment to
one working session, one remote-to-local-to-remote transition, then one warm and
one cold disconnected-path trial per candidate. For this initial screening, keep
the bench's local native TAK endpoint deliberately available while blocking field
WAN, phone cellular and coordination access. Record all remaining bench database,
broker and DNS dependencies; do not label this independent field operation. Stop at the first reproducible
failure; save its resolver/route/native receipts, restore before-state and decide
whether a supported mechanism remains to test. Do not expand it into mesh work.
Measure actual DNS answers, selected resolver, destination route and successful native session;
an answer alone is not a connection acceptance test. Test fresh and cached records.

Evaluate these candidates against the existing FML DNS/ingress design:

1. **Context-dependent DNS:** local MULE DNS returns local ingress; remote DNS
   returns the approved WAN ingress. Establish a supported, automatic resolver
   selection mechanism for stock iOS/Android clients while Tailscale remains on.
   The current `.field -> bench` rule does not provide that mechanism.
2. **Stable service address with context-dependent routing:** only if the first
   candidate cannot satisfy stock-client behavior, evaluate the existing MULE
   ingress address over an exact service route. Prove local routing wins when
   attached and remains usable without WAN. Do not invent an anycast/route scheme,
   advertise whole field LANs, collide with existing addresses or bypass grants.

Neither candidate is selected or demonstrated today. Write an exact experiment
manifest (resolver settings, destination addresses, grants, route precedence,
platform versions and undo) for one candidate at a time. Explicitly record iOS
and Android outcomes separately. Unsupported client/helper changes are a product
tradeoff, not a passing implementation of the stock-client requirement.

Select the smallest candidate that passes this stage's path-selection subset; do not combine two
unqualified mechanisms. Multiple DNS servers in a list are not ordered fallback:
[Tailscale resolver documentation](https://tailscale.com/docs/reference/dns-in-tailscale#the-order-of-dns-resolvers)
describes OS-dependent/parallel selection. A resolver cannot reliably infer the
phone's local AP attachment merely from its stable Tailscale source address.

**Exit:** PROVISIONAL stock-client path feasibility on the available bench service:
correct local versus overlay path, native reconnect and fresh/cached DNS with
Tailscale enabled. This does not pass independent-field or bench-off acceptance.
Stage 3 must repeat this experiment on an independent field endpoint with bench
unreachable before Stage 4 proceeds. If neither candidate passes, report the exact missing generic MULE/client capability and
stop single-entry rollout. Do not silently substitute two profiles, manual VPN
switching, hosts files, an app helper or certificate reinstallation.

### 2. Resolve external contracts before production work

Record the actual implemented interface/version, owner and qualification evidence
for each dependency below. A documented ADR or manually copied fixture is not an
implemented interface. Current versions are NOT SELECTED/NOT QUALIFIED here;
reinspect deployed FML before changing these statuses.

| Required capability | Current evidence/status | Responsible boundary | Blocks |
| --- | --- | --- | --- |
| Automatic stock-client local/remote path selection | Current field resolver is bench-pinned; no selected mechanism | COCON experiment consuming MULE DNS/ingress | Single-entry rollout |
| Signed admission schema, issuer, refresh, anti-replay and offline validity | Bridge contract says pending; no qualified interface/version | MULE authority; COCON adapter consumes | Automatic independent field admission |
| Authenticated native actor/UID contract | Prior claimed-UID spoof reached recipient; unqualified | Native TAK/MULE authority; COCON connector consumes | Trusted actor attribution and production bridge |
| Authorized host registry, fencing, state replication/rejoin | ADR requirements exist; deployed continuity unqualified | FML development | Automatic host movement |
| Portable issue/update/revoke and local stream cutoff | Current implementation is bench-only | COCON adapter plus native field enforcement | Production field lifecycle |
| Real-client renewal/install across selected contexts | Bench 8446 is direct-node-bound; iTAK silent renewal unproven | COCON guarded enrollment plus supported client/MULE issuer policy | One-time setup promise |

Split receipts into **fixed-backend gateway proof**, **independent field admission**
and **automatic host continuity**. Each is a distinct deliverable. Fixtures may
proceed while external interfaces are missing; production stages cannot advance
by merely moving an unmet dependency to a later sprint. Report generic FML gaps
for maintainer handoff; do not implement a competing authority inside COCON.

### 3. Establish a genuinely independent field TAK endpoint

First consume an existing suitable MULE service interface. If none is available,
use an isolated, resource-bounded complete TAK fixture on Pi 1 with separate data,
database, broker, parsing and TLS handling. Identify it as a test fixture, not an
implementation of FML field discovery or HA. A moved SSL worker using bench SQL
or RabbitMQ does **not** qualify as independent field TAK.

Provision only synthetic personal admission state. Generate a unique field-server
key/CSR on that node and obtain its approved `tak.field` leaf from the MULE CA
custodian. Keep CA signing keys off the Pi/app containers. Require ordinary native
accounts, exact UID/certificate associations and rejection of an unrelated EUD.

**Exit:** two synthetic EUDs exchange native TAK text and positions through the
field host with access to bench databases/brokers, COCON and Internet blocked.
Record independent state, expiry policy and restart persistence. Then repeat the
selected Stage 1 native-phone path experiment against this field endpoint, including
bench/COCON off, cellular/WAN/control blocked and cold host/phone startup. This is
the full single-entry offline gate before Stage 4, distinct from provisional path
screening. Video is not inferred from TCP 8089 success.

### 4. Prove fixed-backend scoped WAN forwarding to the independent field host

Use TCP/TLS passthrough at the approved bench ingress so the actual field OTS
authenticates the EUD's personal certificate. Keep the phone's TLS hostname
`tak.field` valid at the selected backend. Do not replace user identity with a
shared proxy credential or terminate it in the community web wrapper.

Inventory ownership of 8089 before adding ingress; the current native handler
already owns that port. Prove forwarding on a reserved test listener first.
A production 8089 cutover is prohibited until Stage 5 lifecycle gates pass.
Before proposing it, record the exact owning systemd/Podman units, their restart
and Upholds dependencies, private native backend address/port and exact rollback.
A bench-to-bench assignment must use that private backend, never proxy recursively
into its own public 8089 listener. Test restart ownership, loop denial and restoration
on the reserved fixture. Do not choose an unverified spare port or displace the
working native listener during a laboratory proof.

Grant the enrolled phone only the approved ingress service ports. Grant the
gateway only the specific approved field service destination/ports. Because a
TCP proxy creates a new connection, the field host sees the gateway network
source; per-person authorization there must use the original EUD certificate
and native admission state. Exercise revocation at ingress and field admission.

If the field host lacks Tailscale, reuse an approved MULE WAN gateway path;
Tailscale installation is an explicit test/deployment choice, not a hidden
requirement imposed on every open-source Mule. Mere WAN connectivity is not proof
of an authorized tunnel. Keep admin, broker, database and unrelated destinations
denied. Identify enrollment, packages and media endpoints separately before
permitting them; 8089 does not convey every TAK capability.

**Exit:** remote synthetic EUD and local synthetic EUD exchange native TAK
text/positions through the independent field OTS, with negative access controls
and preserved per-device identity.

### 5. Qualify portable lifecycle and renewal before production cutover

COCON exports/consumes approved enrollment associations through the selected
MULE interface. Map stable person identity, personal certificate identity, actual
TAK UID, approved mission/scope and lifecycle; native database numeric user IDs
are host-local and must not become portable identity keys. Use the existing
signed-roster authority contract; a test fixture map is not a new production MTS.

Provision authorized state to an eligible field host before it is selected.
Record a successful admission readback, validity window, issuer and audit proof.
Keep unknown, revoked or out-of-scope EUDs denied even when their CA is trusted.
COCON signup alone does not authorize every arbitrary field mission/Mule.
For Cameron's group, a deliberately preapproved baseline mission can make this
distribution automatic for eligible members. Other deployments of open-source
MULE retain their own configurable trust and admission policy; they need neither
Cameron's CA nor a COCON account.

Determine offline admission/roster validity with MULE authority. Demonstrate local
operation for that window with COCON unreachable. A disconnected field host cannot
instantly learn a new central revocation; explicitly measure synchronized
revocation and document offline lease/expiry behavior instead of claiming instant
global removal during a partition.

Current lifecycle code is verified bench-specific: provisioning/grants name the
bench, stream cutoff destroys bench 8089 sockets, and renewal checks assigned Mule,
bench address, original observed tailnet node and bench native account/UID. These
receipts cannot qualify field revocation. Disabling only the gateway leaves a
previously provisioned field account and active local socket potentially admitted.

The adapter must obtain authenticated issue/update/revoke acknowledgments from
each eligible host, enforce monotonically ordered versions and expiry, survive
restart and reject stale/replayed state. Test both a fresh local admission and an
already connected local stream after revocation, with gateway access absent.
Record enforcement at account, certificate-serial/key and active-session layers
separately; account disable alone does not prove serial revocation. Prevent offline
state rollback from reviving a revoked credential. A disconnected host follows its
approved signed-state lease; no claim of instant partition-wide revocation.

Qualify renewal separately: current server-side signing handles app requests,
but unattended real iTAK renewal is unproven. Determine where the configured
enrollment service is reached in both contexts; the current 8446 path is bench
specific and validates the original direct requester. Blind 8446 forwarding exposes
the gateway source and fails that binding. Do not fix this by trusting client
X-Forwarded-For or removing observed-node authorization.

Specify streaming and enrollment names/ports/routes independently. The bounded
fixture may use an already valid cached credential and direct bench renewal only,
with a clearly stated expiry; this is not offline renewal or one-time setup.
Before production, select an authenticated renewal path that retains original
requester proof, or an explicitly qualified MULE offline issuer/client policy.
No such path is selected today. Cover deployment validity without creating a
permanent fleet-wide client certificate. Offline issuance/delegated signer design belongs to MULE;
do not claim it from a valid cached certificate or put the root key on each Mule.

**Exit:** reproducible attributable admission, offline operation within the approved
window, revocation enforcement and an honest renewal capability matrix. A missing
selected signed-state interface blocks production admission distribution.

### 6. Qualify actor integrity, then approved host continuity

Before attributing native TAK events to a person, probe authenticated client A
claiming B's UID in PLI and GeoChat, reassignment attempts, concurrent duplicate-UID
sessions and replayed associations. Run direct and passthrough variants with a
positive control after each denial. Record three separate verdicts: TLS/account
admission, native authenticated actor enforcement and recipient output identity.
The prior CHARLIE-as-ALPHA result is a verified failure, not resolved by TLS framing
or database association. Production COCON bridging remains OFF until the native
original-actor/roster contract passes. Do not promote experimental actor attribution.

Start with a fixed explicitly authorized test backend. Then consume MULE's
selected service-authority registry/ingress interface to select fresh eligible
backends. Health probes alone cannot choose an authoritative host. Stale registry,
unknown mission scope and conflicting authority fail closed; no last-known-good
fallback beyond the approved validity/authority policy.

FML owns state classification, synchronization, promotion, fencing and safe return
of a former primary. COCON only follows that decision. Automatic takeover needs
the full relevant state, not only accounts or a shared certificate root.
Maintain separate tests for TAK-host loss, network/AP ingress loss and bench WAN
gateway loss. A surviving backend cannot restore a phone whose only AP disappeared.

Before running continuity cases, select a supported FML state classification and
write numerical limits for recovery (conditional 60 seconds under healthy IP mesh),
maximum state age/RPO, permitted message loss/duplication and offline operating
window. RPO, delivery semantics and offline window are UNSELECTED today and block
a continuity PASS. Measure outage from last successful native receipt to first
successful post-change receipt, not a health-probe transition. Track message IDs,
missing/duplicate receipts and admission-state versions.

Test primary power loss, network partition with both hosts alive, conflicting
or stale authority, and former-primary return. Require negative native admission
and output receipts on the fenced side and a safe rejoin before it can serve.
Do not equate a 60-second recovery target with zero loss, zero interruption or
preserved subscription/history state.

**Exit:** prepared Pi 1/Pi 2 field host change reconnects the same EUD without an
edit/import; recovery time and state loss meet the selected FML target. The
existing conditional 60-second objective is a test target, not a current guarantee.
If FML authority/standby interfaces are absent, disclose the boundary and defer
automatic failover; do not implement a competing COCON election daemon.

### 7. Migrate the real EUD and publish only qualified enrollment

After native path-selection, lifecycle and applicable production gates pass,
checkpoint Cameron's working profile and native binding, then make the one-time change from fixed bench IP to `tak.field` on the
same personal connection. Keep prototype disabled. Do not enable two simultaneous
profiles sharing the UID. Retain an exact rollback to the working bench pilot.

Run the matrix on real iTAK/iPhone, then ATAK/Android and desktop clients when
available. Cover phone/browser/TAK versions explicitly. Next admit 2–4 trusted
users with stable-name packages; widen to approximately 50 only after the same
onboarding/roaming/revocation behavior is reliable. No claims for untested platforms.

## Acceptance matrix and required evidence

| Case | Required result |
| --- | --- |
| Remote phone on external Wi-Fi/cellular | One `tak.field` entry reaches approved field OTS through bench WAN ingress |
| Local Mule AP, WAN present, Tailscale on | Same entry uses intended local field path; prove destination, not just display status |
| Local AP, WAN absent, Tailscale on | Native connection, text and positions remain local without an edit/toggle/import |
| Cold field start with field WAN/phone cellular/bench/COCON/control endpoints blocked | Reboot field host and phone; restart native app with Tailscale enabled; prove local DNS, admission, text and PLI without cached session or escape path |
| Warm field session under the same blocks | Separate continuity receipt; does not substitute for cold start |
| Field lease and certificate boundaries | Test just before/after approved validity expiry; expired state cannot silently admit |
| Pi 1 authoritative host loss, Pi 2 eligible standby | Same EUD reconnects under selected MULE authority; quantify time/state loss |
| Stale/conflicting authority or unauthorized reachable host | No silent selection or expansion of mission scope |
| Wrong/revoked certificate or wrong mission | Native admission denied; positive authorized control passes |
| Existing local and remote live sessions revoked | Separate host-level acknowledgments and bounded cutoff; gateway cutoff alone insufficient; offline lease limit recorded |
| Authenticated A claims B, duplicate UID or reassignment | Separate connection/native-actor/recipient-output verdicts on direct and gateway paths |
| Partitioned primary and former-primary return | Fenced side rejects admission/output; no conflicting service authority; quantified loss/duplicates and safe rejoin |
| Move remote -> field -> remote with DNS cache populated | Automatic correct path, same UID, no duplicate subscriptions/messages |
| Field gateway/AP loss | Separate measured network continuity verdict; no inference from OTS takeover |
| Reboot bench/Pis and restart ingress | Persist approved configuration/state without owning FML mesh startup |
| Certificate renewal / extended offline interval | Real app behavior demonstrated or explicitly NOT RUN; no lifetime promise from server-only checks |

Cold independence includes blocked phone cellular and any alternate WAN, unreachable
bench/COCON and Tailscale coordination endpoints, field host and phone reboot, fresh
native app launch and DNS TTL/cache handling. Keep Tailscale enabled and verify its
actual behavior rather than assuming it starts offline. Record firewall/drop proof
and packet destinations; an existing tunnel/session or hidden cellular path is not
a PASS. Independent field storage, database, broker, admission and issuer validity
must remain available for the approved operating window.

For each case record start/end times, source revisions, approved changes, actual
resolver/route, backend authority freshness, certificate verification, original
native UID association and correlated message/position receipt. Use synthetic
coordinates and private protected logs. Publish credential-free PASS/FAIL/NOT RUN
receipts; keep failed/calibration evidence. A port probe or Connected label does
not prove message delivery, autonomous host takeover or media interoperability.

## Rollback and proposed artifacts

Capture owned DNS/grants/routes/units and profile changes before mutation. Roll
back only this run's changes with conditional policy readback; preserve concurrent
edits, unrelated tags, original CA material and working EUD admission. Terminate
only owned fixtures. Verify before-state invariants and restored personal bench
connection. No wipe, indiscriminate container cleanup or FML branch reset.

Implementation deliverables, created only after the corresponding gate selection:

- `docs/tak-field-unified-entry-results.md` and per-run sanitized evidence.
- A reproducible COCON gateway deployment/rollback definition, reviewed port
  ledger and private backend assignment configuration.
- A synthetic DNS/path/admission test harness, independent field TAK fixture
  definition if needed, and exact cleanup scripts.
- A documented adapter for the selected MULE admission/service-authority
  interface. No invented production roster/election/mesh-management service.
- Updated stable-name enrollment packages, onboarding/runbook, backup/restore,
  platform qualification and administrative revocation procedures.
- Local and device AGENTS/CLAUDE/roadmap pointers, plus a credential-free list of
  required generic FML capabilities/deviations for separate maintainer handoff.

## Work ownership and automation at hand-back

| Item | COCON integration responsibility | MULE authority/development responsibility |
| --- | --- | --- |
| Common account, attributable enrollment association | Maintain and export/consume through approved interface | Accept only authorized mission/device state |
| Optional remote ingress | Deploy scoped gateway and follow approved backend selection | Supply authorized field service reachability/interface |
| Local DNS/network and TAK service | Test and consume; report exact gaps | Own local operation and persistence |
| Host promotion/recovery | Follow authoritative selection and test result | Own state sync, fencing and promotion |
| Offline trust/revocation/renewal | Show capabilities/limits in onboarding/admin tools | Own offline admission/issuer policy and signed state |

The desired steady state is automatic connection/path selection and qualified
host changes for already authorized EUDs. Administrators still deliberately
approve mission scope, eligible hosts and authority/issuer policy. Device software
installation, initial package import and the existing pilot's one-time hostname
migration remain user actions. This plan deploys none of those new capabilities.
