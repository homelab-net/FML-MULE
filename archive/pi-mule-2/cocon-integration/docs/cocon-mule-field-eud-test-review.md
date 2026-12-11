# Independent review of the next-leg field EUD test architecture

Execution follow-up: [October 8 results](cocon-mule-field-eud-test-results.md).
Track A ran; Pi 2 extended recovery failed. Other tracks remain NOT RUN.
This planning/review document does not declare deployment acceptance.

October 8, 2026. Reviewer: fresh agent `/root/field_eud_test_redteam`, started
without inherited conversation history. Its inputs were the existing pilot,
bridge/field/persistence documents, operating rules and then the concrete draft.
Review was read-only; the reviewer did not modify or operate any device.

Reviewed architecture: [field EUD test plan](cocon-mule-field-eud-test-plan.md).
This is an architecture review, not a field test or security acceptance receipt.

## Findings and disposition

| Finding | Correction incorporated into the plan | Runtime evidence still required |
| --- | --- | --- |
| A routed Pi path can falsely appear to prove an application gateway | Separate A IP transit, B actual gateway, C physical LoRa and D authoritative identity verdicts; select the exact native component before setup | PID/interface contract, native gateway ingress/egress, endpoints and scoped interruption |
| A network namespace does not isolate filesystem credentials, pathname Unix sockets, D-Bus or inherited descriptors | Explicit mount/filesystem/IPC/descriptor confinement, dedicated UID, helper restrictions and actual-PID denial probes | Working selected confinement on each host and helper; no IP/credential/management bypass |
| Two shared radios cannot establish independent RF recipient isolation | Sequential supported fixtures; case 04 independent RF recipient verdict NOT RUN without independent receivers; distinguish decoded application receipt from RF energy | Actual radio attachment capabilities, physical receipts and any additional independent receiver |
| Positive controls cannot traverse an intentionally stopped gateway | Recipient denial uses independent positive controls; outage cases use independent observer heartbeats/local readiness, then full recovery controls | Contemporaneous readiness, confirmed fault and fresh post-fault nonces |
| Account deletion does not prove certificate or established-session invalidation | Pre-issuance cutoff capability gate; separate native admission, existing-session termination, bridge authority and CA validity; bounded cleanup/quarantine | Per-fixture enforcement on actual LAN/radio path; residual validity and offline window |
| Message counts and windows alone do not define PASS | Explicit all-delivered, zero unintended/corrupt, separate duplicate/loss, expiry, startup, resource and cleanup criteria | Immutable calibration declaration, complete counts and all receipts, including failed runs |
| Cross-host monotonic timestamps and mandatory socket fields would make receipts misleading | Record clock uncertainty or same-host RTT; serial/Bluetooth/IPC ownership fields for RF | Actual timestamps and transport ownership, no unsupported one-way latency |
| Stopping a helper proves adapter necessity, not physical RF carriage alone | Actual decoded RF provenance with MQTT excluded; adapter interruption and safe RF-only interruption have separate verdicts | Physical receive metadata; safe RF-only control or explicit NOT RUN |
| Forged original identity could pass through a correctly authenticated gateway | Keep known spoof failure open; actual approved actor binding required; gateway signing attacker XML cannot pass | Authoritative binding/freshness/replay/cutoff implementation; no production bridge until qualified |
| Broad cleanup could damage concurrent live state | Exact ownership journal, conditional restoration, maximum cleanup duration and residual artifact report | Matching pre/post protected invariants, native lifecycle results and any unresolved authority |

The reviewer considered the A/B/C/D architecture sound after these corrections.
It reread both final documents and confirmed planning-level readiness with no
material contradiction; execution still requires Gate 0. This follow-up checked
the explicit delivery thresholds and bench-dependent continuity classification.
Execution readiness still depends on Gate 0 verifying concrete interfaces and
safe cutoff/confinement. Missing interfaces are reported rather than implemented
as incidental FML development. Existing overlay cutoff evidence cannot substitute
for field-path cutoff; a bench-dependent path cannot prove autonomous local field
continuity when that same backend is disconnected.

## Current status

- Planning and independent review: completed.
- New field harness/configuration: proposed, not implemented.
- Behind-Pi IP/gateway/RF cases: not executed by this planning work.
- Authenticated original sender and production bridge: unqualified; bridge OFF.
- Voice/video, WAN, HaLow, native-phone roaming and backend takeover: separate
  later qualification; no acceptance claimed here.

No credentials, private identifiers or live traffic are included in this record.
