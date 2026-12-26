# FTX development handoff

Date: 2026-12-16. Working direction: implementation plan revision 4
(Agile, upstream-first, preserve capability and offline operation). This
record is a continuation aid, not a release or a production decision.

## Where to pick up (2026-12-21)

Read `AGENTS.md`, then this section, then the
[register and backlog](VERIFICATION-AND-BACKLOG.md). Everything below this
section is older and chronological.

**Landed on `ftx-2027-iec` on 2026-12-21.** `CHANGELOG.md` has a section for
each; all of it is `SIMULATED` or covered by unit tests only.

- Maps are copied between nodes only over the Wi-Fi mesh or a cable
  (`FML-ADR-092`).
- The Android connection file carries the node's map sources (B-7). Whether
  ATAK imports them waits on O-4.
- The web port stays closed until bootstrap finishes, shown by a cold boot
  under systemd (B-6).
- A radio on other firmware is set up with a warning, not refused (B-5;
  Program Owner, 2026-12-21).
- A mesh supplicant stops with its radio and starts when the radio returns.
  This is the part of PR #296 worth keeping. Its driver check was not taken:
  `templates/mesh-radio.link` already names radios by driver. The routing
  failure it recorded after a HaLow stop was fixed earlier by `bat0anchor`.
- Two code hunts over the setup page, renderer, failover, phone files, LoRa
  gateway, node tools, map tools and `install.sh`. The confirmed faults,
  security ones included, are fixed, each with a test that failed first. What
  was left needs a decision and is B-37 to B-43.

**Next, in order.**

1. B-1: the owner tests on real hardware. O-1, then O-15, then O-3 to O-5.
   Nothing here replaces them. O-4 runs on emulators with real ATAK
   (Program Owner, 2026-12-26).
2. B-37: a failed start check leaves no TAK host and nothing takes over.
3. B-39, small. B-43 is done.
4. B-3 and B-10, a session each.
5. B-38, B-40 and B-41 need the Program Owner's choice first.
6. B-45, places on the map (`TBR-DATA-01`), is built and `SIMULATED`. It needs
   two phones (O-24). It is a stretch goal; nothing waits for it.

**Running the checks.** `tools/install-deps.sh` makes the environments.
`tools/lint.sh` takes about 25 minutes and must exit 0. Without the pinned
Meshtastic library some gateway and radio tests are skipped; run
`test/unit/test_fml_lora_gw.py` and `test/unit/test_ftx_radio.py` with the
environment that holds it. `test/ftx-2027-iec/README.md` lists the container
tests, which need Docker: `bootstrap-cold-boot.sh`, `mesh-device-bind.sh` and
`failover-twin.py` cover the changes above.

**Not tested anywhere yet:** real radios and adapters (including unplugging
one), phones, a Pi booting this code, and mesh paths of more than one hop.

**Keep out of the repository:** where the exercise is held. Tests and examples
use one synthetic point. Ask the Program Owner if a test needs the real area.

## Winter software review

Start with the [current register](VERIFICATION-AND-BACKLOG.md) and
[three-path acceptance procedure](BEARER-ACCEPTANCE.md). Older sections
below are chronological. Their pending checks refer to earlier revisions.

The local Ubuntu integration of PRs #263 through #271 at tree
`246278529f485f0b1980a78e0b42fd2e4232623a` passed
`tools/lint.sh` without skipped linters, all 57 shell tests, 132 mutation
checks and full line coverage of `mule/`. The extended run of the FTX
and LoRa gateway unit modules passed 445 tests with the device tree
compiler and QR dependency present. The browser and map patch suites
passed 20 Node 22 tests. These counts describe this tree only. The
hosted service jobs in the register ran on separate PR checkouts.

A local systemd 255 user-manager probe substituted disposable unit names
in the nginx bootstrap dependency. A marker stood in for starting the
proxy. With a successful prerequisite the marker appeared. With
`ots_bootstrap.py` refusing the synthetic default, startup failed and
the marker stayed absent. Replacing Requires with Wants in the temporary
copy caused the marker to appear on failure. This isolates dependency
ordering. It leaves real proxy startup and live role changes open.

Keep the candidate off the release path until the existing Pi gate.
Recheck the combined revision in isolation. Exercise fresh startup,
role reversal, existing native stream cutoff and recovery from a stale
copy before accepting those capabilities. Reconcile the original
revision 4 list when available.

## Configuration and evidence

- Target branch: `ftx-2027-iec`.
- Owner merged PR #250 as `bd8d6b3`; its final head was `3c7e72f`.
- PR #250's Topology run 49862115613 passed. Lint run 49862115470
  had a Python lint failure (S607/RUF100 in the offline runner); the
  Fresh Debian job was still running when inspected.
- Follow-on branch: `ftx-epic1-workload`, based on the merged FTX
  baseline. PR #251 corrects those lint findings and adds Epics 1.4–1.5.
- PR #251 initially failed Ruff formatting on one declaration; commit
  `72de33f` applies the reported correction. Its subsequent CI was still
  running when inspected. No complete green run is claimed.
- PR #249 is closed without merge; its performance changes were
  ported in #250. Reconcile shared tooling with main independently.
  Do not resolve unrelated main conflicts by discarding FTX capability.

## Rapid feedback and CI evidence

On PR #251 head `9792028`, Python job 153685560086 (Lint run
49872267898) passed Ruff lint, formatting (628 files), the runtime wheel
check, mission validation, pytest (939 passed, 9 skipped), and the coverage
check. Shell also passed. Fresh Debian was still running at inspection.
These results apply to that source revision, not subsequent workflow edits.

The follow-on CI change adds a pinned rapid lint/format/FTX test gate
before Python, Shell and Fresh Debian. The existing checks fail explicitly
if the gate fails. Topology and other checks remain independent.
No branch protection or full test coverage was removed. Verify the new
workflow on a passing revision and independently exercise its failed-gate
path; measure timings rather than assert a speed improvement.
Do not advance implementation scope until the current CI is reconciled.

## Epic 2.1 continuation

PR #251 was owner-merged at `cd492f1`. Its final rapid feedback job
passed at inspection; the comprehensive jobs were not all complete then.
Epic 2.1 branches from that commit. It serves a static browser diagnostic
through the existing OTS HTTPS listener, links it from the existing
portal, and adds renderer and fake-browser tests. The Node 22 step reuses
the existing Markdown job's toolchain. No certificate issuance, admission
or identity logic changes. Related uncertainty: FML-AUD-005,
TBR-ID-01 and TBR-TIME-01.

Six fake-browser tests passed locally under Node 22; both local files
matched the committed Git blob hashes. Full renderer and pinned CI tests
remain pending. Reproduce with
`node --test test/ftx-2027-iec/browser-check.test.mjs`.
Execute the handset matrix in section 8 of the deployment guide; browser
warning presence, secure-context status and actual location fix must be
recorded separately. Check the existing certificate's name and validity
on the node. No real handset or certificate result is asserted. Proceed
to Epic 2.2 using the observed trust results; do not make an untested
certificate-warning bypass a supported GPS path.

## Epic 2.2 continuation and CI correction

PR #252's initial Rapid Python feedback, full Python, Markdown (including
Node tests), and Topology passed. Shell failed only the two decision-index
consistency tests (run 49874060226, job 153691922444). The new references in
this handoff require the generated index to be refreshed. The fix updates
its affected entries using the generator's citation inclusion and sort
rules; confirm with the complete generator and CI. No validator weakened.

Upstream OTS 1.8.4 issues the default leaf for opentakserver, not the
deployment service name. Epic 2.2 adds an optional web leaf with a DNS
SAN signed by the existing OTS CA. It uses the existing OpenSSL runtime.
B-26 standby transfers now require the HTTPS service name in the SAN.
The legacy native certificate alone no longer permits a backup pull.
The helper was exercised locally against disposable synthetic CA
material; its Git blob matches the tested source. Issuance, selection,
root-only export, permissions, wrong host, wrong key, unsafe name and
refusal to overwrite were exercised. The renderer and Bats regression
cases are pending the new CI run.

The administrator prepares the leaf before selecting it via the existing
offline configure flow. Only port 443 selects the optional leaf; native
certificates remain unchanged. Its private material is inside the
existing CA replication boundary; promotion should select the restored
pair without new issuance, but this is an unverified integration claim.
The 90-day leaf duration is a prototype implementation choice, not a
production trade disposition. Root distribution is a verified local
administrator transfer, not blind trust from an HTTP download.

Next: run the actual OTS CA/ingress procedure, test failure and restored
pair selection, exercise Android and iOS trust installation/removal and
GPS with WAN disabled. Record outcomes, not certificates or positions.
Keep the remaining identity and enrollment work in Epic 2.3–2.6.

The later private HTTPS trial in the laboratory README extends the
service leaf to 8446 and 8443 in a disposable mount namespace only.
The synthetic CoT client checks the upstream 8089 DNS identity. Earlier
chain-only trials provide no hostname evidence. Do not infer handset
compatibility or change operational certificate selection from this run.

## Epic 2.3 continuation

The portal now exposes browser, ATAK, iTAK and personal Meshtastic paths.
The December 16 goal retires public signup. Use the administrator workflow
in deployment guide section 8. Stop at certificate warnings.

Historical tests follow. The former join form took an allowlisted guidance choice and used the
same OTS account API and throttle. Existing accounts skip registration;
radio-only participants do not create a TAK account. No public radio key,
new role, identity database or separate enrollment service is introduced.
Browser participant functions remain pending Epic 3. The return link uses
an exact nginx redirect to the local public portal, without credentials.
The rapid CI gate now includes the existing renderer and setup tests.
New synthetic HTTP and render assertions cover the client choices, reused
account semantics and unknown selection. Five local focused cases passed
against a copied join_page excerpt with a stub page renderer (three client
choices, unknown/error escaping and account label escaping); this was not
execution of the committed HTTP test module. Full new-head CI and physical
onboarding are pending; no completed offline enrollment campaign claimed.
The Lint workflow still defines nine jobs and Topology three. Superseded
runs may be cancelled before their dependent jobs are registered; no gate
has been removed.
Next: exercise the actual flow and continue 2.4 authorization and identity.

## Epic 2.4 continuation

PR #252 was merged at `6d10d52`. Its final rapid job 153708132585
failed only the formatter on the join-page string concatenation; the
dependent Python and Shell jobs failed the prerequisite gate. Topology
passed. The exact formatter correction is included in the follow-on.

The participant join flow now rejects the existing administrator name
and gateway prefix case-insensitively. It does not change the OTS role
or the account database. The existing lab smoke test uses separate
anonymous, participant and administrator API sessions to verify read
access and the authenticated participant's ordinary role, using the
pinned OTS `/api/me`, `/api/map_state` and `/api/users/all` routes.
It records verdicts rather than response bodies or tokens. The reserved
name tests and authorization-accounting tests are added; actual full
CI and live OTS execution have not been observed yet.

The account, certificate common name, device UID, callsign and radio ID
remain separate concepts. No global identity protocol is introduced.
The existing duplicate-callsign smoke characterization is retained.
The web API checks are loopback-only lab checks, not browser ingress,
live event-subscription authorization or full account-to-device
binding verification. Those and simultaneous browser/native sessions
remain open; do not enable browser write operations based on these
checks alone. Next: verify current CI, exercise these checks in the
provisioned lab, and address bootstrap and blocking in Epic 2.5.

## Epic 2.5 continuation

PR #253 first rapid job 153710234700 failed E501 on the reserved-name
test decorator. The dependent jobs correctly rejected the prerequisite.
The follow-on wraps the decorator; current full CI is pending.

The authority renderer now emits an nginx dependency on the existing
administrator bootstrap oneshot. Bootstrap refuses the published
default as a configured password and independently checks that the
default is rejected before reporting success. The lab startup script
also runs bootstrap before starting nginx. Access-role configuration
removes the authority-only nginx site and dependency. This is a cold
startup mitigation, not proof that a running proxy is always protected
during reconfiguration. The authority's local HTTP map service also
waits for successful bootstrap; access-node maps do not.

The lab smoke extends existing account checks by deactivating only its
fresh synthetic join account, testing a new login and its existing
HTTP session, and restoring the account in a finally block. The
existing session result is deliberately falsifiable; no revocation
behavior is assumed. Existing native CoT and Marti blocking mechanisms
are unchanged. The subsequent isolated workload trial in
`marti_smoke.py` exercises established native connections across a
listener group restart. Keep the deployed service restart, handset
reconnection and blocklist propagation as separate acceptance steps.

Regression cases cover bootstrap refusal, authority-only rendering and
residual HTTP access. No full local checkout, pinned lint, live
systemd cold boot or live OTS test was executed for this increment.
Verify failure injection at cold boot, service ordering, role changes,
and the actual scope of exposed endpoints before closing B-6. Run the
new revocation scenario on a disposable lab, not a field system.
No production trust or recovery decision is changed. Next: Epic 2.6,
credential continuity through recovery, after reviewing CI.

## Epic 2.6 continuation

On the preceding PR #253 head daa9c61, rapid Python feedback passed.
Comprehensive jobs remained in progress at inspection. The new tests
extend the existing replica suite, not the production recovery mechanism.
A synthetic CA and browser leaf are issued with OpenSSL, included in the
existing snapshot, restored and checked using the existing TLS selection
utility. The tests also check private-key permissions, copied admin
configuration and blocked-account map, and removal of a standby-only
leaf. SQL operations are substituted, so no live database claim is made.
Replica tests are included in rapid feedback. Full current CI is pending.

The live continuity procedure is in the laboratory README. Test original
native credentials, browser CA/name validation, account state, bootstrap
and blocked-client behavior after recovery without WAN. Record snapshot
age and possible loss of post-snapshot enrollment or revocation; do not
assume session tokens survive or that old state reflects current access.
No new authority election, trust store, replication topology or trade
decision. Initial Epic 2 implementation is delivered; integration and
handset verification are open. Proceed to Epic 3 only with these limits
visible and preserve the upstream OTS service boundary.

## Epic 3.1 continuation

PR #253 was owner-merged at `c82fb79`. Its final Topology checks passed;
Lint was pending at inspection. No full green baseline is asserted.

Pinned OpenTAKServer-UI v1.8.2 source: src/routes.tsx defines /map;
src/DefaultLayout.tsx redirects unauthenticated UI navigation to /login;
src/pages/Login/Login.tsx redirects successful login to /dashboard;
src/pages/Map/Map.tsx loads map state and subscribes to the existing socket
events. The pinned backend map endpoint is authenticated and returns euds,
markers, rb_lines and casevacs; its query is not a per-user visibility filter.
The frontend login flag is not server authorization.

The participant portal and browser join completion now link the upstream
login and map, without a second UI, role, account store or data API. The
existing lab smoke checks that an ordinary participant receives the four
map collections and retains the anonymous and administrator denial checks.
New tests are written, not executed locally. The map still uses external
basemaps and overlays; do not enable field use yet. Live browser login,
HTTPS ingress, socket access/revocation, map rendering and visibility
policy remain unverified. Epic 3.2 replaces external map sources with
local imagery through existing ingress and Martin. No new production
identity decision or trade closure.

## Epic 3.2 continuation

The preceding PR #254 rapid job passed; comprehensive checks were still
running at inspection. The pinned upstream UI commit is
`e2a9976b0494acadc777a2f94923c84348ff48a1` (v1.8.2). The overlay replaces
the external basemap/overlay controls in Map.tsx, preserving native
UI authentication, map-state and Socket.IO behavior. A later phone
layout correction also constrains the iTAK QR canvas in Navbar.tsx.
The ATAK token dialog remains unchanged. It uses the existing
manifest and local raster tiles via the authority's HTTPS origin.
The browser reads the authority's map store, not a nearby access node's
store. Map manifest/tiles are already public locally. No new map daemon.

Two Node 22 overlay tests passed locally; tested source and test files
match their committed blob hashes. They verify source transformation and
drift refusal, not the React runtime. The new CI job builds the pinned
upstream UI with its immutable Yarn lock and packages a reviewed static
artifact. The installer accepts the local archive and explicit SHA-256;
stage both nodes before deployment. The original upstream UI remains
the default when no artifact is staged, and is not field-ready for offline
browser mapping. Offline configure cannot fetch a missing UI.

The current full build, staged install, live nginx/Martin, browser
rendering, network capture, and recovery tests are pending. Verify the
actual patch build and test all other upstream browser routes for network
dependencies; the overlay alone does not prove whole-application WAN
independence. Do not advance a new runtime or close any trade based on
this result. Next: authenticated consensual browser position reporting.

## Epic 3.2 map interface alignment and CI repair

The owner directed alignment with the selected local-first map design:
the EUD addresses its own MULE; local store, mesh and permitted WAN
resolution belong behind the map service. The browser and native HTTP
portal now share the same XYZ ingress snippet and manifest path. The
browser obtains its origin at runtime. The optional local HTTPS setting
requires separately provisioned TLS and manifest CORS on every node;
the current default still routes browser tiles through the authority.
Do not claim the S1-local browser path is qualified. The frontend
refreshes the catalog, accepts future logical sources, and separates
request zoom limits from installed zooms. No mesh fetch, WAN fetch,
cache policy or provider decision is implemented. The existing native
HTTP map source remains unchanged.

PR #254 head 80ef533 passed the new upstream UI build and all Topology
jobs. Markdown failed one long line; rapid feedback failed 26 tests
because an nginx regex anchor was not escaped for Python Template.
Both causes are corrected. Dependent comprehensive jobs rejected the
failed gate, rather than independently failing their test suites.
The new shared snippet was tested locally with exact blob hash
66d5525e7d1308aab74f8e3861265a83b047bce3: Python substitution, nginx -t,
one valid XYZ request forwarded unchanged to a synthetic HTTP backend
and three non-tile paths rejected. This is not a real Martin or TLS test.
New renderer and overlay regression assertions are committed; revised
build and complete CI remain pending.

## Epic 3.3 continuation

PR #251 finished with all twelve checks green. PR #254 head 5527f80
passed rapid feedback, Markdown, the revised UI build and other completed
static checks (nine green, four pending at inspection). The last two
rapid failures on the preceding head were test assertions rejecting
the valid nginx dollar signs. Corrected those assertions. Also removed
a duplicated installer tail and restored the archive checksum guard;
the corrected full installer still needs its comprehensive CI run.

The initial browser check-in adapter registers a narrow endpoint in
the pinned OTS 1.8.4 API module. The patched UI asks for explicit consent
and one position fix; no background watch or automatic publishing.
The endpoint is disabled unless the existing OTS config explicitly
enables it. It requires native OTS authentication, an active ordinary
account, same HTTPS origin and bounded numeric fields. The server owns
the EUD UID and callsign; one browser identity per account is a
prototype choice, not a production identity decision. The existing EUD
table, parser and group routing are reused. The 30-second rate interval
and 120-second event stale time are experimental defaults.
A broker acknowledgement is not confirmation of downstream delivery.

Nineteen pure unit tests passed locally; the adapter, patch utility and
test module matched their committed Git blob hashes. These cases cover
payload validation, origin checking, event construction and source
registration idempotence, not actual Flask authentication or OTS routing.
The UI overlay has additional source assertions; revised UI build and
full CI are pending. The new endpoint remains disabled by default.
Live auth, existing-session revocation, visibility policy, parser and
broker delivery, native display, account collision and stale-map
behavior remain open. Do not enable field publication on this evidence.
The upstream map's broad visibility behavior is unchanged. Verify a
disposable synthetic check-in end to end before proceeding beyond the
lab. Continuous reporting and reconnect behavior remain unimplemented.

## Epic 3.4 initial send slice and client priority

Owner direction: native TAK (ATAK, iTAK, WinTAK and compatible clients)
is the primary operational environment. The browser is a limited
fallback, not a replacement or a competing primary application. Native
interoperability and performance take precedence over browser feature
parity. The local portal now presents native clients first. WinTAK
qualification is outstanding; this is not an assertion of support.

The preceding head ef98592 passed the UI build and all Topology jobs.
Rapid lint rejected an unused S405 suppression; it was removed, with
all gates preserved.

The initial browser group-chat send slice accepts bounded plain text
and constructs the existing All Chat Rooms GeoChat format, using the
same account-owned EUD and OTS parser. It accepts no destination, UID
or location from the browser. Group routing remains OTS-native; the
room label does not imply delivery to all accounts. Messaging can create
a browser identity without a position disclosure. The separate opt-in
flag is disabled by default. Acceptance is a broker acknowledgement,
not receipt or successful persistence. No browser chat database.

This is send-only, not completed bidirectional chat. The pinned parser
drops the zero-coordinate sentinel when parsing points, whereas GeoChat
has a required point reference. Chat persistence and actual native
receipt must be tested; do not fabricate coordinates to satisfy the
schema. Browser reception must use an authorized native data path;
do not expose an unfiltered message history. Server-side chat throttling,
revocation races, group visibility, persistence and live receipt remain
open. Do not enable field publication. The local copied pure helpers
passed all 28 position/chat cases (including nine new cases); the test
module matched its committed Git blob. This
was not execution of the complete committed route module. Full current
CI and real service execution are pending.
Direct messages remain outside this initial slice.

## Epic 3.6 initial parallel UI slice

The owner supplied an iTAK recording as the UX reference. Native TAK
remains primary; the browser should approximate the map-first interface
without duplicating the native ecosystem. This branch is stacked on
PR #254 so its ongoing CI is not cancelled. It does not complete the
earlier group or direct messaging increments.

The existing OTS map gains an explicit participant view at
`/map?participant=1` after ordinary login. The portal links to that
view and retains the standard map link. Scoped CSS hides the shell
navigation, expands the map to the viewport, and places location and
experimental chat in dismissible tool panels. Existing layers and
marker details are retained. A real socket-connect/disconnect
indicator is not a claim of fresh map data or verified delivery.
The explicit Fullscreen toggle requests browser document fullscreen
on a user gesture, retains tool sheets, handles exit and resizes the
map. Unsupported browsers retain viewport mode with an honest notice.
This is not OS-level kiosk lockdown; iOS browser behavior requires
physical verification. The standard map retains its original control.
The recenter control uses one device fix without publishing it as
a TAK event; subsequent tile requests can reveal viewed map coverage.
Publication remains a separate explicit consent action. No change
to existing backend permissions, disabled-by-default lab routes or
native client protocols. No new runtime dependency.

This is an initial layout slice, not iTAK parity or mobile qualification.
Tool controls are text-labelled rather than a completed icon strip.
Contacts, incoming chat, direct chat, stale-data handling and actual
phone/desktop rendering are outstanding. Test portrait and landscape,
safe areas, map controls, focus, keyboard, dark mode and standard
view restoration against the built frontend. Verify the actual
manifest and socket behavior under WAN denial. No recording or
participant data is committed. Keep the separate branch until
the preceding PR is reconciled; do not merge out of order.

## Epics 3.4 and 3.5 unified live messaging

The owner directed that all browser messaging be consolidated in PR #256.
Reconciled the merged #255 map shell, fullscreen and portal links with
the unified chat tool. Native ATAK, iTAK and WinTAK remain primary.

The experimental route uses the pinned OTS account/EUD, parser and
existing groups and dms exchanges. A single bounded exclusive temporary
queue per browser account receives explicitly enabled OUT groups and
only its own validated UID/callsign addresses. Sender membership and
receiver account, identity and group state are rechecked. Unknown,
ambiguous, anonymous, wildcard and directed-to-other identities are
rejected. The contact list is bounded and returns only eligible device
UIDs and callsigns; it does not assert online presence. Send endpoints
require explicit IN memberships, validate text, resolve direct recipients
server-side and share a bounded process-local two-second attempt limiter.
The limiter is not distributed or persisted. Queue admission is not
delivery. No GPS disclosure is required. No independent chat store.

The existing chat panel now supports both message classes. The recipient
must be explicitly selected; contact refresh cannot silently select the
group after a direct recipient disappears. The panel distinguishes group
and direct reception and clears stale selections on revocation. Native
wire-shape variants and real authorization boundaries require lab tests.
Browser chat remains disabled by default. The location-free upstream
GeoChat point-reference problem, historical replay, routing/revocation
races, native receipt and real service capacity remain unresolved. Do
not expose unfiltered stored messages or fabricate a participant point.
The browser live transcript is bounded and ephemeral, not a durable
history or delivery guarantee.

The #255 YAML line-length failure was corrected without changing the
Debian digest, alternate registry, install command or verification gate.
The latest comprehensive CI and physical interoperability tests remain
pending. Source regression cases include direct addressing by UID and
callsign, negative recipients, wildcard/anonymous rejection, and the
shared rate limiter. No new runtime services or dependencies.

## Epic 3.7 participant recovery and stale-state handling

Stacked on PR #256 to preserve its verification. The pinned map overlay
now refreshes the participant snapshot on socket connection, visible-tab
resume and a bounded 30-second interval. Requests have a ten-second
timeout; disconnect and unmount abort them. Concurrent live participant
updates take precedence over an in-flight snapshot. Participant markers
use the native point device UID and the source point timestamp, not
the arrival or fetch time. No fake coordinates for identities without
a fix. Last-known, stale and unknown-age positions are visibly distinct.
The initial lab age heuristic is 120 seconds with 30 seconds of tolerated
future skew. It is not a native CoT stale-time or clock-policy decision.

The map reports socket connectivity separately from snapshot state.
Explicit HTTP 401/403 clears rendered map data and stops live handlers.
Nonparticipant overlays retain their existing live behavior; their
complete reconciliation on reconnect is not part of this increment.

The existing opt-in chat session receives authenticated heartbeat and
renewal events. Failed receive connections use five bounded backoff
attempts (1, 2, 4, 8, 16 seconds); a 15-second silence watchdog detects
stalled streams. Revocation or authorization denial stops recovery and
clears the chat/contact display. Recovery never resends messages or
publishes location. The normal 25-second subscription renewal still has
a possible delivery gap; no history or replay is introduced.

Regression tests cover source timestamp age/order, retry limits, source
overlay anchors, and listener cleanup. Live network interruption, clock
skew, tab suspension, authority change, authorization races, resource
use and native-client interoperability remain unverified. Browser
messaging remains disabled by default. No new runtime service or protocol.

## Implementation state

| Increment | Implementation | Evidence / outstanding work |
| --- | --- | --- |
| Epic 0 | CI speed and retry changes merged | Measure actual timings; retain all gates. |
| 1.1 | Smoke failure reporting merged | See the acceptance register for the latest smoke. |
| 1.2 | Shared synthetic clients merged | Synthetic enrollment and delivery passed in job 153949036027. |
| 1.3 | Isolated single-node runner merged | 38 checks passed inside the isolated lab. |
| 1.4 | Native-client workload on follow-on branch | 894 of 894 expected deliveries across the three client populations. |
| 1.5 | Private archives and allowlisted summaries added | All four allowlisted summaries matched the tested checkout. |

See the [acceptance register](VERIFICATION-AND-BACKLOG.md#current-acceptance-register)
for revision, scope and results. The separate WAN job failed at broker
startup on the same revision. Earlier continuation notes are historical.

No new hardware qualification is claimed. See the laboratory README and
VERIFICATION-AND-BACKLOG.md for procedures and evidence boundaries.

## Execution environment and assumptions

The chat-based implementation used the GitHub connector for file edits,
commits, PRs and CI inspection. It did not run the complete local checkout
with the pinned toolchain or the live OTS/Martin stack. No independent
subagent review was performed. Network namespace execution was reported
unavailable in the earlier chat environment; independently reproduce this
or identify a suitable lab. These observations are not program blockers.

For 1.5, a local isolated copy of the archive and evidence-summary functions
passed 13 focused test cases. This was not a complete repository checkout,
a pinned Ruff run or execution of the committed unit-test file. The owner
approved continuing this sprint before comprehensive CI reconciliation;
no verification gate was waived for qualification.

The offline runner requires a disposable provisioned VM with stopped
parent-namespace services, valid local service configuration and staged
maps. Confirm actual namespace isolation, startup, teardown, no stale
evidence on failure, and absence of necessary external dependencies.

The workload uses native synthetic EUDs on one authority endpoint. It
measures aggregate peer group-chat fan-out, not per-message latency, browser
capacity, RF capacity or Pi endurance. Position delivery and map tiles were added
later (`test/ftx-2027-iec/README.md`), and `load_run.py` times chat on real nodes.
Check OTS group-chat routing semantics, message identity, concurrent
stream reads, timeouts, late events, cleanup and resource limits in a
real lab. Early enrollment or connection errors may produce no report;
treat that as a failed run, not a passing empty report.

## Independent continuation task

1. Read AGENTS.md, STATUS.md, the FTX initial capability and backlog,
   and current branch/PR state. Run the pinned full lint suite and
   targeted tests. Correct actual failures without weakening checks.
2. Run the existing functional smoke on a disposable provisioned lab,
   then execute the namespace-denied smoke per the laboratory README.
   Record the actual environment, exit codes and observations.
3. Execute the native workload with two clients, then eight and sixteen
   if the preceding case works. Verify delivery accounting against
   real server behavior, including loss and duplicates. Do not publish
   raw identities, credentials, coordinates or traffic.
4. Positions, map tiles and client resources are measured since; add the server's;
   distributed and browser cases follow their available interfaces.
   The Offline FTX workload job runs the smoke and native client ladder on
   a separate disposable runner. Check its exit status and all four
   summaries against the checkout before recording acceptance.
5. Verify Epic 1.5 against the committed tests and actual synthetic smoke
   and workload JSON. Confirm restrictive creation permissions, collision
   refusal, invalid-input rejection and no free-text leakage. Verify that
   summary provenance matches the tested checkout. Extend measurement
   fields only when a real scenario requires them.
6. Independently review unresolved limitations and update this record
   and the affected verification backlog in the same change.

Keep revision 4's five epics: verification, offline enrollment/trust,
upstream-first browser participation, shared hardware readings, and
integrated exercise characterization. Preserve all 18 audit findings
and V-01 through V-18 as open until supported by evidence. No mandatory
WAN after provisioning; no new production trust or authority service,
trade closure, release tag or promotion without the applicable gates.

## Epic 3 closeout continuation

PR #256 was merged to the FTX integration branch at `362c5df`.
PR #257 passed its complete Lint and Topology workflows but was merged
into its original stacked branch at `fbc4fdb`, not the FTX target.
The integration merge tree matches the previous messaging head.
The follow-on branch retains the recovery tree with both parents and
targets the FTX integration branch explicitly.

Add decorative, labelled participant tool icons, keyboard Escape
dismissal with focus restoration, visible focus outlines, safe-area
offsets and short-viewport bounds. Retain native details controls,
visible warnings, standard view, fullscreen and existing service
interfaces. Source-level regression cases cover the added markup;
actual compiled browser rendering and interaction remain unverified.
This is not completion of the full iTAK toolbar or mobile qualification.

Location-free durable messaging and authorized history, complete
overlay reconciliation, browser automation and disposable lab
verification remain open. No publication defaults, production trade
or native protocol changes.

## Epic 3 map reconciliation

Refresh markers, range/bearing lines and casevac overlays from every
successful authorized snapshot. Maintain kind-qualified layer identities
and preserve live changes that arrive after a request begins. Remove
absent objects and replace prior layers before applying updates, rather
than accumulating duplicate layers or stale click handlers. Keep spot
circles within the existing marker layer group. Source-level tests cover
the reconciliation plan and pinned source anchors. Compiled browser
interaction, malformed upstream object handling and live OTS evidence
remain necessary before claiming qualification.

## Epic 3 location-free GeoChat persistence

The pinned GeoChat model requires a point while the parser returns no
point for the zero sentinel. The installer now extends the existing
pinned Alembic graph with a local PostgreSQL migration and patches the
existing ORM model and serializer to accept an absent point. No new
message store or fabricated location. The migration refuses downgrade
with location-free records rather than deleting or rewriting them.
Re-provision both nodes at the same revision before restoring a replica;
verify schema version and data after restoration. Exercise fresh install,
upgrade, repeated install, safe downgrade and replica restoration on
disposable data. Source assertions alone do not demonstrate these.

Historical authorization remains separate: the upstream record does
not preserve a sufficient routing-time audience, and current group
membership alone cannot authorize old messages. No history endpoint
is enabled until that gap is resolved and tested.

## Epic 3 compiled browser acceptance runner

Added an optional Playwright Chromium smoke against the staged compiled
application in the existing isolated disposable lab. It uses real
synthetic-account login, socket and snapshot responses at three viewport
sizes; checks native details tools, focus, touch bounds, fullscreen
and standard-view restoration; and rejects external requests or
unsolicited publication. Test-host dependencies only. The runner has
not been executed against a live staged application; no browser
acceptance or integrated lab pass is claimed.

## Epic 3 historical authorization foundation

A second local migration adds private nullable routing audience metadata
to the existing GeoChat row. The pinned parser overlay captures an
explicit group or uniquely addressed direct route immediately before
its existing publish, then records the grant against the exact CoT and
GeoChat row after the publish returns. No changes to native destinations,
no second message store, no historical backfill, no delivery assertion.
Capture is bounded and optional, with account and group incarnation
keys and a conservative intersection with explicit IN/OUT memberships.
A duplicate message with a different CoT row cannot change an old grant.
Legacy, anonymous, mission, ambiguous and unsupported messages receive
no grant. Capture failure does not stop native routing.

A pure authorization predicate checks both routing-time eligibility and
current sender and recipient group access, including the direct target.
Historical API and client replay are not yet enabled. Verify migration,
parser context handling, actual route/record alignment, membership
changes, duplicate events and replica restore in a disposable lab.
This is a partial implementation, not a historical delivery claim.

## Epic 3 bounded history read path

The optional history API requires both the existing browser chat flag
and a separate FTX_BROWSER_HISTORY_ENABLED flag. It projects at most
64 authorized received messages from the most recent 128 captured
records; it never returns raw grants, CoT or coordinates. Both the
original route grant and current account, device and group access must
match. It refuses old rows without grants and rechecks receiver access
before replying. The live transcript and recent history remain distinct
in the same chat tool. On opt-in live connection and reconnect the
browser requests the recent history and clears history on disconnect.
No automatic publication or browser persistence is introduced.

History remains disabled by default. This is bounded recent retrieval,
not complete archival search, a delivery receipt or an atomic
revocation guarantee. Real database queries, both message classes,
negative access tests, migration/restore and compiled browser behavior
remain unverified; do not enable field use.

The earlier rapid Python gate flagged the migration's interpolated
source string as SQL construction, then flagged concatenation with a
SQL-containing literal. Revision metadata and static migration body
are now separately assigned before assembly. No SQL input or validator
exception is introduced. Full CI on the corrected history increment
remains required.

## WAN-independent regression gate

Add a dedicated hosted CI job after the rapid Python and compiled UI
build checks. Provision the real pinned authority and synthetic map,
stop provision-time services, then start the real stack in an isolated
namespace. Verify both EUDs can enroll, exchange position and chat
through separate node-side network segments, fetch local data, and
recover after the inter-node link is cut. Check actual location-free
GeoChat persistence and no external interfaces or default routes
before and after the data flow. The access-node bridge is a wired
surrogate, not a second fully installed MULE. See the register for results;
do not claim actual bearer, handset or field qualification.

The gate additionally exercises native direct messages in both
directions and runs the compiled browser UI smoke from EUD B
before interruption and after restoration, with a verified local TLS
leaf and public CA. Job 153934610921 passed synthetic enrollment, position,
group and direct delivery, location-free persistence, maps and status.
The first single-link ping failed before browser execution. Job
153940492980 then showed an inactive primary with the second member
still active. The single-medium test now drops all frames in both
directions on one link. Administrative shutdown remains a separate
failure in the backlog. See the [shutdown evidence][shutdown-evidence]
for later intermittent failures and a lab-only comparison.

[shutdown-evidence]: VERIFICATION-AND-BACKLOG.md#open

The browser ran and failed at the map on all
three viewport sizes. A local Chromium replay with synthetic endpoints
and the compiled UI from run 49943759599 reproduced a 16 px map inset
and a location panel obscuring Chat. With the participant CSS correction,
the map filled each test viewport and Chat and Escape worked.
Job 153953123621 passed synthetic traffic on each remaining IP path,
the partition and native reconnection. Socket.IO returned HTTP 400 on
each viewport. The proxy now supplies the external scheme and host for
Engine.IO origin checks. Job 153959269524 subsequently passed all
three viewports before interruption and after recovery. Job 153967069983
also passed the separate group and direct history exercise with late
joiner exclusion and HTTP account deactivation.
Chromium and its dependencies are staged before isolation and
are test-host-only. Job 153972509301 repeated the separate history
scenario with both sender IN and receiver OUT removal and passed.

## Shared interface readings

The Linux interface inventory feeds setup and separate presence and
driver checks on the status page. Setup and the renderer share the FTX
driver mapping. A legacy manifest reports unknown driver status until
configuration is rendered again. Failed enumeration reports unknown. A driver module
name can identify a HaLow candidate but does not prove a usable radio
or select a channel. Synthetic sysfs and status tests cover this
distinction. B-28 automatic role selection and cross-chipset
qualification remain open.

## Offline archive check

The workload lab now optionally runs a replica check on a fresh database.
Job 153956888759 exposed a nonzero restore exit. A PostgreSQL 16 fixture
reproduced an ownership error for an extension comment using hstore.
The lab log did not identify the failed SQL statement. The restore now
retains the destination PostGIS comment and checks the restore exit
before replacing files. Job 153961879120 then failed on a COPY into
the PostGIS spatial reference table. The initial fix granted insert
permission before the import and revoked it on return. An abrupt
exit could leave the committed grant in place. See the interruption
test in VERIFICATION-AND-BACKLOG.md for the replacement transaction.
Job 153966269281 passed the archive comparison. The subsequent
staging fix keeps the extracted tree private and supplies the dump on
standard input. Job 153971320850 passed the same comparison with
private staging.
Account comparison alone does not prove client continuity.

## All bearer acceptance

The Program Owner directs nominal operation across all available
bearers before deliberate degradation. The WAN-independent CI now
uses actual BATMAN_IV over two independent virtual hard interfaces
standing in for HaLow and Alfa Wi-Fi. It verifies each independently
after nominal data flow passes, then disconnects both and restores.
Existing mesh and LoRa probes run for relevant PRs. Renderer
regressions cover both radio profiles, either profile alone and
neither. No regional RF decision is made by these synthetic tests.

Physical acceptance and absent-hardware scenarios are enumerated in
[BEARER-ACCEPTANCE.md](BEARER-ACCEPTANCE.md). B-24 and B-28 remain
open: conventional Wi-Fi mesh is renderable and its channel is chosen (36, on
5 GHz, 2026-12-25), but hardware qualification is not yet demonstrated.
No physical pass is claimed.

The LoRa probe now uses an internal Docker segment, checks nominal
text flow in both directions, then exercises the existing FTX gateway
direct-message and failover twins against the pinned simulated daemons.
The host test client is not itself a WAN-denied MULE; the internal
radio segment is isolated. The runner uses loopback-only socat listeners
to reach the two bridge addresses. Each simulator shares a persistent
internal namespace with a route to its multicast group. Job 153933986858
reached both APIs but received no text. Check the first API before bringing
up the second. A listening daemon alone did not prove host reachability
in job 153836365659. The isolated lab starts PostgreSQL directly because
the PID namespace has no service manager (job 153837053956 reported bus
errors). Both LoRa jobs passed on 5304e0e. Job 153949035999 found a
local hostname outside the Erlang loopback binding after WAN removal.
The isolated runners now mount a private hosts file for the lab.
Run 49950148497 passed both the workload and WAN jobs on fresh runners.

The separate mesh probe is moved to the
Ubuntu 24.04 runner and loads the actual module if already available.
A prior Ubuntu latest runner lacked a matching modules-extra package;
the check still fails if the real module cannot be loaded.
