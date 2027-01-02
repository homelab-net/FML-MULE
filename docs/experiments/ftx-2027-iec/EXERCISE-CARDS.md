# FTX 2027 exercise cards and drills

**Status:** experimental. The cards and drills below come from the deployment
guide and the lab and simulated results it records; none has been run with
phones or radios on real nodes (backlog B-1). Where a card says something is
*simulated only* or *not known yet*, it has not met hardware. Nothing here is
`HARDWARE-VERIFIED`. **The prototype supplements, and does not replace,
established emergency or life-safety communications:** every participant
keeps the exercise's normal emergency means with them.

Print each card on one page. Fill in the blanks by hand on the printed copy,
never in this repository: the Wi-Fi passphrase, the radio channel and every
participant's name stay out of it. `ftx.lan` is the setup page's default
domain; use the deployment's own if it was changed.

This file closes the audit's quick-card and drill gap of 2026-12-14 (CONOPS
section 53). The teardown it ends with is `DEPLOYMENT-GUIDE.md` section 13.

## 1. Participant card

### Before you start

- Your callsign: ______ (yours alone: a second device with the same callsign
  may never appear, and its messages reach nobody)
- Wi-Fi name: ______ Passphrase: from the exercise administrator, read out
  once
- **Your normal radio or phone for emergencies stays on and with you.** This
  network is an exercise tool.

### Join

1. Join the exercise Wi-Fi: point the camera at the administrator's first QR
   code, or type the name and passphrase. Android: turn mobile data off, or accept "stay
   connected" when it warns there is no internet. iPhone: allow ATAK or iTAK
   "Local Network" access when asked.
2. Point the camera at the second QR code, or open Safari or Chrome and go to
   `mule.local`. Your browser says **once** that the connection is not private.
   Check that the address is `mule.local`, then continue. **Stop at any other
   certificate warning** and ask the administrator. If `mule.local` does not open, go to
   `http://go.ftx.lan`; the address is then `ots.ftx.lan`. If a page does not lead
   you on, open **Menu** at its top.
   Select **Get your iTAK file** (or ATAK). Type your callsign and the exercise
   code: ______
3. Your file downloads. Open it in your app:
   - **iTAK:** Settings, Network, Servers, the plus sign, Upload Server Package,
     and pick the file from Downloads.
   - **ATAK:** open ATAK once and accept its terms. Then in Chrome: three dots,
     Downloads. Beside the file: three dots, Share, ATAK.
   Do not send the file to anyone. Delete it once your app is connected.
4. The page then has four steps: connect, the node's map, layers and a check. Do each,
   or tap **Skip this step**. The page marks what the MULE can see by itself.
   Lost the page? Open the join page again: it shows who you joined as, and the steps.
5. Check: the server shows connected and you see another participant on the
   map. Send a message to **All Chat Rooms** and wait for an answer.

A teammate whose phone has lost its signal can look the same on the map as one who
is standing still. Before you rely on where someone is, ask them.

A message to someone who is away gets one answer from **MULE**: they get it when they
return. Use your voice radio if it cannot wait.

**Photos and drawings in iTAK:** chat has no photo button. Put a pin, add the photo
(saved to Files first) and tap **Broadcast**. A drawing needs **Broadcast** too.

**No TAK app?** Use the map in your browser. **Chat** talks to everyone, and
**Share location** shows them where you are now, once. It does not follow you.

If the administrator turned the TAK-style map on, the browser map is dark and shows
people as circles in their team colour. Tap a person for **Chat** or **Centre**.
**People** lists everyone. **Find me** shows your own place in the box at the lower
right, on your screen only. It has no Alert: use your TAK app or radio.

### Live camera

Only if the administrator turned it on. One person shares at a time.

- **Share:** map in your browser, **Live video**, **Share my camera**, **Start**.
  Keep the page open and the phone unlocked. **Stop** when you are done.
- **Watch in the browser map:** **Live video**, **Watch**.
- **Watch in ATAK:** menu, **Video**, the download button, the server, tick
  **Live camera**, **OK**, then tap it.
- **Watch in iTAK:** **Video Streams**, plus sign, **Download from Server**.
- Everyone on this Wi-Fi can watch. Do not film anyone who has not agreed.
- If the administrator turned recordings on, the page says "This is recorded"
  before you tap **Start**. Your turn is then kept 30 days as the exercise record.

### Voice

Only if the administrator turned it on. An extra: use your voice radio for
anything that matters.

- **Listen:** map in your browser, **Voice**, **Listen**.
- **Talk:** hold **Hold to talk**, speak, let go. One person at a time, 30 seconds
  at most. The page shows who is talking.
- **ATAK:** only if the administrator turned ATAK voice on and gave you the
  server, port and password for the Vx plugin. Untested.
- Nothing is recorded, and it does not reach the handheld radios.
- On an iPhone it needs iOS 26 or later, and it may stop when another app is in
  front or the phone is locked. Keep the page open.

### Maps

- **ATAK:** the maps come with the file you joined with. Tap the map icon at the
  top, then **Mobile**, scroll to **Satellite** or **Topographic** and tap it.
  If you may leave Wi-Fi range, also ask the administrator for the
  offline map file and open it with ATAK.
- **iTAK:** save each map's file from the join page. In iTAK: Settings, Map
  Source, plus sign, **Add Map Source**, pick the file. Then use iTAK's
  download-area tool while on the Wi-Fi.

### With your own Meshtastic radio (*simulated only*)

- Firmware 2.7.26, role **CLIENT**. Not TAK or TAK_TRACKER.
- Scan the channel QR code the administrator shows, inside the Meshtastic
  app. Not with the camera app.
- If the app asks, choose **Replace**, not Add: the code also carries our own
  frequency, and a radio on another one hears nobody.
- iPhone, Meshtastic app, Settings, TAK Server: Read-Only Mode **off** and Mesh to
  CoT Converter **off**; do **not** press "Fix Channel". Check Read-Only Mode again
  after scanning the code: the app may turn it on by itself.
- iPhone, Settings, iTAK, Location: **While Using the App** or **Always**, never Never.
- Out of Wi-Fi range, positions and chat still reach the team over the radio,
  at most one position every two minutes. The first can take three minutes
  after you leave the Wi-Fi.
- **Emergency over the radio:** a node that hears it sends you "mule-1 received
  your emergency. This is not a promise of help." **No answer in 30 seconds:
  send it again, and use your voice radio.** Ending it gets an answer too.

### When something goes wrong

- **Server shows disconnected:** wait six minutes. The app reconnects by
  itself, including after the backup node takes over as host. Still
  disconnected: move to the other node's Wi-Fi, or use your own radio.
- **Map blank:** you are probably out of Wi-Fi range; use the offline map
  file.
- **Nothing works:** use the exercise's normal radio procedure and tell the
  administrator.
- **Not sure what to do:** open **Menu**, then **What you can do**, on any page at
  `mule.local`. It starts with how to get help now.

**After the exercise:** delete the server entry and its certificate from
your TAK app, delete the exercise channel from your Meshtastic radio, and
delete anything from the exercise you do not want to keep. The nodes are
cleared; your phone and radio are not.

## 2. What this exercise records

Read this out, or hand it over, before anyone enrolls (CONOPS sections 55 to
57). It describes what this build stores; the sources are listed after it.

> **What the exercise network records about you.** The TAK host keeps your
> user name and callsign; what your app reports about your device, such as
> its ID, make, operating system, app version, battery level, network address
> and phone number; every position you send, with its time; your chat messages, markers and
> shared files; and your certificate. The backup node keeps a copy of all of it,
> refreshed every five minutes. The nodes' logs also record your phone's
> network and hardware addresses and the pages and maps it asked for, and the
> radio gateway logs the callsigns and radio numbers of messages it relays,
> not their text. If live video is on, everyone on this Wi-Fi can watch the
> camera someone shares, and a person watching can record their own screen.
> The network keeps that video only if the administrators turned recordings on:
> then the page says so before you share, and each turn is kept on the node that
> recorded it. If voice is on, everyone in it hears what you say; the network
> keeps none of it.
> Nothing is sent to the internet. The exercise administrators
> can see all of it. The exercise record stays on the TAK host for 30 days
> after the exercise ends, then it is deleted; the backup node's copy is
> deleted when the exercise ends. Your own phone and radio keep their own
> copies until you delete them.
> Do not use this network for anything private.

Sources: OpenTAKServer 1.8.4's database models (`euds`, `eud_stats`,
`points`, `geochat`, `markers`, `data_packages`, `certificates`, and the
`user` table with Flask-Security's login tracking, `SECURITY_TRACKABLE =
True` in its `defaultconfig.py`); `ftx_replica.py` (the copy, every 5
minutes); nginx's access log, dnsmasq's leases and the system journal (hostapd
and dnsmasq); the LoRa gateway's `log()` lines in `test/bench/fml-lora-gw.py`,
which name sender, recipient and kind but never message text;
`ftx_recordings.py` (the live camera, only while recordings are on); the Operations log
(`ftx_operations_log.py`), which names who wrote to whom and each pin, never a message's
text, on the host only. If the
Program Owner, 2026-12-18: "Keep alive / stored on primary host for 30 days
after endex", so the record for the 2027-01-23 exercise is kept on the host
until 2027-02-22. This build does not delete it by itself: run the teardown
(DEPLOYMENT-GUIDE.md section 13) on the host on that day, and on the backup
node when the exercise ends. The readable copy that `ftx_record.py` writes at
ENDEX (`/root/ftx-record-<date>-<time>/`) holds positions and chat only, and
the host's teardown deletes it with the rest.

Before a node join, check both nodes run the same exercise build.
Earlier builds put approval tokens in request paths. Keep old proxy
and setup logs private and exclude them from exported evidence.
Changing versions does not invalidate previously issued credentials.

## 3. Administrator card: exercise day

### Before participants arrive

1. Power the TAK host first and wait until its status page shows **TAK server
   reachable** in green. **Clock confirmed** and the link to the other node stay red
   until a TAK phone and that node are there. Then power node 2 and any others. After
   a takeover, the host is the node that took over, not the one that started as host.
   Plug each node's Meshtastic radio in before power. A node's Wi-Fi appears about a
   minute before its pages open: if one does not open, wait a minute and try again.
2. The host sets its clock from the first TAK phone that connects. Check that the
   status page shows **Clock confirmed** within a few minutes. If not, use the setup
   page (**Clock**, "Set the clock from this phone"). Once three phones
   are connected the host keeps checking its own clock and the button goes
   (`DEPLOYMENT-GUIDE.md` section 6).
3. Disconnect the provisioning cable. Demonstrate HaLow, Alfa and LoRa
   using [nominal cases N1–N9](BEARER-ACCEPTANCE.md).
4. `http://status.ftx.lan/` on each node: every line green, once a TAK
   phone is connected and every node is on.
5. Two test phones on different nodes see each other and exchange a chat.
6. Leave the gateway radio connected. On `https://mule.local/setup/`, open **Set
   up radios by USB**. Plug in the team's radios, one at a time or through a USB
   hub, tick them and press **Set up**. Unplug each when the page says **Ready**.
   Confirm delivery separately.
7. Optional: your own TAK package. On the setup page, **Your own TAK package**,
   **Upload a package** (a `.zip` from ATAK or WinTAK, 50 MB at most). People
   who join are offered it with the layers. Import it on one test phone first.
8. Optional: places with notes in ATAK and WinTAK, under **Places** on the setup
   page. Off until you turn it on. Then each kind is its own package, as on iTAK,
   and a note stays on the phone until its author sends it. Try one phone first.
9. Optional: the TAK-style browser map, under **Radios**, **TAK-style map** on the
   setup page. Off until you turn it on. It changes only the map in browsers, when
   each is next opened or reloaded. Open it on one test phone first.

### After power loss or a battery swap

Use independent communications until the [O-11 recovery
checks](DEPLOYMENT-GUIDE.md#battery-swap-trial) pass. Confirm the active
host, time, last accepted changes and denied access before resuming.
If both nodes lost power, start the node that was host last, on its own, and
wait until its status page shows **TAK server reachable** in green before you power the other (BB-68).
Check a fresh position and chat. Record any repair or missing change.

### At enrollment

- Read out the Wi-Fi passphrase; show the radio QR code only to people who
  may join.
- Read the recording notice (section 2) before the first person enrolls.
- Callsigns: one per device, no repeats.
- OpenTAKServer's own pages are yours alone: on the setup page, **Open OpenTAKServer**.
  A participant who finds one is sent to the join page or the browser map.

### During

- **Name one person to watch the Operations page** (setup page, **Operations**). Quiet
  may only mean out of range: call that person by voice radio. "Not current since" means
  the page is old: use voice radio. It never says that everyone is accounted for; count
  people by voice against the paper roster. **Log** under it lists what happened
  (`DEPLOYMENT-GUIDE.md` section 10). *Simulated only.*
- Check reachability, interface presence and the expected driver
  separately. Investigate a mismatch before relying on that path.
  Confirm the peer and test delivery. Another path can hide a failure.
- **Remove someone:** confirm the account and select **Block** for all its
  devices. Verify the result and wait for the blocklist update. Select
  **Review disconnection** and warn participants on the fallback channel.
  **Cancel** keeps connections open. **Disconnect everyone now** interrupts
  native clients and the gateway. Verify denial and fresh traffic after
  allowed clients reconnect.
  Their radio still reaches the mesh until the channel key changes
  (`DEPLOYMENT-GUIDE.md` section 7).
- **Replace a lost phone:** keep the old account blocked. Verify the
  participant and issue a separate exercise account. Confirm the new
  device and an unaffected user can exchange fresh messages. Record
  whether the old credentials were actually tested.
- **Planned host shutdown or battery swap:** tell people TAK stops for about 2
  minutes. On the setup page, under **MULEs**, choose **Review handover**, then
  **Hand over now**. After about 5 minutes open the page again. Switch the old host
  off when the page says the standby holds the newest copy.
- **Setup page says "Too many attempts":** plug a laptop into the host's network
  port and open `https://169.254.77.N/setup/` (N is the host's number). The cable
  is not locked out by guesses from the Wi-Fi.
- Keep the provisioning cable disconnected for radio acceptance.
- **Backup node's status page shows "LoRa radio hears other radios" in red:** check
  its LoRa antenna and radio now. Until it hears again it may take over from a host
  that is still running. *Simulated only.*
- **The setup page names someone who fills the LoRa channel** (under **Radios**).
  Ask them to come back to the Wi-Fi, or to close iTAK and use the Meshtastic app
  alone while away. *Simulated only.*

### After

1. Write the readable record on the host with `ftx_record.py`. The
   record stays on the TAK host for 30 days after the exercise (Program
   Owner, 2026-12-18). Run teardown on the backup node now and on the host
   on day 30 (`DEPLOYMENT-GUIDE.md` section 13).
   Recordings of the live camera stay on the node that made them and are deleted
   there after 30 days. After a takeover some are on the backup node: its
   teardown deletes them, so download the ones the record needs first.
2. Preview and run teardown on each node when its day comes (section 13). Keep a node out
   of service if cleanup fails. Confirm the new setup network and check
   that the previous credentials fail before reuse.
3. Remind participants to clear their phones and radios.

## 4. Failure drills

Each drill is run once before the exercise and again on the day if time
allows. It checks that people know what to do, not only that the software
recovers; the owner tests in `VERIFICATION-AND-BACKLOG.md` section 6 check the
software. Record for each run the time of the inject, the time each step
happened and anything that did not, in a dated note; a run on the real nodes is
hardware evidence for `docs/evidence/` only with the configuration
`docs/evidence/README.md` asks for.

### D-1. The TAK host is lost (*simulated only*; owner test O-22)

- **Needs:** a Meshtastic radio on the host and on node 2, HaLow up for at
  least 10 minutes first so node 2 holds a fresh copy.
- **Inject:** pull the host's power, without the handover command.
- **Expected:** for about 3 minutes nothing changes and phones on the host's
  Wi-Fi show disconnected. Then node 2 restores its copy and restarts as the
  host, about a minute more, and up to a minute after that before it takes the
  host's address (it first checks that no other host answers, usually for about
  half that). Phones on node
  2's Wi-Fi reconnect by themselves with their certificates; people who were on
  the host's Wi-Fi reconnect once they are in range of node 2. Anything from the
  last 5 minutes before the cut is lost.
- **People:** participants carry on with the normal radio procedure while
  disconnected; the administrator announces when node 2 is the host.
- **Restore:** power the old host back on. Within a minute it finds node 2
  answering for the host's address over the mesh (or hears its heartbeat) and
  takes no address; about 2 minutes after power-on it saves what it held to
  `/var/lib/fml-ftx/split-<time>` and restarts as the standby (BB-37).
  Confirm a fresh pull from the new host before handing back.
  `cat /var/lib/fml-ftx/epoch` on each shows the takeover number.
- **Radio control:** before the cut, refuse one synthetic sender and keep
  another allowed. Verify the host and wait for a new export and pull.
  Check both senders again after takeover. Record results without radio IDs.
- **Check access:** confirm that a blocked test user stays denied and an
  allowed peer reconnects. If the copy is refused or access is uncertain,
  stay on the fallback plan. Do not reset takeover numbers.
- **Record:** time to takeover, time to the first phone reconnecting, any phone
  that needed re-enrolling (none should).

### D-2. Loss and return of radio paths (owner tests O-16 and O-17)

Begin after nominal acceptance. Keep the host powered. Use the recorded
interface mapping and approved bench controls. Restore the nominal state
between cases. Stop and record a failure if another authority starts.

1. Interrupt HaLow alone. Confirm Alfa carries native chat and map reads.
2. Interrupt Alfa alone. Repeat over HaLow. Check the surviving path's
   traffic counters in each case. Neither case calls for LoRa relay.
3. Interrupt both IP paths with LoRa still available. Record the time
   to fallback. With the latest refusal list on node 2, check that a
   refused sender is absent from its relay while an allowed peer reaches
   it. Distinguish direct reception on a radio from gateway relay.
   Test supported position and group chat traffic, then
   direct chat in both directions and exclusion of the other handset.
   Record Android, iPhone and screen-off observations separately.
   Use preloaded maps. Do not expect remote tiles, files or enrollment.
4. Restore one IP path, then the other. Verify normal service, standby
   gateway behavior and no duplicate relay. Log time to recovery.

Record missing radio, separation and host loss separately under D4–D8
of the [acceptance matrix](BEARER-ACCEPTANCE.md).

### D-3. The TAK server stops

- **Variant A, a hung server** (*simulated only*; owner test O-21): on the
  host, `sudo kill -STOP "$(pgrep -f 'ots-venv/bin/eud_handler --ssl')"`.
  **Expected:** phones stop updating; after about 90 seconds the host's
  self-repair restarts the stuck process, the status page shows "No TAK
  restarts in the last hour" red, and phones reconnect by themselves.
- **Variant B, the server down for a while:** on the host,
  `sudo systemctl stop eud_handler_ssl` for 15 minutes. Self-repair does not
  restart a service someone stopped. **Expected:** phones show disconnected.
  People with their own Meshtastic radio carry on over LoRa through the
  Meshtastic app's TAK server (positions and chat, section 1). Everyone else
  uses the normal radio procedure.
- **Restore:** variant A recovers by itself; variant B,
  `sudo systemctl start eud_handler_ssl`.
- **Record:** who could still pass a position, and how; how long until every
  phone was back.

## 5. Lost mule card

For the exercise lead and the administrator. *Not yet practiced.* The clean
start below is lab-tested on one node, not on a Pi.

**Decide before the exercise.** If a mule is lost: we stop using TAK / we carry
on and accept the risk. Who decides: ______ Backup: ______

### What a lost mule gives away

Its memory card is not encrypted. Someone who has it, and knows how, can read:

- everyone's positions, chat, pins and callsigns, up to when it was lost
- the Wi-Fi password and the mules' shared key
- on a host or a standby, also the administrator password and the key that
  signs every TAK account

With only two mules, one is the host and the other the standby, so **either one
gives away everything**. They could also follow the exercise while they are in
range.

### The first 10 minutes

1. **Check that it is lost.** Look at the other mule's status page. A flat
   battery or a hill looks the same. Send someone to where it was last seen.
2. **Not found in 10 minutes: treat it as lost.** Write down the time, the place
   and who had it: ______
3. **Tell everyone on the normal radio,** not on TAK: "A mule is lost. Do not
   send anything sensitive on TAK."
4. **Make the decision above.** If you stop, everyone closes TAK and turns off
   their Meshtastic radio.

**Remove a node** on the administrator page does not protect you. It frees the
number; the lost mule's passwords still work.

### To start clean on the mule you still have

Everyone has to join again, so allow time. How long is *not known yet*.

1. If the lost mule was the host, wait until the other one's status page says it
   is the host. That takes about 3 minutes, and both need their LoRa radio.
2. On its setup page open **A mule is lost**, then **Review starting again**. Write
   down the new Wi-Fi password it shows: the Wi-Fi goes off right after.
3. Choose a new administrator password and press **Start again now**. It saves the
   record on the mule first, and keeps the maps. Positions, chat, pins and accounts
   go. Copy the record off later (`DEPLOYMENT-GUIDE.md` section 13).
4. Join the new Wi-Fi and add the people again.
5. Everyone deletes the old server from their TAK app, joins the new Wi-Fi and
   gets a new file. Radios scan the new channel code and choose **Replace**.

### If you find it

- **Do not turn it on near the others.** It would try to rejoin, or act as host.
- Treat what was on it as seen by someone else, even if it looks untouched.
- Clear it before you use it again.

### Afterward

- Never use that exercise's passwords again, on anything.
- If the mule's own login is used anywhere else, change it there.
- Tell the Program Owner what was exposed and for how long.
