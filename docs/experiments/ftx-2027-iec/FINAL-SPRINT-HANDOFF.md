# Handoff to a cloud session, and back

Written 2026-12-30 for the work in [FINAL-SPRINT.md](FINAL-SPRINT.md). A cloud session builds
and simulates. The local session, on the Program Owner's computer, then does everything that
needs the two nodes, a radio, a phone or a release.

## Start here

1. Read `AGENTS.md`, this file, [FINAL-SPRINT.md](FINAL-SPRINT.md) and the
   [backlog](VERIFICATION-AND-BACKLOG.md).
2. Start from the branch `claude/ftx-final-sprint`. It is `ftx-2027-iec` at `57ec760` plus the
   plan and the fix for BB-120. `ftx-2027-iec` already holds pull requests #408 to #432, so
   none of that is built again.
3. Run the quick checks once before changing anything, to know the tree was clean.

## Who does what

| Work | Cloud | Local |
| --- | --- | --- |
| Code, tests, documents, the validation guide and program | Yes | Review |
| Simulation: synthetic phones, simulated radios, virtual nodes if the machine allows | Yes | What the cloud could not run |
| ATAK in the Android emulator | Only if the machine can | Yes |
| Merge into `ftx-2027-iec` | No | Yes, after its own checks |
| Publish `ftx-browser-map-3` | No, build only | Yes |
| The two real nodes, the overnight LoRa run, the install | No | Yes; the install needs the Program Owner's yes |

## Limits for the cloud session

- One branch and one **draft** pull request into `ftx-2027-iec`. No merge, no release, no
  change to `main`, no force push, no other branch touched.
- No message to anyone outside that pull request. No spending. No tak.gov.
- **The repository is public.** No real name, callsign, address, coordinate, network name,
  password, key or captured traffic. Test places use 39.2, -98.4; people are ALPHA and BRAVO.
- Nothing is called tested on hardware. Results are `SIMULATED`.
- Text for people has no em dashes, uses plain words, and markdown lines stay within 100
  characters (tables excepted).
- `AGENTS.md`, "Done" 7, applies: a separate agent confirms anything called blocked. A real
  node, radio or phone that the cloud lacks is a known outside limit and needs no agent.

## What the iPhone session of 2026-12-30 showed

An iPhone with iTAK 2.12.3, both nodes, and a small Meshtastic tracker. Bench notes, not
`HARDWARE-VERIFIED` evidence.

**Worked:** joining in about 80 seconds; chat, emergency, cancel, drawings and a pin with a
photo over Wi-Fi; live video; chat both ways and a plain pin over LoRa; the "Position last
heard" text on a silent radio; internet from an iPhone by USB on the node that had `usbmuxd`.

| Gap | What was seen | Part |
| --- | --- | --- |
| Gateway froze | Twice on one node: 11:06 (old program) and 13:47:51 (new), each about 3 minutes with nothing relayed | 1 |
| Cancel refused over LoRa | BB-120 | 1, fixed |
| An emergency was lost | 4 sent over LoRa, 3 arrived. iTAK sends once, does not repeat, and shows nothing. Five positions from the same phone followed the lost one within 7 seconds | 1 |
| One iPhone filled the channel | 21 positions in 4 minutes, 45 % of the channel; about 1 a minute and 16 to 22 % later | 1 |
| Wrong advice | Read-Only Mode on: iTAK sends nothing, says nothing, and sends nothing later. Mesh to CoT Converter on: four strangers' radios became contacts in 4 minutes. Location set to Never: a frozen position goes on being sent as if fresh | 2 |
| No map or layer steps after joining | The person got only the server steps | 2 |
| OpenTAKServer's pages | A phone with a TAK connection was sent to the map, met a sign-in page and could not join | 2 |
| Empty form after joining | Going back to the join page offered the form again | 2 |
| iPhone by USB did nothing on one node | No `usbmuxd`, and no message. It was also the wrong node: they look the same | 2 |
| Two programs asked the iPhone for an address | NetworkManager and systemd-networkd | 2 |
| People who are away look normal | A message to someone offline gives no sign. Opening a contact with no position moves the map to 0, 0 | 2 |
| Old clips looked live | Test clips stood in the TAK video list beside the live camera | 3 |

**iTAK's alert messages.** Raise and cancel have the same type, `uid` and `time`. The exact
form, with invented values, is `ITAK_RAISE` and `ITAK_CANCEL` in `test/unit/test_tak_alerts.py`.

### The freeze, in detail

- `watchdog()` in `test/bench/fml-lora-gw.py` pings every 30 s on the main loop, and the unit
  has `WatchdogSec=180s`. The main loop was therefore stopped, not only the radio.
- Nothing was waiting to be sent in the last log lines, and the node's other services ran on.
- **Suspect, not proven:** in meshtastic 2.7, `_sendToRadio` repeats `time.sleep(0.5)` for as
  long as the radio reports no free place in its queue, with no limit. `radio_room()` guards
  `send_held` and `forwarder_send`. The `sendData` calls in `forwarder_in` (acknowledgements)
  and `send_heartbeat` have no guard.
- Look for other causes too: a serial read or write that blocks, a lock shared with the
  library's reader thread, and the write to a TAK client that does not read.
- Whatever the cause, the log has to name the line that was stuck the next time.

### Voice, what is already known

- `VOICE-BENCH.md` here, and `docs/evidence/TBR-VOICE-01/` on `main`. Vx is an ATAK plugin for
  Android only and talks to a Mumble server. It refuses a certificate it does not trust.
  Whether an imported file can set its password is unknown.
- OpenTAKServer has `OTS_ENABLE_MUMBLE_AUTHENTICATION`, which needs `zeroc-ice`. There was no
  arm64 wheel for it.
- Debian 13 has `mumble-server` 1.5.735 and `libopus0`, but no `python3-pymumble` package.
- Look at existing projects before writing any: `mumble-web`, `mumble-web-proxy`, `pymumble`.
  Check the licence and the last release of each.

## Running the checks

- `tools/install-deps.sh` makes the environments; `--only lora` adds the Meshtastic client and
  the simulated radio (needs Docker).
- While working: `ruff check .`, `ruff format --check .` and
  `pytest -q -n 4 test/unit/test_...`. Run the gateway and radio tests with `.venv-lora`;
  without it they are **skipped, not passed**.
- Pages: `test/ftx-2027-iec/setup_layout.py`, with the versions pinned in the `setup-pages` job
  of `.github/workflows/lint.yml`.
- Before the last push: `tools/lint.sh`, read by its exit code. About 25 minutes.
- GitHub runs the full set on the pull request, including the host install on Debian 13 arm64.
  A pull request with a merge conflict shows no checks at all.
- `test/ftx-2027-iec/README.md` lists the end-to-end tests. Run what the machine allows and
  list the rest as not run.

**The browser map.** A change to `patch-ots-map.mjs`, `ftx-participant.css`,
`ftx-map-tools.ts` or `ftx-live-video.ts` needs a new build. Leave these changes to the end:

1. Build with `tools/build-ftx-ui.sh`. The same source always makes the same archive.
2. Set `FTX_UI=ftx-browser-map-3`, `FTX_UI_SHA256` and `FTX_UI_INPUTS` in
   `os/ftx-2027-iec/install.sh`.
3. Test an install with the local archive (`--browser-ui`, `--browser-ui-sha256`).
4. Checks that download the archive stay red until the local session publishes it. Confirm that
   the download is the only reason, and write it down.

## How to work

- Follow the order of the parts. One or more commits for each part, pushed as soon as its tests
  pass, so that nothing is lost if the session ends.
- Next free numbers: backlog **B-80**, bugs **BB-122**. Never reuse one.
- Update the guide, the cards, the backlog and `CHANGELOG.md` in the same commit as the code.
- At a choice that belongs to the Program Owner, take the safer option, keep the feature off,
  and list it under "Decisions" in the result. Do not wait.
- Stop adding features on 2027-01-02 at 22:00 Mountain Time, or earlier if the checks need the
  time. Parts that are not finished are left out whole, not half merged.

## Handing it back

Write `FINAL-SPRINT-RESULT.md` in this directory, put its summary in the pull request, and mark
nothing ready for review. It holds:

1. **The commit** the results are for, and the digest of the browser map archive.
2. **Each part:** done, partly done or left out, and why.
3. **Each check:** the command, the result, or "not run" with the reason. Skipped tests are
   counted.
4. **The freeze:** the cause if it was found, and how it was shown.
5. **What the local session must do,** in order, with exact commands and the expected result.
6. **Decisions** for the Program Owner.
7. **Risks:** what is most likely to fail on real equipment.

## What the local session does then

1. Reads the pull request as a reviewer, checks it for private details, and runs the full checks
   on its own machine.
2. Runs what the cloud could not: two virtual nodes, 20 synthetic phones, power cuts, ATAK in the
   emulator, the install and its undo.
3. Publishes `ftx-browser-map-3` and runs the red checks again.
4. Runs the LoRa program overnight on both real nodes, from temporary memory.
5. Merges into `ftx-2027-iec`, and asks the Program Owner for the one install.
6. Goes through `VALIDATION-TEST.md` with the Program Owner.
