# Evidence for TBR-RF-02

**Trade:** Sub-GHz coexistence controls

**Trade file:** `docs/trades/TBR-RF-02-sub-ghz-coexistence-controls.md`

**Priority:** 11 of 16 (SAD v0.31 section 30.2). **Function owner:** RF/Spectrum.
**Named owner:** Cameron Zobrist.

**Current contents:** the following artifacts. This trade remains `OPEN`;
an artifact's presence is not owner acceptance.

- [2026-08-30-sx1262-usb-modem-identified.md][artifact-1]
- [2026-10-16-lora-channel-rf-witness.md][artifact-2], with the three raw
  `rtl_power` captures and the transmit log it cites.
- [2026-12-20-halow-width-rate-control-sim.md][artifact-3], `SIMULATED`: what
  the HaLow driver's rate control does with channel width, read from source and
  run in user space against a link model, with its harness, shim, runner and
  results. No radio.
- [2026-12-25-lora-deafens-halow-bench.md][artifact-4]: LoRa on 919.875 MHz interrupts
  HaLow on 925 MHz on the bench, and on 902.875 MHz it did not. Counts of lost packets,
  not sensitivity.

[artifact-1]: 2026-08-30-sx1262-usb-modem-identified.md
[artifact-2]: 2026-10-16-lora-channel-rf-witness.md
[artifact-3]: 2026-12-20-halow-width-rate-control-sim.md
[artifact-4]: 2026-12-25-lora-deafens-halow-bench.md

The first two are complementary and neither is a coexistence result. The first
identifies a sub-GHz modem and transmitted nothing. The second measures the
operating channel of the other sub-GHz radio on this bench and establishes an
independent RF witness for it, with **no HaLow radio present**. The fourth is the
first with a HaLow radio beside a LoRa radio. It shows what LoRa does to HaLow, by
packets lost, with antennas and distances not recorded. The measurement this trade
turns on, LoRa receive sensitivity with HaLow idle and transmitting, has not been taken.

This directory exists before the work does, deliberately. The closure gate is
written in the trade file before evidence is gathered, so the result cannot be
graded against a standard invented after seeing it.

## What belongs here

Read the **Closure evidence** and **Closure gate** sections of the trade file
named above. Those sections are transcribed from the SAD and are authoritative;
this file does not restate them, so that the two cannot drift apart.

Every artifact follows the naming and recording rules in
`docs/evidence/README.md`:

- `YYYY-MM-DD-<what>-<node-or-configuration>.<ext>`
- Measurements record instrument, date, node, image build, configuration,
  ambient conditions, and who took them.
- Vendor datasheets go in `datasheets/` with a `.SOURCE.md` recording the
  URL, retrieval date, and document revision. Archive them when you cite them;
  vendors delete PDFs. SAD section 34 is the program's external source register.
- Nothing real: no deployment location, member identity, callsign, credential,
  or operational capture. Strip photograph metadata. See `SECURITY.md`.

**Requires hardware:** Requires the assembled enclosure and the final radio topology from `TBR-RF-03`.

## Closing

Evidence here is necessary and not sufficient. SAD section 30.2: a TBR closes
only when its listed evidence exists, **the named owner accepts the evidence**,
and the resulting architecture decision is entered into the persistent ADR
register.

Closing a trade whose named owner is still `TBD-SRR` is not possible, because
there is nobody to accept the evidence. This trade's owner was named on
2026-10-02, so that bar is cleared; it says nothing about whether the evidence
below meets the gate.
