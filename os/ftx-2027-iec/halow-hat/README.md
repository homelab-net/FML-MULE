# HaLow HAT on the node itself

**Status:** experimental. On 2026-12-25 it ran on two Raspberry Pi 4s with the
HATs fitted: the card starts after a restart and the two nodes linked by 802.11s
(bench test steps 1 to 5). The same day a simulated phone joined TAK over HaLow alone
(step 6) and the one-hour soak was run (step 7), with the results below. Owner test
O-15 stays open until a real phone has done step 6. Range and throughput are not
measured.

This puts Wi-Fi HaLow on an FTX 2027 node with the Heltec HT-HC01P Raspberry Pi
HAT and its HC01P V2 card (Morse Micro MM6108 on the SPI bus). It is the HaLow
path for the exercise: on 2026-12-14 the Program Owner chose the HATs already
owned over buying HaLowLink 2 units. `install.sh` installs it from
[a folder of files](#the-folder-for-installsh) (backlog B-13; not yet run on a fresh Pi),
and `--remove` puts the stock kernel back. Owner test O-15 is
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
| `install-on-pi.sh` | On the Pi 4: installs the bundle beside the stock kernel, adds a marked block to `config.txt`, sets the driver's board file and country, and builds `morse_cli`, `wpa_supplicant_s1g` and `hostapd_s1g` natively. It changes the boot files last, so without internet it stops with the stock kernel still in use. `--remove` undoes the boot change |
| `patches/` | Fixes to Morse's driver that `build-bundle.sh` applies, each with its reason and origin. See [Card start failures](#card-start-failures) |
| `mm610x-spi-overlay.dts` | Morse's SPI overlay for its EKH01 evaluation HAT, whose pinout the HT-HC01P shares |
| `halow-mesh.conf.example` | An 802.11s mesh profile for the bench test |

Not in the repository: Morse's firmware (fetched by the build) and Heltec's board
file `bcf_HC01P-V2.bin` (download it from
<https://resource.heltec.cn/download/HT-HC01P_V2/BCF/driver_1_15_3>; on 2026-12-18 it
was 1,113 bytes, SHA-256 starting `cfff9880cae774b6`; a V1 card needs the other file,
`bcf_HC0P.bin`; Heltec names driver 1.15.3 and this bundle has 1.17.9, so the first
start shows whether they match; or copy it from `/lib/firmware/morse/` on Heltec's
OpenWrt image).

## The folder for install.sh

With this folder, a node gets HaLow in the one install and needs no internet for it.
Make it once, after the first Pi was set up by hand (bench test step 2):

| File | From |
| --- | --- |
| `halow-hat-bundle-1.17.9.tar.gz` | `build-bundle.sh` |
| `halow-programs.tar.gz` | written beside the bundle by step 2 on that first Pi |
| `bcf_HC01P-V2.bin` | Heltec, as above |
| `SHA256SUMS` | `sha256sum *.tar.gz bcf_*.bin > SHA256SUMS`, run in the folder |

```sh
sudo FML_FTX_HALOW=/media/usb/halow os/ftx-2027-iec/install.sh --standard
```

`install.sh` checks the folder before it changes anything, and refuses one with a file
missing, changed or not in the list, or a bundle from before the driver fix. It installs HaLow
last, with the region profile's country. If that fails, the node is installed and starts on
the stock kernel, also when it had HaLow before, and the last line says so. Run it again to
get HaLow back. The list shows damage,
not who made the files: keep the folder with the kit. Do not publish it, because it holds
Morse's and Heltec's files (B-13).

On a node installed already, run this instead, in the repository:

```sh
sudo os/ftx-2027-iec/halow-hat/install-on-pi.sh --folder DIR --country US
```

## Card start failures

Seen on 2026-12-25 on a Pi 4 with an HC01P V2 card: release 1.17.9 as Morse
ships it failed to load the card's firmware, at random, with
`morse_spi_find_data_ack failed` and `ret:-71`. The driver sent the next command
before the chip had finished the last write. Counts are starts that gave a HaLow
interface, with the Pi's clock held at full speed:

| SPI clock | As shipped | With `patches/0001-spi-wait-for-chip-ready.patch` |
| --- | --- | --- |
| 20 MHz | 0 of 5 | 10 of 10 |
| 25 MHz | 1 of 4 | 10 of 10 |
| 50 MHz (the overlay's value) | not run in this comparison | 0 of 5 |

So the bundle needs the patch and a lower clock, and the installer sets
`spi_clock_speed=20000000` in `/etc/modprobe.d/fml-ftx-halow.conf`. A longer
`spi_inter_block_delay_bytes` alone did not cure it. A bundle whose `BUNDLE` file
has no `driver_patches` line was built before this and needs building again.

## Largest packet

The card carries at most 1,518 bytes after the Ethernet header. The driver accepts
a larger MTU (it reports a maximum of 2304), then drops each larger packet, and
only the kernel log says so: `morse_pageset_write Data larger than pagesize:
[1634:1632]`. The mesh needs 1,524 for a full packet, so at MTU 1560 small pings
pass while web pages and SSH hang. The rendered setup gives HaLow 1500 and
batman-adv splits the larger packets. Measured on 2026-12-25 between the two
nodes: at 1560, 0 of 40 pings of 1,472 bytes arrived; at 1500, 60 of 60.

## Before transmitting

- **FCC:** Heltec's grant 2A2GJ-HT-HC01 names model HT-HC01 (903.5-926.5 MHz,
  antenna up to 2.5 dBi, 20 cm from people). The test report behind it,
  issued 2026-05-22, lists HT-HC01P among its models, and Heltec keeps both with its
  HT-HC01P V2 files. Neither names V2, so check that the card's label
  reads `2A2GJ-HT-HC01` before the first transmission.
- **Card and antennas:** the cards on the bench are marked V2 (Program Owner, 2026-12-18).
  The antennas were fitted by 2026-12-25 (Program Owner).
- **Channel:** the region file has no default yet (`regions/us-915/profile.yml`,
  `halow.default_channel: TBD`, trade `TBR-RF-02`). Read the Meshtastic radios' LoRa frequency
  in the Meshtastic app and choose a HaLow channel from Morse's US table that does not overlap
  it. Use the same channel on both nodes. Decided by the Program Owner, 2026-12-18: channel 46,
  operating class 2 (2 MHz at 925.0 MHz). The report tested 2 MHz up to that frequency. Not
  overlapping is not enough: on 2026-12-25 LoRa on 919.875 MHz, 4 MHz below this channel,
  interrupted HaLow for up to 22 s at a time, and on 902.875 MHz it did not
  (`docs/evidence/TBR-RF-02/2026-12-25-lora-deafens-halow-bench.md`). 2 MHz is provisional
  until step 9 below: it keeps about 3 dB more mesh reach than 4 MHz and twice the strong-link
  speed of 1 MHz, as far as source and simulation tell
  (`docs/evidence/TBR-RF-02/2026-12-20-halow-width-rate-control-sim.md`).
- **Pins:** the HAT uses GPIO3 and GPIO7, so an I2C clock module on the standard
  pins cannot share the header. Heltec's HT-HC01PHAT V1.0 schematic gives the same
  pins as the overlay here: reset 5, wake 3, busy 7, interrupt 25, SPI 8 to 11.
- **Power:** the HAT runs from the Pi's 5 V pins. Check
  `vcgencmd get_throttled` before and after fitting it: `0x0` is good.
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
   `CMD63` error, and `iw dev` lists a new interface: `halow0` on a node that
   `install.sh` set up, or else `wlan1` (then use that name below). If CMD63 fails,
   try once: `sudo modprobe -r morse; sleep 60; sudo modprobe morse` (a
   workaround reported on the Morse forum), and note whether it helped.
4. **Repeat steps 2 and 3 on node B.** If it has no internet, copy
   `halow-programs.tar.gz`, which step 2 wrote beside the bundle on node A, and add
   `--programs ~/halow-programs.tar.gz`.
5. **Link.** On each node, copy `halow-mesh.conf.example` to
   `/etc/fml-ftx/halow-mesh.conf`, fill in the channel, operating class and a
   test passphrase (`chmod 600`), then:

   ```sh
   sudo wpa_supplicant_s1g -D nl80211 -i halow0 -c /etc/fml-ftx/halow-mesh.conf -B
   sudo ip addr add 192.168.254.1/24 dev halow0  # .2 on node B
   iw dev halow0 station dump                     # shows the other node
   ping -c 20 192.168.254.2                       # from node A
   ```

   Go if the peer appears and the ping loses nothing.
6. **Mesh.** On each node: `sudo ip addr flush dev halow0; sudo ip link set halow0 mtu 1500
   master bat0`. Not 1560: see [Largest packet](#largest-packet). A node installed by
   `install.sh` has `bat0` in `br0` already, with `bat0anchor` as its primary; `sudo batctl
   meshif bat0 originators | head -1` should name it as `MainIF`. Remove any cable between the
   nodes for this step, so the ping proves HaLow alone. Go if a phone on node B's Wi-Fi gets an
   address, opens `http://status.<domain>/` on node A, and enrolls with OpenTAKServer.
7. **Soak.** Leave positions and chat running for one hour, with the LoRa radios on.
   Go if nothing drops. On 2026-12-25, with 5 simulated people: failed with LoRa on
   919.875 MHz, passed with LoRa silent, and passed with LoRa on 902.875 MHz.
8. **Back out** at any time: `sudo os/ftx-2027-iec/halow-hat/install-on-pi.sh --remove`
   and reboot.
9. **Channel width, by cable** (after step 6; needs the parts below). This
   decides whether 2 MHz stays the FTX width and whether the driver's options
   change how far the mesh reaches. Source reading and a simulation of the
   driver's rate control suggest unicast steps down to 1 MHz by itself on a
   weak link, but broadcast, which batman-adv uses to find neighbours, stays
   at the full width (`docs/evidence/TBR-RF-02/2026-12-20-halow-width-rate-control-sim.md`,
   `SIMULATED`). Nothing has measured it.
   - **Parts:** two SMA cables, fixed 30 dB attenuators to make at least 60 dB,
     and a step attenuator of at least 60 dB in 1 dB steps, all rated to 1 GHz
     and 1 W. **Never join the two cards with less than 60 dB between them:**
     27 dBm into the other receiver can damage it. Antennas off, both nodes'
     antenna ports to the cable chain. Record each part's rated loss.
   - **For each width,** 1, 2 (the provisional choice) and 4 MHz, with channel
     and operating class from Morse's US table as for channel 46, on channels
     the card's FCC report covers (check it first; it covered 2 MHz up to
     925 MHz): set the channel on both nodes, start at 60 dB fixed plus 0 dB
     stepped, and add 2 dB a minute. At each step record:
     `iw dev halow0 station dump` (signal, tx bitrate), `sudo batctl meshif bat0
     neighbors` and `originators` (whether batman-adv still lists the peer, and
     its TQ), `ping -c 30 -i 0.2` loss across bat0, and the driver's rate-control
     table, `sudo cat /sys/kernel/debug/ieee80211/phy*/morse/mmrc_table`, which
     shows width and MCS per peer (`mmrc_table_csv` and `mesh_stats` beside it
     too).
     Stop two steps after the peer leaves `station dump`.
   - **Then the same sweep without batman-adv,** for each width: on both nodes
     `sudo systemctl stop ftx-mesh.timer`, which would put the radio back within 10 s, take
     `halow0` out of `bat0` (`sudo ip link set halow0 nomaster`), give it the addresses of step 5, and
     at each step record `station dump` and ping loss to the other node's `halow0`
     address. A ping across `bat0` stops with batman-adv's route, so it cannot show how
     far unicast reaches. Afterwards `sudo ip addr flush dev halow0` and `sudo systemctl start
     ftx-mesh.timer`; the timer puts `halow0` back in `bat0`.
   - **Go** if, at the provisional 2 MHz, the count of successful sends at 1 MHz in
     the rate table grows from one step to the next before the link drops. The table
     lists 1 MHz from the start, so an entry with no count shows nothing. Record for
     each width the attenuation at which batman-adv drops the neighbour, from the first
     sweep, and at which unicast ping drops, from the second; the gap between them
     is the range the broadcast rate costs.
   - **Then at 2 MHz only,** repeat with each driver option, one at a time, in
     `/etc/modprobe.d/fml-ftx-halow.conf` after `country=US` and a reload:
     `enable_mcast_rate_control=1`, then `mcs10_mode=2`. Go if either moves the
     batman-adv drop point closer to the unicast one. Remove them afterwards.
   - **TAK near the edge:** at 2 dB before the batman-adv drop point, run the
     bench's simulated phones (positions and chat) for 10 minutes. Record
     delivered fraction and delay.
   - **LoRa beside HaLow:** antennas back on, both nodes' LoRa and HaLow
     radios as mounted in the case, send 30 Meshtastic messages between the
     LoRa radios with HaLow idle and then with `iperf3` loading HaLow. Record
     how many arrive each time.

If steps 1 to 7 pass, steps 5 and 6 start at boot by themselves once
HaLow is permitted (the Program Owner's FTX decision in
`os/ftx-2027-iec/owner-decisions.yml`) and the host's setup page has
the channel and operating class (backlog B-13; built and simulated, not run on
a HAT).
