# One LoRa marker for a team (B-48)

EXPERIMENTAL TRACK. Built 2026-12-28, off by default, unit tests and simulation only. The
Program Owner's idea, 2026-12-27: people on one
node's Wi-Fi are close to it, so over LoRa the node can say where "Fire Team 1" is instead of
sending each person.

**What it saves:** 16 people take 192 s between positions under the shared interval. One marker
could go every 60 s.

**What it costs:** someone reached only by LoRa sees the team, not its people. Without a person's
marker they cannot tap that person to send a direct message. The all-chat still reaches everyone.

## The two screens

First setup has one choice under **More options**: "Who shows on LoRa", everyone or one marker
for each node's team. The administrator page has the same choice under **Radios**, with the team's
name and the distance.

It is off until someone chooses it. It is one choice for the exercise: each node's team is the
people on that node's Wi-Fi, and the node adds its number to the name. A change takes effect
within a few seconds, with no restart.

## Rules

| Situation | What goes out over LoRa |
| --- | --- |
| Two or more people near the node | One marker, in the middle of them: "Fire Team 1 (6)" |
| One person near the node | That person's own marker |
| Someone on the Wi-Fi but far from the others | Their own marker, and the team's without them |
| Someone who left this node's Wi-Fi | Taken out of the count. The other node, or their own radio, now reports them |
| An emergency alert | Always at once, under the person's own name, with their exact position |
| Chat | Unchanged, under the person's own name |
| Nobody has a position | Nothing |
| The list of who is on which node is over 100 s old | Everyone's own marker |

**How far is far:** 30 m to leave, two readings in a row, and 20 m to come back (Program Owner,
2026-12-28; first 20 m, changed after the simulation). The administrator can pick 20, 30 or 50 m.

**Cool-down:** someone who has gone in or out stays there for 5 minutes (Program Owner, 2026-12-28;
the 5 minutes is a proposal). One exception: twice the distance, two readings in a row, always
gives a person their own marker, so nobody walks off unseen.

In the simulation, six people stand still for 30 minutes, and a run passes when nobody goes in or
out more than once (`test/ftx-2027-iec/team_marker_noise.py`, 160 runs for each cell, `SIMULATED`).
In brackets, the most changes one person had, with the cool-down and without it:

| Leave, back | 5 m off | 10 m off | 20 m off |
| --- | --- | --- | --- |
| 20 m, 12 m | 100 % (0, 0) | 33 % (4, 6) | 0 % (7, 22) |
| 30 m, 20 m | 100 % (0, 0) | 98 % (2, 2) | 5 % (6, 13) |
| 50 m, 35 m | 100 % (0, 0) | 100 % (0, 0) | 90 % (2, 2) |

## Where it is

- `test/bench/team_marker.py` holds the rule. `test/bench/fml-lora-gw.py` asks it for each position.
- `os/ftx-2027-iec/ftx_team.py` has both screens' choice and writes the file the gateway reads. The
  standby's copy of the host carries it.
- Who is on which node comes from `ftx_where.py`, which already measured it for the map.

## Question for the Program Owner

Is it wanted at the FTX, or after it?
