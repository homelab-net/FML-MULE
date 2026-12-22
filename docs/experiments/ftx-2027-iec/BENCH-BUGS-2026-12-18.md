# Bench bugs, 2026-12-18

Found while a Raspberry Pi 4 was set up as the TAK host from an iPhone. Fix
them in the pull request that adds this file, one commit each, and tick them
here. No transcript is filed: these are bench notes, not `HARDWARE-VERIFIED`
evidence.

Pull request 333 already fixes the LoRa gateway's certificate access and the
installed commit reading `unknown`. Do not fix those again here.

## Order

| Done | ID | Bug | Why this order |
| --- | --- | --- | --- |
| [x] | BB-1 | The clock goes back at every restart without internet | Wrong time breaks certificates and dates positions wrongly |
| [x] | BB-2 | The status page hides a service that keeps failing | It hid a dead radio gateway |
| [x] | BB-3 | The same password is accepted for the Wi-Fi and the administrator | Every participant gets the Wi-Fi password |
| [x] | BB-4 | A refused host form loses what was typed | Costs time on a phone |
| [x] | BB-5 | A mistyped setup address opens the OpenTAKServer login | Sends a new user to a login they do not have |

Then the second list, found later the same day by a radio test and a review of
the code from eight user and application viewpoints. "Run" means the fault was
reproduced, on the Pi or with the repository's own code. "Read" means the code
path was traced but not run: reproduce it with a failing test first, and strike
the row if it does not fail.

| Done | ID | Bug | Known by |
| --- | --- | --- | --- |
| [x] | BB-6 | A second node cannot join the host by cable | Run |
| [x] | BB-7 | NetworkManager takes the mesh radio down at start, and nothing retries | Run |
| [x] | BB-8 | The status page reads `ok` for a mesh radio that is down | Run |
| [x] | BB-9 | One impossible position stops the LoRa gateway | Run in part |
| [x] | BB-10 | Setup requests can overwrite or delete each other | Read |
| [x] | BB-11 | The page says saved or requested when the step failed | Read |
| [x] | BB-12 | A failed configuration locks the node | Read |
| [x] | BB-13 | The setup page cannot read the duplicate callsign report | Run |
| [x] | BB-14 | Setting the clock back stops phone positions over LoRa | Run |
| [x] | BB-15 | Adding users while TAK restarts loses the new passwords | Run in part |
| [x] | BB-16 | A client node that fails to take a new Wi-Fi password never retries | Read |
| [x] | BB-17 | A standby can take over with an old copy and not say so | Read |
| [x] | BB-18 | A takeover that fails part way blocks every later one | Read |
| [x] | BB-19 | The end-of-exercise wipe stops at its first step on a client node | Run in part |
| [x] | BB-20 | The gateway loses messages without a log line | Read |
| [part] | BB-21 | The participant page is wrong or silent on points people need | Read |
| [x] | BB-22 | The exercise name is not escaped on the participant page | Run |
| [x] | BB-23 | Approved nodes cannot be removed, and a standby without a radio is not flagged | Read |
| [x] | BB-24 | The HaLow installer changes the boot files before it needs the internet | Read |
| [x] | BB-25 | OpenTAKServer lists phones as connected after they have gone | Run |
| [x] | BB-26 | The status page confirms a clock that is 44 s slow | Run |
| [x] | BB-27 | A HaLow HAT and a USB mesh radio can swap interface names | Read |
| [x] | BB-28 | Nothing on the status page shows a weak power supply | Run |

A tick means the code is changed and its unit test failed before and passes after.
No fix here has run on a Pi yet unless its section says so.

Start with BB-6 to BB-9. BB-6, BB-10 to BB-12, BB-15 and BB-23 also change
`ftx_setup.py`. BB-3 and BB-4 change `ftx_setup.py`, which the setup page redesign (pull
request 332) rewrites. Do them after it merges, or on its branch.

## BB-1: the clock goes back at every restart without internet

- **Seen:** 16,032 s (4 h 27 min) slow after one restart and 17,107 s after the
  next. Both times the node started again at about 14:25 that day.
- **Cause, from the Pi's journal:** "System time advanced to timestamp on
  /var/lib/systemd/timesync/clock: Fri 2026-12-18 14:25:03 MST". systemd reads
  that file's time at start. The installer replaced `systemd-timesyncd` with
  chrony, so nothing updates the file any more.
- **Worse than it looked:** the TAK certificates are made during setup, so a clock that
  goes back to before then makes them not valid yet. After the 20:04 restart the Pi
  read 14:37 and its certificates began at 17:03. The gateway failed its certificate
  check 38 times, and a phone has to pass the same check. The gateway collects the
  phones' clock samples, so the host could not correct itself either. Setting the
  clock fixed it at once.
- **Fix:** keep that file's time current, for example from the existing
  `ftx-clock` timer and at shutdown. Update it only while the clock is not
  behind the file, so that a wrong clock cannot pull it back. The clock must
  still show as unconfirmed after a start: the saved time is only a better
  guess, and a power cut still costs the time the node was off.
- **Proof:** unit tests for an advancing clock and a clock behind the file;
  then on a Pi, a restart with no internet that comes back within a few
  minutes of the real time.

## BB-2: the status page hides a service that keeps failing

- **Seen:** the gateway had failed and restarted more than 40 times while its
  row read `unknown`, the same as a service that is still starting.
- **Cause:** `unit_active` in `ftx_status.py` maps only some `systemctl
  is-active` answers. A unit waiting for its next automatic restart answers
  `activating`, which becomes `unknown`.
- **Fix:** report `bad` once a unit that is not active has restarted several
  times (`systemctl show -p NRestarts`). Keep `unknown` for a first start: the
  RAK4631 needs about 90 s after a restart.
- **Proof:** unit tests for a first start, a restart loop and a unit that
  recovered. A recovered unit must read `ok` although its count is not zero.

## BB-3: the same password is accepted for both

- **Cause:** nothing compares the two. `setup_host` and `set_ap_password` in
  `ftx_setup.py` each check only length and that both boxes match.
- **Fix:** refuse a match in both places: when the host is set up, and when the
  Wi-Fi password is changed later. Say which password each box is for and who
  gets it. Never log or show either one, and count a comparison with the
  administrator password against the existing sign-in limit if it uses
  OpenTAKServer's login.
- **Proof:** a unit test for each refusal, and for two different passwords
  being accepted.
- **Done**, with one limit: the Wi-Fi password is readable by root only, so if the
  node restarts between the Wi-Fi password and the host's form, the form cannot
  compare them. A later Wi-Fi password change is always compared.

## BB-4: a refused host form loses what was typed

- **Seen:** in Safari's engine at iPhone size, a short password emptied the
  exercise and Wi-Fi names. From its code, the redesign still does this:
  `host_form_page` takes the message but not the form.
- **Fix:** put back everything except the passwords, escaped, and open "More
  options" if something in it was filled in.
- **Proof:** a unit test that a refused form returns the names, escaped, and
  never a password.
- **Done** in the redesigned page.

## BB-5: a mistyped setup address opens the OpenTAKServer login

- **Seen:** `https://ots.ftx.lan/setupL` opened that login on a node still in
  setup mode, where nobody has an account. `/setup` without the last slash is
  correct: it redirects.
- **Cause:** `location /` in `nginx-ots.conf` answers every unknown path with
  the OpenTAKServer page.
- **Fix:** in setup mode, send `/` and unknown paths to `/setup/`. Leave the
  host's normal behaviour alone. This is the first step of routing people to
  the right page (backlog B-34, pull request 331).
- **Proof:** a render test for both modes; the API, `/setup/` and the map paths
  must not be redirected.

## BB-6: a second node cannot join the host by cable

- **Run:** on a Pi 4, with each node in its own network namespace and a virtual
  cable between them. Host reached: 0 of 4 pings after 8 s and after 45 s. With
  the fix below: 4 of 4. Not yet run between two Pis.
- **Cause:** `uplink_for_join` adds `bat0`, but setup mode has already rendered a
  `bat0` that is a port of `br0`. The add fails with "File exists", which is
  ignored, and the join address lands on a bridge port, where replies to it are
  not delivered.
- **Fix:** take `bat0` out of `br0` before the port joins it, which also keeps the
  open setup Wi-Fi off the host's network. Turn bridge loop avoidance off when
  `bat0` has to be created: left on, the host did not answer at 10 s and did at
  45 s. Check each command's result and show a failure on the waiting page.
- **This fix did not hold.** Three virtual nodes with the real installer and
  `systemd-networkd`, same evening: 40 ms after the cable attached, networkd put
  `bat0` back in `br0` and dropped the join address. The namespace test had no
  networkd. The corrected fix is in the bug hunt pull request that follows.
- **Proof:** a join on running nodes with networkd, then two Pis.
- **The waiting page** now shows the reason the root step wrote to
  `uplink-error.txt`.

## BB-7: NetworkManager takes the mesh radio down at start

- **Run:** at start the mesh came up on 5180 MHz and 10 s later NetworkManager
  claimed `wlan1` and it dropped. `wpa_supplicant` then repeated "Avoiding join
  because we already joined a mesh group" for the next five hours. With `wlan1`
  set to unmanaged it came up at once.
- **Cause:** `install.sh` lists only `br0`, the access point and the uplink in
  `ftx-unmanaged.conf`. The mesh radios are missing. The stock
  `wpa_supplicant@.service` also has `Restart=no`, so one failed start is final.
- **Fix:** list every `mesh_links` interface, add a restart drop-in, and rejoin a
  mesh interface that stays without carrier.
- **Proof:** a render test; then a restart of a Pi that keeps the mesh up.

## BB-8: the status page reads `ok` for a mesh radio that is down

- **Run:** both mesh rows read `ok` while `wlan1` was down and not in `bat0`.
- **Cause:** `mesh_presence` checks that the adapter and its driver exist.
- **Fix:** a new row checks that it is a mesh point, has carrier and is in `bat0`. It
  gives the number of neighbours, and zero is not a fault: the node may be the only
  one. The channel is not compared.

## BB-9: one impossible position stops the LoRa gateway

- **Run:** a position with latitude `nan`, `inf` or `500` passes `_pli`, and
  `encode` then raises `ValueError` or `OverflowError`. **Read:** `run` does not
  catch either, so the process ends.
- **Fix:** refuse a position that is not finite or not on the globe, and let one bad
  message cost only that message.

## BB-10: setup requests can overwrite or delete each other

- **Cause:** there is one `request.json`. Most actions replace it without looking,
  and a map install deletes it by name when it ends, which can remove a Wi-Fi
  password or refuse-radio request made meanwhile.
- **Fix:** claim a request by renaming it before work starts, delete only that file,
  and queue or refuse a second request.
- **Now:** the root step renames a request before it starts. One more can wait behind it,
  and a further one is refused after 5 s.

## BB-11: the page says saved or requested when the step failed

- **Cause:** for the Wi-Fi password and "disconnect everyone", the root step prints
  its failure to the journal, which a restart clears. Only map installs write a
  result the page reads. An administrator can believe a leaked password was
  changed or a blocked phone was dropped.
- **Fix:** every root action writes a result, and the page shows it. Until then the
  page says "working", not "saved".

## BB-12: a failed configuration locks the node

- **Cause:** `configure.failed` makes every setup page answer "Setup failed. Keep
  this node isolated and check storage." Nothing in the code clears it except the
  teardown, which also deletes the deployment.
- **Fix:** show what failed and offer a retry that keeps the entered settings.
- **Done:** the failed record keeps the chosen settings (root only), and the page says
  where configuring stopped: the installer's own `install.sh:` line, or the stage and
  kind of error, never other output. "Try again with the same settings" answers only
  on the setup Wi-Fi and runs the same configuration again. Not tried on a Pi: if the
  installer stops after the Wi-Fi has already changed, the setup Wi-Fi may be gone,
  and the page then cannot offer the retry.

## BB-13: the setup page cannot read the duplicate callsign report

- **Run:** a file made the way OpenTAKServer makes the report is `ots:ots 0640`,
  and the `ftx-setup` user gets "Permission denied". The page then shows nothing.
- **Fix:** give the report the `ftx-setup` group, and log a failed read.

## BB-14: setting the clock back stops phone positions over LoRa

- **Run:** after the clock went back 4 h, the translator dropped the same phone's
  next positions, and still did an hour later.
- **Fix:** use `time.monotonic()` for intervals and ages. Keep wall time for CoT.

## BB-15: adding users while TAK restarts loses the new passwords

- **Run:** `add_users` lets a connection error through. **Read:** the page handler
  does not catch it, so the reply is lost together with the passwords of the
  accounts already made, and there is no reset (backlog B-36).
- **Fix:** record the outcome for each name and always show the ones created.
- **Done:** accounts already made are always shown. The one that got no answer is
  shown with its password and "may exist"; the rest say "not tried".

## BB-16 to BB-18: copies, passwords and takeover

- **BB-16:** `set_password` writes `secrets.env` first. If a later step fails, the
  next check sees the new value and stops. Write it last, or keep a pending marker.
- **BB-17:** after the host's clock goes back (BB-1), its new copies look older than
  the one the standby holds and are refused, with exit code 0. A takeover checks
  the epoch, not the age. Make a refused copy visible and order copies by a counter.
  Now each copy is numbered above the last one whatever the clock says, a refusal is a
  red row on the standby, and the fetch exits with an error.
- **BB-18:** a takeover that fails before `stage_role` leaves `role.pending`, and the
  next check then exits each time. Roll it back, or record the fault and retry.
  Now a failed restore is undone and tried again, and a red row says so. A change that
  stops after the new role is written still waits for a person.

## BB-19: the end-of-exercise wipe stops at its first step on a client node

- **Run:** `systemctl stop` on a unit that is not installed exits 5. **Read:** the
  teardown names the TAK units on every node and stops on any error.
- **Fix:** stop only the units that are installed.

## BB-20: the gateway loses messages without a log line

- Held messages older than 120 s are dropped with no log or count.
- With no read timeout, a host that loses power looks connected, so messages are
  counted as sent until TCP gives up.
- A background task that ends with an error is never noticed, and the watchdog
  keeps reporting a healthy service.
- A chat too long for LoRa is refused in the log only. The sender is not told.
- **Fix:** drops are logged and counted, and a failed task ends the process so that
  systemd starts it again. The kernel drops a server connection whose data stays
  unacknowledged for 30 s. The sender of a long chat gets a notice from the gateway.
  Messages sent in the time before a dead server is noticed are still lost.

## BB-21: the participant page

- It says positions and messages are "deleted after the exercise". The guide keeps
  the record on the host for 30 days. The Program Owner sets the wording.
- It tells iTAK users to check the settings on their card. The card has no server
  name, port or SSL setting.
- Only the Android step mentions mobile data. Add the iPhone step once tested.
- It does not give the settings a personal radio needs, such as full position
  precision, without which the guide says markers are about 3 km off.
- A phone whose clock is ahead is told to ask about the node's clock.
- **Now:** all but the mobile data step for iPhone, which waits for a test on one. The
  record wording is the participant card's.

## BB-22 and BB-23

- **BB-22:** `_fill` puts the exercise name into HTML as typed. Escape it.
- **BB-23:** a node's number is never freed, so a replaced node uses up one of nine.
  Add "Remove this node". Also warn when the node approved as standby has no LoRa
  radio: it can never hear that the host is gone, so it never takes over.
- **Done:** the host page's Nodes card has "Remove a node", which frees the number once
  the administrator ticks that the node is wiped or off. The removed node keeps the
  passwords it was given, and a standby keeps the CA key; the form says so. Approving
  the standby says that it needs a LoRa radio, and the standby's status page has a red
  row while it has none. The host cannot see the standby's radios, so the warning is
  on the standby.

## BB-24: the HaLow installer

- **Cause:** `install-on-pi.sh` writes the kernel and `config.txt`, and only then runs
  `apt-get`. Without internet it stops there, and the next start uses the new
  kernel without the HaLow programs.
- **Fix:** install the packages and build the programs first, then change the boot
  files last. `--programs` takes the programs another Pi built, for a node with no
  internet.

## BB-25: phones listed as connected after they have gone

- **Run:** four synthetic phones closed their connections. A minute later the
  `euds` table still said `Connected` for all four, while `ss` showed only the
  gateway on port 8089. Their rows also stayed after the accounts were deleted.
- **Fix:** do not use `last_status` for phone routing (backlog B-34) or a people
  list (B-36). Use the open connections on port 8089.
- **Checked:** only the participant map reads it, and it fades people by the age of
  their position, so a stale `Connected` does not make anyone look present. No code
  change; the rule is recorded with B-34.

## BB-26: a clock that is 44 s slow reads as confirmed

- **Run:** the host was about 44 s behind two computers on internet time, with the
  source `administrator` and the row `ok`. How it became slow is not known.
- **Fix:** show when and by whom the clock was set, and compare it with each phone
  that opens the setup page. Warn above a few seconds.
- **Now:** the status row says who set the clock and when, and turns bad when three
  phones agree that it is more than 5 s off. The participant page tells a phone when
  its clock differs from the node. The setup page now compares the host with the
  administrator's phone the same way, once the clock is set, and shows a warning card
  above 5 s. How the host became slow is still not known.

## BB-27: a HaLow HAT and a USB mesh radio can swap interface names

- **Cause:** the kernel numbers `wlan1` and `wlan2` in the order the drivers start, so
  either radio can get either name at any start. Each name has its own channel and
  program settings, so after a swap neither radio joins.
- **Fix:** name the radios by their driver: `halow0` and `wmesh0`. The installer moves
  a node file that has the old names.
- **Proof:** render tests; then a Pi with both radios, restarted several times.

## BB-28: nothing on the status page shows a weak power supply

- **Run:** after a restart at about 20:04 the host's kernel logged "Undervoltage
  detected!" 20 times in 10 minutes. The Pi carried a RAK4631 and a USB mesh radio.
  Its supply and cable were not recorded.
- **Fix:** a power row, from `vcgencmd get_throttled`.
- **Left to do:** find a supply that stays above the limit with every radio sending. A
  HaLow HAT takes its power from the Pi too. Whether the weak supply has anything to
  do with the RAK4631's silence after a start is not known.

## For the setup redesign (pull request 332)

Both the current pages and the redesign still have these:

- "Make this the TAK host" has no review step, and the names cannot be changed
  afterwards. Show a summary first.
- Waiting nodes are listed by address and age only, yet the first one approved
  becomes the standby and receives the CA key and administrator password. Show the
  role beside the approve button and let the administrator choose it.
- "Start the map pull" is offered without internet, over an empty map.
- "HaLow", "operating class", "radio key" and "Local CA trust" are not explained.
- Status rows say `bad` without saying what to do next.

## Radio check, same day

The equipment was in one server rack, nearly touching. Antenna types, orientation
and power were not recorded, so no figure here says anything about range.

| Path | Result |
| --- | --- |
| Wi-Fi mesh, 5180 MHz | pi-mule-2's beacon received by the second Pi's ALFA |
| Wi-Fi mesh, 2412 MHz | Same, at -1 to -5 dBm, with a temporary configuration |
| Mesh link between two nodes | Not tested: the second Pi does not run this build |
| Meshtastic, RAK4631 to T1000-E | 3 of 3 direct messages received; delivery report seen for 1 |
| Meshtastic, T1000-E to RAK4631 | 3 of 3 received; one was reported to its sender as failed |
| USB serial to both radios | Opened and read; firmware 2.7.26 on both |
| Four synthetic phones over the host's Wi-Fi | Enrolled; 12 of 12 chat copies in under 0.4 s |
| The same phones' traffic out over LoRa | 8 of 8 sent; an SDR saw a burst 1 to 2 s after each |
| HaLow | No hardware yet. The kernel and driver bundle builds, and its tests pass |

The two radios do not share a channel key, so only direct messages were tried.

The synthetic phones ran on a third computer through a USB Wi-Fi adapter. They are
not iPhones or Android phones and say nothing about either app. The SDR measured
power only: it did not decode the packets.

The HaLow bundle holds kernel `6.12.21-v8-halow+` with the Morse driver,
batman-adv, bridge, dummy and `mt76x2u` modules. It has not been started on a Pi.
The Pis run 6.18.50, and Morse publishes no 6.18 branch of its Raspberry Pi kernel,
so repeat the basic checks after the change.

One 30 s SDR scan of 902 to 928 MHz, uncalibrated and indoors, had the fewest strong
bursts from 923 to 928 MHz. Use it as a starting point for the HaLow channel, not as
the choice.

## Found by the two-node run, 2026-12-19

Two Raspberry Pi 4 nodes, joined by cable, then linked over 5 GHz and LoRa only,
with eight to twelve simulated phones. Bench notes, not `HARDWARE-VERIFIED`.
No real phone, distance or HaLow was involved.

| Done | ID | Bug | Seen | After the fix, same two nodes |
| --- | --- | --- | --- | --- |
| [x] | BB-43 | An empty Ethernet port holds every start for 2 minutes | The wait for the network gave up after 120 s. A host restart then comes close to or passes the standby's 3 minutes | 0.4 s. The longest gap between heartbeats in a host restart was 79 s, against 131 s |
| [x] | BB-44 | A second clock setting changes the clock's speed | chrony corrected by 500000 ppm; the host gained 7 s a minute | Three settings in one run, speed unchanged |
| [x] | BB-45 | Phone readings from before a restart set the clock | The host went 85 s the wrong way | Old readings not used |
| [x] | BB-46 | The host checks its clock against the phones once only | A clock 155 s slow stood with four phones showing it | A clock set 60 s wrong was corrected within 4 minutes. Twelve phones connecting at once then read 6 s behind, from late messages, so each phone now counts by its quickest recent message |
| [x] | BB-47 | Heavy chat stops the LoRa gateway | 48 chats a minute: up to 142 s between heartbeats | Up to 83 s, no message dropped |
| [x] | BB-48 | A join stops if the joining node's page is closed | The approved node did nothing until its page was opened again | The node now asks the host every 5 s by itself, page open or not, and configures once when approved; the page says it can be closed. A unit test that approves with the page closed fails without the change. Not yet on a node |
| [x] | BB-49 | After a takeover the new host still copies maps from itself | A failed service on the status of a working host | The installer turns the timer off, as it does the other two |
| [x] | BB-50 | A phone that reconnects loses messages | With its old session still open it got 5 of 12 positions. When the old one closed, its group and mission routes went too. The LoRa gateway's session for a phone did the same once the phone connected itself | 12 of 12 with the old session open, after it closed, and after connecting again |
| [x] | BB-51 | Without an Ethernet cable a node never takes the host's time | chrony's network script marked the host offline before the node had its address; the clock stayed 149 s behind the host's | Restarted with no cable: the node followed the host within a minute |
| [x] | BB-52 | Names on the node seem not to exist for some lookups | pi-mule-1 answered an iPhone's IPv6 and HTTPS lookups for `ots.ftx.lan` with "no such name", though the IPv4 one worked, so a phone could give up on it | "None of that type" for every service name, with dnsmasq 2.90 in an isolated network. Not yet on a node |
| [x] | BB-53 | A name typed on a phone makes an account that half works | The keyboard capitalized it. The person could sign in without the capital, but the server then refused to make their connection file: "Invalid username" | New names are saved in lower case, and the field no longer capitalizes |
| [x] | BB-54 | iTAK does not join with a user name and password | First real iPhone, 2026-12-19: it failed, and no sign-up request reached the server. Likely BB-56; not confirmed | The setup page now gives each person a connection file by a private link. `SIMULATED`: a synthetic phone joined with it on a virtual node. A real iPhone then joined with iTAK 2.12.3 (2026-12-19, through pi-mule-1) |
| [x] | BB-55 | Anyone signed in can make or download another person's connection file | OpenTAKServer 1.8.4 checks only for a sign-in on both, and the file holds that person's private key | Only the setup page makes one, and it deletes the server's copy at once. A second person was refused on a virtual node and on pi-mule-2 |
| [x] | BB-56 | A phone refuses the TAK server's certificate | It was made out to `opentakserver`, not the `ots.ftx.lan` phones are told, and lasts 3,650 days where an iPhone takes at most 825. The synthetic phones asked for the internal name, which hid it | The installer renews it for both names and 800 days, with the same key and authority, so phones already enrolled keep working. On both Pis 2026-12-19; a synthetic phone joined |
| [x] | BB-57 | The first message typed after joining is lost without a word | OpenTAKServer 1.8.4 learns who a phone is from its first position and drops everything sent before it. A real iPhone's chat, 27 s after it connected, was refused and reached nobody (2026-12-19). The synthetic phones always sent a position first, which hid it | The server keeps up to 50 early events and sends them on right after the first position. The onboarding run now types before its first position |
| [x] | BB-58 | A person who joins or comes back sees nobody until the others next report | OpenTAKServer 1.8.4 sends a phone only what happens after it connects. A real iPhone that was not moving reported every 3 minutes (2026-12-19) | A phone that arrives is shown the last position of everyone connected, if it is under 10 minutes old and their groups allow it. Since 2026-12-22 it is also sent the points shared with everyone while it was away (`SIMULATED`) |
| [x] | BB-59 | Nobody is told when a person leaves | OpenTAKServer reports it only to the person's groups, and nobody here belongs to one | It now tells everyone in that case, as for everything else the person sends. The connection's process also waits until the report is sent: it used to exit first, and the report was lost in most tries |
| [x] | BB-60 | A phone that goes out of range counts as connected for 15 minutes or more | The server waited for the operating system to give up on the connection, and what it sent meanwhile was lost | It gives up after 60 seconds without an answer, or up to two minutes if something is sent to the phone meanwhile (62, 62 and 117 s on a virtual node). Direct messages sent after that wait for the phone to return; those sent in between are still lost. A locked iPhone may also be reported as gone: `UNVERIFIED` |
| [x] | BB-61 | Two accounts whose names differ only in capitals hide the whole account list | OpenTAKServer allows both. The setup page took it for a damaged list, so no one could be blocked or given a new file. A blocked person could also join again by changing a capital (bench, 2026-12-20) | The list shows both, and a new name that matches an account apart from capitals is refused as taken |
| [x] | BB-62 | The join page opens again on a phone that has already joined | Each node kept its own list of phones that had seen the page, and a restart emptied it. An iPhone asked through one node and was marked on the other (bench, 2026-12-20) | The host keeps the list, other nodes ask it, and it survives a restart |
| [x] | BB-63 | The host called a clock that was 2 min 9 s slow confirmed | Three test phones run on the node itself agreed with it, because they read the same clock (bench, 2026-12-20) | Test phones no longer count |

A first takeover left phones without a TAK server for about 11 minutes. A second,
with these fixes, took 7 minutes 53 seconds: 3 minutes of silence, 2 to set the
standby up as the host, and the rest its restart and start-up check. Both times
the data came across, earlier certificates still worked, and the returning host
stepped down at its start, so there were never two. With LoRa alone for 5 minutes
the standby did not take over. The power was not cut: the host's radios and
services were stopped instead, so O-22 stays open.

## Proposed next test: three nodes with phones behind each

The Program Owner asked for this on 2026-12-18. The steps are a proposal.

The third node is a spare computer with a USB Wi-Fi adapter and an SDR:

| Part | Use as a node |
| --- | --- |
| USB Wi-Fi adapter (RTL8812AU) | Access point for its own phones. Its driver has no mesh mode |
| Ethernet | The only link to the other nodes |
| SDR, LoRa | Receive only: signal power, not message content |
| SDR, HaLow | Receive only: signal and channel, not data |

1. Fix BB-6. No second node can join by cable before that.
2. Install this build on the second Pi.
3. Run the third node in a virtual machine, apart from the computer's other services.
4. Put synthetic phones behind each node. Send chat and positions between all three,
   then cut one link at a time and record what still arrives.
5. Repeat with an iPhone and an Android phone, and over HaLow once it is fitted.

## Not a bug to fix here

- A host had no SSH over its Ethernet port, because that port carries
  batman-adv and had no address. The Program Owner decided on 2026-12-19: "SSH
  with the device credentials is acceptable over any means". Each node's port
  now also holds 169.254.77.N, where N is the node number, for a laptop on the cable
  (`SIMULATED`; see `DEPLOYMENT-GUIDE.md` section 4).
- The RAK4631 stays silent for about 90 s after a Pi restart and then recovers.
  Cause unknown.
