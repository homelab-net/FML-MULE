# FTX bench checklist

One page for the first real-hardware session. It orders steps that are
already written elsewhere; each line names where the detail is. Nothing
here is evidence. A result counts only once it is recorded as
[bearer acceptance](BEARER-ACCEPTANCE.md) and the
[owner tests](VERIFICATION-AND-BACKLOG.md#6-owner-executed-verification)
ask. Use fake names, callsigns and synthetic traffic only.

## Before the session

- [ ] Two Pi 4s, internet for the install, a keyboard and screen or serial
  console. The current cards are fine for the bench (Program Owner,
  2026-12-18); O-1 in full needs a fresh Raspberry Pi OS Lite (64-bit,
  trixie) card.
- [ ] Both Heltec HaLow HATs (fitted as of 2026-12-25), both Meshtastic radios (node A's and the
  RAK4631), both ALFA adapters, two phones (one ATAK, one iTAK).
- [ ] Both Meshtastic radios flashed to firmware 2.7.26
  ([guide section 7](DEPLOYMENT-GUIDE.md#7-meshtastic-radios)).
- [ ] The HaLow kernel bundle built on a PC, from this version: an older bundle lacks the
  driver fix and is refused
  ([halow-hat README](../../../os/ftx-2027-iec/halow-hat/README.md)).
- [ ] For every radio test, write down antenna, separation, orientation
  and transmit power **before** taking a reading
  ([evidence rules](../../evidence/README.md)).

## The session, in order

1. [ ] **O-1, install:** the one-line install on each Pi
   ([guide quick start](DEPLOYMENT-GUIDE.md#quick-start)). On each, with a
   phone: join the open `FERAL MULE - Set Up` Wi-Fi; the page offers only the Wi-Fi
   password; set it; the Wi-Fi comes back locked; join again. Then one host,
   one client; reboot with no internet; status page all green.
2. [ ] **Record the build:** `cat /opt/fml-ftx/repo/COMMIT` on each node.
3. [ ] **O-3, radios:** one radio through TAK_TRACKER then CLIENT role,
   watched by the other; the gateway finds its radio.
4. [ ] **O-15, HaLow:** the seven steps in the halow-hat README, cable
   removed for step 6, one-hour soak. This decides whether HaLow is in.
5. [ ] **Mesh address:** on both nodes,
   `sudo batctl meshif bat0 originators | head -1` names `bat0anchor` as
   `MainIF`.
6. [ ] **O-4 and O-5, phones:** enroll, positions, All Chat, direct
   message, maps, with no internet. Android runs on emulators with real ATAK
   (Program Owner, 2026-12-26); the iPhone is real.
   Then the browser trust check on the iPhone with cellular and the node's
   WAN off: does `https://ots.<domain>/browser-check.html` open with no
   certificate warning, and does Test location give a fix
   ([guide section 8](DEPLOYMENT-GUIDE.md#8-enroll-participants-lab-tested-with-synthetic-clients),
   "Browser trust characterization"). This is the phone trust and GPS
   check that nothing short of a phone can answer, so on Android it stays untested.
   Optional, and nothing waits for it: O-24, places on the map. First check that
   an import on one phone puts nothing on another. If it does, tick no kinds.
7. [ ] **Added 2026-12-18**, while both phones are enrolled (none of
   these has run on a Pi or with a phone):
   - **Wi-Fi password change:** with **Local CA trust** done on the host,
     change the password on its setup page. Both phones drop; within a few
     minutes the new one works on both nodes and the old one on neither
     ([guide section 4](DEPLOYMENT-GUIDE.md#4-install-each-node-with-internet-before-the-exercise)).
   - **Radio after a restart:** restart each node three times without
     touching its radio and note whether, and after how long, the gateway
     hears it. If one stays silent, try `ftx_radio.py power-cycle`
     ([guide section 12](DEPLOYMENT-GUIDE.md#12-troubleshooting)).
   - **Clock:** with internet off, press **Set the clock from this phone**
     on the setup page; the status page shows **Clock confirmed** green,
     and `chronyc tracking` on node 2 follows the host
     ([guide section 6](DEPLOYMENT-GUIDE.md#6-set-the-clock-each-exercise-day)).
     The three-phone path needs a third phone.
   - **Certificate life:** the host was set up with a lifetime picked on
     the setup page; on the host,
     `sudo openssl x509 -enddate -noout -in
     /var/lib/ots/ca/certs/<user>/<user>.pem` shows that many days.
   - **Disconnect review:** on the setup page, review then confirm
     disconnecting everyone; both phones drop and reconnect.
   - **Signed heartbeat:** `journalctl -u ftx-lora-gw` on node 2 shows the
     host's heartbeats accepted on the nodes' channel.
   - **Record:** after some chat,
     `sudo python3 /opt/fml-ftx/repo/os/ftx-2027-iec/ftx_record.py` on the
     host; open `tracks.kml` and `chat.csv` on a laptop
     ([guide section 13](DEPLOYMENT-GUIDE.md#13-after-the-exercise-lab-tested-on-one-node)).
8. [ ] **N1 to N9** in bearer acceptance, all paths up, before breaking
   anything.
9. [ ] **D1 to D9:** one fault at a time; check `MainIF` before and after
   D1, D2 and D9 (D9 is HaLow dropped with the join cable left in).
   Then, **added 2026-12-18**, with both phones connected to the host:
   `sudo systemctl restart rabbitmq-server` on the host. Within about a
   minute `journalctl -u ftx-heal` shows OpenTAKServer restarted, and each
   phone gets a new chat and the other phone's position without anyone
   touching it. The soak test found that without this repair the phones
   stay connected and receive nothing (*simulated only* so far).
10. [ ] **D8 and O-22, host loss**, last: it changes which node is host.
11. [ ] **Freeze kit, optional now, required by 2027-01-19:** on the host,
    `ftx_freeze.py kit --out /root/ftx-kit --debs --halow DIR` and
    `ftx_freeze.py sbom --out /root/ftx-sbom.json`
    ([guide section 4](DEPLOYMENT-GUIDE.md#at-the-freeze-the-offline-rebuild-kit-and-package-list)).

## After each test

- [ ] On every node:
  `sudo python3 /opt/fml-ftx/repo/os/ftx-2027-iec/ftx_collect.py --since 2h`.
  It writes one report in `/root` with secrets and callsigns removed.
- [ ] Send the report, the setup notes from step 1 of each radio test,
  and pass, fail or partial for each case. Failures are as useful as
  passes.
- [ ] Nothing is tagged until O-1, O-15 and O-3 to O-5 pass (B-29). O-4 may pass on
  emulators with real ATAK (Program Owner, 2026-12-26).
