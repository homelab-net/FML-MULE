# Final build sprint before the exercise

**Approved by the Program Owner on 2026-12-30.** Last new code: Saturday 2027-01-02, 22:00
Mountain Time. After that, fixes only. Exercise: 2027-01-23.

The background, the evidence and the working rules are in
[FINAL-SPRINT-HANDOFF.md](FINAL-SPRINT-HANDOFF.md). Read that file first.

## What the sprint delivers

1. **Finished code:** one tested version, ready to install, with the install and its undo
   rehearsed.
2. **A validation test to run later:** one guide and one program that cover every item below
   on real equipment.

## Decisions of the Program Owner, 2026-12-30

- Nothing is installed on the two nodes yet. One combined install follows the checks of
  2027-01-03, needs its own yes, and is planned by 2027-01-06.
- iPhones on their own LoRa radio keep Read-Only Mode **off**, so iTAK's emergency button
  works. About three of them at once; other remote people use Android or a plain radio.
- Video recordings are built now. The TAK video list holds live cameras only.
- Four stretch goals are in: `mule.local`, the administrator's own TAK package, places with
  notes in ATAK and WinTAK, and push-to-talk voice, "also available through the web browser".
- Participants never see OpenTAKServer's own pages.

## Rules

- **The order is the priority.** Parts 1 and 2 are never dropped. What has not passed by the
  cutoff stays out of the version, and the report says so.
- Recordings, voice and places with notes are **off until the administrator turns them on**.
- Emergencies, chat and positions go first. A feature that makes them late does not ship.
- Every feature names ATAK, iTAK, WinTAK, TAK Aware, TAKX and the browser map, and says which
  of them are untested.
- Every fix starts with a test that fails without it. What setup offers today keeps working.
- Every page: one main action, plain words, errors that say what happened and what to do,
  WCAG 2.2 AA, 320 CSS pixels wide, light and dark.

## Part 1. LoRa and emergencies

Files: `test/bench/fml-lora-gw.py`, `test/bench/tak_alerts.py`,
`os/ftx-2027-iec/templates/units/ftx-lora-gw.service`.

- **The gateway froze twice in one day** (BB-121). Find the cause, never wait for the radio on
  the main loop, record where it was stuck, and restart after about 45 s, not 180 s. The
  status page says when it last happened.
- **An iPhone's cancel crosses LoRa** (BB-120). Fixed on this branch.
- **An answer to an emergency from LoRa:** the relaying node sends the person a short direct
  message, "mule-1 received your emergency. This is not a promise of help.", once for the
  emergency and once for its end, behind emergencies and ahead of chat. `build_geochat` makes
  it, as in `_too_long`. The instructions say: no answer in 30 seconds, send it again and use
  your voice radio.
- **Someone who fills the channel** is named on the administrator's page, with what to change.
- **A node whose radio hears nothing** (B-41) shows a warning, because it could take over
  wrongly. A warning only: the takeover rules do not change.

**Pass:** 60 simulated minutes with a full radio queue and no stall; every emergency that
arrives is answered once; the exact iTAK messages in the handoff raise and cancel.

## Part 2. Onboarding and pages

Files: `ftx_person.py`, `ftx_go.py`, `ftx_render.py`, `ftx_places.py`, `ftx_wan.py`,
`patch-ots-map.mjs`, `templates/join.html`, `templates/phone-check.js`,
`templates/away.html`, `templates/nginx-ots.conf`, `DEPLOYMENT-GUIDE.md`,
`EXERCISE-CARDS.md`.

**One path on the page after the join form,** finished only when all four are done or skipped
on purpose:

| Step | iPhone, iTAK | Android, ATAK | WinTAK |
| --- | --- | --- | --- |
| 1. Connect | Upload Server Package | Two taps, as now | Import Manager, as now |
| 2. The node's map | Settings, Map Source, +, Add Map Source | In the file: pick it | In the file: check it |
| 3. Layers | Layers, +, Add Mission Package | One package for all | Same package, untested |
| 4. Check | Connected, position, map, test message | Same | Same |

- The node checks what it can see (connection, position, map tiles asked for, layer file
  fetched); the person confirms the rest. It builds on `map_steps()`, `phone-check.js` and the
  layer steps in `ftx_places.py`. Today the map step is folded away *before* the form and
  missing after it.
- `go.<domain>` offers **Open the map** and **Join**. Today a phone with a recent TAK
  connection is sent straight to the map (`ftx_go.py`, `target`), with no way to join.
- A browser that already joined sees "You joined as ALPHA" and its checks, not an empty form.
- OpenTAKServer's sign-in, dashboard and video pages lead participants to ours, by address and
  by its menus. The administrator keeps a link to them.
- **`away.html` and the guide give wrong advice** and are corrected: Read-Only Mode off, Mesh
  to CoT Converter off, location on. Also said: chat in iTAK has no photo button, so use a pin;
  save a photo to Files first; drawings need **Broadcast**.
- **Internet by USB:** the update adds `usbmuxd` to nodes that lack it. The setup page says
  what is missing (Trust This Computer, Personal Hotspot, or the helper) and names the node.
  Only one program asks the phone for an address; two did on the bench.
- **Someone who left:** a direct message to them gets one answer, "BRAVO is away. They get
  your message when they return.", from `ftx_presence.py` and `ftx_chats.py`.

**Pass:** the page checks; every OpenTAKServer page tried as a participant and as the
administrator; the path from form to layers followed with synthetic phones.

## Part 3. Video recordings

Files: `ftx_video.py`, `ftx-live-video.ts`, `patch-ots-video.py`, new `ftx_recordings.py`.
MediaMTX is already used for live video and can record; quote its documentation beside each
setting.

- A page of its own: "ALPHA, Sat Jan 23, 14:32, 12 minutes, recorded", to play or download.
- Each turn makes a new recording. None is overwritten.
- The person who shares is told it is recorded before they start.
- 2 GB at most, and never the last 3 GB of the card. When full, recording stops, live video
  goes on, and the administrator is told.
- Kept 30 days, as the exercise record. The administrator can delete one after a confirmation.
- They stay on the node that made them. After a takeover the page says so.

**Pass:** two turns give two recordings; a power cut leaves a playable file; 20 simulated
phones keep chat on time while recording.

## Part 4. Small items

| Item | What |
| --- | --- |
| `mule.local` | Opens the start page. `avahi-daemon` runs on both nodes. Each node answers its own phones only, so two nodes do not clash. `go.<domain>` stays. The secure pages keep their one-time certificate warning, and some Android phones do not look up such names |
| Own TAK package | The administrator uploads a data package at setup or later. It is checked, 50 MB at most, copied to the standby, and offered in step 3 of onboarding |
| Places with notes | ATAK and WinTAK get the marker packages iTAK has, one switch for each kind. A note stays private until its author sends it (B-45) |
| B-72 | Several pins for one hospital become one, with the fuller name |
| B-39 | An administrator locked out by wrong passwords can get in by network cable |
| B-8, B-25, B-79 | Martin's map address, the bridge rule on the phones' Wi-Fi, picture tests on GitHub |

## Part 5. Push-to-talk voice (B-44)

New `ftx_voice.py` and a page in the browser map. In this order, stopping at the first that
fails:

1. **Browser voice.** Hold to talk, on an iPhone, Android or a computer. It uses the browser
   map's sign-in. One channel, one person at a time, 30 seconds a turn, the talker's name shown.
2. **ATAK voice.** A Mumble server from Debian's packages for the Vx plugin, joined to the same
   channel.
3. **Voice settings in the Android connection file.**

- Opus, about 24 kbit/s for each listener. WebCodecs in Safari encodes Opus from iOS 26;
  ask `AudioEncoder.isConfigSupported()` and tell an older browser that voice does not work.
- Behind emergencies, chat and positions, and ahead of maps. Never over LoRa. Off over HaLow
  alone until it is measured.
- Not recorded, and kept apart from the DM-32 radios (`FML-ADR-067`).
- On an iPhone, voice may stop when another app is in front or the phone is locked. The page
  says so.
- Steps 2 and 3 are tested with a plain Mumble client. With the Vx plugin they are untested.

**Pass:** two browsers and one Mumble client hear each other; 20 simulated phones with 10
listeners keep at most 1 % of chats late.

## Part 6. One version

Merge everything into one branch; update the guide, cards, backlog and rebuild kit; run every
check; rehearse the install and its undo.

## Part 7. The validation test

- `VALIDATION-TEST.md`: numbered steps, each with what to do, what should happen, a pass mark
  and a place for the result, in parts that can be run on different days.
- `test/ftx-2027-iec/validate.py`: `sim` runs what needs no hardware, `mule` is a read-only
  check of a real node, `watch V-12` observes one step and says PASS or FAIL, `report` makes
  one page of what passed, failed and was not run, with version and date.
- A table links every open backlog item and each gap of 2026-12-30 to its code, its automatic
  test and its validation step.
- The program is tested too: it reports FAIL when something is broken on purpose. People it
  creates are removed by it. It never prints a password or a position.

| Part | Steps |
| --- | --- |
| A. Automatic | Every feature, `SIMULATED` |
| B. One iPhone, about 75 minutes | Onboarding, `mule.local`, 10 emergencies and cancels over LoRa, the answers, missed chats, away contacts, files, own package, live video, recordings, voice, team points (O-25), offline map (O-5, O-6), mobile data (O-7), map edges (O-27) |
| C. Two nodes on the bench, about 3 hours | D1 to D9, LoRa only (O-16, O-17, O-19), takeover (O-22), self-repair (O-21), battery swap (O-11), internet by Wi-Fi, Ethernet and USB (B-17, B-74), video and voice over HaLow, chat ahead of files (B-55), LoRa beside HaLow (B-47), record and report (B-30, B-59) |
| D. A spare card, about 1.5 hours | Fresh install without a PC (O-1), zoom 19 timed (B-78), start over (B-57), teardown. Never on the working cards |
| E. Other apps, about 1 hour | WinTAK, ATAK, TAK Aware and TAKX: map, chat, pins, emergency, medevac (B-62), contacts, video, layers |
| F. Outdoors | Range (O-26), relay radio (O-13), tracker (O-9), cold (O-12), gloves and dark |
| G. People | Two first-time users, then about 20 people on real Wi-Fi |

## Not in this sprint

| Item | Why |
| --- | --- |
| A third node, any node as host (B-10, B-27) | Two nodes exist |
| Find a radio (B-52) | Legal review first |
| Meshtastic 2.8 radios (B-19) | Every radio stays on 2.7.26 |
| Encrypted card, one Wi-Fi login each, roles, administrator log, a key for each node (B-40) | Too large this close to the exercise |
| Resting the ALFA (B-46), battery readings | Need the battery and power measurements |
| Internet between nodes, hotel sign-in, remote teams, handheld-radio voice | Not needed for the exercise |
| Team points with a switch of their own | Waits for O-25 |
| WPA3 for phones on a real adapter (B-75) | No adapter for it |

**If time runs short,** drop in this order: ATAK voice, browser voice, places with notes, own
package, recordings.
