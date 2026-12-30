# What the full design has and this track does not

Read on 2026-12-28 against `docs/conops/FML-MULE-CONOPS-v1.2.txt`, sections 9
to 82, and the code under `os/ftx-2027-iec/`, `mule/` and `test/bench/`. The
Program Owner asked for it after finding that internet sharing, a decided
capability, was on no list for this track. It is a reading of the documents and
the code, not a test.

The backlog in [VERIFICATION-AND-BACKLOG](VERIFICATION-AND-BACKLOG.md) holds
what this track set out to build. The rows below were in no backlog row there.
None is planned for the exercise: new features stop on 2027-01-03.

## Gaps, in the proposed order of work

The order is a proposal, not a decision.

| Gap | CONOPS | Decided in | Today |
| --- | --- | --- | --- |
| G-1 Internet for phones on a node | 42 | `FML-ADR-068` | `templates/wan.network` gives the node itself internet over USB; nothing is forwarded. Owner test B-17 is open |
| G-2 Joining a hotspot or Starlink by Wi-Fi | 42 | `ftx_lend.py` | Built 2026-12-29 for setting up only: the node lends its mesh Wi-Fi adapter, so its fast link to other nodes is off meanwhile. Not for use during the exercise |
| G-3 One node's internet shared across the mesh | 42 | `FML-ADR-069`; `TBR-NET-04` open | `SIMULATED` on the bench only |
| G-4 Encrypted storage | 69 | `FML-ADR-043` | Not built |
| G-5 One Wi-Fi credential per person | 13 | `FML-ADR-038` | One shared passphrase; a TAK account each |
| G-6 Revoking a lost node | 69 | none | `ftx_setup.py` frees its number. The passwords it holds stay valid |
| G-7 Quick wipe | 70 | `FML-ADR-044` | `ftx_teardown.py` clears a node after the exercise |
| G-8 Message priority on the links | 40 | `TBR-RF-01` | Shown on the bench 2026-10-11; not in this track's code |
| G-9 Team lead and alternate roles | 7.2, 7.3 | `FML-ADR-037` | Participant and administrator only |
| G-10 Record of administrator actions | 18 | none | Not built |
| G-11 EMCON | 50.12 | `TBR-EMCON-01` open | Not built |
| G-12 Teams and remote phones over a WAN overlay | 43, 44 | `FML-ADR-082`, `FML-ADR-086` | Not built |
| G-13 Exercise data told apart from live data | 50.13 | none | Not built |
| G-14 Hand-off to an incident command | 47, 48 | none | `ftx_record.py` exports files; no report or procedure |
| G-15 Sensors and who may task them | 49 | `TBR-SENSE-01` open | Not built |
| G-16 Unit acceptance test | 74 | none | Not written |
| G-17 Radio compliance of the assembled node | 37 | none | Not assessed |

## What a lost node exposes

Storage is not encrypted. Every node holds the Wi-Fi passphrase and
`NODES_KEY` (B-40). The standby also holds the CA private key and the
administrator password. Until G-4 and G-6 exist, a lost node means that the
exercise's credentials and the records on that node are exposed, and that the
next set must be made new.
