# FTX 2027 initial experimental capability

**Experimental track, branch `ftx-2027-iec`, not merged into `main`.** This is
the Program Owner's January 2027 winter disaster-response field exercise
prototype: an expandable, local-only communications and edge-services platform
built from upstream components with as little original software as possible.
It is not a production release and it does not replace any emergency or
life-safety communications.

## The deliverables

| Document | What it holds |
| --- | --- |
| [INITIAL-CAPABILITY.md](INITIAL-CAPABILITY.md) | Requirements, the experimental architecture, every departure from a production decision, and the upstream compatibility facts it rests on. |
| `os/ftx-2027-iec/`, `tools/ftx-mbtiles.py`, `test/ftx-2027-iec/` | The working prototype software: installer, configuration renderer, status page, map tool, LoRa gateway extensions and tests. |
| [DEPLOYMENT-GUIDE.md](DEPLOYMENT-GUIDE.md) | Administrator installation, radio settings, participant enrollment, offline maps and the supported Android and iOS workflows. |
| [EXERCISE-CARDS.md](EXERCISE-CARDS.md) | Participant and administrator cards for exercise day, the notice of what the network records, and three failure drills. |
| [DECISIONS-AND-GAPS.md](DECISIONS-AND-GAPS.md) | The decisions still open for the Program Owner, decisions made that carry risk, the gaps that remain, and how far TAK host backup and restore is covered. |
| [FINAL-SPRINT.md](FINAL-SPRINT.md) | The last build sprint before the exercise, approved 2026-12-30: what is built, in which order, what is left out, and the validation test. |
| [FINAL-SPRINT-HANDOFF.md](FINAL-SPRINT-HANDOFF.md) | For the session that builds it: evidence, limits, checks, and what it hands back for hardware tests. |
| [FINAL-SPRINT-RESULT.md](FINAL-SPRINT-RESULT.md) | What the sprint built, the checks and their results, the decisions for the Program Owner, and the steps for the local session. |
| [VALIDATION-TEST.md](VALIDATION-TEST.md) | The validation test of the final sprint on real equipment, parts A to G, steps V-1 onwards, and what each step covers. `test/ftx-2027-iec/validate.py` runs, watches and reports it. |
| [FRESH-CARD-REHEARSAL.md](FRESH-CARD-REHEARSAL.md) | A run for the desktop session: two blank Debian 13 virtual machines set up as MULEs from the one line, the area and its maps, ATAK in the emulator and synthetic phones, the Operations page, then the teardown. `SIMULATED` only. |
| [OPERATIONS-PICKUP.md](OPERATIONS-PICKUP.md) | Where the Operations branch stood when a cloud session handed it back to the desktop lab session on 2027-01-02, and what is left. |
| [FULL-DESIGN-GAPS.md](FULL-DESIGN-GAPS.md) | What the full design has and this track does not, read against the CONOPS on 2026-12-28, in a proposed order of work. |
| [BENCH-CHECKLIST.md](BENCH-CHECKLIST.md) | One page for the first real-hardware session: what to bring, the order of the tests, and what to send back after each. |
| [VOICE-BENCH.md](VOICE-BENCH.md) | Stretch goal: the first bench test of push-to-talk voice in ATAK, on one phone and a PC. |
| [TEAM-POINTS-BENCH.md](TEAM-POINTS-BENCH.md) | Stretch goal: what an iPhone does with points the whole team shares, and whether each person can hide them. |
| [CAPACITY-2026-12-27.md](CAPACITY-2026-12-27.md) | How many simulated people and viewers one node and each link carried, and proposed rules for pictures and video. |
| [TEAM-MARKER-DESIGN.md](TEAM-MARKER-DESIGN.md) | Design for review, not built: one LoRa marker for a whole team. |
| [FIND-A-RADIO-DESIGN.md](FIND-A-RADIO-DESIGN.md) | Design for review, not built: estimate where an unknown radio is and show the area in TAK. |
| [BENCH-BUGS-2026-12-18.md](BENCH-BUGS-2026-12-18.md) | Bugs found on the first Raspberry Pi host, with cause, fix and the proof wanted for each. |
| [BENCH-BUGS-2026-12-21.md](BENCH-BUGS-2026-12-21.md) | Bugs found while both nodes were wiped, set up again and used as people would, with severity, evidence, fix and retest. |
| [BUG-HUNT-2026-12-18.md](BUG-HUNT-2026-12-18.md) | Bugs found by setting up three virtual nodes from the installer, what passed, and what is not tested. |
| [VERIFICATION-AND-BACKLOG.md](VERIFICATION-AND-BACKLOG.md) | What was tested and how, unresolved defects, hardware requirements, owner-executed tests, the backlog and the continuation prompt. |

`lab-smoke-2026-12-14.json` is the recorded result of the final laboratory
run. Every result in this directory is `SIMULATED` unless it says otherwise.
The install first ran on a Raspberry Pi on 2026-12-18
([what was seen](VERIFICATION-AND-BACKLOG.md#first-run-on-a-raspberry-pi-2026-12-18));
nothing here has met a HaLow radio or a phone.
