# FTX 2027 laboratory run

The end to end check of an FTX node on an ordinary Linux machine, after
`os/ftx-2027-iec/install.sh --lab`:

- `lab-up.sh` starts the installed services by hand, for a machine without
  systemd as PID 1, on a bridge holding the node address. In the isolated
  replica trial, Python starts the native listener in its own session
  so the test can stop the listener and its forked workers together.
- `pi-arch.sh` installs a TAK host on Debian 13 arm64, the Pis' system, in
  a container on GitHub's arm64 runner: it makes the offline kit, installs
  every Debian package the install scripts name, runs `install.sh --lab` and
  the WAN-denied smoke test, then rebuilds the host from the kit in a fresh
  container with no network and checks the same Python packages and the
  same smoke result. The Pis' processor and system, not a Pi: no Pi kernel,
  radio, Wi-Fi or systemd as PID 1.
- `setup_layout.py` renders every setup page (the first setup's three steps,
  the host page with 24 accounts, six radios heard, three nodes waiting and a
  callsign warning, new users, the map plan and the disconnect review, with
  each folded section opened as well) from the real
  code with synthetic inputs. On three emulated phones, at 320 and at 768
  CSS pixels wide it checks for sideways scrolling, for any button, field or
  list smaller than 24 by 24 CSS pixels (WCAG 2.2, 2.5.8), the disconnect
  controls, channel replacement confirmation and map taps on three tiles back
  to their pixels. It then signs in through the real page server on
  loopback, so the page carries its real content security policy, and
  repeats the map taps under it. Its own CI job, inside a network namespace
  with only loopback. No map download or real phone is involved. The installed login check
  runs separately.
- `operations_layout.py` draws the Operations page for an administrator with 20
  made-up people: calm, two emergencies at once (one without a position) with a
  quiet person far away, mule 2 away, old data, and nobody yet. On two phone widths
  and a PC, light and dark, it makes the checks above. Then it zooms, drags, sets a
  place and loses the MULE through the real page server. `SIMULATED`. It runs in the
  same CI job. `--out DIR` keeps the pictures.
- `soak.py` runs a compressed exercise day on the lab host: eight
  synthetic phones stay connected for 30 minutes, send a position every 10
  seconds and take turns at All Chat. Six faults are spread through it: the
  TAK connection service, the CoT parser, OpenTAKServer, RabbitMQ and
  PostgreSQL each killed outright, and every phone's connection cut at once.
  `lab-up.sh`, re-run 10 seconds later, stands in for systemd's `Restart=`,
  and 30 seconds after that the soak applies `ftx_heal.py`'s RabbitMQ rule
  as its timer would.
  It fails if any fault takes more than 180 seconds until every phone again
  sees every other phone, if any chat sent outside a fault and its recovery
  is lost, or if a service stops when no fault is running. Memory, database
  and log sizes are sampled each minute and projected to a 12-hour day. Its
  own CI scenario; `test_ftx_soak.py` tests what it decides.
- `validate.py` goes with the validation test, `docs/experiments/ftx-2027-iec/VALIDATION-TEST.md`
  (final sprint, part 7). `sim` runs part A, the unit and script tests of each part, and says
  PASS, FAIL or NOT RUN for each with its counts; a skipped test is never counted as passed.
  `mule` is a read-only check of a real node over SSH; every command passes `read_only` first.
  `watch V-NN` watches one step while a person does it. `record` notes a step done by hand, and
  `report` makes one page with the version and the date. It takes passwords and positions out
  of all it prints. Only V-32 writes: two test accounts, removed again. `test_validate.py` tests
  it against a fake node that refuses anything but a read.
- `range_log.py` is for the outdoor range walk (O-26), not CI. One of our radios stays put and
  records how strongly it hears another of ours being carried around it. It then estimates where
  the one that stayed is, and how far off that was. It records only the radios named, never
  content, and sends nothing. The file holds real places: keep it out of the repository.
- `fresh-card-rehearsal.sh` drives the fresh card rehearsal
  (`docs/experiments/ftx-2027-iec/FRESH-CARD-REHEARSAL.md`) from the PC that runs the
  virtual machines: `check`, `install` (the Quick start's one line), `area` (reads the
  exercise area from a file outside the repository) and `teardown`. Before it runs anything
  on a machine it checks over SSH that the machine is a virtual machine, not a Raspberry
  Pi, not named by a node address, and carries `/etc/fml-rehearsal-vm`, and refuses
  otherwise. `test/unit/ftx_fresh_card_rehearsal.bats` tests those refusals with a fake
  `ssh`. Not CI, never a node.
- `lab_smoke.py` drives the node the way a phone does, with synthetic clients:
  administrator password replacement, enrollment over 8446, mutual-TLS CoT on
  8089, chat between two clients, tile and offline-map delivery. Stage at
  least one MBTiles file before running; an empty map store is a failed
  prerequisite, not a passing smoke test. Only HTTP 410 passes the retired
  signup check. Issue the same account through the administrator API
  before testing login, enrollment and revocation. The unit tests
  in `test/unit/test_ftx_lab_smoke.py` exercise these reporting paths.
  Future scenarios reuse `enroll_clients`, `sa`, `geochat`, `cot_connect`
  and `EventReader`; keep one reader per stream across observation windows.
  `matching_chat` matches message IDs and retains duplicate deliveries.
  These helpers are for synthetic lab participants, not a live exercise.
- `phone-check.test.mjs` runs `templates/phone-check.js` on a stand-in for the page after
  the join form, in Node: the four steps are marked done when the MULE says it saw them, or
  when the person taps **Done** or **Skip this step**, and the path is finished only then.
  The stand-in is built by hand, so it shows the script's logic, not the page's layout.
- `onboarding_run.py` goes through joining as a new person with a phone would,
  using only what the instructions say, and fails where a phone would: missing
  names, a certificate for another name, a capitalized account, another person's
  file. Run it as root on the TAK host before asking anyone to try a phone. It
  makes two `run_` accounts and deletes them, and turns joining with a code on and
  off again if it was off. It also checks the page after the form (the four steps, in
  order), that the same browser back on the join page is shown who joined, that
  OpenTAKServer's sign-in, dashboard and video pages lead a participant to ours, that the
  MULE sees a map tile asked for, and that `go.<domain>` offers a phone on TAK both the map
  and the join. It cannot tell how iTAK or ATAK itself behaves.
- `two_teams_run.py` walks two teams to a node from a computer on the exercise
  Wi-Fi and compares every phone's map with where people really were. It also
  checks that the node shows itself where its strongest phone was.
- `load_run.py` keeps up to 20 synthetic people on the real nodes for hours from a
  computer on the exercise Wi-Fi, moves them between the nodes with `--far`, and
  counts lost messages, gaps and cut connections. It deletes its `load_` people at
  the end, or at the start of the next run after a crash. It says nothing about how
  many phones a node's Wi-Fi can hold.
- `live_picture_run.py` checks that people see each other join, move, talk, mark,
  leave and come back, and that a message to one person reaches only them. Run it
  as root on the TAK host with `onboarding_run.py` beside it. With `--far` and its
  relay on another node, two of its three phones are reached across the link
  between the nodes. It makes three `run_` accounts and deletes them.
- `recording_run.py` records the live camera with the real, pinned MediaMTX on a
  computer, ffmpeg standing in for the phone, and checks that two turns give two
  recordings that play, that killing MediaMTX mid-recording leaves a file that
  plays, and that running out of room stops recording while the live video goes
  on (FINAL-SPRINT.md part 3). `--cost` compares MediaMTX's processor time with
  recording off and on. Its result is `SIMULATED`: a kill is not a power cut.
- `voice_run.py sim` sends ffmpeg's Opus through push-to-talk voice behind the node's
  own nginx settings on a computer, and checks that two browsers hear each other
  packet for packet and in turn, that a talker is cut off at 30 seconds, and how many
  packets ten people taking turns miss or get late (FINAL-SPRINT.md part 5).
  `voice_run.py node` does the last against a real TAK host, beside `load_run.py`,
  which counts the chat that is late. `voice_run.py mumble` joins two browsers and a
  plain Mumble client (pymumble 1.6.1, installed for the test only, with opuslib)
  through ATAK's way in, with Mumble's own 1.5.735 server in Docker or the node's
  `--server`. Its results are `SIMULATED`; with ATAK's Vx plugin it is untested.
- `atak_run.py` puts real ATAK on two Android emulators, imports each person's file
  as the card says, and checks that both appear by callsign, get the maps and read
  each other's messages. It drives the screen, so another ATAK version or screen
  size may need new positions. Its result is `SIMULATED`.
- `pins-twin.py` passes map pins between two simulated Meshtastic radios
  through the LoRa gateway's code, both apps' forms both ways (backlog B-20).
- `team_marker_noise.py` counts how often GPS error alone moves someone in or out of
  the team marker, at each distance the setup page offers.
- `alert-twin.py` raises and ends a TAK emergency between two simulated radios while
  positions wait: each must cross within 15 seconds, once, with its name and place.
- `radio-full-twin.py` fills one simulated radio with 40 packets at once, first
  through the library as the gateway used to, then through the gateway's radio thread
  (BB-121). It fails unless the library held the caller and the gateway was not held.
  On 2026-12-30 the library held it 54.5 s in all and 7 s at once.
- `radio-swap-twin.py` pulls the gateway's simulated radio, checks the gateway
  stops, then plugs a second radio in its place and checks it is set up and the
  gateway comes back on it (backlog B-22). The radio swap tests in
  `test/unit/test_ftx_setup.py` exercise the gateway pre-start tool with a
  synthetic replacement. They inject file and directory sync failures and
  check the complete node record, retry and gateway link (O-11).
- `dm-twin.py` sends direct messages both ways between a phone on node B and a
  person behind node A while HaLow is down, through node B's gateway and two
  simulated radios, and checks the other phones on node B do not get them.
  The same pair carries three marked texts for the B-18 standby check.
  A temporary host writes the wizard list, exports a synthetic snapshot
  and supplies its files locally to the standby pull. Each packet has to
  arrive at the standby radio. Its gateway relays the first, counts a
  refusal without relaying the second, then relays after **Allow**.
  This tests neither the download transport nor physical radios.
- `remote-twin.py` lets people leave the Wi-Fi one after another, each having missed
  ten pins, while someone on TAK chats: every pin has to arrive and no chat may wait
  over 15 s. Then 20 direct messages go each way with a TAK app phone and with a bare
  radio, and none may reach anyone else (backlog B-53, B-54). `DEPARTURES` sets how
  many leave.
- `failover-twin.py` sends the TAK host's heartbeat between two simulated
  radios on the nodes' channel, with its keyed hash, and lets the takeover
  check decide: a heartbeat made with another key and one with an old
  counter are not recorded; no takeover while the host is heard on LoRa, a
  takeover after 3 minutes of simulated monotonic silence, the old host
  stepping down (backlog B-26).

- `radio-preference.sh`, on a Linux VM with batman-adv, as root (not CI): which of
  two links between two nodes is used, the ALFA stand-in or the HaLow one, as the
  first loses more and more, and that it is used again afterwards (`FML-ADR-092`).
- `large-file-path.py`, on a Linux VM with batman-adv, as root (not CI): a file over
  50 MB waits while HaLow is the only path between two nodes, stops when the path
  turns to HaLow, and arrives once the Wi-Fi link is back (`FML-ADR-092`).
- `hardware-hwsim.py`, on a Linux VM with `mac80211_hwsim` (not CI): makes adapters
  with odd names and different abilities, and checks what the setup page's finder
  says about each. `SIMULATED`.
- `mesh-hwsim.sh`, on a Linux VM or machine with `mac80211_hwsim` (not CI):
  two nodes from the renderer's own files, linked by batman-adv over an 802.11s
  mesh and an Ethernet cable, each with its access point, and a phone on node
  B reaching the host on node A (backlog B-13), and a third node in setup
  mode joining by radio with the host's join code. The host takes its address
  through its start-up gate, and node B, starting as a host that comes back,
  finds it over the mesh and holds the address back (BB-37), both by
  `host-gate-hwsim.py`, which runs the gate's own code in a node. A Wi-Fi mesh
  stands in for HaLow.

- `host-gate-networkd.sh`, on a disposable VM whose network systemd-networkd
  manages (not CI, never a node): the TAK host's start-up gate (BB-37) against
  the machine's own networkd, with the host's rendered `br0` files: a lone
  host, a host whose address another holds, the address race, and a serving host
  that loses its address to an old one and takes it back (BB-104).

- `bootstrap-cold-boot.sh`, with Docker that can run a privileged container (not
  CI, never a node): the TAK host's web front end stays closed until the
  administrator password is replaced (B-6), through real boots with systemd as
  PID 1: a failed bootstrap, a failed server, a working one, and a failed
  restart on a running host. OpenTAKServer is a stand-in.

- `mesh-device-bind.sh`, with Docker that can run a privileged container (not
  CI, never a node): a mesh radio's supplicant stops when the radio is unplugged
  and starts again when it is plugged back in (PR #296), with systemd 255 and
  udev, a veth standing in for the radio. `--without-device-conf` and
  `--without-wants` leave one half out.

- `ap-health-hwsim.sh`, on a Linux VM with `mac80211_hwsim` (not CI): the
  access point check (BB-42) against a real hostapd, with a phone stand-in
  that tries to join in each state the check judges.

- `bridge-filter.sh`, as root on a Linux machine with nftables and avahi-daemon
  (not CI, never a node): two stand-in nodes, each a bridge with its access point
  port and its mesh port `bat0`, cabled to each other, a phone on each, and the
  renderer's own `bridge-filter.nft` and `avahi-daemon.conf`. Without the rules
  node B becomes `mule-2.local` and node A answers node B's phone; with them each
  phone hears only its own node, TAK's multicast still crosses, and a phone with
  an address in the node join range reaches nothing (B-25). `mdns_ask.py` asks
  for the name as a phone does.

Every result is `SIMULATED`. No radio, no phone, no Raspberry Pi. The recorded
run is in `docs/experiments/ftx-2027-iec/VERIFICATION-AND-BACKLOG.md`.

## WAN-denied lab smoke (Epic 1.3)

Use a disposable Linux VM, not a field node or a shared development host.
Install the lab software and stage at least one map before the test. Stop
any existing lab services (including PostgreSQL, RabbitMQ and nginx) in the
VM before entering the isolated lab. The lab checks RabbitMQ and the
OTS listener separately. The local hostname needs to resolve to the
same loopback address as the Erlang services. Both isolated runners
bind a private hosts file in the mount namespace for this reason.
The new PID namespace does not see
processes in the parent namespace. The test uses the VM's installed files,
database and configuration, so take a snapshot first.

### HTTPS identity in the disposable lab

Prepare the exercise service certificate with the deployment guide's
**Local CA trust** procedure. In a disposable VM use the issue and select
steps from the Lint workflow's Chromium staging step. The selected
snippet belongs at `/etc/nginx/snippets/ftx-browser-tls.conf`. Do not
reconfigure a field node for this trial.

In the isolated runners only, `lab-up.sh` bind-mounts a temporary copy
of the nginx site. It reuses the validated browser snippet for 8446
enrollment and 8443 Marti. The client checks the exercise CA and the
requested service DNS SAN before sending enrollment credentials. A
common name alone fails. Enrollment and the retired signup check refuse
redirects. Port 8089 checks the separate OTS-issued DNS SAN
`opentakserver` against the exercise CA. This is not evidence that 8089
matches the deployment domain. Wrong-name controls require an explicit
hostname mismatch on all four TLS listeners.

The installed site, native certificate and signing keys remain unchanged.
Running the strict client against the default site can fail on a name
mismatch. Keep that failure visible. Check both native phone platforms
and the restored host separately before considering a field change.

From the repository root on the disposable VM:

```sh
sudo unshare --mount --net --pid --fork --mount-proc --kill-child \
  /opt/fml-ftx/ots-venv/bin/python test/ftx-2027-iec/offline_smoke.py \
  --secrets /etc/fml-ftx/ots-admin.env --out /tmp/ftx-offline.json
```

The runner checks that it is PID 1 and has only loopback before starting
the lab. The bridge created by the lab is allowed, but no uplink or default
route (IPv4 or IPv6) is allowed. The existing smoke scenario runs inside
that same namespace with the server processes. The result records the
isolation checks and returns the smoke exit code. Failure to create a
namespace or satisfy its prerequisites is not a passing offline run.

This demonstrates the single-node lab's WAN independence when executed.
It does not qualify physical Wi-Fi, a second node, browser assets, handset
GPS, real radios or physical reboot. Those remain separate scenarios.

## Interrupted setup (B-16 and O-11)

Use a disposable isolated guest and synthetic settings only. Compare a
clean boot with a reset after each of the deployment, node and secrets
writes. Start the rendered path watcher with only the private recovery
record in `/etc/fml-ftx`. Check that the installer receives the entire
original selection once. A competing wizard request cannot replace it.
Verify host and access inputs separately, including secret scope. Check
the wizard refuses reads and writes while recovery is incomplete.
Keep the pending file and all credentials out of evidence.

Observe setup exit, installation and the eventual service restart
separately. An input-only replay with a stand-in installer gives no
evidence of successful installation. See the deployment guide for the
physical battery swap and failure procedure.

## Bootstrap and account revocation (Epic 2.5)

The isolated workload job checks the Marti roster over 8443. It enrolls
two synthetic devices on one account, keeps both key pairs in separate
temporary directories and records whether the first still works after
the second enrollment. This observation grants no revocation credit.
After the account block and nginx reload, require 403 for both devices.
Enroll a replacement under a separate synthetic account. Require 200
for the replacement and the unaffected control, and 403 again for both
previous devices. These HTTP checks cover fresh requests only.

On 8089, first prove delivery to an established client. After blocking,
require both previous certificates to complete TLS and then see EOF
without application data. Silence fails. Use a fresh replacement chat
received by the control to observe whether the established client still
receives traffic. A missing message alone gives no cutoff credit.
Stop the isolated listener group and require closure on both original
sockets. Start it again, repeat both denials and require new position
and chat delivery between authorized clients. This checks the installed
listener directly. Test the deployed service restart and phone recovery
separately.

The same job verifies each original chain with OpenSSL against only
the lab CA. It checks the current time and then a verification instant
one second past the leaf's encoded expiry. An issuer error alone does
not count as a client expiry refusal. This offline check changes no
clock and does not demonstrate handset or live listener expiry behavior.

The authority's nginx unit depends on the existing administrator bootstrap.
The lab startup script runs bootstrap before starting nginx. Bootstrap
rejects the upstream default password as a configured password and confirms
it no longer works. Test failed bootstrap on a disposable fresh system;
verify that its participant-facing HTTPS listener does not start. The
systemd dependency also delays the authority's map portal on failure.
The startup dependency does not independently qualify live reconfiguration.

The native smoke scenario checks fresh login and an existing HTTP session
against deactivation of its own synthetic account, then reactivates it.
The existing session test fails if access persists. No real accounts are
modified. This is not a WebSocket, native stream or distributed revocation
test. Restore the lab snapshot after running.

## Credential continuity after restore (Epic 2.6)

CI adds `--check-replica` after the workload ladder. In the same
disposable lab, `replica_smoke.py` checks the node approval route through
nginx with a missing and an unknown grant. It requires distinct denials,
no configuration and no caching. The trial refuses an existing export
directory. With the synthetic archive published, both the manifest and
archive route have to refuse missing and unknown grants with empty,
uncacheable denials. On each export, check the setup page through
nginx before and after administrator login. Only the signed-in page
shows the UTC export time and warns that standby receipt is unconfirmed.
Keep the response, session cookie and digest out of evidence.
Reach the same listener by its unnamed IP address
with a dummy grant and require certificate rejection during TLS. An HTTP
denial or an outage fails this check. The normal standby pull then
fetches the new copy by the configured DNS name
through nginx. Check its complete manifest and digest against the export.
The lab first presents it to a disposable state directory with a later takeover
number. That attempt fails before any database command. The positive
control restores into a fresh database and private file tree using a
separate initial state directory.
It skips database deletion and delays ownership changes until the account
rows, administrator file, CA, browser pair and key permissions match.
A second unprivileged OTS web process serves the restored database on
an ephemeral lab port using the restored TLS material. Three ordinary accounts
first enroll and prove login. Their TLS contexts use the CA retained in
the original host's private settings and verify the restored browser
hostname. This exercises the trust input for a returning host, without a
real role change. Deactivate one before export and one after.
Both fail fresh login at the source. The first restore denies the first
and accepts the second, demonstrating a missing change. Never promote
this deliberately stale fixture. Export again under the same takeover
number, pull into the retained directory, then restore into a second
fresh database through the promotion path. In private directories use
the installed host as the source of the standby shape and final manifest.
Require a hold on the installation boot. Simulate a new boot identifier
and check the real isolated bridge before starting the restored web test.
The installer and machine restart are omitted. Require denial for both
blocked participants and fresh
login for the unaffected third participant. Each login uses its own
session and participant certificate. An outage or unexpected error
does not count as a successful denial. No check here establishes how
current a disconnected standby is. This tests password login
over client TLS, not certificate revocation at the native CoT listener.
The lab shares PostgreSQL and does not demonstrate automatic promotion,
native reconnect or radio behavior. The following owner procedure applies.

The restore filters the archive table of contents to leave the destination
PostGIS extension comment with its owner. The temporary insert grant on
its spatial reference table is revoked after import. SQL errors stop restoration
before credentials are copied. A failed restore can still leave a partial
database on the standby. Keep it offline and retry from a known snapshot.
The extracted archive and database dump stay private to the restoring
user. Only the table of contents is shared with the postgres group.

Use the existing B-26 standby laboratory on disposable nodes. Before taking
the snapshot, prepare the hostname-valid web leaf, enroll synthetic native
clients, create a synthetic browser account and deactivate a separate test
account. Record the expected account states, snapshot time and service name.
Keep credentials and trust material outside the repository.

After restoring and starting the replacement authority with WAN disconnected:

- Verify the existing administrator password works and the default does not.
- Reconnect previously enrolled synthetic native clients without re-enrollment.
- With the original public CA installed, verify the HTTPS hostname and chain
  and sign in with the pre-existing browser account; do not bypass warnings.
- Verify the previously blocked account remains blocked, including the
  existing client certificate on the Marti API.
- Record whether browser sessions require a fresh login. Session-token
  continuity is not assumed and the browser participant client is not yet
  implemented.
- Separately restore a local synthetic archive without a browser leaf.
  Confirm that a standby-only leaf is not retained. Require the next
  HTTPS pull to fail if the host serves only the legacy certificate.
- Measure the snapshot age and record changes made after the snapshot as
  potentially lost, including account creation and revocation. A stale
  snapshot is not proof of current authorization.

The replica unit suite exercises actual archive export and restore, the
browser leaf selection helper with synthetic OpenSSL material, and the
blocked-account map. Database commands are substituted; these tests do not
establish a real SQL restore, service startup, handset trust, or distributed
revocation. The above live test remains required.

## Standby transfer interruption (O-11)

Use synthetic copies with distinct export times, data and refused radios.
On a disposable standby, interrupt local publication before and after
the manifest change and again after the archive rename. Check the
recovered checksum against the committed manifest, then check the actual
radio refusal file. A verified older copy is expected only before the
new manifest commits. Repeat after a successful pull and orderly shutdown.

With an interrupted transfer pending, damage the only matching copy.
The standby gateway pre-start command should fail repeatedly until a
verified copy is available. Confirm startup and refusal enforcement
after repair. Repeat without an interruption marker to show that
unrelated backup damage does not stop ordinary gateway startup.
Re-render the standby unit first. Exercise host and other access roles
separately to verify they have no standby pre-start step.

## Status freshness

Run `node --test test/ftx-2027-iec/portal-status.test.mjs` to exercise the
portal script with a fake clock. The timer unit supplies the expected
poll period and scheduling allowance. These cases do not measure node
latency or demonstrate message delivery.

## Experimental browser check-in (Epic 3.3)

The browser UI overlay adds a single-fix sharing control. It is not a
background tracker. The pinned OTS adapter is installed locally and
turned on by `ots_config.py` (`FTX_BROWSER_POSITION_ENABLED`) since 2026-12-29.
Without that setting in the OTS config.yml it is off.

Test with synthetic coordinates and ordinary test accounts. Verify that
disabled, anonymous, blocked, administrator, wrong-origin, oversized,
invalid and identity-injection requests are rejected. Confirm the
browser reads no location until the person presses the button that says who
will see it. Verify a second request is throttled, no arbitrary identity is
accepted, the server reuses one EUD per account, and a collision fails.
Observe a broker acceptance separately from actual parser persistence
and native client receipt. Confirm the last point is shown as historical
after it ages; the stale display policy is still outstanding. Inspect
the existing map and event subscription visibility and revocation
boundaries before allowing real participant data. Test with WAN denied.

## Experimental browser group chat (Epic 3.4)

Native TAK is the primary operational interface. Browser chat is for people
without a TAK app. `ots_config.py` turns it on (`FTX_BROWSER_GROUP_CHAT_ENABLED`,
`FTX_BROWSER_HISTORY_ENABLED`) since 2026-12-29. As in OpenTAKServer, people in
no group share chat with everyone else in no group, and a group's chat stays in
the group (B-67).

Assign synthetic sender and receiver accounts explicit enabled native
group IN and OUT memberships through OTS. Include a separate account
with no matching OUT membership.
Open the browser map before transmitting.

- Confirm disabled, unauthenticated, blocked, cross-origin and privileged
  accounts cannot open a stream or submit a message.
- Send native broadcast chat and confirm the authorized browser receives
  it, while the unrelated account does not. Reverse the direction and
  verify receipt on a native client without requiring browser location.
- Confirm direct, mission, non-chat and malformed events never appear.
  Exercise sender mismatch and duplicate message IDs.
- Remove the receiver's OUT membership and deactivate its account during
  an active stream. Verify reception stops and the browser clears its list.
  Exercise sender revocation, logout and changes during routing.
- Exercise a second stream using the same account, disconnect and
  reconnect, broker failure, and WAN denial. Record missed messages.
  Verify temporary queues disappear and no unfiltered history is exposed.
- Characterize concurrent connections and server resource use. The
  experimental queue and stream bounds are not verified capacity limits.

Verify actual native receipt and parser persistence separately from broker
acceptance. The pinned parser discards zero-coordinate points and the
chat model requires a point reference; characterize this without inventing
a participant location. Live reception does not repair that persistence
issue. Historical replay and server-side send throttling remain open.

### Direct chat (Epic 3.5)

Use the same disposable lab and explicit IN/OUT memberships. Connect two
browser accounts without sharing their location. Refresh contacts and
select an eligible native or browser device. Verify direct send and
receive for native-to-browser, browser-to-native and browser-to-browser.
Check UID and callsign addressing separately on ATAK, iTAK and WinTAK.
An unrelated account and a group-only receive stream must never receive
the directed message. Try an ineligible UID, cross-group sender, ambiguous
alias and revoked recipient; reject unauthorized attempts. Verify an
unavailable contact refresh does not turn a draft into a group message.
Exercise the shared process-local limiter and ensure rejection is not
reported as delivery. Check actual native receipt and persistence
separately from broker acceptance; no historical replay is implemented.

### Browser recovery (Epic 3.7)

On a disposable WAN-denied lab with synthetic participants, open the
participant map and opt in to live chat. Interrupt the local network,
then restore it. Verify socket and snapshot indicators independently,
refresh of the latest participant positions, stale/unknown labels,
and no automatic message or location retransmission. Exercise delayed
and out-of-order points, undated and future timestamps, and removal
of a participant from the snapshot. Confirm the map never invents a fix.

Test heartbeat silence, normal subscription renewal, broker failure,
exhausted retries, manual disconnect, tab suspension and resume.
Deactivate the account or remove group membership during recovery and
verify reception stops; test explicit HTTP map denial and cleanup.
Measure message gaps, resource use and restoration time with native
and browser clients. These are test cases, not demonstrated results.

## Native client workload (Epic 1.4)

After the functional smoke scenario passes on a disposable, provisioned lab
with OpenTAKServer running, execute the workload with synthetic users only:

```sh
sudo /opt/fml-ftx/ots-venv/bin/python \
  test/ftx-2027-iec/client_workload.py \
  --secrets /etc/fml-ftx/ots-admin.env --host ots.ftx.lan \
  --maps-host maps.ftx.lan --clients 8 --rounds 3 --window-seconds 10 --out /tmp/ftx-load.json
```

Start with two clients before increasing the population to eight or sixteen.
These are experiment inputs, not approved performance specifications. The
administrator API is local by default; the CoT/enrollment endpoint is
configurable. Each round sends one synthetic position and one group chat per
client, then observes all client streams concurrently for the chosen window.
The report counts expected peer chat deliveries, unique deliveries, missing
messages, duplicates, closed streams and elapsed time. Missing or duplicate
messages fail the scenario; this is a functional characterization criterion,
not a production delivery-rate requirement. Each round also checks the current
synthetic position from every other client and compares served tiles
with the staged map while client streams are being read. Missing
positions, absent maps or mismatched tiles fail the round. The aggregate
report includes load generator CPU seconds per round and Linux process
peak resident memory in KiB since startup. Neither measures the server
or Pi. Earlier chat-only summaries remain readable.

The workload changes the lab's account and TAK state. Restore the disposable
lab snapshot or tear it down after testing. Do not run it on a field node or
publish its raw service logs. The report contains aggregate counts rather
than credentials, callsigns, locations or message payloads.

This initial scenario is native-only, one authority endpoint and one lab.
Distributed endpoints, browser workloads and server resource sampling
remain follow-on scenarios.

For the WAN-denied progression, add `--workload-dir /tmp/ftx-loads` to
the isolated smoke command on a disposable VM. Supply a new directory.
Only a successful smoke starts the two-client workload. The runner
checks isolation before and after each workload and stops on failure.
CI provisions a separate runner for this progression and exports only
the collector summaries for the smoke and the three workloads. The
source revision is the checked-out commit, including a PR test merge.
A failed run cannot qualify the ladder. Each round prints the client count,
expected peer deliveries, position and chat counts, missing and duplicate
chats, closed streams and the map verdict. Read these totals in the job
log when a failed step stops the run before summary export. A missing
delivery alone does not identify its cause.

Lab startup resolves the local
Erlang node offline and stops at the first failed RabbitMQ or OTS
readiness check. Inspect service logs only inside the disposable lab.

## Evidence export (Epic 1.5)

The existing node collector writes private diagnostic archives, not
repository evidence. Files are created with owner-only permissions and
an existing archive is never overwritten. Raw logs, configuration and
node names remain local even after the collector's best-effort redaction.

For synthetic smoke or workload results, the same collector can generate
an allowlisted aggregate summary without collecting any node logs:

```sh
umask 077
python3 os/ftx-2027-iec/ftx_collect.py \
  --evidence /tmp/ftx-load.json --evidence-kind native-workload \
  --source-commit "$(git rev-parse HEAD)" > /tmp/ftx-summary.json
```

Use `--evidence-kind smoke` for the ordinary or WAN-denied smoke output.
Supply the actual full source SHA used for the run, not the current
checkout's SHA if the two differ. The exporter checks the SHA's shape;
it does not establish provenance independently.

The summary retains fixed schema fields, aggregate counts, verdicts,
synthetic workload parameters and durations. Arbitrary strings, map names,
identities, message contents and logs are not copied. Malformed metrics or
inconsistent workload verdicts cause rejection. Export success means the
summary is valid, not that the underlying test passed. Review the summary
and its supporting provenance before any repository publication; this is
not a general-purpose anonymizer or a substitute for evidence requirements.

## Compiled participant UI smoke (Epic 3 closeout)

On a disposable provisioned lab, stage the exact reviewed compiled UI
artifact and install the verified local CA into the browser's trust store.
Before isolation, use the Chromium staging step in the Lint workflow
to install Playwright, Chromium, Pillow, zxing-cpp and PyYAML on the test
host. The layout check reads the synthetic node file with PyYAML.
The decoder and browser are test tools only. Use a synthetic ordinary
account and the existing isolated namespace with only lo and br0, no
IPv4 or IPv6 default route. Set the two browser test environment variables
privately, then run:

```sh
python test/ftx-2027-iec/browser_ui_smoke.py \
  --origin https://ots.ftx.lan --disposable-lab
```

The compiled browser test also checks that the native iTAK settings route
denies anonymous reads. After login it checks the exact server-only response
against the configured exercise origin and CoT port. In each viewport
it opens the iTAK dialog, checks the whole canvas is in view and decodes
the rendered screen in memory. Only one symbol containing the exact
settings passes. It records no image or code, requests no ATAK token
and does not test a phone camera or native import.

If the staged map configuration uses a distinct verified local map HTTPS
origin, supply it using the optional maps-origin argument. The browser
uses real login, socket and snapshot responses, not an injected login
flag or fake map API. It exercises portrait, landscape and desktop layouts
with synthetic location permission denial. The browser answers one access
read itself, as a server that refuses, and the test requires no location
read. Pressing the button again exercises the
denial message and retry control without reading a real position. It tests
native details tools, focus restoration and fullscreen
or its unsupported fallback. It blocks unexpected external HTTP
requests and unsolicited position/chat publication and fails the
scenario if any are attempted. Namespace checks bracket the run.
A failing case records the viewport, stage, exception type, allowlisted
HTTP status codes and request policy categories;
do not publish browser traces or credentials.

This is a browser smoke, not a handset, chat delivery, overlay race,
session revocation or distributed recovery qualification. In job
153959269524 the compiled application passed all three viewports
both before the simulated interruption and after reconnection.

### Account access on the participant map

The signed-in OTS adapter reads the caller's ordinary participant role,
enabled group directions and existing browser feature switches. Its
same-origin access view returns action names only. It creates no EUD,
sends no message and asks for no location. The result is a snapshot,
never a credential. The browser discards it on disconnect or refresh.

The compiled browser run expects chat and location sharing, which
`install.sh` turns on (`ots_config.py`), and no live video, which it does not.
The isolated history run checks permission changes on removal of send
and receive membership, administrator exclusion and deactivation. The
Node test exercises a delayed reply after disconnect. Keep the real
handset checks separate.

### Recent history (Epic 3 closeout)

The separate Offline FTX history job opts its disposable authority into
both flags. After the ordinary smoke, `history_smoke.py` checks group
and direct history over HTTPS, a peer, a late joiner, sender and receiver
group removal and the existing
session of a deactivated account. The other jobs keep the defaults.
The job also requires a live browser event stream to receive a control
message, emit revocation and close after OUT removal. A separate stream
checks account deactivation. The HTTPS login check runs after bootstrap.
Native sessions, handset behavior and startup races remain separate.

Only on the disposable lab, enable FTX_BROWSER_HISTORY_ENABLED alongside
the existing browser chat flag. Start with synthetic ordinary accounts
and explicit groups. The history response rechecks each contributing
sender and the recipient
after projecting the rows. A change observed at that check denies the
whole read. This is not an atomic guarantee across network delivery.
Verify messages sent while an authorized browser
is disconnected appear after reconnect, with native group and direct
messages tested separately. The direct recipient must be the enrolled
browser identity. Confirm a newly added member cannot retrieve earlier
messages, and a removed member or replaced account cannot retrieve
previously granted records. Revoke sender IN and receiver OUT access
separately. Try ambiguous direct aliases, anonymous routes, duplicate
message identifiers and legacy records without captured grants. None
may bypass authorization. Verify the 64-message output bound, no raw
grants or location data, and history clearing on disconnect.

Run against the real pinned OTS parser, database and broker after both
local schema migrations; check duplicate row handling and standby
restoration. Reset flags and restore the lab snapshot afterwards.
The history window is bounded across recent captured rows, not a
guarantee that every missed message can be retrieved.

## WAN-independent data-flow CI

The Lint workflow now provisions the pinned FTX stack and the compiled
UI artifact while WAN is available, stops provision-time services, then
cold-starts the stack in a fresh PID, mount and network namespace with
no host uplink. A separate access-node bridge and two EUD namespaces
attach through two independent batman-adv hard links and two access
links; none has a default route. Native TLS
enrollment and bidirectional position, group chat and direct chat use
the actual OTS process, and PostgreSQL must retain the location-free
chat rows.
The remote EUD also reads actual map bytes, tiles and node status.
Nominal traffic must pass with both IP links present before testing each
surrogate in isolation, then both down. Single-link loss uses netem on
both ends of one virtual link. Both devices remain administratively up.
This models a lost medium. Administrative shutdown of the primary member
failed separately in job 153940492980. The regression now stops each
member, then separately removes each veth pair. It invokes the same
reconciliation as the status timer on a synthetic manifest and tests
chat, positions and map tiles over the survivor. Isolation of the
survivor forces fresh traffic over the returned path. The lab invokes
the repair directly, so timer timing and networkd interaction remain
physical acceptance items. Restoring the IP links must permit
the existing certificate to reconnect and receive new data.

The required check is **WAN-independent FTX data flow**. The access
bridge is a wired surrogate, not a second installed MULE operating
system or a radio simulation. This gate does not prove HaLow, LoRa,
Wi-Fi association, native handset behavior, B-local map serving,
distributed failover or historical access. The same check now stages a
test-only Chromium installation and the public exercise CA before
isolation, then runs the compiled browser smoke from EUD B.
This runner uses the [disposable HTTPS
site](#https-identity-in-the-disposable-lab) and strict enrollment name
checks. Physical and browser qualification remain separate. CI artifacts contain aggregate
synthetic results only; no raw service logs or credentials.

### The bat0 anchor and the unanchored control

Each node's bat0 starts with a peerless dummy member, `bat0anchor`,
outside the bridge, as installed (`templates/anchor.netdev`,
`ftx_mesh.py`). It keeps each node's batman-adv originator address fixed
when a radio stops. The lab builds it by default and checks it is the
primary on both nodes before and after the run.

Without it the first radio is primary. Stopping that radio gives the
node a new originator address, and its peer kept routing B's clients to
the old one until it would be purged, up to 200 s. That was the
intermittent failure at `halow stopped` on #296, #312 and #315
(`ftx_mesh.py` quotes the kernel source). To reproduce it, run the
same command in a second fresh, disposable lab with `--unanchored` and
a separate output file:

```sh
sudo unshare --mount --net --pid --fork --mount-proc --kill-child \
  /opt/fml-ftx/ots-venv/bin/python test/ftx-2027-iec/wan_data_flow.py \
  --unanchored --out /tmp/ftx-comparison.json \
  --browser-python /opt/ftx-browser-test/bin/python
```

Compare `stable_primary` and `icmp_wait_s` in the summaries. The probe
clock starts after any explicit repair and ends with a reply. A timeout
prints the elapsed time and attempt count before failing. Measure
application recovery separately from fault onset through fresh delivery.
A fast ping alone cannot establish service recovery.

## Bearer qualification and degraded operation

Follow [the bearer acceptance matrix][bearer-acceptance] for the
physical Pi 4, Heltec HaLow, RAK Meshtastic and Alfa Wi-Fi hardware.
The hosted gate exercises two actual batman-adv hard interfaces
with veth stand-ins, and the existing mesh and LoRa probes also
run on relevant PRs. They are not interchangeable with RF evidence.
Do not inject faults before the nominal functional checks pass.

[bearer-acceptance]: ../../docs/experiments/ftx-2027-iec/BEARER-ACCEPTANCE.md
