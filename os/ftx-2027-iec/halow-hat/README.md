# HaLow HAT on the node itself

**Status:** experimental and `UNVERIFIED`. The bundle builds in a laboratory;
nothing here has run on a Raspberry Pi, a HaLow card or a radio link.

This puts Wi-Fi HaLow on an FTX 2027 node with the Heltec HT-HC01P Raspberry Pi
HAT and its HC01P V2 card (Morse Micro MM6108 on the SPI bus). It is the HaLow
path for the exercise: on 2026-12-14 the Program Owner chose the HATs already
owned over buying HaLowLink 2 units. `install.sh` does not install it yet
(backlog B-13), and `--remove` puts the stock kernel back. Owner test O-15 is
the go or no-go; if it fails, the nodes fall back to LoRa between them
(`docs/experiments/ftx-2027-iec/VERIFICATION-AND-BACKLOG.md`).

HaLow appears as a standard mac80211 interface on the node and links by
802.11s, as the production design has it (`FML-ADR-062`, `FML-ADR-024`).

## Why a custom kernel

The MM6108 driver is out of tree, and it needs Morse Micro's patches inside the
kernel: mac80211 changes for 802.11ah and one in the core SPI code (Morse's
`rpi-linux` commit "spi: support control of SPI CS pin on initialisation").
Without that flag the driver warns `SPI_CONTROLLER_ENABLE_CS_GPIOD macro not
defined` and the chip's start-up command (CMD63) can fail. A container cannot
supply either, because it runs on the host's kernel.

## Files

| File | What it does |
| --- | --- |
| `build-bundle.sh` | On a build machine: fetches Morse release 1.17.9 at pinned commits, cross-compiles Morse's Raspberry Pi 4 kernel (6.12.21) and the driver, and packs them with the firmware, the overlay and the sources of `morse_cli` and Morse's `hostap` |
| `install-on-pi.sh` | On the Pi 4: installs the bundle beside the stock kernel, adds a marked block to `config.txt`, sets the driver's board file and country, and builds `morse_cli`, `wpa_supplicant_s1g` and `hostapd_s1g` natively. `--remove` undoes the boot change |
| `mm610x-spi-overlay.dts` | Morse's SPI overlay for its EKH01 evaluation HAT, whose pinout the HT-HC01P shares |
| `halow-mesh.conf.example` | An 802.11s mesh profile for the bench test |

Not in the repository: Morse's firmware (fetched by the build) and Heltec's board
file `bcf_HC01P-V2.bin` (download it from Heltec's HT-HC01P V2 page, under BCF,
or copy it from `/lib/firmware/morse/` on Heltec's OpenWrt image).

## Before transmitting

- **FCC:** Heltec's grant 2A2GJ-HT-HC01 names model HT-HC01 (903.5-926.5 MHz,
  antenna up to 2.5 dBi). Whether it covers the HC01P V2 card is not confirmed.
  Check the card's label for an FCC ID before the first transmission.
- **Channel:** the HaLow channel is not settled (`regions/us-915/profile.yml`,
  `halow.default_channel: TBD`, trade `TBR-RF-02`). Read the Meshtastic radios'
  LoRa frequency in the Meshtastic app and choose a HaLow channel from Morse's
  US table that does not overlap it. Use the same channel on both nodes.
- **Pins:** the HAT uses GPIO3 and GPIO7, so an I2C clock module on the standard
  pins cannot share the header.
- **Measurement record:** before any throughput or signal figure, record
  antenna, separation, orientation and transmit power
  (`docs/evidence/README.md`).

## Bench test (owner test O-15)

Each step is a go or no-go. Stop at the first no-go and send the output,
with the file `sudo python3 os/ftx-2027-iec/ftx_collect.py` prints on each node.

1. **Build** (any Linux PC with internet, about an hour):
   `os/ftx-2027-iec/halow-hat/build-bundle.sh ~/halow-build`
2. **Install on node A** (Pi 4, Raspberry Pi OS trixie, HAT fitted, antenna
   connected), with the country from the region profile, then reboot:

   ```sh
   sudo os/ftx-2027-iec/halow-hat/install-on-pi.sh \
     --bundle ~/halow-build/halow-hat-bundle-1.17.9.tar.gz \
     --bcf ~/bcf_HC01P-V2.bin --country US
   sudo reboot
   ```

3. **Driver loads.** Go if `uname -r` ends in `-v8-halow+`,
   `dmesg | grep -i morse` shows the firmware and board file loaded with no
   `CMD63` error, and `iw dev` lists a new interface (`wlan1`). If CMD63 fails,
   try once: `sudo modprobe -r morse; sleep 60; sudo modprobe morse` (a
   workaround reported on the Morse forum), and note whether it helped. For
   `cmd53` errors with `errno=-71`, power off and check that the HAT sits level
   and fully down on the header: Haven traced those, on another MM6108 HAT, to
   case standoffs lifting it (`docs/prior-art/haven.md`).

   **Still no-go: is it the HAT or our kernel?** Boot Heltec's own OpenWrt image
   for this HAT from a spare SD card on the same Pi. If the radio comes up
   there, the fault is in this bundle; if it fails there too, suspect the HAT,
   its seating or the Pi. This only finds the fault; the node goes back to its
   own card afterwards.
4. **Repeat steps 2 and 3 on node B.**
5. **Link.** On each node, copy `halow-mesh.conf.example` to
   `/etc/fml-ftx/halow-mesh.conf`, fill in the channel, operating class and a
   test passphrase (`chmod 600`), then:

   ```sh
   sudo wpa_supplicant_s1g -D nl80211 -i wlan1 -c /etc/fml-ftx/halow-mesh.conf -B
   sudo ip addr add 192.168.254.1/24 dev wlan1   # .2 on node B
   iw dev wlan1 station dump                      # shows the other node
   ping -c 20 192.168.254.2                       # from node A
   ```

   Go if the peer appears and the ping loses nothing.

   **Then compare widths.** Repeat this step at 1 MHz and at 2 MHz, changing
   the channel and operating class on both nodes to a row of Morse's US table
   for that width. Record throughput and signal for each, after the measurement
   record above. A narrower channel is expected to reach further and carry
   less; map tiles are the load most likely to suffer. Haven's scripts use
   1 MHz (`docs/prior-art/haven.md`). The result is evidence for the channel
   choice, which stays with `TBR-RF-02`.
6. **Mesh.** On each node: `sudo ip addr flush dev wlan1; sudo ip link set wlan1
   master bat0`. A node installed by `install.sh` has `bat0` in `br0` already,
   with the Ethernet port as a second path, so a cable between the nodes may
   stay in.
   Go if a phone on node B's Wi-Fi gets an address, opens
   `http://status.<domain>/` on node A, and enrolls with OpenTAKServer.
7. **Soak.** Leave positions and chat running for one hour. Go if nothing drops.
8. **Back out** at any time: `sudo os/ftx-2027-iec/halow-hat/install-on-pi.sh --remove`
   and reboot.

If steps 1 to 7 pass, steps 5 and 6 start at boot by themselves once
`halow.permitted` is true in the region profile and the host's setup page has
the channel and operating class (backlog B-13; built and simulated, not run on
a HAT).
