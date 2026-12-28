# One LoRa marker for a team (B-48): design for review

EXPERIMENTAL TRACK. Nothing here is built. The Program Owner's idea, 2026-12-27: people on one
node's Wi-Fi are close to it, so over LoRa the node can say where "Fire Team 1" is instead of
sending each person.

**What it saves:** 16 people take 192 s between positions under the shared interval. One marker
could go every 60 s.

**What it costs:** someone reached only by LoRa sees the team, not its people. Without a person's
marker they cannot tap that person to send a direct message. The all-chat still reaches everyone.

## The two screens

First setup, and "LoRa positions" on the administrator page, ask the same thing:

```text
Who shows on LoRa?
(o) Everyone, one marker each
( ) One marker for the team on this node
    Team name  [ Fire Team 1        ]
People on Wi-Fi or HaLow always see everyone.
[ Save ]
```

It is off until someone chooses it. It is set for each node, because a team is the people on one
node's Wi-Fi. A change takes effect at the next position, with no restart.

## Rules

| Situation | What goes out over LoRa |
| --- | --- |
| Two or more people near the node | One marker, in the middle of them: "Fire Team 1 (6)" |
| One person near the node | That person's own marker |
| Someone on the Wi-Fi but far from the others | Their own marker, and the team's without them |
| Someone who left this node's Wi-Fi | Taken out of the count. The other node, or their own radio, now reports them |
| An emergency alert | Always at once, under the person's own name, with their exact position |
| Chat | Unchanged, under the person's own name |
| Nobody has a position | The node's own position with the team's name, or nothing if it has none |

**How far is far:** the Program Owner named 20 m. Phone GPS is often off by 5 to 20 m, so at 20 m
people would jump in and out of the team marker while standing still. Proposed: 50 m to leave it
and 35 m to come back.

## Where it would go

- `test/bench/fml-lora-gw.py` picks what to send, where `pli_every` sets how often. The middle point
  comes from the positions it already has.
- `ftx_setup.py` and `ftx_render.py` hold the choice, as they do for the LoRa frequency.
- Tests: each row of the table, plus someone walking back and forth across the limit.

## Questions for the Program Owner

1. Is losing the tap-to-message on people over LoRa acceptable when this is on?
2. Is 50 m right, or should it be 20 m?
3. After the FTX, as listed, or before it?
