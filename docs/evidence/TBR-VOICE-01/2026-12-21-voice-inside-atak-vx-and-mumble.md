# Voice inside ATAK: the Vx plugin and a Mumble server

**Trade:** `TBR-VOICE-01`.
**Date:** 2026-12-21.
**Taken by:** Claude, for the Program Owner, on a cloud machine.
**Status of this artifact:** analysis from source and vendor documents,
`UNVERIFIED`. No phone, server or radio was run. It selects nothing and closes
nothing.

## The question

Can phone-to-phone voice sit inside TAK, the program's main user interface, and
can one sign-up cover both?

**Requirement (Program Owner, 2026-12-21):** voice is set up together with the
OpenTAKServer account when a person first makes it, and works without a second
login.

**Priority (Program Owner, 2026-12-21):** a stretch goal for January 2027, for
development and test. It is not part of the exercise's required capability, and
the exercise does not wait for it.

## How a person would use it

From the Vx user guide, version 1.7.8:

- The person opens Voice in ATAK, picks a mission and taps a channel.
- A push-to-talk button then floats on the screen, and stays there when ATAK is
  minimised. It turns green while they transmit. A volume key or a Bluetooth
  button can do the same job.
- While someone talks, their marker on the map is highlighted, and the button
  shows a red ring.
- A private call starts from the contact list or from a person's marker.
- If the server drops, Vx retries every 5 seconds and rejoins the channel.

Vx is an ATAK plugin, so Android only. An iPhone would need a separate Mumble
app beside iTAK; none was assessed. Vx can also use multicast with no server,
which was not assessed over the mesh.

## What exists for a single login

- OpenTAKServer 1.8.4 can check Mumble logins against its own accounts
  (`OTS_ENABLE_MUMBLE_AUTHENTICATION`, off by default), so there is one account
  and blocking it refuses later voice logins. It does not look at the client's
  certificate: it needs the password.
- It takes the account name from the callsign Vx sends, so the two must match.
- The FTX 2027 branch (`ftx-2027-iec`) already gives each person their own
  connection file when they join, and already adds map sources to the Android
  one. The voice settings could travel in the same file.

**Proposed shape:** joining makes the account, and the same connection file
carries the Mumble address and a voice credential for that person. They import
one file and type nothing more.

## What must be proved first

1. **The password.** The guide lists a Mumble password setting but says its own
   export leaves passwords out. Whether an imported file can set it is unknown.
   If not, the alternative is an authenticator that recognises the client
   certificate Vx makes for itself, which is new code.
2. **Certificate trust.** Vx refuses a server whose certificate Android does not
   trust. With this program's own CA, the guide has the CA installed on the
   phone. That is a setup step for each phone, though not a login.
3. **The plugin itself.** It must be installed and match the ATAK version.
4. **The Pi.** OpenTAKServer's Mumble support needs the `zeroc-ice` library,
   which had no arm64 wheel on PyPI for Python 3.11 or 3.13 on this date.
5. **The link.** Voice competes with TAK data on HaLow. Nothing is measured.

## Order of work for the stretch goal

Each step is a go or no-go. Stop at the first that fails.

1. **One Android phone and a Mumble server on a PC.** Find out whether an
   imported file can set the Vx password, and what the phone needs before it
   trusts the server. This decides the login design.
2. **The TAK host.** Run Mumble with OpenTAKServer's account check on a Pi 4.
3. **The join.** Put the voice settings in the Android connection file. Done
   when a new person joins once, imports one file and talks, typing no second
   login.
4. **Two phones on two nodes,** over the link the exercise uses, with TAK
   traffic running. Done when voice is understood and positions and chat still
   arrive. If they do not, voice stays off.

Steps 1 and 2 do not need HaLow. Step 4 does, so it follows owner test O-15.

## Decisions it touches

- `FML-ADR-067` and CONOPS section 45 keep linked radio voice out of the
  headset by any path but the operator's own radio. Phone voice does not break
  that while the two are kept apart. Joining a Mumble channel to the gateway
  radio would, and needs a decision first.
- This is a different job from the radio gateway `TBR-VOICE-01` selects. Whether
  phone voice becomes part of the production baseline is a later decision for
  the Program Owner; the stretch goal does not make it one.

## Sources

Retrieved 2026-12-21. The vendor guide is linked and not archived here.

- OpenTAKServer 1.8.4 from PyPI: `mumble/mumble_authenticator.py`,
  `mumble/mumble_ice_app.py`, `defaultconfig.py`.
- [OpenTAKServer Mumble page](https://docs.opentakserver.io/mumble.html).
- [Vx User Guide 1.7.8][vx], a copy hosted by a third party.
- [Falconclaw's Vx setup post][falcon], for Android only and for the plugin
  matching the ATAK version (a vendor's post).

[vx]: https://img1.wsimg.com/blobby/go/66e6b48a-1583-4765-8205-987b4083e1f3/Vx%20User%20Guide.pdf
[falcon]: https://www.falconclaw.eu/blogs/news/falconclaw-ptt-atak-vx-setup
