# Haven

**Read:** 2026-12-21 at commit `2345406a4298c4a861645ff228c4742e1662c025`
(2026-12-11). **Registry state:** `BASELINED`, not a completed intake.
**Direction:** use as reference and bench troubleshooting knowledge for the
HaLow link; do not adopt its image, its configuration or its TAK bridge.

Haven is Parallel's build-it-yourself HaLow mesh radio: a public repository of
documents and OpenWrt setup scripts, and a paid manual that was not read.
Nothing from it has been run by this program. Every figure below is upstream's
own and is not a MULE measurement.

## Fit

Haven 1 is close to the FTX 2027 node's radio layer: a Raspberry Pi 4, a Morse
Micro MM6108 on the SPI bus, 802.11s with SAE, and `batman-adv` above it. Its
HAT is the Seeed WM-WM6108; the exercise's is the Heltec HT-HC01P. Haven 2
moves to a Raspberry Pi 5 and an MM8108 on USB, and its own README calls it
experimental.

It differs where this program has already decided:

| Subject | Haven | This program |
| --- | --- | --- |
| Host | OpenWrt; OpenMANET on Haven 1 | Debian (`FML-ADR-022`), OpenMANET as reference (`FML-ADR-023`) |
| Routing | BATMAN-V | BATMAN-IV (`FML-ADR-053`) |
| TAK between nodes | A CoT bridge over Reticulum | OpenTAKServer (`FML-ADR-032`); Reticulum is not used (`reticulum.md`) |

## What to use

- **SPI failures.** Upstream reports `cmd53` failures with `errno=-71` on the
  Seeed HAT, caused by case standoffs lifting the HAT off the header, and
  recovers by reloading the driver. If that fails it calls for removing power,
  because "the chip reset GPIO is not wired in the device tree". The overlay in
  `os/ftx-2027-iec/halow-hat/` does declare a reset line, so that last step may
  not be needed here. These are not the `CMD63` start-up failures reported for
  the Heltec card, and the remedy may not carry over.
- **Channel width.** The setup scripts use channel 27 at 1 MHz (`HT10`).
  Upstream's documents disagree with them: the HaLow reference gives 2 MHz as
  the default, and the setup guide gives channel 28 at 8 MHz. Upstream claims
  1 MHz gains about 9 dB over 8 MHz, for a highest PHY rate of 3.3 Mb/s on the
  MM6108. The channel here stays `TBD` (`TBR-RF-02`).
- **Reroute time.** Upstream reports about 20 seconds to route around a silent
  node at default settings, a few seconds with the 802.11s parameter
  `mesh_plink_timeout` at 5, and healthy links dropping at 3. Its conditions
  are not stated. It is worth a trial once three nodes run on HaLow.
- **Range-test method.** `scripts/tools/halow_range_test.py` turns signal
  quality into an audible beep, so one person can walk a link. It reads OpenWrt
  tools and would need rewriting for Debian.
- **Mesh view.** The `parallel-toolchain` extension shows each node's
  neighbours, its route and a speed test on one page. It has no password, so
  it is an idea for the status page and not code to install.

## What not to use

- **The published default keys and passwords.** The scripts carry them as
  literals.
- **The setup command** that fetches a script from the moving `main` branch and
  runs it as root.
- **The BATMAN-V configuration**, which contradicts `FML-ADR-053`.

## Voice

The same extension has browser push-to-talk over WebRTC, which upstream limits
to "a handful of phones, not dozens". It is separate from TAK and needs its own
page open. It is noted for `TBR-VOICE-01` and selects nothing.

## License

The repository is MIT. Dependencies, the firmware images and the paid manual
are not covered by that and were not reviewed.

## Why the registry entry stays `BASELINED`

The registry checks each evaluation against one `verification_date`,
2026-09-13. An entry evaluated today would be dated after it, and moving the
date would claim that every other entry had been verified again. The full
intake record belongs to the next registry refresh.

## Sources

- [Pinned README][readme]
- [Pi 4 notes][pi4]
- [Troubleshooting runbook][runbook]
- [HaLow reference][halow]
- [Range optimization][range]
- [Gate setup script][gate]
- [Parallel Toolchain][toolchain]
- [Product page](https://buildwithparallel.com/products/haven)

[readme]: https://github.com/buildwithparallel/haven-manet-ip-mesh-radio/blob/2345406a4298c4a861645ff228c4742e1662c025/README.md
[pi4]: https://github.com/buildwithparallel/haven-manet-ip-mesh-radio/blob/2345406a4298c4a861645ff228c4742e1662c025/docs/reference/pi4-notes.md
[runbook]: https://github.com/buildwithparallel/haven-manet-ip-mesh-radio/blob/2345406a4298c4a861645ff228c4742e1662c025/docs/runbooks/troubleshooting.md
[halow]: https://github.com/buildwithparallel/haven-manet-ip-mesh-radio/blob/2345406a4298c4a861645ff228c4742e1662c025/docs/reference/halow-reference.md
[range]: https://github.com/buildwithparallel/haven-manet-ip-mesh-radio/blob/2345406a4298c4a861645ff228c4742e1662c025/docs/advanced/range-optimization.md
[gate]: https://github.com/buildwithparallel/haven-manet-ip-mesh-radio/blob/2345406a4298c4a861645ff228c4742e1662c025/scripts/node-setup/setup-haven-gate.sh
[toolchain]: https://github.com/buildwithparallel/haven-manet-ip-mesh-radio/blob/2345406a4298c4a861645ff228c4742e1662c025/extensions/parallel-toolchain/README.md
