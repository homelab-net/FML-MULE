# Result of the final build sprint

Written 2027-01-01 by the cloud session, for the local session and the Program Owner, as
[FINAL-SPRINT-HANDOFF.md](FINAL-SPRINT-HANDOFF.md) asks. Everything here is `SIMULATED` or
`UNVERIFIED`. Nothing was run on the two nodes, a radio, a phone or a TAK app.

## 1. The commit and the browser map

- **Branch:** `claude/ftx-final-sprint`, draft pull request #433 into `ftx-2027-iec`.
- **Commit:** the last commit of pull request #433, which brings this version of this file.
  GitHub's results in section 3 are for that commit; the local results are for the same tree.
- **Browser map:** `ftx-browser-map-3`, SHA-256
  `5eec690ad7f9b8b60146cfde5537ce38977ecdf493e831bcc3412642aebcec4d`. Built here twice from
  fresh folders with the same result (BB-185). **Not published.** The inputs digest
  (`FTX_UI_INPUTS`) is `eb54bfe25de955db90f8f179c089cbd836c4b3402232881ed29d8662fbd07ff3`.
- **Not the same on every machine yet:** GitHub's `Offline OTS UI build` job built
  `1475696243d50eefc5dc4e615da87cd6a46b030b8af4309c8d23715594b7b130` from the same source
  (Node 22.24.0 there, 22.23.5 here). Its archive could not be downloaded here to compare, so
  the cause is not known. See section 5, step 2.

## 2. Each part

| Part | State | What is in the version |
| --- | --- | --- |
| 1. LoRa and emergencies | Done | Radio calls on their own thread; `radio stuck` log with the stack; watchdog 35 s, restart in about 45 s; the stop shown on the status page (BB-121). Refused packets sent again (BB-122). The answer to an emergency and to its end, once each (B-80). The person who fills the channel named (B-81). A warning for a radio that hears nothing (B-41) |
| 2. Onboarding and pages | Done | Four steps after the form, for iTAK, ATAK and WinTAK, with the administrator's own package in step 3 (BB-130, B-85, B-96). `go.<domain>` offers the map and the join (BB-131). "You joined as" (BB-132). OpenTAKServer's pages lead participants to ours (BB-133). Corrected iPhone advice (BB-134). USB internet: what is missing, and only networkd asks (BB-135, BB-136). One away answer, never at 0, 0 (BB-137, BB-184) |
| 3. Video recordings | Done | Off until turned on. A page of its own, a note before sharing, a new file each turn, 2 GB and the last 3 GB kept free, 30 days, delete after a question, kept on their node (B-90). The TAK list holds the live camera only (BB-140) |
| 4. Small items | Done | `mule.local` for each node's own phones (B-95). The administrator's own package, checked and copied (B-96). Places with notes for ATAK and WinTAK, off until turned on (B-45). B-72, B-39, B-8, B-25, B-79 |
| 5. Push-to-talk voice | Partly done | Step 1, browser voice, and step 2, ATAK voice through Debian's `mumble-server`, both off until turned on (B-44, B-100). Step 3, voice settings in the Android file, **left out**: Vx's setting names are not known until O-23 (B-101) |
| 6. One version | Done, except the install on a node | One branch, the browser map rebuilt and pinned, the checks below. The install and its undo were rehearsed only by GitHub's jobs (section 3), not on a node |
| 7. The validation test | Done | [VALIDATION-TEST.md](VALIDATION-TEST.md), 87 steps in parts A to G (V-77 added with B-111, V-85 to V-87 with B-116), with the Wi-Fi self-repair check (V-48) and the watchdog test (V-49) the Program Owner said yes to on 2026-12-30. `test/ftx-2027-iec/validate.py` (`sim`, `mule`, `watch`, `record`, `report`) and its tests (B-105) |
| TAK-style browser map, added 2027-01-01 | Done, off by default | The Program Owner chose the changes that fit from the mockup. One setup switch, **TAK-style map**: your own callsign and position box with a self marker, a short card on tapping a person with Chat and Centre, a People list, team-colour circles with ATAK's role letters, overlay switches, a lat/lon readout, a north badge, always dark (B-111 to B-114, BB-188). Left out: continuous sharing, the emergency button, a top toolbar, pins and drawing |

Nothing was left half built. Each part's bugs and backlog items are in
[BENCH-BUGS-2026-12-21.md](BENCH-BUGS-2026-12-21.md) (BB-121 to BB-185) and the
[backlog](VERIFICATION-AND-BACKLOG.md) (B-80 to B-110). Numbers not used: BB-139, BB-141 to
BB-159, BB-160 to BB-169, BB-172 to BB-179, BB-186 to BB-189, and the B-numbers between.

## 3. Each check

On this cloud machine (x86_64, Docker, no Chromium, no TAK server), at the commit above:

| Check | Result |
| --- | --- |
| `tools/lint.sh` | Exit 1. Every linter passes except `mutation-check` and `coverage-check`, which stop because the suite has the 3 failures in the next row. bats: 94 ok, 1 skipped (locale) |
| `pytest test/unit` with `.venv` | 2692 passed, 3 failed, 32 skipped. The skips are the radio tests that need the Meshtastic client (run in the next row), `qrcode` and `numpy`. The 3 failures are in `test_ftx_setup.py` (`..._admin_password_and_a_form_token`, `..._single_use_review`, `..._does_not_wait_for_the_tak_server`). They fail the same way here on the starting commit `2de9a746` and pass on GitHub; the cause here was not found |
| The radio tests with `.venv-lora` | 307 passed, 0 failed, 0 skipped (`validate.py sim`, V-1) |
| `validate.py sim` | 1464 passed, 3 failed (the same 3), 1 skipped. Radio twins and `recording_run.py` NOT RUN by it (need `--long`) |
| `node --test test/ftx-2027-iec/*.test.mjs` | 54 passed |
| `tools/build-ftx-ui.sh`, twice from fresh folders | Both `5eec690a...aebcec4d` (BB-185) |
| `radio-full-twin.py` on a simulated meshtasticd 2.7.26 (part 1) | PASS |
| `recording_run.py` with MediaMTX 1.23.0 (part 3) | 3 of 3: two turns two files, a kill leaves a playable file, no room stops recording and not live video |
| `bridge-filter.sh` in network namespaces (part 4) | 16 of 16 |
| `voice_run.py sim` and `voice_run.py mumble` (part 5) | 11 of 11 and 9 of 9 |
| `test_ftx_nginx_pages.py`, the real nginx with the rendered host configuration (part 2) | Every OpenTAKServer page as a participant and as the administrator: passed |

On GitHub, at the commit above:

| Check | Result |
| --- | --- |
| 19 of the 21 jobs | Passed: Python, LoRa (radio tests with none skipped, the twins), Fresh Debian install, Exercise-day soak, WAN-independent FTX data flow (the compiled browser map, built from this source by the job), Setup pages on phone screens (the page checks, with Chromium), Offline FTX workload and history, TAK cold start, Mesh, Toolchain resolves for arm64, Secret scan, Markdown, Document validation and the rest |
| Offline OTS UI build | Passed; its archive's SHA-256 differs from the pinned one (section 1) |
| FTX host on Debian 13 arm64 | **Failed**, only because it downloads `ftx-browser-map-3` from the releases page, which is not published: `HTTP Error 404` in `ftx_freeze.py kit` at `fetch_checked`. The only release file this branch changed is that one (`FTX_UI` in `install.sh`). It goes green once the local session publishes the release |

**Not run anywhere yet:**

- The page checks `setup_layout.py` and `participant_layout.py` here: this machine has no
  Chromium, and the proxy refuses the download. A separate agent confirmed it (AGENTS.md,
  "Done" 7): no browser on the machine, `PLAYWRIGHT_DOWNLOAD_HOST` points at a closed port,
  and apt has no candidate. GitHub's `Setup pages on phone screens` job runs them.
- `onboarding_run.py`, `load_run.py` with 20 phones (with recording and with voice),
  `atak_run.py`, `lab_smoke.py`: they need an installed node or the emulator.
- The install and its undo on a node (V-65 to V-70). GitHub's install jobs are the only
  rehearsal.
- Anything on the two nodes, a radio, a phone, or in ATAK, iTAK, WinTAK, TAK Aware or TAKX.

## 4. The freeze (BB-121)

- **Cause: not proven.** Two suspects, both read from the code that runs and both reproduced
  against stand-ins:
  - meshtastic 2.7.11, `MeshInterface._sendToRadio`, repeats `time.sleep(0.5)` for as long as
    the radio reports no free place. Firmware 2.7.26 reports a place again only once one is
    free, so a radio that cannot get on the air holds the caller. The heartbeat and the
    acknowledgements were sent with no check of the radio's room.
  - pyserial 3.5, `Serial.write`, retries without end when the USB line takes nothing,
    because the library opens it with `write_timeout=0`.
- **Ruled out:** a TAK client that does not read (that write is awaited, and the watchdog kept
  pinging), a lock shared with the reader thread (there is none in 2.7.11), and old packets
  sent again with each new one (a test written for that idea failed).
- **How it was shown:** with the real library against a stand-in that answers as the firmware
  source does, against a serial line nobody reads, and on a simulated meshtasticd 2.7.26 radio
  (`radio-full-twin.py`): 40 packets at once held the library's caller 50 to 55 s; through the
  new radio thread the gateway was held under a millisecond. An hour of simulated time with a
  full radio: no stall, 20 emergencies and 20 ends each answered once.
- **Next time:** the log names the stuck line (`radio stuck` with the stack, or every
  thread's stack before the watchdog ends it). A `SIGSTOP` drill shows only systemd's
  watchdog line and the status row, not the stack (B-106).

## 5. What the local session does

In this order. Each step names its validation step in [VALIDATION-TEST.md](VALIDATION-TEST.md).

1. **Review the pull request** for private details and for what it claims. Then on a laptop at
   the commit above:

   ```sh
   tools/install-deps.sh
   .venv-lora/bin/python -m pip install "$(grep '^pytest==' tools/requirements-dev.txt)"
   tools/lint.sh; echo "exit $?"
   python3 test/ftx-2027-iec/validate.py sim --venv .venv --lora-venv .venv-lora
   ```

   Expect `exit 0` from `lint.sh` and every suite PASS from `sim` (V-1 to V-10). Voice is in
   the version, so its suite runs.
2. **Build the browser map a third time and publish it:**

   ```sh
   tools/build-ftx-ui.sh /tmp/ui-src /tmp/ftx-browser-map-3.zip
   ```

   Build it twice from two fresh folders. If both give `5eec690a...aebcec4d`, the value in
   `install.sh`, publish the release `ftx-browser-map-3` with that archive. If both give
   another value, the build is stable on that machine but not across machines (section 1):
   put that value in `FTX_UI_SHA256`, commit it, and publish that archive. If the two differ,
   do not publish; BB-185 is not fixed there. A copy of the cloud build is in the project
   folder as `ftx-browser-map-3.zip`. Then re-run the red GitHub check in section 3.
3. **Run what the cloud could not:** two virtual nodes, 20 synthetic phones, power cuts, ATAK
   in the emulator, the page checks with Chromium (`setup_layout.py`,
   `participant_layout.py`), and the install and its undo on a spare card (V-65 to V-70).
4. **The LoRa program overnight on both real nodes**, from temporary memory. In the morning:
   `journalctl -u ftx-lora-gw | grep -E '"radio stuck"|"radio refused a packet"|"lora sent again'`
   and copy any stack into BB-121 (V-47).
5. **Merge into `ftx-2027-iec`** after its own checks, and ask the Program Owner for the one
   install.
6. **After the install, on each node:** `python3 test/ftx-2027-iec/validate.py mule --host
   <node> --sudo`. Expect every row PASS; read any oneshot unit that FAILs before counting it.
7. **Go through VALIDATION-TEST.md with the Program Owner,** parts B to G, with
   `validate.py watch V-17`, `V-32`, `V-45`, `V-47`, `V-48`, `V-49` for those steps and
   `validate.py record V-NN PASS --note "..."` for the rest, then `validate.py report --out
   report.md` at the end of each day.

## 6. Decisions for the Program Owner

The cloud session took the safer option each time and kept new features off. Each one can be
changed later.

- **Emergency answer:** the end of an emergency is answered "mule-1 received the end of your
  emergency." It goes behind emergencies and ahead of medevac and chat. Two nodes that both
  hear one emergency each answer it.
- **Gateway timings:** `radio stuck` after 35 s, watchdog 35 s, abort 10 s. A refused packet
  is sent again up to 60 times if urgent, 3 times otherwise.
- **Filling the channel:** named from 10 % of the channel and more than one packet a minute.
- **A radio that hears nothing:** warned after 10 minutes, not on the host.
- **Onboarding:** the away answer comes from "MULE", is not sent over LoRa or to the browser
  map, and a message from no place gets none. `ftxjoined` lasts 3 days. The `ftxots` mark only
  chooses pages; OpenTAKServer still asks for its password.
- **Recordings:** the page is for the administrator only. Recordings are not copied to the
  standby, and the teardown deletes them, so the card says to download them first. Nothing is
  deleted while the clock was never set.
- **Small items:** the bridge rule (B-25) and the 169.254 drop are on. avahi names every node
  `mule`, so a node no longer answers to its own `<hostname>.local`. The own package can be
  downloaded by anyone on the exercise Wi-Fi, one at a time. Places with notes: one switch for
  ATAK and WinTAK. B-72 joins hospitals only.
- **Voice:** two switches, both off: voice in the browser, and ATAK voice, which opens port
  64738 to anyone with its password. Voice goes on chat's Wi-Fi queue (802.1d 4); move it to
  ordinary if chat is late on the bench. At most 10 people in browsers and 10 in ATAK voice.
  Vx's password is typed by hand and shown on the setup card.
- **Pillow** is pinned at 12.2.0 rather than loosening the arm64 check.
- **TAK-style map:** off by default; a change reaches a browser when it next opens or reloads the
  map. Your own place comes only from **Find me**, and nothing new is sent. No altitude (a
  browser gives it above the ellipsoid, TAK above sea level); speed in km/h. The own box sits
  just above the buttons so it cannot cover them at 320 px. The People list shows only people
  drawn on the map.

## 7. Risks on real equipment

Most likely to fail first:

1. **The freeze may come back another way.** Its cause is not proven; the next stop should
   name the line. A 35 s watchdog ends any main-loop work that takes longer.
2. **How each TAK app shows the new messages** (the emergency answer, the away answer from
   MULE): untested in ATAK, iTAK, WinTAK, TAK Aware and TAKX.
3. **The patched browser map** compiled here, but no real browser has opened it: the sign-in
   paths to `/join/`, the voice panel, the recordings page.
4. **Voice on phones:** iOS Safari's WebCodecs Opus, the certificate of port 8447, and whether
   10 listeners make chat late. The Vx plugin is untested.
5. **The bridge rule and avahi** need nftables bridge support in the node's kernel; without
   it the second node becomes `mule-2.local`.
6. **Recordings:** a real power cut may lose more than a second; a clock that jumps more than
   30 days forward deletes them.
7. **The install** now adds `avahi-daemon` and `mumble-server` with its Qt and Ice libraries;
   an apt failure stops it.

## 8. The pause of 2026-12-30

The sprint stopped at 2026-12-30 23:12 UTC when the usage limit was reached, with parts 1 to
4 pushed (`7acc9d1e`) and the second round of work not started. The Program Owner asked for
it to be picked up on 2027-01-01, and the work above was done from `7acc9d1e` on. Nothing
from the stopped round was reused.
