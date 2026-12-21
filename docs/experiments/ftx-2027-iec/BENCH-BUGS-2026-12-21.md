# Bench bugs, 2026-12-21

Found while both nodes were taken from their current build to a clean setup and
run as participants and administrators would. It continues
[the first bench list](BENCH-BUGS-2026-12-18.md) from BB-64. These are bench
notes, not `HARDWARE-VERIFIED` evidence.

Severity: a **blocker** stops the exercise or loses people's data. A **serious**
bug costs a person or the administrator more than a few minutes, or misleads
them. A **minor** one is an annoyance.

| Done | ID | Severity | Bug |
| --- | --- | --- | --- |
| [ ] | BB-64 | Serious | A node's log is lost at every restart |
| [ ] | BB-65 | Serious | Phones wait longer than they need to for the new host after a takeover |
| [ ] | B-37 | Serious | A host whose start-up check fails leaves nobody serving |

A row is ticked once the fix has been retested on both nodes.

## BB-64: A node's log is lost at every restart

- **What the person saw:** nothing to read. The administrator asks why the last
  takeover took 8 minutes, and `journalctl` on both nodes begins at the last
  start.
- **Steps:** restart a node, then run `journalctl --list-boots`.
- **Evidence:** both nodes list one boot. Raspberry Pi OS ships
  `40-rpi-volatile-storage.conf` with `Storage=volatile`. A takeover and a
  step-down both end in a restart, so each erases its own record.
- **Fix:** `templates/journal.conf` keeps the log on the card, 200 MB at most.
  The end-of-exercise wipe already clears it.
- **Retest:** restart both nodes, then read the log from before the restart.

## BB-65: Phones wait longer than they need to for the new host

- **What the person saw:** no TAK server for 7 minutes 53 seconds after the host
  was lost (2026-12-20).
- **Evidence:** on pi-mule-2's start of 2026-12-21, the start-up check ran from
  26 s to 95 s after power-on. Its mesh radio joined at 39 s. A peer link formed
  within 1 s of both radios being on the mesh.
- **Cause:** the check asks for a full minute on every start. That minute is for
  a host that comes back unaware of another. A node that has just taken over got
  there only after 3 minutes of silence on both links.
- **Fix:** that one start asks for 15 s after its mesh radios have joined, and
  for a minute at most. Every other start keeps the full minute, and the
  3 minutes of silence are unchanged.
- **Retest:** three takeovers in a row, timed from the loss of the host to a
  phone's reconnection.

## B-37: A host whose start-up check fails leaves nobody serving

- **What the person would see:** no TAK server, and no takeover either.
- **Evidence:** read from the code on 2026-12-21, partly reproduced in the code
  hunt. The host took no address but its LoRa gateway still sent "up", so the
  standby waited.
- **Fix:** the start-up check marks the host as serving once it has passed, and
  the gateway says "up" only while that mark exists.
- **Retest:** make the check fail on the host, and see the standby take over.
