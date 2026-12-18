# FTX decisions, impacts and gaps

State on 2026-12-18 at `ftx-2027-iec` after #316. A summary of what the
other documents hold, for the Program Owner; each row names its source.
Nothing in the FTX build has run on a Pi, a real radio or a phone. The
one December run on real Pis was #315's database restore test.

## 1. Decisions still open

| Decision | Options | What it changes for January | When |
| --- | --- | --- | --- |
| HaLow path if the HATs fail O-15 | Six options in [VERIFICATION section 5](VERIFICATION-AND-BACKLOG.md#if-the-hats-fail-o-15-options-for-the-program-owner): LoRa only between nodes, the 5 GHz ALFA link, one node only, the HATs as separate bridges, fix forward, HaLowLink 2 | Whether node B's phones reach TAK, maps and enrollment at all, or only positions and chat over LoRa | Right after O-15 on the bench |
| Turn HaLow on in the region profile | `halow.permitted`, band and channel stay `TBD` in `regions/us-915/profile.yml` until someone confirms them; the FCC grant 2A2GJ-HT-HC01 names model HT-HC01, not HC01P V2 | Until set, HaLow never starts at boot and is started by hand after each restart | Before the rehearsal |
| 5 GHz mesh channel and power for the ALFA path (B-24) | `wifi.mesh_channel` and `mesh_max_eirp_dbm` are `TBD` (TBR-RF-01) | The ALFA link, which the exercise requires (2026-12-16), is left out of the render until a channel is set | Before bench case D2 |
| A reduced exercise if a path fails acceptance | Approve a two-path or one-node exercise, or hold the date ([BEARER-ACCEPTANCE](BEARER-ACCEPTANCE.md)) | All three paths are required; any failure needs your recorded approval | At the freeze, four days before the exercise |
| Keep the exercise record | Keep it (where, how long, who reads it) or not ([EXERCISE-CARDS section 2](EXERCISE-CARDS.md)) | The recording notice participants read must say which | Before the first person enrolls |
| A clock module for the host | Buy a DS3231, or set the time by hand each day ([guide section 6](DEPLOYMENT-GUIDE.md#6-set-the-clock-each-exercise-day)) | Without one, positions look stale after a power cut until someone sets the time | Before the rehearsal |
| Power | Wall power, or the USB-C power bank routine, which is unverified (O-11) | Runtime and recovery after a swap are unknown; low-battery handover (B-26) needs a battery that reports charge | Before the rehearsal |
| Revision 4 findings | V-01 to V-18 and the 18 revision 4 findings are kept open until the original list is available | Unknown items may still be open | When you can share the list |
| The exercise date | Fixes the rehearsal (seven days before) and the freeze (four days before) | Every "by when" above | Now |

## 2. Decisions made that carry risk

| Decision | Risk | Mitigation |
| --- | --- | --- |
| All three paths required (2026-12-16) | Any one failing on the bench blocks the full exercise | Decide the fallback options above before the bench |
| HaLow on the owned Heltec HATs, no HaLowLink 2 (2026-12-14) | The Morse kernel and driver have never run; SPI start-up failures are reported on Pi 4s; FCC coverage unclear | O-15 first; the fallback options |
| Automatic TAK host takeover, 3 minute defaults (2026-12-15) | Changes since the last copy are lost; a stale copy can restore revoked access; timers cannot stop two hosts during a split | Check the copy time on the setup page; reconcile access after a takeover (section 4 below) |
| Administrator-issued accounts with one shared Wi-Fi passphrase (2026-12-16) | Anyone with the passphrase reaches the portal and maps | Rotate the passphrase at teardown; keep it off shared screens |
| OpenTAKServer certificates last 10 years (its default) | Blocking an account does not revoke its certificate; a connected phone can keep receiving | Teardown rotates the CA; block, then restart the listener (B-9) |
| Maps pulled at setup over WAN (2026-12-14) | A node set up with no internet has no maps until it copies them | Set both nodes up where there is internet |
| Tag only after the Pi tests (2026-12-15) | The one-line install follows the moving branch until then | Record the commit on each node (bench checklist step 2) |
| Programs run directly on the Pi, the gateway from `test/` | Weaker isolation than the production design | Recorded departures in INITIAL-CAPABILITY section 3 |

## 3. Gaps

| Gap | How it hurts the exercise | Mitigation |
| --- | --- | --- |
| Nothing in the FTX build has run on a Pi (O-1) | Boot, services and radios on real hardware are unknown | The bench session ([BENCH-CHECKLIST](BENCH-CHECKLIST.md)) |
| HaLow driver and boot path never run (O-15, B-13) | HaLow may not form, or not come back after a restart | O-15; the fallback decision above |
| A client joins only over a cable (B-13 step 4) | Each node joins the host over a short Ethernet cable | Join both nodes before deployment |
| The join cable as a second path: fixed in simulation on 2026-12-18 (#316) | Unproven on hardware | Bearer acceptance D9 |
| The ALFA 5 GHz path (B-24) | Built in simulation; shutdown timeouts still open; no channel set | Channel decision above, then N3 and D2 |
| Radio firmware 2.7.26 role behaviour (O-3) | If wrong, the radio settings in the guide are wrong | O-3 on the bench |
| Real ATAK and iTAK phones (O-4, O-5) | Enrollment, maps and chat are proven only with synthetic clients and a browser | O-4 and O-5; phones' mobile data off |
| LoRa fallback and direct messages over LoRa (O-16 to O-19) | Unproven with real radios and apps | Owner tests after N4 |
| Two devices with one callsign | OpenTAKServer silently drops the second | Unique callsigns by procedure |
| After-action record | Only a raw database dump (`pg_dump`), not a readable positions and chat export | Take the dump before teardown; a readable export is not built |
| Teardown | Tested in a container on one host only | Run it on both Pis at the bench |
| Three or more nodes, any node as host (B-10, B-27) | Not built; moved past the FTX by revision 4 | Two-node exercise |

## 4. TAK host backup and restore (audit gap 1)

**Partly covered.** What is built and tested, all `SIMULATED` except the
last item:

- The host exports a copy every 5 minutes and node 2 pulls it:
  the database, the CA with its key, OpenTAKServer's settings, uploads,
  the account blocklist and refused radios (`os/ftx-2027-iec/ftx_replica.py`
  `export`, `pull`, `restore`, `promote`).
- Node 2 takes over automatically after 3 minutes of silence on both IP
  and LoRa, or by hand (`ftx_failover.py`, B-26).
- Tests: `test/unit/test_ftx_replica.py` in every hosted lint run;
  `replica-takeover-lab-2026-12-15.json` (two containers, 5 of 5);
  the [standby check][standby] (#267), in which a second OpenTAKServer
  accepted an existing participant and certificate.
- On two real Pi 4s (#315, 2026-12-18): the database restore, including
  interruptions, in a temporary test setup, not the installer.

What is not covered:

- **One copy, on node 2 only.** Lose both nodes, or node 2's card, and
  there is no other copy. Nothing writes a copy to USB or a laptop.
  Mitigation: before the exercise, take the database dump and a copy of
  `/var/lib/ots/ca` to encrypted storage ([guide section 13](DEPLOYMENT-GUIDE.md#13-after-the-exercise-lab-tested-on-one-node)
  has the dump command).
- **Changes since the last copy are lost**, with no measured bound.
- **A stale copy can restore revoked access.** Reconcile blocked
  accounts after any takeover.
- **Not run on hardware.** O-22 (takeover on the bench) and phones
  reconnecting to the new host are unproven.

[standby]: https://github.com/homelab-net/FML-MULE/actions/runs/49964425209/job/154007840500
