# Changelog

Notable changes to this repository. The format follows Keep a Changelog loosely
and the versioning scheme in `os/release/README.md`.

Two things are recorded here that a changelog does not usually carry, because
this program needs them visible:

- **Cold start drills**, including drills that were **skipped**. A silently
  skipped drill is indistinguishable from one that was never scheduled. See
  `docs/verification/README.md`.
- **Deployment freeze exceptions**. A promotion during a freeze is recorded with
  who authorised it, by name. See `os/release/README.md`.

## Unreleased

### A fresh card rehearsal on virtual machines

- `docs/experiments/ftx-2027-iec/FRESH-CARD-REHEARSAL.md`: a step-by-step run from two blank
  Debian 13 virtual machines, through the one-line install, the setup page, the exercise area
  and its maps, the second MULE joining, ATAK in the Android emulator and synthetic phones,
  an emergency and its end, the Operations page, and the teardown. The real area is read at
  run time from a file outside the repository. Not yet run; its results will be `SIMULATED`.
- `test/ftx-2027-iec/fresh-card-rehearsal.sh` drives the install, the area and the teardown,
  and refuses any machine that is not a marked rehearsal VM, a Raspberry Pi, or a node
  address. `test/unit/ftx_fresh_card_rehearsal.bats` tests the refusals with a fake `ssh`.

### One list of what can be turned on

- **Before the exercise** on the setup page (`/setup/before`, B-117): every optional feature in
  one place, each on or off, with a link to its switch: joining with a code, live video,
  recordings, voice, ATAK voice, the TAK-style map, one marker for a team on LoRa, the
  administrator's own TAK package, internet for phones, and places with notes once places are
  here. A setting that cannot be read says "Not known". It changes nothing itself. `SIMULATED`.

### The Operations page, the exercise log and "What you can do"

- **Operations** on the setup page (`/setup/operations`, B-116): one summary of who was heard,
  where, and which links between the nodes work. `ftx-operations.service` on the TAK host
  writes it every 10 s from the TAK database, read in a read-only session, and the node's own
  radios (`ftx_operations.py`, `ftx_radios.py`, `ftx_operations_links.py`). Nothing of it is
  given to phones. The page shows each emergency first, with its coordinates and its distance
  and direction from the nearest node, then what needs the administrator, the map, the people
  with the longest silence first, and each link between nodes as working, one way, lost or
  unknown. Someone heard by no route for 10 minutes is "Quiet", and the page says that quiet
  may only mean out of range. A summary older than 45 s puts "Not current since" and the time
  on top, with "use voice radio". There is no list of expected people, so the page never says
  that everyone is accounted for (Program Owner, 2027-01-01: "No list"). `SIMULATED`.
- Its map is always the topographic one. It fits itself to the nodes, every emergency and
  everyone's last place today, at zoom 16 at most, and goes to 19 by hand with the deepest
  picture enlarged. Someone far from the rest is an arrow at the edge with name, distance and
  age. A node's place can be set by hand (`ftx_operations_map.py`). `SIMULATED`.
- The standby's status page says **Main MULE heard on LoRa** and **Able to take over** (how
  old its copy is). While it cannot reach the host by Wi-Fi or HaLow it adds **Takeover**
  (whether and when one would start) and **People and emergencies**, which it cannot show
  until a takeover finishes. It shows no names or positions (`ftx_standby.py`). `SIMULATED`:
  unit tests only, as the virtual nodes have no LoRa radio.
- **Log**, beside the Operations page (`/setup/operations-log`): emergencies, people who join
  or go quiet, nodes and links that come and go, then pins and messages, who to whom and never
  the text. It says when it began and where it may have a hole, shows the newest 300 lines,
  keeps about 2 MB on the host and is deleted by the teardown (`ftx_operations_log.py`).
  `SIMULATED`.
- **What you can do** (`do.html`), in every page's menu: how to get help now, then talking,
  video, pins, leaving the Wi-Fi and what to do when something does not work. A line about
  voice, video or recordings says whether the administrator has it on. `SIMULATED`.
- Beside the Join button, and on each person's connection page, a notice says what the
  administrators can see: where someone is, when they were last heard, which node they are
  on, their pins, who they message, and that they can get the text of private messages, kept
  30 days after the exercise. `SIMULATED`.
- ATAK, iTAK, WinTAK, TAK Aware, TAKX and the browser map are unchanged. What the page reads
  from each of them is untested with a real phone, and no page here was opened on a real node.
  The validation test has 87 steps now: V-85 to V-87 are these.

### One address for people, and a menu

- `mule.local` opens setup, joining, the browser map and live video on the TAK host, from either
  node's Wi-Fi. `ots.<domain>` and `go.<domain>` still work (B-115). While the
  TAK host is away, each node answers for the name itself and says what is happening
  (`ftx_web_name.py`), and gives the name back at the host's first answer.
  `status.<domain>` opens the node's status page again, not the join page. `SIMULATED`.
- Every page and the browser map have a menu, for when a page does not lead someone on.

### A LoRa radio left at low power is set right

- The radio setup names a transmit power below 22 dBm in the US and sets it to the region's
  limit (BB-194). `SIMULATED`.

### The standby takes the browser map of an update

- `install.sh --configure` installs the map given with `--browser-ui` on a standby too. Before,
  a takeover served the old map (BB-190). `SIMULATED`: two virtual nodes.

### The validation test names the version a node runs

- `validate.py mule` reads the `COMMIT` file, because an installed node has no `.git`
  (BB-191). `SIMULATED`: a virtual node.

### A switch on the setup page shows its new state

- TAK-style map, live video, recordings and voice: the page that follows the button waits for
  the change, at most 4 seconds, so its card no longer shows the old state (BB-192).

### The onboarding test reads a refusal again

- `onboarding_run.py` reads the join page's reason with its `role=alert` (BB-193).
  `SIMULATED`: a virtual node.

### The TAK-style browser map

- A switch on the setup page, **TAK-style map**, off by default (Program Owner, 2027-01-01:
  "Build the ones that fit"). When on, the map in a browser is always dark, has a north
  badge, a box with the person's own name and, after **Find me**, their place and a blue
  arrowhead, the centre in decimal degrees, people as circles in their team colour with
  ATAK's role letter, a short card on a tap with **Chat** and **Centre**, a **People** list,
  and switches for people, points and lines (B-111 to B-114). The node adds one field to
  the browser's access answer, the person's own name, only while the switch is on. A white
  team is drawn white, not black as OpenTAKServer 1.8.4 gives it (BB-188). Only the browser
  map changes; ATAK, iTAK, WinTAK, TAK Aware and TAKX do not. Off, the map is as it was.
  `SIMULATED`: unit and Node tests, OpenTAKServer-UI's own strict TypeScript check on the
  patched source, and page checks in Chromium on GitHub. It needs the rebuilt browser map.
  The validation test has 84 steps now: V-77 is this map, and the steps after it moved up
  by one.

### GitHub checks after parts 1 to 4

- The nginx page test moves every listener to loopback, so it runs on a runner that is not
  root. Three radio test files skipped everywhere; the LoRa job runs them now, and
  `tools/validate-docs.sh` check 28 fails a file left out (BB-180).
- The failover and direct-message twins build their gateways as the node does (BB-181).
- Pillow is pinned at 12.2.0, which has aarch64 wheels the arm64 check accepts (BB-182).
- The compiled browser check follows the decided paths: participants are sent from
  OpenTAKServer's pages to ours, and the administrator's stages carry the setup page's mark
  (BB-183). It needs the rebuilt browser map.
- The browser map is `ftx-browser-map-3`, built from this source and not yet published. Two
  builds of one source now make one archive: the build's own date is set from the pinned
  commit (BB-185).
- Two more checks that went red on GitHub after the merges are fixed: a teardown test that read
  the real voice folder (BB-186), and the compiled browser check's anonymous question (BB-187).

### Push-to-talk voice

- Voice on the browser map, off until the administrator turns it on (B-44, step 1 of
  FINAL-SPRINT.md part 5): one channel, one person at a time, 30 seconds a turn, the
  talker's name shown, at most 10 people. The browser encodes Opus at 24 kbit/s itself;
  the node passes packets on and keeps nothing. Behind chat and ahead of maps on a port
  of its own, never over LoRa, refused over HaLow alone. An older browser is told that
  voice does not work there. `SIMULATED`: unit tests and `test/ftx-2027-iec/voice_run.py`
  through the node's own nginx settings. The voice settings in the Android file (B-101)
  are not built: they wait for O-23.
- ATAK voice, a switch of its own, off by default (B-100, step 2): Debian's
  `mumble-server` on the TAK host for ATAK's Vx plugin, joined to the same channel, one
  talker at a time for the browsers, recording refused, anyone on HaLow alone put out.
  `SIMULATED` with Mumble's own 1.5.735 server and pymumble as the phone; untested with
  Vx.

### The validation test

- `docs/experiments/ftx-2027-iec/VALIDATION-TEST.md`: the test of the final sprint on real
  equipment, in parts A to G that can be run on different days, 83 numbered steps, each with
  what to do, what should happen, its pass mark and a place for the result. It includes the
  Wi-Fi self-repair check (BB-42) and the hardware watchdog test, which the Program Owner
  added to the bench tests on 2026-12-30, and the gateway's freeze drills of BB-121. Steps for
  voice are skipped when voice is not in the version. A table links every open backlog item and
  each gap of 2026-12-30 to its code, its test and its step. Nothing in it has been run on
  equipment yet.
- `test/ftx-2027-iec/validate.py`: `sim` runs part A and counts skipped tests as skipped, never
  as passed; `mule` checks a real node and only reads; `watch` watches six steps and says PASS
  or FAIL; `report` makes one page with the version and the date. It never prints a password
  or a position, and removes the test accounts it makes (`SIMULATED`: `test_validate.py`
  against a fake node that refuses anything but a read).
- The LoRa gateway's log marks each answer to an emergency, so the validation test can count
  them (BB-171). A gateway test failed, instead of being skipped, on a computer without the
  Meshtastic client (BB-170).

### Live video

- Recordings of the live camera, off until the administrator turns them on (B-90). Each
  turn is one recording, the person is told before they start, at most 2 GB and never the
  last 3 GB of the card, kept 30 days on the node that made them. A page on the setup site
  plays, downloads and deletes them. `SIMULATED`: unit tests, and the real MediaMTX
  1.23.0 with ffmpeg as the phone (`test/ftx-2027-iec/recording_run.py`).
- The TAK apps' video list holds the live camera only. Old test clips no longer stand
  beside it looking live (BB-140, unit test on OpenTAKServer 1.8.4's own code).

### Emergencies over LoRa

- The LoRa gateway no longer waits for its radio: the radio works on a thread of its own,
  and the heartbeat and acknowledgements wait for a free place like everything else. A radio
  that stops answering is named in the log with the line it waited on, and the gateway starts
  again in about 45 seconds, not 3 minutes. The status page says when it last happened. The
  cause of the two stops of 2026-12-30 is not proven yet (BB-121, `SIMULATED`).
- A packet the gateway's radio refused because it was full was lost without a word. It is
  now sent again: emergencies, their answers and the heartbeat up to 60 times (BB-122,
  `SIMULATED`).
- Someone who raises an emergency over LoRa gets one answer from the node that relays it,
  "mule-1 received your emergency. This is not a promise of help.", and one for its end
  (B-80, `SIMULATED`; untested in every TAK app).
- The setup page names someone whose radio fills the LoRa channel, by the callsign their
  phone sends, with what to ask of them (B-81, `SIMULATED`).
- The status page of a node that could take over warns when its LoRa radio has heard no
  other radio for 10 minutes, as with a lost antenna. A warning only (B-41, `SIMULATED`).
- An iPhone's cancel of an emergency now crosses LoRa. iTAK gives it the same time as the
  emergency, and the gateway took it for a repeat (BB-120, unit test and a two-radio trial).
- The last build sprint before the exercise is planned in
  `docs/experiments/ftx-2027-iec/FINAL-SPRINT.md`.

### Small items of the final sprint

- The answer "BRAVO is away" stands where the writer's message was written, never at 0, 0,
  where iTAK would move the map when it is opened; a message at no place gets none (BB-184,
  `SIMULATED`; untested in every TAK app).
- The administrator's own TAK package is offered in step 3, **Layers**, of the join page
  and the connection page, also on a node with no places (B-96, `SIMULATED`; untested in
  every TAK app).
- `http://mule.local` opens the start page. Each node answers it for the phones on its own
  Wi-Fi only, so two nodes never clash over the name (unit tests and two stand-in nodes in
  network namespaces with avahi-daemon; no real phone yet). `go.ftx.lan` stays.
- A phone that gives itself an address in the node join range is dropped on the phones'
  Wi-Fi (B-25, the same stand-in nodes).
- The administrator can upload a TAK data package of their own on the setup page. It is
  checked (a zip with a TAK manifest, nothing that leaves the package, 50 MB at most),
  copied to the standby, and offered to people who join (unit tests; no TAK app has
  imported one yet).
- Places with notes in ATAK and WinTAK: off until the administrator turns it on. Then both
  get one package of markers for each kind, as iTAK does, and a note stays on the phone
  until its author sends it (unit tests; not tried in ATAK or WinTAK).
- One hospital on two lists under two names, such as a "Medical Center" and a "Hospital"
  on one campus, is one pin with the fuller name (B-72, unit tests).
- An administrator locked out of the setup page by wrong passwords gets in by cable: a
  laptop on the host's network port, at `https://169.254.77.N/setup/`, is held only to
  its own limit (B-39, unit tests; not on a real node yet).
- A map's TileJSON names the node's own map address, not Martin's (B-8).
- The tests that draw map pictures run on GitHub: Pillow is in the pinned toolchain, and a
  test fails if a development dependency is missing from it again (B-79).

### Joining

- After the join form, one path of four steps: connect, the node's map, layers and a check, for
  iTAK, ATAK and WinTAK. The MULE marks what it sees; the person marks the rest or skips a step
  (BB-130, B-85, unit tests only).
- `go.<domain>` offers a phone already on TAK the map and still the way to join. It sent it
  straight to the map (BB-131, unit tests only).
- A browser that joined and opens the join page again sees who it joined as and its checks,
  not an empty form (BB-132, unit tests only).
- Participants never see OpenTAKServer's own pages: its sign-in, dashboard and video pages
  lead to the join page and the browser map. The administrator keeps them from the setup
  page (BB-133, tested with the rendered nginx configuration on loopback).
- The radio page and the guide gave iPhones wrong advice. They now say Read-Only Mode off, Mesh
  to CoT Converter off and location on, that chat in iTAK has no photo button (use a pin),
  and that drawings need Broadcast (BB-134).
- Internet from an iPhone by USB: the setup page names the MULE and says what is missing, the
  helper for iPhones, Trust This Computer or Personal Hotspot. Only systemd-networkd asks the
  phone for an address (BB-135, BB-136, unit tests only).
- A direct message to someone who is away gets one answer, "BRAVO is away. They get your
  message when they return.", once for each absence. The browser map draws nobody at 0, 0
  (BB-137, BB-138, unit tests only).
- The join pages show one step at a time, and whether the phone's TAK app is connected
  and its position has arrived. If not, they say what to try (unit tests only).
- The accounts list says who has not joined, is not connected now or is connected.
- A new page for someone going out of Wi-Fi range with their own radio. No real phone
  has done it yet, and the page says so.
- The setup page warns when it hears a radio on Meshtastic 2.8 or later, whose TAK
  messages the gateway cannot read. Nothing said so before.

### The clock button after network time is lost

- The setup page offers **Set the clock from this phone** again when network time set
  the clock and the node has given it up, unless enough phones check it. It said the host
  corrects the clock by itself, and nothing did. The node gives network time up some time
  after the internet is lost, not at once.

### HaLow between the nodes (bench)

- `install.sh` installs the HaLow kernel too when `FML_FTX_HALOW` names a folder of its
  files, and the offline kit can hold that folder (`SIMULATED`; a fresh Pi is to do).
- A HaLow update cut short leaves the stock kernel in charge. It could leave the node
  set to start a half-copied one. A bundle from before the driver fix is refused.
- A simulated phone signed up and used TAK over HaLow alone, on two Pi 4s (O-15).
  A real phone is still to do.
- HaLow now has MTU 1500. At 1560 the card dropped every full-size packet, so pings
  passed while web pages hung.
- LoRa on 919.875 MHz interrupts HaLow on 925 MHz; on 902.875 MHz it had one
  5 s outage in an hour on the bench (B-47, `TBR-RF-02`).

### Takeovers (bench)

- A host whose old host comes back no longer loses its address for good, which left
  nobody serving (BB-104, seen and retested on two Pi 4s).
- A node that has just become the standby fetches the host's copy after 30 s, not 4
  minutes, and a new host writes it after 100 s, not 3 minutes. Until the standby has
  it, a second loss still leaves nobody serving (BB-103, retested on two Pi 4s).
- LoRa alone between two Pi 4s carried positions and All Chat, and the standby's status
  page said that TAK does not work there (O-16, BB-86; simulated phones).
- Retested on two Pi 4s with simulated phones: a second loss (BB-66), a failed start-up
  check (B-37) and three joint restarts (BB-68). A real iPhone did not come back to the
  Wi-Fi by itself after one takeover (BB-105, open).
- A copy written while a host steps down keeps the old takeover number, so its records
  cannot pass for the new host's.

### Test reports and the real-ATAK check

- The report from `ftx_collect.py` no longer names people in the certificate lines the
  TAK server prints when someone joins (B-43).
- `atak_run.py` turns off the emulators' shared Wi-Fi. ATAK talked phone to phone over
  it, so the check could pass with the server out of reach.

### Links between nodes: cable first, then Wi-Fi, and a 50 MB limit (`SIMULATED`)

- A cable between two nodes is used before a radio, and the ALFA Wi-Fi link before
  HaLow while it is sound (`FML-ADR-092`). The ALFA mesh stays on channel 36, 5 GHz
  (Program Owner, 2026-12-25).
- Places may cross HaLow. Maps never do, and another file over 50 MB waits for
  the Wi-Fi mesh or a cable. The TAK server refuses uploads over 50 MB.
- The standby copies uploaded files one by one, after accounts and points, so a
  large one no longer holds those back.

### People and pins over LoRa (bench)

- Someone who leaves the Wi-Fi with their own radio stays one marker on the map,
  from about two minutes after their phone goes silent (BB-84).
- An edited pin crosses LoRa, and a pin over the airtime limit waits for its turn
  (BB-85). A setting sends pins to iPhones only, for about twice as many.
- The setup page marks a radio whose name has no account "Not signed up". It is
  still let in (Program Owner, 2026-12-22).
- A node that hears the host on LoRa only says so on its status page (BB-86).
- Radios use one set frequency, 906.875 MHz, the public Meshtastic mesh's, so public
  radios can relay our packets, which stay encrypted (BB-100, B-47). It was
  919.875 MHz. A radio set up before this must be set up again, or scan the new
  channel QR code. Stop the takeover on the standby before updating the nodes: they
  do not hear each other on LoRa until both are updated (guide, section 5).
- A node's own radio no longer relays other people's packets on that mesh.
- The host's setup page asks for the public frequency or the exercise's own,
  902.875 MHz.

### Places on the map (bench)

- The administrator can choose up to 50 starting points, from the places on the node
  or dropped on a map. Every phone gets them, now or when it joins.
- An edited place in the mission "Team points" reaches everyone without a Send.
  Notes on anything else stay private until sent (Program Owner, 2026-12-22; BB-82).
- Someone on iTAK can take a place out of a mission, or leave one, without a server
  error.

### Takeover: sooner, and never behind a host that is not serving (bench)

- Two nodes that both believe they are the host compare takeover numbers before
  either serves, so the one with the newer records wins a joint start (BB-68).
- The host sets its clock from the first TAK phone that connects, when it started
  behind (Program Owner, 2026-12-22). It used to wait for three.
- When the phones correct the host's clock, the other nodes follow within about a
  minute, and a node's own marker no longer stops that correction (BB-95).
- The status page shows each node's temperature, and each node keeps a week of
  temperature and power warnings (`ftx_heat.py`; Program Owner, 2026-12-22).
- A takeover no longer reads every map file again, which took about 30 s for each GB
  (BB-90).
- A takeover starts when the 3 minutes of silence end, not at the next 15 s check (BB-91),
  and the new host finds its radio certificate already made (BB-92).
- A takeover no longer waits for slow steps that need no wait: about 40 s, more on a slow node (BB-94).
- The TAK map shows each node at the phone it hears best, and at its last known
  place when it hears none (Program Owner, 2026-12-21). Not a GPS fix.
- Each node is drawn 5 m east of that phone, so the person's own marker does not
  hide it (BB-80), and an iPhone's position now counts (BB-76).
- The administrator has one page with a QR code for the Wi-Fi and one for sign-up
  (BB-78), and joining signs that browser in to the map (BB-79).
- The join page is on https, after one browser warning a person accepts (Program
  Owner, 2026-12-21). The window a phone opens by itself only says where to go.
- A map from a node no longer goes blank when a person zooms in past its deepest
  stored zoom: the node enlarges its last picture (BB-87). The join page has a
  button for each map, where it showed code (BB-88).
- Whole map files go to people only over a node's Ethernet port, at
  `http://169.254.77.N/`, no longer over Wi-Fi (Program Owner, 2026-12-22). Nodes still
  copy maps from each other.
- The setup page downloads satellite to zoom 16, not 18: its source has nothing
  closer, so the download could never finish (BB-89).
- A phone keeps its address for 45 days, not 4 hours: after a move, its first node
  could give the address to someone else (BB-81).
- A phone that was once given a second address no longer changes address, and loses
  TAK, on every walk after that (BB-83).
- A phone that walks to another node keeps its address, and so its TAK
  connection. It used to lose both, for up to a minute (BB-75).
- A phone that walked away from a node can join it again: the node no longer
  goes on listing it, and refusing it, as if it had never left (BB-74).
- A new node can join by radio: its mesh radio no longer goes off a second after
  the join code is typed (BB-72).
- One map tile in another format no longer ends a map download (BB-69).
- A node that has just taken over asks for 15 s, once its mesh radios have
  joined, whether another host answers, not for the full minute. A host that
  comes back still asks for the minute (BB-65).
- `install.sh --configure` no longer starts OpenTAKServer's tool for steps already
  done, which cost a takeover 17.6 s each on a Pi 4, and no longer restarts the
  message broker or reloads systemd before it restarts the node (BB-65).
- A host whose start-up check failed no longer says "up" on LoRa, so its standby
  takes over instead of waiting (B-37).
- A standby that loses the race to its returning host goes back to being the
  standby, not stuck between the two (BB-66), and a takeover cut short by a
  power loss is tried again (BB-67).
- Each node keeps its system log across restarts, 200 MB at most. Raspberry Pi
  OS keeps it in memory, so a takeover erased its own record (BB-64).
- Shown in unit tests and on two virtual nodes only so far (`SIMULATED`).

### Takeover: a standby that cannot hear does not count silence (code hunt)

- The standby took the host's LoRa silence as a sign the host was dead even
  when its own radio was unplugged or its own gateway had hung or kept
  restarting. With the HaLow link down at the same time, it took over while
  the host still served: two hosts. It now counts silence only while its own
  LoRa gateway has run without a break (read from systemd), and waits until
  the gateway has run for the full 3 minutes. A handover heartbeat is still
  taken at once. Shown in unit tests only (`SIMULATED`).

### Points shared while a phone was away (January stretch goal)

- A phone that was disconnected, or joins late, is now sent the latest version of
  each point others shared with everyone meanwhile. Before, it never got them.
  Points sent to one person or since removed are left out, and the LoRa gateway
  gets none. Run against the real TAK server with simulated phones (`SIMULATED`).
- Corrected the Data Sync result: with iTAK, the server does not pass a mission's
  places on. The bench test for the rest is `TEAM-POINTS-BENCH.md` (O-25).

### Phone file: a listing past the first page (code hunt)

- The setup page took back a person's TAK connection file by reading one page
  of 1000 of OpenTAKServer's data package list, which has no order. On a host
  holding more than that, a new file could be past the first page: it was
  never found, never deleted, and stayed listed for every signed-in user with
  the person's private key in it. The page now asks for that file name only
  and reads every page of the answer.
- The phone file page said the browser map password was "not shown again",
  and it was shown again on every reload while the link lasted. That is kept,
  since the same link hands over the identity file and a phone reloads a page
  it left for the TAK app; the page now says it shows the password until its
  link ends.

### Places on the map, picked at setup (`TBR-DATA-01`, B-45)

- The setup page can download 25 kinds of place (hospitals, clinics, police,
  water plants and others) for the 100 mile square round the area of operations.
  Each is a layer a phone user can show or hide. ATAK takes one package, iTAK
  one package of markers for each kind, each with its own switch. Each kind
  joins every list found good enough, among them federal lists, OpenStreetMap,
  Overture Maps and All the Places, and shows a place on several of them once.
  The page says when a usual list did not answer. A failed kind keeps the older
  copy for the same area and says so. The other nodes copy the places over the
  Wi-Fi mesh or a cable only. The teardown deletes them. All sources were
  downloaded for a synthetic square; the rest is `SIMULATED`. Packages
  made off the node opened in iTAK, and a note on a place was kept after a
  restart; no phone has taken one from a node.
- The places page starts with the steps for each phone and shows each kind's map
  colour. Setup names what each tier is for and counts its download steps.
  Entries that are not police or fire stations, and single doctors, are dropped
  from the unofficial lists; training sites and special units are marked.

### FTX renderer: values that reach a configuration line (code hunt)

- A Wi-Fi name with a line break in it, typed on the setup page, became extra
  lines in the access point's hostapd.conf, so whoever named the network could
  set any access point setting. `ftx_render.py check` and `render` now refuse a
  Wi-Fi name that is not 1 to 32 bytes of printable text, and `render` refuses
  a Wi-Fi password, mesh passphrase or nodes' key with a line break in it.
- The access point and uplink interface names and the Meshtastic channel name
  went into systemd units unchecked: `wl-ap0` bound the access point to a
  device that never appears, and `%` or a leading `-` changed the gateway's
  command line. They are now checked: interfaces lowercase letters and digits,
  the channel name up to 11 letters, digits, `_` or `-`.
- A fixed address (the host's or a node's) inside a node's DHCP range was
  accepted, so a node could hand it to a phone. `check` now refuses it.
- `check` passed some files `render` then refused: a node index with no DHCP
  range in a small prefix, a `browser_map_local_https` that is not true or
  false, and (with `--secrets`) a mesh link with no `MESH_SAE`. `check` now
  refuses each, so the mistake shows before anything is written.
- The domain `local` itself was accepted, though `.local` names were refused
  (mDNS owns both). It is now refused too.

### Node tools: faults from a code hunt

- The test report (`ftx_collect.py`) took out callsigns but left them inside
  uids: the gateway logs an EUD behind another node as
  `FMLR-<node>-<callsign>`. Every uid the gateway logs now reads `[uid]`.
- A callsign with a quote in it (`A "B" C`) came through the report's
  redaction in part, because the match stopped at the escaped quote. A value
  is now matched to its real end.
- The report carried the DHCP server's and the access point's log lines as
  they were, with each phone's MAC address and the name it sent, which is
  often its owner's. Those now read `[mac]` and `[hostname]`; the rest of each
  line, which says why a phone got no address, stays.
- `install.sh` gave PostgreSQL the OpenTAKServer database password on the
  `psql` command line, which any local user can read while it runs. It now
  goes to `psql` on standard input.
- When one `ip link set` failed while `ftx_mesh.py` put the mesh members back
  behind their anchor, the run stopped there, with the members it had already
  taken out left out of the mesh until the next run. It now reports the
  failure, carries on, puts back any member that is ready, and still ends
  with an error so the unit shows it.
- A command that hung in the mesh repair or the status page held it for good:
  their units are oneshots, which systemd gives no time limit by default, and
  their timers start no new run while one is going. Every command in
  `ftx_mesh.py` now has a time limit, as `ftx_status.py`'s already did, and
  both units have `TimeoutStartSec=` as a backstop.

### Gateway: faults from a second code hunt

- A LoRa pin of deeply nested tags, 142 bytes on the air, ended the gateway:
  writing it out again ran past Python's recursion limit, which was not
  handled as a bad message, so systemd restarted it into the same fault. CoT
  nested deeper than 32 elements is now refused, from LoRa and from the TAK
  side, and a recursion error costs only its own message.
- With no TAK server (multicast mode), a LoRa radio that sent first under the
  uid of a phone on this node silenced that phone for good: the phone's own
  position and chat were dropped as echoes of the radio. The phone's own
  position now ends the radio's claim, as a server-mode gateway already did,
  and the radio's later traffic arrives under a uid of its own.
- A phone connecting to the server under the same name as someone behind
  another node closed the gateway's session for that person, so direct
  messages to them stopped reaching the server's routing. Someone who sent
  their own uid over LoRa is now matched by that uid only; only someone the
  gateway gave a made-up uid is still matched by name.
- One forged heartbeat with a counter near 2^53, which any node holding the
  nodes' key can make, refused the real host's heartbeats for good, even
  after a restart, so the standby took over beside a live host. The counter
  floor a heartbeat leaves is now at most 10 minutes ahead of the receiving
  node's clock, and a floor already stored further ahead is brought back on
  start. A lost node can still forge heartbeats while it holds the key; keys
  of each node's own would end that and are not built.
- Positions from made-up uids, sent to the multicast group on a node's
  Wi-Fi or to the server, each got a position on LoRa and an entry in every
  table the gateway keeps, without limit. Positions on the air now share one
  budget of 25 per position interval (half the radio queue, so chat is never
  pushed out), and each table keeps the 1,024 people heard most recently.
  A phone refused a place goes ahead of later ones for half of the next
  places, so with more than 25 phones each still gets a turn.
- Any device on a node's Wi-Fi could send a position naming a loopback
  address as its direct-message endpoint, and the gateway then opened a
  connection to that port on its own host and wrote LoRa direct messages
  into it. A loopback endpoint is now refused, except by a lab twin whose
  access network is loopback (`dm-twin.py`).
- One event from the server longer than 64 KiB, the read limit, dropped the
  gateway's server session (or a session it holds for someone behind
  another node), and the server could send the same event again after the
  reconnect. The long event is now read past, counted and logged, and the
  session carries on.
- While the server was down, the gateway and each session it holds for
  people behind another node tried again every 2 s. The wait now doubles
  after each try that fails, from 2 s up to 30 s, and starts again at 2 s
  once a try connects.
- A room chat without a messageId, which not every TAK client sends, went on
  the air once for each session the gateway holds on the server. It is now
  told apart by its event, time, room and text, and goes out once.

### Setup wizard: map sync and sign-in faults from a code hunt

- An access node copying the host's maps wrote each one under the file name
  the host's map list gave, so the host, or anything answering as it, could
  write any file in the node's staging directory, such as the request the
  root step acts on, or a file outside it. A map is now copied only to its
  own store, its map id with `.mbtiles`; any other entry is copied nowhere and
  the reason is in `sync-refused.txt`.
- Ten wrong passwords in 15 minutes from anyone locked everyone out of the
  setup page, the administrator included. The limit now counts per address,
  so a stranger's guesses lock out only the stranger; a looser ceiling for
  every address together still stops guessing from many addresses.
- A blocklist change could destroy a request made at the same moment, such as
  a map install from the map sync, if the root step took the earlier
  blocklist in between: the page checked what was waiting, then replaced it.
  The check and the replace now happen under a lock every request writer
  takes, and each request is written under a name of its own.
- An access node whose copy from the host was cut off, and which later had
  internet, tried to finish that copy as a download and failed on every run:
  a part copy is not a map store. A file SQLite cannot read is now removed and
  the map downloaded from the start.
- Two taps on Start could start two map pulls building the same files at
  once: both passed the "already running" check while the first was still
  checking for internet. Starting a pull is now one step at a time.
- A map pull started again after a stop projected the space it still needed
  from every tile done, counting the tiles it already had as costing nothing,
  so it guessed far too little and could fill the card. It now projects from
  the tiles it has fetched itself.
- Each time the host's maps changed, an access node copied every map it
  already had into its staging directory again before installing the set,
  which needs as much free space again as all its maps. It now copies only
  the maps it lacks; the ones it has stay where they are, whatever an
  abandoned pull left in staging under the same id.

### A mesh radio's supplicant stops and starts with the radio (PR #296)

Unplugging a mesh radio left its `wpa_supplicant@` running with no radio, as
PR #296 found. It is now bound to the radio's device and stops with it, and
`install.sh` links it to the device so it starts again when the radio is
plugged back in; #296's binding alone never started it again. The restart
after a crash and the check for a supplicant stuck outside the mesh are kept.
`SIMULATED` in a container with systemd and udev; no radio.

### A radio on other firmware is set up with a warning (B-5)

The firmware check no longer refuses a radio that reports a release other than
2.7.26, or none: it sets the radio up and warns that it is off the pinned
baseline, naming what to flash (Program Owner, 2026-12-21). TAK traffic from
2.8.0 radios still does not reach the gateway (B-19).

### Gateway: faults from a code hunt

- A radio name or LoRa message with control characters (NUL, bell, escape)
  made CoT that does not parse, so the server dropped it. The gateway now
  leaves out the characters XML refuses and keeps the rest.
- A chat whose text fits the 231-byte payload but is over GeoChat's 200 bytes
  is refused at the sending gateway, with the usual reply to its sender. The
  far gateway refused it, so it was lost without a word.
- A LoRa direct message to a phone that had renamed itself went out under the
  phone's old name, which the server no longer knows. It now goes out under
  the name the phone uses now, whichever name it was sent to.

### A node refuses a radio on other firmware (B-5)

`ftx_radio` reads the firmware release the radio reports while it connects and
refuses anything but 2.7.26 before writing a setting, saying what to flash. A
radio already named in `node.yml` keeps its old path; a new or replacement one
is refused. Shown on the simulated 2.7.26 radio only; a real RAK4631 and Heltec
wait on owner test O-3.

### A cold-boot test holds the web port closed until bootstrap (B-6)

`test/ftx-2027-iec/bootstrap-cold-boot.sh` boots the rendered nginx drop-in,
the bootstrap unit and the real `ots_bootstrap.py` under systemd in a container
and checks four cases: bootstrap fails, the server fails, both succeed, and a
live restart fails. 16 of 16 checks pass with the drop-in and 9 fail without
it. A Pi boot (O-1) is still to do.

### The Android connection file carries the node's maps (B-7)

`ftx_person` adds the node's map sources to the inner package of the ATAK
connection file and to its manifest, so ATAK can list the maps with the server.
A file laid out otherwise is handed over as made, with a warning; the iPhone
file is unchanged. A map title can no longer break its source file. ATAK
importing it on a phone waits on owner test O-4.

### Setup page and mesh links: faults from a code hunt

- A map store without its zooms, format or attribution is refused before it
  moves. It used to be moved in and then fail, installed but off the map list.
- The area picker's tile route answers only for tiles inside the world down to
  the picker's own zoom; a zoom of 64 overflowed sqlite and failed the request.
- An MGRS column letter from another zone's set is refused instead of placing
  the square far outside its zone.
- A mesh link the kernel holds dormant (lower layer up, not running) is no
  longer read as joined. It joined bat0 and left it again on every run, and
  the status page called it joined.
- A mesh radio missing from the node's links reads bad on the status page, not
  unknown.

### Map tools and install: faults from a code hunt

- A store with NAIP photo tiles is marked copy-only, so a node copies it and
  never rebuilds it from a recipe that cannot make photo tiles.
- A tile body cut short is one failed tile, not a stopped build. A refused tile
  (4xx other than 408 and 429) is asked for once, and the last attempt does not
  wait.
- A second build into the same store keeps the bounds and zooms of the first,
  and a resumed build refuses tiles in another format.
- A store whose path has URI characters (`?`, `#`, `%`) is still checked.
- Each photo square takes its newest photos first, and zoom 19 skips a square
  whose zoom 18 was never made.
- `install.sh` reads the node's mesh links before its loop, so an unreadable
  node file stops it instead of removing every link's files.
- The web certificate on 443 lasted 90 days and nothing renewed it. Every
  install now renews it (`ftx-browser-tls.sh renew`) when it is missing, wrong
  or ends within 30 days; the guide says to run `--configure` in the month
  before the exercise.

### The bench gateway keeps the iOS app's GeoChat messageId

Meshtastic's iOS app carries a GeoChat's `messageId` after the sender's uid in
`Contact.device_callsign`, as `<uid>|<messageId>`. The gateway took the whole
string as the uid, so it refused it, and each relay minted a new `messageId`.
It now splits the two, keeps the `messageId`, and drops repeated chats by
sender and `messageId`, so two senders who happen to reuse an id are both
relayed. `SIMULATED`: unit tests only. The Android app is unchecked.

### Option A's detection thresholds are set, and the iTAK relay is accepted

The Owner set option A's partition entry at 20 s with no relayed probe and exit
at 3 consecutive relayed probes, as the detection sweep proposed. The hold time
stays `TBD`. The Owner also accepted the relay for partitioned iTAK users behind
its two gates. Option A's "no local TAK server" is amended only if both gates
pass, and whether the relay is an S1 or S2 service is ruled before anything
leaves the bench.

### A decision packet for a relay serving partitioned iTAK users

The packet the Owner commissioned on 2026-10-24 is ready for decision. It weighs
three options (no partition service for iTAK, a stateless relay on each MULE
live only while partitioned, or a local non-authoritative TAK server) and
recommends the relay behind two gates: confirm the iTAK build has no peer
setting, then show iTAK moving to the relay and back with no manual step. The
relay would amend option A's "no local TAK server", holds the service's
certificate on every MULE, and still does not hold and resend what crosses a
partition. Whether a stateless relay is an S1 or S2 service is the Owner's call.

### Partition instruments in the bench, and a detection sweep

The `TBR-HA-01` option A instruments are now in `test/bench`: the silent cut
(`tak-partition-cut.sh`) and its no-root stand-in (`tak-blackhole-relay.py`),
a simulated EUD on both planes, a node detection probe, a server session
sampler, a WinTAK exporter, and two analyzers. The trial analyzer is the one
that scored the 2026-10-24 prototype, cleaned for lint, and gives the same
report. A new record runs a detection sweep, cuts of 5 s to 120 s replayed
against candidate thresholds, and proposes entry at 20 s and exit at 3 relayed
probes for the Owner to accept. The hold time stays `TBD`.

### Option A is scoped to clients with a peer path

The Owner disposed of the `TBR-HA-01` prototype on 2026-10-24. Option A's
degraded-mode service covers EUDs with a peer path (WinTAK; ATAK expected). iTAK
has none, so an iTAK user has normal service only, and a separate decision
packet is commissioned for a per-MULE relay serving partitioned iTAK users,
which would reverse option A's "no local TAK server" if accepted. The packet's
section 9, its trade README and D-1 in the roadmap say so.

### Option A's smallest prototype: peer mode under a server cut

A new `TBR-HA-01` record runs the decision packet's section 6 gate on real
clients. TAK Server 5.8 was made unreachable by a silent nftables drop that
lifted itself, twice, while a simulated EUD, a control client on the server
side and the operator traded chats on named paths. WinTAK kept peer chat (13 of
13) and SA through both cuts and resumed its stream within 2 s of each lift.
iTAK resumed in 38 to 49 s but sent no multicast at all, counted at the access
point, so the gate is met for WinTAK and not for iTAK, and the packet returns to
the Owner. Nothing sent through the server during a cut arrived later, and the
server held dead sessions, three at once for one WinTAK.

### The LoRa gateway reads upstream's compressed TAKPackets

`test/bench/fml-lora-gw.py` now reads `TAKPacket` strings in both of upstream's
forms. OpenTAKServer compresses all of them with Unishox2, and the TAK
Meshtastic Gateway its chats. The gateway honours `is_compressed` per field and
holds each string to upstream's own limits. Decoding goes through
`test/bench/unishox2_decode.py`, a bounded pure-Python port of the reference
decoder; it matched the reference library on 440 vectors and on 20,000 fuzz
inputs.

Bare Meshtastic text takes a TAK identity only from a node that just sent one
unambiguous `TAKPacket`, which is how OpenTAKServer's room chat arrives. A uid
the gateway itself transmitted is refused if it comes back, and the payload
limit is checked on the encoded bytes of every kind. On real radios with
OpenTAKServer unmodified, its positions and room chats reached a TAK server
under the sender's own identity, 2 of 2 each. The gateway still sends plain
strings
(`docs/evidence/TBR-NET-02/2026-10-23-gateway-reads-upstream-takpackets.md`).

### OpenTAKServer's Meshtastic path tried on a real radio

A time-boxed trial of `FML-ADR-048` option 1 relayed OpenTAKServer 1.7.13 to a
radio's MQTT client proxy on the private bench channel. OTS-to-LoRa delivered
every packet, but room chat leaves as bare text without its sender, and each
chat costs three transmissions. LoRa-to-OTS turned positions into SAs under the
sender's own uid and turned no chat into CoT, because of an upstream
`KeyError`. OTS compresses `TAKPacket` strings and the bench gateway does not,
so the two cannot read each other. Two stack defects were found on the way:
socket.io's queue URL carries no broker credentials, and plain-TCP client
delivery is broken. Like option 2, it is not usable as published, and fixable
(`docs/evidence/TBR-NET-02/2026-10-23-opentakserver-meshtastic-option-1-trial.md`).

### The TAK image builds again after two feed packages were withdrawn

OpenTAKServer 1.7.13 pins `adsbxcot` and `aiscot`, which were withdrawn from PyPI,
so the image stopped building and the TAK cold-start check failed on every
branch. `services/tak/absent_feed_packages.py` installs a refusing placeholder
for each before the server. Only the paused ADS-B and AIS feed jobs, outside this
topology, used them.

### D-1 inserted into the roadmap, and a decision packet for partitioned service

`docs/ROADMAP-DEV.md` records D-1, "seamless TAK across three bench MULEs", as an
increment inserted under the M0-M7 ladder: it does not reorder the ladder, and it
counts toward neither M2 nor M4. A `TBR-HA-01` decision packet, accepted by the Owner, sets
what a MULE does for its EUDs with no safe TAK authority, following CONOPS 29 as
written: peer ATAK plus a LoRa bridge, no local TAK server
(`docs/evidence/TBR-HA-01/2026-10-18-degraded-mode-when-no-safe-authority-decision-packet.md`).
A time-boxed trial of FML-ADR-048 option 2, the TAK Meshtastic Gateway, found it
not usable as published on the bench but fixable upstream: it transmits only on
the primary channel, renames and so reboots the radio, and does not reconnect
(`docs/evidence/TBR-NET-02/2026-10-18-tak-meshtastic-gateway-option-2-trial.md`).

### The LoRa gateway keeps each user's own identity across bearers

`test/bench/fml-lora-gw.py` now carries the sender's uid in
`Contact.device_callsign`, the field OpenTAKServer's own encoder fills, and the
far gateway reuses it instead of minting one. iTAK addresses a reply to the uid
it already holds for a callsign, so a minted uid made replies to a contact it
had met over IP undeliverable. With the real uid, iTAK -> WinTAK crossed LoRa
and each user became one conversation across IP and LoRa
(`docs/evidence/TBR-NET-02/2026-10-18-itak-reply-rule-and-two-way-dm-across-lora.md`).
A carried uid that already belongs to a local client is refused.

### A LoRa gateway that is a TAK client, and a live server isolated from the bench

`test/bench/fml-lora-gw.py` is a bench IP<->LoRa gateway that joins a TAK server
as an ordinary TLS client, so it follows whichever server is authoritative. On
real radios it carried direct delivery 20/20 each way, IP<->LoRa through a
server and across authority swaps, and a direct message from an EUD behind one
node to a live iTAK client behind the other
(`docs/evidence/TBR-NET-02/2026-10-18-lora-gateway-as-a-tak-client.md`). iTAK's
replies never reached the server; that is open. A single `tak.field` front put
on the bench mule's live server was retired the same day, because it deviated
from SAD section 11.2 and exposed that server's pilot users to bench swaps
(`docs/evidence/TBR-HA-01/2026-10-18-single-tak-field-front-on-a-live-server-retired.md`).
`mule/recipients.py` no longer calls the 2026-10-03 live-client capture owed.

The same evening the open reply was resolved on TAK Server: iTAK replies only to
a contact whose SA carries `takv` and a `contact endpoint`, and with that a
two-way DM crossed LoRa between two MULEs
(`docs/evidence/TBR-NET-02/2026-10-18-itak-reply-rule-and-two-way-dm-across-lora.md`).
`test/bench/mesh-vxlan-node.sh` adds the bench mule as a third mesh node over an
emulated VXLAN bearer, and real iTAK and WinTAK clients exchanged messages
across a 2.4 GHz access point, that tunnel and 802.11s
(`docs/evidence/TBR-RF-01/2026-10-18-third-node-over-vxlan-and-multi-bearer-tak-chat.md`).

### Exercised two-node TAK hosting, and measured the official TAK Server on a Pi 4

CONOPS 25 to 30 and SAD sections 11, 12 and 14 describe one stable name,
`tak.field`, forwarded by each MULE's ingress to whichever host is currently
authoritative, with hosts sharing a trust anchor and promotion only when
authority is safe. Nothing had exercised that across two hosts.
`docs/evidence/TBR-HA-01/2026-10-17-tak-field-ingress-and-administrative-promotion.md`
does, with the official TAK Server on both bench Pis sharing one CA, HAProxy as
each node's ingress over the 802.11s mesh, and a registry stub. One client
certificate was accepted by both servers and a foreign CA refused; only the
authoritative backend received traffic; and administrative promotion restored
service with no client change in 2.2 to 4.8 s after a partition (eleven trials)
and 10 to 11 s after a process stop. A just-restarted backend passed a port
check thirteen seconds before it relayed anything, which is `FML-ADR-049`'s
"alive is not ready" measured. And a demoted server is never told: clients that
reached it by address stayed on it as a second island, seeing none of the
tak.field clients, which is CONOPS 29's competing authority reached around the
ingress, so a demoted server needs fencing, not only unrouting. No state moves,
so every figure is the cold
recovery class; CONOPS 28's authority indication is absent; automatic
promotion was not attempted. `TBR-HA-01` stays `OPEN`.

`docs/evidence/TBR-COMP-01/2026-10-17-official-tak-server-on-a-pi-4.md`
records that server's footprint, start-up and a two-hour soak on a Pi 4, and
WinTAK 5.8 exchanging positions and GeoChat with a second client through it.
`FML-ADR-032` still prefers OpenTAKServer; this measures its fallback.

New bench procedures: `tak-server-bench-install.sh`, `tak-field-ingress.sh` and
`tak-failover-campaign.sh`, with helpers `tak-probe.py` and `tak-sim.py`. The
TAK Server package comes from tak.gov and is never committed.

### Measured CONOPS 39 failover between two batman-adv bearers

Two nodes have one path, so failover and best-path selection had no evidence.
`test/bench/bearer-failover-real.sh` gives the two-node 802.11s mesh a second
batman-adv bearer, a VLAN subinterface of `eth0`, and
`docs/evidence/TBR-RF-01/2026-10-17-two-bearer-failover-80211s-and-wired-vlan.md`
records seven cases. A silently failed bearer cost 4.1 to 6.0 seconds of round
trip at the default `orig_interval` and 1.2 seconds at 250 ms; losing the
unused bearer cost nothing; the better path was re-adopted in 30 to 60 seconds
at the default and 9 to 13 at 250 ms, with "better" meaning loss under
`BATMAN_IV`; and at 250 ms the selection flapped between equal bearers. The
second bearer is wired, the failure emulated, the samples small, and the ping
probe stalled partway, so every outage is cross-checked against the route
polls. `orig_interval` stays `TBD`.

### Added the TBR-ID-01 authentication-event count and an offline login demonstration

`TBR-ID-01` asks whether the browser services need a common identity provider,
and ITEP-C01 item 5 asks for authentication events to be counted with and
without one.
`docs/evidence/TBR-ID-01/2026-10-17-authentication-events-with-and-without-a-common-idp.md`
counts them for the two-entry catalog the program fields, where it finds no
provider is required, and for the nine CONOPS section 49 classes, comparing
per-application login, a common provider, and ingress client-certificate
authentication built from decisions already taken (`FML-ADR-031`, `038`, `047`
and `087`). It states the provisioning burden per user per mission and the
behaviour when time is not credible, and recommends without selecting. It also
records that three documents cite this trade for enrollment and API-path
questions its closure gate does not cover.

`test/bench/browser-login-offline.py` demonstrates the ingress option against
fakes inside a namespace holding only loopback, and refuses to run unless that
is so. Every run was 20 of 20 as expected, 12 on an x86-64 desktop and 10 on
`pi-mule-1`, and three deliberate defects were each caught by the one case
meant to catch them. Running on the Pi found that Python 3.13 verifies strictly
by default, which the fake PKI first failed. The results are
`docs/evidence/TBR-ID-01/2026-10-17-offline-client-certificate-login-fakes.md`,
`SIMULATED`. No phone, browser or HAProxy was involved, and the trade stays
`OPEN`.

### Added the EMCON avoidable-transmission class list

`FML-REQ-049` binds the system not to originate a transmission the active
posture has classed as avoidable, and nothing said which transmissions those
are. SAD section 23 names seven suppression layers without saying what each
suppresses.
`docs/evidence/TBR-EMCON-01/2026-10-16-avoidable-transmission-class-list.md`
is the list: twenty-two classes partitioned by emitter, trigger, bearer and
controlling party, each mapped to one or more layers, including `CCR-06`'s EUD
presence self-publish as the Closure evidence requires. It is written analysis
against the controlling documents. No radio was involved, and it is not a
measurement of radio silence, which CONOPS 50.12 and `FML-ADR-046` both
forbid claiming.

Every class maps to an existing layer, so the artifact proposes no new
suppression layer and no ADR. The gaps it records are in mechanism instead:
no decision selects how a posture is enforced, `FML-ADR-068` and
`FML-ADR-072` require specific emitters to be gated on the `FML-ADR-046` EMCON
state while leaving the wiring open, and SAD section 7.2 specifies that the
Meshtastic radio continues its native mesh behaviour independently of the
host, so no identified means reaches that emitter.

`TBR-EMCON-01` stays `OPEN`. The gate is the named owner's acceptance, and
nothing has been run.

### Added a bench card for the AWUS036ACM adapters

The Program Owner bought two ALFA AWUS036ACM adapters, the first radios in the
lab whose driver source offers `mesh point`.
`docs/evidence/TBR-RF-01/2026-10-10-awus036acm-one-hop-mesh-card.md` is the
procedure for them on the two Pi 4Bs: identify by driver, the adapter survey's
three questions, an open one-hop diagnostic, a keyed SAE mesh with a
wrong-credential control, then batman-adv configured from the template, with
the measurement configuration recorded first. Nothing has been run. The
roadmap's item 1.7, the hardware bring-up runbook, the `TBR-RF-01` trade and
the `HW-01` packet's Owner disposition say so.

Reviewing the card found an identifier the evidence pipeline missed: Debian
names a USB Wi-Fi adapter `wlx` plus its MAC, with no colons for the MAC
pattern to find. `tools/scrub-telemetry.py` now redacts such a name, including
where it is a dictionary key, and `tools/validate-identifiers.py` refuses one in
committed evidence.

### Added the Raspberry Pi 4B image profile

`FML-ADR-088`'s `pi4b-arm64` mkosi profile: an arm64 target closure of its own,
no UEFI loader, and a FAT firmware partition written by `raspi-firmware` with
the root label, consoles and CMA fixed rather than probed from the build host.
`tools/build-image.sh` and `tools/verify-image-reproducibility.sh` take
`--profile pi4b-arm64`, and `image.yml` cross-builds the profile three times
under qemu-user and compares the images. Nothing boots it: `FML-ADR-088` does
not accept a QEMU boot for the Pi, and bench card BC-1 on a board is its
acceptance run.

The first arm64 build found an `FML-ADR-081` defect: the tools-tree lock lacked
`systemd-boot` and `systemd-boot-tools`, which mkosi installs in every Debian
tools tree. The x86-64 build could not notice, because both are also x86-64
target packages. The lock now carries them (456 packages). Its first isolated
build found a second: mkosi 25.3 keeps one APT lists directory for the amd64
tools tree and the arm64 image, and the image's sync erased the tools tree's
lists; the profile's sandbox now turns off APT's list cleanup.

### Ran the image's reproducibility sequence in CI

`image.yml` now runs `tools/verify-image-reproducibility.sh` unchanged: two
clean networked builds, one network-isolated build, identical raw images, and
a QEMU boot with no guest network. The script gained two optional settings,
`FML_IMAGE_BOOT_TIMEOUT` (default 180 s) and `FML_IMAGE_EVIDENCE_ROOT`
(default `out/`), so an emulated boot and a larger scratch disk need no edit.

It passed on 2026-10-09: three identical raw images (`ae7608b6...`) and a boot
to `multi-user.target`, `SIMULATED` on one runner. The committed record,
`docs/evidence/findings/GAP-09H/2026-10-09-bc0-x86-image-result.md`, closes
GAP-09H gap G1's x86 half by the Program Owner's 2026-10-05 decision; bench
card BC-0 need not be run for it.

### Built and booted the image in CI

`.github/workflows/image.yml` builds the x86-64 development image and boots it
under QEMU with no guest network whenever its inputs change. One build and one
boot, `SIMULATED`; the `FML-ADR-081` three-build sequence is the next step.

### Fixed the image build's runtime install on Debian

`os/image/mkosi.postinst` installed the MULE runtime with
`pip --prefix /usr`, which Debian's Python sends to `/usr/local`, so the
postinst's own checks failed every image build since the runtime install
landed. It now sets `DEB_PYTHON_INSTALL_LAYOUT=deb`. The first build after the
fix, in a cloud session, boots to `multi-user.target` under QEMU (`SIMULATED`,
one build, not the reproducibility sequence).

### Ran the mutation check in parallel

`tools/mutation-check.py` now runs mutations concurrently, one per CPU by
default (`--jobs` overrides), each in its own copy of the tree with its own
pytest temporary directory. Every mutation still runs and the report keeps its
order; `tools/lint.sh` gained no skip. The mutation stage was the bulk of the
CI full gate's roughly 33 minutes.

### Enabled Martin as the v0.0.1 service

The Program Owner selected Martin serving one read-only per-mission MBTiles
file. The catalog now enables a rootless Quadlet pinned to the official Martin
1.16.1 multi-architecture image digest. The unit fails closed when the mission
store is unreadable and publishes only on host loopback, leaving AP ingress and
phone acceptance to GAP-09E/H/I. No restart policy, target-hardware resource
budget, or hardware verification is claimed.

### Started the TAK capability from its units

PostgreSQL, RabbitMQ, the API, and the listener notify systemd when
their probes pass, so `After=` waits for ready rather than for process
start. Workers wait for the API but do not runtime-require it. Their
one-time startup checks fail closed when API startup/migrations fail; the
target only wants the API, so a later API stop leaves the target, listener,
and parser active. The database and broker start as uid 0 inside the
container so the image entrypoint can drop privileges. Cold-start CI runs
that as an unprivileged account with a subordinate UID range. The unresolved
mesh-gate name is held closed until the members are observed waiting. One
synthetic CoT is persisted, including after the target stops and starts. No
`Restart=` was set. No different-node restore was run. The contract stays
disabled.

### An enabled bundle is still one capability

Turning `opentakserver` on no longer requires the catalog to pretend the
root is `opentakserver.container`. The loadable member containers belong
to that capability. `tools/validate-catalog.py` and `tools/gen-config.py`
both accept the `.target` plus its members, and both reject the same
shape when a member file is missing. The committed contract stays
disabled. No container was started.

### Checked the TAK topology, including the bundle root

`opentakserver` names `opentakserver.target` as its deployment root while
the contract stays disabled. Members require the unresolved mesh gate.
The target waits for the members instead of pretending an `After=` on
itself holds them. `test/topology/` checks that graph, asks Quadlet to
generate the units, and can persist one synthetic CoT. The generator
check reads the service names it emits. The software path is rooted at
the repository and runs podman as root on the runner. The broker
container starts as root and writes a cookie the image user can read.
The layered cookie was not the file Erlang failed to open. Media stays
off. No restart and no different-node restore were run.

### Corrected the TAK unit topology

`opentakserver` is one catalog capability. Its bundle owns the internal
units: the API, the CoT listener, the parser, PostgreSQL, RabbitMQ, an
internal network, and a target. Those are not mission services. The units
do not publish the API or plain CoT port on the host, and the workers do
not require the API process. No container was started.

### Started the TAK service unit texts

Roadmap 4.1 now has a Containerfile for OpenTAKServer 1.7.13 and disabled
Quadlet texts for the API, the CoT listener, the parser, PostgreSQL, and
RabbitMQ. The three OpenTAKServer processes share `/var/lib/fml/ots`. No
unit is loadable. No container was started. `TBR-OBS-01` was not changed.

### Read the observation consumers the comparison left unread

`TBR-OBS-01` now has a reading of the OpenTAKServer 1.7.13 streaming
writer, web map query, and Meshtastic-to-CoT builder, and of Meshtastic
firmware `v2.8.0.47db0e3` for a neighbor send, a position timestamp copy,
and a full receive queue. A TAK client was not read. The reading does not
select a representation and does not close the trade. No schema, no code,
nothing in `mule/`. Nothing was run.

### Named the software composition a software digital twin

`test/flatsat/` is now `test/digital_twin/`, and `FlatSatNode` is
`DigitalTwinNode`. A software digital twin is fakes, fixtures, and software
stand-ins. The status belongs to the claim: a claim that rests on fakes is
`SIMULATED`, whichever article was used. Dated records keep the names, paths,
and commands they were written with. The synthetic mission identifiers are
unchanged. No evidence status was raised.

### Compared mission-observation representations

`TBR-OBS-01` has a written comparison of a CoT event, the OpenTAKServer
`cot` row, a Meshtastic `Position`, and a Meshtastic `Neighbor` against the
eight CONOPS v1.2 section 28A sentences. None of those reviewed
representations satisfies the complete contract on its documented native
semantics alone. Accepting that finding would not close the trade. No
schema, no code, nothing in `mule/`, and `v0.0.1` is unchanged. Nothing
was run. No ADR records the finding.

### Issued CONOPS v1.2

`CCR-05` is accepted. `CCR-03` stays approved, and its voice text is in the
same issue. v1.1 is retained. The overlay sentences are unchanged. An optional
capability that is refused does not by itself end local participation. No new
behavior is implemented, and none of the new criteria have been run. SAD v0.32
does not yet transcribe the new clauses. Open mechanism questions are
`TBR-OBS-01`, `TBR-SENSE-01`, and `TBR-EMCON-01`. Nothing in them is selected.

### Issued SAD v0.32 and corrected the public overlay sentences

`FML-MULE-SAD-v0.31.md` is again the copy from before the in-place section 43
edit. `FML-MULE-SAD-v0.32.md` carries that correction and no other architecture
change. The ADR reading aid now counts the table it actually prints.
`FML-ADR-052` and later are not in that table. The published site strings that
said an EUD never joins the overlay, and that WAN stops at the node, were
edited in the HTML and the bundle. There is no site generator in this
repository. That edit is not a regeneration.

### Reconciled after the overlay acceptance

Section 43 clauses `C43-02` and `C43-06` in the SAD now carry the full
controlling sentences. Current citations of `FML-ADR-039` name `FML-ADR-082`
where they state present policy. `CCR-03` is recorded as `APPROVED`, with its
CONOPS text still unissued. `CCR-05` stays `OPEN`. It no longer claims
exclusions the CONOPS does not contain, and each proposed `[SHALL]` names a
stage. The public site bundle is unchanged. `site/README.md` records the two
captions that still describe v1.01.

### Drafted, not accepted

`CCR-05` proposes CONOPS v1.2 language for mission observations and optional
sensing. It is `OPEN` and changes nothing that is already controlling.

### Accepted remote-EUD overlay posture

`CCR-04` is accepted. CONOPS v1.1 replaces v1.01 as the controlling copy.
`FML-ADR-082` is `SELECTED` and supersedes `FML-ADR-039`. The grant does not
place an EUD on the local RF mesh. An admitted EUD carries one tag that names
the mission and the assigned team and does not name a role. Several broad
tags are not how that grant is composed. MULE tags do not name a mission or
a team. The assigned MULE may still reach an
approved mission service for that EUD over that mesh. Stage 6 is still not an
executable definition. The files in `docs/evidence/stage-06-wan-overlay/`
record the cases and state that none has been run. Nothing here is
`SIMULATED` or `HARDWARE-VERIFIED`. v0.0.1 is unchanged. The parallel
enhancement list is `docs/change-requests/2026-09-23-system-enhancement-direction.txt`.
It is not a baseline and it is not implemented.

### TBR-TAK-01 evidence complete, and a clobbered analysis recovered

The empirical half of the mission-critical state boundary is done. All four
workflow tests now run against the live OpenTAKServer and PostgreSQL: the last,
a DataSync content round-trip, uploads through `/Marti/sync/upload` into
`mission_content` (byte-identical on retrieval, and provably not the
`data_packages` file-share), and attaches to a mission. The map/tile/cache item,
once deferred as "blocked on an ATAK client", is resolved by classification --
OpenTAKServer holds no tile state, so it is the EUD's own reconstructable cache
and the separate S1 map service, not TAK-server state. And the partition/rejoin
exercise found reconciliation **structurally impossible** on the current stack:
OpenTAKServer writes `isFederatedChange=False` at every site and starts no
federation listener, PostgreSQL has zero replication, and the change log's only
cross-host ordering signal is a wall clock the program allows to be
`TIME_DEGRADED` -- which is the empirical basis for the analysis rejecting
last-writer-wins. An independent assessor fixed that exercise's scope before it
ran. With this, every empirical and classification item is performed; only the
named owner's acceptance and the resulting ADR remain.

While verifying the above, the analysis-half artifact was found to have been
silently overwritten with a copy of the directory README five commits earlier,
losing the durable set's partition/rejoin analysis and its conflict-resolution
rule -- closure-gate content. It was recovered from git and brought current.

### The local map service: S1-local, and served across the mesh

The on-node map/tile service gained a serving model and evidence. It is an S1
local service (CONOPS 9.2), distinct from the S2 TAK server, which serves no
tiles: the primary model is that each capable node carries its own repository
and serves its own EUDs, surviving isolation. A storage-constrained node can
source tiles from a peer over the batman-adv mesh, but that is a fallback that
degrades map availability to mesh-path availability, gated behind the
holder-discovery question `TBR-MAP-01` still owns. The transport half has a
`SIMULATED` bench (a storage-less node fetches a byte-identical tile across the
mesh) and a real-iTAK demonstration on the live bench: 395 tiles rendered on a
real EUD, served by a peer over the mesh through a storage-less node, with a kill
test confirming the source. `services/map/serving-across-the-mesh.md` sets out
the model and the open discovery/failover question.

### The mesh carries traffic

`.github/workflows/mesh-probe.yml` forms a three-node batman-adv mesh in
network namespaces and routes ICMP one hop and two hops across it, on an
ordinary runner with no radios. `node1` and `node3` share no link, so the
two-hop case can only succeed through `node2`, and the run asserts that
`node1`'s originator entry for `node3` names `node2` as next hop.

It also passes with every ARP cache flushed. That distinction matters: the
earlier passing runs pinned static neighbour entries, and a field node has
none, so a suite testing only the pinned case would have stepped over the
defect that would actually strand a team.

Three findings came out of it, and two are in `FML-ADR-053` and
`os/config/batman-adv.conf.template`. The third is process: thirteen runs went
into this, and runs 3 through 10 were spent reading `batctl` tables, which
report what batman-adv believes about itself. They were correct every time and
located nothing. One packet capture found in a single run what nine runs of
table-reading could not, so the failure diagnostics now capture at four points
between two nodes before printing any table.

This is `SIMULATED`. veth is a perfect wire: no propagation, no loss, no
contention, no rate adaptation. Every quantity `TBR-RF-01`, `TBR-RF-02` and
`TBR-RF-03` exist to measure is absent, and 802.11s is untested because the
hosted runner kernel has no wireless stack at all.

### The node knows which operating modes it is in

CONOPS section 50 names thirteen operating modes, never says whether more than
one may hold at once, and gives no entry or exit criteria. `CCR-01` raises both
gaps and establishes `CCR-##` for CONOPS change requests.

The modes are concurrent, and the CONOPS demonstrates it rather than stating
it: section 51 lets exercise control "force degradation states", which a mode
exclusive of degradation could not do. `mule/modes.py` implements the part of
`CCR-01` that adds no binding clause, placing the node on **nine concurrent
axes**. Hysteresis belongs to the part that is not approved, and is not built.

Only two axes are derived. The capability ladder needs no new readings: CONOPS
section 5.5's rungs map onto the bearer set, so bearer association places the
node, and section 50.9's ISOLATED is an access point still serving with no
inter-node bearer linked. Association gives the ceiling; link quality may lower
it once `TBR-RF-01` and `TBR-RF-02` supply thresholds.

Three axes report `None`. A node not hosting cannot see whether a peer is
(`TBR-TAK-01`), nothing reports WAN reachability, and the energy axis needs both
a measured model and an economy threshold (`TBR-PWR-01`). Every axis names its
nominal value explicitly so that "undetermined" and "unremarkable" cannot
collapse into each other, which is the defect this repository has now shipped
four times.

`mule/status.py` reads EMCON and the ladder from the axes rather than deciding
either again, and `LOW-BANDWIDTH` becomes reachable: SAD section 22 named the
operator state and nothing could produce it.

### The boundary between `mule/` and the blocked services

`FML-ADR-052`. `FML-ADR-051` said `mule/` shall not acquire the four blocked
components in `services/`, which was a rule about directories. `mule/status.py`
had already implemented what `services/status-aggregator/` describes, and
nobody noticed.

The aggregator's stated hazard is **inventing a state taxonomy**, not reasoning
about state, so a pure decision function is permitted on four conditions. Check
18 enforces the fourth, and found a pairing nobody had recorded: `mission-trust`
against `FML-ADR-042`, which `mule/timekeeping.py` decides.

### Readings must come from a known interface, and say what unit they are in

Two more checks, both generalising the readings register.

**Kernel interface or command.** `docs/readings.md` named `chronyc`, `hwclock`,
`timedatectl` and `vcgencmd` without recording that these are a different kind
of thing from a `sysfs` path. A `sysfs` read costs nothing: it is kernel ABI,
stable across distributions and present on every node. A command is a package in
the image, a fork per reading, and output that is **not** ABI-stable.

`os/image/manifest/packages.list` is empty. So four readings depended on
binaries nothing guaranteed would exist, and a node in the field would have
found out first.

Every reading now declares a kind - `kernel`, `command` or `none` - and a
`command` row names the package that provides it. Check 17 enforces both and
**reports** how many of those packages are pinned: one reading needs a command,
zero pinned, because nothing is pinned at all pending `TBR-LINUX-01`. Reported
rather than failed, since that gap cannot be closed yet.

Writing it moved two rows off commands entirely. `rtc_time` reads
`/sys/class/rtc/rtc0/time` rather than shelling out to `hwclock`, which drops a
`util-linux` dependency for nothing. `vcgencmd` is recorded as what it is:
Raspberry Pi VideoCore userland, not a Debian package, so a reading needing it
constrains `TBR-HW-01`.

**Units belong in the name.** `state_of_charge` returned a fraction while Linux
reports `/sys/class/power_supply/<supply>/capacity` as a **percent**. The unit
lived in a docstring, where a reader writing the conversion would not see it. It
is now `state_of_charge_fraction`, and check 16 requires every numeric reading
to end in a unit suffix.

That trap is not hypothetical here: the thermal framework reports millidegrees
and the power supply class reports tenths of a degree, a hundred-fold
difference between two adjacent subsystems both called "temp".

#### Added

- Checks 16 and 17 in `tools/validate-docs.sh`; `tools/list-readings.py` now
  emits a unit verdict per reading. All three failure modes were watched firing.
- Two rows in the `AGENTS.md` trigger table: prefer a kernel interface to a
  command and name the package when only a command exists; put the unit in the
  name of any reading that returns a number.

### Two recurring defects get machine checks

Both shapes below had happened more than once, and both were caught by a person
noticing rather than by anything in the repository. `AGENTS.md` says that when a
`[review]` rule is found broken it becomes `[CI]` in the same change. These are
overdue.

**Shape one: a type that cannot say "I cannot tell".** Four instances.
`FakeClock` returned a credibility verdict; `FakePower` returned `None` as a
stub rather than a refusal; `FakeThermal` defaulted to `within_envelope=True`,
so a node with no measured envelope asserted it was inside one. Fixing that
last one, the replacement interface returned `throttling_reported() -> bool`,
forcing a board with no throttle signal to answer `False` - **the same claim,
one field over, in the module written to remove it.**

**Shape two: unreachable defensive code.** Two instances. The EIRP check that
compared a value against the field it had been copied from, and the `except
OSError` around `Path.glob`, which does not raise for a missing directory. Both
read as safety nets.

#### Added

- `docs/readings.md`: every value the node reads from its own hardware, where
  it really comes from on a Debian node (`FML-ADR-022`), its units, and whether
  a reader exists. **Check 15** in `tools/validate-docs.sh` requires a row for
  every reading method in `mule/`, so a decision cannot be written without
  someone having asked what the platform can actually provide. That is the
  question that found the defect above, asked in advance.
- `tools/coverage-check.sh` and `tools/list-readings.py`, both wired into
  `tools/lint.sh` and CI.

`mule/` is now held at **100% statement coverage**. Not a number somebody
liked: both unreachable lines were single statements in otherwise well-covered
files, so any threshold below would have hidden both. An uncovered line in
decision code is a decision nobody tested or code nobody can reach. A line that
genuinely cannot be exercised takes an explicit `# pragma: no cover` with a
reason, which is a visible decision rather than a silent gap. `tools/` and
`test/` are deliberately excluded.

Both gates were watched failing before being committed. The first attempt at
proving the coverage gate used `if False:`, which Python's compiler elides
entirely, so coverage never saw it - the probe was wrong, not the gate.

#### Findings recorded in `docs/readings.md`

- **The power supply class reports temperature in tenths of a degree**, where
  the thermal framework uses millidegrees. Reading one as the other is a
  hundred-fold error that looks entirely plausible.
- **`rtc_backup_cell_ok` has no standard Linux interface.** The RTC class ABI
  defines no battery-low node; some drivers expose one, most do not. That
  reading underpins `FakeClock.dead_backup_cell()`, the scenario `FML-ADR-042`
  was written for. On a board that cannot report it the node still fails
  closed, but by noticing the time is implausible rather than by being told the
  cell is flat - a weaker and slower signal, and a cell that has just failed on
  a node that has not yet drifted looks fine. Whether the selected RTC exposes
  that flag is a **selection criterion** for `TBR-TIME-01` and `TBR-HW-01`, not
  an implementation detail.

### mule/sysfs.py: how a temperature actually reaches the node

`mule/thermal.py` decided what readings mean. Nothing produced them. Asking how
thermal would read on the selected hardware exposed two things.

**A defect, one field over from the one just fixed.** `throttling_reported()`
returned `bool`, so a board with no throttle signal had to answer `False` -
which is a claim that the node is *not* throttling, not the absence of a claim.
The same shape as `within_envelope=True` by default. It is now `bool | None`,
and `FakeThermal` defaults to `None`, because a scenario that did not script
throttling has not said the node is running unthrottled.

**A dead branch.** `temperatures_c` guarded `Path.glob` with `except OSError`.
`Path.glob` returns empty for a missing or non-directory root rather than
raising, so the branch was unreachable code that read like a safety net. Same
shape as the EIRP check. Removed, and a comment says why there is nothing to
guard.

#### What is decided, and what is not

- **Decided:** `/sys/class/thermal/thermal_zone<N>/temp` in millidegrees
  Celsius, `type` naming the zone. Kernel ABI, identical on every Debian-family
  node (`FML-ADR-022`), the same on a Pi and an x86 box. No trade gates it.
- **Per board:** which zone is the processor. Zone type strings are
  driver-supplied and unstandardised - `cpu-thermal`, `bcm2711_thermal`,
  `soc_thermal`. `TBR-HW-01` selects the board, so `ZoneMap` is configuration
  and is **empty today**: the node reports no temperatures rather than assuming
  `thermal_zone0` is its processor.
- **Not portable at all:** throttling. Linux has no general flag. The probe is
  injected; a platform with none reports `None`.
- **Not yet possible:** battery, enclosure and ambient readings need a BMS and
  an enclosure that do not exist.

Matching is on zone `type`, never zone number: numbering follows driver probe
order and moves between kernel versions, which is the class of bug that works on
the bench and fails after an update.

#### Added

- `mule/sysfs.py` and `test/flatsat/test_sysfs.py`. 100% covered, three new
  mutations, all caught. 37 of 37 overall.
- A test that reads `48250` as `48.25`, because getting millidegrees wrong
  faults a healthy machine instantly, and one that reads `-15000` as `-15.0`,
  because CONOPS section 61 makes cold first-order and a sign error would be
  wrong exactly when it matters most.

**Nothing here has run against real hardware.** The tests build a synthetic
sysfs tree, faithful to the documented interface and silent about any board.
This container exposes no `/sys/class/thermal` at all, which is itself why the
missing-root case is tested. A capture from a real node belongs in
`test/fixtures/` with node identifier, capture date and image build recorded.

### mule/thermal.py, and the last fake that reached a verdict

`FakeThermal` returned `within_envelope=True` by default and the node passed it
straight through, so **a node with no defined thermal envelope asserted it was
inside one**. `TBR-THERM-01` has not closed. There is no envelope. The node was
making a claim about a limit nobody has measured, which is the single thing this
repository exists to not do.

It was the last of three. `FakeClock` used to return `CREDIBLE` or `DEGRADED`
directly; `FakePower` returned `None` for runtime as a stub rather than a
refusal. Each is now a readings fake with the decision in `mule/`.

SAD section 25.7 draws the line for you: it lists processor, radio, battery,
enclosure and ambient temperature **and thermal throttling** among the things
`TBR-THERM-01` measures. Throttling is a reading - the compute element states
it. Being inside an envelope is a decision, because it compares a reading
against a limit. So the comparison is written now and the limits arrive later,
as `ThermalLimits`.

With no limits the state is `UNKNOWN`, however hot the node is. Not knowing is
not the same as being fine and not the same as failing. Throttling is still
reported in that state, because it is the one thermal fact available without a
measured envelope and withholding it would hide the clearest signal the node
has.

#### Added

- `mule/thermal.py`: `ThermalReadings`, `ThermalLimits` (no defaults, all
  `TBR-THERM-01`'s), `assess`. 100% covered, four new mutations, all caught.
- Per-sensor limits, because SAD section 25.7 measures the pack separately from
  the processor and one envelope across both would be wrong in a way that looks
  reasonable: comfortable for the processor, dangerous for the battery.
- A fault that **names the breached sensor**. "Too hot" is not an action; an
  operator told the battery is over its limit shades the pack, one told the
  processor is moves the node.
- `test/flatsat/test_thermal.py`, including that a sensor exactly at its
  critical figure is a breach. A limit is where the envelope ends, not the last
  temperature inside it.

#### Changed

- `ThermalState` left `test/flatsat/interfaces.py` for `mule/thermal.py`.
  `RadioState` is now the only interface left there, and the location note
  already says why it stays.
- `FakeThermal` reports a sensor mapping and a throttling flag. A sensor absent
  from the mapping is not fitted; one present with `None` is fitted and did not
  answer, and an operator would act differently on each.

34 of 34 mutations caught.

### mule/power.py: the procedure, written before the numbers exist

An open trade blocks a **value**, not a **decision**. That distinction had been
getting lost, and the repository's own rule already made it: code written now is
expected to be correct, exercised against fakes, and to work when it meets real
hardware; it just cannot be *known* to.

CONOPS sections 59 to 61 specify a complete procedure - pack capacity, reserve
margin, the service-host power penalty, cold derating - and are explicit that
the eight-hour figure is a planning objective and not a verified minimum.
`TBR-PWR-01` has measured none of the inputs. So the procedure is written now
and the inputs arrive later, as a `PowerModel` the caller supplies.

With no model the node says it cannot tell and names the trade. With one, it
answers. **Nothing in the node changes the day `TBR-PWR-01` closes**: two of the
thirteen CONOPS section 67 questions stop answering "cannot say" because
somebody measured a battery, not because somebody wrote software.

Three ways of not knowing are kept distinct, because an operator acts
differently on each: no pack fitted, no measured model, and a fitted pack that
cannot report its own charge. Collapsing them into one `None` would tell nobody
anything.

#### Added

- `mule/power.py`: `PowerReadings` (raw), `PowerModel` (measured inputs, no
  defaults, all `TBR-PWR-01`'s), and `assess`. 100% covered, four new mutations,
  all caught.
- `test/flatsat/test_power.py`, and scenarios showing the same node answering
  `None` today and a real estimate once a fixture model is supplied.
- Cold derating as a caller-supplied table, per CONOPS section 61. An
  uninstrumented pack gets no derating, which is optimistic and deliberately
  visible rather than a penalty invented for a temperature nobody read.

#### Changed

- `PowerState` left `test/flatsat/interfaces.py` for `mule/power.py` as
  `PowerReadings`, the same move time made: deciding how long a node will keep
  running is a judgement, and a fake making it is untestable.
- `FakePower` reports charge and pack temperature and reaches no conclusion.
- The fixture model deliberately does **not** produce the CONOPS eight-hour
  objective. A fixture landing on the objective would invite someone to read
  arithmetic on invented numbers as confirmation of it.

Writing the tests immediately caught a real bug: `assess` passed the
`pack_temperature_c` **method** rather than calling it, so cold derating never
ran.

### tools/lint.sh now runs the shell tests, which it never did

CI's first run on the repository found two `bats` tests failing. They had been
failing locally too, and were not noticed for two reasons that reinforced each
other.

`tools/lint.sh` did not run `bats`. `AGENTS.md` says a change is done when
`tools/lint.sh` passes, so the command the rules point at omitted the shell
tests entirely, and a contributor following the rules would never run them.

They were also being checked with `bats test/unit | tail -1`, which prints the
last test rather than the result. The last test passed, the exit code was 1,
and the output read as success. This is the same shape as reading a pipeline's
output instead of its status, which had already gone wrong once in this branch.

`lint.sh` now runs `bats`, and the `Done` rules say to read the exit code
rather than the last line. Recorded as the fourth characteristic failure.

#### Fixed

- **`gen-status reports a critical-path trade with no owner as a risk`** was
  matching a sentence `tools/gen-status.sh` stopped producing when its owner
  handling was corrected earlier in this branch. It now derives the unowned
  critical-path trades from the trade files and requires `STATUS.md` to name
  each, so a wording change cannot make it stale again. It also asserts at
  least one trade qualified, because the loop is worthless if none does.
- **`generated ADRs and trades pass validation`** asserted something check 10
  had made impossible: a freshly generated trade is `OPEN` and has no ITEP
  campaign, and check 10 correctly refuses it. That is the generator and the
  check both behaving properly, and the test's expectation was what was wrong.

  Split in two. A generated ADR must pass validation unmodified. A generated
  trade must fail, and the missing campaign must be the **only** failure -
  which is a stronger statement than the original, because it proves the
  generator produces otherwise-complete artifacts.

### TBR-TAK-01: the state classification, analysis half

`ITEP-C01` item 1, the campaign the plan says "can begin today, by one person,
with no budget". The ten SAD section 14.1 state categories are placed into the
three CONOPS section 26 classes with a justification each, the durable set is
named, and its partition and rejoin behaviour is described with a conflict
resolution rule.

**It does not close the trade**, and says so in its own first section. The
listed evidence also requires a different-node restore and the DataSync,
mission-package, certificate and map-cache tests, none of which has run. SAD
section 14.2 is explicit that support claimed rather than demonstrated is not
acceptance evidence; a classification derived from documentation says what state
*is*, not where an implementation *puts* it. The named owner is also still
`TBD-SRR`, and a trade closes only when a named owner accepts the evidence.

The artifact names no OpenTAKServer table, schema, endpoint or file path.
Writing one from memory would be inventing a specification of the most
plausible-looking kind: specific, confident and unsourced.

Five findings, of which three change downstream work:

- **Relational database state is not a class.** It is a container holding items
  from all three classes, and which rows fall where is a property of the
  implementation. This is why the empirical half is mandatory rather than
  desirable.
- **Database high availability alone cannot protect the durable set.**
  `FML-ADR-034` makes PostgreSQL preferred *conditional on* mission-critical
  state living in the SQL backend. At least two durable-set members - mission
  packages and uploaded files, and sole-copy map cache - are filesystem-shaped.
  If that holds empirically, `TBR-HA-01` is selecting a mechanism for a subset
  of the problem.
- **Timestamp conflict resolution is unavailable to this program.**
  `FML-ADR-042` permits a node to run with `TIME_DEGRADED`, so under
  last-writer-wins the node with the least trustworthy clock wins every conflict
  and wins it silently. `TBR-HA-01` must establish authority by something other
  than comparing wall-clock timestamps.

Two further findings: losing revocation state on failover is a trust validation
failing open, the same shape `FML-ADR-042` forbids for time; and cached map
tiles are not ephemeral in a deployment defined by the WAN being absent, because
the source that would serve a re-fetch is exactly what is unavailable.

### The Refs: rule gets measured instead of enforced

`Refs:` stays `[review]`, and `tools/refs-report.sh` is what makes that a
defensible position rather than a hopeful one. It prints the compliance rate on
every `tools/lint.sh` run and names the offenders. It never fails the build.

**The rule it measures was narrowed first, because the original was wrong.**
"`Refs:` on anything touching `mule/`, `tools/` or `os/`" would have demanded a
citation from `dc9bee9`, which added a repository check enforcing an `AGENTS.md`
rule and served no ADR. There was nothing legitimate to reference, and a trailer
invented to satisfy the rule is a false link that outlives the commit and looks
deliberate to every later reader.

The rule is now: a change that **adds or removes a decision citation in code**
records which decision. Checked against all 23 commits, it fires on 10 and
correctly stays silent on `dc9bee9`.

Current coverage is **8 of 10, 80%**. Both misses are scaffold commits from
before the convention existed.

#### Added

- `tools/refs-report.sh`, wired into `tools/lint.sh`. Defaults to
  `origin/main..HEAD` so it reports on work that can still be fixed rather than
  on history that cannot; `--all` for the whole record.

  It counts only identifiers that **resolve to a real decision**, because
  `test/unit/validate_docs.bats` plants a deliberately bogus one to prove a
  check fires, and counting that would have reported the test suite as a
  decision change forever.

  It also separates "recorded a different decision than the one whose citation
  changed" from "recorded nothing". The former is often correct and is shown
  rather than counted as a fault.

#### Changed

- `AGENTS.md` states the narrowed rule, says plainly why it is not "any change
  touching code", and names the report. A rule nobody measures is one nobody
  keeps.

### Finding a decision from the code, and the code from a decision

There was a rule for where code goes and none for how to get from a change back
to the reasoning behind it. Four directions were checked; three worked partly
and one did not exist.

- **Where does this live?** Covered: the placement table, one file per question,
  and check 12.
- **Why is this code like this?** Convention only. Code cites `FML-ADR-###` in
  comments, 25 citations across 7 decisions, and **nothing checked them**.
  A nonexistent decision id in a production docstring passed every linter and
  every check.
- **What implements this decision?** Did not exist. ADR frontmatter is
  `id title status date supersedes superseded-by trades verification`, with no
  link forward to code.
- **When and why did this change?** Partial. The `Refs:` trailer was optional
  and present in 13 of 21 commits, so `git log --grep` answered "why" about
  sixty per cent of the time.

#### Added

- `tools/gen-decision-index.sh` and `docs/decision-index.md`: the missing
  direction, **derived rather than maintained**. A hand-written `implemented-by`
  field would rot, and this program has already lost a hand-kept traceability
  matrix that way. Generated, checked for staleness in CI, and it cannot drift
  because nobody writes it.

  It separates code that **acts** on a decision from prose that **describes**
  one, because those are different claims. The first cut counted
  `test/stages/*/README.md` as implementation; a stage definition is a document,
  so the rule now keys on file type as well as path. The index currently reports
  28 of 48 decisions with no implementation, which is correct for pre-PDR and
  was previously invisible.

- Check 14 in `tools/validate-docs.sh`: every decision ID cited anywhere
  resolves to a real ADR or trade. Check 4 already did this for trades named in
  ADR frontmatter; this covers code, tooling, tests and prose. It immediately
  found a stale example ID in the trade template, and templates are now excluded
  because carrying an example ID is what a template is for.

#### Changed

- `AGENTS.md`: **every decision is findable from both ends**, and never
  hand-maintain the back-link. The `Refs:` trailer changes from optional to
  expected on anything touching `mule/`, `tools/` or `os/`, so `git log --grep`
  becomes a reliable index. Marked `[review]`: making CI reject a commit message
  is a workflow decision, and eight existing commits would fail it.
- `docs/README.md` gains a short "finding your way" table naming the three
  generated indexes and what each answers.

### AGENTS.md rewritten around when an agent needs each rule

The file had grown from 140 to 228 lines across five commits without anyone
deciding it should. It stated 34 rules, mixed inviolable constraints with
reference material and rationale, gave no way to tell which rules a machine
enforces, and never said what **done** means. It also broke its own rule: line
113 described the flat-sat's purpose as to "verify the end user experience"
while line 207 forbade writing "verified".

Rewritten to 196 lines. Nothing binding was dropped; every rule from the old
file was checked off against the new one before this landed.

**What changed structurally:**

- **A `Done` section**, which did not exist. Five conditions, including that new
  behaviour needs a test that fails without the change, and that any rule added
  is enforced by a check or explicitly said not to be.
- **A "Before you write" trigger table.** Rules are now indexed by the moment
  they apply - about to write a number, a claim, a requirement, a test
  assertion, a new check - rather than stated as principles to be remembered.
- **Enforcement markers.** Every rule is `[CI]` or `[review]`. `[CI]` means a
  machine refuses it; `[review]` means it holds only if you hold it. The
  distinction was previously invisible, and the unenforced rules are the ones
  that decayed.
- **"Characteristic failures"**, three real ones from this repository, with
  their common shape named: something looked verified because nobody asked what
  would have to break for a check to notice.
- **"Where the reasoning lives"**, a pointer table replacing about fifty lines
  that restated `os/README.md` and `test/flatsat/README.md`. A rule duplicated
  in two files drifts, and drift is this repository's chief pathology.

**The doctrine that keeps it honest:** when a `[review]` rule is found broken,
make it `[CI]` in the same change. A check nobody has watched fail is not a
check. Prefer one check that fires to two that say the same thing.

#### Added

- Check 13 in `tools/validate-docs.sh`: nothing claims `HARDWARE-VERIFIED`
  while nothing has met hardware. Written because marking that rule `[CI]`
  without a check would have been the exact failure the file documents. It
  steps aside once real evidence lands, and says so.

A first draft of check 13 also re-checked trade closure, until running it showed
two failures for one problem - check 7 already covers that. The duplicate was
removed rather than kept.

### The rest of the node's decisions follow, and the repository explains itself

`test/flatsat/node.py` still held four decisions after the time module moved:
what to tell the operator, whether a device may join, what services exist and
what they are called, and which radios matter. All four are now in `mule/`, and
`node.py` does assembly and nothing else. It reads the fakes, hands plain values
to the decision modules, and reports what came back.

The package is organised so that **one file answers one question**:

| File | The question it answers |
| --- | --- |
| `bearers.py` | Which radios can a node have, and which does it need? |
| `timekeeping.py` | Can the clock be trusted? |
| `admission.py` | May this device join the network? |
| `services.py` | What does this node offer, and by what name? |
| `status.py` | What do we tell the operator? |

The decision functions take plain values rather than radios and sensors, so they
are readable and testable without any hardware abstraction in the way. Coverage
of `mule/` is 100% and all 26 mutations are caught, without a single new test:
the existing scenarios already exercised this logic, they just could not reach
it in a form worth reading.

`Bearer` moved with them. It names the node's radio functions per
`FML-ADR-045`, which is decided, and production code cannot import from the test
tree. The Protocols in `test/flatsat/interfaces.py` still stay, for the reason
already recorded there.

**The refactor was caught by its own tooling.** Twelve mutations stopped
applying when the code moved, and `tools/mutation-check.py` reported them as
`NOT-APPLIED` rather than quietly scoring them as caught. That is the check
working: a mutation that cannot be applied is not evidence of anything.

#### Structure and simplicity, in `AGENTS.md`

A new section, because a reader who does not write code should be able to
navigate this repository:

- Every directory carries a `README.md` in plain language, or is named in its
  parent's README where a file of its own would be noise. **Check 12 in
  `tools/validate-docs.sh` enforces it**, across 98 directories.
- Where code goes is decided by **when it runs**: `mule/` is what the node
  decides in the field, `tools/` is what is decided about the node beforehand on
  a builder's machine, `os/` is the image pipeline, `test/` is fakes and
  scenarios and never a decision the node makes.
- Prefer the simplest thing that works. No layer, wrapper or indirection before
  a second caller needs it; no module for work that is anticipated rather than
  done. A clever line that costs a reader ten minutes is a defect in a
  repository maintained by volunteers in their spare time.

Writing that rule surfaced three directories it was not true of: the Ansible
role's `defaults/`, `handlers/` and `meta/`, whose names Ansible fixes and which
would be noise to document individually. The role README now explains the
layout, which is the second form the rule allows.

#### Added

- `mule/bearers.py`, `mule/admission.py`, `mule/services.py`, `mule/status.py`.
- `mule/README.md` rewritten as a plain-language guide: one table of questions,
  the run-time versus build-time split, and what does not belong there.
- Check 12 in `tools/validate-docs.sh`, and a layout section in
  `os/ansible/roles/common/README.md`.
- Mutation `M26`: a service name that drops the deployment's local domain.

### The credibility decision moves into production code

`FML-ADR-051`: node-resident Python that **makes a decision** lives in the new
top-level `mule/` package, and is held to production lint, docstring and typing
standards. Fakes, fixtures, scenarios and flat-sat composition stay under
`test/`.

`mule/timekeeping.py` is the first and only occupant. Splitting the time
credibility decision out of `FakeClock` fixed the test; it left the production
half parked under `test/flatsat/` with a note promising it would move when a
production package existed. That note was a promise nobody was obliged to keep,
and the same review that prompted it found two other stale claims.

The package is bounded rather than open. Nothing enters it until the flat-sat
exercises it end to end - it is a home for demonstrated logic, not a staging
area for intended logic - and it acquires no daemon, no entry point, and none of
the four placeholder components. `FML-ADR-051` records that an accumulation of
unexercised modules is the signal the decision was wrong, and names the fallback.

**The interface Protocols deliberately did not move.** `RadioState`,
`PowerState` and `ThermalState` overlap the radio abstraction that
`docs/interfaces/README.md` records as blocked on `TBR-LINUX-01`, `TBR-RF-01`
and `TBR-RF-03`. Promoting them would be defining a blocked interface by
relocating a file. `timekeeping.py` moved because the decision it makes,
`FML-ADR-042`, is decided; those describe boundaries that are not.

Moving the module closes no trade and baselines no number. `TimePolicy` still
has no defaults: the caller supplies the image build time, the forward horizon
and the skew tolerance, and every one of them belongs to `TBR-TIME-01`.

#### Added

- `mule/`, with `__init__.py`, `README.md` and `timekeeping.py`.
- `FML-ADR-051`, and its row in the ADR register.
- `pythonpath = ["."]` in `pyproject.toml`, so `mule` imports identically under
  a bare `pytest` and under `python -m pytest`. Verified against an interpreter
  with the repository root off `sys.path`.

#### Changed

- The `test/**` ruff relaxations no longer reach the decision logic, which was
  the concrete cost of leaving it in the test tree.
- `tools/mutation-check.py` mutates `mule/timekeeping.py` at its new path. Six
  of the twenty-five mutations target the credibility decision; all 25 are
  still caught.
- `test/flatsat/interfaces.py` carries a corrected location note explaining why
  it stayed, rather than one promising a move that will not happen.
- `AGENTS.md` gains the placement rule.

### Red team of the flat-sat, and the fixes it forced

The flat-sat was audited adversarially before anything was baselined against it,
by mutation testing rather than inspection: sixteen deliberate breaks were
applied to the node one at a time to see which ones the suite noticed.

**Six survived.** Every one had the same shape - hardcode a healthy answer and
nothing objects - because every scenario built a healthy node. Line coverage was
96% at the time, which is the finding worth remembering: coverage measures that
lines ran, not that anything checked them.

Three defects behind it were worse than the score:

- **The flat-sat claimed more than it did.** Its README said it verified the
  CONOPS section 82 end user experience. That flow runs power on, connect,
  authenticate, authorized services appear, operate; the node had no
  authentication, no authorization and no request path, and `admit()` accepted
  any string including an empty one. The claim is now replaced by a table naming
  each uncovered step and the trade blocking it.
- **`FML-ADR-042` was not tested.** The fake returned `CREDIBLE` or `DEGRADED`
  directly, so the fail-closed tests asserted that a fixture agreed with itself.
  No code decided anything.
- **A regulatory check could not fire.** `validate()` compared a resolved EIRP
  against the region profile field it had just been copied from. It read as a
  transmit-power control and was unreachable code.

#### Added

- `test/flatsat/timekeeping.py`: the time credibility **decision**, as
  production code. The platform supplies raw readings, `assess` judges them, and
  a fake can stimulate the decision but no longer stands in for it. Eight rules,
  each with its own operator-readable reason, including the one SAD section
  24.5.1 asks for: a retained time earlier than the running image's build cannot
  be believed, however plausible it looks.
- `tools/mutation-check.py` and `test/flatsat/mutations.yml`: 25 mutations, all
  caught, run in CI. The mutations are data so they can be reviewed as the
  specification of what the suite must detect.
- `test/flatsat/scenarios/test_degraded_states.py` and
  `test_time_fail_closed.py`: the unhealthy half the suite never had.
- `test/flatsat/test_integrity.py`: asserts the flat-sat loads the real
  `tools/gen-config.py` rather than a copy, which rule 1 previously left to an
  import statement and good intentions.
- Three region fixtures for validation branches that had no test at all, and an
  eleventh check in `tools/validate-docs.sh`: every fake must be named in
  `test/flatsat/README.md`, which was a rule nothing enforced.

#### Changed

- **Services come from the mission package.** The node previously served a
  hardcoded `portal.field`; it now serves what a package enables, under the
  domain that package names, and a package enabling none yields none.
- `FakeRadio` raises `ImpossibleHardwareState` for a bearer linked without being
  present. A fake free to describe hardware that cannot exist voids the
  flat-sat's only claim.
- A node missing a required bearer reports `FAULT`, not `GREEN`. It previously
  reported a node with no radios at all as healthy and operational.
- `network_degraded` is derived from which inter-node bearers enumerated rather
  than from HaLow by name, so the access-point-only v0.0.1 configuration is no
  longer reported as permanently degraded.
- The EIRP check now verifies the ceiling is a number the node could enforce
  against, and says plainly why effective-EIRP enforcement is not possible until
  a radio and antenna are selected.
- `RadioState.peer_count` and `PowerState.on_external_power` removed: nothing
  consumed them. Interfaces carry what the node reads and grow when a consumer
  exists.
- `AGENTS.md`: "Region is a parameter, not a constant" generalized to values
  coming from data rather than literals, with the test-specific corollary that a
  test asserting against a literal the code under test also hardcodes proves
  only that the two literals match.

### The flat-sat, and a vocabulary for what testing means here

All testing in this repository is hypothetical until someone brings hardware to
the loop. That was always true; it was not written down, and an unwritten
caveat erodes. It is now stated in `AGENTS.md` as a statement about what the
evidence supports rather than as permission to write untested code, with a
three-tier vocabulary: `UNVERIFIED`, `SIMULATED`, `HARDWARE-VERIFIED`. Nothing
in the repository carries the third.

`test/flatsat/` is the software equivalent of a spacecraft flat-sat: the real
node logic, composed and run end to end, with radio, power, thermal and time
state replaced by fakes behind narrow interfaces. Its purpose is to verify the
**end user experience** in CONOPS section 82, so that what is developed matches
how it will be used and the end-to-end flow is free of logic bugs before
hardware is scarce and expensive.

Its first scenario targets the same flow as the `ROADMAP.md` `v0.0.1`
acceptance criterion, because they are the same flow.

Three rules keep it honest, and they are in `AGENTS.md` rather than only in the
directory: it runs the real artifacts and not parallel copies; every fake is
named in `test/flatsat/README.md`; and a passing scenario yields `SIMULATED`,
never more. The four placeholder services stay unimplemented — the flat-sat
exercises their interfaces with a named stand-in, which is what a flat-sat is
for.

#### Added

- `tools/gen-config.py`, the first code intended for prototype hardware. It
  resolves node configuration from a region profile and a mission package, and
  its most important behaviour today is **refusing to invent a value that is
  still `TBD`**, naming the trade that will supply it. Distinct exit codes
  separate "not decided yet" (3) from "not permitted" (4).
- `test/flatsat/`: `interfaces.py`, `fakes.py`, `node.py`, `scenarios/`, and a
  `README.md` naming every fake, what each does and does not simulate, and the
  trade that replaces it.
- `test/fixtures/regions/xx-testfixture/`, three synthetic region profiles.
  They sit outside `regions/` deliberately, so an invented number can never be
  mistaken for a deployable regulatory profile.
- `test/unit/test_gen_config.py`, including a tripwire asserting that **every**
  committed region profile is still unresolvable.

#### Changed

- `AGENTS.md`: the evidence-tier table, a `## The flat-sat` section, and two
  further entries under "Never do this".
- `test/README.md`, `CONTRIBUTING.md`, `docs/glossary.md` and
  `docs/verification/README.md` carry the same vocabulary.
- `docs/verification/FML-MULE-ITEP-v0.1.md` gained rig **R0**, the flat-sat.
  It is the only rig that needs no hardware and the only one that can produce
  no `HARDWARE-VERIFIED` result.
- `pyproject.toml`: `test/flatsat` added to `testpaths`.

### Integrated Test and Evaluation Plan

`docs/verification/FML-MULE-ITEP-v0.1.md` completes the third and last of the
three artifacts SAD section 33.1 says should proceed immediately. It converts
the SAD section 30.3 dependency graph and the CONOPS section 78 stages into
eleven campaigns, each with a rig, instrumentation, a procurement gate, an
evidence path and a function owner.

It invents no dates, per SAD section 30.2, and no stage pass criteria, which
need `TBR-HW-01`. Its authoring judgement calls are listed in its own section
0.4 rather than left implicit.

`tools/validate-docs.sh` gained a tenth check: **every open trade must appear in
the ITEP.** A trade with no plan to close it is a trade that will not close, and
the plan must not fall silently behind the register.

Four gaps the plan surfaced, recorded rather than resolved: the HIL bench
conflicts with the deployable fleet once one exists; `TBR-RF-03` feeds
`TBR-PWR-01` while being lower priority; four instrumentation items the
prototype BOM does not buy; and stage definitions remain out of scope for a plan
that closes trades rather than qualifying a design.

### Controlling documents added

**FML/MULE CONOPS v1.01 BASELINE** and **FML/MULE SAD v0.31 DRAFT** are now in
the repository, transcribed verbatim, replacing the placeholders that stated the
controlling documents would be added. A prototype and test BOM was added
alongside them.

The registers were reconciled against those documents. Where the initial
scaffold had invented content, it was replaced.

#### Added

- `docs/conops/FML-MULE-CONOPS-v1.01.txt`, plain text as issued.
- `docs/architecture/FML-MULE-SAD-v0.31.md`, Markdown as issued.
- 21 further ADRs, bringing the register to the **30 controlling decisions** in
  SAD section 0.8: `FML-ADR-025` to `028`, `030` to `039`, `043`, `044`, and
  `046` to `050`.
- `TBR-ID-01`, bringing the trade register to the **16 trades** in SAD section
  30.2, each with its priority, function owner and dependency edges.
- The **13 CONOPS section 78 qualification stages** under `test/stages/`.
- `docs/verification/requirements.md`, the **33 CONOPS section 79 success
  criteria** as structured requirements with their section 85 stage mapping.
  `tools/gen-traceability.sh` now produces a real matrix.
- `docs/change-requests/`, with **PBCR-01**, the parent-baseline change from
  NOMAD-only TAK allocation to the controlled Field Service Plane.
- `hardware/prototype/`, the prototype and test BOM as reviewable CSV with its
  gates, cost model and assumptions.
- `os/config/chrony.conf.template`, and the `10.41.0.0/16` field prefix and
  Debian 13.6 baseline recorded where they belong.
- Two maintainer roles the SAD function owners imply: TAK and service plane, and
  power, thermal and mechanical.

#### Changed, and worth knowing about

- **The critical-path marking was wrong and is corrected.** The scaffold marked
  `TBR-LINUX-01` and `TBR-TAK-01`. The SAD body marks **`TBR-PWR-01`,
  `TBR-COMP-01`, `TBR-THERM-01` and `TBR-TAK-01`** as `CRITICAL`, and places
  `TBR-LINUX-01` eighth by priority. Only `TBR-TAK-01` survives from the
  scaffold's list. The correction is stated in `docs/trades/README.md` rather
  than made silently.
- **`docs/NON-GOALS.md` now transcribes CONOPS section 81**, and records the
  correct promotion bar: a section 86 change request with a minor version
  increment and stakeholder re-approval, **not** an ADR.
- **`gen-status.sh` reported zero unowned trades, which was wrong.** Owners are
  `TBD-SRR`, the SAD's own marker, and the check matched only `TBD`. It now
  counts both, and reports 16 of 16 unowned.
- The four placeholder services now carry their real ADRs. Three are
  **approved** original software; all four remain unimplementable. Approval is
  not permission to start.
- Two `bats` tests hardcoded the next ADR and trade identifier. They now derive
  it, so the register can grow without breaking them for the wrong reason.

#### Not changed

No `[SHALL]`, no section 79 criterion, no section 78 stage and no section 81
exclusion was altered. Those require a CONOPS change request under section 86.

#### Outstanding

**SAD section 35.4 requires a second reviewer** to confirm each `PRESENT` row
against the SAD text and to confirm quoted CONOPS text against the controlled
v1.01 source, recording reviewer and date. **That review has not been
performed.** The transcription passes the documents' own count audits — 145
`[SHALL]` markers, 30 decisions, 140 traced clauses, 16 trades, 11 sources — but
a count is not a reading.

## Initial scaffold

Initial repository scaffold. Structure, conventions, and the design record.
**No functional software, no hardware selection, and no measurement of any
kind.**

### Added

#### Governance and conventions

- `AGENTS.md`, with `CLAUDE.md` symlinked to it: the operating rules any
  contributor or agent tool reads first. Hard constraints, the two-layer kernel
  and userland split, the hardware abstraction rule, and a "never do this" list.
- `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `MAINTAINERS.md`. Every maintainer
  role is recorded as `VACANT`, which is the program's largest current risk.
- Apache 2.0 for code (`LICENSE`), CC BY 4.0 for documentation and hardware
  artifacts (`LICENSE-DOCS`).
- `.gitattributes` with Git LFS tracking for CAD, mechanical and image formats,
  landed before any binary. `.editorconfig`, `.gitignore` covering key and
  credential patterns.

#### Safety, regulation, and security

- `SAFETY.md`: lithium cell sourcing, protection, charging, quarantine, storage,
  transport and disposal, and the sealed-enclosure thermal problem.
- `REGULATORY.md`: the sub-GHz band is region-specific and unavailable in the EU
  and UK; modular certification is voided by antenna substitution; amateur
  integration is disabled by default; no public-safety frequency is authorised
  by appearing in a document.
- `SECURITY.md` with the publication rule, and `THREAT_MODEL.md` recording the
  device's detectable emissions signature, the visibility of peer traffic to
  every authenticated participant, and physical capture as an expected
  condition.

#### Design record

- The `FML-ADR-###` decision register: identifier rules, status vocabulary,
  template, and nine seed decisions (021, 022, 023, 024, 029, 040, 041, 042,
  045) transcribed from the drafted architecture description.
- The `TBR-<AREA>-##` trade register: fifteen open trades, the dependency graph
  feeding hardware selection, and `TBR-LINUX-01` and `TBR-TAK-01` marked as the
  critical path. `TBR-TAK-01` requires no hardware.
- `docs/evidence/`, one directory per trade, each carrying its rules before any
  evidence exists.
- `docs/forks/` fork ledger with an upstream-first policy. No patch is carried.
- `docs/NON-GOALS.md`, an empty `docs/parking-lot.md`, `docs/glossary.md`,
  `docs/verification/` including the quarterly cold start drill, and
  placeholders for the CONOPS and architecture controlling documents, which have
  not been transcribed.

#### Structure

- `regions/` with `us-915` seeded (every value `TBD`) and a `_template`. Region
  is an input to configuration generation, never a constant.
- `hardware/` structured to hold more than one qualified block at once, with a
  block template, `block-a` as a named placeholder, the lifecycle and
  obsolescence register, and `BUILD-ACCEPTANCE.md`.
- `os/`: the two-layer split, `PINS.md` for the compatibility set, an empty
  patch directory, the image pipeline definition, the promotion gate, the
  deployment freeze rule, `SBOM.md`, commented configuration templates carrying
  no radio parameters, and a minimal Ansible skeleton.
- `services/`: the rootless Podman and Quadlet execution model, the
  digest-never-tag rule, logging conventions, and four placeholder components
  that must not be implemented.
- `mission/`: package schema with valid and deliberately invalid examples, all
  identities obviously fake, and the standard, exercise and EMCON profiles.
- `test/`: unit tests, fixtures, stages, results, and a README stating plainly
  that CI has no radios.

#### Tooling

- `tools/validate-docs.sh`, `tools/new-adr.sh`, `tools/new-trade.sh`,
  `tools/gen-status.sh`, `tools/gen-traceability.sh`,
  `tools/validate-mission.py`, `tools/lint.sh`.
- `STATUS.md`, generated and never hand-edited, with a CI check that fails when
  the committed copy is stale.
- Configuration for `shellcheck`, `shfmt`, `ruff`, `yamllint`, `ansible-lint`,
  `markdownlint`, `gitleaks`, `pre-commit`, and `renovate`. Each adjustment to a
  default rule carries a recorded reason.
- One CI workflow running the linters, the document checks, and the unit tests.
  **No build or test workflow**, because there is nothing to build.
- `ROADMAP.md` with a single `v0.0.1` milestone: one node, one service,
  reachable from a phone, built by following the repository alone.

### Not added, deliberately

- Any application daemon. The status aggregator, mission trust, service
  controller and gateways hold a README and nothing else.
- Any specification, measurement, or component selection. Unknown values read
  `TBD` with the trade that will decide them.
- Any claim that anything is tested. Unknown status reads `UNVERIFIED`.
- Any badge.

### Cold start drills

**None run.** The first is due once `README.md` is stable enough to test, and at
this stage its scope is the four-question version in
`docs/verification/README.md`: clone, read, and answer in writing what this
program is, what stage it is at, what is unknown, and what you could help with.

### Deployment freeze exceptions

**None.** No promotion has occurred, because no image has been built.
