# FTX 2027 verification and backlog

The winter exercise target is two Pi 4 nodes with three independent
paths. Bench access is planned for January 7, 2027. The owner has
reserved approval of reduced configurations and regional settings.
The [acceptance procedure](BEARER-ACCEPTANCE.md) gives the test order.

## 1. Tests completed

### Current acceptance register

These results are `SIMULATED` and belong to separate PR test runs.
No combined software or physical acceptance follows from them.

| PR | Observed result | Remaining evidence |
| --- | --- | --- |
| [#263][mesh-repair] | [48 checks](wan-49961795088.json) passed with synthetic links, including each administrative stop, removal, surviving path and forced return. | Timer, networkd and real radios. |
| [#264][stream-check] | A live browser stream delivered its control message. Removing OUT membership and deactivating an account each produced revocation and closure. | Concurrent routing, existing native streams and handset behavior. |
| [#265][workload-check] | [Smoke](offline-49961487315-ftx-smoke.json), [2](offline-49961487315-clients-2.json), [8](offline-49961487315-clients-8.json) and [16](offline-49961487315-clients-16.json) clients. All 894 expected messages and 894 peer positions observed, nine tile rounds passed. | CPU time and peak memory apply to the load generator only. |
| [#266](https://github.com/homelab-net/FML-MULE/pull/266) | Separate synthetic driver candidates passed renderer checks with one or both paths permitted. | Profile approval, physical identification and join. |
| [#267][standby-check] | A second OTS web API accepted the pre-export participant and certificate after source deactivation. | Shared lab database server. No native takeover proof. A stale snapshot can reintroduce revoked access. |
| [#269][marti-check] | The 8443 roster denied the blocked certificate and accepted the unaffected control after nginx reload. | Existing sessions and phone reconnect after service restart. |
| [#270][consent-check] | Chromium checked cancellation and simulated location denial before and after link recovery. | Handset consent, actual fixes and authorized publication remain open. |

[stop-timeout]: https://github.com/homelab-net/FML-MULE/actions/runs/50028075822/job/154225688608
[primary-test]: ../../../test/ftx-2027-iec/README.md#the-bat0-anchor-and-the-unanchored-control
[refresh-trial]: ../../../test/ftx-2027-iec/README.md#credential-continuity-after-restore-epic-26
[recovery]: DEPLOYMENT-GUIDE.md#when-the-tak-host-is-lost-simulated-only-backlog-b-26
[mesh-repair]: https://github.com/homelab-net/FML-MULE/actions/runs/49961795088/job/154000583129
[stream-check]: https://github.com/homelab-net/FML-MULE/actions/runs/49962070249/job/154002074113
[workload-check]: https://github.com/homelab-net/FML-MULE/actions/runs/49961487315/job/153998061554
[standby-check]: https://github.com/homelab-net/FML-MULE/actions/runs/49964425209/job/154007840500
[marti-check]: https://github.com/homelab-net/FML-MULE/actions/runs/49965614564/job/154012103472
[consent-check]: https://github.com/homelab-net/FML-MULE/actions/runs/49965051077/job/154009754178

The four #265 summaries match checkout
`cf48f1798d5190233d0df7d6bf290832ffaf4262`. Keep the 18 revision 4
findings and V-01 through V-18 open until the original list is available.

### First run on a Raspberry Pi, 2026-12-18

Observed on one Raspberry Pi 4 (8 GB, Debian 13, a card already in use) at
commit `3c04791`, over SSH. No transcript is filed, so this is a bench note and
not `HARDWARE-VERIFIED` evidence; O-1 stays open.

| What | Seen | Not covered |
| --- | --- | --- |
| One-line install (`bootstrap.sh`, downloaded first, then run as root) | Finished and restarted into setup mode; again after a second restart; no failed unit | A fresh image; `curl` piped straight into `sh` |
| Setup Wi-Fi and page | Access point on channel 6; the page answered 200 on the setup address and through an SSH tunnel over the cable, 403 from the home network | A phone; the open Wi-Fi, built later the same day |
| `pytest -q test/unit -k ftx`, on this Pi and a second one | 635 passed, 1 failed, 1 skipped on each; the failure is in section 3, Open | |
| RAK4631 on USB | Silent after a restart on 2.7.15; `usbreset` did not help, 10 s without USB power did, twice. Updated to 2.7.26 over USB, settings kept. After the next restart it answered only once it had restarted itself, about 85 s after boot, while being tested | Whether 2.7.26 cures it; LoRa traffic |
| `ftx_radio.py power-cycle` | The run without `--yes` passed its board checks | The cut itself by this command |
| ALFA AWUS036ACM | Came up as `mt76x2u` at USB 3 speed; at USB 2 speed after a USB power cut, until the next restart | Any mesh link |

Later that day, as reported by the Program Owner, an iPhone made this Pi the
TAK host from the setup page and then signed in to it with the administrator
password. A Wi-Fi scan from another machine showed the new network name. The
phone lost the setup Wi-Fi for two minutes first (18:45 to 18:47), cause not
established. Not checked: the host's logs after the role change, the status
page, a TAK app and an Android phone. O-1 stays open.

### Earlier baseline before the winter rehearsal changes

[Run 49946840789, workload job][load-job] exercised a provisioned OTS lab
inside a network namespace with synthetic clients. The checkout reported
`7c87c695108cd11890df48b91d687854cc463062` (PR #259 test merge).
All four exported summaries match it. Evidence tier: `SIMULATED`.

| Increment | Result | Evidence and remaining acceptance |
| --- | --- | --- |
| 1.1–1.3 | PASS | [38 smoke checks](offline-49946840789-ftx-smoke.json), including isolation before and after smoke. One check reproduces the known duplicate callsign defect. |
| 1.4 | PASS | [2 clients](offline-49946840789-clients-2.json) delivered 6/6, [8 clients](offline-49946840789-clients-8.json) 168/168, [16 clients](offline-49946840789-clients-16.json) 720/720. Three rounds each, no missing or duplicate messages or closed streams. No capacity claim. |
| 1.5 | PASS | Four aggregate collector outputs checked against the checkout. Keep private archives out of repository evidence. |
| 2.1–2.3 | PASS in part | Historical public signup run only. Administrator issuance awaits a new installed run. Handset certificate trust and location remain open. |
| 2.4–2.5 | PASS in part | Anonymous denial, role separation, administrator bootstrap, fresh and existing HTTP session denial, reactivation and login passed in the [job log][load-job]. Active stream revocation and startup exposure remain open. |
| 2.6 | PASS in part | [Private archive restore][restore-job] matched SQL accounts, CA, browser TLS material and administrator file. Verify credential reuse on a separate running standby. |
| 3 | PASS in part | [Browser and native recovery][browser-job] passed before and after interruption. [History][history-job] passed group, direct, peer exclusion, late joiner, sender IN removal, receiver OUT removal and HTTP deactivation checks. The stream and concurrent permission changes need separate evidence. |
| 4 | PASS in part | [PR #260](https://github.com/homelab-net/FML-MULE/pull/260) covers synthetic interface inventory and setup/status behavior. Confirm it on devices. Automatic role selection remains open. |
| 5 | PASS in part | [All 24 checks](wan-49949748263.json) passed with simulated media, including both single-link losses, partition and recovery. [LoRa simulation][lora-job] passed separately. [Administrative shutdown][map-job] failed. Owner demonstration remains open. |

[load-job]: https://github.com/homelab-net/FML-MULE/actions/runs/49946840789/job/153949036027
[browser-job]: https://github.com/homelab-net/FML-MULE/actions/runs/49949748263/job/153959269524
[history-job]: https://github.com/homelab-net/FML-MULE/actions/runs/49953597194/job/153972509301
[restore-job]: https://github.com/homelab-net/FML-MULE/actions/runs/49953231688/job/153971320850
[map-job]: https://github.com/homelab-net/FML-MULE/actions/runs/49943759599/job/153940492980
[lora-job]: https://github.com/homelab-net/FML-MULE/actions/runs/49943759602/job/153938147583

The separate WAN job on the original workload revision failed during
broker startup. After isolating host resolution and fixing the HTTPS
proxy, the [repeat run](https://github.com/homelab-net/FML-MULE/actions/runs/49950148497)
passed both jobs. WAN evidence below uses checkout
`3c4f45ffb2a3149f2b12e81115bb82e86455907b`. The distinct history run
used `8db44a082d9f9cdd24deb4ed7a3140ccc782158e`. Private archive restore used
`f93ce183ea60c6aaf078c29a4c98213f0c5efaaf`.

Keep all 18 original audit findings and V-01 through V-18 open pending
the original revision 4 list. Return to roadmap prioritization after
software acceptance. Physical acceptance stays with the owner.

### Historical implementation notes

The following entries describe their individual increments. The register
above supersedes their pending-test statements where evidence now exists.

Historical smoke counts below describe the checks present at the time of each
run. The Epic 1 regression increment adds a mandatory staged-map check and
records unsuccessful join responses even when they return HTTP 200. Its unit
checks exercise reporting only; a new live lab run is needed to establish
results for the expanded smoke suite. Epic 1.2 extends those primitives with
reusable cohort enrollment, a stream reader retaining partial CoT frames,
and exact chat message matching without discarding duplicates. These are
verification tools, not a capacity or delivery-rate result. Epic 1.3 adds
an isolated single-node offline smoke runner and tests for the isolation
gates. The scenario is pending execution on a provisioned disposable lab;
it does not establish complete FTX disconnected-operation qualification.
Epic 1.4 adds the parameterized native-client chat fan-out workload described
in the laboratory README. Its live execution is pending; neither its client
count nor its observation windows constitute measured node capacity.
Epic 1.5 extends the existing collector with exclusive, owner-only archive
creation and an allowlisted synthetic smoke/workload summary. Raw diagnostic
bundles are not repository evidence. New collector unit cases are written;
full pinned CI and live evidence export remain pending. See
[development handoff](DEVELOPMENT-HANDOFF.md) for continuation and open tests.
Epic 2.1 adds a diagnostic on the existing HTTPS listener to characterize
browser secure context, permission and a consensual single position fix.
No coordinates are read, stored or sent by the page. Renderer and fake
browser tests exercise its wiring and outcomes; actual Android/iOS TLS
trust and location behavior remain UNVERIFIED (FML-AUD-005). Follow the
deployment guide, section 8, before selecting a trust fallback.
Epic 2.2 adds an opt-in hostname-valid browser leaf signed by the existing
OTS CA. Synthetic OpenSSL checks passed locally for issuance, selection,
public root export, key permissions, invalid host, wrong key and repeated
issuance refusal. Actual OTS CA compatibility, nginx selection, restored
pair selection, phone trust installation, GPS and removal remain UNVERIFIED.
No change to the production trust decision or native client credentials.
The [private lab trial](../../../test/ftx-2027-iec/README.md#https-identity-in-the-disposable-lab)
uses the hostname-valid snippet on 8446 and 8443 as well as 443. A
loopback test reproduced acceptance of a trusted wrong-name certificate
and an enrollment redirect before the synthetic client was corrected.
The installed nginx site still selects the native certificate on both
native HTTPS ports. Verify the actual service identities and stop on
warnings. The 8089 lab client expects the separate upstream server name.
The compiled UI trial also checks the visible iTAK settings code.
In local Chromium with synthetic settings, the original pinned layout
clipped the canvas at 320 and 390 CSS pixels and in short landscape
views. Constraining the canvas to its container and viewport restored
decoding in the local layout experiment. Verify the actual phone camera
and app import separately. This gives no ATAK token approval.

December 16 admission change (TBR-SEC-01, exercise only), replaced on
December 19 by joining with an exercise code. Public signup was retired.
Earlier open-join evidence below is historical. Require the legacy POST to
return 410 and administrator issuance of the same name to succeed. Recheck
enrollment, browser login and revocation on the installed stack. Record
separate trusted ATAK and iTAK results and repeat after takeover. These new
installation and handset results remain UNVERIFIED.

Client choice grants no role. Radio onboarding retains its existing
channel trust boundary. Epic 2.4 protects reserved account names and
adds read-only native OTS role and authorization checks to the lab smoke
scenario. New unit cases are written; live authorization, browser event
subscriptions and device association remain unverified.
Epic 2.5 adds an authority-only nginx startup dependency on verified
administrator bootstrap and tests fresh login and existing HTTP session
refusal after synthetic account deactivation. The changes and regression
cases are not yet executed against real services. B-6 remains open until
cold-start exposure is tested; active stream and recovery limitations remain.
Epic 2.6 adds replica regressions for the optional browser certificate and
key, CA, administrator configuration and blocked-account map, including
removal of a standby-only leaf. Tests exercise the existing archive and
certificate-selection paths with substituted SQL commands. The laboratory
README records the outstanding live credential-continuity and stale
snapshot cases. No new recovery architecture or qualification claim.
Epic 3.1 exposes the upstream browser login and map entry through the
participant portal and checks ordinary-user map-state response shape in
lab smoke. External map sources remain until Epic 3.2; browser use is
laboratory-only with WAN disconnected. Live login, map rendering and
socket authorization remain unverified.
Epic 3.2 adds a pinned upstream map source overlay, same-origin HTTPS
manifest/raster ingress and optional prebuilt artifact provisioning on both
nodes. Two source-overlay tests passed locally; the upstream build, real
browser tile requests, WAN-denied behavior and recovery remain unverified.
No alternate map service or runtime package is introduced.
Epic 3.3 adds a disabled-by-default, consented single-fix browser
check-in adapter and UI control. Nineteen pure validation and registration
unit tests passed locally. Actual OTS authorization, parser delivery,
native display and stale browser identity handling remain unverified.
Epics 3.4 and 3.5 share a disabled-by-default live GeoChat adapter.
The browser receives native group and directed messages, lists eligible
device contacts, and requires explicit recipient selection. Authorization
rechecks and a bounded process-local send limiter are implemented.
Native receipt, message persistence, historical replay, revocation races,
real service integration and capacity remain unverified.
Epic 3.6 initial parallel UI slice adds an explicit map-first participant
view with dismissible controls and real socket connection indication.
The iTAK recording is the owner UX reference. Native TAK is primary;
mobile/desktop qualification and complete icon toolbar remain outstanding. The original
PR's verification gates are not waived.
Epic 3.7 adds bounded participant snapshot refresh, source timestamp age
indication, connection and snapshot status, and opt-in chat recovery.
The stale-age threshold is a lab heuristic, not native CoT semantics.
Nonparticipant overlay reconciliation, live recovery, clock skew, session
revocation, authority change and resource usage remain unverified.
The 3.2 alignment revision shares the native XYZ ingress, permits future
logical source catalogs and runtime node-local HTTPS selection, and
separates requestable zoom from installed coverage. Node-local HTTPS
provisioning, peer retrieval and WAN fetch/cache remain open. The shared
snippet passed isolated template substitution, nginx syntax and synthetic
upstream forwarding tests; the revised UI build and full CI are pending.

| Test | Where | Result |
| --- | --- | --- |
| Renderer, map tool, status page unit tests (`test/unit/test_ftx_render.py`, `test_ftx_mbtiles.py`, `test_ftx_status.py`) | Repository `.venv` | Pass (renderer 28; five files with the HaLow HAT tests, 112 passed and 6 skipped where the radio libraries are absent) |
| LoRa gateway unit tests with the radio libraries installed (`test/unit/test_fml_lora_gw.py`) | Separate venv with `tools/requirements-lora.txt` | 66 passed |
| `install.sh --lab` on Ubuntu 24.04 x86_64 | Cloud machine | Exit 0; idempotent across seven runs |
| End to end smoke, `test/ftx-2027-iec/lab_smoke.py` | Same machine, node isolated on its own bridge | 26 of 26 on 2026-12-14, with the setup wizard installed; record in `lab-smoke-2026-12-14.json` |
| Gateway end to end against OpenTAKServer with two simulated `meshtasticd` 2.7.26 radios | Separate verification agent | Phone-style PLI to TAK: pass. TAK chat and PLI to LoRa: pass. Radio position report to TAK marker: pass |
| Adversarial checks: unauthenticated CoT port, port access matrix, tile edge cases, path traversal | Separate verification agent | Found two defects (below, fixed); the rest sound |
| HaLow HAT bundle, `os/ftx-2027-iec/halow-hat/build-bundle.sh` (2026-12-13) | x86_64 cross build | Builds: Morse 6.12.21 kernel (21 min on 4 cores), `morse.ko` and `dot11ah.ko` with version magic `6.12.21-v8-halow+` and the `morse,mm610x-spi` device-tree alias, firmware, overlay; 37 MB bundle. `morse_cli`, `wpa_supplicant_s1g` and `hostapd_s1g` compile with the installer's options (x86 check; the Pi builds them natively). Nothing run on a Pi in this check |
| HaLow from a folder, `install-on-pi.sh --folder` (2026-12-25) | WSL Ubuntu, x86_64: a bundle built again with `patches/0001-spi-wait-for-chip-ready.patch`, the programs built on a Pi, Heltec's board file, and a copy of one node's `config.txt`; the processor name, the library check and the Pi model were stand-ins | `SIMULATED`. All files landed in a copy of the node's folders and `config.txt` came out the same as the node's own. The rebuilt `morse.ko` has the same code section, instruction for instruction, as the patched driver both nodes have run since 2026-12-25. The bundle of 2026-12-18, without the patch, was refused. Not run: any install on a Pi, and `install.sh` with `FML_FTX_HALOW` |
| HaLow HATs on the two Pi 4s, O-15 steps 1 to 5 (2026-12-25) | Both nodes on `e623bd670acdee7356201530f73f6e7d0e274d7b`, Raspberry Pi OS trixie, HC01P V2 cards, bundle 1.17.9 with the driver module rebuilt with `patches/0001-spi-wait-for-chip-ready.patch`; run over SSH by a Claude Code session for the Program Owner | Passed in part. The driver as shipped failed to start the card at random (`ret:-71`); patched and at 20 MHz it started 10 of 10 times and came up by itself after a restart on both nodes. Channel 46, operating class 2, was refused until the mesh profile named `s1g_prim_1mhz_chan_index=0`; then the nodes peered by 802.11s with SAE and 30 of 30 pings crossed HaLow. No signal or throughput figure is given: antenna, separation and orientation were not recorded. The host's supply was under-voltage. Not run: steps 6 to 9, and a link made by the setup page |
| HaLow HATs, O-15 steps 6 and 7 with simulated people (2026-12-25) | Both nodes on `541daa4`, HaLow alone between them (ALFA mesh off, no cable); `onboarding_run.py` and `load_run.py` from a desktop on the second node's Wi-Fi, 5 people; record in `docs/evidence/TBR-RF-02/2026-12-25-lora-deafens-halow-bench.md` | Passed in part. Sign-up, connection, positions and chat over HaLow alone: 33 of 33 checks. MTU 1560 on HaLow drops every full packet (0 of 40 pings of 1,472 bytes); at 1500, 60 of 60. One-hour soak: **failed** with LoRa on 919.875 MHz (21 of 251 deliveries lost); passed with LoRa silent (0 of 716); passed with LoRa on 902.875 MHz (0 of 712) and, on 2026-12-26 with `caab933`, on 906.875 MHz (0 of 716), the installed setting (B-47). With both links up the ALFA link is the one used; the change to it took 7 to 13 s and the change from it about 2 s, with no silence over 0.7 s in 5 switches. The host's supply was under-voltage. Not run: a real phone, step 9, and a link made by the setup page |
| LoRa fallback between the nodes (`INITIAL-CAPABILITY.md` section 5), software digital twin (2026-12-13) | Cloud machine: lab OpenTAKServer, two simulated `meshtasticd` 2.7.26 radios bridged by `socat`, node A's gateway in server mode with its installed certificate, node B's gateway in multicast mode on a separate bridge, a fake phone in its own network namespace, and a TCP listener standing in for the authority | `SIMULATED`, all pass. Standby: phone SA and chat and LoRa traffic dropped (`standby_dropped` 3), nothing reached the server. Authority removed: active 21 s later. Phone SA and GeoChat on the multicast groups reached a TAK server client over LoRa. A server position and All Chat reached the phone on 239.2.3.1 and 224.10.10.1, chat text intact. Authority back: standby 60 s later, and a phone chat sent then did not reach the server. A second cycle repeated it |
| Setup wizard (`os/ftx-2027-iec/ftx_setup.py`), unit tests (2026-12-14) | Repository `.venv` | 53 passed: MGRS against the independent `mgrs` package at 11 points, the 50 mile square, sign-in lockout, sessions and form tokens, the open join page and its throttle, map pulls with removal of the oldest maps only when the card would fill, the root install step, and a client node's resumable, checksum-checked map copy; setup mode, the host and client setup pages, and a two-node join approved by code on the host |
| Setup wizard through nginx on the lab node (2026-12-14) | Cloud machine, after `install.sh --lab` | `SIMULATED`: the administrator's password signs in and a wrong one is refused (401); an MGRS centre plans 608,529 satellite tiles (zoom 10 to 18) and 38,660 topographic (10 to 16); with no internet the pull refuses to start; a user made from the wizard and one from the join page both reach OpenTAKServer. No real map pull: the USGS servers are not reachable from this machine |
| Blocking an account (2026-12-14) | Lab node, real OpenTAKServer 1.8.4 | `SIMULATED`, synthetic clients: an enrolled client's position reaches another client; after **Block** in the wizard (and separately after deactivating and after deleting through the API) the same certificate connects but its positions no longer arrive; after unblocking they do again. A connection open at the moment of blocking kept delivering until it reconnected |
| Host configured from the setup page's files with `install.sh --configure --lab` (2026-12-14) | Lab node, real OpenTAKServer 1.8.4 | `SIMULATED`: exit 0 with no network use; the Wi-Fi and Meshtastic secrets readable by the wizard only; the administrator password changed from the previous one to the chosen one, and the old one refused. Found a defect: OpenTAKServer's password-change email made every change answer HTTP 500 offline after saving it; turned off in `ots_config.py`, then the change succeeded. Smoke 26 of 26 afterwards (two runs; an earlier run straight after the restart reported a failure its record did not keep). Not tested: `--standard` from a fresh image, the setup Wi-Fi, the restart |
| Radio setup, `os/ftx-2027-iec/ftx_radio.py` and the setup page's radios section (2026-12-14) | Lab node; simulated `meshtasticd` 2.7.26 radio (pinned image) behind `socat` as `/dev/serial/by-id/usb-FTX_simulated_radio-if00` | `SIMULATED`: a fresh radio pressed from the setup page took the region (US), LongFast, hop limit 3, role CLIENT, the exercise channel name, its 32-byte key and position precision 32, and read back matching after its restart (12 s). `detect` found the radio, set it up and named it as `lora_device`, which the renderer accepted. The share link built from the configuration decodes to the same channel and region as the radio's own (`Node.getURL`). Found and fixed: sent at once, the settings went out before the radio's admin session key and only the channel was applied. 5 unit tests with the radio library, 4 without. Not tested: a real radio over USB, the phone apps' QR import |
| Blocked account on the Marti API, 8443 (2026-12-14) | Lab node, real OpenTAKServer 1.8.4 and nginx | `SIMULATED`, synthetic clients. Defect found: after **Block**, the account's certificate still got HTTP 200 from `/Marti/api/clientEndPoints` (every participant's callsign), `/Marti/api/missions`, `/Marti/sync/search` and `/Marti/api/version/config`; OpenTAKServer's `verify_client_cert` checks only the CA signature. Fixed: the wizard writes blocked accounts into an nginx map on the client certificate's subject, and 8443 answers 403 for them. After the fix: Block from the wizard gave 403, Unblock 200; a user named `b9.dot` was refused while `b9xdot` was not; smoke 26 of 26. A first try lost a Block to a waiting request from the page view before it; fixed by letting a newer list replace a waiting one |
| Refusing a radio at the gateway, B-18 (2026-12-14) | Repository `.venv` and a venv with the radio library | `SIMULATED`, unit tests only: a refused node's chat, TAK position and radio position all stop at the gateway while another node's chat still goes through; the gateway re-reads the refused list when it changes, ignores malformed lines, and writes only users heard in the last hour; the setup page lists them and asks the root step to refuse or allow one. Not run against simulated or real radios |
| Map pins on port 257, B-20 (2026-12-14) | Cloud machine: the ATAK plugin's own `FountainCodec.java` compiled with a harness; two simulated `meshtasticd` 2.7.26 radios (pinned image) linked by UDP; `test/ftx-2027-iec/pins-twin.py` | `SIMULATED`. The gateway's codec matches the plugin's byte for byte (generator outputs, every block of four transfers, the ack), and the plugin's own decoder reads a pin the gateway sends. Between the radios: a pin in both apps' single-packet forms and a plugin fountain transfer reached the gateway as CoT, the gateway's COMPLETE ack reached the sending radio, and a server pin reached the other radio in both forms; record in `pins-twin-2026-12-14.json`. Found: even with no packet lost, the apps' own block counts fail to decode about 6 to 17 % of the time (500 trials each for 2 to 6 source blocks), so the gateway picks transfer ids whose blocks decode. Not tested: either phone app, a TAK server in the loop, RF |
| Self-repair, B-22 (2026-12-14) | Cloud machine: two simulated `meshtasticd` 2.7.26 radios behind `socat` as `/dev/serial/by-id/usb-FTX_swapA-if00` and `...swapB-if00`; `test/ftx-2027-iec/radio-swap-twin.py` playing systemd's part with a notify socket and the unit's command lines | `SIMULATED`, all 8 steps pass; record in `radio-swap-twin-2026-12-14.json`. Defect found first: with its radio unplugged the gateway kept running and relayed nothing, so systemd never restarted it (the radio library logs the loss and carries on). Now it exits with status 75 at once and logs `radio lost`. With no radio, `ftx_radio.py ensure` refuses the start; a second radio on the stock channel was set up to the exercise channel, named the node's radio and the gateway came back on it (12 s); the gateway sent `READY=1` and kept sending `WATCHDOG=1`. Unit tests: the health check's probes against a TLS server that wants a client certificate, a port that accepts and never answers, an HTTP 404 and a closed port; restart only after three silent runs past start-up; the status page's link checks and their down-since time; the hardware watchdog setting. Not tested: real systemd running the units, a USB radio, the Pi's watchdog, OpenTAKServer actually hanging |
| One-line install from a clean system, B-23 (2026-12-14) | Clean `ubuntu:24.04` container (the lab's supported x86 system; Debian's mirror is not reachable from this machine), `bootstrap.sh` with `FML_FTX_LAB=1` cloning this branch from a local copy | `SIMULATED`: it installed git and Python, cloned, ran the standard install to setup mode with exit 0, and a second run updated and kept the setup Wi-Fi. Then, in the same installed container: the setup page answered on the setup network, **Make this the TAK host** asked the root step, the configure step ran from the installed copy with exit 0, and the smoke test passed 17 of 17 (record in `fresh-install-smoke-2026-12-14.json`). Found on the way, and fixed: `install.sh --standard` needs Python and its YAML reader before anything else, which a minimal image lacks (the bootstrap installs them); the installed copy had no region profiles, and the configure step copied the installed copy onto itself, so either would have stopped every node set up from the page. Container-only adjustments, recorded in the run script: the host name mapped to loopback for RabbitMQ, and the root step's restart replaced by a `--lab` run. Not tested: a Pi, Debian 13, the restart into setup mode, a client joining |
| Boot under systemd, B-2 (2026-12-14) | `ubuntu:24.04` container: the real standard install (not `--lab`, os-release naming Debian 13 for the preflight, a stand-in `systemctl` while installing), then booted with systemd as PID 1 and no network; `/etc/hosts` mapping the host name to 127.0.1.1 as Debian does | `SIMULATED`. Setup mode booted with every TAK service up. Found and fixed: `cot_parser` exited 0 three seconds into boot (RabbitMQ had no `cot_parser` exchange yet; OpenTAKServer declares it as it starts), and `Restart=on-failure` left it dead after every boot; now `Restart=always`, and it restarted and stayed up. Martin looped every 5 s with no maps; it now starts only once a map is installed. Then **Make this the TAK host** on the setup page ran the root step, the configure step and the restart under real systemd; the node came back as the host, the administrator password was replaced, and the smoke test passed 17 of 17 (`systemd-boot-smoke-2026-12-14.json`). The health check timer ran and both probes answered; the hardware watchdog setting read 15 s (the container has no watchdog device). Seen, container only: boot waits 2 minutes for the network because the bridge has no Wi-Fi port to give it a link; on a node, hostapd's port should give it one (owner test O-1 times the boot). Not tested: the LoRa gateway's unit with a radio, hostapd, the HaLow cable, a Pi |
| Direct messages with HaLow down (2026-12-14) | Cloud machine: two simulated `meshtasticd` 2.7.26 radios linked by UDP; node B's gateway code in multicast mode; node A's side sent as its gateway would; the phone played by `test/ftx-2027-iec/dm-twin.py` (an SA naming its own direct port, a TCP listener, a GeoChat reply) | `SIMULATED`, all 10 checks pass (`dm-twin-2026-12-14.json`). Defect found first, by reading the code for the Program Owner's question: node B's gateway gave node A's people the server's endpoint, so a node B phone with no server had nowhere to send a direct reply, and a direct message for one phone went to every phone on the chat group. Now node A's people carry the gateway's direct endpoint; the reply crossed LoRa to node A's radio only, with the phone's own identity; node A's message reached the phone's own port and nothing went to the chat group. The twin fails on the previous gateway. Not tested: a real ATAK or iTAK phone |
| TAK host standby copy and takeover, B-26 (2026-12-15) | Two `ubuntu:24.04` containers from the standard install, configured from files as host and client, services by `lab-up.sh` | `SIMULATED` (`replica-takeover-lab-2026-12-15.json`). The host's copy, written with the real `pg_dump`, was fetched by the client over HTTPS with the replica token and checked against the host's CA; the client restored it, became the host at the host's address and started: the host's administrator password, its user and its CA came across, a phone certificate the host issued connected on 8089, and the user enrolled again. Found and fixed: the fetch refused the host because OpenTAKServer's server certificate names `opentakserver`, not `ots.<domain>` (that historical run checked the CA only, now superseded for standby transfers); the copy's folder was world-writable under a umask of 0. Not tested: systemd, a Pi, the reboot, step-down end to end |
| TAK host takeover decided over LoRa, B-26 (2026-12-15) | Cloud machine: two simulated `meshtasticd` 2.7.26 radios linked by UDP; the gateway's heartbeat code; `ftx_failover.py` deciding on what each side heard, the clock moved forward for the 3-minute wait (`test/ftx-2027-iec/failover-twin.py`) | `SIMULATED`, all 10 checks pass (`failover-twin-2026-12-15.json`): no takeover while HaLow is up, or while the host is still heard on LoRa with HaLow down; none 30 s short of 3 minutes; a takeover after 3 minutes silent on both, takeover number 1; the old host hears the new host's heartbeat and steps down; the new host keeps serving; a handover heartbeat is taken at once. Unit tests cover the rest, each shown to fail without the change. Not tested: real radios, the heartbeat's airtime on air |
| Earlier teardown procedure, `ftx_teardown.py` (2026-12-15) | A used host in an `ubuntu:24.04` container from the standard install, services by `lab-up.sh`; 6 unit tests in the repository `.venv` | `SIMULATED` (`teardown-lab-2026-12-15.json`), 16 of 16: back in setup mode with a new setup Wi-Fi; a new CA, Wi-Fi passphrase and radio channel key; no participant account or device record left; the old administrator password refused and the new one working; the exercise's phone certificate refused on 8089 (unknown CA); the standby copy, takeover number, DHCP leases and web log gone; the map file and the database login kept. Not tested: the systemd stop, the journal vacuum, the restart, an access node |
| Readable after-action record, `ftx_record.py`, B-30 (2026-12-18) | Cloud machine: lab PostgreSQL 16 with the OpenTAKServer 1.8.4 schema and synthetic data; 3 unit tests, and a teardown unit test that the host's teardown deletes the record folders in `/root` and nothing else there | `SIMULATED`: 116 positions and 62 callsigns written as CSV, KML and GeoJSON in a root-only folder, read back as valid files; the query runs in a read-only transaction. Not tested: an exercise database, chat (the lab database has none), a Pi |
| Host clock from phones, `ftx_clock.py`, B-32 (2026-12-18) | Cloud machine: 13 unit tests of the decision with fakes; `chronyc -c tracking` and `chronyc settime` run against chrony 4 with the host's own settings (local stratum 8, manual) under `chronyd -x`, which leaves the machine's clock alone; gateway, setup page, status page and render tests | `SIMULATED`: three agreeing phones step the clock once, then it is left to chrony; one wrong phone, two phones, disagreeing or stale phones, a time before December 2026 and network time all change nothing; the administrator's phone alone sets it. chrony's local mode reports reference ID 7F7F0101 as its manual page says. Not tested: ATAK or iTAK timestamps, a Pi, systemd running the timer |
| TAK host on the Pis' system, `pi-arch.sh` (2026-12-18) | GitHub's arm64 runner (4 cores, 16 GB), Debian 13 container pulled by digest, privileged, no systemd as PID 1. Then a fresh container of the same image with `--network none` | `SIMULATED`: Debian packages, `ftx_freeze.py kit --arch aarch64 --debs`, `install.sh --lab` and the WAN-denied smoke test passed (43 checks); the offline container installed the kit's Debian packages, cloned the bundle, installed from the kit, matched the online `pip freeze` exactly and passed the same smoke test. Found and fixed on the way: the kit downloaded only packages not yet installed, and Debian's Python has no pip, so the kit could not be made on an installed node. Not tested: a Pi, its kernel and boot, `--standard` with systemd, radios |
| Setup pages redesigned (2026-12-19) | Cloud machine: `test_ftx_setup.py`, 157 tests, three new ones shown to fail without the change; pages drawn by WeasyPrint 70 at 390 CSS pixels for review (no JavaScript, no dark mode); `setup_layout.py` in CI with Chromium on three phones, 320 and 768 pixels | `SIMULATED`: the first setup asks one thing per step (Wi-Fi password, host or client, the host's details); the host page puts nodes waiting, a callsign clash and an unset clock in one box at the top, then what is running, then People, Maps, Nodes and Radios with their longer lists and forms folded away, and a More section with the Wi-Fi password. Same forms, field names, checks and sign-in as before. Not checked: VoiceOver or TalkBack, and a real phone on the node's Wi-Fi |
| Freeze kit, `ftx_freeze.py`, B-33 (2026-12-18) | Cloud machine: kit made for x86 and for aarch64; the TAK host's and the gateway's Python packages installed from the x86 kit into new environments under `unshare -n` (no network); 6 unit tests | `SIMULATED`: the offline install's `pip freeze` matched the lab install exactly (189 packages), the four source-only packages built offline once setuptools and wheel were in the kit, `SHA256SUMS` verified, the git bundle cloned; the aarch64 kit downloaded (188 wheels, 4 source packages). Package list: 1,678 components on the lab machine. Not tested: the Debian packages, an install on a Pi, a whole node rebuilt offline |
| A whole node rebuilt offline, B-33 (2026-12-26) | Bench PC, two x86-64 virtual machines on Debian 13. The kit was made with `--debs` on one, at `b0742e5`. The other was a new installation whose network was cut off, with only an SSH way in. The guide's rebuild steps, then a reboot with a simulated Wi-Fi card | `SIMULATED`. 641 of 641 files matched `SHA256SUMS`; the kit was 463 MB; `install.sh --standard` took 36 s and exited 0. After the reboot systemd reported `running` with nothing failed, the setup Wi-Fi was up and the setup page answered 200, still with no internet. Making it showed that the guide's command could not work on a node (BB-107). Not tested: a Pi, its card and kernel, HaLow in the kit, and setting the node up from the wizard afterwards |
| HaLow mesh at boot on batman-adv, B-13 (2026-12-15) | Ubuntu 24.04 VM under QEMU (kernel 6.8, systemd 255): two nodes as network namespaces running the renderer's own files with systemd-networkd, wpa_supplicant and hostapd, five `mac80211_hwsim` radios, a veth pair as the cable; `test/ftx-2027-iec/mesh-hwsim.sh`. A Wi-Fi mesh stands in for HaLow | `SIMULATED` (`mesh-hwsim-2026-12-15.json`), 13 of 13: `bat0` with BATMAN-IV and loop avoidance off; the mesh peer link established and the radio active in `bat0`; `bat0` and the access point in `br0`; a phone on node B's access point reaches the host on node A over the radio mesh alone, and back; with the cable added, no loop and still reachable; with the radio mesh down, reachable over the cable. Defect found and fixed: both nodes' `br0` and `bat0` took one MAC address from the shared machine-id (as two Pis cloned from one card would); now set per node. Finding: networkd added the radio to `bat0` before the mesh joined (O-15 checks the Morse driver) |
| Wi-Fi check, BB-42 (2026-12-19) | Ubuntu 24.04 VM, `mac80211_hwsim`, hostapd 2.10 running an open access point with the control socket the template sets, and a phone stand-in in its own namespace joining with wpa_supplicant (`test/ftx-2027-iec/ap-health-hwsim.sh`); 22 unit test cases, each failing without the change | `SIMULATED` (`ap-health-hwsim-2026-12-19.json`), 8 of 8: the check's verdict matched whether the phone got on, running, with hostapd hung, with the access point disabled in hostapd, and with the radio's interface down. Not tested: a Pi's Broadcom radio or a USB adapter, the restart under systemd, and whether the bench fault of 2026-12-19 is one of these; a radio that reports itself up but sends nothing is not seen |
| A cable is used before a radio, `FML-ADR-092` (2026-12-22) | `mesh-hwsim.sh` on a Debian 13 VM, the mesh on channel 11: a cable is plugged in between two nodes whose radio link is clean, watched for 20 s, then pulled out. Run once with the radios' hop penalty and once with it set to 0 | `SIMULATED` (`mesh-hwsim-2026-12-22-cable-first.json`), all checks passed: both nodes used the cable 10 s after it went in and in 20 of 20 looks after that; the phone reached the host by radio 1 s after it came out. With no penalty a radio was in use in 18 of 20 looks. Not run on a Pi |
| The ALFA link is used before HaLow while it is sound, `FML-ADR-092` (2026-12-25) | `radio-preference.sh`, run twice on a Debian 13 VM: two nodes as network namespaces with two real batman-adv links standing in for the ALFA and HaLow radios, the first made to lose messages, with the penalties `ftx_mesh.py` sets. The nodes sent five mesh messages a second in place of one, so each step could wait for a full scoring window | `SIMULATED` (`radio-preference-2026-12-25.json`). Without the penalties, 10% loss on the ALFA link moved the traffic to HaLow: the ALFA link was used in 0 of 20 looks. With them it was used in 20 of 20 looks with no loss, 20 of 20 at 10%, 20 of 20 at 20%, 19 of 20 at 30%, 16 of 20 at 40% and 0 of 20 at 60%, and in 20 of 20 once the loss had stopped. So the change comes somewhere near 40% loss here. No radio, and real loss comes in bursts: where two Pis change over is not known from this |
| A file over 50 MB waits while HaLow is the only path, `FML-ADR-092` (2026-12-22) | `large-file-path.py` on a Debian 13 VM: two nodes as network namespaces with two batman-adv links standing in for Wi-Fi and HaLow, running the node's own route reading and upload copy with a 10 MB and a 160 MB file | `SIMULATED`, all 5 checks passed: with HaLow alone the small file arrived and the large one waited; when the Wi-Fi dropped part way the large copy stopped, with about 4 MB in all on HaLow; when the Wi-Fi came back it arrived. No radio, and the links were faster than real ones |
| A returning host holds its address back, BB-37 (2026-12-19) | The same VM and `mesh-hwsim.sh`: node A takes the host address through the start-up gate's own code (`ftx_failover.run_gate`, run by `test/ftx-2027-iec/host-gate-hwsim.py`); node B then starts as a returning host with a standby on its list; each node has its own identity. 19 new unit tests, each shown to fail without the change | `SIMULATED` (`mesh-hwsim-2026-12-19-bb37.json`), 22 of 22: the host takes its address only through the gate; the returning host finds it over the mesh on its first question and takes no address, and the phone still reaches the host; the same with node B at the host's own index, as after a takeover. Run with both nodes on the old index-keyed addresses, the returning-host check failed as BB-37 did: no answer in 61 s, and it took the host address. Not tested: a Pi, HaLow, the units' boot order with systemd as PID 1, a phone on the returning host's Wi-Fi (O-22) |
| Join by radio with a join code, B-13 step 4 (2026-12-19) | The same VM and `mesh-hwsim.sh` with a sixth radio: a third node in setup mode with only a mesh radio, running the setup page's own commands (`ftx_setup.radio_join_commands`) for the code the host page shows; 6 unit tests, each shown to fail without the change | `SIMULATED` (`mesh-hwsim-2026-12-19.json`), 18 of 18 in two runs, and again after the radio join took the cable's own steps from the bench fixes (bat0 reused, its address from networkd): the new node's radio reaches an established mesh peer link with the code alone, and it reaches the host from its join address. Found: its first pings failed while batman-adv's link quality was still building, so the check allows 30 s, as a node waiting for approval does. The mesh passphrase of a new exercise is now 16 symbols from 32 (80 bits, against 93 before), so it can be typed; SAE allows online guessing only. Not tested: a HaLow HAT (`wpa_supplicant_s1g`), the ALFA adapter, a real node |
| Both hosts started together, BB-68 (2026-12-22) | Two virtual nodes left as they are after a takeover, both believing they are the host, powered on up to 60 s apart either way; 10 joint starts in two parallel sets, then one more followed by cutting the serving node off | `SIMULATED` (`joint-start-twin-2026-12-22.json`), 10 of 10: the higher takeover number served each time, after 128 to 201 s, and two hosts never served at once; the other node then took over in 295 s. The build before it left neither serving in 2 of 2. Not run on a Pi |
| Fixed mesh address, `bat0anchor` (2026-12-18) | The same VM and `mesh-hwsim.sh`, with a check that `bat0anchor` is `MainIF` on both nodes and stays so with the radio down; the WAN-independent data flow test builds the same anchor by default | `SIMULATED` (`mesh-hwsim-2026-12-18.json`), 16 of 16 in each of 5 runs. The build before it failed the cable fallback in 1 of 3 runs on the same VM. The cable fallback and the `halow stopped` step had the same cause, which `ftx_mesh.py` sets out: the node's originator address followed its first radio, and the peer kept routing to the old one for up to 200 s. Not run on a Pi or a real radio: bearer acceptance D1, D2 and D9 |
| Web front end closed until bootstrap, B-6 (2026-12-21) | Cloud machine: an `ubuntu:24.04` container booted with systemd 255 as PID 1, holding the example host's rendered nginx drop-in and `ftx-ots-bootstrap.service`, the real `ots_bootstrap.py` and nginx, with a stand-in for OpenTAKServer on 127.0.0.1:8081; `test/ftx-2027-iec/bootstrap-cold-boot.sh`, a fresh boot per case | `SIMULATED`, 16 of 16 (`bootstrap-cold-boot-2026-12-21.json`): with the bootstrap failing, nginx stays down, nothing listens on port 80 and starting nginx by hand is refused; with OpenTAKServer failing, the bootstrap never runs and nginx stays down; with the bootstrap succeeding, nginx starts after it and serves; a bootstrap restarted on a running host that then fails stops nginx. Run without the drop-in, 9 of the 16 fail. Scope: OpenTAKServer's own web port is loopback only (`ots_config.py`) and its plain CoT port is off; port 8089 is not behind the gate and needs a client certificate from the exercise CA. Not tested: a Pi, Debian 13, the real OpenTAKServer, the full host site (only nginx's default site served) |
| Mesh supplicant bound to its radio, PR #296 (2026-12-21) | Cloud machine: an `ubuntu:24.04` container booted with systemd 255 as PID 1 and udev, holding the rendered `wpa_supplicant@wmesh0` drop-ins and the device link `install.sh` makes (its own loop lines); a veth named `wmesh0` stands in for the radio and a stand-in for the supplicant; `test/ftx-2027-iec/mesh-device-bind.sh` | `SIMULATED`, 9 of 9 (`mesh-device-bind-2026-12-21.json`): plugged, the supplicant starts by itself; unplugged, it stops and is not restarted in a loop; plugged again, it starts by itself; killed, `Restart=always` starts it again; stopped by hand, it stays stopped; one that outlives its radio is stopped all the same. Without `ftx-device.conf` (today's units) 3 fail: the supplicant runs on after the unplug, as #296 found. Without the device link (#296's `BindsTo=` alone) 3 fail: nothing starts it again when the radio comes back. #296's driver check is not taken: the radios are named by their driver since (`mesh-radio.link`). Container only: systemd tracks devices once re-executed after udev is up. Not tested: a real radio and `wpa_supplicant`, a Pi, Debian 13 |
| Audit fixes (2026-12-14) | Repository `.venv` and a venv with the radio library | Unit tests, each shown to fail without its fix: join requests refused from the Wi-Fi side and accepted from the join range, one per address, approval only by the typed code; setup mode refused off the setup Wi-Fi; the root step refusing to reconfigure a set-up node; a radio fix stamped with its own time, a fix far ahead of the clock ignored, an old one dropped; an access node with internet downloading the host's maps itself and not copying them again, one without copying them; the size and time estimate sampling the whole plan |
| Two people on real ATAK, O-4 in part (2026-12-22) | Two Android 15 emulators with ATAK 5.5.1.8, on the bench PC, connected to the two Pi 4B over their Wi-Fi. `test/ftx-2027-iec/atak_run.py` for joining, seeing each other and chat; the rest by hand | `SIMULATED` phones, real nodes. Found on 2026-12-26: two emulators on one PC share a virtual Wi-Fi, over which ATAK also talks phone to phone, so what one phone saw of the other here does not show that the server carried it. `atak_run.py` now turns that Wi-Fi off. Passed: the person's file, shared from Chrome, connects ATAK, names it and adds both maps; the maps draw down to a 5 m scale; a move, a message, a dropped pin and its new name reach the other phone; `places.zip`, shared the same way, loads all 2,072 places in 11 kinds and nothing shows on the other phone; two starting points appear on both phones and go when taken off the list; after a takeover both reconnect by themselves, 281 s after the cut; a blocked person's phone cannot reconnect and a new account on it works. Not tested: showing and hiding each kind, team points through Data Sync, an ATAK 5.6 or later, a real Android phone |
| WinTAK joins with the person's file, B-36 (2026-12-27) | WinTAK 5.8.0.147 on the bench PC, against a virtual host on the same PC. The account came from the sign-up page. The server address in the file was changed to the PC's own tunnel to that host; nothing else was | Menu, Import Manager, Import Files took the file, though it is a package inside a package. WinTAK's network status turned green and the host's accounts list showed the person as connected. WinTAK kept the callsign it had, so the page says where to set it. Not tested: over the exercise Wi-Fi, a WinTAK that was never opened, chat and maps |
| Real ATAK between the nodes over HaLow alone, O-4 in part (2026-12-26) | The two emulators above with their Wi-Fi off, so that nothing passes between them on the PC. Phone A used pi-mule-1. Phone B used pi-mule-2, where a relay passed TCP 8089 on to the host. The batman-adv table showed `halow0` as the only route. HaLow channel 46, 2 MHz, installed commit `caab933`. No signal figure is given: the distance between the nodes was not measured | `SIMULATED` phones on real nodes. Messages crossed 8 of 8 over HaLow alone, and 0 of 4 with HaLow cut as well (the control). They crossed again within 31 s of HaLow returning. With both links up, cutting either one for 50 s lost no message. A pin and then its new name reached the other phone over HaLow alone. An earlier pass that morning is not counted: the emulators' shared virtual Wi-Fi had carried the messages. Left: real phones |
| Each kind of place on and off in real ATAK, O-4 in part (2026-12-26) | One Android 15 emulator with ATAK 5.5.1.8. `places.zip` as the node hands it out, imported with ATAK's own Import tool. In Overlay Manager, File Overlays, KML, every kind was turned off, then each alone on and off again, and the map's picture compared each time | `SIMULATED` phone. All 11 kinds, 2,072 places: each one showed when on, and the picture was the same as before, pixel for pixel, when off again. With all on again the map differed from the start by 3 pixels of 175,500. Left for O-4: the live map on a phone on node B with HaLow unplugged |
| Live map with the other node out of reach, O-4 in part (2026-12-27) | One Android 15 emulator with ATAK 5.5.1.8, using the topographic live map of pi-mule-2 (two Pi 4B, `77df314`). Areas not opened before were shown with `halow0` off, then with the 5 GHz link off as well, so the host could not be reached. A first try is not counted: ATAK was showing its own internet map | `SIMULATED` phone on real nodes. New tiles drew in both cases, so the node serves the map from its own card. Left for O-4: nothing on emulators; a real Android phone is not planned before the FTX |
| One iPhone overnight, O-5 in part (2026-12-26 to 27) | A real iPhone with iTAK, on pi-mule-2's Wi-Fi, its server connection counted on the node every 15 s | One TAK connection from 23:02 to between 08:10 and 08:18, about 9 hours, and no drop recorded; a drop shorter than 15 s could be missed. It ended when the nodes were updated. Not tested: a takeover with the iPhone on, moving about |
| A radio's own log names what it hears, B-52 (2026-12-28) | Two Pi 4B on `3bd6e5f`, indoors on one bench; pi-mule-2's RAK4631, firmware 2.7.26, with its LoRa program stopped and `debug_log_api_enabled` on for 150 s; pi-mule-1's radio sending as usual | **Soft confirmed** (the Program Owner's word), more tests wanted. 2 of 2 packets were in the log as "Lora RX" lines, marked "encrypted", with the sender, hop count 3 of 3 (so heard directly), noise ratio 6 and 7.25 dB and -46 dBm. The radio handed over the same 2 the usual way. The setting was put back, and role, relaying, slot, power, preset and keys read the same as before. Not tested: a radio that is not ours (none was heard), a busy channel, distance |
| A gateway radio swapped while running, and a remote radio (2026-12-28) | pi-mule-1, a real Pi 4B: its T1000-E unplugged and a RAK4631 on firmware 2.7.15 plugged in, nobody touching the node. The T1000-E then used as a person's own radio, on battery, with a phone by Bluetooth | The gateway found the new radio, checked its settings and was back on TAK 77 s after losing the old one; pi-mule-2 heard its heartbeat 188 s after the last one from the old radio. The T1000-E's own position reached TAK, but as `MESHTASTIC-` with no number: a swapped-in radio does not know the senders yet. Fixed in the gateway (`with_sender`), unit tests only. A text sent from pi-mule-2's radio by hand, with the gateway stopped, was confirmed by the T1000-E in 1.8 s. One bench, one hop. |
| An iPhone off the Wi-Fi on its own radio, O-10 in part (2026-12-28) | A real iPhone with iTAK and the Meshtastic app's own TAK server, Wi-Fi off, a T1000-E by Bluetooth; pi-mule-1 as the host on `3bd6e5f` | iTAK connected to the app; the phone's position reached the TAK server under its own identity; one pin and one chat shared in TAK reached the phone over LoRa. **Every chat from the phone was refused**: the app puts the chat event's own uid and the messageId in the uid field, 133 bytes where 120 were allowed. A fixed copy of the gateway's reader, run by hand on pi-mule-2, read the next one; the sender's identity was then fixed from that packet's shape, unit tests only. **Every pin from the phone was refused** as a person, because the app gives it a contact address (`0.0.0.0:4242:tcp`). A fixed copy on pi-mule-2 read the phone's edited pin with its new note. A radio's own position was sent back over LoRa as six packets; fixed, unit tests only. The phone also showed its own chat a second time, about ten minutes later. Neither node had relayed it, so it came from inside the phone. The Meshtastic app passes a chat on to its other TAK connections, so an old iTAK connection left open would explain it (read in its code, not reproduced). Not tested: these fixes installed, direct messages, any distance |
| Full `tools/lint.sh` | Same machine | Every step passes after the gitleaks allowlist change approved on 2026-12-13 (section 3) |

The 26 smoke checks: default admin password replaced and refused; admin login;
users created; wrong-password enrollment refused (401); two enrollments
succeed; CoT without a client certificate refused; plain port 8088 closed; the
installed gateway certificate accepted; position relayed between two enrolled
clients; All Chat relayed with the sender's name; the duplicate-callsign defect
reproduces; tiles byte-identical to the store for both maps; offline map files
download; map source XML points at the node and is offered as a download
(added 2026-12-14, after the first run showed it opening as text); portal served;
a newcomer makes an account on the open join page and enrolls with it.

Memory with every service running (x86, an upper bound for arm64): about
1.3 GB resident.

## 2. Upstream claims checked independently

A second agent re-read each claim the design rests on, in source at the stated
tags.

| Claim | Verdict |
| --- | --- |
| Meshtastic ATAK plugin 1.1.42 cannot bind Android app 2.7.14 or later | Confirmed in source |
| Android 2.8.5 and Apple 2.7.30 run a local mutual-TLS TAK server on 127.0.0.1:8089 | Confirmed in source; not run on a phone |
| 2.7.x uses V1 on port 72 (PLI and GeoChat only); 2.8.x uses V2 on port 78; 2.7.26 is the latest stable | Confirmed |
| A TAK_TRACKER radio on 2.7.26 sends a usable PLI | **Refuted (simulated):** encoding fails and an empty packet goes out; TAK-role compression fails the same way. CLIENT-role uncompressed packets work |
| Default-channel position clamp; Apple TAK server needs a private primary channel | Confirmed, plus: default position precision 13 gives about 3 km error |
| OpenTAKServer 1.8.4 duplicate callsign drop, default admin password, `issue-certificate` crash | Confirmed and reproduced |
| Martin 2.1.0 configuration keys | Confirmed by running it |
| HaLowLink 2 two-unit bridge, 802.11s beta, 0 to 40 °C (not used: the HATs are the HaLow path since 2026-12-14) | Documented by the vendor; **FCC coverage of the HaLow radio unsettled** |
| USGS tiles public domain; Esri and OpenStreetMap tiles not usable offline | Confirmed from the published terms |

## 3. Defects

### Found by verification and fixed in this branch

| Severity | Defect | Fix |
| --- | --- | --- |
| High | A phone could reconnect and then receive nothing for the rest of that connection while it sent normally: OpenTAKServer 1.8.4 binds a phone's queues only while handling its first event (`handle_cot` runs `parse_device_info` while `self.uid` is unset), and only if its RabbitMQ channel is already open; a first position that arrives sooner skips them. Found by the exercise-day soak, 2026-12-18: after a TAK connection service restart in two CI runs, and for one of 8 phones after a connection cut on a local lab | `patch-ots-position.py` makes a new connection wait up to 10 s for its channel before reading the phone. Unit tests, failing without it. `SIMULATED` |
| High | After RabbitMQ restarted, every phone already connected stayed connected and received nothing until it reconnected: OpenTAKServer 1.8.4's connection handler stops its broker connection and never reconnects (`EudHandler.on_close`, `publish_cot` "RabbitMQ channel is closed"). Found by the exercise-day soak, 2026-12-18: 523 s before every phone saw every other again, and only because the next fault cut the phones | `ftx_heal.py` restarts OpenTAKServer, carried to the connection handler and CoT parser, when RabbitMQ became active after it; the phones reconnect by themselves. Unit tests, each failing without the fix; the soak applies the same rule. `SIMULATED` |
| High | Wrong administrator passwords sent at the same moment were all checked before the first failure was counted, so parallel guessing passed the 10-try limit (setup page security review, 2026-12-18) | A guess still being checked counts against the limit. Unit test: 30 parallel guesses, 10 reach the TAK check. `SIMULATED` |
| Medium | A form posted with a negative length held a setup page worker until the sender closed the connection, and a length that was not a number got no answer at all (security review, 2026-12-18) | The length is read as 0 to 64 KiB. Tests on the HTTP server with the connection left open. `SIMULATED` |
| Low | The setup pages carried no content security policy (security review, 2026-12-18) | `Content-Security-Policy` on every page: nothing loaded from another site, forms post only to the node, no framing. Unit test. Not tested in a browser yet: the phone-size browser pass is next |
| Medium | Participants' TAK certificates lasted OpenTAKServer's default of 10 years, so a blocked account's certificate stayed valid (audit, 2026-12-14 and 2026-12-18) | The host page offers 3 days to no expiration (Program Owner, 2026-12-18), 1 month preselected; `ots_config.py` sets it only after the CA, server and gateway certificates are issued, because OpenTAKServer uses one option for all of them. Unit tests. `SIMULATED`: no phone has enrolled under it |
| High | The TAK host's LoRa heartbeat carried no authentication and went on the participants' channel: anyone with that channel could forge one and make the host step down, or the standby take over (independent audit, 2026-12-18) | The heartbeat goes on the nodes' own channel (`ftx-nodes`, index 1, only on gateway radios) with a 128-bit keyed hash over its fields, the sender and a counter that only grows; the key is derived from `NODES_KEY`, made on the host and handed over with each approved join. Unit tests and the LoRa twin. `SIMULATED`. Left open: every node holds `NODES_KEY`, so a lost node can still forge one; per-node keys would close that. Since 2026-12-21 a forged counter far ahead (up to 2^53) holds the real host's heartbeats off for at most 10 minutes (`HEARTBEAT_AHEAD_S`), not for good (second code hunt, unit tests only) |
| High | When the first radio added to `bat0` dropped, the node took a new batman-adv originator address and its peer kept routing to the old one for up to 200 s. The WAN-independent test failed intermittently at `halow stopped` (#296, #312, #315) and the cable fallback in `mesh-hwsim.sh` in 1 of 3 runs (2026-12-18) | `bat0anchor`, a dummy interface that networkd adds to `bat0` alone; `ftx_mesh.py` adds the cable and radios after it, every 10 s, and puts the anchor back first if it ever is not. `mesh-hwsim-2026-12-18.json`, 5 of 5. `SIMULATED` |
| Critical | The standard install stopped with `gwname: unbound variable` on any node without a radio, so no fresh node reached setup mode (independent audit, 2026-12-14) | The gateway certificate is copied only when a radio exists; the one-line install now runs from a clean system in the lab (section 1) |
| High | After every boot, OpenTAKServer's CoT parser exited cleanly before RabbitMQ had its exchange, and nothing restarted it (systemd boot test, 2026-12-14) | `Restart=always` on its unit; Martin, which looped with no maps, now starts only once a map is installed |
| Critical | The setup page's configure step could not have finished on any node: the installed copy had no region profiles, and the step copied the installed copy onto itself (fresh-install lab run, 2026-12-14) | Region profiles installed; the copy is skipped when the script runs from it |
| Medium | Anyone on the participant Wi-Fi could put fake "node asking to join" entries on the host's list; one approved by mistake would receive the radio key and a node slot (audit) | Join requests only from the HaLow join range, one waiting request per address, origin shown, and a six-digit code the administrator types from the new node's screen; the list shows no codes |
| Medium | The gateway stamped a radio's GPS position with the time it relayed it, so a late or rebroadcast fix looked current (audit; CONOPS section 28) | The marker carries the radio's own fix time when it is sane and goes stale 15 minutes after it; a fix already older than that is dropped |
| Low | The root step would reconfigure a node after setup was finished (audit) | It refuses unless the node is in setup mode |
| Low | A client waiting to join showed its unprotected "Make this the TAK host" button on the HaLow side (audit) | In setup mode the page answers only on the node's own setup Wi-Fi |
| Critical | The gateway's certificate name had hyphens and no matching OpenTAKServer user, so the gateway could not connect | Certificate and user `gw_<node>`; bootstrap creates the user; smoke check added |
| High | Plain CoT port 8088 accepted unauthenticated positions from anyone on the Wi-Fi | That process is no longer installed; TCP streaming turned off; smoke check that 8088 is closed |
| High | No time source on a Pi without a clock | chrony: authority as local source, access nodes follow it; administrator sets the time |
| High | Radio settings that break the TAK path (TAK roles on 2.7.26, precision 13) | Guide prescribes CLIENT role and precision 32; gateway warns below 32; the TAK_TRACKER guess removed; position source labelled from the radio's own report |
| Medium | Admin password shared to access nodes | The wizard excludes the administrator password. New joins give only the standby the token for the archive, which includes administrator credentials. Review earlier grants before reuse. |
| Medium | RabbitMQ reachable from the Wi-Fi | Bound to loopback; confirmed 127.0.0.1 in the lab |
| Medium | Each node advertised only itself as DNS | Every lease names the node and the authority |
| Medium | Map source zoom and format could disagree with the store | Installer refuses a mismatch |
| Medium | A gateway unit test failed with the radio libraries installed | Test fake updated |
| Low | Martin's internal pages public | Denied at nginx |
| Low | 30 s STP delay on every HaLow re-association | Forward delay 4 s |
| Medium | The secret scan flagged a template placeholder (`hostapd.conf`) and the PEM armour text in the lab smoke test; neither holds a credential | Two narrow `.gitleaks.toml` allowlist entries, approved by the Program Owner on 2026-12-13. A literal passphrase or a certificate anywhere else still fails the scan (checked) |

### Open

- Exercise-day soak, 2026-12-18 (`test/ftx-2027-iec/soak.py`, 8 synthetic
  phones). On a local lab with both fixes above, RabbitMQ recovered in 40 s,
  PostgreSQL in 2 s, a cut to every phone in 18 s and OpenTAKServer in 139 s.
  Not explained yet: after the CoT parser was killed, one phone received no
  positions for 242 s and missed four chats sent outside any fault, without
  reconnecting. Investigate before the soak gates a merge; until then a red
  soak is a finding, not a test fault. In CI the same day (#326, 30 minutes,
  8 phones, every fault) all six passed: connection service 18 s, CoT parser
  14 s, OpenTAKServer 10 s, RabbitMQ 26 s, PostgreSQL 14 s, a cut to every
  phone 17 s, and none of 105 chats sent outside a fault was lost. One pass
  does not clear the local loss. No hardware test.

- Phones that stay silent after they reconnect, 2026-12-19. The CI soak on
  #328 failed: after a cut to every phone, one phone heard nobody for the
  rest of the run while it still sent. A local run with only phone cuts
  failed 2 of 4 the same way, and another recovered once after 129 s.
  The first explanation recorded here, that the old connection's clean-up
  removes the new connection's queue bindings, was wrong: the logs show the
  old clean-up about 5 s before the phones reconnected, and the bindings were
  all in place while the phone was silent. What RabbitMQ showed instead: the
  silent phone's channel had one of its two consumers missing, and it came
  back a minute or more later or never. Cause: OpenTAKServer 1.8.4's EUD
  handler binds and starts consuming from the thread that reads the phone,
  while pika's I/O loop runs on another. pika 1.4.4's
  `add_callback_threadsafe`: "This is the only thread-safe method in IOLoop." The
  frames waited until the loop woke for something else, such as a heartbeat.
  Fixed by `ftx_channel.py`, which sends those calls through the loop
  (installed and wrapped in by `patch-ots-position.py`): 8 phone cuts in a row
  then all recovered in 8 to 19 s, every channel back to two consumers within
  5 s (`soak-reconnect-2026-12-19.json`, `SIMULATED`). The 242 s silence after
  the CoT parser kill above may be the same fault; not shown. No hardware test.

- Setup page security review, 2026-12-18. Checked and left as they
  are: sessions, the form token and the cookie (HttpOnly, Secure,
  SameSite=Strict); every page value from TAK, a radio or a request is
  escaped, and account names and radio numbers are checked against a
  fixed pattern first; replica downloads take only two file names and a
  constant-time token. Open, for the Program Owner: the sign-in limit
  was for the whole node, so anyone on the participant Wi-Fi could lock the
  administrator out for 15 minutes with 10 wrong passwords (fixed
  2026-12-21: 10 per address, and a ceiling of 50 for every address
  together, which someone with five or more addresses can still reach;
  `SIMULATED`, by the setup unit tests); the page
  has no sign-out, so a shared phone stays signed in for 12 hours; in
  setup mode the unprotected setup page is plain HTTP, so a website open
  on the same phone could submit its form (the setup Wi-Fi limits who
  can reach it). No hardware test.
- Correction to the review above, after a new node's Wi-Fi became open until
  its password is set (2026-12-18): until then the setup Wi-Fi limits nobody,
  and anyone in range can reach the setup page. While it is open the page
  accepts only a first Wi-Fi password, once. The browser side is HTTPS (nginx
  on 443; plain HTTP only between nginx and the page on loopback). The setup
  mode forms still carry no form token.
- LoRa gateway on a host, found on a Pi 4 on 2026-12-18. After the node became
  the TAK host the gateway restarted at least 45 times with "Resource not
  found: PYTAK_TLS_CLIENT_CERT": its service ran without the `ftx-gw` group, so
  it could not open its own certificate directory. With the groups corrected by
  hand on that Pi it logged `tak connected`. The unit now has the same groups;
  the corrected unit itself has not run on a Pi. The lab did not show the fault.
- Clock of a host without internet, seen on the same Pi. After the restart into
  the host role its clock was 16,032 s (4 h 27 min) slow, until the administrator
  set it from a phone on the setup page. Expect this after any restart with no
  internet. Not fixed: nothing saves the last known time for the next start.
- No SSH over a host's Ethernet port, seen on the same Pi: the port carries
  batman-adv and has no address. Reached over the node's Wi-Fi instead. Whether
  to add an administrator path there is open, for the Program Owner.
- RabbitMQ, found on a Pi 4 on 2026-12-18 and fixed in `install.sh`. The
  fixed installer (`442fe29`) then ran on that Pi with the hand-made settings
  removed first: after its restart `rabbitmqctl` answered and ports 4369, 5672
  and 25672 were on loopback only. A teardown with the fixed installer has not
  been run; one with the same settings made by hand finished. Two faults:
  `rabbitmqctl` could not reach the broker
  (Debian maps the host name to 127.0.1.1, the broker listens on 127.0.0.1), so
  `ftx_teardown.py run` stopped after dropping the database and before deleting
  the keys and records; and the port mapper (TCP 4369) listened on every
  interface. The node name is now `rabbit@localhost`, so an updated node starts
  with an empty broker: messages queued for phones that are away are lost once,
  and the old broker's files stay in `/var/lib/rabbitmq/mnesia`.
- RAK4631 after a Pi restart, bench note 2026-12-18, firmware 2.7.26, one
  Pi 4, three software restarts. Each time the radio was on USB but did not
  answer at about 40, 60 and 80 s of uptime, left USB and came back at 90 to
  91 s, and answered every later try, about every 17 s up to 4 minutes (10, 10
  and 10 tries). No power cycle was needed. The cause is not known. Not tested:
  a cold power-on, and the LoRa gateway service, which was not enabled.
- Open setup Wi-Fi, bench note 2026-12-18, one Pi 4 at `ab7d0ff`, not formal
  evidence. Client: the node's own ALFA in a separate network namespace, over
  the air, both radios on the one node. It joined with no password and got an
  address;
  the page refused a role (409) and short or mismatched passwords (400), took a
  valid one, and the access point restarted as WPA2. An open join and a wrong
  password then failed, the right one worked, and a second password did not
  replace the first. No phone was used. A Windows desktop at 52 % signal
  could not join before or after the password was set; cause not established.
- `test_one_setup_page_makes_a_host_and_a_client_joins_it` fails on a machine
  with a real `mt76x2u` adapter (`MESH_SAE` missing), because the test reads
  the machine's own `/sys`. A fault in the test, not in the setup page. Fixed
  2026-12-18: the test now gets an empty interface list. On a Pi 4 with the
  adapter it failed before the change and the whole file passed after it.
- B-9 and B-16, December 17, `SIMULATED`. The setup HTTP tests cover
  administrator sign-in, session-bound review, cancellation, replay,
  expired forms, a waiting action and an unconfirmed certificate
  blocklist reload. The root-step test substitutes the restart command.
  In the exercise, record the time from blocking to denial, confirm the
  restart and test an already connected phone and an unaffected peer.
  A queued disconnect is not evidence that access ended.

- The initial shutdown failure in job 153940492980 and the first
  repair attempt in job 153995654611 preceded the passing simulated
  [two-sided check][mesh-repair]. Later shutdowns timed out again,
  including [job 154225688608][stop-timeout]. Keep B-24 open.
  The installed change came on 2026-12-18: `bat0anchor` as every node's
  first bat0 member ([the anchor and the unanchored control][primary-test]).
  Confirm automatic repair and D1, D2 and D9 on the bench.
- The [compiled browser run][consent-check] supersedes the earlier
  viewport and proxy errors for its tested configuration.
- Teardown now lists files after stopping writers and checks for
  residual state before setup. The earlier container run predates
  these changes. Repeat on the host and standby, including an archive
  created during shutdown and a refused restart with residual files.
- Verify both nodes run the header-based approval client and host.
  The URL-based poll is retired. Loopback tests in `test_ftx_setup.py`
  cover request logs, redirects and grant handling. Check the installed
  proxy path on the isolated bench and exclude old logs from evidence.
- On the host's Setup page, compare the displayed UTC export time
  against the last account change. Verify receipt independently on
  node 2. The host view alone cannot establish current authorization.
- For B-24 and B-28 check the expected driver row after an adapter
  change. A present interface can have the wrong module. Confirm
  association and per-path traffic independently on both nodes.
- For B-26 the standby now verifies the HTTPS service name against
  the certificate SAN as well as the exercise CA. Prepare the Epic 2.2
  web leaf before the first backup. Check both an address mismatch and
  a successful named transfer. Keep the initial cable join separate.
- On O-11 and O-22, correct the clock forward and backward with
  synthetic clients and an independent stopwatch. Check that neither
  correction changes the silence interval. Confirm a new heartbeat
  after boot and verify planned handover separately. SIMULATED
  (`test_ftx_failover.py`): before the fix, a forward correction
  reported 360 seconds of silence after 90 elapsed. The revised check
  waited for the full interval despite both clock corrections.
- O-11 and O-22, SIMULATED (`test_ftx_replica.py`): manual promotion
  reached restore during interrupted publication. Both paths reached
  restore with the wrong local role or index. The revised checks refuse
  those requests before restore and reject a repeated promotion after
  the role changes. On spare media interrupt a transfer, verify the
  refusal, recover a valid copy and check service state after promotion.
  A cut during restore or reconfiguration remains a separate trial.
- On O-22, check that the returning host fetches a fresh copy after
  stepping down. The public CA is kept for this purpose. Check the
  designated standby and earlier grants before the drill. Filtering
  future joins cannot withdraw an already copied token.
- For O-22, exercise both handover and silence with a mismatched
  takeover number in an isolated lab. Expect the timer to wait.
  Repeat with a matching copy. Check for one active host and test
  permitted and blocked users separately. See the [recovery steps][recovery].
- The [standby test][standby-check] intentionally used a copy taken
  before revocation. The [refresh trial][refresh-trial] compares the
  stale copy with a second export pulled through the setup service.
  The rollback check rejects earlier takeover numbers
  before database changes. It does not establish that the latest account
  changes have arrived. Reconcile changed access before accepting takeover.
- Job 154007840638 failed its initial ping before any fault. Record
  the convergence result separately from the passing restore job.

| Severity | Defect or limit | Effect | Next step |
| --- | --- | --- | --- |
| Medium | Automatic takeover of the TAK host needs a working Meshtastic radio on both the host and node 2 | Without one, the standby never takes over by itself: with no LoRa path a dead host and a broken HaLow link look the same | `ftx_replica.py promote` on the designated standby after verified recovery and independent host checks, B-26 |
| Medium | A takeover can lose changes absent from the last successfully transferred copy. Its age is unbounded by the timers. The old host retains split data in a separate file. | Missing revocations can restore access. Chat, new accounts and uploads can also be lost. | The Program Owner selected the timer defaults on 2026-12-15. Since 2026-12-18 a block or unblock exports a copy at once, the standby checks every 30 s, and each heartbeat names the host's blocklist, so a takeover from an older copy shows red on the new host's status page (unit tests only). Verify the last successful pull and reconcile access before accepting service. |
| High | HaLow starts at boot only once the host's setup page has the channel and operating class from O-15 (HaLow is permitted for the FTX by the Program Owner's 2026-12-18 decision, `owner-decisions.yml`); until then it is started by hand. The boot path is `SIMULATED` with a Wi-Fi mesh standing in; `wpa_supplicant_s1g`, the Morse driver and batman-adv first ran on Morse's kernel on 2026-12-25 (section 1) | A node restarted in the field comes back without HaLow until the channel is set | O-15, then the channel and operating class on the setup page |
| Medium | A client in setup mode asked to join over `eth0` only (`ftx_setup.py` `UPLINK_PORT`), over batman-adv | Since 2026-12-19 it can also join by its mesh radio with the host's join code (`SIMULATED`, `mesh-hwsim-2026-12-19.json`). A client joins over an Ethernet cable between the Pis. The cable is a second mesh path, `SIMULATED` only since the 2026-12-18 fix; do not count on it before bearer acceptance D9 (`DEPLOYMENT-GUIDE.md` section 5) | B-13 step 5, D9 |
| Medium | Automatic startup run under systemd only in an Ubuntu container (B-2, section 1) | Boot on a Pi, with hostapd and a radio, unproven | Owner test O-1 |
| High | 2.7.26 role behaviour known only from the simulated daemon | If wrong, the radio settings in the guide are wrong | Owner test O-3 on one real radio |
| Medium | OpenTAKServer drops a second device reusing a callsign | That person never appears | Unique callsigns, by procedure. Since 2026-12-18 the drop is no longer silent: the patched EUD handler records it (`ftx_callsign.py`), and the host's status and setup pages name the callsign (unit tests; the lab smoke checks the record). Consider an upstream report |
| Low | The authority proxy depends on bootstrap. A failed bootstrap at boot, a failed server and a failed restart on a running host each kept nginx down under systemd in a container (B-6, section 1); not yet seen on a Pi | A failed bootstrap leaves the node's web pages down until it is fixed: closed, not open | Owner test O-1 boots a Pi |
| Medium | Established native streams can outlive an account block. Fresh 8443 requests were checked separately in the [Marti job][marti-check]. | A connected device may still receive traffic. | Use Review disconnection after the blocklist update. Run the isolated listener restart in `marti_smoke.py` (B-9), then verify cutoff and authorized return on both phone platforms using the deployed service. |
| Medium | Phones on a Wi-Fi with no internet may route names over cellular | `ots.<domain>` fails to resolve | Procedure (mobile data off); handset test O-7 |
| Low | ~~Martin's TileJSON advertises 127.0.0.1~~ Fixed 2026-12-30 (B-8) | Only a client that reads TileJSON is affected; ATAK and iTAK use the z/x/y template | Done (B-8) |
| Low | `/oauth/token` on 8446 returns 500 | Cosmetic; enrollment uses `/Marti/api/tls` | None |

### Power interruption (O-11)

SIMULATED on 2026-12-17. In an isolated QEMU guest with kernel
6.8.0-155-generic and a fresh ext4 virtio disk, seed an epoch and account
map, sync, then use `write_epoch` and `write_blocked` with a no-op reload
to advance the epoch and add a synthetic block. Compare orderly unmount
with an immediate unsynced guest reset after both calls return. Remount
in a fresh boot, read both records and check the unmounted disk with
`e2fsck -fn`. At 885739c both changes survived orderly shutdown but both
rolled back on reset despite a clean filesystem check. With file and
directory sync, both survived both cases. Tests in `test_ftx_setup.py`
exercise sync ordering for these records and radio refusals and inject
a storage failure before publication. In a further guest replay including
`write_refused`, the new refusal survived orderly unmount, abrupt reset
and reset inside the reload callback. Only the interrupted reload left
the pending marker after reboot.

A separate B-16 trial used the same guest to sync a pending node
request, approve it and reset immediately after `approve` returned.
At 04c0b12 the node was pending again on restart. With the registry
flush the approved assignment survived. The test read only counts,
without exporting codes or tokens. The setup tests check that the
running host withholds the bundle until both flushes succeed. If the
directory sync fails after rename, disk state is uncertain. Check the
assignment before retrying. A stale standby can still lack the update.

At 38f045f a reset after `configure` returned lost all new inputs. Forcing
the deployment file to disk before a mid-write reset produced a new
deployment with the previous node and secrets. In the revised guest,
reset separately after publishing each of the three files. On remount,
the root apply command completed all three from the private pending
record before reaching a stand-in installer. After the final handoff
the inputs also survived an immediate reset. In a separate systemd 257
guest, starting the path unit with a pending record and no wizard
request launched the apply unit and reached the stand-in once.

In a separate loopback-only QEMU guest, start the rendered authority
wizard as its service user with the role guard. With the local TAK API
offline, c4b5012 blamed the password. The revised wizard returned HTTP
503 without a session. A synthetic API rejection returned 401. Acceptance
redirected to setup with a secure session cookie. Pending, installing and
failed setup markers each refused GET and POST. An unresolved role
prevented startup in a second guest. These SIMULATED checks cover local
HTTP handling. They do not demonstrate phone access during a network loss.

This covers setup input recovery only. The installer changes services
and credentials. After leaving setup mode, an interrupted install
requires inspection. The wizard refuses requests during that interval.

The simulated reset discards guest memory. Keep O-11 open for actual
power banks and cards, installed services and multi-file recovery.

#### Network definitions during installation

SIMULATED, 2026-12-17. The renderer test runs the installer copy loop in
a temporary root. Rejecting nonempty file writes at c4b5012 left the
previous bat0 device and link definitions empty in separate trials.
The installer now flushes each replacement before renaming it and syncs
the directory. Check that a failed write preserves the previous file
and a retry installs the revision. This covers individual networkd
definitions. A failure after rename can leave durability uncertain.
It does not cover a complete configuration change, other installed files
or card behavior during a battery swap. Keep O-11 open.

In three disposable QEMU guests, mount a separate ext4 disk for the
network directory. Seed both rendered bat0 files, sync, then use the
same installer loop with a comment added to each file. Reset the guest
without shutdown at the first replacement. Before rename and just
after rename, both previous files returned on remount in these trials.
After the directory sync, one file had changed and the other retained
its previous contents. Each file matched a complete version. Repeating
the loop installed both revisions on all three disks. No network daemon,
real radio or physical storage was under test.

#### Battery interruption during promotion

SIMULATED, 2026-12-17. In the same guest design use a synthetic host
archive with one changed upload and a changed account blocklist. Run
`promote` with real file restore and stand-ins for SQL, ownership
changes and installer commands. Reset immediately after restore, before
the takeover number write, on entry to configuration or after promotion
returns. Read the files on the next boot. Compare orderly shutdown.

At 875f6c0 both later cuts retained the host role and new takeover
number with an empty upload. The filesystem checks passed. The earlier
cuts retained the previous upload and account list. After flushing
restored files and directories, all five boots retained the new upload
and account list. Both earlier cuts returned as standby with the old
number. Both later cuts and orderly shutdown returned as host with the
next number. These are observations, not a guarantee that role and
number change together. The earlier baseline restore cut also produced
a filesystem clock warning.

In a separate fault injection, force guest writeback with `os.sync()`
at entry to `write_epoch` and reset before it writes. The revised
restore retained both files but the role was authority with the previous
number. The installer had not run. This shows a possible mixed state,
not the frequency of that outcome or which services start on a Pi.
Keep O-22 open and isolate any inconsistent node.

`test_ftx_replica.py` injects flush errors on the upload, CA, settings,
blocklist, registry and upload directory. Each stops before changing
the role or number. Restore may already have changed files and SQL.
Repeat with the installed stack, checking interrupted role changes,
actual authorization and the contents of each restored file.

#### Database permission during interrupted promotion

B-26, O-11 and O-22. The old import committed a temporary grant on
`public.spatial_ref_sys` before loading the database. An abrupt exit
could skip cleanup. Restore now stages the generated SQL in a private
temporary file. One transaction grants INSERT, imports as `ots`, resets
the role and revokes the grant. Allow space for the expanded SQL in
addition to the extracted backup. Database recreation remains outside
this transaction. A failed restore can leave an empty database. Keep
the role hold and reconcile before service starts.

Repeat on a disposable database with an application row and a custom
coordinate system. Check that the application role lacks INSERT on
the spatial reference table. Pause after the grant, after the import
and after revocation, each before commit. Verify the permission from
a second session, stop the disposable server immediately and restart
it. Expect neither the temporary permission nor either new row. Repeat
with a SQL error. On success verify both rows, application ownership
and no remaining INSERT permission. Check that a failed script export
never starts the import in `test_ftx_replica.py`.

These checks cover database interruption only. Repeat the battery
trial with the installed stack, realistic data volume and recovery
timing before accepting O-22.

#### Role reconciliation before service starts

O-11 and O-22, Program Owner decision on 2026-12-17. Hold automatic
takeover and host service until the role, number and running configuration
are reconciled. This is separate from standby radio transfer recovery.

B-22 and B-26 share the node record. In the SIMULATED promotion test in
`test/unit/test_ftx_replica.py`, replacing the gateway radio during restore
lost its new name when the earlier standby record became the host.
Both writers now lock the configuration directory for the record update.
The role writer reads the current selection under that lock. Test the
same overlap during O-21 and O-22 and check delivery after the role change.

SIMULATED on systemd 257, kernel 6.8.0-155-generic, one ext4 virtual
disk, three boots. With the startup drop-in on host and timer service
stand-ins, force a reset with the host role and old number. Both starts
failed on the next boot. Stage a consistent role and number in the fixture,
write the rendered manifest, sync and run the installer's installed-role
check. Both still refused on that boot. Reset again. Both refused a wrong
IPv4 address on the virtual bridge and started with the expected address.
An earlier fixture omitted the installer sync and rebooted with an empty
manifest. Both starts stayed on hold.

The test substituted the installer and service bodies. It did not measure
Pi boot ordering, SQL recovery, availability, or physical network fencing.
Repeat with actual services on both nodes, including unavailable bridge,
stale settings, loss during step-down and a returning host. Check that
no held node serves clients or initiates a takeover. See the
[operator procedure][recovery].

#### Battery interruption during a standby pull

B-18 and B-26, 2026-12-17, SIMULATED. An ext4 guest with synthetic
archives reproduced a new archive paired with the old manifest after a
cut between replacements. A first repair reconciled the archive but
could leave the fallback radio list one update behind. The revised
standby persists a pending archive before the manifest. Promotion and
publication use the same lock. The manifest digest selects the bytes
to retain after interruption. No older manifest is substituted.

In separate reset trials, a cut before the manifest commit recovered
the first archive and its single refusal. Cuts after the manifest and
after archive replacement recovered the second archive and both refusals.
The acknowledged transfer survived an immediate reset. In Debian
systemd 257 the rendered standby pre-start command permitted an ordinary
start despite unrelated backup damage, stopped startup on an interrupted
damaged copy and allowed a verified repair. The main service was a
stand-in. The Program Owner chose to pause standby gateway startup only
for unresolved interruptions. Timer tests reproduced both silence and
planned takeover during an unresolved transfer before the guard. The
timer now waits, clears the observed IP outage and rechecks the marker
under the promotion lock. Verify radio startup, heartbeat return,
freshness and access on physical nodes. An offline copy can still lack
changes made at the host.

## 4. Upstream compatibility limits

- Positions and GeoChat only over LoRa (2.7.x `TAKPacket` V1). Markers, routes,
  files and receipts do not cross LoRa.
- Relay radios on 2.7.26 repeat TAK packets in the default rebroadcast mode,
  but switching a radio to ROUTER sets "core port numbers only", which drops
  them (`src/mesh/NodeDB.cpp` `installRoleDefaults`; `src/mesh/Router.cpp`
  `shouldIgnoreNonstandardPorts`). REPEATER is deprecated and becomes CLIENT
  (`src/modules/AdminModule.cpp`). Hop limit default 3, maximum 7
  (`src/mesh/MeshTypes.h`).
- LoRa airtime: about 0.7, 1.0 and 1.3 s for 60, 100 and 140 byte packets at
  US LongFast (SF11, 250 kHz, CR 4/5, 16-symbol preamble, standard LoRa
  time-on-air formula); about 0.3 s for 100 bytes at MediumFast. The firmware
  holds back some sends above 40 % channel use (`src/airtime.h`).
- One firmware line for every radio. 2.8.x (alpha) cannot exchange compressed
  TAK traffic with 2.7.x.
- TAK and TAK_TRACKER device roles unusable on 2.7.23 to 2.7.26.
- iTAK: no radio support; MBTiles import undocumented.
- The Meshtastic ATAK plugin binds only to Android apps older than 2.7.14; the
  apps' built-in TAK servers replace it for positions and chat. Map pins from
  Android depend on the plugin until owner test O-20 says otherwise.
- OpenTAKServer: unique callsigns; user names without hyphens; serves no tiles.
- Heltec HT-HC01P HAT: no Raspberry Pi OS driver from Heltec; Morse's
  out-of-tree driver on Morse's patched Pi 4 kernel only, untried on trixie by
  anyone published; SPI start-up failures ("CMD63") reported on a Pi 4. FCC
  coverage of the HC01P V2 card to be checked on its label.

## 5. Hardware procurement

### Mandatory for the exercise

| Item | Quantity | Approximate cost (2026-12-13) |
| --- | --- | --- |
| Heltec HT-HC01P HAT with HC01P V2 card and antenna | 2 | Already owned (HaLow between the nodes) |
| Raspberry Pi 4 with official 5 V 3 A supply; 8 GB for the authority | 2 | Already owned, or the N150 for testing without HaLow. Pi 4, because the HAT kernel is built for it |
| Short Ethernet patch cable | 1 | To join a client to the host during setup, until B-13; removed before HaLow starts |
| microSD or SSD, 32 GB or more | 2 | |
| Meshtastic radio with USB for the gateway | 1 | If not already owned |
| Second USB Meshtastic radio, for node B's gateway | 1 | Bought by the Program Owner on 2026-12-15: RAKwireless WisBlock Mini Meshtastic Starter Kit, US915 (RAK19003 base, RAK4631 core: nRF52840 with an SX1262 radio, USB-C, IPEX LoRa antenna and a dipole with an IPEX-to-SMA adapter; sold preflashed with Meshtastic, version not stated by the seller). Flash it to 2.7.26 like every other radio before use. It gives node B the radio that the LoRa fallback (B-14), the host takeover (B-26) and owner tests O-16, O-17 and O-22 need |
| Meshtastic radios for participants or trackers, GPS-equipped as wanted | As many as fielded | Owned devices first |

### The required Wi-Fi path between nodes (B-24)

The two ALFA AWUS036ACM adapters already owned, inside the case, with their
antennas outside. Specification only; nothing is ordered.

| Item | Quantity | Specification |
| --- | --- | --- |
| Bulkhead extension pigtail | 4 (two per adapter) | RP-SMA male (plugs into the adapter, whose antenna connector is RP-SMA female per its datasheet) to RP-SMA female bulkhead (the stock antennas screw onto it), on LMR-100A coax, about 30 cm |
| O-ring or gasket on each bulkhead, nut inside | 4 | Bought with the bulkhead; silicone sealant around the nut inside as well. Drill to the hole size the bulkhead's own datasheet gives |
| Dust caps for the bulkheads | 4 | For a node fielded without its Wi-Fi mesh antennas |

Loss: LMR-100A is rated 130.6 dB/100 m at 2.5 GHz and 210.3 dB/100 m at 5.8
GHz (Times Microwave datasheet), so 30 cm costs about 0.4 dB and 0.6 dB, plus a
little at each connector pair. RG316, the other common thin cable, is rated
190 dB/100 m already at 3 GHz (Fairview datasheet), worse at 5 GHz. Keep the
stock 5 dBi antennas: a higher-gain antenna on the bulkhead changes the radiated
power the adapter was certified with (`REGULATORY.md`). Owner test with the
link: the link's RSSI and throughput with and without the pigtails, recorded
with the configuration `docs/evidence/README.md` asks for.

### Recommended

| Item | Why |
| --- | --- |
| One or more relay Meshtastic radios with batteries | To extend LoRa range between the nodes and the teams |
| ~~DS3231 RTC module for the authority~~ | Not bought: the host takes its time from phones instead (Program Owner, 2026-12-18; `ftx_clock.py`) |
| Insulated enclosures | Pis are rated to 0 °C at best |
| A powered USB hub or short USB cable for the gateway radio | Stable serial connection |

### HaLow HATs already owned: the HaLow path for the exercise

The Program Owner already holds two Heltec HT-HC01P Raspberry Pi HATs with
HC01P V2 HaLow cards (902-928 MHz, 27 dBm) and U.FL-to-SMA whip antennas.
Checked on 2026-12-13 from public sources by a research agent; nothing was run:

| Question | Finding | Source |
| --- | --- | --- |
| Radio | Morse Micro MM6108 on the Pi's SPI bus; the mini PCIe edge connector carries SPI, not PCIe | Heltec wiki (HC01P); Heltec's Pi 4 image is named `rpi4-HT-HC01P-V2-SPI`; Morse staff on the Morse community forum |
| Software Heltec ships | An OpenWrt 23.05 image (Morse 2.8.5) for Raspberry Pi 1 to 4. No Raspberry Pi OS image, no packaged driver, no Pi 5 build | Heltec download site and quick start |
| Driver on Raspberry Pi OS | Out-of-tree `morse_driver`; Morse staff say kernel patching "was required as of our 1.15.3 release". The community build guide targets Bookworm; no published guide or success report for trixie was found, and one trixie build failed to compile | Morse community build thread, pages 1 and 2 (to 2026-08-14) |
| Modes | Heltec's image offers AP, STA, mesh gate and mesh point. A layer 2 bridge (AP and STA in WDS mode) is how Morse's OpenWrt does it; Heltec does not document it | Heltec quick start; Morse forum |
| FCC | Grant 2A2GJ-HT-HC01 ("WiFi HaLow Module", 903.5-926.5 MHz, single modular approval, antenna up to 2.5 dBi). Whether it covers the HC01P V2 card is **not confirmed**; the supplied whip's gain is not published | fccid.io record; model-difference letter not readable from here |
| Temperature and power | Related Heltec datasheets give -40 to 85 °C; about 400 mA at 5 V for the amplifier at 27 dBm on the HC01 V2. The HAT draws from the Pi; its supply rail is not documented | Heltec HC01 V2 datasheet |
| Reported problems | SPI start-up failures on a Pi 4 with this card ("CMD63"), driver crashes under load on OpenWrt | Morse community forum |

Routes checked on 2026-12-13 (a second research pass, sources in the
Morse Micro GitHub repositories and community forum):

| Route | Finding | Effort | Risk |
| --- | --- | --- | --- |
| Docker on Raspberry Pi OS | A container runs on the host's kernel. The driver needs Morse's patches in the kernel itself, including `drivers/spi/spi.c` (Morse `rpi-linux` commit 74f17ce), so a container cannot supply it. It can serve as a build environment | None as a driver route | |
| Spare Pi 4s as bridges | Heltec's OpenWrt image, or Morse's own `mm6108-ekh01-spi` image with Heltec's V2 board file, on two extra Pi 4s wired to the MULE nodes' Ethernet. Morse OpenWrt bridges an AP and a four-address client into one LAN. The MULE software is unchanged | 1 to 2 sessions | Medium: start-up SPI failures reported on Heltec's image |
| **Morse kernel on trixie, on the MULE Pis** (chosen) | Morse's patched Raspberry Pi kernel (6.12.21) booted beside the stock one on trixie, with the matching driver, `wpa_supplicant_s1g`, `hostapd_s1g`, `morse_cli`, the SPI overlay (same pins as Morse's EKH01 kit) and Heltec's board file. Links by 802.11s, which a community user ran on Raspberry Pi OS; no published trixie success; Morse staff advise OpenWrt for an access point, which this route does not use | 3 to 5 sessions | Medium to high |
| OpenWrt as host, MULE services in Docker | Docker is not in Morse's Pi 4 build and add-on kernel modules must match its exact kernel, so it means building Morse OpenWrt from source with Docker enabled, then containerising the whole stack | 4 to 6 sessions | High: leaves the program's Debian install path |
| Older Raspberry Pi OS (bookworm) | Where the community guide works, but the installer supports trixie only | As the trixie route, plus installer work | Medium to high |

The Program Owner ruled out extra hardware on 2026-12-13, so the HATs go on the
MULE Pis by the Morse kernel route, kept optional and reversible in
`os/ftx-2027-iec/halow-hat/`: Morse release 1.17.9 (the set reported working
with Heltec's V2 board file), Morse's Raspberry Pi 6.12.21 kernel installed
beside the stock kernel, and an 802.11s link as the production design has it
(`FML-ADR-062`). On 2026-12-14 the Program Owner confirmed the HATs are the
HaLow path for the exercise and HaLowLink 2 units will not be bought. Owner
test O-15 is the go or no-go; if it fails, the nodes fall back to LoRa
between them (positions and chat, B-14) or the 5 GHz link (B-24). FCC coverage
of the HC01P V2 card remains open (grant 2A2GJ-HT-HC01 names model HT-HC01).

### If the HATs fail O-15: options for the Program Owner

Not decided: the Program Owner picks after O-15 (audit gap, 2026-12-14). The
LoRa fallback in option 1 runs under every other option too, whenever both
nodes have a Meshtastic radio.

| Option | What crosses between the nodes | Cost and work | Risk and limits |
| --- | --- | --- | --- |
| 1. LoRa only between the nodes (B-14, built) | Positions, one per person every 1 to 10 minutes by how many share the air (120 s for 10 phones); All Chat; direct chats; map pins. Not files, maps or enrollment | Nothing to buy; owner tests O-16 and O-17 | Node 2's phones never reach the TAK server, only the gateway's mesh relay; with no standby copy there is no automatic takeover. ATAK and iTAK behaviour not known yet (O-16 to O-19) |
| 2. 5 GHz link on the two ALFA adapters owned (B-24) | Everything: TAK, maps, enrollment, the standby copy | 2 to 3 sessions plus bench; four pigtails and bulkheads only if the antennas go outside the case (section 5) | Much shorter range than HaLow, needs near line of sight; run between two Pis on 2026-10-11 (`docs/evidence/TBR-RF-01/`) |
| 3. One node only | Nothing: everyone uses the host's Wi-Fi; people beyond it use their own radios over LoRa through the host's gateway (positions, chat, pins B-20) | Nothing to buy, no new work | Coverage is one Wi-Fi plus LoRa; no standby node |
| 4. The HATs as separate bridges | Everything, as with HaLow | Heltec's OpenWrt image on two more Pi 4s wired to the nodes' Ethernet (route table above); two more Pi 4s if not owned; 1 to 2 sessions | Medium: start-up SPI failures reported on Heltec's image. Helps only if O-15 failed on the Morse kernel route, not on the radios |
| 5. Fix forward on the Morse kernel route | Everything, as planned | Unknown: depends on what O-15 shows | May not converge before the exercise |
| 6. Two HaLowLink 2 units | Everything | About $260 for two at the 2026-12-13 price, plus supplies | Ruled out by the Program Owner on 2026-12-14 (no new hardware); listed only as the earlier plan |

## 6. Owner-executed verification

Each produces a dated evidence note under `docs/evidence/` before any claim is
upgraded to `HARDWARE-VERIFIED`. After each test, run
`sudo python3 /opt/fml-ftx/repo/os/ftx-2027-iec/ftx_collect.py --since 2h` on
every node and send back the files it names: the node's version, settings,
service states, logs and network and mesh state in one file each, with secrets,
callsigns, uids and phones' MAC addresses and host names taken out (lab run
in a container, 2026-12-15; unit tests in `test/unit/test_ftx_collect.py`).
Also send the antenna, separation,
orientation and power where the test asks for them, which no log holds.
The [validation test](VALIDATION-TEST.md) of the final sprint puts these tests in order, in
parts B to G, with `test/ftx-2027-iec/validate.py` to check the nodes and record each result.

| ID | Test | Pass condition |
| --- | --- | --- |
| O-1 | Run the one-line install (DEPLOYMENT-GUIDE.md Quick start) on a Pi from a fresh image; set it up as the host on the setup page; reboot with no internet | It restarts into setup mode with the setup Wi-Fi's name printed; that Wi-Fi is open, takes a password on the page and comes back locked; the host keeps that password; after the setup page, the status page is all green with no internet |
| O-2 | Not planned: two HaLowLink 2 units between the nodes. Replaced by O-15 (Program Owner, 2026-12-14) | |
| O-3 | One radio on 2.7.26: TAK_TRACKER role, then CLIENT role, watched by a second radio and the gateway. The two gateway radios, node A's and the RAK4631 bought for node B, can serve as the pair. Also record each radio's serial name under `/dev/serial/by-id/` and that the node's gateway finds it with no file edited | Confirms or refutes the empty-packet finding; both radios found by the node |
| O-4 | ATAK phone: enroll, position, All Chat, live map source from the portal (shared to ATAK from Chrome's Downloads), offline map file import | Works with no internet; the live map loads on a phone on each node, and still loads on node B with HaLow unplugged. Run on emulators with real ATAK (Program Owner, 2026-12-26: "Keep using the sims for android"); the result stays `SIMULATED` |
| O-5 | iPhone with iTAK: enroll, position, All Chat, map source and offline download | Works with no internet |
| O-6 | iTAK opens an `.mbtiles` file directly | Recorded either way |
| O-7 | Android and iOS with mobile data on and off on the MULE Wi-Fi | Names resolve; the phone stays on the Wi-Fi |
| O-8 | Meshtastic app message on the deployment channel to TAK chat, and back | Both directions, sender shown |
| O-9 | GPS tracker on CLIENT or TRACKER role | `MESHTASTIC-<id>` marker within a few metres of truth |
| O-10 | Phone's own Meshtastic TAK server with ATAK and iTAK, out of Wi-Fi range | Position and chat over LoRa only |
| O-11 | [USB-C unplug, depletion and battery swap](DEPLOYMENT-GUIDE.md#battery-swap-trial) on both roles | Automatic boot, confirmed state retained, clock checked, access enforced, single authority and fresh delivery. Physical trial open. |
| O-12 | Cold soak of a node with its HaLow HAT at exercise temperature | Link and services stay up for the planned period |
| O-13 | A relay radio between two radios out of each other's range: CLIENT role, then ROUTER with rebroadcast mode set back to All | TAK positions and chat cross in both cases; with ROUTER left at its default, they do not |
| O-14 | Not planned: three HaLowLink 2 units. On the HAT path a relay is a third node with a HAT (DEPLOYMENT-GUIDE.md section 5) | |
| O-15 | Heltec HATs on the two MULE Pi 4s with the optional HaLow kernel bundle: the bench test in `os/ftx-2027-iec/halow-hat/README.md` (driver loads, interface appears, the two nodes link by 802.11s, the link joins `bat0`, a phone on node B enrolls with node A, one-hour soak). Also record: `readlink /sys/class/net/wlan1/device/driver/module` (the setup page expects `morse`), whether the driver accepts MTU 1560 on `wlan1`, and whether the mesh still forms when networkd adds `wlan1` to `bat0` before `wpa_supplicant_s1g` has joined, as it did on `mac80211_hwsim`. Record antenna, separation, orientation and power first (`docs/evidence/README.md`). Steps 1 to 5 passed on 2026-12-25, and steps 6 and 7 were run with simulated people (section 1). The driver accepts MTU 1560 and then drops full packets, so HaLow has 1500. Open: step 6 with a real phone, step 9, and the record of antennas and distance | Every step passes. It decides whether HaLow is in the exercise at all, so it comes first after O-1 |
| O-16 | LoRa fallback with two radios on the bench: node A and node B each with a radio, both IP paths up, then isolate both IP paths, then restore them. Watch `journalctl -u ftx-lora-gw` on node B | Node B logs `"failover"` with `"relaying": true` about 30 s after isolation and `false` about 60 s after recovery; nothing is relayed twice with IP available. **Bench result, 2026-12-26** (two Pi 4B on `6eceb77`, indoors; the phones simulated): both IP links cut for 6 minutes, then for 170 s. Relaying began 43 s after each cut and ended 59 s and 54 s after the links were started again. Positions from the host's side, and All Chat each way, crossed once each. Nothing sent before or after was relayed, and the standby did not take over |
| O-17 | O-16 with an ATAK phone on each node, mesh SA left at its default, then a relay radio in between with the two nodes out of each other's LoRa range. With a second phone on node B, send a direct chat each way between the node A phone and one node B phone | With both IP paths down: the node A phone sees the node B phone move and All Chat crosses both ways; each direct chat arrives, and the reply from node B reaches node A; the second node B phone does not show the direct chat; the node B phone reconnects to the server on its own after failback |
| O-18 | Capture ATAK's mesh traffic on node B's Wi-Fi (`tcpdump -i br0 -X udp port 6969 or udp port 17012`) | Record whether it is XML (`<event`) or TAK protocol version 1 (first byte `0xbf`); if the latter, the gateway counts it as `multicast_protobuf` and B-15 is needed |
| O-19 | O-17 with iTAK on node B, and with each phone's screen off for five minutes | Record whether iTAK sends and receives mesh SA and chat, and whether a sleeping phone still receives |
| O-22 | TAK host takeover on the two Pis, each with its radio, a phone enrolled on the host: confirm a successful pull of the current host export and reconcile access, then (1) interrupt HaLow alone for 5 minutes, verify Alfa, then restore HaLow, (2) power the host off, (3) power it back on, (4) confirm a new pull by the returning standby before **Hand over now** on the new host's setup page. Watch `journalctl -u ftx-failover` on both, and `journalctl -u ftx-host-gate` on the returning host | (1) no takeover, Alfa carries chat and LoRa relay stays idle; (2) node 2 is the host within about 5 minutes (3 silent, about 1 to restart, up to 1 for its start-up check) and the phone reconnects with no change; (3) the old host's start-up gate finds the new host within a minute and takes no address (BB-37): the phone stays connected, one host answers at the address, and the old host saves a split file and becomes the standby; (4) the takeover goes back at once |
| O-21 | Self-repair on the node: `wdctl` and `systemctl show -p RuntimeWatchdogUSec` after a reboot; then restart the node three times and note whether the radio answers each time; then unplug the gateway's radio for a minute and plug it back; then plug a second radio, factory channel, in its place; then `sudo kill -STOP` the gateway's process | `wdctl` names a hardware watchdog and the value reads 15 s; the gateway logs `radio lost` and comes back on the same radio, then on the second radio set to the exercise channel; the stopped gateway is restarted within about a minute (watchdog 35 s, then 10 s to end it and 10 s before the start, BB-121) |
| O-20 | Map pins over LoRa with each app off the Wi-Fi: an iPhone (Meshtastic app 2.7.x and iTAK) and an Android phone (ATAK with the Meshtastic plugin 1.1.42 or later), each with its own radio on the deployment channel. Drop a spot-map pin on each and share it; share one from a phone on the Wi-Fi. Then change each pin's note and share it again | Each pin reaches the server and the others; the gateway log shows `tak->lora` with `kind: cot` and `lora->tak` for the phones' pins; no sending app reports a failed transfer; each edit replaces the first pin |
| O-23 | Stretch goal: voice in ATAK on one Android phone, with a Mumble server on a PC ([VOICE-BENCH.md](VOICE-BENCH.md)). No node or radio needed | The two devices hear each other, then do so again after one imported file with nothing typed. It decides the login design for B-44. The exercise does not wait for it |
| O-24 | Stretch goal: places on the map, on an Android phone (ATAK) and an iPhone (iTAK), with no internet, at a made-up area. Seen in iTAK on 2026-12-22 with packages made off the node, two of them by the node's own code: each kind has its own switch under Layers, Packages, 1,613 places loaded, and a note was kept after a restart but, on a connected phone, was not sent by iTAK. **Do first, with invented places and a server nobody else uses and with no LoRa gateway:** connect two phones, import on one and touch nothing; if dots appear on the other, stop. Then on iTAK: what importing the same package, and a changed one, does to a note and to a removed place; whether a marker that is edited and sent shows its note on the same dot on the other phone, also after that phone was offline; a package from a node's own page. Then Data Sync: make a mission on one phone, join it on the other, add an imported place with a note, and see whether it shows on a phone without that kind, also after that phone was offline. Then: a kind's package in ATAK, and in WinTAK if there is one; `places.zip` in ATAK; show and hide each kind on both; import again after a change; remove a kind and change the area; open a layer of about 6,000 places | Each kind is one switch; a second import replaces the first; an import sends nothing to other phones; the largest layer stays usable; what stays behind on the phone is recorded. If this has not passed by the rehearsal, every kind stays unticked. The exercise does not wait for it |
| O-25 | Stretch goal: team points on a real iPhone, by `TEAM-POINTS-BENCH.md`: a channel as the switch, joining a mission, what an update shows, and how many taps sharing a new pin takes | Turning the channel off hides only the team's points and leaves imported layers, positions and chat alone. If it has not passed by 2027-01-16, nothing more of B-45 is built for the exercise. The exercise does not wait for it |
| O-26 | Outdoor range walk with the two nodes: the ALFA link on 5 GHz channel 36, the same link on 2.4 GHz at 20 MHz width, and HaLow. At each distance record throughput, loss and signal with the configuration `docs/evidence/README.md` asks for, and the phones' Wi-Fi channel. Added 2026-12-25, when 2.4 GHz carried about a tenth or less of the 5 GHz throughput indoors, cause not established. **Also, for B-52:** leave one mule at a known place and carry one of our own Meshtastic radios, with GPS on, to at least 30 places on all sides of it, on the private channel. The mule records each packet heard directly: time, reported place, signal strength (RSSI and SNR) and hop counts. The recorder is `range_log.py`, in its own draft pull request; it needs a radio the LoRa gateway is not using. At five places, turn slowly with a radio held to the chest and write down the direction where the signal is weakest | Says how far each link works. The ALFA link stays on 5 GHz unless this shows 2.4 GHz worth having, for example as the fallback if a HaLow card fails. For B-52: how far the area worked out from the records is from where the mule really stood. Nothing is shown on the map |
| O-27 | Map detail that differs from place to place, on a node whose satellite map holds zoom 19 in some places and stops at 16 beside them (B-64). In iTAK on a real iPhone, ATAK, WinTAK and the browser map: stand over a zoom 19 place, zoom all the way in, then drag slowly across its edge and back, then zoom out and in again on both sides. Repeat with the topographic map. Record the app and its version, screenshots of the edge, and seconds until the screen is full, first and second time. Then, on a phone that had the old map, note whether it shows the new pictures by itself or only after the map is deleted and added again. TAK Aware and TAKX if anyone has them | Past the edge the picture is softer, never blank, and roads and buildings meet across the edge; inside it the picture is sharp; the second look is faster than the first |

## 7. Backlog, in priority order

| ID | Item | Priority | Estimate |
| --- | --- | --- | --- |
| B-1 | Owner tests O-1, O-15 and O-3 to O-5 on real hardware, O-4's phones being emulators (Program Owner, 2026-12-26), with fixes from what they find | P0 | 2 to 4 sessions |
| B-2 | ~~systemd boot test; fix any ordering faults~~ Done 2026-12-14 in an Ubuntu 24.04 container standing in for Debian 13 (section 1): two faults fixed, smoke 17 of 17 after a host setup and restart under systemd. Left: the gateway unit with a radio under systemd, and a real Debian 13 or Pi boot (O-1) | P0 | Owner test |
| B-3 | Make the simulated-radio run (two `meshtasticd` containers, socat bridge) a lab smoke stage | P1 | 1 session |
| B-4 | Owner tests O-6 to O-10, O-13 and O-14; update the guide from results | P1 | 2 sessions |
| B-5 | ~~Install-time check that the radio's firmware, role and precision match the guide. Matters more now that a second radio of another family is in use (the RAK4631 for node B, 2026-12-15), sold preflashed with an unstated version: the check refuses or warns on anything but 2.7.26~~ Done 2026-12-21: `ftx_radio.configure` checks the firmware a radio reports against 2.7.26. At first it refused any other release; the same day the Program Owner changed this to a warning, so a radio on another release (or one that does not say) is set up all the same, with a warning that it is off the pinned baseline and what to flash. It already set and read back the role and position precision. `SIMULATED`: unit tests with the firmware's own `DeviceMetadata` message, each shown to fail without the warning, and the pinned `meshtasticd` 2.7.26 image read through the radio library as `2.7.26.54e0d8d`. Left: a real RAK4631 and Heltec (O-3) | P1 | Owner test O-3 |
| B-6 | ~~Hold OpenTAKServer's web port closed until bootstrap finishes~~ Done 2026-12-21 under systemd in an Ubuntu 24.04 container (section 1, `bootstrap-cold-boot.sh`): the nginx gate already in place held through a failed bootstrap, a failed server and a failed live restart. Left: a Pi boot (O-1) | P2 | Owner test |
| B-7 | Map files delivered in an enrollment data package so ATAK installs them automatically. Built 2026-12-21 (`ftx_person.for_atak`): the Android connection file's inner package carries each map's live source and lists it in its manifest; the iTAK file is unchanged; a file laid out otherwise is handed over as made. `SIMULATED`: unit tests on a package laid out as OpenTAKServer 1.8.4's `generate_zip` makes one, and ATAK 5.5.1.8 on a virtual Android 15 phone listed both maps and drew the satellite one from the node down to a 5 m scale (2026-12-22). Left: O-4, a real phone | P2 | Owner test O-4 |
| B-8 | ~~Martin public URL in TileJSON~~ Done 2026-12-30 (final sprint, part 4): `base_path: /tiles` in `martin.yaml`, and each map's TileJSON forwarded by nginx at `/tiles/<map>`, by its exact name, with the Host and scheme the phone used. `SIMULATED`: unit test, and the pinned Martin 2.1.0 binary behind the rendered nginx snippet on a laptop: the TileJSON said `http://maps.ftx.lan/tiles/usgs-imagery/{z}/{x}/{y}`, tiles still came, and `/tiles/catalog` and `/tiles/health` answered 404. Martin's documentation of `base_path` could not be read from that machine, so the setting is described from the binary's behaviour. ATAK and iTAK use the z/x/y template and are unchanged | P3 | Done |
| B-9 | ~~Rotating the CA between exercises~~ Done 2026-12-15 by the teardown (`ftx_teardown.py`, `DEPLOYMENT-GUIDE.md` section 13), lab-tested on one host; blocking was built and lab-tested on 8089 and 8443 on 2026-12-14. Left: owner test of the teardown on a Pi, host and access node | P3 | Owner test |
| B-10 | Third node on batman-adv (Program Owner, 2026-12-15: batman-adv rather than the plain bridge, as the full design has it). The two-node batman-adv link is built (B-13, `SIMULATED`); 2026-12-26, `SIMULATED`: a third node that joins by radio out of the first one's range reaches it through the middle node, and loses it without the middle node (`test/ftx-2027-iec/mesh-hwsim.sh`, [result](mesh-hwsim-2026-12-26-three-nodes.json)). That test turns the radios' own 802.11s forwarding off to show batman-adv relaying. The node files leave it on, so with three nodes both would relay. Left: decide that setting for both mesh radios, then owner tests O-11 and O-12 | P3 | 1 session |
| B-11 | MeshCore evaluation | P4 | Not started |
| B-12 | After the exercise: decide which parts graduate through ADRs (gateway promotion, HaLow approach, enrollment) | Program Owner | |
| B-13 | HaLow on the Heltec HT-HC01P HATs, the exercise's HaLow path (Program Owner, 2026-12-14). Built and `SIMULATED` 2026-12-15 (`mesh-hwsim-2026-12-15.json`, 13 of 13): every node joins the mesh by batman-adv (`bat0` in `br0`, the Ethernet port a hard interface); a radio mesh link renders its 802.11s profile and the distribution's `wpa_supplicant@` unit (with `wpa_supplicant_s1g` for HaLow), only where the region profile permits it and the host's setup page has the channel and operating class; the setup page finds a HAT by its driver module and hands the mesh key to every node it approves. On 2026-12-25 the two HATs linked on the bench, after a driver patch, a lower SPI clock and a missing mesh setting (section 1). Left, in order: (1) the rest of owner test O-15: a real phone for step 6, and step 9; (2) the HAT kernel in the standard install: built 2026-12-25, `install.sh` with `FML_FTX_HALOW` takes a folder of files built once, and the offline kit can hold it; tried with the real files on a copy of a Pi's boot folder only, so a fresh Pi is left; (3) `halow.permitted` in the region profile after the FCC check; ~~(4) the join over HaLow with no cable~~ (built 2026-12-19, `SIMULATED` with a Wi-Fi mesh standing in: a join code on the host's page, the new node still approved by the six-digit code; HaLow itself waits on O-15) | P0 | 1 session after O-15 |
| B-14 | LoRa fallback between the nodes (`INITIAL-CAPABILITY.md` section 5): built and `SIMULATED` on 2026-12-13; direct messages both ways added and `SIMULATED` on 2026-12-14 (Program Owner: "Fix the gateway now"). Left: owner tests O-16 to O-19 and fixes from what they find | P1 if wanted for January | 1 session after the owner tests |
| B-15 | Only if O-18 shows ATAK sends TAK protocol version 1 on the mesh groups: decode and encode it in the gateway | P2 | 1 session |
| B-16 | Setup wizard, remaining steps in order: ~~one first page on every node to choose TAK host or client~~ (built: `install.sh --standard` and the setup page; owner test from a fresh image still open); ~~an open setup Wi-Fi whose password is set on the page, and changed there later~~ (Program Owner, 2026-12-18; built, simulated: `ftx_ap.py`; owner test O-1); ~~internet over any WAN~~ (built, owner test B-17); ~~Participant radio USB response check, confirmed channel replacement and a channel QR code for phone apps~~ (built, simulated; owner test with a real radio and both phone apps still open); HaLow nodes discovered and approved (built for the HaLowLink 2, which is not used; for the HATs this is B-13 steps 3 to 5); ~~a button to block a user~~ (built) | P0 for a dummy-proof setup | 2 to 3 sessions |
| B-17 | Owner test of the wizard's map pull on a node with internet over an Android and an iPhone USB tether and a USB Ethernet adapter: the wizard shows internet, real tile sizes, how long a 50 mile square takes, and the space it fills; then, on ATAK and iTAK, the topographic map's 100 mile ring (2026-12-21) shows when zoomed out, and what each app shows zoomed in past zoom 13 outside the 50 mile square, where the store has no tiles | P0 | At the Pi |
| B-18 | (2026-12-22, unit tests only: a name with no account is labelled "Not signed up" and still relayed, by the Program Owner's choice.) Refuse a blocked person's radio at the gateway by its node number: built on the host's gateway, with the setup page's list of radios heard in the last hour (2026-12-14, unit tests only). Stops them reaching the server over LoRa, not listening; node numbers can be forged, so changing the channel key stays the full cut-off. Node 2 now applies the verified copy on pull and restore (B-26). Unit tests in `test_ftx_replica.py` exercise the gateway with synthetic senders and a damaged update. The LoRa probe runs the standby refusal and re-allow sequence in `dm-twin.py`. Left: verify the run, other access nodes, changes after export and physical radio trials | P2 | Half a session |
| B-19 | Read and send the Meshtastic 2.8 TAK format (port 78, compressed CoT) in the gateway, so radios on 2.8 firmware are not silently dropped. Until then every radio stays on 2.7.26. The Program Owner agreed on 2026-12-26 to build it after the exercise, for the product. Built that day, unit tests only: the setup page's radio list warns when it hears such a radio | After the exercise | 1 to 2 sessions |
| B-20 | (2026-12-22, unit tests only: edits get through, a pin over the budget waits, and a setting sends the iPhone form only.) Map pins over LoRa both ways for users off the Wi-Fi: built on the gateway (2026-12-14, `test/bench/atak_forwarder.py`), `SIMULATED`. Both apps send any CoT other than positions and chat on port 257 (ATAK_FORWARDER) as zlib-compressed CoT, fountain-coded when large, with one generator; read from their source (ATAK plugin 1.1.42, Meshtastic-Apple 2.7.30). They differ in two ways: the single-packet form (iOS adds a type byte) and the block size (plugin 214, iOS 220, and iOS drops other sizes), so each app reads only its own; the gateway reads both and sends both. An earlier note here took the ATAK plugin's README ("EXI compression") over its code and was wrong; the code is zlib. Left: owner test O-20 with both apps; the iOS app's other TAK settings may decide whether it acts on port 257 at all | P2 | Owner tests |
| B-22 | Self-repair, chosen by the Program Owner on 2026-12-14 ("All six"): built, `SIMULATED` (section 1). The gateway exits when its radio goes and is restarted; before each start it finds its radio or sets up a replacement; it pings a systemd watchdog; the board's hardware watchdog reboots a hung node (15 s); the TAK host restarts an OpenTAKServer process that runs but stops answering; the status page shows each HaLow link with the time it went down; the guide covers power cuts and SD cards. A recorded deviation for `TBR-HA-01` (INITIAL-CAPABILITY.md section 3). Added 2026-12-18: `ftx_radio.py power-cycle`, by hand, for a radio that stays silent on USB. Left: owner test O-21; a node set up with no radio has no gateway unit until it is set up again with one; the health check does not cover `cot_parser`, which has no port | P1 | Owner tests |
| B-23 | One-line install: `os/ftx-2027-iec/bootstrap.sh` run by `curl ... \| sudo sh`, which installs git and Python, clones or pulls the branch into `/opt/fml-ftx/src`, runs the install and restarts; run again, it updates and keeps the node's settings. Built, lab-tested in a clean container (section 1). Ran on one Pi 4 on 2026-12-18 (section 1). Left: the rest of owner test O-1 | P0 | Owner test |
| B-24 | A Wi-Fi link (channel 36, 5 GHz) between the nodes on the two ALFA AWUS036ACM adapters (802.11s, already run between two Pis on 2026-10-11, `docs/evidence/TBR-RF-01/`): its key handed out with the node join, a second path between the nodes, its own status page line, failover tests, antennas outside the case (section 5). Program Owner, 2026-12-16: required for the full exercise configuration. Speed between nodes, not range; proper use of two links needs the full MULE's mesh routing (`TBR-RF-01`) | P0 | 2 to 3 sessions plus bench |
| B-25 | ~~Optional hardening: a bridge firewall rule (nftables, bridge family) on the host that drops traffic from the participant access point port with a source address in the node join range~~ Done 2026-12-30 (final sprint, part 4) on every node, not only the host, since a phone on any node reaches the host through its own node: `templates/bridge-filter.nft`, loaded by `ftx-bridge-filter.service`, drops IPv4 and ARP from the access point port with a source in the node join range. A joining node comes in on `bat0` and is untouched. `SIMULATED`: unit test, and `test/ftx-2027-iec/bridge-filter.sh` on two stand-in nodes in network namespaces, where a phone with such an address reached its node without the rule and nothing with it, and a node joining from the mesh side still reached the host. Left: the two real nodes | P3 | Two real nodes |
| B-26 | Automatic TAK host failover with LoRa heartbeats (Program Owner, 2026-12-15: "I want it to be auto"; "Use the defaults": 3 minutes silent on both, the newer host wins). Built and `SIMULATED`: the standby copy (`ftx_replica.py`), the heartbeat in the gateway, the takeover and step-down (`ftx_failover.py`), address fencing on `br0`. On 2026-12-18 (Program Owner, on the audit's finding that one forged packet could make the host step down) the heartbeat moved to the nodes' own LoRa channel with a keyed hash and a counter; forged, altered and replayed heartbeats are dropped (`test_fml_lora_gw.py`, `failover-twin.py`). A handover button on the setup page (`ftx_handover.py`, `handover-twin.py`, `SIMULATED`, [result](handover-twin-2026-12-26.json)). Left: owner test O-22, and the button on two real nodes; low-battery handover once a battery that reports its charge is chosen (a gauge on the Pi's I2C pins conflicts with the HaLow HAT's GPIO3) | P1 | Owner test, then about 1 session |
| B-27 | Any node can become the TAK host. Shape (Program Owner, 2026-12-15, "All three"): the ranking and eligibility as a pure decision module in `mule/` under `FML-ADR-052`, with a thin FTX wrapper; the authority registry itself stays unbuilt. (Program Owner, 2026-12-15: "All nodes should be able to become a new host (per FML guidelines)"; CONOPS 25 and 27: movement "between eligible hosts", recovery "when another eligible host is available and safe authority can be established"; SAD 12: a "named recovery-capable standby"). B-26 makes node 2 the only standby. Program Owner, 2026-12-15: "Nodes are tiered based on waveforms available. All nodes with the most waveforms available are prioritized." Proposed negotiation: every eligible node sends its own LoRa heartbeat (index, the waveforms it has working, age of its copy, takeover number); when the host is silent 3 minutes on HaLow and LoRa, the eligible nodes in the highest tier, those with the most waveforms working (HaLow, LoRa, 5 GHz, Wi-Fi access point), take over first, and within a tier the lowest index that is still heard; the others wait a delay set by their tier and then their index; a takeover announces a higher takeover number at once, and on a tie the higher tier wins, then the lower index, and the other steps down. Problems to solve: (1) eligibility and tier: which waveforms count, whether a waveform counts when its hardware is present or only when it has a working link, and whether a tier is re-ranked when a link drops; a fresh copy, a working radio, power, and the operator able to exclude a node or pin the host; (2) heartbeat airtime for up to nine nodes, and the ranking and tie-break rules; (3) getting a copy to every eligible node over HaLow without starving it; (4) key material: the CA key on every eligible node, or each node its own server certificate from the host's CA (SAD 11.3: "does not require copying one service private key to every node"), which keeps phones working after a takeover but stops new enrollment until a CA holder serves; (5) splits with three or more nodes: a quorum of nodes, or LoRa as the witness, so a minority island does not start a second host, and what happens to each island's data when they meet; (6) the host's address and DHCP slice moving, and address fencing across islands; (7) nodes with only some radios (B-28 below); (8) the setup and status pages showing the current host, its takeover number and a promote and pin control; (9) how this hands over to FML-ADR-049's authority registry and FML-ADR-035's service controller in the full MULE | P2 | 4 to 6 sessions, then owner tests |
| B-28 | Bring your own Pi. Shape (Program Owner, 2026-12-15, "All three"): the radio detection written as readings in `mule/` with fakes and rows in `docs/readings.md`, so the full MULE reuses them. The setup page detects the radios a Pi has (HaLow interface, ALFA adapter, Meshtastic radio by USB) and offers the roles that fit; a client joins over whichever link it has, not only `eth0`; one LoRa fallback gateway per HaLow island, chosen by itself, so two standby gateways do not both relay; LoRa HATs through Meshtastic's Linux daemon; the HaLow HAT kernel for a Pi 5. HaLow between different chipsets is untested (Program Owner's question, 2026-12-15). Built 2026-12-28: setup finds each adapter by what Linux says it can do, suggests a job for it and lets a person change it, for phones, links and the cable ([HARDWARE.md](HARDWARE.md)). `SIMULATED` 2026-12-29, on a clean Debian 13 virtual PC with none of our interface names and Wi-Fi adapters made by the kernel (`mac80211_hwsim`): the one-line install, setup from a simulated phone on the setup Wi-Fi, two impossible choices refused, the second of two identical adapters chosen and used, the power cut during setup, and the link adapter pulled out and put back. The finder's own check passed 9 of 9 (`hardware-hwsim.py`). Open: a real adapter that is not ours, LoRa HATs, choosing the fallback gateway, the Pi 5 kernel | P3 | 4 to 6 sessions after B-13 |
| B-29 | Release tag (Program Owner, 2026-12-15: "Tag after Pi tests"): once owner tests O-1, O-15 and O-3 to O-5 pass (O-4 on emulators, Program Owner, 2026-12-26), tag the commit they ran on and point `bootstrap.sh`'s default at that tag, so the one-line install fetches the tested code and not the moving branch. Nothing is tagged before then | P1, after B-1 | Small |
| B-30 | Readable after-action record (Program Owner, 2026-12-18: "Y"; kept "on primary host for 30 days after endex"): built, `os/ftx-2027-iec/ftx_record.py` writes positions and chat as CSV, tracks as KML and positions as GeoJSON into a root-only folder on the host, and the host's teardown deletes it on day 30. Run against the lab database (116 synthetic positions, no chat). Run on the bench host on 2026-12-26 with 83,360 positions and 3,623 chat messages, nearly all from simulated phones: the counts matched the database, no row lacked a time, a callsign or its text, and it took 14 s. That run found its times 7 hours off, now corrected (BB-106). Left: read one through after a rehearsal | P1 | Bench week |
| B-31 | A third copy of the TAK host's state on a USB drive (Program Owner, 2026-12-18: "Good idea, scope creep for FTX"). After the exercise | Post-FTX | 1 session |
| B-32 | The TAK host's clock without a clock module (Program Owner, 2026-12-18: "For time we should have a mesh sync or leverage the accurate clocks on EUDs"): built, `SIMULATED`. The other nodes already follow the host over the mesh; the host takes network time, else the administrator's phone (setup page), else three TAK phones whose position timestamps agree within 2 s, read by the host's LoRa gateway (`ftx_clock.py`); or one or two, once after a start and only forward (2026-12-22). With none, nothing changes and the status page shows the clock unconfirmed. Left: owner test on the bench with real phones, and the host with no LoRa radio (then only the administrator's phone or the manual step set it) | P1 | Bench week |
| B-33 | Freeze kit (Program Owner, 2026-12-18: pinned TAK packages, offline rebuild kit and SBOM at the freeze): built. `requirements-ots.txt` pins the TAK host's 206 packages by version and hash; `ftx_freeze.py` makes the offline kit and a CycloneDX package list; `install.sh` installs from a kit with `FML_FTX_KIT`. Left: at the freeze, make the kit on a Pi with `--debs` and rebuild one node from it with no internet; write each node's package list | P1 | By 2027-01-19 |
| B-34 | Take each person to the page they need next (Program Owner, 2026-12-18: "route the individual to the most relevant page at the moment", then "based on the status of the mule, the connected EUD, and then their connection / flow of data to and from their TAK"). The states and pages are in [Phone routing](#phone-routing-b-34) below. Today `http://` on the node's address opens the participant page in every state, only `/setup/` there leads to the setup page, and a mistyped address on `https://ots.ftx.lan` opens the OpenTAKServer login. Left: design, build, and an owner test on an iPhone and an Android phone | Not set by the Program Owner | Not estimated |
| B-35 | ~~Two passwords that cannot be confused or shared~~ Done 2026-12-26, unit tests only (Program Owner, 2026-12-18: the administrator password "should probably be different than what we set the AP password to be", and setup should make it "distinctly clear" which one is being set). Each password box says who gets that password. The same password for both is refused when the host is set up, also when the setup page restarted after the Wi-Fi password was set, and when the Wi-Fi password is changed later | Closed | |
| B-36 | Adding a person ends with their TAK app connected (Program Owner, 2026-12-18, after creating four users on a Pi: the one-time password list is clunky, and it is "missing the TAK cert / set up process"). Today the page shows a name and a password once and stops: no certificate or app steps, no reset, and adding the name again says only "already exists". Wanted: (1) a people list showing who has not joined, is connected or is blocked, with reset (OpenTAKServer 1.8.4 has `/api/user/password/reset`), block and remove; (2) a join card per person, on screen or printed: Wi-Fi code, server settings, user name and password, and the steps for their app; (3) as an alternative to typing, a connection file per person with the server's CA, the person's certificate and the settings, which OpenTAKServer builds for ATAK and iTAK (`certificate_authority.py`, `generate_zip`). The file is a credential: hand it out over HTTPS by a link that works once and expires, to its owner only. Do not publish it through `/api/certificate` as it stands, which files each package with the keyword `public`, and check the package password, which is one value for the whole server. To prove on an iPhone and an Android phone: whether each app imports the file and connects, what certificate warning appears on the way (guide section 8, Local CA trust), that blocking the person also refuses that certificate, and that the server's host name in the file is `ots.<domain>`. **Built 2026-12-26, unit tests only:** the people list says who has not joined, is not connected now or is connected, whoever may need help first (`ftx_people.py`), and the person's page shows one step at a time. **2026-12-27:** a printed join card, one screen of steps in place of one at a time, two buttons that connect ATAK, and steps for WinTAK. Left: remove, pictures of the iTAK menus, and an owner test | Not set by the Program Owner | Not estimated |
| B-37 | ~~A host whose start check fails leaves the exercise with no TAK host~~ Built 2026-12-21: a gate that fails, crashes or times out leaves `/run/fml-ftx-host-gate-failed`, and the LoRa gateway sends no heartbeat while that file exists, so the standby hears silence. `SIMULATED`: unit tests, each shown to fail without the change. Left: the retest on two nodes in [BENCH-BUGS-2026-12-21.md](BENCH-BUGS-2026-12-21.md) | P1 | Bench retest |
| B-38 | The rename in `templates/mesh-radio.link` matches any `mt76x2u` adapter, so an access point on the same kind of adapter can take the mesh radio's name. Read from the code, not reproduced. Matching `PermanentMACAddress=` instead fixes it but adds the address to `node.yml` and the setup page. Fixed that way 2026-12-28 for a second adapter of one kind and for any other kind; a lone `mt76x2u` still matches by driver, so our nodes render as before. Unit tests only | P2, only if an ALFA adapter is also the access point | 1 session, then real adapters |
| B-39 | ~~Setup sign-in lockout: 10 wrong passwords lock one address, 50 lock everyone, so someone with five or more addresses on the Wi-Fi can still lock the administrator out for 15 minutes. A way out for a person at the node (cable or local console) would close it~~ Done 2026-12-30 (final sprint, part 4): a sign-in from the administration cable (169.254.0.0/16, a laptop on the node's network port, reaching it on 169.254.77.N) is held only to its own limit of 10, never to the limit for everyone; the lockout message says how. The bridge rule on the phones' Wi-Fi drops such a source address, and the node's answer to one leaves by the port. `SIMULATED`: unit tests on the sign-in gate and through the setup page's real server on loopback, and `bridge-filter.sh` for the Wi-Fi side. Left: a laptop on a real node's port (validation part C), and the certificate warning the browser shows for the address | P2 | Validation part C |
| B-40 | Every node signs its heartbeat with a key made from the one `NODES_KEY`, so one captured node can speak as any other. The counter ceiling of 2026-12-21 bounds what a forged number can do, not who can forge. A key per node changes the node join code and the registry | P3 | 1 to 2 sessions |
| B-41 | A standby whose radio is connected but hears nothing (a lost antenna) still counts the host's silence, so with HaLow also down it can take over from a live host. Needs something else heard on LoRa to tell the two apart, such as a second node's beat. Warning built 2026-12-30 (Program Owner: a warning only, the takeover rules do not change): the gateway records when its radio last heard any other radio, and the status page of a node that is not the host shows **LoRa radio hears other radios** in red after 10 minutes of silence. `SIMULATED` (unit tests). Left: telling the two apart, and O-22 | P2 | Warning built; the rest 1 session, then O-22 |
| B-42 | ~~Setup page, two small ones: refuse a Wi-Fi name with unprintable characters on the page, and delete the map stores an abandoned map plan leaves in `setup/staging/`~~ Built 2026-12-27, unit tests: the page refuses the name and says to type it; a new pull clears another plan's stores first, unless an install still waits for them | P3 | Small |
| B-43 | ~~Two checks nobody has made: whether OpenTAKServer's own logs hold callsigns in plain text that `ftx_collect.py` sends on, and a test that `install.sh`'s `ots_database` stops on a refused statement (`ON_ERROR_STOP`)~~ Done 2026-12-26. On a bench host the journal named each person who joined once, in the certificate subject OpenSSL prints; the report now hides it. OpenTAKServer's own lines name people too, but go only to files in its data folder, which the report does not take. The install stops when the database refuses the role, the database or PostGIS (`test/unit/ftx_install_db.bats`) | P2 | Small |
| B-44 | Stretch goal for January, for development and test (Program Owner, 2026-12-21): push-to-talk voice inside ATAK, by the Vx plugin and a Mumble server on the TAK host, set up when a person joins and with no second login. In order, stopping at the first that fails: (1) O-23, whether an imported file can set Vx's password; (2) Mumble on a Pi 4 checking OpenTAKServer's accounts (`OTS_ENABLE_MUMBLE_AUTHENTICATION`, off by default; needs the `zeroc-ice` library, which had no arm64 wheel on PyPI on 2026-12-21); (3) the voice settings in each person's Android connection file (`ftx_person.py`); (4) two phones on two nodes with TAK traffic running, after O-15: if positions or chat stop arriving, voice stays off. Android only. Kept apart from the DM-32 radios (`FML-ADR-067`). A standby that takes over has no voice until it is built there too. Built 2027-01-01 (final sprint, part 5), step 1 of FINAL-SPRINT.md, browser voice: `ftx_voice.py` and the **Voice** panel in the browser map (`ftx-live-video.ts`), off until the administrator turns it on. One channel, one talker at a time, 30 seconds a turn, the talker named, 10 people at most, nothing recorded, never joined to a radio. The browser encodes Opus at 24 kbit/s itself (WebCodecs, asked with `AudioEncoder.isConfigSupported()`); the node only passes packets on, behind nginx on port 8447 with the browser map's sign-in, marked behind chat and ahead of maps (`ftx_first.py`), refused over HaLow alone. `SIMULATED`: unit tests, and `test/ftx-2027-iec/voice_run.py sim` through the node's own nginx settings. Left: a real browser on a phone and a computer, the Wi-Fi, a Pi, and chat on time with 10 listeners (validation parts B and C); steps 2 and 3 are B-100 and B-101 | Stretch | Steps 1 and 2 built; step 3 in B-101 |
| B-45 | Stretch goal for January (Program Owner, 2026-12-22, built with no exercise task as an exception to the feature rule): places on the map, `TBR-DATA-01`. Built, `SIMULATED` (`docs/evidence/TBR-DATA-01/2026-12-22-places-download.md`): 25 kinds in three tiers, each joined from every list found good enough, ticked at setup, downloaded for the 100 mile square, one layer each, copied between nodes over Wi-Fi or cable only. Merged by 2027-01-06 or held until after the exercise. Left: O-24. Built for iTAK the same day: one package of markers for each kind. Next, if O-24 shows it works, the same for ATAK and WinTAK, and notes on all three: each place a dot, as a waypoint or point, that can be turned on or off and that a user can add notes to (Program Owner, 2026-12-22). A note is private until its author sends it (Program Owner, 2026-12-22). Asked for the same day: a point a person adds or updates reaches every phone with its note, each phone can turn those points off, and people are told of an update, with no extra steps for people new to TAK. Built, `SIMULATED`: a phone that was away or joins late is sent the points it missed. Also built, `SIMULATED` on a virtual host with the real TAK server: an edit of a place in the mission "Team points" reaches everyone without Send (BB-82). Not built, waiting for O-25: a "Team points" channel as the switch, making that mission and joining people to it, and a chat message for an update. Built the same day, `SIMULATED`: a starting list that every phone gets, now or when it joins (virtual host, real TAK server), and a setup page where the admin ticks places or drops points for it (Chromium at phone sizes). After the exercise: packages through the TAK server's Download from Server, which needs a bearer check first, 911 centres, dialysis centres, levees, the presets, the 150 mile reach with a map to match, a national copy on the node Built 2026-12-30 (final sprint, part 4), `SIMULATED`: places with notes for ATAK and WinTAK, a switch on the host page that is off until the administrator turns it on; on, both get the per-kind marker packages iTAK has, one package for each kind, and the other nodes copy the choice with the places; off, ATAK keeps the one file of layers. A marker carries no addressee and its package no action on import, so a note stays on the phone until its author sends it. Left: ATAK and WinTAK importing them (validation part E), and how each app shows or hides a kind. | Stretch | O-24 and O-25, then fixes |
| B-46 | Stretch goal (Program Owner, 2026-12-25), to save power: put the ALFA radio to sleep when its mesh is out of reach and wake it when the link could work again. Proposed, not built: sleep after 1 minute down while HaLow is healthy; the nodes agree over HaLow to wake both radios together, sooner when the HaLow signal rises, else after 1, 2, 5 and then every 10 minutes; stay on whenever HaLow is down. GPS distance is a hint only. Off by default for the exercise. First measure what sleeping saves, with a USB power meter: no figure is known, and a Pi 4 cuts power to its USB ports as one group, the LoRa radio included | P3 | Not estimated; needs HaLow proven (O-15) and a power reading |
| B-47 | LoRa interrupts HaLow. On the bench, LoRa on 919.875 MHz cut HaLow for up to 22 s at a time; on 902.875 and 906.875 MHz it did not (`docs/evidence/TBR-RF-02/2026-12-25-lora-deafens-halow-bench.md`). The installed setting is slot 20, 906.875 MHz, which the Program Owner chose on 2026-12-25 so that public radios can relay; one hour with HaLow alone passed on it on 2026-12-26 (0 of 716 deliveries lost, no outage). Every radio set up before must be set up again or scan the new QR code. Left: (1) repeat with the antennas in the enclosure and the distances recorded; (2) the reverse, what HaLow does to LoRa reception. If it interrupts HaLow in the enclosure: more distance between the two antennas, or a band-pass filter | P0, before the 2027-01-19 freeze | Small, then 1 session |
| B-48 | One position for a whole team over LoRa (Program Owner, 2026-12-27). Built 2026-12-28, off by default, unit tests and simulation only: 30 m to leave, with a 5-minute cool-down (Program Owner, 2026-12-28). Design and numbers: [TEAM-MARKER-DESIGN](TEAM-MARKER-DESIGN.md). When everyone on a node's Wi-Fi is close to it, their exact positions say little to someone far away: the node sends one marker with the team's name ("Fire Team 1") instead of one per person. Chosen at first setup and changed on the administrator page, with the team's name. Phones on Wi-Fi and HaLow keep seeing everyone. Proposed, not decided: the marker is the middle of the phones heard on that node; someone who has left the node's Wi-Fi, or is over a set distance away (the Program Owner named 20 m), gets their own marker again at once; an emergency alert always goes out under the person's own name; the marker shows how many people it stands for. It would cut 16 people's positions to one, on top of the shared interval (`--pli-spacing`) | P2, after the exercise unless the Program Owner moves it up | 1 to 2 sessions |
| B-49 | ~~Each phone that connects makes OpenTAKServer start from nothing~~ Built 2026-12-27 (`ftx_warm.py`, BB-111). A phone's process is a copy of the service, so the service now loads its modules, prepares its database queries and keeps one application before it takes the first phone. Measured on a Pi 4 held at 600 MHz by low voltage, `SIMULATED` phones, in a separate copy beside the live service: 4.0 to 1.6 s of processor time a phone. Left: install it, and measure at full clock on good power | P1, before the main rehearsal | Small |
| B-50 | ~~A limit on what waits for each phone~~ Built 2026-12-27 (`queue-limit.sh`), after the Program Owner asked for a clean-up "that removes the oldest message after 50k": 2,000 messages a phone, the oldest dropped first, which is 50,000 for 25 phones. The server's own queues have no limit. The stored history is not limited: the exercise record is made from it, and 20 people reporting every 10 s store about 57,600 positions in 8 hours. Left: install it on the nodes | P2 | Small |
| B-51 | Live video from one phone (Program Owner, 2026-12-29: "one stream at a time", "first come first served", in the browser map). Built 2026-12-29 (`ftx_video.py`, `ftx-live-video.ts`), `SIMULATED` on a virtual node with two browsers: share, watch, stop, a sender who vanishes, the administrator's stop and off, and **Live camera** listed and played in ATAK 5.5.1.8. Off until turned on, none over HaLow alone or LoRa. Left: a real iPhone sharing; **Live camera** watched in iTAK and WinTAK, then TAK Aware and TAKX; 20 people with video on and off; a takeover; the HaLow measurement on the Pis The TAK apps' list holds the live camera only since 2026-12-30 (BB-140), and recordings are B-90. | Before the install, 2027-01-06 | 2 sessions |
| B-52 | Find a radio (Program Owner, 2026-12-28), for search and rescue first. Design: [FIND-A-RADIO-DESIGN](FIND-A-RADIO-DESIGN.md). Meshtastic, other sub-GHz, Wi-Fi, Bluetooth, VHF and UHF radios heard by mules and ESDs, our own radios ruled out where they can be identified, and an estimated area with an unknown marker sent to TAK by itself. Not built. CONOPS section 81 and `FML-REQ-039` exclude it today, so it needs a change request and a legal review first. The range walk (O-26) collects the first measurements | After the exercise; only the O-26 measurement before it | Meshtastic 2 to 3 sessions; the rest not estimated |
| B-53 | Built 2026-12-28 (`test/bench/remote_users.py`): plain text to a radio with no TAK app, replies to the one who wrote, and an answer when a reply goes nowhere. `SIMULATED` 2026-12-29 (`remote-twin.py`, two simulated radios): 20 direct messages each way with a TAK app phone and 20 with a bare radio, all to the right person. The radios need a region set: without one they have no key, and the firmware refuses a plain direct message. Open: a real iPhone. Before that: a direct message from TAK to a person who has only a Meshtastic radio. The gateway answers someone who sent TAK chat over LoRa; it refuses a chat addressed to a `MESHTASTIC-<id>` marker. The way back has a gap too: a reply sent from the Meshtastic app to the radio of the standby arrived there and was dropped, since the standby leaves LoRa to the host, and the host did not have it. The sender is not told. By reading `decode`, the same direct message to the host's radio would be posted to All Chat. Both found on the bench 2026-12-28 | Before 2027-01-03, if time allows | 1 session |
| B-54 | Built 2026-12-28 (`remote_users.CatchUp`). `SIMULATED` 2026-12-29 (`remote-twin.py`): ten people left the Wi-Fi one after another, each was sent all ten missed pins in about a minute, and no chat waited over 0.4 s meanwhile. Before chat went first, one waited 19.5 s behind pins. Open: a real iPhone. Catch-up for someone who goes off the Wi-Fi: pins shared before they left, or lost on the way, are not sent again. By reading the gateway, only a pin that arrives while it runs is relayed. Must fit the pins' airtime limit | Before 2027-01-03, if time allows | 1 session |
| B-56 | Internet through a MULE by USB, shared with its own phones while a switch is on. Built 2026-12-28 (`ftx_wan.py`). *Simulated only*: on a virtual mule a phone reached a public site at 246 kB/s, was refused two private addresses, and got nothing with the switch off or from another mule. On 2026-12-29 a simulated USB adapter, found by Linux's own driver, was plugged and unplugged ten times while 20 simulated phones chatted: 0 of 3,002 chats late, nobody cut off, a public site open again within about 15 s each time, the lender's addresses never reached, sharing closed within 7 s of unplugging. The driver `cdc_subset` was blocked for that test: it claims this simulated adapter, and `wan.network` leaves it out. Not done: any real USB device, any real phone. It differs from `FML-ADR-068` by being off by default. | Medium | USB test on pi-mule-2: 10 min |
| B-59 | An EXERCISE label and a one-page report for people without TAK (sprint plan, 2026-12-28). Built 2026-12-29 (`ftx_report.py`, `ftx_look.marking`), the label off by default. The report was made on a virtual node from OpenTAKServer's own database with 20 synthetic people and one marker (`SIMULATED`); its map was drawn from made-up tracks. Not built: a label in the first chat message, since no node sends one | Medium | A real Pi: 15 minutes |
| B-55 | TAK chat and positions go ahead of file downloads on the phones' Wi-Fi and both mesh links. Built 2026-12-28 (`ftx_first.py`): TAK's port is marked urgent, the TAK server's file port background. *Simulated only*: on a virtual mule the marks land on the right packets. *Bench-tested* on two Pi 4B on 2026-12-29, 20 simulated phones, half on each node, a 100 MB file fetched over and over between the nodes, three runs of 140 s each way: over ALFA alone 72 of 659, 594 of 651 and 392 of 663 chats were more than 15 s late without the marks, none of 2,114 with them; the file moved about 8 times slower. Over HaLow alone nothing was late with or without them, so no benefit is shown there. The host's Pi ran at 600 MHz on low voltage in most runs. A node that only relays between two others sends at ordinary priority. | High | Repeat at full Pi speed: 1 h |
| B-57 | Start again after a MULE is lost, with every secret new (Program Owner's sprint, 2026-12-28). Built 2026-12-29 (`ftx_reset.py`, and **A mule is lost** on the administrator page). It works only on the host. With more than two nodes, a lost ordinary node gives away less and could need less than this; that lighter level is not built. On a virtual node (`SIMULATED`, 2026-12-29): every secret new, the old account refused, and power cut about 1, 2, 3, 4, 6, 8, 10 and 13 s after starting, back each time in 31 to 60 s with no failed service. 20 simulated people signed up again and were chatting 67 s later, none late. Not run on a Pi. | High | A real Pi: 1 h |
| B-58 | TAK emergencies over LoRa. Before this the gateway ignored `b-a-o-` events, so a node reached only by LoRa never saw one (found 2026-12-28). Built, `SIMULATED` (`test/bench/tak_alerts.py`, `alert-twin.py`): sent at once and twice more, shown once, ended for good. On 2026-12-29 real ATAK 5.5.1 on an Android emulator raised and cancelled one against a virtual node. Its two messages went through both ends of the gateway code and back into ATAK, over two minutes late; it showed the alert with name and direction, and the cancel cleared it (`SIMULATED`, no radio in that test). Open: an iPhone's alert, one that moves, and people with only a Meshtastic radio, who do not see it | P1 | 1 session with a real phone |
| B-60 | Setup that someone non-technical can finish (Program Owner, 2026-12-29): **Set up radios** and **Set up another MULE** for one after another from one phone, a way back to setup, the setup Wi-Fi named `FERAL MULE - Set Up` and four characters, a stop before a radio with other firmware is changed, and plain words on every setup page. Built 2026-12-29 (`ftx_again.py`). `setup_layout.py` checks the pages in Chromium on five screen sizes, with names for screen readers, visible keyboard focus and text at 200% (`SIMULATED`: no phone, radio or second node). Not done: a person who has never seen it, and a real radio in the socket | Before 2027-01-03 | People: 30 minutes at the early rehearsal, 2027-01-09 |
| B-61 | Faults in OpenTAKServer 1.8.4 that kept things from reaching people. Fixed 2026-12-29 (`patch-ots-files.py`, `ots_config.py`), found by reading and shown on a virtual node with synthetic clients (`SIMULATED`, `lab_smoke.py` `check_files`), before and after: no range and bearing line reached anybody; of two files, or two data packages, with one name only one could be opened; heic, mp4, mov, gpx, geojson, csv, docx and mbtiles were refused. Mission files are now kept where the standby copies them, by reading; a takeover with one was not run. The limit stays 50 MB. Not done: a real iPhone and ATAK | High: before the exercise | Phones: 10 minutes in the next iPhone session |
| B-62 | Medevac requests over LoRa. Before this the gateway dropped them without a word: ATAK's 9-line is a `b-r-f-h-c` marker, which was on no list. Built 2026-12-29 (`test/bench/medevac.py`): one short message and the marker, once, behind emergencies and ahead of chat, never dropped for a busy channel, and both sides are told when something did not fit. The form was filled in and sent on real ATAK 5.5.1 on an emulator, which has two kinds of patient that ATAK's published source lacks (`SIMULATED`); what it sent went through both ends of the gateway code, 160 characters and 10 packets, and back into ATAK, which drew the marker. Open: over two real radios, iTAK's own form, and how the marker looks in iTAK, WinTAK, TAK Aware and TAKX, none tried. Deleted pins: not passed on over LoRa. ATAK 5.5.1 sent nothing when its owner deleted one there | Before 2027-01-09 | Built; 1 session with two radios |
| B-63 | Faster maps (Program Owner, 2026-12-29: "do not just rely on RAM since we are targeting a 4GB or smaller RAM based computer"). Built 2026-12-29: the close-up tile program keeps a few megabytes of stored tiles and asks for the map's depth once; nginx keeps finished tiles on the card, 512 MB at most. Measured on pi-mule-1 on `fe24288`, 48 tiles six at a time from the program itself, its processor held at 600 MHz: 41 to 76 tiles a second at zoom 17, 38 to 121 at zoom 21, the same pictures, 42 MB of memory at most. Sharper pictures, zoom 17 to 19, are separate (`tools/ftx-map-photos.py`) | Before 2027-01-03; a phone's own loading time is not measured | Built |
| B-64 | Map detail that differs from place to place (Program Owner, 2026-12-29: at a point with zoom 19, "will the edge and beyond stay at 16 and just zoom in on those pixels?"). Built already: each tile is answered on its own, with the zoom asked for where it is stored and the closest stored picture above it, enlarged, everywhere else, to zoom 21. Left: load a map with zoom 19 in some places and 16 beside it, and test it in each app (O-27) | After the sharper map is loaded, before 2027-01-16 | 1 session |
| B-65 | A map for a new area that is usable soon, then sharper where it matters. The mules are reset for the exercise area (Program Owner, 2026-12-29), who also asked that "the sharper pictures patch and download by priority squares (cross mapped and referenced against the layers list and places people can put in their package and more) makes it into the production unit". Built 2026-12-29 in the setup page (`ftx_sharper.py`): the maps to zoom 16 go into use first; zooms 17 and 18 follow in the background, typed places first, then the starting points, then the ticked kinds of place by weight, then the rest, in add-on maps that the other nodes copy. Unit tests, and one real square whose picture lined up with the map below it. `SIMULATED` on a virtual node with internet, 2026-12-29: started from the setup page on a small made-up map in Kansas, 22 to 26 s a square, 134 MB of memory at most, and it went on after a restart. The second node copied the first group, 101 MB, in under 25 s, and the tiles a phone asks for were sharp in finished squares and the basic picture elsewhere. **Stop** waited for a slow service to finish its square, minutes; it now stops with the request under way and the page says so. That run also showed that a square takes 3 to 5 MB and not the 0.9 MB assumed, so a limit of 8 GB would have been passed several times over; the size is now measured as it grows and never passes the limit. Left: a Pi, and the look in ATAK, iTAK, WinTAK, TAK Aware and TAKX, naming any not tried. Zooms 10 to 16 for 50 by 50 miles, 38,727 tiles, took about 1.5 hours on a computer (2026-12-26). Pins people share during an exercise do not change the order The Colorado Springs map (18.5 GB, zoom 19 where it matters) was put on a Pi 4B the same evening: 25 of 25 tiles at each zoom from 10 to 19 were exactly as stored, in at most 9 ms from zoom 11 on, with no more than 250 MB of file cache. An iPhone with iTAK then showed parked cars and a helipad from it | Before the exercise area is set, at the latest 2027-01-16 | Built; 1 session on a node |
| B-66 | A phone that was off the Wi-Fi never got the chats sent meanwhile. OpenTAKServer 1.8.4 removes the phone's group routes when it disconnects (`EudHandler.py`); a direct message waits, but one written into a dead link was lost. Seen 2026-12-29: two chats sent while a simulated phone was away 3.5 minutes did not reach it. Built the same day (`ftx_chats.py`): the newest 50, oldest first, each once, only what the phone would have heard, never over LoRa. `SIMULATED` on a virtual node with synthetic phones (`live_picture_run.py --cut`, 30 of 30): one that closed its app, and one that lost the link without a word and was back within seconds, each got the message to everyone and its own once, and a second return repeated nothing. ATAK 5.5.1.8 on an Android emulator was sent two old chats and one of them again: it showed both once, in order, with the times they were written. Open: iTAK, WinTAK, TAK Aware and TAKX, none tried | Before 2027-01-03 | Built; phones open |
| B-67 | The browser map's menu and chat (Program Owner, 2026-12-29). Chat needed groups that nobody has, so it stayed empty, and its words were for developers. Built 2026-12-29: one bar with Chat, Share location and Live video; chat connects by itself, shows unread messages, and people in no group talk to everyone in no group, as in OpenTAKServer; a shared location is drawn once, not twice. `SIMULATED` with two browsers, and chat both ways with ATAK 5.5.1.8. Left: a real iPhone, chat both ways with iTAK and WinTAK, and with someone who has only a radio | P1, before the rehearsal, 2027-01-09 | 1 session |
| B-21 | Not needed: it was the host's HaLowLink 2 out of router mode, and no HaLowLink 2 is used (Program Owner, 2026-12-14) | Closed | |
| B-68 | Mule pins for someone on radio only (Program Owner, 2026-12-29: "the mule pins have disappeared from my ATAK map"). The phone had left the Wi-Fi about 13:20 and used only its own radio. The LoRa program sends mule pins to TAK every 30 s and never over LoRa, and a pin goes stale after 15 minutes. Built 2026-12-29 (`mule_pins`): each mule's pin goes over LoRa on the timing in B-70, always, behind emergencies, chat and other pins (Program Owner, 2026-12-29: "a remote user should always get pings over the mesh"). On the two mules' radios 2026-12-29: both pins crossed, 2 packets each, and iTAK 2.12.3 on an iPhone that had been off the Wi-Fi for five hours showed both within a minute, through a T1000-E. Also built: a phone more than 50 km from everyone else no longer places a mule (`is_astray`); that day mule-2's pin was in another state, copied from a test Android with a made-up position. Test in ATAK, iTAK, WinTAK, TAK Aware and TAKX, naming any not tried: only iTAK was | Before 2027-01-03 | Built; other apps open |
| B-69 | ~~Someone silent on LoRa looks current~~ Built 2026-12-29 (`proxy_sa`, BB-114). For 15 minutes the LoRa program repeated the last position each minute with a new time: a radio last heard 14:44:58 was shown as current at 14:57. A repeat now keeps the time it was heard, and the marker says "Position last heard 14:44". Open: see it in ATAK, iTAK, WinTAK, TAK Aware and TAKX | Before 2027-01-03 | Built |
| B-70 | A radio left alone and not moving is off the TAK map most of the time. Measured 2026-12-29 with the Program Owner's T1000-E on its own: the host took a position at 04:00, 05:31, 06:44, 07:44, 08:45, 12:51, 13:06 and 14:16, about one an hour while it lay still, and its marker goes stale after 15 minutes (`NODE_STALE_S`). The 12:51 one came from about 12 km away; whether over other people's radios is not known. Cause: firmware 2.7.26 sends a still radio's position once an hour by default. Decided and built 2026-12-29 (Program Owner): one timing for mules and radios, once an hour when still and sooner when moved 100 m: a radio every 5 minutes at most, a mule every 10 (`ftx_radio.POSITION_EVERY_S`, `MULE_PIN_S`); a mule's pin also goes within 10 minutes when someone new is heard. *Calculated* for 5 mules, 10 radios and 10 people on Wi-Fi, at LongFast: 5 % of the channel when all are still and 11 % when all move, before other radios repeat it; twice or three times that with repeats. Markers stay current for two and a half hours and say when they were last heard (`NODE_STALE_S`). A radio that has gone looks the same until then, but for that time. The new program ran on both mules' radios for 45 minutes on 2026-12-29, started from memory: no errors, 47 heartbeats heard by the other mule, a T1000-E's position every 5 minutes, and the channel's use read from the radio (6 to 26 % at both mules, on the slot public radios use, whose traffic is not told apart; it cut back in step with it). Open: a real radio set up this way | Before 2027-01-03 | Built; radio setting open |
| B-71 | **A TAK app on a phone linked to its own radio can fill the LoRa channel.** Measured 2026-12-29 at the host's radio, one iPhone with iTAK: 363 gaps between its positions, mean 22 s, and up to 43 positions in 5 minutes. At about 1 s each (*calculated* airtime, before other radios repeat them) that is 5 % of the channel for one person on average and 14 % at its busiest; ten such people would need half of it on average, more than the 25 % at which the firmware holds back a radio's own position. Android: the Meshtastic plugin for ATAK has **Limit PLI Reporting Rate**, 30 s to 30 minutes. iPhone: the Meshtastic app has no limit in its source (2026-12-29), and whether iTAK can report less often is to be checked on the owner's phone. A MULE cannot slow it: the radio sends directly. Built 2026-12-29 (Program Owner: "scale with the demand and user quantity"; "the mule should look like a person"): the gateway cuts back by rank as the channel fills, and a moving mule goes in a short form named TEAM (`lora_load.py`, `_short_mule`). For iPhones, **Read-Only Mode** in the Meshtastic app was advised; the iPhone session of 2026-12-30 showed that iTAK then sends nothing at all, and the advice is now Read-Only Mode off, Mesh to CoT Converter off and location on (BB-134). Unit tests only. Open, on the owner's iPhone: whether iTAK swaps the TEAM form and the marker without showing two; iTAK with its location permission off, which might keep chat and the emergency button | Before 2027-01-09 | Built; iPhone test open |
| B-72 | One hospital can have several pins. On an iPhone with iTAK, 2026-12-29, one campus showed four, at least two of them the same hospital under two names, probably from two lists. Join pins of one kind that are close together and have nearly the same name, and keep the fuller name | After FTX-2027 | Open |
| B-71 | **A TAK app on a phone linked to its own radio can fill the LoRa channel.** Measured 2026-12-29 at the host's radio, one iPhone with iTAK: 363 gaps between its positions, mean 22 s, and up to 43 positions in 5 minutes. At about 1 s each (*calculated* airtime, before other radios repeat them) that is 5 % of the channel for one person on average and 14 % at its busiest; ten such people would need half of it on average, more than the 25 % at which the firmware holds back a radio's own position. Android: the Meshtastic plugin for ATAK has **Limit PLI Reporting Rate**, 30 s to 30 minutes. iPhone: the Meshtastic app has no limit in its source (2026-12-29), and whether iTAK can report less often is to be checked on the owner's phone. A MULE cannot slow it: the radio sends directly. Built 2026-12-29 (Program Owner: "scale with the demand and user quantity"; "the mule should look like a person"): the gateway cuts back by rank as the channel fills, and a moving mule goes in a short form named TEAM (`lora_load.py`, `_short_mule`). For iPhones, **Read-Only Mode** in the Meshtastic app lets everyone have iTAK for receiving while the radio gives the position; iTAK's emergency button then sends nothing. Unit tests only. Open, on the owner's iPhone: Read-Only Mode; whether iTAK swaps the TEAM form and the marker without showing two; iTAK with its location permission off, which might keep chat and the emergency button | Before 2027-01-09 | Built; iPhone test open |
| B-72 | ~~One hospital can have several pins. On an iPhone with iTAK, 2026-12-29, one campus showed four, at least two of them the same hospital under two names, probably from two lists. Join pins of one kind that are close together and have nearly the same name, and keep the fuller name~~ Done 2026-12-30 (final sprint, part 4) for hospitals: two lists' entries within 400 m whose names agree once the words lists differ on are left out ("hospital", "medical", "health", "healthcare", "campus", "system"; "St" read as "Saint") are one pin, which keeps the first list's ID and facts and takes the fuller name. A name left with nothing of its own ("Medical Center") is not joined. Other kinds are compared as before. `SIMULATED`: unit tests with invented names through the real download code. Left: the campus seen on 2026-12-29, after the next places download (validation part B) | After FTX-2027 | Validation part B |
| B-73 | What gives way when a link is busy (Program Owner, 2026-12-29): P0 loss of life, P1 mission critical, P2 high priority, P3 nice to have, P4 first to cut. Built 2026-12-29 on B-55 (`ftx_first.py`, `templates/nginx-portal.conf`). Emergencies, chat and positions share one TAK connection and go first. Pages, joining and the map to zoom 16 are ordinary. A phone's live video, TAK's files and map copies between nodes are background. Map zoom 17 and closer takes turns, 80 tiles a second for all phones of a node: late, never blurred. *Simulated only*, on one virtual node: one phone's 24 tiles took 0.3 s, and while 1,200 waited, zoom 16 and the join page answered at once. 20 phones on a virtual node, its link held to 18 Mbit/s and its three queues played by `tc prio`, 100 s without and with the rules, 60 close-up requests at a time and a map copy running: no chat late either way; slowest chat 1.1 s and 0.1 s, slowest zoom 15 to 16 tile 4.67 s and 0.24 s, slowest join page 0.91 s and 0.49 s; a close-up tile took 0.15 s and 0.75 s (middle). Open: real Wi-Fi; live video as seen by others is still ordinary; P3 and P4 share one queue. | Before 2027-01-03 | Built; 1 session on real nodes |
| B-74 | Internet for setup by Wi-Fi name and password, or by the node's own port (Program Owner, 2026-12-29: "The plan is for set up to enable a wireless connection through ssid and password wireless or Ethernet"). Built 2026-12-29 (`ftx_lend.py`): one mesh link is taken out of the mesh, lent, and given back however it ends; a restart gives the mesh its link first. *Simulated only* (mac80211_hwsim, one virtual node): joined a WPA2 network in 13 to 15 s and a WPA3 one in 13 s; ping and web pages from the lender were blocked; the mesh had its link back within 2 s after a disconnect, a wrong password (said after 31 s), an unknown name, a network that went away, and a killed service. Open: a real adapter (mt76x2u changing from mesh to station and back), a real router by cable, the time a 50 mile map takes. Not included: sign-in pages, user names, a list of networks nearby | Before the second install, 2027-01-06 | Built; 1 session on a real node |
| B-75 | WPA3 wherever possible (Program Owner, 2026-12-29). The mesh links already were: both Pis showed SAE with protected management frames on HaLow and Wi-Fi on 2026-12-29. For phones, built the same day (`ftx_ap_wpa3.py`): WPA3 and WPA2 on one name and password where the radio can host it, else WPA2; back to WPA2 by itself if the access point does not run with WPA3. *Simulated only* (mac80211_hwsim): a WPA3 phone and one that knows both joined with WPA3 and protected frames, a WPA2-only phone with WPA2; a wrong password and a WPA3 phone without protected frames were refused; a radio made to fail with WPA3 was back on WPA2 within 10 s. A Pi 4B's own radio (brcmfmac, firmware 7.45.265) does not list WPA3 for an access point, so both Pis stay on WPA2. Open: an adapter that can host it for phones, such as a second MediaTek one (see B-38 first), with a real iPhone and Android phone; a phone moving between a WPA3 node and a WPA2 one | Before the second install, 2027-01-06; the adapter after the exercise | Built; 1 session with an adapter |
| B-76 | A setup map that works like any other (Program Owner, 2026-12-29): "a pan and click for the pin or an address search that accepts zip code, addresses, locations etc." Built the same day (`ftx_pick.py`), for the two setup pages only: drag, pinch, tap for the pin, and a search that the MULE sends to the US Census Bureau (street addresses) and OpenStreetMap. Checked in Chromium at five screen sizes with real touch events, and with both real services: an address, a ZIP code and a landmark, 1 to 3 s each. Open: a real iPhone and Android phone, and a MULE's own internet by phone or Wi-Fi | Before the second install, 2027-01-06 | Built; tried on a phone after the install |
| B-77 | A contact list of everyone who joined (Program Owner, 2026-12-29): people who are away stay listed, with their last place and time, and can be sent a message. Built the same day (`ftx_presence.py`), for the last three days and at most 100 people. `SIMULATED`: `live_picture_run.py` on a virtual node, 31 of 31 checks; ATAK 5.5.1 in the emulator lists such a person grey, with the message button, and its row goes to the place on the map; the browser map's list says "away, last here 18:05", and a message sent there arrived on return. Not built: a phone number, which each TAK app has its own setting for. Untested: how iTAK, WinTAK, TAK Aware and TAKX show someone away. The list is not sent over LoRa | Before the second install, 2027-01-06 | Built; tried on a real iPhone after the install |
| B-78 | Zoom 19 made by the MULE itself (Program Owner, 2026-12-29), so a single node needs no computer. All maps together take 20 GB at most by default, for a 32 GB card (Program Owner, same day). Built the same day (`ftx_sharper.py`): once every square within the limit has zoom 18, the squares that matter get zoom 19, at most 300, where the photo is finer than 0.45 m a pixel. Measured on a computer: a square in Kansas took 66 s and 10 MB; one in Wyoming has no photo that sharp and was skipped in 1 s. `SIMULATED`: through the setup page on a virtual node, a restart and Stop kept every finished square, and the browser address served the stored zoom 19 tile. Open: a 32 GB card filled to the limit; a run on a real Pi, timed, and how each TAK app shows a square with zoom 19 beside one without | Before the second install, 2027-01-06 | Built; timed on a Pi after the install |
| B-79 | The tests that draw map pictures are skipped on GitHub (found 2026-12-29): Pillow is in the dev list of pyproject.toml, but not in the pinned tools/requirements-dev.txt, which has to be generated again with it. Until then they are run by hand on a computer with Pillow | After the exercise | Open |
| B-80 | An answer to an emergency from LoRa (Program Owner, 2026-12-30): the node that relays it sends the person one direct message, "mule-1 received your emergency. This is not a promise of help.", and one for its end, behind emergencies and ahead of chat. Built 2026-12-30 (`fml-lora-gw.py`, `Translator._answer`). `SIMULATED`: iTAK's own raise and cancel (`test_tak_alerts.py`) each answered once and a repeat not again; an hour in simulated time with a full radio, 20 emergencies and 20 ends each answered once (`test_lora_freeze.py`). Untested: how ATAK, iTAK, WinTAK, TAK Aware and TAKX show it; the browser map is on the Wi-Fi and gets none. The cards say: no answer in 30 seconds, send it again and use your voice radio | Before the second install, 2027-01-06 | Built; one iPhone with its own radio (part B of the validation test) |
| B-81 | Someone who fills the LoRa channel is named on the administrator's page (Program Owner, 2026-12-30), after one iPhone sent 21 positions in 4 minutes, 45 % of the channel, on the bench. Built 2026-12-30 (`lora_load.Senders`, `ftx_setup.filling_note`): each radio's packets over five minutes, the channel use the radio reports shared out by them, named from 10 % and more than one packet a minute, by the callsign the phone sends, with what to ask of them; another MULE's radio is never named. `SIMULATED` (unit tests with the bench's figures). Open: whether iTAK can send less often, and the part on a real channel with relays | Before the second install, 2027-01-06 | Built; part B of the validation test |
| B-85 | One path after the join form, of four steps: connect, the node's map, layers, check (Program Owner's sprint plan, 2026-12-30; BB-130). Built 2026-12-30 (`ftx_person.path`, `phone-check.js`): the node marks what it sees, the TAK connection, the position, map tiles asked for on `maps.<domain>` and a layer file taken, from `/var/log/nginx/ftx-seen.log` (`ftx_go.py`); the person marks the rest or skips a step on purpose. Unit tests and a script test only. Open: an iPhone, an Android phone and WinTAK follow it (validation part B and E); a phone on another node's Wi-Fi is not seen by the host and confirms by hand | Before 2027-01-09 | Built; phones open |
| B-90 | Recordings of the live camera (Program Owner, 2026-12-30: "Video recordings are built now", off until the administrator turns them on; FINAL-SPRINT.md part 3). Built 2026-12-30 (`ftx_recordings.py`, `ftx_video.py`, `ftx-live-video.ts`), `SIMULATED`: a switch on the setup page, off by default; one recording for each turn, none overwritten; the person told before **Start**, and a turn refused when the page had said it was not recorded; 2 GB at most and never the last 3 GB of the card, after which recording stops and the live video goes on, the person and the setup page told; kept 30 days, then deleted, nothing deleted on a clock never set; deleted by the administrator after a question; a page of its own to play or download, administrator only; kept on the node that made them, and the page says so after a takeover. Unit tests with MediaMTX faked, and `recording_run.py` with the real MediaMTX 1.23.0 and ffmpeg: two turns gave two files that play, a killed MediaMTX left a file that plays, no room stopped the recording and not the video. Left: a recording from a real phone played back in Safari and Chrome from the setup page; a real power cut on a Pi; 20 phones chatting while it records (`load_run.py` on the real nodes, not run here); the page checks in Chromium (not run here). Not in any TAK app: recordings are never in their video list | Before the install, 2027-01-06 | Owner test, 1 session |
| B-79 | ~~The tests that draw map pictures are skipped on GitHub (found 2026-12-29): Pillow is in the dev list of pyproject.toml, but not in the pinned tools/requirements-dev.txt, which has to be generated again with it. Until then they are run by hand on a computer with Pillow~~ Done 2026-12-30 (final sprint, part 4): `pillow==13.0.0`, the version the setup-pages job uses, in the lock, added in a virtualenv built from it, whose `pip freeze` then differed by that line alone. `test_dev_lock.py` fails if a dev dependency of `pyproject.toml` is missing from the lock again, or if the page jobs use another Pillow. In a virtualenv from the new lock the picture tests ran: 107 passed, 1 skipped (numpy, which no list names). Moved to `pillow==12.2.0` on 2027-01-01 (BB-182), since 13.0.0 has no aarch64 wheel the arm64 check accepts; the picture tests passed with it. Left: `tools/lint.sh` with the new lock, which the lock's header asks for before it counts as exercised | After the exercise | `tools/lint.sh` |
| B-95 | `mule.local` opens the start page (Program Owner, 2026-12-30, a stretch goal). Built 2026-12-30 (final sprint, part 4): `avahi-daemon` on every node, from its own file (`templates/avahi-daemon.conf`), answers only on `br0` and only over IPv4, and `bridge-filter.nft` keeps multicast DNS off the mesh port, so each node answers its own phones under the same name. dnsmasq answers the name too, for a phone that asks it. `go.<domain>` stays. `SIMULATED`: unit tests, and `bridge-filter.sh` with avahi-daemon 0.8 in network namespaces: without the rule the second node became `mule-2.local` and the first answered the second node's phone; with it each phone heard only its own node. Untested: a real iPhone and Android phone (validation part B), the secure pages' certificate warning from that address | P2 | Validation part B |
| B-96 | The administrator's own TAK package (Program Owner, 2026-12-30, a stretch goal). Built 2026-12-30 (final sprint, part 4): `ftx_own_package.py` checks an upload on the setup page (a zip, a TAK manifest, no file name that leaves the package, no link, 50 MB at most, 500 MB unpacked at most), keeps it on the host, and lists it with the phones' uploads, so the standby copies it over any link and offers it after a takeover. `offer()` is the hook the join page's layers step lists. `SIMULATED`: unit tests on the checks, the setup page's upload and download through its real server on loopback, and the copy and takeover with the standby's real copying code. Listed in step 3, Layers, of the join page and the connection page on 2027-01-01, with a test that fails without it. Left: the page checks in Chromium, and iTAK, ATAK and WinTAK importing a real package (validation parts B and E) | Stretch | Validation parts B and E |
| B-110 | Chats that reach a TAK app at 0, 0 (found 2027-01-01, BB-138, BB-184). A TAK app makes the sender of a chat a contact at the chat's point, and iTAK moves the map there when it is opened. Two kinds still go at 0, 0: a chat from the browser map by someone who shared no place (`group_chat_xml`; "Messaging must not require disclosing a location"), and a chat from LoRa (`build_geochat`), whose sender's last position the gateway often knows. Route: the LoRa sender's last position where the gateway has it; for the browser, a place only if the person shared one. Which point to use when none is known is the Program Owner's | After the exercise | Unit test per kind, then validation part B on iTAK |
| B-111 | The TAK-style browser map (Program Owner, 2027-01-01: "Build the ones that fit", gaps 1, 9, 10 and 11 of the browser map's comparison with TAK). Built 2027-01-01: a switch on the setup page, off by default, kept as `tak-map.json` and copied to a replacement host; the access answer carries it and, only while on, the person's own name (`ftx_browser_position.access_reply`). On: always dark, a north badge (no Track Up), the own box with name and connection and, after **Find me**, place, accuracy, speed and heading when the phone gives them, with a blue arrowhead on the map and nothing sent, and the map's centre in decimal degrees (no MGRS). `SIMULATED`: unit and Node tests, OpenTAKServer-UI's own `tsc` on the patched source, page checks in Chromium on GitHub at 320 px, phones and a PC, light forced dark, on and off. Left: a real phone (V-77) | Stretch | V-77 |
| B-112 | A tap on a person opens a short card (name, team and role, when last heard, **Chat**, **Centre**) instead of the table of every field, and a **People** list of everyone on the map (gaps 4 and 6). **Chat** opens chat with that person chosen. No radial menu. Built 2027-01-01, on the B-111 switch. `SIMULATED` as B-111 | Stretch | V-77 |
| B-113 | People as circles in their team colour with ATAK's role letter (TL, HQ, S, +, FO, R, K9) instead of arrows (gap 7), dimmed when old as before; a camera keeps its picture. Built 2027-01-01, on the B-111 switch. `SIMULATED` as B-111 | Stretch | V-77 |
| B-114 | Switches in the layers menu for **People** (with their cameras' view), **Points and circles** and **Lines**, only for what the map already draws (gap 8). Circles stay with points: OpenTAKServer's map puts them in the same layer. Built 2027-01-01, on the B-111 switch. `SIMULATED` as B-111 | Stretch | V-77 |
| B-115 | `mule.local` is the one address for setup, joining, the browser map and video, with a menu on every page (Program Owner, 2027-01-01: "the one stop shop"). The name is the TAK host's address on every node (`templates/avahi-hosts`, dnsmasq), is in the web certificate (`ftx-browser-tls.sh renew` replaces one without it) and serves the same pages as `ots.<domain>`, which TAK apps, the other nodes and phones that cannot open `.local` keep using. `/` is a start page (`ftx_go.home_page`) in place of OpenTAKServer's. The browser map gets the menu from `templates/map-menu.js`, which nginx adds, so the pinned map is unchanged. Replaces B-95's own-node answer. While the TAK host does not answer, `ftx_web_name.py` gives `mule.local` each node's own address, so a phone gets a page that says what is happening, and gives the name back at the host's first answer. `SIMULATED`. Untested: a real iPhone and Android phone | Should | V-13, V-62 |
| B-116 | The Operations page for the administrator (Program Owner, 2027-01-01: the live map "even though we only have two nodes for now", "Always topo", "No list", and "I want a log of important things over the mesh"). Built 2027-01-01 and 2027-01-02: `ftx_operations.py` (run by `ftx-operations.service` on the TAK host) writes one summary every 10 s from the TAK database, read only, and the radios (`ftx_radios.py`, `ftx_operations_links.py`, the nodes' files from `ftx_where.py`); `ftx_operations_words.py` says it in words and `ftx_operations_page.py` shows it at `/setup/operations`: emergencies with where they are, what needs the administrator, the topographic map that fits itself (`ftx_operations_map.py`, zoom 16, 19 by hand), people longest silence first, "Quiet" after 10 minutes unheard, links between nodes, and "Not current since" on a summary older than 45 s. It never says everyone is accounted for. The log (`ftx_operations_log.py`, `/setup/operations-log`) keeps emergencies, joins, people going quiet, nodes and links, then who sent pins and messages to whom, never the text. The standby's status page says whether it hears the main node on LoRa and could take over, and, while it cannot reach the host, when a takeover would start; it shows no names or positions (`ftx_standby.py`). "What you can do" (`templates/do.html`) is in every page's menu, and a notice beside the Join button says what administrators can see (`ftx_look.NOTICE`). `SIMULATED`: unit tests, `test/ftx-2027-iec/operations_layout.py`, and two virtual nodes without LoRa. Left: the standby's rows with real LoRa radios, the page with real phones, and "emergency heard" with its time on the standby, only if the LoRa program can give it safely | Should | V-85, V-86, V-87 |
| B-117 | One list of what the administrator can turn on, "Before the exercise" (Program Owner, 2027-01-01: "Yes for 1-3"). Built 2027-01-02: `ftx_before.py`, at `/setup/before`, linked from the top of the setup page. Each row reads the feature's own switch and leads to it; one that cannot be read says "Not known". `SIMULATED`: `test_ftx_before.py`. Left: reading it on a real phone | Should | V-13 |
| B-118 | Ideas from the reviews of the Operations page, left out on 2027-01-02 so the page could be finished: a signal view for choosing where a node stands, how links and people changed over time, a sign-in that can look but not change, a sound for a new emergency, one button that saves the log and the nodes' state for support, a map of where LoRa was heard, a list of expected names (the Program Owner chose none for this exercise), and "Emergency heard at" on the standby. None is started | After the exercise | none |
| B-96 | The administrator's own TAK package (Program Owner, 2026-12-30, a stretch goal). Built 2026-12-30 (final sprint, part 4): `ftx_own_package.py` checks an upload on the setup page (a zip, a TAK manifest, no file name that leaves the package, no link, 50 MB at most, 500 MB unpacked at most), keeps it on the host, and lists it with the phones' uploads, so the standby copies it over any link and offers it after a takeover. `offer()` is the hook the join page's layers step lists. `SIMULATED`: unit tests on the checks, the setup page's upload and download through its real server on loopback, and the copy and takeover with the standby's real copying code. Left: the join page lists it (part 2 of the sprint), the page checks in Chromium, and iTAK, ATAK and WinTAK importing a real package (validation parts B and E) | Stretch | Validation parts B and E |
| B-100 | ATAK voice (FINAL-SPRINT.md part 5, step 2): a Mumble server from Debian's `mumble-server` package on the TAK host for the Vx plugin, joined to the browser map's voice channel. Built 2027-01-01 (final sprint, part 5), a switch of its own, off by default: `ftx_voice.py` runs the server while ATAK voice is on, with its settings beside the lines of `mumble-server.ini` that explain them, and joins it as two clients, **Browser-map** for the browsers' voice and **SuperUser** to put out anyone whose link is HaLow alone. Recording refused, no database kept, the TAK server's certificate, a password made once and shown on the setup page. `SIMULATED`: unit tests, and `voice_run.py mumble` with Mumble's own 1.5.735 server and pymumble 1.6.1 as the phone. Left: Vx on a real Android phone (O-23), Debian's own package on a Pi, and whether Vx trusts the TAK server's certificate | Stretch | O-23, then fixes |
| B-101 | Voice settings in each person's Android connection file (FINAL-SPRINT.md part 5, step 3). Waits for O-23: Vx's preference key names are known only from its own export on a phone, and `VOICE-BENCH.md` says not to guess them | Stretch | Small, after O-23 |
| B-105 | The validation test of the final sprint (FINAL-SPRINT.md, part 7). Built 2027-01-01: `VALIDATION-TEST.md`, 87 steps in parts A to G (V-77 added with B-111, V-85 to V-87 with B-116), and `test/ftx-2027-iec/validate.py` (`sim`, `mule`, `watch`, `record`, `report`). `SIMULATED`: `test_validate.py`, against a fake node that refuses anything but a read; part A run on the sprint's cloud machine. Left: parts B to G with the Program Owner, on the two nodes | Before the install, 2027-01-06 | Parts B to G, about 7 hours and a day outside |
| B-106 | Neither of BB-121's two records of where the gateway waited can be made on purpose on a real node (found 2027-01-01, writing the validation test). The `radio stuck` line is written only when a call to the radio has not returned after 35 s, and every thread's stack only when the main loop stands while the process runs. Stopping the gateway with SIGSTOP stops both, so validation steps V-45 and V-46 show only systemd's watchdog and the status page. Both are seen on a node only if the gateway stops by itself (V-47). A drill that holds one radio call, or the main loop, on purpose, off by default, would show them before the exercise. Not built | P2 | 1 session |

### Phone routing (B-34)

From the Program Owner's request. The node
checks three things in order and stops at the first row that fits.

| Order | Checked | State | Page |
| --- | --- | --- | --- |
| 1 | MULE | Setup mode | Setup: the Wi-Fi password first, then host or client |
| 2 | MULE | Configuring, restarting, or setup failed | Progress, or what went wrong |
| 3 | MULE | TAK server not answering | Node status, with what still works |
| 4 | Phone | Never connected to TAK from this phone | Join: the person's app, certificate and login (B-36) |
| 5 | Phone | Certificate issued, no TAK connection yet | The last steps for their app |
| 6 | TAK link | Connected before, not now | "Open your TAK app", then reconnect help |
| 7 | TAK link | Connected, nothing arriving from the phone | Location permission and position reporting |
| 8 | TAK link | Data arriving, the phone confirms none back | Connection check |
| 9 | TAK link | Data both ways | The browser map, or "Open your TAK app" |

**Built on 2026-12-19, not yet on a node or tried with a phone**
(`os/ftx-2027-iec/ftx_go.py`): one address, `http://go.ftx.lan`, and the root page
of every node. Rows 1, 3, 4, 6 and 9 are told apart. Rows 2, 5, 7 and 8 are not:
a phone there gets the join page (5) or the browser map (7 and 8). A short
page that says where to go opens by itself when a phone joins the Wi-Fi, because
the node answers the phone's internet check. Until 2026-12-21 that was the join page
itself, which is now on https and cannot open in that window. After the page was shown,
the check is answered as passed, or an
iPhone with mobile data on keeps looking these names up there and finds nothing
(seen 2026-12-19). The cost to test: the phone then believes this Wi-Fi has
internet, so its other apps may get none until it leaves.

**Rows 5 to 7 on the page itself, 2026-12-26 (unit tests only).** The join page and a
person's own page now ask the node every 5 s (`/phone.json`, answered only about the phone
that asks) and show whether its TAK app is connected and has sent a position, with what
to do if not. The position is one other than 0, 0 that this connection sent, not how old
it is. Row 8 is still not told apart.

A signed-in administrator goes to the setup page in rows 4 to 9.

**What the node can read.** Seen on a Pi 4 host on 2026-12-18 for its own
gateway's connection; no phone was connected. `ss -ti` on port 8089 gives, for
each address, the bytes received, the bytes the other end acknowledged and the
time since data last arrived. OpenTAKServer also keeps a last status for each
device, but do not use it: four synthetic phones still read `Connected` a minute
after they closed. nginx sees the browser's address, which links the browser to
the TAK connection on the same phone.

#### Limits the design has to handle

- A phone may suspend its TAK app when the person switches to the browser, so a
  closed connection is not proof of a fault. Use the last few minutes, not this
  instant, and word row 6 as a next step, not an error.
- Acknowledged bytes show that the phone's network stack got the data, not that
  the app displayed it. Do not call it delivery.
- A quiet exercise sends little. Row 8 needs data that was sent and left
  unacknowledged, not just silence.
- An address is not an identity: a phone can change it, and someone can copy
  it. Use it only to choose a page. Never show a name, a password or a
  connection file because of it.
- A phone on a client node is known to that node. The TAK connection is on the
  host, so the client node needs the host's answer, and a page of its own when
  it cannot reach the host.
- The window a phone opens on joining a Wi-Fi is not the full browser, and how
  it treats this node's certificate and a missing internet is untested. An
  `https://` address of another site cannot be redirected without a certificate
  warning.
- Check again while the page is open, so it moves on when the state changes, but
  never while the person is filling in a form.

**Proof wanted:** a unit test for each row and for the order of the rows; then
each row seen on an iPhone and an Android phone, including a switch from the TAK
app to the browser and back.

## 8. Continuation

Use `ftx-2027-iec`. Recheck the exact combined candidate in the
WAN-denied lab. Retain the two-node recovery path as the exercise scope.
General host ranking and additional nodes stay on the wider roadmap.
Use O-1 and then O-15 to begin physical acceptance. Record all three
paths independently before degradation. Rehearse seven days before
the exercise. Epic 5 remains open through the demonstration.
