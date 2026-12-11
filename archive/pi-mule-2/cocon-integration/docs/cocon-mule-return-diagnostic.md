# Pi 2 return diagnostic — October 8, 2026

Run `ef729b46` reproduced a **native OTS stream-framing defect** through the
existing bench TLS interface. Production forwarding remains **OFF**. The earlier
run's six lost returns remain a recorded failure; this reproduction identifies
a real loss mechanism but does not prove the exact cause of that historical loss.

Read [the reproducible verdict](evidence/cocon-mule-return-diagnostic/ef729b46/review.json),
[the bench observations](evidence/cocon-mule-return-diagnostic/ef729b46/bench-receipts.json)
and [the Pi observations](evidence/cocon-mule-return-diagnostic/ef729b46/pi2-receipts.json).

## Executed path

Only Pi 2 was changed for this diagnostic. Its disposable EUD used the owned
`10.253.72.2/30` namespace, Pi 2's existing eth0 uplink and native bench
`192.168.8.170:8089`, validating `tak.field`. The unprivileged bench connector
used the same native TAK interface and a private native Fluxer bot DM owned by
a disposable Basic account authenticated through normal common SSO/Gateway READY.
No test messages went to the live community.

An independent process in the existing OTS container copied `cot_parser` ingestion
publications and synthetic-UID `dms` routing publications to two exclusive,
auto-deleted observer queues. It never consumed from a live service queue.
Unrelated messages were discarded in memory; persisted observations contain
synthetic IDs, destinations and payload hashes, not live message bodies or credentials.
The existing service code and container configuration were not altered.

## Results

| Workload | Result |
| --- | --- |
| Atomic baseline | **20/20:** ten each direction, matching native ingestion/routing, destination, connector and native Chat readback |
| Recovery after a 50.088-second Pi 2 transit cut | **20/20:** ten each direction with the same independent chain checks |
| Whole-frame controls | **9/9** complete returns |
| Split message on its own | **9/9** complete returns |
| Complete A plus first 100 bytes of B; remainder of B; separate complete C | **6/9:** A and C arrived in all three repetitions; B never appeared at native ingestion, routing, connector or native Chat |
| Installed reader, isolated mocked receive boundaries | Eight of nine tested partial offsets lose B; the event-boundary offset 20 preserves it |
| Reset | All scoped network, native identity, private Chat identity, process, queue and credential checks passed |

The nine live framing probes generated fresh endpoint-only nonces and matching
hashes. Each write and completion was recorded; whole, split-alone and combined
tests used the same authenticated Pi stream. The receiver did not know expected
payloads. The native observer independently identifies loss **before ingestion**;
the connector's successful posts have independent native Chat readback. This is
a stronger boundary diagnosis than a socket-send result alone.

The 50-second cut retained 100 heartbeat observations and a stable client PID.
The existing TLS stream resumed; this is not proof of fresh-handshake admission
during an outage, durable queuing, expiry or backend failover. No new cross-host
latency SLA is claimed. Delayed cut probes are separate from recovery workloads.

## Native defect and FML handoff

Installed code: `opentakserver/eud_handler/EudHandler.py`, `EudHandler.handle`.
The method splits accumulated text on closing event/auth tags, handles complete
segments and then unconditionally clears the accumulator. A trailing partial
segment is discarded, including after the parse-error path briefly assigns it
back to the accumulator. Subsequent bytes cannot reconstruct the discarded start.

Installed function SHA-256:
`8daafc1f4275004bff94248117d3270bbc45e10e58daac47fa0fd0e3fcf805e1`.
The [bench reset receipt](evidence/cocon-mule-return-diagnostic/ef729b46/bench-reset.json)
records the full installed source hash, offline cases and observer source hash.
The native source is unchanged. Do not replace this with a timing delay or assume
that one application write guarantees one native receive boundary.

Required FML/provider work: retain unconsumed trailing bytes across reads, parse
only complete frames and bound buffering/decoding. Regression coverage should
include complete-plus-partial, several complete frames plus a partial tail,
partial auth tags and UTF-8 split across reads. Validate through the deployed TLS
service and independent ingestion/routing observers before accepting a fix.
This task **did not patch, restart or upgrade OTS** or push an upstream change.
COCON owns its separate connector; Mule infrastructure remains FML development.

COCON's remaining reliability work is a durable outbox with application
acknowledgement, bounded retry, expiry and duplicate handling. The earlier actual
sender-spoof gate remains independent: forwarded XML UID is not original-actor
proof. Neither the healthy recovery nor this diagnosis clears that authorization gate.

## Test-harness defects corrected

The first ordinary return workload stopped at four messages because the client
read `command.json` during a non-atomic producer rewrite and raised
`JSONDecodeError`. That failure is retained as calibration. It differs from the
original run, whose Pi 2 journal does not show a client crash in the loss window.
Do not relabel the original six sends as this new crash.

Command producers now publish a readable temporary file by atomic rename; the
client tolerates transient invalid/missing command files. The exercise fails
when an endpoint has not confirmed a command by its deadline. The lab collector's
misencoded em-dash reply prefix was corrected so native Chat readback is included.
Stream errors now record connection number, error type and buffered length.

NetworkManager cleared the new test veth's address during preparation. The
disposable veth was marked unmanaged and its address restored; physical network
profiles were not changed. The saved harness applies that setting only to its
new, owned link. Removal of the link resets the scoped device state. Early timeout
observations remain calibration, not isolation or delivery acceptance.

Observer startup initially failed because its Podman launcher had too small a
task limit; the successful launch used TasksMax=64 and GOMAXPROCS=2. An initial
fixture-only nft syntax error failed validation before application and was fixed.
The executed client source hashes are recorded separately from final saved tools.
Do not claim that all setup attempts passed or that the complete tool chain is
a production deployment orchestrator.

## Reset, resource limits and retained state

Pi 2's original routes, links, firewall, global/interface sysctls, namespaces,
six container IDs and active FML source state match its captured baseline.
The veth, namespace, owned rules, temporary account and client processes are gone;
IPv4 forwarding is back to zero. Pi 1 was not modified.

The bench connector and the exact observer process stopped. Observer queues
auto-deleted, and the two unused synthetic UID queues were removed. The two native
accounts/certificate rows, temporary Fluxer bot/user and common identity were
removed. Old Chat tokens return 401; fresh admission using both old leaves closes.
Disposable private keys and credential-bearing configuration were destroyed.
Cryptographic leaf expiry is distinct from native account cutoff; this is not
offline field-path CA revocation qualification.

All seven Mule and 35 COCON container IDs and unrelated EUD bindings were
preserved. The owner's native EUD stream remained connected. See the
[Pi reset](evidence/cocon-mule-return-diagnostic/ef729b46/pi2-reset.json) and
[bench reset](evidence/cocon-mule-return-diagnostic/ef729b46/bench-reset.json).
Credential-free protected device audit files/public certificates remain.

Both clients reported LimitAS=134217728 and one task before stopping; the bench
memory peak was 15,446,016 bytes. Pi cgroup MemoryPeak is unavailable because its
memory controller is absent. This was a two-endpoint diagnostic, not a voice or
50-user capacity test. No camera, radio, LoRa, HaLow, WAN, physical AP, roaming or
backend-failover qualification occurred.

Active FML source remains bench `d8c91b16c5715b896c4608d0ffb64591125f44ab`,
Pis `326239026b609693bb10f16291cc8e904094cd64`; prior public-main comparison
`987f6459e9926a88a3aeed32d55ceb2ae2770a54` is recorded in the preceding leg.
No new FML source, DNS, Tailscale grant, radio, permanent listener, physical
network profile, persistent service or required container configuration change.

## Reproduce the evidence verdict

```sh
python3 scripts/cocon-mule-return-validate.py docs/evidence/cocon-mule-return-diagnostic/ef729b46
```

Exit 1 preserves the message-loss readiness blocker. Tests additionally reject
changed native-ingestion hashes and missing native Chat readback. Preserve the
original run's receipts; this follow-up does not rewrite its failed recovery.
