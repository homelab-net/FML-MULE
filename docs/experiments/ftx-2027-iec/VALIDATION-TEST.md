# Validation test for the FTX 2027 version

**Status:** to be run. Written 2027-01-01 for part 7 of the [final sprint](FINAL-SPRINT.md).
Nothing here is a result yet. The program that goes with it is
`test/ftx-2027-iec/validate.py`.

This guide checks every part of the final sprint, and the gaps the iPhone session of 2026-12-30
found, on real equipment. It is in seven parts, A to G. Each part can be run on a day of its own,
and each step says what to do, what should happen, the pass mark and where the result goes.

## Before you start

- **The version.** Every node runs the same commit, the one the report names. On each node,
  `cut -c1-10 /opt/fml-ftx/repo/COMMIT` prints it. Run the program from a
  checkout of that same commit on a laptop.
- **Where it runs.** `validate.py` here is short for `python3 test/ftx-2027-iec/validate.py`,
  run from the top of the checkout. It runs on a laptop with SSH to both nodes. `--host mule-1` is
  the SSH name of a node, as in `ssh mule-1`; `--local` runs it on the node itself, from
  `/opt/fml-ftx/src`, where the install was run from (`/opt/fml-ftx/repo` has no tests).
  `--sudo` reads files that only root can read, by `sudo -n`, so the SSH
  user needs sudo without a password prompt, or the checks that need root say FAIL with
  "not readable".
- **What the program does to a node.** `mule` and every `watch` only read. Every command they
  send passes a check in the program that refuses anything but a read (`read_only`). The one
  exception is V-32, which makes two test accounts named `VALTEST` and six letters or digits on
  the TAK server and removes both, also when the step fails or is stopped. The steps that break
  something on purpose are done by a person, with the commands given here.
- **Results.** Every subcommand adds to `ftx-validation-results.jsonl` in the folder it runs in.
  A step done by hand is noted with `validate.py record V-NN PASS --note "what was seen"`, or
  FAIL, or NOT-RUN. `validate.py report --out report.md` makes one page of every step, with the
  version and the date. Write also on paper, in the **Result** line of each step here.
- **Nothing private.** The program takes passwords, keys and positions out of everything it
  prints and records (`redact`). A note typed by hand is redacted the same way, but write no
  names, callsigns, places or network names in a note anyway: the report may be shared. People
  in the steps are ALPHA and BRAVO.
- **What a result is.** Part A is `SIMULATED`. Parts B to G are bench or field notes until each
  is written up under `docs/evidence/` as `docs/evidence/README.md` asks and accepted by the
  Program Owner. A measured signal, throughput or current is recorded with its antenna,
  separation, orientation, transmit power and conditions, written down before the reading.
- **Logs.** After each part, on every node:
  `sudo python3 /opt/fml-ftx/repo/os/ftx-2027-iec/ftx_collect.py --since 2h`, and keep the files
  it names with the results.
- **Voice.** Push-to-talk voice (part 5 of the sprint) may be left out of the version. Its steps
  say **Needs:** voice. When `os/ftx-2027-iec/ftx_voice.py` is not in the version, the program
  reports them NOT RUN, "voice is not in this version", and they are skipped.
- **Apps.** Each step names the apps it covers. An app a step does not name is untested there.

## Part A. Automatic

About 30 minutes on a laptop, no hardware. Every result is `SIMULATED`: fakes and recorded
fixtures only. It says nothing about radios, power, heat or timing under load.

Run all of part A with:

```sh
python3 test/ftx-2027-iec/validate.py sim --venv .venv --lora-venv .venv-lora
```

`tools/install-deps.sh` makes `.venv`, and `tools/install-deps.sh --only lora` makes `.venv-lora`.
Without `.venv-lora` the gateway's tests are NOT RUN, never passed. Each suite prints PASS, FAIL or
NOT RUN with its counts of passed, failed and skipped tests; a suite whose tests were all skipped
is NOT RUN. A step passes only when every suite in it passed. Before the merge, `tools/lint.sh`
runs the whole set, read by its exit code.

### V-1. The LoRa gateway, emergencies and the freeze

- **Do:** `validate.py sim --only lora-gateway status-rows`.
- **Expect:** the gateway's tests, the freeze tests (BB-121), refused packets sent again
  (BB-122), iTAK's raise and cancel (BB-120), the answer to an emergency (B-80), the channel
  filler (B-81), medevac, remote users and pins; the status rows for a gateway stop and for a
  radio that hears nothing (B-41).
- **Pass:** both suites PASS, with no test skipped.
- **Result:** (date, PASS or FAIL, note)

### V-2. Joining and the pages

- **Do:** `validate.py sim --only joining page-scripts`.
- **Expect:** the path of four steps after the join form (BB-130, B-85), the common page
  (BB-131), who joined (BB-132), OpenTAKServer's pages behind nginx (BB-133), the iPhone by USB
  (BB-135, BB-136), someone away (BB-137) and nobody at 0, 0 (BB-138).
- **Pass:** both suites PASS. `page-scripts` needs `node`.
- **Result:** (date, PASS or FAIL, note)

### V-3. Recordings and live video

- **Do:** `validate.py sim --only recordings`.
- **Expect:** recordings off by default, one for each turn, the limits and the 30 days (B-90);
  the TAK video list holds the live camera only (BB-140).
- **Pass:** the suite PASS.
- **Result:** (date, PASS or FAIL, note)

### V-4. Small items and the setup page

- **Do:** `validate.py sim --only small-items setup-page`.
- **Expect:** the own package (B-96), the rendered files for `mule.local` and the bridge rule
  (B-95, B-25), the setup page with the lockout by cable (B-39) and the channel filler (B-81),
  and the pinned development tools (B-79).
- **Pass:** both suites PASS. Three setup tests are known to fail on the sprint's cloud machine
  and pass on GitHub; a FAIL here is read on GitHub before it counts.
- **Result:** (date, PASS or FAIL, note)

### V-5. Push-to-talk voice

- **Needs:** voice.
- **Do:** `validate.py sim --only voice`.
- **Expect:** the voice tests of part 5 of the sprint.
- **Pass:** the suite PASS. Without voice in the version: NOT RUN.
- **Result:** (date, PASS, FAIL or NOT RUN, note)

### V-6. Self-repair

- **Do:** `validate.py sim --only self-repair radio-setup`.
- **Expect:** the Wi-Fi check and its restart (BB-42), phones that left, the TAK process check,
  and the radio found or replaced before the gateway starts (B-22).
- **Pass:** both suites PASS, with no test skipped.
- **Result:** (date, PASS or FAIL, note)

### V-7. Takeover and the standby copy

- **Do:** `validate.py sim --only takeover`.
- **Expect:** the takeover, the step down, the copy and the handover button (B-26).
- **Pass:** the suite PASS.
- **Result:** (date, PASS or FAIL, note)

### V-8. This program

- **Do:** `validate.py sim --only this-program`.
- **Expect:** the program says FAIL when something is broken on purpose, removes every test
  account it makes, never prints a password or a position, and `mule` only reads. The trace
  table below resolves.
- **Pass:** the suite PASS.
- **Result:** (date, PASS or FAIL, note)

### V-9. Twins with simulated radios and the real MediaMTX

- **Do:** start two simulated radios, `meshtasticd` containers with UDP broadcast on, as
  `test/bench/geochat-survival.sh` does, on the ports `pins-twin.py` names; then
  `validate.py sim --long --only radio-twins recording-run`. `recording_run.py` needs the
  pinned MediaMTX and ffmpeg. GitHub's `lora-probe` workflow runs two of the twins on each push.
- **Expect:** an emergency and its end cross between two simulated radios; a full radio holds
  the library's caller and not the gateway; missed pins arrive and no chat waits; two turns
  give two recordings that play.
- **Pass:** both suites PASS. Without `--long` they are NOT RUN.
- **Result:** (date, PASS or FAIL, note)

## Part B. One iPhone

About 75 minutes, with the host, one iPhone with iTAK, and a Meshtastic radio paired to the
iPhone for the LoRa steps. Apps covered: iTAK only, and the browser map where a step says so.
ATAK, WinTAK, TAK Aware and TAKX are part E.

### V-10. The host is ready

- **Do:** `validate.py mule --host mule-1 --sudo --step V-10`.
- **Expect:** every unit running, the gateway's settings, the watchdog, the Wi-Fi check, and a
  status page written in the last 2 minutes with every row green.
- **Pass:** no check FAIL. A red row is fixed, or written down, before part B goes on.
- **Result:** (date, PASS or FAIL, note)

### V-11. From the join form to the layers, on iTAK

- **Do:** join the Wi-Fi, open the join page, join as ALPHA, and follow the four steps:
  **Upload Server Package**; Settings, Map Source, +, **Add Map Source**; Layers, +, **Add
  Mission Package**; the check. Time it from the Wi-Fi to the check.
- **Expect:** the page marks connect, map and layers done as the node sees them; the check shows
  connected, position, map and a test message.
- **Pass:** all four steps done or skipped on purpose, with the map and the places shown in
  iTAK. Write the time down; about 80 seconds was seen for joining on 2026-12-30.
- **Result:** (date, PASS or FAIL, time, note)

### V-12. Back to the join page after joining

- **Do:** open the join page again in the same browser.
- **Expect:** "You joined as ALPHA", the four steps and the checks, not an empty form (BB-132).
  **Join as someone else** shows the form.
- **Pass:** both seen.
- **Result:** (date, PASS or FAIL, note)

### V-13. `mule.local` and `go.<domain>`

- **Do:** in Safari, type `mule.local`. From its **Menu**, open every place, then open the browser
  map and use the **Menu** there. Then open `http://go.<domain>` with iTAK connected.
- **Expect:** `mule.local` opens the start page, with the next step for this phone (B-95, B-115).
  Every place in both menus opens. **Live video** opens its panel on the map. `go.<domain>` offers
  **Open the map** and **Join, or join as someone else** (BB-131).
  Then, signed in to the setup page, **Before the exercise** lists each feature as on or off as
  you left it, and a tap on one opens its switch (B-117).
- **Pass:** all of it as described. Write down any certificate warning on the secure pages.
- **Result:** (date, PASS or FAIL, note)

### V-14. OpenTAKServer's own pages

- **Do:** as ALPHA, open `https://ots.<domain>/`, its sign-in, dashboard and video pages. Then,
  signed in to the setup page as the administrator, **Open OpenTAKServer**.
- **Expect:** ALPHA is sent to the join page or the browser map's live video, never to
  OpenTAKServer's sign-in (BB-133). The administrator reaches OpenTAKServer.
- **Pass:** no OpenTAKServer page as ALPHA; OpenTAKServer as the administrator.
- **Result:** (date, PASS or FAIL, note)

### V-15. iTAK's settings for LoRa

- **Do:** follow the radio page's advice for iPhones: Read-Only Mode off, Mesh to CoT Converter
  off, location on (BB-134). Leave the Wi-Fi with the phone's own radio for 5 minutes.
- **Expect:** positions and chat go out over LoRa; no stranger's radio becomes a contact.
- **Pass:** ALPHA's position and a chat reach the host over LoRa, and no contact appears that
  was not ours. Write down whether iTAK turned Read-Only Mode on by itself.
- **Result:** (date, PASS or FAIL, note)

### V-16. Ten emergencies and ten ends over LoRa

- **Do:** off the Wi-Fi, with the paired radio, raise an emergency in iTAK, wait 30 seconds,
  end it. Ten times, a minute apart. A second phone on the Wi-Fi watches.
- **Expect:** each emergency shows on the second phone and each end clears it (BB-120, B-58).
- **Pass:** 10 of 10 raised and 10 of 10 ended on the second phone. On 2026-12-30, 3 of 4 arrived;
  a lost one is a FAIL to write down with its time.
- **Result:** (date, PASS or FAIL, count, note)

### V-17. The answer to each emergency

- **Do:** during V-16, on the laptop: `validate.py watch V-17 --host mule-1 --sudo --minutes 15
  --expect 20`. Watch the iPhone's chat.
- **Expect:** for each emergency, one direct message "mule-1 received your emergency. This is
  not a promise of help.", and one for each end; a repeat is not answered again (B-80).
- **Pass:** the program says PASS: 20 answers for 20 messages. Each shows in iTAK within 30
  seconds; if one did not, the card's advice (send again, use the voice radio) is right.
- **Result:** (date, PASS or FAIL, note)

### V-18. Someone who fills the channel

- **Do:** leave the iPhone on LoRa with iTAK open for 10 minutes. Open the host's setup page.
- **Expect:** the setup page names the radio's callsign as filling the channel, with what to
  ask of them, when it sends more than one packet a minute and 10 % or more (B-81, B-71).
- **Pass:** named while it fills the channel, and not named when it does not. Write down its
  positions in 5 minutes.
- **Result:** (date, PASS or FAIL, note)

### V-19. Chats missed while away

- **Do:** turn the iPhone's Wi-Fi off for 4 minutes. From the browser map, send two All Chat
  messages and one direct message to ALPHA. Turn the Wi-Fi on.
- **Expect:** all three reach iTAK after it reconnects (B-66).
- **Pass:** 3 of 3.
- **Result:** (date, PASS or FAIL, note)

### V-20. Someone who is away

- **Do:** BRAVO joins in the browser map, then closes it. From iTAK, send BRAVO a direct
  message, then open BRAVO's contact.
- **Expect:** one answer from MULE, "BRAVO is away. They get your message when they return."
  (BB-137), once for this absence; BRAVO is in the contact list with the last place and time
  (B-77). Opening a contact with no place: write down what iTAK does (BB-138 is open in iTAK).
  Opening the MULE contact keeps the map near the writer, not at 0, 0 (BB-184). From a phone
  with no position, the same message gets no answer.
- **Pass:** one answer, and BRAVO listed.
- **Result:** (date, PASS or FAIL, note)

### V-21. Photos, files and drawings

- **Do:** save a photo to Files, put it on a pin and send it. Draw a line and send it with
  **Broadcast**.
- **Expect:** iTAK's chat has no photo button, so the pin carries it (BB-134). The browser map
  shows the pin with the photo and the line.
- **Pass:** both seen in the browser map.
- **Result:** (date, PASS or FAIL, note)

### V-22. The administrator's own package

- **Do:** on the setup page, upload a small TAK data package of your own (B-96). Join again as
  BRAVO on the iPhone and go to step 3, layers.
- **Expect:** the package is offered in step 3 and iTAK imports it.
- **Pass:** iTAK shows what the package holds.
- **Result:** (date, PASS or FAIL, note)

### V-23. Live video

- **Do:** share the live camera from the browser map on a laptop. In iTAK, open the video list.
- **Expect:** **Live camera** and nothing else: no old clip (BB-140, B-51).
- **Pass:** only the live camera, and it plays.
- **Result:** (date, PASS or FAIL, note)

### V-24. Recordings of the live camera

- **Do:** on the setup page, **Recordings**, **Turn recordings on**. Share the camera from the
  iPhone's browser map twice, 1 minute each. Open the recordings page on the setup page.
- **Expect:** the page says "This is recorded" before **Start**; two recordings, each "ALPHA,
  date, time, 1 minute, recorded", that play in Safari on the iPhone and in Chrome on a laptop,
  and download (B-90). None in iTAK's list.
- **Pass:** two recordings that play in both browsers. Turn recordings off again.
- **Result:** (date, PASS or FAIL, note)

### V-25. Browser voice on the iPhone

- **Needs:** voice.
- **Do:** in the browser map on the iPhone and on a laptop, hold to talk, one at a time.
- **Expect:** each hears the other, the talker's name shows, a turn ends at 30 seconds. An
  iPhone whose browser cannot encode Opus is told that voice does not work.
- **Pass:** both hear each other. Write down what happens with the phone locked.
- **Result:** (date, PASS, FAIL or NOT RUN, note)

### V-26. Team points

- **Do:** `TEAM-POINTS-BENCH.md`, on the iPhone (O-25).
- **Expect:** as that file says.
- **Pass:** its pass condition in the verification record, O-25.
- **Result:** (date, PASS or FAIL, note)

### V-27. Offline map

- **Do:** O-5's map source and offline download, then O-6, an `.mbtiles` file opened directly.
- **Expect:** the map with no internet; O-6 recorded either way.
- **Pass:** the map draws in flight mode with the Wi-Fi on.
- **Result:** (date, PASS or FAIL, note)

### V-28. Mobile data on and off

- **Do:** O-7: the iPhone on the MULE Wi-Fi with mobile data on, then off.
- **Expect:** names resolve and the phone stays on the Wi-Fi.
- **Pass:** both ways, for 5 minutes each.
- **Result:** (date, PASS or FAIL, note)

### V-29. Map edges at zoom 19

- **Do:** O-27 in iTAK: stand over a zoom 19 place, zoom in, drag across its edge and back.
- **Expect:** no blank tiles at the edge (B-64).
- **Pass:** as O-27 says. Write down the app version.
- **Result:** (date, PASS or FAIL, note)

### V-30. Off the Wi-Fi with its own radio

- **Do:** leave the Wi-Fi for 20 minutes with the paired radio, moving, then still.
- **Expect:** ALPHA stays one marker on the other phones; the mule pins stay on ALPHA's map
  (B-68); a silent radio's marker says "Position last heard" with its time (B-70).
- **Pass:** all three seen.
- **Result:** (date, PASS or FAIL, note)

## Part C. Two nodes on the bench

About 3 hours, with both nodes, their LoRa radios, HaLow, the ALFA link, a second radio, a
laptop, and two phones. The cases D1 to D9 are those of [bearer acceptance](BEARER-ACCEPTANCE.md),
one fault at a time. Host loss, which changes which node is host, goes last but one.

### V-31. Both nodes are ready

- **Do:** `validate.py mule --host mule-1 --sudo` and `validate.py mule --host mule-2 --sudo`.
- **Expect:** on both, every unit, the gateway's settings, the watchdog, the Wi-Fi check and a
  green status page; the standby also has its copy timers.
- **Pass:** no check FAIL on either node.
- **Result:** (date, PASS or FAIL, note)

### V-32. A test account is made and removed

- **Do:** on the host, or with `ssh -N -L 8081:127.0.0.1:8081 mule-1` open on the laptop:
  `validate.py watch V-32 --host mule-1`. It asks for the administrator password, which it never
  shows; `FTX_ADMIN_PASSWORD` in the environment is read instead.
- **Expect:** two `VALTEST` accounts made, listed, and removed.
- **Pass:** PASS. If it says it could not remove one, remove it on the setup page by name.
- **Result:** (date, PASS or FAIL, note)

### V-33. D1: HaLow interrupted

- **Do:** unplug HaLow's antenna or stop its link for 5 minutes;
  `sudo batctl meshif bat0 originators | head -1` before and after.
- **Expect:** the ALFA path remains; TAK and maps go on (BEARER-ACCEPTANCE.md, D1).
- **Pass:** a chat and a map tile cross during the fault; `MainIF` as the case says.
- **Result:** (date, PASS or FAIL, note)

### V-34. D2: the ALFA link interrupted

- **Do:** unplug the ALFA adapter on the standby for 5 minutes.
- **Expect:** HaLow remains; TAK and maps go on.
- **Pass:** a chat and a map tile cross during the fault.
- **Result:** (date, PASS or FAIL, note)

### V-35. D3: both IP links interrupted, LoRa only

- **Do:** O-16: isolate both IP paths; `journalctl -u ftx-lora-gw -f` on the standby; restore.
- **Expect:** `"failover"` with `"relaying": true` about 30 s after, `false` about 60 s after
  recovery; nothing relayed twice with IP up.
- **Pass:** both log lines at about those times, and positions and chat cross meanwhile.
- **Result:** (date, PASS or FAIL, note)

### V-36. D4: LoRa unplugged with IP up

- **Do:** unplug the standby's LoRa radio for 2 minutes.
- **Expect:** IP goes on; the status page says the radio is gone; the gateway starts again on
  the radio when it is back.
- **Pass:** as expected, with `radio lost` in the gateway's log.
- **Result:** (date, PASS or FAIL, note)

### V-37. D5: an optional radio absent at boot

- **Do:** start the standby with its ALFA adapter unplugged.
- **Expect:** the links it has work; the missing one shows, never falsely green.
- **Pass:** as expected.
- **Result:** (date, PASS or FAIL, note)

### V-38. D6: separation on the bench

- **Do:** move the nodes apart in the building, as far as the bench allows. Record the
  configuration first.
- **Expect:** each link's loss and what the apps do, recorded; no threshold inferred.
- **Pass:** recorded with its configuration. The range itself is V-78.
- **Result:** (date, recorded or not, note)

### V-39. D7: each link restored

- **Do:** after V-33 to V-37, restore each link.
- **Expect:** rejoin, reconnect, no duplicate relay, the status page green again.
- **Pass:** green within 5 minutes of each restore.
- **Result:** (date, PASS or FAIL, note)

### V-40. D9: HaLow interrupted with the join cable in

- **Do:** with the join cable in, stop HaLow for 5 minutes.
- **Expect:** the cable carries TAK and maps.
- **Pass:** `MainIF` as BEARER-ACCEPTANCE.md, D9, says, and a chat crosses.
- **Result:** (date, PASS or FAIL, note)

### V-41. LoRa only, with a phone on each node

- **Do:** O-17, with ATAK phones or emulators; a relay radio in between if both nodes are out
  of each other's LoRa range.
- **Expect:** each phone sees the other move; All Chat and direct chat cross both ways.
- **Pass:** O-17's pass condition.
- **Result:** (date, PASS or FAIL, note)

### V-42. LoRa only, with iTAK and screens off

- **Do:** O-19: O-17 with iTAK on node B, each phone's screen off for 5 minutes.
- **Expect:** recorded either way.
- **Pass:** recorded: whether iTAK sends and receives, and whether a sleeping phone receives.
- **Result:** (date, recorded or not, note)

### V-43. Self-repair (O-21)

- **Do:** after a reboot, `sudo wdctl` and `systemctl show -p RuntimeWatchdogUSec`. Restart the
  node three times and check the radio answers each time. Unplug the gateway's radio for a
  minute and plug it back. Plug a second radio, on its factory channel, in its place.
- **Expect:** `wdctl` names a hardware watchdog and the value reads 15 s; the gateway logs
  `radio lost` and comes back on the same radio, then on the second radio set to the exercise
  channel.
- **Pass:** each as expected. The freeze (`kill -STOP`) is V-45.
- **Result:** (date, PASS or FAIL, note)

### V-44. The gateway's settings

- **Do:** on each node with a radio:
  `systemctl show ftx-lora-gw -p WatchdogUSec -p RestartUSec -p Restart -p TimeoutAbortUSec`.
- **Expect:** `WatchdogUSec=35s`, `RestartUSec=10s`, `Restart=always`, `TimeoutAbortUSec=10s`
  (BB-121; `templates/units/ftx-lora-gw.service`). `validate.py mule` checks the same.
- **Pass:** all four on both nodes.
- **Result:** (date, PASS or FAIL, note)

### V-45. The gateway stopped on purpose

- **Do:** on the laptop, `validate.py watch V-45 --host mule-2 --sudo`. It prints the
  gateway's process number. On the node:
  `sudo kill -STOP $(systemctl show -p MainPID --value ftx-lora-gw)`.
- **Expect:** nothing crosses LoRa meanwhile. systemd's watchdog fires 35 s after the last
  ping; a stopped process cannot act on its SIGABRT, so systemd ends it with SIGKILL 10 s later
  (`TimeoutAbortSec=10s`) and starts it again 10 s after that: about 55 s in all (O-21).
- **Pass:** the program says PASS: running again within 75 s of the stop, the restart counted,
  and recorded as "the gateway stood still".
- **Result:** (date, PASS or FAIL, seconds, note)

### V-46. What the stop left behind

- **Do:** after V-45, open the node's status page, and
  `journalctl -u ftx-lora-gw --since -10min | grep -c 'Watchdog timeout'`.
- **Expect:** **LoRa gateway kept running in the last hour** in red, with when and why, for an
  hour; one `Watchdog timeout (limit 35s)!` line from systemd. A stopped process writes no
  thread stacks and no `radio stuck` line: the stacks come from a gateway whose main loop
  stands while the process runs, and `radio stuck` from a radio call that waits 35 s. Neither
  can be made on purpose on a node yet (B-106); V-47 looks for both.
- **Pass:** the red row with its reason, and the one watchdog line.
- **Result:** (date, PASS or FAIL, note)

### V-47. The gateway overnight on both nodes

- **Do:** in the evening, on the laptop, one for each node:
  `validate.py watch V-47 --host mule-1 --sudo --minutes 600`, and the same for `mule-2`. Leave
  both nodes with their radios on, phones sending now and then.
- **Expect:** no stop all night. If the gateway stops, the log names where: `radio stuck` with
  the line it waited on, or every thread's stack before systemd's watchdog line.
- **Pass:** the program says PASS: no restart and no `radio stuck` line on either node. A stop
  that names its line is a FAIL and the finding BB-121 waits for: copy the `where` it prints
  into BENCH-BUGS.
- **Result:** (date, PASS or FAIL, note)

### V-48. The Wi-Fi repairs itself

- **Do:** on the laptop, `validate.py watch V-48 --host mule-2 --sudo`. On the node, when it
  says so: `sudo hostapd_cli -p /run/hostapd -i <access point> disable`, with the access point
  interface it prints (from `node.json`, `ap_interface`).
- **Expect:** within about a minute the status page shows **Wi-Fi taking phones** in red, with
  why ("the access point is DISABLED"); `ftx-ap-health` restarts `ftx-hostapd` after two bad
  checks, 30 s apart, and the row is green again (BB-42).
  `journalctl -u ftx-ap-health --since -10min` shows `"done": "restarted"`.
- **Pass:** the program says PASS: taking phones again within 150 s of being seen off, with a
  restart recorded. A phone joins again afterwards.
- **Result:** (date, PASS or FAIL, seconds, note)

### V-49. The hardware watchdog

- **Do:** on a node with nothing in use and its card synced, from the laptop:
  `validate.py watch V-49 --host mule-2 --sudo`. On the node, with a console or SSH:
  `sudo systemctl show -p RuntimeWatchdogUSec` reads 15 s; then
  `sudo sync; echo 1 | sudo tee /proc/sys/kernel/sysrq; echo c | sudo tee /proc/sysrq-trigger`.
  The kernel's sysrq documentation: "c Will perform a system crash". Time from the freeze of the
  screen or the LEDs to the restart.
- **Expect:** the Pi restarts by itself within about 15 s of the freeze and comes back as the
  same node (DEPLOYMENT-GUIDE.md, "The whole node hangs").
- **Pass:** the program says PASS (a new start, the same node, the watchdog at 15 s), and the
  timed restart is 15 s or a few seconds more. Write down the board and the card. Never on the
  host during an exercise.
- **Result:** (date, PASS or FAIL, seconds, board, note)

### V-50. A radio that hears nothing

- **Do:** on the standby, turn every other radio off, or take the standby's antenna off, for 12
  minutes, with HaLow up.
- **Expect:** the standby's status page shows **LoRa radio hears other radios** in red after 10
  minutes (B-41). A warning only: no takeover while HaLow carries the host.
- **Pass:** red after about 10 minutes, no takeover, green again when radios are back.
- **Result:** (date, PASS or FAIL, note)

### V-51. Takeover (O-22, D8)

- **Do:** O-22 as the verification record gives it: (1) HaLow alone down for 5 minutes, (2) the
  host powered off, (3) back on, (4) a new copy before **Hand over now**.
- **Expect:** O-22's pass condition; the new host serves phones with their old files.
- **Pass:** one host at every moment, and the phones connected again.
- **Result:** (date, PASS or FAIL, seconds to take over, note)

### V-52. Battery swap (O-11)

- **Do:** DEPLOYMENT-GUIDE.md, "Battery swap trial", on both roles. On the host, turn
  recordings on and share the camera first, so the power goes while it records.
- **Expect:** as that section says; the recording cut by the power plays from the setup page
  once the host is back (B-90, part 3 of the sprint).
- **Pass:** automatic boot, state kept, clock checked, one host, fresh delivery, and the cut
  recording plays. Turn recordings off again.
- **Result:** (date, PASS or FAIL, note)

### V-53. Internet by Wi-Fi name and password

- **Do:** on the setup page, lend a link for internet with a Wi-Fi name and password (B-74).
- **Expect:** internet on the node; the link comes back to the mesh when it ends.
- **Pass:** a map pull starts, and the mesh link is back within a minute of the end.
- **Result:** (date, PASS or FAIL, note)

### V-54. Internet by Ethernet

- **Do:** a cable from a router to the node's port (B-74, B-17).
- **Expect:** the setup page shows internet and real tile sizes.
- **Pass:** as expected.
- **Result:** (date, PASS or FAIL, note)

### V-55. Internet by USB, Android and iPhone

- **Do:** B-17 with an Android phone by USB, then the iPhone on each node in turn; on the
  iPhone, first without **Trust This Computer**, then without **Personal Hotspot**.
- **Expect:** the setup page names the node and says what is missing (BB-135); only
  systemd-networkd asks the phone for an address (BB-136):
  `journalctl -u NetworkManager --since -10min | grep -ci dhcp` is 0. With the switch on,
  the node's own phones reach the internet (B-56).
- **Pass:** internet on both nodes, and each missing thing named.
- **Result:** (date, PASS or FAIL, note)

### V-56. Live video over HaLow alone

- **Do:** with the ALFA link and the cable out, share the camera on node B's Wi-Fi and watch on
  node A's.
- **Expect:** video plays; chat and positions stay on time.
- **Pass:** video plays for 5 minutes with no chat late by more than 15 s.
- **Result:** (date, PASS or FAIL, note)

### V-57. Voice over HaLow alone

- **Needs:** voice.
- **Do:** as V-56, with browser voice from a phone on each node. Voice is off over HaLow alone
  until measured: turn it on for this step only, as part 5's guide says.
- **Expect:** each hears the other; chat and positions stay on time.
- **Pass:** at most 1 % of chats late; write down the delay heard.
- **Result:** (date, PASS, FAIL or NOT RUN, note)

### V-58. Chat ahead of files

- **Do:** download a large map file on node B's Wi-Fi while phones chat (B-55, B-73).
- **Expect:** chat and positions go first.
- **Pass:** no chat late by more than 15 s during the download.
- **Result:** (date, PASS or FAIL, note)

### V-59. LoRa beside HaLow

- **Do:** an hour with LoRa sending beside HaLow, on the installed frequency (B-47).
- **Expect:** HaLow stays up.
- **Pass:** no HaLow outage over 5 s; record each with its time.
- **Result:** (date, PASS or FAIL, note)

### V-60. Record and report

- **Do:** after part C, `sudo python3 /opt/fml-ftx/repo/os/ftx-2027-iec/ftx_record.py` and the
  one-page report of the setup page (B-30, B-59).
- **Expect:** the counts match; every row has a time, a callsign and its text; the report opens
  on a computer without TAK.
- **Pass:** as expected. The files are not committed: they hold callsigns and places.
- **Result:** (date, PASS or FAIL, note)

### V-61. Locked out: in by the network cable

- **Do:** lock the setup page with wrong passwords from a phone. Then a laptop on the host's
  network port, at `https://169.254.77.N/setup/` (B-39).
- **Expect:** the laptop signs in; the lockout message says how.
- **Pass:** signed in by cable while the phone is locked out. Write down the certificate
  warning.
- **Result:** (date, PASS or FAIL, note)

### V-62. `mule.local` on two nodes, and the join range off the phones' Wi-Fi

- **Do:** a phone on each node opens `mule.local`, then again a minute after the
  host is switched off, and after V-51. Then give a phone a fixed address in the node
  join range and try to reach its node (B-95, B-25).
- **Expect:** both phones get the TAK host's start page and can sign in to the browser map. With
  the host off, and before a takeover, `mule.local` says on the standby's Wi-Fi that TAK is not
  answering, and `http://go.<domain>` opens the standby's own page. After the takeover
  `mule.local` opens again (B-115). The phone with the join range address reaches
  nothing.
- **Pass:** both.
- **Result:** (date, PASS or FAIL, note)

### V-63. The own package and recordings after a takeover

- **Do:** after V-51, join as BRAVO on the new host; open the recordings page.
- **Expect:** the own package is offered (B-96); the recordings page says recordings stay on
  the node that made them (B-90).
- **Pass:** both.
- **Result:** (date, PASS or FAIL, note)

### V-64. Twenty synthetic phones while recording

- **Do:** `load_run.py` on the real nodes with 20 synthetic people, with recordings on and a
  camera shared, and, if voice is in the version, 10 voice listeners.
- **Expect:** chat on time while it records (B-90); with voice, at most 1 % of chats late.
- **Pass:** no chat late by more than 15 s; at most 1 % with voice.
- **Result:** (date, PASS or FAIL, note)

## Part D. A spare card

About 1.5 hours, on a spare card in one node. Never on the working cards.

### V-65. A fresh install without a PC

- **Do:** O-1: the one-line install from the Quick start on a fresh image, set up from a phone
  only, reboot with no internet. Then `validate.py mule --host <node> --sudo --step V-65`.
- **Expect:** O-1's pass condition; the read-only check passes.
- **Pass:** both.
- **Result:** (date, PASS or FAIL, minutes, note)

### V-66. The install and its undo

- **Do:** the install and the undo as the sprint's part 6 rehearsed them
  (`FINAL-SPRINT-RESULT.md`, what the local session does), on the spare card.
- **Expect:** after the undo the node is as before; after the install again, settings kept.
- **Pass:** as expected.
- **Result:** (date, PASS or FAIL, note)

### V-67. Zoom 19, timed

- **Do:** let the node make zoom 19 for a small area (B-78).
- **Expect:** it finishes, within the map limit.
- **Pass:** finished; write down how long and how much room it took.
- **Result:** (date, PASS or FAIL, minutes, note)

### V-68. Start over after a lost MULE

- **Do:** **A mule is lost** on the administrator page (B-57).
- **Expect:** every secret new; the phones are told to join again.
- **Pass:** an old phone file no longer connects; a new join works.
- **Result:** (date, PASS or FAIL, note)

### V-69. Teardown

- **Do:** DEPLOYMENT-GUIDE.md, section 13, on the spare card.
- **Expect:** as that section says.
- **Pass:** as that section says.
- **Result:** (date, PASS or FAIL, note)

### V-70. Rebuild from the offline kit

- **Do:** make the kit with `--debs` and rebuild the spare card from it with no internet
  (B-33).
- **Expect:** the same version, with no internet.
- **Pass:** `validate.py mule` passes on the rebuilt node.
- **Result:** (date, PASS or FAIL, note)

## Part E. Other apps

About 1 hour, with the host. Each app joins by its own steps on the join page.

### V-71. ATAK

- **Do:** join with ATAK; map, chat, a pin, an emergency and its end, a medevac request (B-62),
  contacts, live video, layers, the own package, and places with notes if turned on (B-45).
  Then the emergency and the medevac from a phone with its own radio, off the Wi-Fi.
- **Expect:** all work; the medevac crosses LoRa once; the emergency over LoRa is answered once.
- **Pass:** each item seen. Write down how ATAK shows the answer (B-80).
- **Result:** (date, PASS or FAIL, note)

### V-72. ATAK voice with the Vx plugin

- **Needs:** voice.
- **Do:** O-23, then ATAK with Vx joined to the node's Mumble server, with a browser on voice.
- **Expect:** the two hear each other. Vx with our server is untested until this step.
- **Pass:** both ways.
- **Result:** (date, PASS, FAIL or NOT RUN, note)

### V-73. WinTAK

- **Do:** as V-71, with WinTAK's Import Manager; places with notes if turned on.
- **Expect:** as V-71. WinTAK is untested before this step.
- **Pass:** each item seen, or written down as not offered by WinTAK.
- **Result:** (date, PASS or FAIL, note)

### V-74. TAK Aware

- **Do:** as V-71, with TAK Aware.
- **Expect:** as far as TAK Aware offers each item.
- **Pass:** recorded item by item.
- **Result:** (date, recorded or not, note)

### V-75. TAKX

- **Do:** as V-71, with TAKX.
- **Expect:** as far as TAKX offers each item.
- **Pass:** recorded item by item.
- **Result:** (date, recorded or not, note)

### V-76. The browser map

- **Do:** on a laptop and a phone: chat, share location, live video, contacts with someone
  away, and someone who never sent a place.
- **Expect:** nobody drawn at 0, 0 (BB-138); chat and contacts as in B-67 and B-77.
- **Pass:** each item seen.
- **Result:** (date, PASS or FAIL, note)

### V-77. The browser map, TAK-style

- **Do:** on the setup page, **Radios**, **TAK-style map**, **Turn the TAK-style map
  on**. On a phone and a PC, reload the map, with the phone set to light. Check: dark,
  the N badge, your own box with your name, **Find me** and the blue arrowhead, the
  centre in decimal degrees, people as team-colour circles with a role letter, a tap on
  a person (card, **Chat**, **Centre**), **People**, and the three switches under the
  layers. Then turn it off and reload.
- **Expect:** all as in the deployment guide (B-111 to B-114); **Chat** chooses that
  person in **To**; nothing is sent by **Find me**; off, the map is as in V-76.
- **Pass:** each item seen on both, and a chat and a shared location arrive as fast
  as with the switch off.
- **Result:** (date, PASS or FAIL, note)

## Part F. Outdoors

A day outside with both nodes. Record the configuration of every reading first, as
`docs/evidence/README.md` asks.

### V-78. Range

- **Do:** O-26, with `range_log.py`.
- **Expect:** each link's throughput, loss and signal at each distance, with its configuration.
- **Pass:** recorded.
- **Result:** (date, recorded or not, note)

### V-79. A relay radio

- **Do:** O-13.
- **Expect:** O-13's pass condition.
- **Pass:** positions and chat cross in both roles.
- **Result:** (date, PASS or FAIL, note)

### V-80. A tracker

- **Do:** O-9.
- **Expect:** its marker within a few metres of where it is.
- **Pass:** as O-9 says.
- **Result:** (date, PASS or FAIL, note)

### V-81. Cold

- **Do:** O-12, at the exercise temperature.
- **Expect:** links and services stay up.
- **Pass:** for the planned period, with the status page green.
- **Result:** (date, PASS or FAIL, temperature, note)

### V-82. Gloves and the dark

- **Do:** join, chat, raise an emergency and read a card with gloves on, at night.
- **Expect:** each can be done.
- **Pass:** each done; write down what was hard.
- **Result:** (date, PASS or FAIL, note)

## Part G. People

### V-83. Two first-time users

- **Do:** two people who have not used TAK join from the card alone, with nobody helping.
- **Expect:** both join and send a chat (B-60, B-36).
- **Pass:** both, and the time each took.
- **Result:** (date, PASS or FAIL, minutes, note)

### V-84. About twenty people on real Wi-Fi

- **Do:** about 20 people on the nodes' Wi-Fi for an hour: positions, chat, pins, one
  emergency.
- **Expect:** nothing late; the status pages green.
- **Pass:** no chat late by more than 15 s, the emergency on every phone.
- **Result:** (date, PASS or FAIL, note)

### V-85. The Operations page

V-85 to V-87 came with the Operations page (B-116). They need both nodes, their LoRa radios
and two phones, and can be run on the day of V-84.

- **Do:** on a laptop signed in to the host's setup page, open **Operations**
  (`https://mule.local/setup/operations`), and the same page on a phone at 320 pixels wide,
  in light and in dark. ALPHA (iTAK) joins on the host's Wi-Fi and BRAVO (ATAK) on the
  standby's. ALPHA sends an emergency, then cancels it. BRAVO walks out of Wi-Fi range for
  15 minutes, with no LoRa radio. Switch the standby off for 2 minutes, then on. Then, on the
  host, run `sudo systemctl stop ftx-operations` for 2 minutes and
  `sudo systemctl start ftx-operations`.
- **Expect:** both people listed with the node they are on and the age of their position;
  the map fits both nodes and both people, on the topographic pictures; ALPHA's emergency at
  the top within about 30 s, with coordinates and distance and direction from a node, and gone
  after the cancel; BRAVO "Quiet" about 10 minutes after leaving, with the line that quiet may
  only mean out of range; the link to the standby lost or unknown while it is off, and working
  again after; "Not current since" and a time within a minute of the stop, and gone after the
  start. Nowhere does the page say that everyone is accounted for.
- **Pass:** each item seen on the laptop and the phone, nothing cut off at 320 pixels, and
  the times written down. WinTAK, TAK Aware, TAKX and the browser map are not covered here
  (V-73 to V-76).
- **Result:** (date, PASS or FAIL, seconds to the emergency, note)

### V-86. The exercise log

- **Do:** after V-85, choose **Log** on the Operations page. ALPHA writes to BRAVO and to
  everyone, and drops a pin with a name. Open the log again, then choose **Emergencies** under
  **Show**. Then, on the host, run `sudo systemctl restart ftx-operations` and open the log.
  Last, on the host, search the log file for one word of ALPHA's message:
  `sudo grep -c WORD /var/lib/fml-ftx/operations/log.jsonl`.
- **Expect:** newest first: ALPHA's emergency and its end, BRAVO going
  quiet and heard again, the standby unreachable and reachable again, "ALPHA wrote to BRAVO",
  "ALPHA wrote to everyone" and the pin by its name. **Emergencies** shows only those. After
  the restart, a line says that the host started again and that anything after a time may be
  missing. The search prints 0.
- **Pass:** each line seen, and no message text in the log.
- **Result:** (date, PASS or FAIL, note)

### V-87. The standby's rows about a takeover

- **Do:** open the standby's status page (`http://status.<domain>/` on its Wi-Fi) with both
  nodes up and both LoRa radios in. Interrupt both IP links for 5 minutes, as in V-35, then
  restore them. Then switch the host off, as in V-51, and watch the page until the takeover
  has finished. Switch the old host on again only as V-51 says.
- **Expect:** with both up, two rows: **Main MULE heard on LoRa** with a time, and **Able to
  take over** with the age of its copy. With the IP links down, two more: **Takeover** "not
  now: the main MULE is still heard on LoRa", and **People and emergencies** saying it can't
  be shown until the takeover finishes. With the host off: **Main MULE heard on LoRa** red
  after about 3 minutes, and **Takeover** saying in about how many minutes it starts. No name
  or position on the page at any time.
- **Pass:** each row seen with that state, and the takeover as in V-51.
- **Result:** (date, PASS or FAIL, minutes to the takeover, note)

## What each step covers

Each open item of the [backlog](VERIFICATION-AND-BACKLOG.md), section 7, and each gap the iPhone
session of 2026-12-30 found ([the handoff](FINAL-SPRINT-HANDOFF.md)), with its code, its
automatic test and its validation step. "None" says why there is none. `test/unit/test_validate.py`
checks that every item has a row and that every file, test and step named here exists.

| Item | Code | Automatic test | Step |
| --- | --- | --- | --- |
| Gap: Gateway froze | `test/bench/fml-lora-gw.py::watchdog`, `os/ftx-2027-iec/templates/units/ftx-lora-gw.service` | `test/unit/test_lora_freeze.py::test_the_gateway_never_waits_for_the_radio` | V-1, V-44, V-45, V-46, V-47 |
| Gap: Cancel refused over LoRa | `test/bench/tak_alerts.py` | `test/unit/test_tak_alerts.py::test_what_itak_really_sends_crosses_and_ends` | V-1, V-16 |
| Gap: An emergency was lost | `test/bench/fml-lora-gw.py`, `test/bench/tak_alerts.py` | `test/unit/test_lora_freeze.py` | V-1, V-16, V-17 |
| Gap: One iPhone filled the channel | `test/bench/lora_load.py`, `os/ftx-2027-iec/ftx_setup.py::filling_note` | `test/unit/test_lora_load.py` | V-18 |
| Gap: Wrong advice | `os/ftx-2027-iec/templates/away.html` | `test/unit/test_ftx_render.py::test_the_check_and_the_radio_page_are_on_the_join_site` | V-15, V-21 |
| Gap: No map or layer steps after joining | `os/ftx-2027-iec/ftx_person.py::path` | `test/unit/test_ftx_person.py` | V-2, V-11 |
| Gap: OpenTAKServer's pages | `os/ftx-2027-iec/templates/nginx-ots.conf` | `test/unit/test_ftx_nginx_pages.py` | V-2, V-14 |
| Gap: Empty form after joining | `os/ftx-2027-iec/ftx_person.py::joined` | `test/unit/test_ftx_person.py` | V-2, V-12 |
| Gap: iPhone by USB did nothing on one node | `os/ftx-2027-iec/ftx_wan.py::iphone_needs` | `test/unit/test_ftx_wan.py` | V-55 |
| Gap: Two programs asked the iPhone for an address | `os/ftx-2027-iec/ftx_render.py::unmanaged_devices` | `test/unit/test_ftx_render.py` | V-55 |
| Gap: People who are away look normal | `os/ftx-2027-iec/ftx_presence.py::answer_away` | `test/unit/test_ftx_presence.py` | V-20, V-76 |
| Gap: Old clips looked live | `os/ftx-2027-iec/patch-ots-video.py` | `test/unit/test_ftx_video.py` | V-3, V-23 |
| B-1 Owner tests O-1, O-15, O-3 to O-5 | None: owner tests on the nodes | None: owner tests | V-27, V-35, V-65 |
| B-3 Simulated radios as a lab stage | None: not built | None: not built | None: not in this sprint |
| B-4 Owner tests O-6 to O-10, O-13, O-14 | None: owner tests | None: owner tests | V-27, V-28, V-30, V-79, V-80 |
| B-7 Maps in ATAK's connection file | `os/ftx-2027-iec/ftx_person.py::for_atak` | `test/unit/test_ftx_person.py` | V-71 |
| B-10 A third node | `test/ftx-2027-iec/mesh-hwsim.sh` | None: a VM test, not in CI | None: not in this sprint, two nodes exist |
| B-11 MeshCore | None: not started | None: not started | None: not in this sprint |
| B-12 What graduates after the exercise | None: a decision | None: a decision | None: after the exercise |
| B-13 HaLow on the HATs | `os/ftx-2027-iec/install.sh`, `os/ftx-2027-iec/ftx_mesh.py` | `test/unit/test_ftx_halow_hat.py` | V-33, V-40, V-56 |
| B-14 LoRa between the nodes | `test/bench/fml-lora-gw.py` | `test/unit/test_fml_lora_gw.py` | V-35, V-41 |
| B-15 TAK protocol version 1 on the mesh | None: waits for O-18 | None: waits for O-18 | V-41 |
| B-16 The setup wizard | `os/ftx-2027-iec/ftx_setup.py` | `test/unit/test_ftx_setup.py` | V-65 |
| B-17 Map pull over every kind of internet | `os/ftx-2027-iec/ftx_wan.py` | `test/unit/test_ftx_wan.py` | V-54, V-55 |
| B-18 A blocked person's radio refused | `test/bench/fml-lora-gw.py` | `test/unit/test_ftx_replica.py` | V-41 |
| B-19 Meshtastic 2.8 | None: after the exercise | None: after the exercise | None: not in this sprint |
| B-20 Pins over LoRa | `test/bench/atak_forwarder.py` | `test/unit/test_atak_forwarder.py` | V-9, V-30, V-71 |
| B-22 Self-repair | `os/ftx-2027-iec/ftx_ap_health.py`, `os/ftx-2027-iec/ftx_heal.py`, `os/ftx-2027-iec/templates/system-watchdog.conf` | `test/unit/test_ftx_ap_health.py`, `test/unit/test_ftx_heal.py` | V-6, V-43, V-45, V-48, V-49 |
| B-23 The one-line install | `os/ftx-2027-iec/bootstrap.sh` | `test/unit/test_ftx_freeze.py` | V-65 |
| B-24 The ALFA link | `os/ftx-2027-iec/ftx_mesh.py` | `test/unit/test_ftx_mesh.py` | V-34, V-78 |
| B-26 Automatic takeover | `os/ftx-2027-iec/ftx_failover.py`, `os/ftx-2027-iec/ftx_replica.py`, `os/ftx-2027-iec/ftx_handover.py` | `test/unit/test_ftx_failover.py`, `test/unit/test_ftx_handover.py` | V-7, V-51 |
| B-27 Any node as host | None: not built | None: not built | None: not in this sprint |
| B-28 Bring your own Pi | `os/ftx-2027-iec/ftx_hardware.py` | `test/unit/test_ftx_hardware.py` | V-37 |
| B-29 Release tag | None: after the owner tests | None: after the owner tests | None: tagged after part C passes |
| B-30 The after-action record | `os/ftx-2027-iec/ftx_record.py` | `test/unit/test_ftx_record.py` | V-60 |
| B-31 A copy on a USB drive | None: after the exercise | None: after the exercise | None: not in this sprint |
| B-32 The clock without a clock module | `os/ftx-2027-iec/ftx_clock.py` | `test/unit/test_ftx_clock.py` | V-52 |
| B-33 The freeze kit | `os/ftx-2027-iec/ftx_freeze.py` | `test/unit/test_ftx_freeze.py` | V-70 |
| B-34 Each person to the page they need | `os/ftx-2027-iec/ftx_go.py` | `test/unit/test_ftx_go.py` | V-13 |
| B-36 Adding a person ends connected | `os/ftx-2027-iec/ftx_people.py` | `test/unit/test_ftx_people.py` | V-11, V-83 |
| B-38 The mesh radio's name by address | `os/ftx-2027-iec/templates/mesh-radio.link` | `test/unit/test_ftx_render.py` | V-37 |
| B-40 A key for each node | None: not built | None: not built | None: not in this sprint |
| B-41 A radio that hears nothing | `os/ftx-2027-iec/ftx_status.py::radio_hears` | `test/unit/test_ftx_status.py` | V-1, V-50 |
| B-44 Push-to-talk voice | `os/ftx-2027-iec/ftx_voice.py`, `os/ftx-2027-iec/ftx-live-video.ts` | `test/unit/test_ftx_voice.py`, `test/ftx-2027-iec/voice_run.py` | V-5, V-25, V-57, V-64, V-72 |
| B-45 Places with notes | `os/ftx-2027-iec/ftx_places.py` | `test/unit/test_ftx_places.py` | V-26, V-71, V-73 |
| B-46 The ALFA radio asleep | None: not built | None: not built | None: not in this sprint |
| B-47 LoRa beside HaLow | `os/ftx-2027-iec/ftx_radio.py` | `test/unit/test_ftx_radio.py` | V-59 |
| B-48 One position for a team | `test/bench/team_marker.py` | `test/unit/test_team_marker.py` | None: off by default, waits for O-25 |
| B-51 Live video from one phone | `os/ftx-2027-iec/ftx_video.py`, `os/ftx-2027-iec/ftx-live-video.ts` | `test/unit/test_ftx_video.py` | V-23, V-56 |
| B-52 Find a radio | None: legal review first | None: not built | None: not in this sprint |
| B-53 Plain text to a bare radio | `test/bench/remote_users.py` | `test/unit/test_remote_users.py` | V-9, V-41 |
| B-54 Catch-up for someone back on LoRa | `test/bench/remote_users.py` | `test/unit/test_remote_users.py` | V-9, V-30 |
| B-55 Chat ahead of files | `os/ftx-2027-iec/ftx_first.py` | `test/unit/test_ftx_first.py` | V-58 |
| B-56 Internet by USB for the node's phones | `os/ftx-2027-iec/ftx_wan.py` | `test/unit/test_ftx_wan.py` | V-55 |
| B-57 Start over after a lost MULE | `os/ftx-2027-iec/ftx_reset.py` | `test/unit/test_ftx_reset.py` | V-68 |
| B-58 Emergencies over LoRa | `test/bench/tak_alerts.py` | `test/unit/test_tak_alerts.py` | V-9, V-16, V-71 |
| B-59 The label and the one-page report | `os/ftx-2027-iec/ftx_report.py`, `os/ftx-2027-iec/ftx_look.py` | `test/unit/test_ftx_report.py`, `test/unit/test_ftx_marking.py` | V-60 |
| B-60 Setup that anyone can finish | `os/ftx-2027-iec/ftx_again.py` | `test/unit/test_ftx_setup.py` | V-65, V-83 |
| B-61 OpenTAKServer's faults | `os/ftx-2027-iec/patch-ots-files.py`, `os/ftx-2027-iec/ots_config.py` | `test/unit/test_ftx_files.py` | V-21 |
| B-62 Medevac over LoRa | `test/bench/medevac.py` | `test/unit/test_medevac.py` | V-71 |
| B-63 Faster maps | `os/ftx-2027-iec/ftx_closeup.py` | `test/unit/test_ftx_closeup.py` | V-27 |
| B-64 Map detail that differs | `os/ftx-2027-iec/ftx_closeup.py` | `test/unit/test_ftx_closeup.py` | V-29 |
| B-65 A new area soon, then sharper | `os/ftx-2027-iec/ftx_sharper.py` | `test/unit/test_ftx_sharper.py` | V-67 |
| B-66 Chats missed while away | `os/ftx-2027-iec/ftx_chats.py` | `test/unit/test_ftx_chats.py` | V-19 |
| B-67 The browser map's menu and chat | `os/ftx-2027-iec/patch-ots-map.mjs` | `test/ftx-2027-iec/patch-ots-map.test.mjs` | V-76 |
| B-68 Mule pins for someone on radio only | `test/bench/fml-lora-gw.py` | `test/unit/test_fml_lora_gw.py` | V-30 |
| B-70 A radio left alone | `os/ftx-2027-iec/ftx_radio.py` | `test/unit/test_ftx_radio.py` | V-30, V-80 |
| B-71 One phone can fill the channel | `test/bench/lora_load.py` | `test/unit/test_lora_load.py` | V-18 |
| B-73 What gives way when a link is busy | `os/ftx-2027-iec/ftx_first.py`, `os/ftx-2027-iec/templates/nginx-portal.conf` | `test/unit/test_ftx_first.py` | V-58 |
| B-74 Internet for setup by Wi-Fi or port | `os/ftx-2027-iec/ftx_lend.py` | `test/unit/test_ftx_lend.py` | V-53, V-54 |
| B-75 WPA3 for phones | `os/ftx-2027-iec/ftx_ap_wpa3.py` | `test/unit/test_ftx_ap_wpa3.py` | None: no adapter for it, not in this sprint |
| B-76 The setup map | `os/ftx-2027-iec/ftx_pick.py` | `test/unit/test_ftx_pick.py` | V-65 |
| B-77 The contact list | `os/ftx-2027-iec/ftx_presence.py` | `test/unit/test_ftx_presence.py` | V-20, V-76 |
| B-78 Zoom 19 by the MULE | `os/ftx-2027-iec/ftx_sharper.py` | `test/unit/test_ftx_sharper.py` | V-67 |
| B-80 The answer to an emergency | `test/bench/fml-lora-gw.py` | `test/unit/test_tak_alerts.py`, `test/unit/test_lora_freeze.py` | V-1, V-17, V-71 |
| B-81 Someone who fills the channel | `test/bench/lora_load.py`, `os/ftx-2027-iec/ftx_setup.py::filling_note` | `test/unit/test_lora_load.py` | V-18 |
| B-85 One path after the join form | `os/ftx-2027-iec/ftx_person.py::path`, `os/ftx-2027-iec/templates/phone-check.js` | `test/unit/test_ftx_person.py`, `test/ftx-2027-iec/phone-check.test.mjs` | V-2, V-11, V-71, V-73 |
| B-90 Recordings | `os/ftx-2027-iec/ftx_recordings.py` | `test/unit/test_ftx_recordings.py` | V-3, V-9, V-24, V-63, V-64 |
| B-95 `mule.local` | `os/ftx-2027-iec/templates/avahi-daemon.conf`, `os/ftx-2027-iec/templates/bridge-filter.nft` | `test/unit/test_ftx_render.py` | V-13, V-62 |
| B-115 One address and the menu | `os/ftx-2027-iec/ftx_look.py`, `os/ftx-2027-iec/ftx_web_name.py`, `os/ftx-2027-iec/ftx_go.py`, `os/ftx-2027-iec/templates/nginx-ots.conf`, `os/ftx-2027-iec/templates/map-menu.js` | `test/unit/test_ftx_nginx_pages.py`, `test/unit/test_ftx_go.py`, `test/unit/test_ftx_web_name.py`, `test/unit/ftx_browser_tls.bats` | V-13, V-62 |
| B-116 The Operations page, the log and the standby's rows | `os/ftx-2027-iec/ftx_operations.py`, `os/ftx-2027-iec/ftx_operations_words.py`, `os/ftx-2027-iec/ftx_operations_page.py`, `os/ftx-2027-iec/ftx_operations_map.py`, `os/ftx-2027-iec/ftx_operations_links.py`, `os/ftx-2027-iec/ftx_operations_log.py`, `os/ftx-2027-iec/ftx_radios.py`, `os/ftx-2027-iec/ftx_standby.py`, `os/ftx-2027-iec/templates/do.html`, `os/ftx-2027-iec/templates/units/ftx-operations.service` | `test/unit/test_ftx_operations.py`, `test/unit/test_ftx_operations_page.py`, `test/unit/test_ftx_operations_log.py`, `test/unit/test_ftx_standby.py`, `test/ftx-2027-iec/operations_layout.py` | V-85, V-86, V-87 |
| B-117 One list of what is on | `os/ftx-2027-iec/ftx_before.py` | `test/unit/test_ftx_before.py` | V-13 |
| B-118 Ideas left out of the Operations page | None: not built | None: not built | V-85 |
| B-96 The administrator's own package | `os/ftx-2027-iec/ftx_own_package.py` | `test/unit/test_ftx_own_package.py` | V-4, V-22, V-63, V-71 |
| B-100 ATAK voice | `os/ftx-2027-iec/ftx_voice.py`, `os/ftx-2027-iec/templates/units/ftx-voice.service` | `test/unit/test_ftx_voice.py`, `test/ftx-2027-iec/voice_run.py` | V-5, V-72 |
| B-101 Voice settings in the Android file | None: not built, waits for O-23 | None: not built | V-72 |
| B-105 The validation test | `test/ftx-2027-iec/validate.py` | `test/unit/test_validate.py` | V-8, V-10, V-31, V-65 |
| B-106 A `radio stuck` line on purpose | None: not built | None: not built | V-46, V-47 |
| B-110 Chats at 0, 0 from the browser map and LoRa | `os/ftx-2027-iec/ftx_presence.py` | `test/unit/test_ftx_presence.py` | V-20 |
| B-111 The TAK-style map: its switch, own box, dark, north and centre | `os/ftx-2027-iec/ftx_setup.py::write_tak_map`, `os/ftx-2027-iec/ftx_browser_position.py::access_reply`, `os/ftx-2027-iec/patch-ots-map.mjs` | `test/unit/test_ftx_tak_map.py`, `test/ftx-2027-iec/patch-ots-map.test.mjs`, `test/ftx-2027-iec/participant_layout.py` | V-77 |
| B-112 A person's card and the People list | `os/ftx-2027-iec/patch-ots-map.mjs`, `os/ftx-2027-iec/ftx-map-tools.ts` | `test/ftx-2027-iec/patch-ots-map.test.mjs`, `test/ftx-2027-iec/participant_layout.py` | V-77 |
| B-113 People as team-colour circles | `os/ftx-2027-iec/patch-ots-map.mjs`, `os/ftx-2027-iec/ftx-map-tools.ts` | `test/ftx-2027-iec/patch-ots-map.test.mjs` | V-77 |
| B-114 Switches for people, points and lines | `os/ftx-2027-iec/ftx-map-tools.ts` | `test/ftx-2027-iec/patch-ots-map.test.mjs`, `test/ftx-2027-iec/participant_layout.py` | V-77 |
