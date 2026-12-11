# Independent red-team review: unified tak.field entry

Review date: October 9, 2026. Reviewed original plan at COCON commit `339718d`.
Fresh reviewer: `unified_tak_redteam`, read-only. Root independently checked the
bench-bound lifecycle and existing authenticated-origin test evidence.
Original line references below refer to that immutable commit, not the revised file.

**Verdict: suitable for bounded research, not production implementation.**
The COCON/MULE separation contract remains sound. The central stock-phone path
mechanism and required field authority/lifecycle interfaces are not yet selected
or qualified. This review introduces no deployment or new acceptance PASS.
All seven findings are accepted and reflected in the
[revised implementation plan](tak-field-unified-entry-plan.md).

## Findings and disposition

| ID / priority | Evidence and concrete failure | Correction accepted | Remaining qualification |
| --- | --- | --- | --- |
| RT1 / P1 | Original plan lines 129–149 and 236–244: current `.field` resolver targets bench; no selected native automatic local path. Stage 2 needed a stock phone but Stage 6 postponed it. Synthetic DNS cannot prove iTAK caches/reconnect. | Stage 1 now requires a bounded disposable native-phone experiment, or reversible owner experiment with exact checkpoint. Candidate manifests and explicit failure/undo precede a full field stack. | Neither DNS nor stable-route candidate has passed stock iOS/Android roaming or cold offline operation. |
| RT2 / P1 | Original lines 77–81, 153–167: same destination/SNI with opaque TLS needs backend selection before client authentication. Routing different missions from a personal certificate is undefined. | Restrict first passthrough to one fixed authorized baseline mission. Multi-mission selection requires verified incoming tailnet node binding plus fresh authoritative assignment; unknown/stale/reused addresses denied. | Selector/assignment-change enforcement and approved field path not implemented. |
| RT3 / P1 | Original lines 163–167, 188–212; `scripts/mule-self-enrollment.py:43–57,128`, `scripts/mule-stream-cutoff.py:8–24`, `scripts/mule-native-renewal.py:128–143`: provisioning, grant, native revoke/socket cutoff and renewal are bench-bound. Field local accounts can remain active; proxy 8446 changes observed source. | Production 8089 cutover waits for field issue/update/revoke acknowledgments, anti-replay/expiry, local active-stream cutoff and a selected renewal path. No untrusted forwarded-source header or disabled node binding. | Field lifecycle adapter and real-client silent renewal are unresolved. Direct bench renewal plus cached valid cert is only a bounded fixture allowance. |
| RT4 / P1 | Original lines 182–186, 216–232; `docs/cocon-mule-bridge.md:43–48`, `docs/mule-field-wan-structure.md:125–148`: roster schema/signing/refresh and qualified authority/state/fencing are pending. A copied fixture cannot prove automatic distribution or host takeover. | Stage 2 lists explicit external dependencies, owners and missing interface/version status. Fixed-backend gateway, independent admission and automatic continuity have separate receipts. | FML owns missing generic contracts; COCON must not implement a second roster/election/mesh manager. |
| RT5 / P1 | Original lines 111–114, 166–178, 264–265; `docs/cocon-mule-text-pilot-results.md:77,96–111`: authenticated CHARLIE claiming ALPHA was actually forwarded. TLS admission/database UID association does not enforce event origin. | Direct and gateway A-as-B PLI/GeoChat, UID reassignment, duplicate UID and replay probes required. Report TLS admission, native actor and recipient identity separately. | Existing origin failure remains unresolved; reader framing fix does not change it. Production community bridge stays OFF. |
| RT6 / P2 | Original lines 116–119, 197–208, 250–261: warm sessions and phone cellular can conceal online dependence. | Separate warm/cold cases block field WAN, phone cellular, bench/COCON and control endpoints; reboot host/phone and relaunch app with Tailscale enabled. Capture route/DNS/drop evidence and test lease/leaf expiry. | No new cold independent-field proof was performed during review. |
| RT7 / P2 | Original lines 222–232, 254–259: recovery/state limits deferred; power loss alone misses split primary and stale return. | Before PASS, choose numerical recovery/RPO/delivery/offline limits. Add live-primary partition, stale/conflicting authority, negative fenced-side output and former-primary rejoin. | Conditional 60-second recovery is a target; RPO/delivery/offline limits unselected, automatic HA unqualified. |

P1 denotes a blocker for production rollout or a claimed capability; P2 denotes
an inadequate qualification criterion. Neither priority means the current working
bench enrollment must be shut down. Missing mechanisms are unproven, not evidence
that the single-entry goal is impossible. RT3 and RT5 rely on verified current
coupling/failure; RT1, RT2, RT4, RT6 and RT7 identify design or qualification gaps.

## Revised-plan follow-up review

The same fresh reviewer checked the revised documents and found one sequencing
contradiction: early bench path screening cannot prove bench-off independence
before Stage 3 supplies a complete field endpoint. Corrected Stage 1 now has a
PROVISIONAL path-selection exit on the still-available bench service; it cannot
pass the full acceptance matrix. Stage 3 repeats it on the independent endpoint
with the bench unreachable and cold host/phone start before Stage 4 proceeds.
This preserves an early native-client feasibility decision without circular gates.

## Additional root correction

The reviewed gateway cutover lacked an explicit loop and service-manager ownership
check. Revised Stage 4 requires the native 8089 owning unit, restart/Upholds
relationships, private backend listener, bench-to-bench loop denial and exact
restoration. A test listener never displaces the working owner connection.

Certificate-serial/key rejection, account disable and active-stream termination
must receive separate verdicts. Shared CA trust and hostname validation cannot
replace approved host/mission admission. Offline revocation is bounded by the
chosen signed-state validity policy, not instant central knowledge.

## Revised execution order

1. Refresh inventories, port ownership and protected restore/undo.
2. Bound native stock-phone DNS/routing feasibility; stop single-entry rollout if it fails.
3. Identify actual FML contract versions and external blockers.
4. Establish an independent synthetic field TAK stack.
5. Prove a fixed authorized mission via a reserved passthrough listener.
6. Qualify field lifecycle/renewal and authenticated native actor boundaries.
7. Qualify authority, partition/fencing/rejoin and numerical continuity limits.
8. Only then migrate the production personal profile and widen enrollment.

The earliest native-phone test is a reversible research exception to postponing
production migration; it requires its own actual UID/admission or the protected
owner checkpoint. Native UI actions still require the phone operator; an agent's
protocol client cannot substitute for that evidence.

## Primary references

Tailscale documents restricted resolvers and OS-dependent/parallel resolver order;
multiple DNS servers do not establish ordered local/remote fallback.
[Tailscale DNS reference](https://tailscale.com/docs/reference/dns-in-tailscale#the-order-of-dns-resolvers).

TLS 1.3 encrypts handshake messages after ServerHello, including certificates.
The passthrough selector therefore cannot depend on authenticated client-certificate
inspection before choosing the TLS backend.
[RFC 8446, section 1.2](https://www.rfc-editor.org/rfc/rfc8446.html#section-1.2).

## Review limits and handoff

This is document/source review against recorded deployment evidence, not new RF,
WAN, native-phone, cold-start, revocation or HA execution. Existing failed receipts
remain intact. Working owner bench enrollment, prototype-off requirement, protected
CA custody, independent MULE operation and one-way approved-service grants remain.
No network/services/keys/profiles changed. No upstream FML commit or PR was made.
Device AGENTS/CLAUDE and COCON roadmap/handoff point to this disposition and the
revised plan; missing contracts stay explicit until independently demonstrated.
