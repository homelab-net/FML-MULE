# FTX decisions, impacts and gaps

State on 2026-12-18 at `ftx-2027-iec` after #316. A summary of what the
other documents hold, for the Program Owner; each row names its source.
Updated on 2026-12-27: the build has run on both Pi 4 nodes since 2026-12-21,
with HaLow, ALFA and LoRa between them since 2026-12-25 and one real iPhone since
2026-12-26. Rows not marked otherwise are as they stood on 2026-12-18.

**Program Owner, 2026-12-27:** about 20 people, on iPhone and Android, a few of them
with Meshtastic only. Batteries are ordered later. Password sign-in to the nodes stays
for now. The browser map is tested later.

## 1. Decided by the Program Owner on 2026-12-18

On the independent audit of 2026-12-18 (the "FTX recommendations audit").

| Decision | His words | What it sets |
| --- | --- | --- |
| Exercise date | "23 Jan" | Exercise 2027-01-23; rehearsal 2027-01-16 (seven days before); configuration freeze 2027-01-19 (four days before) |
| Fallback if HaLow fails | "Fine, but we should put serious testing in before failure" | The ALFA Wi-Fi link plus LoRa, only after a full O-15 and N2 effort on the HATs |
| HaLow FCC coverage | "Disagree. They are approved." | HaLow permitted for the FTX in `os/ftx-2027-iec/owner-decisions.yml`; the production profile stays `TBD` |
| Exercise record | "Keep alive / stored on primary host for 30 days after endex" | Kept on the TAK host until 2027-02-22, then deleted by the teardown; the backup node's copy goes at the end of the exercise, reading "on primary host" as the host only; the recording notice says so |
| Signed heartbeats on a nodes-only channel | "Heartbeat: yes" | Built 2026-12-18: the heartbeat goes on the nodes' own channel with a keyed hash and a counter; a forged, altered or replayed heartbeat is dropped (unit tests and the LoRa twin, `SIMULATED`). Before, one forged LoRa heartbeat could make the host step down |
| A third, USB copy of the host | "Good idea, scope creep for FTX" | Post-FTX backlog |
| Pinned TAK server packages, offline rebuild kit, package list at the freeze | "Yes" | Built: 206 TAK host packages pinned by version and hash at the lab's versions; `ftx_freeze.py` makes the kit and a CycloneDX package list (guide section 4). An offline install from the x86 kit matched the lab exactly (*simulated*). Left for the freeze: make the kit on a Pi with its Debian packages and rebuild one node from it |
| Certificate lifetime | "In setup wizard, we should give the admin the ability to set certificate life" | Built 2026-12-18: a choice on the host page, 1 month preselected; the CA, server and gateways keep 10 years, so "no expiration" means 10 years (guide section 8) |
| Readable after-action export | "Y" | Built: `ftx_record.py` writes positions and chat as CSV, tracks as KML and positions as GeoJSON into a root-only folder on the host, which the host's day-30 teardown deletes. Run on a lab database of synthetic data only (*simulated*) |
| Access point channels when nodes are in range | "Yes if that's the best" | Built 2026-12-18: on 2.4 GHz the host keeps channel 6, node 2 takes 1, node 3 takes 11, then round again; phones find the same network on any of them. A node that takes over as host moves to 6. Unit tests only; a phone walking between two nodes is a bench check |
| ALFA link band and channel | "I think we baseline 2.4 over 5 for the mule to mule mesh" (2026-12-22), then, shown the bench result, "Yes keep it at 5 GHz" (2026-12-25) | Channel 36 (5180 MHz), in `owner-decisions.yml`, as on 2026-12-18. No node ran the 2.4 GHz mesh in between. 2.4 GHz is compared again on the outdoor range walk (O-26) |
| Cable between nodes | "if they are connected via physical LAN or Ethernet that is the path that should be used" (2026-12-22) | Each mesh radio has a batman-adv hop penalty and the cable none; HaLow's is the larger since 2026-12-25, so the ALFA link is used before it (`ftx_mesh.py`, `FML-ADR-092`). `SIMULATED` |
| What may cross HaLow | "limit file transfers over 50 Mb to 2.4 or wired Ethernet"; pins and places allowed (2026-12-22) | `FML-ADR-092`: maps never; another file over 50 MB waits; uploads are capped at 50 MB |
| Clock | "For time we should have a mesh sync or leverage the accurate clocks on EUDs" | No clock modules bought. Built: the other nodes already follow the host over the mesh; the host now takes network time, else the administrator's phone from the setup page, else three TAK phones whose clocks agree within 2 s (`ftx_clock.py`). Since 2026-12-22 ("Can we have the mules auto fix their time") one or two phones also set it, once after a start and only forward. Otherwise nothing changes and the status page shows the clock unconfirmed. Tested against fakes and real chrony (*simulated*); no phone has set a host's clock yet |
| Cards for the bench | "Install on the current cards" | The bench installs on the Pis' current cards; O-1 from a fresh image stays open |
| Reviving a hung radio | Asked for "the manual radio power-cycle command" | Built 2026-12-18: `ftx_radio.py power-cycle`, by hand only; nothing cuts USB power on its own |
| Setup Wi-Fi and its password | "On first providing / pull the AP comes up open. Admin joins and sets password" and "they should be able to change the password" | Built 2026-12-18: a new node's access point is open and its page takes only a Wi-Fi password; once set, setup goes on over WPA2 and the administrator can change it on the host's setup page. Replaces the passphrase the installer generated |
| SSH to the nodes | "SSH with the device credentials is acceptable over any means" (2026-12-19) | Built 2026-12-19: each node's Ethernet port also holds 169.254.77.N, N the node number, so a laptop cabled to it reaches `ssh USER@169.254.77.N` with the node's own login and no address set, while the port still carries the mesh (`admin-cable.sh`, `mesh-hwsim.sh`, `SIMULATED`). Over the exercise Wi-Fi and the mesh nothing blocks SSH to a node's own address; that path is not tested. Anyone who has the Wi-Fi password can reach the login prompt, so the device password matters |
| Whole map files | "I do think we should give people the option to download the 20 GB of map files from the MULE though via Ethernet connection only" (2026-12-22) | Built, `SIMULATED`: `http://169.254.77.N/` on the node's Ethernet port; refused to people on Wi-Fi, still open to the other nodes |
| Android phones for tests | "Keep using the sims for android" (2026-12-26) | O-4 runs on emulators with real ATAK, and the release tag (B-29) does not wait for a real Android phone. Results stay `SIMULATED` |
| Places on the map | "It should download the list and tiers ticked by the admin at set up, put them as layers someone can turn on or off" (2026-12-22); chosen the same day: stop at the 100 mile square, no exercise task, government and volunteer data | Built, `SIMULATED` (B-45). A January stretch goal: every kind stays unticked unless O-24 passes by the rehearsal |

## 2. Decisions still open

**Encryption (raised by the Program Owner, 2026-12-21).** Sign-up, the setup page,
the browser map and TAK are encrypted between the phone and the TAK host. The
Program Owner then chose https from the first page, with one browser warning a
person accepts, and that is built. `http://go.<domain>` only sends the phone there.
The window a phone opens by itself, map tiles and status stay on http; they carry
no password or code. It is not end to end: the TAK host reads every position and
message, which is how TAK servers work, and the standby keeps a copy. Two ways
further:

- **A certificate phones already trust**, on a domain the program owns: no
  browser warning at all. It must be renewed over the internet before the exercise
  and put on both nodes. Recommended after the FTX.
- **End to end encryption** needs another app than ATAK or iTAK with a TAK server.
  Not recommended for the FTX.

| Decision | Options | What it changes for January | When |
| --- | --- | --- | --- |
| ~~HaLow channel and operating class~~ | Settled on the bench: channel 46, operating class 2 (924 to 926 MHz), on both nodes since 2026-12-25 | HaLow starts at boot. LoRa stays on 906.875 MHz, clear of it (B-47) | Done |
| ~~Live video or pictures~~ | One phone camera at a time while the ALFA link is up, off until the administrator turns it on (Program Owner, 2026-12-29; limits from [CAPACITY-2026-12-27](CAPACITY-2026-12-27.md)). Recordings, off until turned on (Program Owner, 2026-12-30) | Built (B-51, B-90), `SIMULATED` | Done |
| A reduced exercise if a path fails acceptance | Approve the ALFA plus LoRa fallback above, a one-node exercise, or hold the date ([BEARER-ACCEPTANCE](BEARER-ACCEPTANCE.md)) | All three paths are required; any failure needs your recorded approval | By the freeze, 2027-01-19 |
| Power | Batteries, ordered later (Program Owner, 2026-12-27). The USB-C power bank routine is unverified (O-11), and both nodes ran short of power on the bench | Runtime and recovery after a swap are unknown; low-battery handover (B-26) needs a battery that reports charge | By the rehearsal, 2027-01-16 |
| Revision 4 findings | V-01 to V-18 and the 18 revision 4 findings are kept open until the original list is available | Unknown items may still be open | When you can share the list |

## 3. Decisions made that carry risk

| Decision | Risk | Mitigation |
| --- | --- | --- |
| All three paths required (2026-12-16) | Any one failing on the bench blocks the full exercise | Decide the fallback options above before the bench |
| HaLow on the owned Heltec HATs, no HaLowLink 2 (2026-12-14), permitted on the Program Owner's call (2026-12-18) | The Morse kernel and driver first ran on 2026-12-25, after a fix for SPI start-up failures; LoRa on 919.875 MHz interrupts HaLow (B-47); the audit read the FCC grant as naming another model | O-15 first, with serious testing before the ALFA plus LoRa fallback |
| Automatic TAK host takeover, 3 minute defaults (2026-12-15) | Changes since the last copy are lost; a stale copy can restore revoked access; timers cannot stop two hosts during a split | Check the copy time on the setup page; reconcile access after a takeover (section 4 below) |
| Administrator-issued accounts with one shared Wi-Fi passphrase (2026-12-16) | Anyone with the passphrase reaches the portal and maps | Rotate the passphrase at teardown; keep it off shared screens |
| A new node's access point is open until its password is set (2026-12-18) | Anyone in range can set the password first, or watch the node's first page; `GAP-09E` calls an open access point a defect for the production design | The page accepts only a password while open, and only once; provision with the node in front of you; every later secret is typed after WPA2 is on; the renderer refuses an open access point outside setup mode |
| Blocking an account does not revoke its certificate | A connected phone can keep receiving until its certificate expires | A short lifetime on the host page (section 1); teardown rotates the CA; block, then restart the listener (B-9) |
| Maps pulled at setup over WAN (2026-12-14) | A node set up with no internet has no maps until it copies them | Set both nodes up where there is internet |
| Tag only after the Pi tests (2026-12-15) | The one-line install follows the moving branch until then | Record the commit on each node (bench checklist step 2) |
| Programs run directly on the Pi, the gateway from `test/` | Weaker isolation than the production design | Recorded departures in INITIAL-CAPABILITY section 3 |

## 4. Gaps

| Gap | How it hurts the exercise | Mitigation |
| --- | --- | --- |
| O-1 is only partly done: one Pi installed and restarted into setup mode on 2026-12-18, before the open setup Wi-Fi was built; no node has been made host or client | Services under a real role, and the open Wi-Fi with a phone, are unknown on hardware | The bench session ([BENCH-CHECKLIST](BENCH-CHECKLIST.md)) |
| A RAK4631 gateway radio went silent on USB after the Pi restarted (2026-12-18, firmware 2.7.15; after the update to 2.7.26 it was silent, restarted itself 90 s after the Pi started, then answered, in three of three restarts) | A node has no LoRa for about the first 90 s after a restart | `ftx_radio.py power-cycle`, by hand; repeat restarts on 2.7.26 at the bench (O-21) |
| HaLow driver and boot path ran on two bench nodes from 2026-12-25; no real phone, range or enclosure test yet (O-15, B-13) | HaLow may not form, or not come back after a restart | O-15; the fallback decision above |
| A client joins by radio only in simulation (B-13 step 4) | The join code has not met a real HaLow HAT or ALFA adapter | Join by cable; O-15 and bearer acceptance test the radio join |
| The join cable as a second path: fixed in simulation on 2026-12-18 (#316) | Unproven on hardware | Bearer acceptance D9 |
| The ALFA Wi-Fi path (B-24) | Runs between the two nodes on channel 36 since 2026-12-25, a few feet apart. Range is unknown | N3 and D2; the range walk, by 2027-01-09 |
| Radio firmware 2.7.26 role behaviour (O-3) | If wrong, the radio settings in the guide are wrong | O-3 on the bench |
| A real Android phone | Wi-Fi and GPS on a real phone, mobile data drawing it off the Wi-Fi, and battery saving are untested. O-4 runs on emulators by the Program Owner's choice (2026-12-26) | A check at a rehearsal if someone brings one |
| A real iPhone with iTAK (O-5) | Joining, offline maps and chat are only partly tried | O-5; mobile data off |
| LoRa fallback and direct messages over LoRa (O-16 to O-19) | Unproven with real radios and apps | Owner tests after N4 |
| Two devices with one callsign | OpenTAKServer silently drops the second | Unique callsigns by procedure |
| After-action record | The readable export has not been run on an exercise database or on a Pi; chat export is untested against real messages because the lab database holds no chat | Run `ftx_record.py` on the bench host after a short exercise with chat (bench week) |
| Teardown | Tested in a container on one host only | Run it on both Pis at the bench |
| Three or more nodes, any node as host (B-10, B-27) | Not built; moved past the FTX by revision 4 | Two-node exercise |

## 5. TAK host backup and restore (audit gap 1)

**Partly covered.** What is built and tested, all `SIMULATED` except the
last item:

- The host exports a copy every 5 minutes, and at once after someone joins, a block or
  unblock; node 2 checks for a new one every 30 seconds and pulls it:
  the database, the CA with its key, OpenTAKServer's settings, uploads,
  the account blocklist and refused radios (`os/ftx-2027-iec/ftx_replica.py`
  `export`, `pull`, `restore`, `promote`).
- Node 2 takes over automatically after 3 minutes of silence on both IP
  and LoRa, or by hand (`ftx_failover.py`, B-26).
- A takeover from a copy older than the host's latest block shows red on
  the new host's status page, because each heartbeat names the host's
  blocklist (2026-12-18).
- Tests: `test/unit/test_ftx_replica.py` in every hosted lint run;
  `replica-takeover-lab-2026-12-15.json` (two containers, 5 of 5);
  the [standby check][standby] (#267), in which a second OpenTAKServer
  accepted an existing participant and certificate.
- On two real Pi 4s (#315, 2026-12-18): the database restore, including
  interruptions, in a temporary test setup, not the installer.

What is not covered:

- **One copy, on node 2 only.** Lose both nodes, or node 2's card, and
  there is no other copy. Nothing writes a copy to USB or a laptop; the
  Program Owner put that on the post-FTX backlog on 2026-12-18.
  Mitigation: before the exercise, take the database dump and a copy of
  `/var/lib/ots/ca` to encrypted storage ([guide section 13](DEPLOYMENT-GUIDE.md#13-after-the-exercise-lab-tested-on-one-node)
  has the dump command).
- **Changes since the last copy are lost**, with no measured bound.
- **A stale copy can restore revoked access.** Reconcile blocked
  accounts after any takeover.
- **Not run on hardware.** O-22 (takeover on the bench) and phones
  reconnecting to the new host are unproven.

[standby]: https://github.com/homelab-net/FML-MULE/actions/runs/49964425209/job/154007840500
