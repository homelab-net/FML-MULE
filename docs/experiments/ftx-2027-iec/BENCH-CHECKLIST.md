# FTX bench checklist

One page for the first real-hardware session. It orders steps that are
already written elsewhere; each line names where the detail is. Nothing
here is evidence. A result counts only once it is recorded as
[bearer acceptance](BEARER-ACCEPTANCE.md) and the
[owner tests](VERIFICATION-AND-BACKLOG.md#6-owner-executed-verification)
ask. Use fake names, callsigns and synthetic traffic only.

## Before the session

- [ ] Two Pi 4s with fresh Raspberry Pi OS Lite (64-bit, trixie) cards,
  internet for the install, a keyboard and screen or serial console.
- [ ] Both Heltec HaLow HATs, both Meshtastic radios (node A's and the
  RAK4631), both ALFA adapters, two phones (one ATAK, one iTAK).
- [ ] Both Meshtastic radios flashed to firmware 2.7.26
  ([guide section 7](DEPLOYMENT-GUIDE.md#7-meshtastic-radios)).
- [ ] The HaLow kernel bundle built on a PC
  ([halow-hat README](../../../os/ftx-2027-iec/halow-hat/README.md)).
- [ ] For every radio test, write down antenna, separation, orientation
  and transmit power **before** taking a reading
  ([evidence rules](../../evidence/README.md)).

## The session, in order

1. [ ] **O-1, install:** the one-line install on each Pi
   ([guide quick start](DEPLOYMENT-GUIDE.md#quick-start)); one host, one
   client; reboot with no internet; status page all green.
2. [ ] **Record the build:** `cat /opt/fml-ftx/repo/COMMIT` on each node.
3. [ ] **O-3, radios:** one radio through TAK_TRACKER then CLIENT role,
   watched by the other; the gateway finds its radio.
4. [ ] **O-15, HaLow:** the seven steps in the halow-hat README, cable
   removed for step 6, one-hour soak. This decides whether HaLow is in.
5. [ ] **Mesh address:** on both nodes,
   `sudo batctl meshif bat0 originators | head -1` names `bat0anchor` as
   `MainIF`.
6. [ ] **O-4 and O-5, phones:** enroll, positions, All Chat, direct
   message, maps, with no internet.
7. [ ] **N1 to N9** in bearer acceptance, all paths up, before breaking
   anything.
8. [ ] **D1 to D9:** one fault at a time; check `MainIF` before and after
   D1, D2 and D9 (D9 is HaLow dropped with the join cable left in).
9. [ ] **D8 and O-22, host loss**, last: it changes which node is host.

## After each test

- [ ] On every node:
  `sudo python3 /opt/fml-ftx/repo/os/ftx-2027-iec/ftx_collect.py --since 2h`.
  It writes one report in `/root` with secrets and callsigns removed.
- [ ] Send the report, the setup notes from step 1 of each radio test,
  and pass, fail or partial for each case. Failures are as useful as
  passes.
- [ ] Nothing is tagged until O-1, O-15 and O-3 to O-5 pass (B-29).
