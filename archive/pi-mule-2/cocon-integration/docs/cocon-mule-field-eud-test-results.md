# EUDs behind Pi Mules — executed October 8, 2026

Follow-up: [Pi 2 return diagnosis](cocon-mule-return-diagnostic.md) confirms a
native framing-loss mechanism. The original recovery remains FAILED and its
exact cause remains unproven.

Run `ad5bc781` exercised **Track A, routed IP transit**. The qualified normal
workload passed, but the complete run **FAILED recovery on Pi 2**. Production
COCON-to-Mule forwarding remains **OFF**, also independently blocked by the
previous original-sender spoof result. This is an integration test, not a
deployment or an RF/field-readiness acceptance.

Read [the independently reproduced verdict](evidence/cocon-mule-field-test/ad5bc781/independent-review.json),
the [architecture](cocon-mule-field-eud-test-plan.md) and
[prior red-team review](cocon-mule-field-eud-test-review.md).

## Actual topology

```text
Disposable Basic common account → native Fluxer SSO + Gateway READY
             ↕ private native bot DM, outside the live community
Temporary unprivileged COCON connector on the bench
             ↕ existing OTS TLS/clientAuth :8089
    Pi 1 eth0 + owned NAT          Pi 2 eth0 + owned NAT
             ↕                                 ↕
isolated EUD namespace             isolated EUD namespace
10.253.71.2/30                     10.253.72.2/30
```

The EUD processes were behind virtual field-side interfaces. Their only permitted
transit was through their respective Pi to bench LAN `192.168.8.170:8089`, with
certificate validation for `tak.field`. They had no direct overlay, web, SSH,
router or IPv6 bypass. This did **not** exercise physical AP association, BATMAN,
HaLow, LoRa, WAN routing, a local application gateway or backend failover.
COCON services and FML-MULE remain separate; their integration contract is still
an explicitly authorized connector consuming native Mule interfaces.

Gate 0 found no running native field gateway/RF forwarder. The inspected
historical RF helpers depend on shared captured-data/length plans and plaintext
bench :8088; they were not suitable substitutes for the planned independent
receiver and current authenticated interface. No radio configuration or RF
transmissions were performed. Pi 1 had no serial radio; Pi 2 had one enumerated
USB device. Enumeration alone does not establish its firmware or readiness.

## Measured verdicts

| Test | Result and evidence |
| --- | --- |
| Qualified normal workload | **PASS:** 10/10 each direction behind each Pi, 40 complete chains; hashes, intended destinations and native Chat readback match |
| Deadline | **PASS** for the qualified workload: every conservative upper bound <30 seconds; maximum 18.452 seconds includes deliberately broad clock uncertainty, not an asserted typical latency |
| Cross-Pi destination isolation | **PASS** for measured workloads; no matching unintended raw deliveries |
| Unknown native TAK destination | **PASS:** neither raw Pi observer received the test ID/hash; subsequent 10-message positive controls succeeded for each Pi |
| Pi 1 transit denial | **PASS:** 50.132-second cut, at least 30 seconds after each probe, 100 heartbeat samples/99 advances, stable PID, nine dropped packets each direction |
| Pi 2 transit denial | **PASS:** 50.091-second cut with the same heartbeat/counter criteria |
| Other Pi during each cut | **PASS:** 10/10 each direction, matching complete chains |
| Pi 1 full recovery | **PASS:** 10/10 each direction |
| Pi 2 full recovery | **FAIL:** 10/10 outbound; only **4/10 returns** observed at the connector and native Chat |
| Cleanup | **PASS:** scoped network/process/identity reset checks and fresh admission rejection; see three reset receipts |

The six missing Pi 2 returns were generated at 14:46:10.882–14:46:13.912 UTC.
Each has a local socket-send receipt; none has a bench receive/post/Chat receipt,
including the stopped connector's final file. A successful socket write is not
an application delivery acknowledgement. The scoped parser log did not explain
the loss. **Cause remains unproven.** Preserve this failure; do not classify it
as a stale transfer or silently exclude it. The earlier initial and ordinary
recovery workloads passed separately.

Clock probes before/after the qualified workload and after the formal faults
bound each host relative to Windows. All three hosts reported NTP synchronized;
sampled wall-minus-monotonic spans were under 19 microseconds. The review uses
conservative offset unions, not cross-host monotonic subtraction. Pi 1's exact
return-arrival-versus-restoration boundary remains ambiguous under those coarse
bounds; its required 30-second post-probe denial is established separately.
Cut messages eventually appeared after the outage. This does not prove expiry,
durable queuing or reliable retransmission.

## Calibration, limits and unexecuted cases

Earlier failures are retained in raw synthetic observations: numerical-UID
systemd startup failed until an owned, locked account existed; chroot working
directory/loader/file permissions needed correction; native TAK rejected ISO
offset timestamps and a missing GeoChat remarks timestamp. Native Chat required
normal Gateway session initialization and the native friendly-bot friendship
with the disposable user. No community messaging policy was relaxed.
There are 52 connection records and three process identities per Pi across
calibration, a failed readiness post, and a reused readiness ID with different
hashes. These are **not** evidence of successful startup, restart or deduplication
acceptance. Some raw non-chat presence frames are labeled malformed by the
Chat-only parser; qualified GeoChat chains are evaluated independently.
The initial 30-second cuts left insufficient post-probe time; the formal runs
extended cuts to 50 seconds. Both sets remain in the protected device evidence.

Plan cases 01–05 are screened only for routed transit and the recipient checks
above; independent CHARLIE, malformed/native unauthorized recipients and fresh
stream establishment during the cut remain unqualified. Cases 06–13
(local field continuity, durable outbox/restart/ambiguity, queue/expiry/resource
stress, authoritative actor/replay/roster, field revocation, physical RF causal
proof and outage restart/restore) are **NOT RUN** in this leg. Scoped cleanup was
executed separately. Tracks B/C/D
(existing application gateway, physical RF and authoritative original actor)
are **NOT RUN**; prior sender-spoof failure still blocks production.

Three clients used UID/GID 61423, separate transient units and mount confinement;
two additionally used their own network namespaces. Captured capabilities were
zero; management paths and sockets were unavailable. Configuration/keys were
root-owned readonly; clients had writable receipt directories only. Declared
budgets were 128 MiB, 12 tasks, 25% CPU, 500 receipt records, 256 KiB receive
buffer and 1,800-second unit runtime. Bench observed memory peak was 16,023,552
bytes and one task. Both Pis expose `cpuset cpu io pids` and **no memory cgroup
controller**; the requested cgroup memory cap was not enforced there. Memory
resource-limit/capacity acceptance is unqualified. This is two EUDs,
not a 50-user chat/voice load test.

After teardown, an unprivileged transient probe on each Pi verified an independent
128 MiB `RLIMIT_AS` limit and rejection of a 160 MiB allocation. The saved harness
now requests `LimitAS=128M` for future clients in addition to cgroup limits. This
does not retroactively qualify the completed workload's memory enforcement or
change Mule kernel/boot configuration.

## Reset and residual state

Both Pi reset receipts compare original routes, addresses, nftables, forwarding,
all captured IPv4 interface sysctls, IPv6 forwarding, namespaces, exact required
container IDs and FML source SHA/dirty/diff state. All comparisons passed.
Temporary namespace/veth/table/unit/account/group objects were removed;
forwarding returned to zero. The bench's exact output-guard table and test
account were removed. All fixture UID processes stopped.

Four ordinary native TAK accounts and certificate rows were removed; unrelated
EUD bindings are unchanged. Fresh admission with each of the four old leaves was
closed by the native service. The temporary Fluxer bot application and user were
deleted through native endpoints (204); their old tokens returned 401. The
common Authentik user and its sessions/OAuth credentials were removed. Temporary
private keys, passwords, tokens and credential-bearing configuration were
destroyed after cutoff checks. Public leaves remain cryptographically valid
until 15:50:21–15:50:46 UTC; native account cutoff and key destruction are distinct
from CA/field-path revocation acceptance.

All **7 Mule and 35 COCON container IDs** were preserved, and the owner's existing
native TAK stream remained connected. A list-versus-tuple comparison initially
misreported the native binding audit; the corrected comparison and repeat reset
passed. User deletion automatically removed the bench's private group; cleanup
resumed without recreating it. No global rollback or live database restore.
Protected, credential-free manifests/observations and public certificates remain
under each run directory for audit; expired unit journal records may remain.

## Differences from FML-MULE public main

Public main comparison: `987f6459e9926a88a3aeed32d55ceb2ae2770a54`.
Inspected active bench prototype: `d8c91b16c5715b896c4608d0ffb64591125f44ab`;
both Pis: `326239026b609693bb10f16291cc8e904094cd64`. Active source trees were
clean and unchanged by this run. These are pre-existing deployment differences,
not newly implemented FML features. See the three-node/persistence audit for
historical experimental mesh state and retained OTS/recovery differences.

Temporary differences were the two virtual field links/NAT/guard rules,
conditional IPv4 forwarding, three locked transient client identities/units,
synthetic native/common Chat identities and short-lived leaves. They are reset.
Only COCON test scripts, results and local AGENTS/CLAUDE/roadmap pointers persist.
No FML source, physical NIC, DNS, radio, grants, ports, persistent infrastructure
units or required container configuration changed; no upstream push or PR.

## Next bounded leg

First investigate the six Pi 2 return losses using new disposable identities:
observe native ingestion, queue/routing and connector receive boundaries,
record disconnect reasons and independently verify fresh stream readiness after
restoration before starting its delivery timer. Test replay/retry/ambiguous commit
with a durable COCON outbox before claiming reliable forwarding. Do not fix Mule
infrastructure as a side effect; report any required existing-interface change
to FML development. Then select the actual supported Mule gateway/RF attachment
and original-actor authority contract. The existing production-off gate stays.

## Reproduction and handoff

The `scripts/cocon-mule-field-*.py` files are lab-only screening tools, not a
production connector. Inventory/prepare/start/block/unblock/reset require scoped
root custody; `client` runs unprivileged. Credential issuance keeps the original
CA signer on the bench and Pi keys on their respective Pis. Use a **new** run ID,
fresh reviewed inventory and exact manifest; sealed runs cannot be reissued.
Native common SSO, Gateway READY and private-bot relationship are required before
message tests. Complete every bounded workload and observer collection before
cutoff/destruction; record native lifecycle results separately from network reset.

Reproduce the saved independent verdict without device access:

```sh
python3 scripts/cocon-mule-field-validate.py docs/evidence/cocon-mule-field-test/ad5bc781
```

It intentionally reproduces the Pi 2 recovery **FAIL** and exits 1, not an all-green result.
The evidence uses consistent synthetic aliases for native message IDs and contains
hashes/stages rather than payloads, real user/node mappings or credentials.
