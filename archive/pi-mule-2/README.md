# pi-mule-2 working-file archive

Snapshot of the loose bench files on prototype host `pi-mule-2` (Raspberry Pi 4
Model B, Debian 13 ARM64), taken 2026-12-11 before the host was reinstalled and
taken out of the MULE bench. These are working scripts, notes and configuration
from bench sessions. They are not part of the design record, are not maintained,
and do not close any trade.

The tracked checkout on the host (`source-3262390`, `main` at `4f90f27`) was
already on GitHub and is not repeated here.

## Left out under the publication rule

Kept only in the owner's encrypted offline backup (restic snapshots `ed9bcbc3`,
`89d944ba`, `8101635f`):

- Keys, certificates, CSRs, `.env` files and the `secrets/` and `state/`
  directories (OpenTAKServer CA and server keys, gateway keys, service passwords)
- T1000-E channel settings, which carry channel PSKs
- LoRa and EUD session records, radio pairing profiles, run results and
  operator status files
  (captured traffic, device identities)
- Logs, document tarballs, the TAK Server 5.8 package and build artifacts
- TAK Server Apache Ignite work cache

## Redacted in place

| Placeholder | Replaced |
| --- | --- |
| `<owner-email>` | Owner email address |
| `<n150-tailnet-host>`, `<tailnet>` | Tailscale host and tailnet names |
| `<n150-tailscale-ip>`, `<pc-tailscale-ip>` | Tailscale addresses |
| `<pi-mule-1-wlan-mac>` | Wi-Fi MAC address |
| `<rak4631-ble-address>` | RAK4631 BLE address |
| `!<node-id>` | Meshtastic node id |

Coordinates in the CoT test senders are public city-centre points, not a site.
`tools/validate-identifiers.py` passes against this tree.

## Contents

- `campaign/` - TAK server probe scripts from the October 2026 bench campaign
- `cocon-integration/` - COCON integration notes and field-test documents
- `fml-gw/` - LoRa gateway, EUD bridge and bench control scripts
- `mule-prototype/` - prototype deployment, recovery and radio session scripts
- `peer/` - TAK peer, partition and multicast test harnesses
- Top-level `cocon-mule-*.py` and `ts-setup-b.sh` - COCON field test drivers and
  the bench Tailscale setup script

## Edited in place

`mule-prototype/probe-rak-bootloader.py` cited a decision id that was never
filed; the docstring now says so instead of citing it.
