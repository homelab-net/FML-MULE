# Team points bench test (O-25)

A test of what iTAK does with a TAK channel and a shared mission. It decides how the
rest of B-45 is built: points a person adds should reach every phone with their
notes, and each person should be able to hide them. The server's half was run with
simulated phones; see
`docs/evidence/TBR-DATA-01/2026-12-22-places-download.md`.

## Before you start

- Use a lab TAK server nobody else uses, with no LoRa gateway connected.
- Use invented places only. Record no real place, name or location.
- Write down the iTAK and iOS versions, and the group memberships as they are now.

## Set up

1. In OpenTAKServer's groups, add every test account to `__ANON__`, in both
   directions, IN and OUT. **Do this first.** A person who is in another group and
   not in this one stops getting everyone else's pins.
2. Make a group named "Team points".
3. Add the iPhone's account to it as OUT only, and a separate sender's account as IN
   only.
4. Reconnect the phones.

## Tests

| # | Do | Record |
| --- | --- | --- |
| 1 | Open TAK Channels in iTAK | Is "Team points" listed apart from `__ANON__`, with its own switch? |
| 2 | Send a team point with a note | Does it appear? Is there an alert or a badge? |
| 3 | Send it again with another note | Does the same dot change? Is there an alert? |
| 4 | Turn "Team points" off | Does the point go? Do ordinary pins, positions and chat still work? |
| 5 | Turn it on and send the point again | Does it return? |
| 6 | Import a test layer. Send one of its places as a team point with the same ID | One dot or two? |
| 7 | Turn the channel off | **Is the layer's own copy still there?** |
| 8 | Turn the channel on, send the point again, turn the layer off | Is the dot hidden? |
| 9 | Have the server invite the iPhone to a mission | What appears? How many taps to join? |
| 10 | Have the server add a place to the mission. Edit its note without Send | Does the server receive it? |
| 11 | Drop a new pin and press Send | How many taps? Does it reach another phone? |
| 12 | Take a phone offline, share a pin, change its note, reconnect | Does the phone get the latest note without anyone sending it again? |

Afterwards, put the group memberships back.

## What the results decide

- **4 or 7 fails:** a channel is not the switch. Do not build it.
- **9 takes one tap and 10 works:** the node makes one team mission and edits share by
  themselves. Otherwise people press Send, and the node passes the point on.
- **2 and 3 show no alert:** the node sends a chat message when a point changes.
- **12 fails:** the catch-up already built does not work with iTAK; fix that first.

Put the results in `docs/evidence/TBR-DATA-01/` with the versions, and update O-25 and
B-45 in `VERIFICATION-AND-BACKLOG.md`.
