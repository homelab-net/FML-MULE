# FTX 2027 deployment guide

**Status:** experimental. Exercise-day cards, the recording notice and the
failure drills are in [EXERCISE-CARDS.md](EXERCISE-CARDS.md). Every step below
was either run in the x86 lab (marked *lab-tested*) or comes from upstream
documentation and has not yet been done on the real hardware (marked *untested*). Nothing here is
`HARDWARE-VERIFIED`. The prototype supplements, and does not replace,
established emergency or life-safety communications.

Keep the deployment's real name, location, Wi-Fi passphrase, participant names,
callsigns and radio keys out of this repository. Copy the example files to a
folder outside the checkout and edit the copies there.

## Quick start

On each node, a fresh Raspberry Pi OS Lite (64-bit, trixie) or Debian 13
image with internet, run this one line:

```sh
curl -fsSL https://raw.githubusercontent.com/homelab-net/FML-MULE/ftx-2027-iec/os/ftx-2027-iec/bootstrap.sh | sudo sh
```

It installs git, downloads this branch to `/opt/fml-ftx/src`, installs
everything either role needs, and restarts the node in setup mode. Everything
after that happens on the setup page (section 4). Running the same line again
on a node updates it: on a node already set up, its settings are kept. The
install from files and the laptop steps in sections 2 and 3 are the older path,
kept as an alternative.

HaLow between the nodes is the Heltec HT-HC01P HAT on each Pi, the hardware
already owned (Program Owner, 2026-12-14: no HaLowLink 2). The one line does
not set the HAT up. `install.sh` does when it is given the HaLow files
(section 5, step 2; not yet run on a fresh Pi).

*Lab-tested:* the line ran twice in a clean Ubuntu 24.04 container (`--lab`,
no restart), and the second run kept the setup Wi-Fi. On 2026-12-18 it ran on
one Raspberry Pi 4 with Debian 13, on a card already in use, and restarted into
setup mode; a fresh image and the steps after that are owner test O-1.

## 1. What you need

| Item | Each node | Notes |
| --- | --- | --- |
| Raspberry Pi 4 or 5, 4 GB minimum | 1 | The authority needs 8 GB to be comfortable: the lab used about 1.3 GB of memory with everything running. |
| microSD or SSD, 32 GB or more | 1 | The setup page pulls a 50 mile square: satellite and topographic to zoom 16, the closest its source has (BB-89; about 1.5 GB measured on one area), with the topographic map also covering a 100 mile square round it to zoom 13 for finding the way outside the area (an estimated 30 to 80 MB more). The page estimates the size from sample tiles before it starts; no real pull has been measured yet (owner test B-17). |
| Official 5 V 3 A supply (Pi 4) | 1 | Commercial power for this exercise. The HaLow HAT draws from the Pi, so use the official supply, not a phone charger. |
| Heltec HT-HC01P HAT with its HC01P V2 HaLow card and antenna | 1 | Already owned. A Pi 4: the HAT kernel is built for the Pi 4 only (section 5). Owner test O-15 is the go or no-go. |
| Meshtastic radio with USB | 1 | For the gateway. Same firmware as every other radio. The access node's radio is only for the LoRa fallback between the nodes (section 7); without it, set no `lora_device` in its node file. |
| A Linux PC with internet | 1 for the team | For flashing the cards and building the HAT kernel bundle once (about an hour, section 5). Maps are pulled by the setup page, not the PC. |

An Intel N150-class mini PC running Debian 13 can stand in for either node for
pre-exercise testing, without pulling the rack Pis; the installer supports
Debian 13 on x86_64 for that reason.

## 2. Prepare the deployment files (on the laptop)

Only for the alternative install from files. The standard install (Quick
start) writes these files from the setup page.

1. Copy `os/ftx-2027-iec/examples/deployment.yml` and the two files in
   `examples/nodes/` to a private folder.
2. In `deployment.yml` set the `domain` (not `local` or `.local`), the
   `lan.prefix` (a /22 or larger that no participant's home network uses), the
   `wifi.ssid` (1 to 32 bytes, printable, on one line), the Meshtastic
   `channel_name` you will give the radios (up to 11 letters, digits, `_` or
   `-`, not starting with `-`), and the maps. Keep `region: us-915` in the
   United States.
3. In each node file set `name`, `role` (one `authority`, the rest `access`),
   `index` (1 for the authority, then 2, 3 and so on), `address` (the authority
   uses `lan.authority_address`), the Wi-Fi interface (`wlan0`), the uplink
   interface (`halow0`, the HAT's HaLow interface; `eth0` only for an Ethernet
   bench link) and, where the node has a radio, `lora_device`. Interface names
   are lowercase letters and digits. No fixed address may fall in a node's DHCP
   range (`.10` to `.250` of the /24 at the node's index inside the prefix):
   keep them in the first /24, as the examples do.
4. Check the files before going further (*lab-tested*). With `--secrets` the
   check also reads the secrets file, as the render does:

   ```sh
   python3 os/ftx-2027-iec/ftx_render.py check --deployment PRIVATE/deployment.yml \
     --node PRIVATE/mule-a.yml --maps-dir PRIVATE/maps
   ```

## 3. Build the offline maps (on the laptop, with internet)

Only for the alternative install from files. On the standard path the host's
setup page pulls the maps for the area you pick (section 4).

`tools/ftx-mbtiles.py` downloads from USGS The National Map, which is public
domain. It refuses Esri and OpenStreetMap tile servers by not offering them, and
refuses any other source unless you state the permission you hold.

```sh
# Size first. Bounding box is west,south,east,north in decimal degrees.
# A negative longitude must be written with "=", as shown.
python3 tools/ftx-mbtiles.py estimate --bbox=-98.50,39.10,-98.30,39.25 --zooms 10-16

python3 tools/ftx-mbtiles.py build maps/usgs-imagery.mbtiles --source usgs-imagery \
  --bbox=-98.50,39.10,-98.30,39.25 --zooms 10-16 --name "Exercise imagery"
python3 tools/ftx-mbtiles.py build maps/usgs-topo.mbtiles --source usgs-topo \
  --bbox=-98.50,39.10,-98.30,39.25 --zooms 10-16 --name "Exercise topo"
python3 tools/ftx-mbtiles.py validate maps/usgs-imagery.mbtiles
```

The box above is an arbitrary public example, not an exercise area. A build can
be stopped and resumed; it waits between requests to be polite to USGS. For closer satellite in the
places that matter, `tools/ftx-map-plan.py` and `tools/ftx-map-photos.py` add zooms 17
to 19 from public domain aerial photos, up to a size you set. The setup page does zooms
17 and 18 by itself after its own maps (**Sharper pictures**, section 8). The file
name before `.mbtiles` must equal the map's `id` in `deployment.yml`, and the
installer refuses a file whose format or zoom range disagrees with the
deployment file.

## 4. Install each node (with internet, before the exercise)

Start from a fresh Raspberry Pi OS Lite (64-bit, trixie) or Debian 13 image with
SSH enabled.

### The standard install and the one setup page (*partly lab-tested; in progress*)

Every node gets the same install, with no file to write: the one line in the
Quick start, which runs `os/ftx-2027-iec/install.sh --standard` from its copy
of the branch. It installs the software for either role and puts the node in
setup mode. The
last lines it prints name the node's setup Wi-Fi, `FERAL MULE - Set Up` and four
letters or digits.
The Wi-Fi appears about a minute before the page opens. If the page does not
open at once, wait a minute and try again.
**That Wi-Fi is open** (Program Owner, 2026-12-18). Join it from a phone or
laptop, open `https://mule.local/setup/`, accept the certificate warning, and
set the Wi-Fi password (12 to 63 characters). The page offers nothing else until
that is done. The Wi-Fi restarts locked: join again with the password and open
the page again. Do this at once, with the node in front of you: until then
anyone in range can set the password before you. If the node refuses your
password or is already locked when you arrive, someone else set it; install
that node again from a fresh image.
In setup mode the page answers only on that setup Wi-Fi, never on the HaLow
side. The first setup is three steps, each on its own page: the Wi-Fi password
(step 1), **What will this MULE do?** (step 2), then the host's details or the
join code (step 3). The pages say **main MULE** for the TAK host and
**backup MULE** for the standby. Step 2 offers these choices:

1. **Start a new exercise**, on the first node. Its page, **Name the exercise**,
   asks for the exercise name, the Wi-Fi name participants will see, the
   administrator password twice, and the LoRa radio frequency: the public
   Meshtastic mesh's, so other people's radios can relay your packets (they
   cannot read them), or the exercise's own. The HaLow channel and the certificate life
   are under **More options**. Then press **Start the exercise**.
   The Wi-Fi keeps the password you set. A Meshtastic channel key is made for
   you, and radios are set to it (section 7).
   The node configures itself with no internet
   and restarts. The administrator password is also the TAK administrator's
   (step 8). It must differ from the Wi-Fi password: everyone in the exercise
   gets that one, and this one controls the host. The page refuses the same
   password for both, here and when the Wi-Fi password is changed later.
   Plug the node's Meshtastic radio into a USB port first: it is found and
   set to the exercise's channel during this step (*simulated only*).
2. **Approve the designated standby first.** The first approved node
   receives access to a backup containing the CA private key and the
   administrator password. Protect this node like the host.
   Before approval, complete **Local CA trust** in section 8. Verify
   the host serves a certificate for `ots.<domain>` on port 443.
   Without it, the standby cannot refresh its copy.
   Choose **Join by cable** on each client once it can reach the host
   (section 5): the page shows a six-digit code. On the host's setup page
   (`https://mule.local/setup/`, signed in), the waiting nodes are listed by
   address with no code under **Needs you**; type the code from the new node's
   screen and press **Approve**. The new node then fetches the deployment and its secrets from
   the host, configures itself and restarts on the same Wi-Fi. The host takes
   join requests only from the HaLow side, one waiting request per address.
   Use the same build on both nodes before requesting a code. A new
   client sends its approval token in the authorization header. The host
   rejects the older URL form. Do not retry with an older client or put a
   token in a browser. Treat earlier setup and proxy logs as sensitive.
   The host saves the assignment before exposing the approved bundle.
   If saving reports a storage error, stop enrollment. Check the current
   assignment after storage recovery before retrying. A failed directory
   flush can leave the replacement visible on disk despite the error.
   The host discards waiting codes it sees outside the approval window
   (`JOIN_REQUEST_S` in `ftx_setup.py`), including requests dated in its future.
   If the client returns to setup, check the host clock and choose **Join a
   TAK host** again. Use the new code. This does not revoke an approved node.

**Over the cable instead:** an administrator with SSH access can do this step
without the open Wi-Fi. While a node is in setup mode its Ethernet port is an
ordinary network port, so `ssh -L 9443:10.78.0.1:443 USER@NODE` from a laptop on
the same network opens the page at `https://localhost:9443/setup/`. Once the node
is a host or client that port becomes the node-to-node link and this stops
working; use the node's Wi-Fi.

**SSH to a set-up node by cable:** plug a laptop into the node's Ethernet port
and run `ssh USER@169.254.77.N`, where N is the node's number (1 for the TAK
host, 2 for the standby) and USER the login set when the card was imaged. The
laptop needs no address set: one that gets no DHCP answer takes a 169.254
address by itself (Windows and macOS by default; on Linux set the connection's
IPv4 method to link-local). The port still carries the mesh, so unplug the
other node's cable only if HaLow is up. Over the exercise Wi-Fi, `ssh
USER@<node address>` also works, for anyone with the Wi-Fi password and the
login (Program Owner, 2026-12-19: "SSH with the device credentials is
acceptable over any means"). `SIMULATED`; not yet on a Pi.

**Locked out of the setup page:** 10 wrong passwords from one phone lock that phone
for 15 minutes, and 50 from all addresses together lock everyone. The cable is
the way back in (B-39, *simulated only*): plug a laptop into the TAK host's
Ethernet port as above and open `https://169.254.77.N/setup/` there. A sign-in by
cable is held only to its own limit of 10, so guesses from the Wi-Fi cannot lock
it out. The browser warns that the certificate is for `ots.<domain>`: this one
time, from the cable, continue. The page says this when it locks a phone. A phone
on the Wi-Fi cannot pass for the cable: the node's answer to such an address
leaves by the port, and the Wi-Fi's bridge rule drops such an address.

**WPA3:** the links between MULEs, Wi-Fi and HaLow, are WPA3 only. The phones' Wi-Fi
offers WPA3 and WPA2 together, with one password, where its radio can host WPA3. A
Raspberry Pi's own radio cannot, so there it is WPA2: use a long password. To see which
one a MULE uses: `journalctl -u ftx-hostapd | grep "Wi-Fi for phones"`.

**Changing the Wi-Fi password later:** sign in to the host's setup page, open
**More** at the bottom and use **Wi-Fi password**. Everyone drops off until
they enter the new one. Each other node asks the host for it once a minute
over HTTPS and then restarts its own Wi-Fi; this needs **Local CA trust**
(section 8) done on the host, and a node out of the host's reach keeps the old
password until it is back (*simulated only*).

What is tested: the host's configure step ran offline on the lab node and the
administrator password changed to the chosen one; the host and client pages
and a two-node join run end to end in unit tests. On one Pi 4 the install, the
restart, the setup Wi-Fi and its page (read on the node and over the cable)
worked on 2026-12-18, with the generated passphrase used before the open Wi-Fi.
Not tested: the open Wi-Fi and setting its password on a node, a phone,
`--standard` from a fresh image, and a client reaching the host over real HaLow
(backlog B-16).

**By cable or by radio.** A client in setup mode asks the host over its
Ethernet port (`eth0` on a Pi, else the one step 2 names),
speaking batman-adv on it because the host's port is a
mesh link, or over its mesh radio. For the cable, join each client over a short
Ethernet cable between the two Pis. The cable is not a loop for batman-adv, but
do not count on it as a backup path until the bench has shown it carries
traffic when HaLow drops (see section 5).

For the radio (*simulated only*), the host's page shows a **Join code** under
**MULEs**: the mesh ID, the mesh passphrase and, where the exercise has HaLow,
its channel and operating class. On a new node whose mesh radio is found
(a HaLow HAT, or a second Wi-Fi adapter that can link nodes), step 2 offers **Join by radio**;
type the code there. The node joins the host's 802.11s mesh with it, takes a
join address on `bat0`, and asks for approval as over the cable. The code lets
a node onto the exercise network as the Wi-Fi password lets a phone on, so
show it only to people setting up nodes; each node still needs your approval.
An exercise set up before join codes (2026-12-19) has none: join by cable.

Join and backup requests go directly to the configured host. They do
not follow redirects. If a request fails, check the cable, the node
versions and the host address before starting a new request.

A client in setup mode reaches the host at 10.77.0.1 over that port
without checking the host's certificate, because it has none to check against
yet. The code typed on the host is what stops a stranger's node joining: a
request someone else made carries a code only their screen shows. Anyone who
could put a fake host on that cable during setup could hand a client a wrong
configuration, so set nodes up on a cable you control.

### If power fails during setup

Use the same updated build on both nodes. Reinstall the rendered units
before testing recovery. With the new path watcher, a node still in setup
mode can finish writing its configuration on boot. Wait for the chosen
Wi-Fi and confirm the node role and address before admitting participants.
Do not submit a second configuration during recovery.

If setup reports failure or stays unavailable after a restart, isolate the
node. Keep the other node available for independent checks. A maintainer
checks storage, the setup service and the last confirmed role before
restoring a known-good image. Do not delete markers to force a retry.
An interruption during installation can leave services partly configured.
Do not copy the pending file into a report. It contains setup secrets.

### Alternative: install from files

The earlier path, kept for a laptop-prepared deployment. On each node, as root:

```sh
# Authority first. It generates the Wi-Fi passphrase in /etc/fml-ftx/secrets.env.
sudo os/ftx-2027-iec/install.sh --deployment PRIVATE/deployment.yml \
  --node PRIVATE/mule-a.yml --maps PRIVATE/maps

# For the designated standby only, transfer its private file over
# authenticated SSH, keep it mode 0600, then run on the standby:
sudo os/ftx-2027-iec/install.sh --deployment PRIVATE/deployment.yml \
  --node PRIVATE/mule-b.yml --secrets PRIVATE/secrets.env --maps PRIVATE/maps
```

Prepare the private file on the host before transfer. Include only
`WIFI_PSK`, `MESH_SAE`, `MESHTASTIC_PSK` and the public `HOST_CA_PEM_B64`
where present. Include `REPLICA_TOKEN` only for the designated standby
(index 2). Never send the host's entire file to other nodes. Prefer the
wizard, which selects the fields automatically.

The installer downloads pinned versions (OpenTAKServer 1.8.4, its UI 1.8.2,
Martin 2.1.0), checks their SHA-256 sums, writes the configuration, and enables
every service at boot. Running it again is safe. After the reboot the node needs
no internet. Installing with `--lab` on a laptop or cloud machine sets up the
services without touching the network (*lab-tested*, seven runs).

After an interrupted installation, check the complete network configuration
before returning the node to service. The installer replaces each networkd
definition separately. A previously installed file can outlive a failed
write, but the directory can contain files from different installations.
Keep local console access available for recovery. See O-11 in
[verification and backlog](VERIFICATION-AND-BACKLOG.md).

What runs at boot (*untested under systemd boot*): `systemd-networkd` (bridge
`br0`), `ftx-hostapd`, `dnsmasq`, `nginx`, `chrony`, `ftx-martin`,
`ftx-closeup`, `ftx-status.timer`; on the authority also `opentakserver`, `cot_parser`,
`eud_handler_ssl` and the one-shot `ftx-ots-bootstrap`; on either node
`ftx-lora-gw` when its node file names a `lora_device`.

**The OpenTAKServer administrator password.** The first start creates
`administrator` / `password`; `ftx-ots-bootstrap` replaces it within seconds of
the first boot with the one in `/etc/fml-ftx/ots-admin.env` (authority only):
random on the file path, the one typed on the setup page on the standard path.
OpenTAKServer's password-change email is turned off, because with no mail
server every change otherwise failed after saving the new password (found in
the lab on 2026-12-14, fixed). Do not join phones to the network until
`systemctl status ftx-ots-bootstrap` shows it finished.

### At the freeze: the offline rebuild kit and package list

Program Owner, 2026-12-18: pinned TAK packages, an offline rebuild kit and a
package list (SBOM) at the freeze, 2027-01-19. The TAK host's Python packages
are already pinned by version and hash in
`os/ftx-2027-iec/requirements-ots.txt`: they are the versions the lab results
ran on, and `install.sh` refuses a file whose hash does not match.

**Make the kit** on a Pi already installed, with internet, as root:

```sh
sudo python3 /opt/fml-ftx/src/os/ftx-2027-iec/ftx_freeze.py kit --out /root/ftx-kit --debs
```

Run it from `src`, not `repo`: only `src` has the history that goes into the kit
(BB-107). `git -C /opt/fml-ftx/src rev-parse HEAD` must match `/opt/fml-ftx/repo/COMMIT`,
or the kit is not what the node runs.

Add `--halow DIR` to put the HaLow files in it too (section 5, step 2). That folder is
not for publishing.

It holds the Python packages for the Pis (checked against their hashes), the
LoRa gateway's packages, Martin and the TAK web interface (checked against
`install.sh`'s SHA-256), the Debian packages, a git bundle of the repository
and `SHA256SUMS`; about 140 MB before the Debian packages. No keys, passwords
or exercise data. Copy it to a USB drive.

**Write the package list** on each node:

```sh
sudo python3 /opt/fml-ftx/repo/os/ftx-2027-iec/ftx_freeze.py sbom --out /root/ftx-sbom.json
```

**Rebuild a node with no internet**, from a fresh card:

```sh
cd /media/usb/ftx-kit && sha256sum -c SHA256SUMS
sudo apt-get install -y ./debs/*.deb
git clone ftx.bundle /opt/fml-ftx/src
sudo FML_FTX_KIT=/media/usb/ftx-kit /opt/fml-ftx/src/os/ftx-2027-iec/install.sh --standard
```

With HaLow in the kit, set `FML_FTX_HALOW=/media/usb/ftx-kit/halow` on the last line as
well.

Tested (*simulated*): the kit made on the cloud lab machine for x86, and the
TAK host's and gateway's Python packages installed from it with the network
cut off, giving exactly the lab's versions. Since 2026-12-18 the Pis'
processor and system too: on Debian 13 arm64 in a container on GitHub's arm64
runner, the kit was made with `--debs`, a TAK host installed and passed the
smoke test, then a fresh container with no network installed the kit's Debian
packages, cloned the bundle, installed with `FML_FTX_KIT` and got the same
Python packages and the same smoke result (CI job "FTX host on Debian 13
arm64"). That used `install.sh --lab`, not `--standard`. On 2026-12-26 the steps
above rebuilt an x86 virtual machine with no internet, with `--standard`, and it
started in setup mode with nothing failed. Not tested: a Pi, its kernel, the
rebuild above on a card, and a kit with HaLow.

## 5. Connect the HaLow link (*bench-tested on two Pi 4s; no range test yet*)

Each node carries a Heltec HT-HC01P HAT with an HC01P V2 card (Morse Micro
MM6108). The nodes link by 802.11s, a mesh that finds its peers by itself once
they share a mesh name, channel and key, and batman-adv on top of it chooses
the path between nodes (`bat0`), which `br0` bridges with the access point.
This is the production design's way (HaLow as a mac80211 mesh interface,
`FML-ADR-062`; 802.11s plus batman-adv, `FML-ADR-024`; what may share the
bridge, `FML-ADR-056`; the Program Owner chose batman-adv for the exercise on
2026-12-15), and it needs no box, supply or cable between the Pi and the
radio.

The HaLow kernel and driver ran on two Pi 4s on 2026-12-25 (O-15). Every step is in
`os/ftx-2027-iec/halow-hat/README.md`; in short:

1. **Build the kernel bundle once** on a Linux PC with internet (about an
   hour): Morse's patched Raspberry Pi 4 kernel and its HaLow driver. The
   stock kernel cannot load the driver, which is why this is a separate step.
   The bundle's kernel carries the batman-adv module too
   (`CONFIG_BATMAN_ADV=m` in its `bcm2711_defconfig`).
2. **Install it on each Pi** with Heltec's board file `bcf_HC01P-V2.bin` (from
   Heltec's HT-HC01P V2 page), then reboot. The stock kernel stays installed
   beside it, and `--remove` goes back to it. After the first Pi, put its files in
   a folder and set `FML_FTX_HALOW` to it, and `install.sh --standard` does this step
   without internet (halow-hat README, "The folder for install.sh"; *simulated only*).
3. **Bench test it by hand** (owner test O-15), which also settles the channel
   and operating class: away from the Meshtastic radios' frequency, both being
   in 902-928 MHz. Mount the HaLow and LoRa antennas as far apart as the case
   allows.
4. **HaLow is permitted for this exercise** by the Program Owner's decision
   of 2026-12-18 ("They are approved"), recorded in
   `os/ftx-2027-iec/owner-decisions.yml`, which the renderer lays over the
   region profile. The production profile `regions/us-915/profile.yml` still
   leaves it `TBD`. The audit's reading of Heltec's grant (it names model
   HT-HC01) is in the verification record, section 5.
5. **At boot from then on** (*simulated only*, on `mac80211_hwsim` with a
   Wi-Fi mesh standing in for HaLow): on the host's setup page, type the
   channel and operating class from O-15 in the two HaLow boxes. Any node with
   a HAT then starts its mesh at boot, with a key made on the host and handed
   to each node it approves, and joins it to `bat0`. A HAT is recognised by its
   driver module, `morse`; nothing to configure on the node. A node whose HAT
   is not found, or whose deployment has no HaLow channel, sets up without
   HaLow and says so on the page.
6. Test: from the access node, `ping 10.77.0.1` (your authority address) and
   open `http://status.<domain>/` from a phone on each node's Wi-Fi.
   `batctl meshif bat0 neighbors` lists the other node on `halow0`.

The setup page also uses any adapter that Linux says can link to another node
(B-24, B-28); [HARDWARE.md](HARDWARE.md) says which are tested. Step 2 lists what
this MULE has under **This MULE has**. **Change** gives a job to another part.
Check the installed adapter against the bench inventory.
Setup validates each candidate against the region profile independently.
The ALFA link uses channel 36 (5180 MHz), the Program Owner's choice of
2026-12-25 in `os/ftx-2027-iec/owner-decisions.yml`; the access points use 2.4 GHz,
6 on the host and 1 on node 2. Multiple candidates
for one bearer require manual review. Neither a detected driver nor a
configured link proves a working path. Remove the provisioning cable
before the independent radio tests in [bearer acceptance](BEARER-ACCEPTANCE.md).

**An update that changes the mesh channel: cable first.** Two nodes on different
channels cannot hear each other, and the first one updated would be cut off, or
the standby would take over. Do this:

1. Join the two nodes with an Ethernet cable. Wait 90 seconds, then run
   `batctl meshif bat0 originators` on each: the line marked `*` for
   the other node must end in `[ eth0]`.
2. On the standby, run `systemctl stop ftx-failover.timer`. A restart turns it on
   again, so stop it again after the standby restarts.
3. Update the standby, then the host. Each restarts.
4. Run `iw dev wmesh0 info` on both. When they show the same channel, run
   `systemctl start ftx-failover.timer` on the standby.
5. Take the cable out. Within 30 seconds the `*` line ends in `[ wmesh0]`.

**An update that changes the LoRa frequency: stop the takeover first.** Each node's
radio moves when that node restarts, so until both are updated neither hears the other
on LoRa. If the host's other links are then down for 3 minutes, the standby takes over
from a host that may still be running. The first update to a version with the
frequency choice does this: it moves the radios from 919.875 to 906.875 MHz.

1. Do steps 2 and 3 above. No cable is needed.
2. On the standby, run `cat /run/fml-ftx-gw/heartbeat.json` twice, a minute apart. When
   `heard_monotonic` grows, it hears the host again: run
   `systemctl start ftx-failover.timer`.
3. Set up people's own radios again, or have them scan the new QR code.

The Ethernet cable used to join a node is a second batman-adv path between
the two nodes, not a loop (`FML-ADR-056`). Do not rely on it as a backup yet.
Before December 18 it failed to carry traffic after the radio dropped in about
one test run in three: the node's mesh address changed with its first radio,
and the other node kept the old one for up to 200 seconds. Each node now keeps
a fixed mesh address on a dummy interface (`templates/anchor.netdev`,
`ftx_mesh.py`), and the cable then carried the traffic in 5 of 5 runs in a test
machine (`mesh-hwsim-2026-12-18.json`, `SIMULATED`). Confirm it on the bench
([bearer acceptance](BEARER-ACCEPTANCE.md) case D9) before you count on it.

O-15 gates the HaLow path. The exercise also requires the Alfa path
and independent LoRa operation. If any path fails, record the failure
and seek owner approval before rehearsing a reduced exercise.

### Three or more nodes (*untested*)

batman-adv relays through any node that hears both others, over HaLow, a
cable or both, so a third node with a HAT can sit between the first two
(backlog B-10). A
relay with no Pi is not possible on the HAT path. Try it at home before
relying on it.

### HaLowLink 2 (not planned for this exercise)

Kept for reference; the Program Owner chose on 2026-12-14 to use the HATs
already owned. GL.iNet's HaLowLink 2 user guide (section 12.2, read
2026-12-14) says an Access Point unit's LAN port gives a computer "a
192.168.12.x IP", so a host's unit would be cabled by its **WAN** port, after
a laptop puts it from router mode into plain Access Point mode (section 6.1;
backlog B-21). Extenders pair to it by pressing the Mode button on each unit
(section 3.1).

## 6. Set the clock (each exercise day)

A Pi has no clock of its own. The TAK host is the deployment's time source;
the other nodes follow it over the mesh. Program Owner, 2026-12-18: "For time
we should have a mesh sync or leverage the accurate clocks on EUDs", so no
clock module is bought. The host takes its time from, in this order:

1. **Network time**, when it has internet.
2. **Three phones that agree**: once three TAK phones are connected and their
   clocks agree within 2 seconds, the host sets itself to them
   (`ftx_clock.py`, once a minute). It keeps checking: more than 5 seconds off
   on three checks in a row, and it corrects itself again (Program Owner,
   2026-12-19). **One or two phones** set it once after a start, and only forward,
   after three positions from each: a node starts behind, never ahead (Program
   Owner, 2026-12-22). Phones that disagree change nothing.
   This needs the LoRa gateway running on the host, because it is the part that
   reads the phones' positions.
3. **Your phone**: until three phones are connected, the setup page shows
   **Set the clock from this phone**. Press it if the clock is still not confirmed a
   few minutes after the first phone connects, or if that phone's own time was wrong.
   With three phones the button goes: nothing is left to do.

If none has set it, the clock stays where it was, the status page shows
**Clock confirmed** in red, and you set it by hand. `manual reset` comes first
each time: without it a second setting makes chrony change the clock's speed.

```sh
sudo chronyc manual on
sudo chronyc manual reset
sudo chronyc settime "2027-01-23 07:00:00"   # local time, now
chronyc tracking
```

The decision and the setup page's button have been tested against fakes, and
`chronyc settime` against chrony 4 on the cloud lab machine (*simulated*). No
phone has set a host's clock yet: owner test on the bench.

The status panel expires a sample after one refresh interval plus timer
accuracy, using the values in `templates/units/ftx-status.timer`. A missing
or future timestamp gives unknown status. Check the handset and node clocks.
A green port check alone does not confirm login or message delivery.

In the isolated lab, stop the status timer after a fresh sample. Leave the
last file served. Confirm the open page and a new visit both lose green
results after the sample expires. Restart the timer and verify a fresh
timestamp before continuing. Record the result on each phone.

The status page shows a clock warning while the time is before December 2026.

### Internet through a MULE (*simulated only*)

A MULE needs internet to download its maps and places. After that the exercise needs none.
Three ways, all on the setup page under **Internet**:

- **Connect by Wi-Fi:** type the network's name and password. The MULE lends that network
  the adapter it links to other MULEs with, so do this while setting up, not during the
  exercise. Phones stay connected. It gives the adapter back when you press **Disconnect**,
  when the network is gone for a minute, 20 minutes after the last download, or when the
  MULE restarts. The password is then forgotten. A wrong password or name is said on the
  page within about a minute. Networks with a sign-in page or a user name do not work.
- **Connect by network cable:** unplug any cable to another MULE, press **Use the network
  port**, and only then plug in the cable from the router. Unplug it when the downloads are
  done; the port then links MULEs again. Never plug a router in without pressing the button:
  the port would send mesh traffic to it.
- **Connect by USB**, below.

Nothing comes in from the lender's network but answers and SSH with the node's own login.

Plug a phone with USB tethering, or a USB Ethernet adapter, into the MULE's USB port.
The setup page says what is
connected, under **Internet**, within about 15 seconds. The MULE then has internet for
itself, for map pulls.

**Share with phones** is off until the administrator turns it on. Then every MULE that
has internet shares it with the phones on its own Wi-Fi:

- About 2 Mbit/s for everyone on that MULE together, both ways.
- Public addresses only. The lender's own network cannot be reached, and nothing from
  it gets in except SSH with the node's own login.
- A phone that walks to another MULE loses it until its address is renewed.
- It uses the data plan of whoever lent it.

This differs from `FML-ADR-068`, which has every phone forwarded to the uplink: for this exercise
it is a switch, off by default, with a limit (Program Owner's plan, 2026-12-28). Not included:
sharing between MULEs.

**An iPhone by USB** (*unit tests only*; BB-135, BB-136). It needs the package `usbmuxd`.
The standard install adds it, and running the install again, the update, adds it to a node
installed before. The card says which MULE it is about, by name, because the two look the
same, and what the iPhone still needs:

- **The helper for iPhones** is missing: run the update on that MULE, or use an Android phone
  or a USB Ethernet adapter.
- **Trust This Computer** was not tapped: there is no pairing for it in `/var/lib/lockdown`.
- **Personal Hotspot** is off: it is paired, but its link has no address.

Only systemd-networkd asks the phone for an address (`20-ftx-wan.network`). On the bench,
NetworkManager asked too. It now leaves every USB network alone by its driver, the same
drivers that file names (`ftx_render.unmanaged_devices`).

## 7. Meshtastic radios

These settings follow from upstream facts in `INITIAL-CAPABILITY.md` section 4.
On the standard path the nodes set them (*simulated only*, against a
simulated 2.7.26 radio exposed as a USB serial port; no real radio yet):

- **Each node's own radio:** plugged in by USB before the setup button is
  pressed, it is found, set up and used as that node's gateway radio.
- **Radios people carry, and relays:** on the administrator setup page, open
  **Set up radios by USB** (`https://mule.local/setup/radios`). Plug one radio in
  with a data cable, or several through a USB hub. The page finds them by itself
  and never offers the MULE's own radio. Tick the team's radios and press
  **Set up**: this replaces each one's main channel, region and radio settings.
  When the page says **Ready. Unplug it**, unplug it and plug in the next. The
  list shows the last four characters of each radio's name. If one was not set
  up, the page says why. A radio whose firmware is not 2.7.26 is left unchanged the
  first time: put 2.7.26 on it, or tick it again to use it as it is. Verify delivery
  with a second radio.
- **Phones with their own radio:** the same section shows the channel as a QR
  code. Scan it inside the Meshtastic app and accept the channel. A phone's
  camera app would open the link on the Meshtastic website instead; the key
  sits after the `#`, which browsers do not send to the website. The code
  holds the channel key, so show it only to people who may join.

What the nodes set, and what to set by hand on the file path:

- **Firmware 2.7.26 on every radio**, phone radios, trackers and the gateway
  radio alike. Do not mix in 2.8.x. A node still sets up a gateway radio that
  reports any other release, but warns that it is off the pinned baseline (in
  the install output and `journalctl -u ftx-lora-gw`); flash 2.7.26 and plug it
  in again to be on the tested baseline.
- **Primary channel:** a private name (the `channel_name` in
  `deployment.yml`) and a new random 32-byte key, shared by QR from the app.
  The gateway refuses to start on a default channel.
- **Channel position precision 32** (full). The default 13 puts markers about
  3 km off.
- **Device role CLIENT** on phone radios. Do **not** use TAK or TAK_TRACKER on
  2.7.26: they send empty TAK packets. Confirm this on one real radio first
  (owner test O-3).
- **Standalone GPS units:** CLIENT or TRACKER role, GPS on, position broadcast
  every few minutes. They appear on TAK as `MESHTASTIC-<id>` markers labelled
  as radio fixes, stale after two and a half hours; each says when it was last
  heard. A radio that lies still reports once an hour, and one that moves 100 m
  reports every 5 minutes at most (**Set up radios** sets both).
- **Gateway radios** (USB on each node): CLIENT role, same channel, no GPS
  needed.

### Relay radios to extend LoRa range

Any plain Meshtastic radio on the same settings relays the deployment's
traffic; it needs no MULE and no phone. From the 2.7.26 firmware source:

- **What it relays:** every packet on the channel, including the TAK positions
  and GeoChat that the gateway and the phones' Meshtastic apps send (TAKPacket),
  Meshtastic text messages and radio positions. Nothing IP crosses LoRa: no maps,
  files, markers, enrollment or full TAK data.
- **Settings:** firmware 2.7.26, US region, the same modem preset, **frequency slot
  20** (906.875 MHz, the public LongFast mesh's) or, if the host's setup page was
  given the exercise's own frequency, **slot 4** (902.875 MHz), the same
  private channel and key, GPS optional. Role **CLIENT**, or **ROUTER** for a
  well-placed relay because a router always repeats.
- **What a node's own radio relays:** only our packets (rebroadcast mode **Local
  only**), so it does not spend power on the public mesh's. It still hears that mesh,
  and waits while others send: on a busy public frequency our messages can be slower and
  a tracker's own position rarer. How busy a site is has not been measured. If it
  matters more than the relays, choose your own frequency. Leave people's radios and
  relays on **All**: they cannot read the nodes' heartbeat and would stop relaying it.
- **A ROUTER drops TAK traffic unless you change one setting.** When a radio
  is switched to ROUTER, 2.7.26 sets its rebroadcast mode to "core port numbers
  only", which drops TAK packets (`NodeDB::installRoleDefaults`,
  `Router.cpp`). After choosing ROUTER, set Device, Rebroadcast mode back to
  **All**. Owner test O-13 confirms it.
- **Avoid** CLIENT_MUTE (never relays) and REPEATER (deprecated; the firmware
  turns it into CLIENT).
- **Hops:** the default hop limit of 3 allows two relays between any two
  radios; the maximum is 7. Every hop transmits the packet again.
- **Airtime:** a TAK position takes about 1 s on air at the default LongFast
  preset, and the firmware holds back some sends above 40 % channel use. The
  gateway therefore shares the air out: one position every 12 s for everyone
  together. Five phones or fewer each send every 60 s, 10 every 2 minutes, 16
  every 3 minutes 12 s. A person heard only on LoRa counts twice, so 16 phones and
  4 LoRa-only people make it 4 minutes 48 s; 10 minutes is the longest. The
  gateway's log shows it (`position_every_s`). Phones on Wi-Fi and HaLow see each
  other at full rate.
  MediumFast is about three times faster on air with less range.
- **A busy channel is cut back** (B-71, `lora_load.py`). The gateway reads how busy its
  radio finds the channel and averages five minutes. From 15 % (or more than 8 MULEs
  and radio-only people) it is *busy*, from 25 % *full*, and it eases 5 points lower.
  The log's `channel_use` and `cut_back` (0, 1, 2) show it. In order of rank:

  | What | Busy | Full |
  | --- | --- | --- |
  | Emergencies, then chat | Not cut | Not cut |
  | People's positions | Half as often | A quarter as often, 10 minutes at most |
  | A MULE that moves | Short form, 10 minutes at most | Every 20 minutes at most |
  | Pins, a still MULE's marker too | Not cut | Wait |

  The short form is one packet of about 1 s, not 4 s. Phones draw it as a person, so
  its name begins with **TEAM**, and they drop it after 10 minutes. The marker comes
  back once the MULE has stopped. It cannot slow what other people's radios send.
- **iTAK for everyone out there** (corrected after the iPhone session of 2026-12-30,
  BB-134): Meshtastic app, TAK Server, **Read-Only Mode off** and **Mesh to CoT Converter
  off**, and iTAK's location **While Using the App** or **Always**. With Read-Only Mode
  on, iTAK sent nothing, said nothing and sent nothing later, the emergency button
  included. With the converter on, four strangers' radios became contacts in 4 minutes.
  With location set to Never, a frozen position went on being sent as if it were fresh.
  The gateway slows everyone down as the channel fills (above); an iPhone cannot slow
  its own positions.

### LoRa fallback between the nodes (*simulated only*)

With a radio on each node, the two nodes keep exchanging positions and All
Chat over LoRa when both IP links fail (`INITIAL-CAPABILITY.md`
section 5). Nothing extra to set up beyond the radio and `lora_device` in the
access node's file; the installer configures both gateways.

- **IP service available** node B's gateway stands by and relays nothing. Phones on both
  nodes use OpenTAKServer as usual.
- **Both IP paths down** after about 30 s node B's gateway starts relaying between
  LoRa and ATAK's mesh multicast on node B's Wi-Fi. ATAK phones on node B see
  node A's people and All Chat, positions at the shared rate above,
  at most 25 in any 5 minutes from either side.
  Direct chats cross both ways: node B's gateway gives node A's people its
  own address on port 4242 as their direct address, so a node B phone's
  direct chat goes to the gateway and over LoRa, and a direct chat for one
  node B phone goes to that phone only. Map pins and their edits cross too, within the
  airtime limit below. Files and maps do not cross.
- **Phones on node B have no TAK server then.** Its status page says "Cut off
  from the host, LoRa only". Only an app that does mesh SA sees anything on that
  Wi-Fi, and iTAK may not. Tell people to move to the host's Wi-Fi or use their
  own radio; waiting does not help until the link is back.
- **IP service restored** about 60 s later node B's gateway stands by again and phones
  reconnect to the server on their own. A message may show twice around a
  switch.
- **Check it:** `journalctl -u ftx-lora-gw` on node B shows `"failover"` lines
  when it switches, and a `"stats"` line every minute.
- **A radio that hears nothing** (B-41): node B's status page shows **LoRa radio hears
  other radios** in red after 10 minutes in which its radio heard no other radio, not
  even the host's heartbeat. A lost antenna does that. Fix the antenna or radio: until it
  hears again, node B cannot tell a live host from a lost one and may take over from a
  host that is still running. A warning only; the takeover rules are unchanged. The host
  has no such row. *Simulated only.*
- **Not known yet:** whether ATAK keeps mesh SA on while connected to a server,
  whether iTAK does mesh SA at all, whether a phone with its screen off
  still receives it, and whether ATAK sends a direct chat to the address the
  gateway gives (it does in ATAK's own source; not seen on a phone). Owner
  tests O-16 to O-19 settle these before anyone relies on it.

**Someone going out of Wi-Fi range** follows `https://mule.local/away.html`, linked
from the join page, before leaving. It ends with a test beside the node.

**Photos and drawings from iTAK.** Chat in iTAK has no photo button: to send a photo, put
a pin, add the photo to it and tap **Broadcast**. Save the photo to Files first, so iTAK
can pick it. Drawings stay on the phone until **Broadcast** is tapped too. Over LoRa
photos do not cross at all.

**A phone that was off the Wi-Fi gets the chats it missed** when its TAK app connects
again (B-66, `ftx_chats.py`): the newest 50, oldest first, with their own times. Those
are the messages to everyone it would have heard, and direct ones that were lost on the
way. Each comes once, unless the phone read it by its own radio meanwhile. A phone that
connects for the first time gets none. After a takeover or a restart of the node, a
phone may see its last few again.

**Everyone who joined stays in the contact list** (B-77, `ftx_presence.py`). A TAK app
that connects is also shown who was here in the last three days and is away now, at the
last place and marked old, with "Away. Last here 18:05." in the remarks. ATAK draws them
grey. A message sent to them waits and arrives when they connect. Whoever writes to them
gets one answer from **MULE**, "BRAVO is away. They get your message when they return.",
once for each absence, not on every message (BB-137, `ftx_presence.answer_away`, *unit tests
only*). Not to someone writing by LoRa, whose answer would take radio time, nor to the
browser map, whose list already says so, nor to a message sent from no place (BB-184):
the answer stands where the writer's message was written, since a TAK app may list MULE as
a contact at that point and iTAK moves the map there when it is opened. The browser map's
list
says "(away, last here 18:05)", and "(by LoRa)" for someone who is reached by radio.
Blocked people are left out, and each person still sees only whom their groups allow.
*Untested:* how iTAK, WinTAK, TAK Aware and TAKX show someone who is away, and the answer
in every app: it comes from a sender named MULE, at the writer's own place, and whether an
app then lists MULE as a contact is not known. The browser map no longer draws anyone at
0, 0 (BB-138); in iTAK, opening a contact with no place moved the map to 0, 0, which is
iTAK's own.

**An iPhone with its own radio, through the Meshtastic app's TAK server**
(*read from the app's source, versions 2.7.30 and 2.7.31; untested on a phone*). In
Settings, TAK Server:

- **Read-Only Mode off.** On, the phone's position and chat never reach the
  mesh, the emergency button included, and iTAK does not say so (the iPhone session of
  2026-12-30). The app turns it on by itself while the radio is on a default channel,
  so check it again after scanning the deployment's channel code.
- **Location on for iTAK:** in the phone's Settings, iTAK, Location, **While Using the
  App** or **Always**, with Precise Location on. Set to Never, iTAK goes on sending its
  last position as if it were new.
- **Do not press "Fix Channel".** It replaces the primary channel with a new
  random one named TAK and the Short Fast preset, which leaves the deployment.
  Scan the deployment's channel QR code instead.
- **TAK Channel Index:** the deployment's channel, normally the primary (0).
  The gateway listens only there.
- **Mesh to CoT Converter off.** On, every radio the phone's radio hears becomes a
  contact in iTAK: four strangers' radios did in 4 minutes on 2026-12-30. The team's
  people reach iTAK through the gateway without it.
- **Team and Role** apply only in the TAK device roles, which 2.7.26 must not
  use; **mTLS on port 8089** is only the link between the app and iTAK on the
  same phone, not the MULE's server.
- **Firmware 2.7.26.** From 2.8.0 the app sends TAK traffic on the newer port
  78 format, which the gateway does not read (B-19). **Radios** on the setup page
  warns when it hears one.
- **Maps:** the Meshtastic app can import a whole map file, `.mbtiles`, copied from
  the MULE by cable (Map settings, Import MBTiles) and shows radio positions on it; TAK users
  relayed from the server show in iTAK, not in the Meshtastic app.

**The answer to an emergency from LoRa** (*simulated only*). When someone off the
Wi-Fi raises an emergency and it reaches a node by LoRa, the node that relays it sends
that person one direct message, "mule-1 received your emergency. This is not a promise
of help.", with its own name. Ending it gets "mule-1 received the end of your
emergency." Each is sent once, however often the emergency is heard, behind emergencies
and ahead of chat. A person on another node's Wi-Fi gets it there as a direct message.
It says only that a node heard it; nobody may have read it yet. **No answer in 30
seconds: send it again, and use your voice radio.** iTAK sends an emergency once and
does not repeat it; on 2026-12-30 one of four was lost.

| App | Answer shown |
| --- | --- |
| ATAK, iTAK, WinTAK, TAK Aware, TAKX | Untested on a phone. `SIMULATED` for the gateway's side only |
| Browser map | Not sent: someone on the browser map is on the Wi-Fi, not LoRa |

**Emergencies over LoRa** (*simulated only*). When someone raises an emergency in TAK,
the gateway sends it at once, ahead of the chats, pins and positions that wait, and
again after 15 seconds and after a minute. The other nodes show it once. Ending it goes
the same way. The gateway sends its name, place and kind, and leaves out anything
attached to it. ATAK makes the alert's id from the phone's own number, when it can read
it, so everyone on the TAK server receives that number, with or without LoRa. People
with only a Meshtastic radio do not see it. This does not make TAK an emergency service:
keep the exercise's normal emergency means.

**Medevac requests over LoRa** (*simulated only*). When someone sends ATAK's **CASEVAC**
form, the gateway puts it on the air once, behind emergencies and ahead of chat: a short
message in All Chat with the place and the lines that are filled in, and the marker
itself. A changed form goes again, 30 seconds later at the earliest. A LoRa message is
short, so it says when something did not fit:

- **MORE ON THE PIN:** the marker has the rest. Open it.
- **NOT ALL FITTED: ASK:** part of it did not cross at all. Ask the sender. The sender
  gets a chat that names what is missing.

It has no acknowledgement: the sender does not know that anybody saw it until somebody
answers. People with only a Meshtastic radio and no TAK app do not see it. It does not
replace the exercise's normal emergency means: call for help on those first.

**Map pins over LoRa, both ways** (*simulated only*: two simulated radios
and the gateway's code; no phone app yet, owner test O-20). A pin, marker,
route point or drawing that someone off the Wi-Fi drops in iTAK (through the
Meshtastic app) or in ATAK with the Meshtastic plugin reaches the TAK server
through the host's gateway, and one shared on the server reaches their phones.

- **What goes:** markers, map points, routes and drawings. Positions and chat
  go the way they always did; pings and deletes do not go at all.
- **Airtime:** a pin with a sentence of remarks takes five radio packets for
  each app, about 16 seconds of LongFast airtime in all, and a bare pin two
  packets. The gateway sends at most 30 packets of pins in any ten minutes,
  sends an unchanged pin once, and refuses one too large for three blocks.
  A pin that misses the budget waits, up to 30 minutes, and only its newest
  version goes. An edited pin is sent again; the same pin sent twice is not.
- **iPhones only:** if nobody uses Android off the Wi-Fi, open **Radios** on the
  setup page and choose **Pins over LoRa**, **Send to iPhones only**. Each pin
  then goes in one form, so about twice as many fit.
- **Which phones:** an iPhone with the Meshtastic app 2.7.x and iTAK. On
  Android, pins need ATAK with the Meshtastic plugin 1.1.42, and that plugin
  binds only to a Meshtastic app older than 2.7.14 (section 4 of
  `INITIAL-CAPABILITY.md`). Whether that older app works with 2.7.26 radios,
  and whether newer Android apps' built-in TAK server carries pins at all, is
  owner test O-20. Until then, count pins from Android phones off the Wi-Fi as
  not available; positions and chat from them still work.
- **Two apps, two forms:** the iPhone app and the ATAK plugin put pins on the
  air in forms the other app does not read, so the gateway sends each pin in
  both. A pin from an iPhone off the Wi-Fi reaches ATAK users off the Wi-Fi
  only through the server, so the host has to be in radio range.
- **A lost packet** can lose the pin: the gateway does not resend, to save
  airtime.
- **Plan for at most three people using iTAK off the Wi-Fi.** The iPhone app sends every
  position iTAK gives it, and the gateway cannot slow that down. One real iPhone sent
  498 in 218 minutes (bench, 2026-12-28): one in 26 s on average, one in 11 s at the
  middle. A position is about 0.9 s on LongFast. By that count, not measured:

  | People | Average | All moving |
  | --- | --- | --- |
  | 1 | 3 % of the channel | 8 % |
  | 3 | 10 % | 24 % |
  | 5 | 17 % | 40 %, where radios hold sends back |

  Relaying by other radios adds to it. Give anyone beyond three the Meshtastic app
  alone. Whether iTAK has a slower setting is a question for the iPhone session.
- **Someone who fills the channel is named** on the setup page, under **Radios**, by
  the callsign their phone sends: "ALPHA fills the LoRa channel: 21 positions in 4
  minutes, about 45 % of it", with what to ask of them. On the bench one iPhone did
  just that (2026-12-30). The gateway counts each radio's packets over five minutes
  and shares out the channel use its radio reports; it names a sender from about a
  tenth of the channel and more than one packet a minute. Another MULE's radio, which
  carries several people, is never named. **Refuse** stops the relaying, not their
  radio. *Simulated only*; the figures are estimates, not measurements of each radio.
- **Chat goes first.** The radio sends chat before positions, and positions before pins.
- **Someone who has just left the Wi-Fi** is sent the pins they missed: those
  changed since they were last on it, the newest ten of the last two hours. New
  pins go first, and a third of the airtime for pins is kept for them, so ten can
  take 20 minutes. Everyone off the Wi-Fi hears them. A gateway that restarts
  forgets the earlier pins (`SIMULATED`, `remote-twin.py`; no real phone yet).

**Someone with only the Meshtastic app** is a TAK contact for 15 minutes after each
message they send on the channel. A TAK user's direct message reaches them as plain
text. Their direct reply to the mule's radio goes to the TAK user who wrote to them in
the last hour. If several did, it has to begin with a name and a colon, and the gateway
says so. A reply to nobody, or to the standby's radio, is answered with "Not
delivered", at most once a minute (`SIMULATED`, `remote-twin.py`; no real phone yet).

**A blocked account still on LoRa.** Blocking (section 8) stops a person's
TAK server connection only. With the channel key, their radio still reaches
the server through a gateway and still hears the mesh. Changing the channel
key stops that, at the cost of every other radio and phone rescanning the new
QR code. Short of that, the setup page lists the people heard on LoRa in the
last hour, by callsign and radio number, under **Radios**:
**Refuse** stops the host's gateway relaying that radio to the server, and
**Allow** undoes it (*simulated only*, in unit tests; not run against radios).
The list says **Not signed up** beside a name with no account, and **account
blocked** beside a blocked one. Both are still relayed until you press **Refuse**:
the channel QR code lets a radio in, not a TAK sign-in, and a radio states its
own name, so the label is a hint and not proof.
It does not stop the radio listening, and a radio's number can be copied.
Node 2 applies the list from a verified standby copy for fallback and
restores it on takeover. Other access nodes do not receive it. A change
after export cannot reach a disconnected standby. A legacy copy without
the list leaves the local file alone. Check an allowed and a refused sender
on both gateways after a fresh pull before relying on this control.

Phones can also use LoRa without the MULE: Meshtastic for Android 2.8.5 and for
iOS 2.7.30 each have a built-in TAK server (Settings, TAK Server) that exports a
data package for ATAK or iTAK on the same phone. That is the fallback when a
participant is out of Wi-Fi range.

## 8. Enroll participants (*lab-tested with synthetic clients*)

1. Verify the laptop clock, service name and trust chain using the local
   CA procedure below before opening `https://mule.local/setup/`. With the CA
   installed this laptop shows no warning, so stop at any. If trust cannot be verified, keep
   web sign-in off and resolve the problem with the administrator.
2. Sign in as administrator. Under People, select **Turn on joining with a
   code**, then **Show or print the join card**. Hold it up, or select **Print this
   card**: one page of Letter or A4, with the steps for each phone. The first code
   joins the Wi-Fi, the second opens the join page with the exercise code filled in.
   Whoever sees it can join, so take it down after.
3. Each participant joins the Wi-Fi, with the first QR code or the Wi-Fi password.
   A small window may open by itself. It only says what to do next: on Android,
   select **Keep this Wi-Fi**; then close it. They scan the second QR code,
   which opens the sign-up form with the code filled in, or open
   `mule.local` in Safari or Chrome. Their browser warns that the
   connection is not private, because the exercise has its own certificate
   authority. This is the one warning a participant accepts, and only after
   checking that the address is `mule.local`. They then select **Join with this
   phone**, and **Get your iTAK file** or **Connect ATAK**.
   A phone whose TAK app is connected already is offered **Open the map** at
   `go.<domain>`, with **Join, or join as someone else** below it (BB-131).

   **`mule.local` is the one address for people** (Program Owner, 2027-01-01;
   *simulated only*): joining, the browser map, live video and `/setup/`. It is the
   TAK host's address on every node, so it opens from either Wi-Fi and moves with the
   host at a takeover. While the host is away, the node whose Wi-Fi the phone is on
   answers for the name after about 20 seconds, with a page that says what is
   happening (`ftx_web_name.py`). Its start page sends nobody on by itself. Every page, the
   browser map included, has a **Menu** with the same places, for when a page did not
   send someone on. One of them is **What you can do** (`https://mule.local/do.html`): how to
   get help now, then talking, video, pins, leaving the Wi-Fi, and what to do when something
   does not work, with a line on whether voice, video and recordings are on (B-116,
   *simulated only*). Two other addresses stay:
   - `http://go.<domain>`, for a phone that does not open names ending in `.local`,
     or while the host is out of reach: the node whose Wi-Fi the phone is on answers.
     It leads to `https://ots.<domain>`, with the same pages.
   - `ots.<domain>`, which TAK apps and the other nodes connect to. Nobody who joined
     before has to join again. A browser signs in once more, because a sign-in belongs
     to one address, and shows its certificate warning once for each of the two. After
     the install a node no longer answers to its own
   name ending in `.local` on other networks; reach it by its address or by the
   administration cable.
4. They type their callsign and the exercise code, and tick that they know the
   exercise records positions and messages (CONOPS section 57). A notice beside the
   **Join** button says what administrators can see: where they are, when they were last
   heard, which MULE they are on, their pins and who they message, that administrators can
   get the text of private messages, and that it is kept 30 days after the exercise (B-116,
   *simulated only*). Their account is made and the page shows the steps for their device:
   - **iTAK:** Settings, Network, Servers, the plus sign, Upload Server Package,
     and pick the file from Downloads.
   - **ATAK:** two buttons. **Get ATAK ready** opens ATAK and gives it this
     exercise's public certificate (`mule.zip`). **Connect ATAK** gives it the
     person's own file. Select **Yes** in ATAK each time. If ATAK does not open, the
     page has the longer way through Downloads and Share, with drawings.
   - **WinTAK:** download the file, then in WinTAK: menu, Import Manager, Import
     Files. WinTAK keeps its old callsign, so the page also says where to set it.
   The file holds the server's address, its certificate authority and the
   person's own identity. The TAK app needs no password. The same page signs that
   browser in to the browser map, and shows the password for another browser until
   its link ends (an hour, or ten minutes after the file is downloaded).
   A line at the top shows how far the phone has come: this Wi-Fi, TAK app, on the map.
   Once all three are done it says **You are in**. On the setup page, the accounts list
   puts whoever has not joined first.

   The page is one path of four steps, the person's own app first (*unit tests and a
   simulated page only; no phone has followed it yet*):

   | Step | iPhone, iTAK | Android, ATAK | WinTAK (untested) |
   | --- | --- | --- | --- |
   | 1. Connect | Upload Server Package | Two taps | Import Manager |
   | 2. The node's map | Settings, Map Source, plus, Add Map Source | In the file: pick it under **Mobile** | In the file: check it |
   | 3. Layers | Layers, plus, Add Mission Package | `places.zip`, one package for all | The same package |
   | 4. Check | Connected, position, map, layers, a test message | Same | Same |

   The MULE marks a step done when it sees it: the TAK connection, the position, the
   app asking for the MULE's map tiles, and the layer file taken. nginx writes the last
   two to `/var/log/nginx/ftx-seen.log`, the phone's address and `tiles` or `layers`
   only. The person marks the rest with **Done**, or **Skip this step** on purpose.
   The page says **All four steps are done or skipped** only then. A step with nothing
   on the node (no map, no places) says so and counts as done. A phone on another
   MULE's Wi-Fi takes its map there, which this MULE cannot see: the person marks it.
   TAK Aware and TAKX have no steps of their own on the page; they and WinTAK are untested,
   and no app has followed the path yet. The browser map needs none of the four steps.

   A browser that joined and opens the join page again is shown **You joined as** and
   its name, the same four steps and checks, and its link while the link lasts. It does
   not get an empty form (BB-132). **Join as someone else** below gives the form. The
   browser keeps a cookie for three days, `ftxjoined`, with the account name and the
   link; it shows only who that browser joined as and lets nobody in.

   **OpenTAKServer's own pages are the administrator's** (Program Owner, 2026-12-30;
   BB-133). A participant's browser that opens its sign-in, its dashboard or any other
   of its pages is sent to the join page, which shows who it joined as and signs it in
   to the browser map; its video pages lead to the live video in the browser map, and
   its administrator's map to the participants' map. nginx does this for an address
   typed or reloaded (`nginx-ots.conf`), and the browser map's own links do the same
   (`patch-ots-map.mjs`, in the next build of the browser map). The administrator opens
   them from the setup page with **Open OpenTAKServer**, which marks that browser with
   the cookie `ftxots` for 12 hours. The mark only chooses the page: OpenTAKServer
   still asks for its password, and a participant who set the cookie by hand would
   meet that sign-in. *Tested with the rendered nginx configuration on loopback
   (`test_ftx_nginx_pages.py`); not on a node or a phone.*

   When everyone is in, select **Turn it off**. Accounts already made keep
   working. **Change the code** if it gets out. Check the accounts list for names
   you do not know, and block them.

   The accounts load a few seconds after the page, once the TAK server answers.

   **A lost file, a new phone or a person without the code:** use **Phone file**
   beside the person's name, adding them first if needed. Show that page only to
   them: whoever opens its link becomes that person on TAK. The link ends in an
   hour, or 10 minutes after the download.

   A real iPhone joined with iTAK 2.12.3 from a Phone file on 2026-12-19. The
   exercise code is `SIMULATED`, and no real ATAK has joined either way.

   iTAK did not join with a user name and password (BB-54). OpenTAKServer's own
   pages can no longer make these files, because they let anyone signed in make
   or download another person's (BB-55).
5. **Every device needs its own callsign.** OpenTAKServer silently drops a
   second device that reuses a callsign (reproduced in the lab).
6. **Phones on a network with no internet:** on Android, turn mobile data off,
   or accept "stay connected" when Android warns the Wi-Fi has no internet; on
   iOS, allow ATAK or iTAK "Local Network" access when asked.

**Admission change (December 19).** The Program Owner chose joining with a
callsign and one exercise code for the FTX, with no administrator. This replaces
the December 16 rule that only the administrator makes accounts. It is off until
the administrator turns it on, and `/join/` then answers HTTP 410. It is an
exercise deviation from CONOPS sections 13 and 14: anyone on the Wi-Fi who has
the code can join. `FML-ADR-090` (proposed) describes the product. Check that
OTS email remains disabled on the host and after a restore: in OTS 1.8.4
enabling email also enables registration without the code. The standby keeps the
code, so after a takeover check whether joining is on or off.

**How long a certificate lasts.** The host page asks when the TAK host is
set up: 3 days, 7 days, 1 month (preselected), 3 months, 6 months, 1 year, or
no expiration (Program Owner, 2026-12-18). It applies to every participant's
certificate issued after that; the exercise CA, the server's own certificate
and the gateways' keep OpenTAKServer's 10 years, since a participant's
certificate cannot outlast the CA. "No expiration" therefore means 10 years.
When a certificate expires the phone stops connecting and the participant
enrolls again with the same account. A short lifetime needs the node's clock
and the phone's clock right: a node whose clock is days off issues
certificates that start or end at the wrong time. To change the lifetime later,
set the host up again (section 4).

**Lost or replaced phone.** Treat every certificate on the old account
as potentially usable. Follow the account block procedure below and
check access on both the native stream and data service. Re-enrollment
alone is not a revocation check. For the exercise trial, verify the
participant again, issue a separate synthetic account for the replacement
and keep the old account blocked. Verify fresh traffic on the replacement
and an unaffected phone. Record old-device denial separately. If the
lost device is unavailable, mark its result unverified. Never unblock
the old name to fix replacement access.

Account name authenticates a participant. A certificate authenticates the
native connection through its common name; the device CoT UID identifies
an EUD, and its callsign is the unique human-readable label. Do not treat
these identifiers as interchangeable. A personal radio's node identifier
is separate again. Account issuance does not bind or assign device UIDs or
radio identities. Browser participant authorization and device association
need live verification before browser publication is enabled.

**Participant paths (Epic 2.3; integration pending).** Native TAK is the
primary operational environment: ATAK, iTAK, WinTAK and compatible native
clients. Use the local portal to select a native client first. The browser
is a reduced-capability fallback for participants without a compatible
native client; Meshtastic is complementary. Desktop TAK qualification
remains outstanding. Use an existing account with a unique
callsign for each device. Client selection grants no permissions.
The portal links to the existing OTS login and map routes (Epic 3.1).
Sign in with an ordinary exercise account and open the participant map.
It draws the node's own maps and asks the internet for nothing.
Three buttons sit at the bottom of the map:

- **Chat** opens the conversation with everyone. It connects by itself, reads
  the recent messages, and marks the button with how many are unread. **To**
  picks one person instead. People who use a TAK app read and write the same
  conversation. If the administrator makes groups in OpenTAKServer, a group's
  chat stays in the group.
- **Share location** sends where the person is now, once, to everyone. It does
  not follow them. A TAK app does.
- **Live video** is there only when the administrator turned it on; see
  [Live video](#live-video-b-51).

A message sent while the phone was away is read again when it returns, as long
as it is among the last 64.
The line at the top left says whether the map is connected and whether
positions may be old. Each person is drawn at their latest stored position
as soon as the map opens, those who have dropped off included, with how long
ago it was beside the name ("10 min ago"). A name alone means a position from
the last 120 seconds, a display choice and not a delivery guarantee.
The map does not zoom out or in past the levels installed on the node.

A button is not shown unless the server allows it for the account, and the
server checks every request again. `ots_config.py` turns chat and sharing a
location on (`FTX_BROWSER_*`). The administrator's own account gets neither.

The corner menu holds the map layers and **Full screen**, which appears where
the browser supports it; an iPhone does not, and its map still fills the page.
No OS kiosk lockdown or guaranteed iPhone fullscreen is provided.
**Find me** shows the person's own position to them only.
Native apps must be installed before the exercise.
Personal radios retain administrator-mediated channel onboarding as in the
radio section above; no public channel key or separate OTS account is
needed for radio-only participation. The portal and map downloads remain
local to the connected node. Verify all four paths with WAN and cellular
data disabled; browser sign-in requires verified HTTPS.

**Offline browser basemaps (Epic 3.2).**
`install.sh` installs the browser map by default: OpenTAKServer's pages at a
pinned commit, changed by `patch-ots-map.mjs` to use the node's maps, built
once and published as a release of this repository. The archive is checked
against the SHA-256 in `install.sh`, and `ftx_freeze.py kit` puts it in the
offline kit. No Node or Yarn runtime is needed on the node.

An update without internet keeps the pages already there and says so. Give
such a node the archive by hand, on **both** nodes:

```sh
sudo os/ftx-2027-iec/install.sh --configure \
  --browser-ui "$PWD/ftx-browser-map-3.zip" \
  --browser-ui-sha256 "$(sed -n 's/^FTX_UI_SHA256=//p' os/ftx-2027-iec/install.sh)"
```

To change the map, follow the note at the top of `tools/build-ftx-ui.sh`.
A unit test fails if the source changed and no new build was recorded.

The HTTP map portal and the authority HTTPS ingress share a single
`/tiles/<source>/z/x/y` contract and `/map-manifest.json` endpoint.
The shared nginx snippet currently forwards to local Martin. It does not
expose the Martin catalog or administration. Map imagery is already
public within the local access network. A map client that reads TileJSON gets it
at `/tiles/<source>`, and it names the node's own address, such as
`http://maps.<domain>/tiles/<source>/{z}/{x}/{y}`, not Martin's (B-8, *simulated
with the pinned Martin and nginx on a laptop*). ATAK and iTAK do not need it.

The browser reads its map origin at runtime from `/ftx-map-config.json`.
The default is the authority's HTTPS origin, an experimental fallback.
The deployment flag `browser_map_local_https: true` selects the local
`https://maps.<domain>` name without recompiling the UI. Do not enable it
until each node has an independently provisioned, hostname-valid HTTPS
map listener and the manifest permits cross-origin reads from the OTS
origin. The flag does not install that listener or its certificates.
No cross-origin credentials are sent with the manifest request.

The client refreshes the manifest every 30 seconds, preserves the selected
source where possible, and fits the first map's bounds once. It accepts the
existing installed `maps` list or a future logical `sources` catalog. Source
request limits (`request_min_zoom`, `request_max_zoom`, default 0–20) are
separate from installed coverage. Missing tiles remain legitimate requests;
the UI does not upscale installed imagery instead of asking for a tile.
No external fallback is introduced. A missing service shows a status notice.

The node-local map service remains the production target (S1), independent
of the shared TAK server (S2). Future peer lookup and guarded WAN enrichment
belong behind the same endpoint, with separate expiring fetch storage and
operating-mode and provider gates. These mechanisms, node-local HTTPS and
the logical source catalog producer are not implemented here. Until then
the browser's default imagery path depends on reaching the authority.

On the staged build, use a fresh browser with verified HTTPS, disable WAN
and cellular, sign in, select Map, and inspect the browser network log.
Verify imagery and topo at staged zoom levels, native position display,
layer switching, empty/missing manifest behavior and tile service errors.
Confirm no external map requests and compare tile bytes to the original
store. Repeat on a promoted standby.

**Browser trust characterization (Epic 2.1; handset results pending).**
Before entering credentials, confirm the deployment's network and server
with the administrator. On a previously unconfigured Android Chrome and
iOS Safari device, turn off cellular data and disconnect the node's WAN.
Open the portal's browser compatibility link, which serves the diagnostic
at `https://ots.<domain>/browser-check.html`. Record whether the page
opens without a certificate warning. This check is for a phone with the CA
installed: a participant's phone does not have it, and shows the one warning of
step 3. Stop on a warning and record the failure.
Check the device clock, configured hostname and approved CA.
Do not enter credentials on an unverified connection.

Record the connection protocol, secure-context status, API availability
and permission status shown by the page. With consent, press Test location
once and record only its outcome. Denied permission, unavailable location,
timeout and insecure context are distinct outcomes. The page neither
reads nor publishes the coordinates. Repeat with the permission refused
and then granted, and on both sides of authority recovery when available.
The diagnostic is not a TAK browser client.

On the administrator's node, inspect the existing public server
certificate without changing it:

```sh
cert=/var/lib/ots/ca/certs/opentakserver/opentakserver.pem
openssl x509 -in "$cert" -noout -dates -ext subjectAltName
openssl verify -CAfile /var/lib/ots/ca/ca.pem \
  -verify_hostname "ots.<domain>" "$cert"
```

Replace the example service name with the configured domain. Record only
the verification verdict, name match, validity and browser/device
versions in evidence; never commit the actual certificate. The native OTS
server certificate is issued for `opentakserver`, not `ots.<domain>`
(OTS 1.8.4, blueprints/cli.py, issue_server_certificate). Installing the
root alone therefore does not resolve the browser hostname mismatch.

**Local CA trust (administrator preparation).** Before web sign-in or backup,
verify the service name and certificate chain. If necessary, prepare a
separate web-server leaf under the existing exercise CA. Do this locally
on the authority, with the correct date/time and existing OTS CA intact.
Use the deployment's actual service name, not the example below.

```sh
cd /opt/fml-ftx/repo/os/ftx-2027-iec
sudo sh ftx-browser-tls.sh renew /var/lib/ots/ca ots.ftx.lan
sudo sh install.sh --configure
sudo nginx -t
sudo sh ftx-browser-tls.sh export-root /var/lib/ots/ca ots.ftx.lan > exercise-root.cer
openssl x509 -inform DER -in exercise-root.cer -noout -fingerprint -sha256
```

OpenSSL prompts locally for the existing CA key passphrase if required.
The leaf has the exact service DNS SAN and serverAuth usage, a separate
private key and a 90-day prototype validity. Every `install.sh` run,
`--configure` included, renews it (`ftx-browser-tls.sh renew`) when it is
missing, no longer verifies, or ends within 30 days. Nothing renews it
between runs, so run `sudo sh install.sh --configure` again in the month
before the exercise. Only 443
selects it; the native 8089, 8443 and 8446 certificates and OTS JWT key
are unchanged. Configure selects a valid existing pair or retains the
legacy certificate with a warning; an invalid pair is not treated as
trusted. Recheck the actual served certificate after configure. The pair
is inside the existing replicated CA directory, so restored authority
state can reuse it without issuance. The disposable restore lab checks
the browser endpoint. Verify the actual replacement host after takeover.

Distribute only the public DER root file using a trusted in-person
transfer. Confirm its fingerprint independently with the administrator
before installation. Never trust a root solely because an unverified
webpage supplies it, and never export the CA private key.

- Android: Settings > Security & privacy > More security settings >
  Encryption & credentials > Install a certificate > CA certificate.
  Menu wording varies; see [Pixel certificate guidance][android-ca].
- iOS: open the verified certificate file, install the downloaded
  profile in Settings, then Settings > General > About > Certificate
  Trust Settings, and enable full trust for the exercise root. See
  [Apple certificate trust guidance][ios-ca].

[android-ca]: https://support.google.com/pixelphone/answer/2844832
[ios-ca]: https://support.apple.com/en-us/102390

Device-wide root trust has consequences beyond MULE. Obtain participant
consent, do not override managed-device policy, and remove the exercise
root and any associated profile after the event. Reopen the HTTPS
diagnostic without bypassing a warning and repeat the location test with
WAN and cellular data disabled. If trust, name, time or GPS still fails,
retain the existing native enrollment path; do not bypass verification.

For an expired or intentionally replaced leaf, archive the existing
`/var/lib/ots/ca/ftx-browser` directory securely before issuing another
leaf, then reconfigure and verify. No internet issuance, renewal, public
domain or new CA is required. Do not remove or replace the OTS CA itself.

**The setup wizard (*lab-tested; in progress*).** `https://mule.local/setup/`,
signed in with the administrator's password, picks the area of operations (map
click, latitude and longitude, or MGRS), pulls its maps when the node has
internet, and makes accounts for others. Before a pull it estimates the size
and the time from a sample of tiles over the node's connection, and warns when
the card cannot hold it. Access nodes get the host's maps by themselves: a node
with internet downloads the same area itself, and one without copies it from
the host, but only over the Wi-Fi mesh or an Ethernet cable, never HaLow
(`FML-ADR-092`). So stage the maps before the nodes spread out: with the nodes
side by side on the Wi-Fi mesh, or joined by cable. A node that reaches the host
only over HaLow copies no maps and says why in
`/var/lib/fml-ftx/setup/staging/sync-waiting.txt`; it carries on from where it stopped
once a Wi-Fi or cable path is back. An entry in the host's map list whose
file is not its map id's own store (`<id>.mbtiles`) is copied nowhere, and the
reason is in `/var/lib/fml-ftx/setup/staging/sync-refused.txt`. The node checks only
its first hop: on a line of three nodes, a Wi-Fi first hop with HaLow beyond it is not caught
(`UNVERIFIED`). What the wizard does not do yet is in backlog item B-16.

If the wizard reports **Administrator sign-in unavailable**, wait for
the local TAK service to recover. Select **Return to sign-in** and try
once. Repeated attempts still count toward the sign-in limit. Keep the
existing administrator password. A setup or role transition can also
keep the wizard unavailable. Follow the recovery checks before returning
the node to service.

The map works like any other: drag, pinch, and tap to put the pin, or search for an
address, a ZIP code or a place. Searches go through the MULE to the US Census Bureau
and OpenStreetMap, which see what is typed. Without internet, type the position.
The pin fills the centre field. Confirm the coordinates
before choosing **Show the area and its size**. If tiles are missing,
enter a known position instead. The map scales with the available width.

**Internet for a map pull (*untested on a Pi*).** Plug a phone into the node
by USB with USB tethering on, or a USB Ethernet adapter cabled to a router.
The node takes an address by DHCP on that link for itself only; nothing is
forwarded to the exercise Wi-Fi. The node's own Ethernet port (`eth0`) is part
of the exercise network until **Use the network port** is pressed (section 6). On Raspberry Pi OS,
NetworkManager may also try to manage the tethered link; owner test B-17
checks the wizard shows "Internet for a map pull: yes".

**Starting points (*simulated; not on a real phone*).** Points every phone gets, now
and when it joins. You can skip this, and come back at any time. On the host's setup
page, open **Choose starting points**:

1. **Add from places:** pick a kind, search if you like, tick places and press **Add
   the ticked places**. It needs the places below on the node first.
2. **Add your own:** search, tap the map or type a position, then a label and a note.
3. **Check and share:** name the list and press **Share with every phone**. Until then
   nobody has it, and your choices are lost if the node restarts.

- At most 50 points, all in one list. They do not go over LoRa.
- To change or remove one, open the page again and share again. A removed point comes
  off every phone, and so may the same place in a person's own places layer.
- If someone edits or deletes a point later, theirs is the one that stays.
- The standby holds the list, so a takeover keeps it.

**Sharper pictures (*run on a virtual node; not yet on a Pi or a phone*).** The
page that confirms the area also offers **Get sharper satellite pictures after the maps**,
ticked. The maps finish first and people can use them. Then, while the node has
internet, the satellite map gets sharper by itself, one square of about 1.9 km after
another:

1. Places typed in **Places that matter most**.
2. The starting points every phone gets.
3. Squares with the places ticked below: hospitals count most, then airfields, shelters,
   fire and police stations, and so on (`WEIGHTS` in `ftx_sharper.py`).
4. The rest of the area, from the middle out, as far as the space goes.
5. If there is still space, the squares of 1 to 3 again, one zoom closer (at most
   300), and only where the photo is finer than 0.45 m a pixel: at the end of 2026 that is
   so in Colorado and Kansas, and not in California, Texas or Wyoming.

**All maps together take 20 GB at most, unless you choose another size** (Program Owner,
2026-12-29: a 32 GB card holds the software, the maps and some space for files). A 50 by 50
mile area with all five steps is about 16 GB. At least 3 GB always stays free on the card.
Older maps on the node count too, so on a node with a full map from before, reset it or
choose more.

A square took 22 to 26 s on a virtual node with a fast connection (2026-12-29), so the
squares that matter are done first, in minutes to hours, and a whole 50 by 50 mile area,
about 1,800 squares, in about half a day. Each needs 3 to 5 MB. A Pi or a slow connection takes longer.

The first 30 squares go into use together, then larger groups. Nobody has to do anything
on a phone: the map stays the same one, and a square that is not sharp yet shows the
basic picture enlarged. The setup page says how many squares are done, and **Stop** keeps
the finished ones. A restart, or internet that comes and goes, only delays it. Other nodes
copy each group, over the Wi-Fi mesh or a cable only. For a map that is already here, open
**Make the map here sharper**.

**Let it finish before people join, if you can.** iTAK keeps the pictures it has shown,
also after it is closed. A place somebody looked at while it was still blurred may stay
blurred on that phone (seen 2026-12-29, BB-117). Other TAK apps are not tested. So start
the day before, and give people their setup when the page says that all squares are done.

The photos are NAIP, public domain, cut by Microsoft's Planetary Computer, which learns
where the area is. They cover the 48 connected states. Zoom 19 is made only on a
computer, with `tools/ftx-map-photos.py`.

**Places on the map (*simulated; packages made off the node opened in iTAK*).** The same page
that starts a map pull lists kinds of place, such as hospitals, fuel and water
plants, in three tiers. Nothing is ticked for you. Tick kinds, or a whole tier,
then **Start the map pull, with these places** or **Get only the places**. They
cover the 100 mile square, not just the area of operations. Do this before the
exercise, with internet.

- The ticks replace the places on the node. With none ticked, they are removed.
- The host page shows each kind: how many and when, none listed, or that it
  failed. After a failure it keeps the older copy, if that was for the same
  area. Run it again later for what failed.
- "A usual list did not answer" means one of the kind's lists failed, so the kind
  may be incomplete. Run it again later to get the rest.
- A possible shelter site is a building once listed as one. None is known to be
  open.
- Bridges are only those closed or with a posted limit. A bridge that is not
  shown may still be closed.
- The other nodes copy the places over the Wi-Fi mesh, HaLow or a cable. Over
  HaLow a large set takes some minutes.
  Check the places page of each node: a node that was off shows an older date.
- Many places come from volunteers or business listings that nobody has checked,
  and a tap on the place says which. Some are closed, misplaced or shown twice,
  and some real ones are missing. A hospital that two lists name differently,
  close together, is one pin with the fuller name (*simulated only*). A
  drinking-water plant may be placed at the utility's office. No list says which
  hospitals have an emergency department.
- A big city takes longer. All kinds for a square round New York took about five
  minutes and at least 350 MB of data on a fast connection; a rural square took
  under one minute. A phone's data plan pays for that. Ticking fewer kinds uses
  less.
- "(may not be a station)" after a police or fire entry marks a training site, a
  special unit or an office. Help may not be found there.
- **Places with notes in ATAK and WinTAK** (*simulated only*) is off until you turn
  it on, under Places on the host page. Off, ATAK takes every kind in one file, as
  map layers, which cannot take a note. On, ATAK and WinTAK take the same packages
  of markers iTAK does, one for each kind, so a person can add a note to a place.
  The other nodes follow within a few minutes. No ATAK or WinTAK has imported them
  yet, nor TAK Aware or TAKX; the browser map shows no places. Try one phone
  first, and turn it off again if the markers do not show.
- Keep the files within the exercise teams. They mix sources with different
  licences.
- The sources the page names learn roughly where the area is.

Leave every kind unticked for the exercise unless owner test O-24 has passed.

**Blocking a participant (*lab-tested*).** In the wizard, open **Accounts** under
**People** and press
**Block** (or disable or delete the user in OpenTAKServer's web page). The
phone's certificate stops working the next time it connects to port 8089:
OpenTAKServer looks the account up by the certificate's name and closes the
connection of a blocked one. A connection already open carries on until then;
check the account name and the result in the wizard. A confirmed TAK
account change covers all its devices. If the result is unconfirmed,
refresh the list before retrying. The account state alone does not prove
that the data service or an existing connection has stopped. Let the
blocklist update finish. If the page reports a pending action or an
unconfirmed reload, choose **Refresh accounts** after the update.
An unreadable account list does not confirm a change. Omitted accounts
keep earlier certificate blocks. Verify identity before reusing a name.

To end existing native connections, select **Review disconnection**.
Verify the account state and warn participants over the independent
fallback. **Cancel** leaves the connections alone. **Disconnect everyone
now** requests a restart of the native TAK connection service for everyone
on this host, including the gateway. A review is valid once in the same
administrator session. If refused or expired, check Accounts again.
Verify the service restarted, the blocked phone loses access and an
allowed participant reconnects and receives a fresh message. Check
browser and personal radio access separately. **Unblock** restores
the account.

The same certificate is also refused on port 8443, where phones fetch data
packages, missions and the list of who is on the network. OpenTAKServer itself
checks only that a certificate on 8443 is signed by its CA, so the wizard
keeps a list of blocked accounts that the node's web server refuses
(*lab-tested*). A block made in OpenTAKServer's own page reaches 8443 the next
time the wizard's page is opened, so block from the wizard.

### Your own TAK package (*simulated only*)

On the setup page, **Your own TAK package**, **Upload a package**, pick a data
package (`.zip`) made in ATAK or WinTAK, and select **Upload and offer it**. Do this
at setup or later. The node checks it first: it must be a zip, hold a TAK
manifest (`MANIFEST/manifest.xml`), have no file that would land outside the
package, and be 50 MB at most. A file that fails is not kept, and the page says
why and what to do. One package at a time: a new one replaces the old, and
**Stop offering it** removes it.

The package is kept on the host and copied to the standby with the phones' own
files, over any link, so it is still offered after a takeover. People who join
are offered it in step 3, **Layers**, of their connection page and the join page:
its name, its size, **Download the administrator's package** and how to import it
in their app. Step 3 shows it even on a node with no places. Nothing in it is
opened or run on the node, and it is not sent to the TAK server: each person
imports it in their own app.

| App | How it is offered | Tested |
| --- | --- | --- |
| iTAK | Layers, the plus sign, Add Mission Package | No |
| ATAK | Share the download to ATAK | No |
| WinTAK | Import Manager | No |
| TAK Aware, TAKX | A download only | No |
| Browser map | Not offered: it cannot import a data package | Not applicable |

### Live video (B-51)

One person at a time shows everyone what their phone's camera sees. It is off
until the administrator turns it on: setup page, **Live video**, **Turn on**.

**To share:** on the map in the browser, **Live video**, **Share my camera**,
check the picture, **Start**. The page says **You are live** and how many are
watching. Sharing ends on **Stop**, after 30 seconds without a picture (a locked
phone or another app), or after 15 minutes without a tap on **Keep sharing**. The
administrator can stop it from the setup page.

**To watch,** at most 8 people at once:

| With | How | Tested |
| --- | --- | --- |
| The browser map | **Live video**, **Watch** | Chromium, `SIMULATED` |
| ATAK | Menu, **Video**, the download button, the server, tick **Live camera**, **OK**. Then tap it. Once is enough: the entry stays | ATAK 5.5.1.8 on an emulator, `SIMULATED` |
| iTAK | **Video Streams**, plus sign, **Download from Server**, **Live camera** | A test video by the same method on a real iPhone, not this entry |
| WinTAK | **Live camera** from the server's video list | A test video by the same method on a real PC, not this entry |
| TAK Aware, TAKX | The same address, `http://ots.<domain>/live/index.m3u8` | Not tested |

WinTAK opens every video in its list to draw small pictures, so an open list
counts as one person watching.

There is no sound. The node records nothing unless **Recordings** is on (below).
Someone who watches can record their own screen. Anyone on the exercise Wi-Fi can
watch.

The TAK apps' video list holds the live camera and nothing else. Clips that a test
or an app once added to OpenTAKServer, and recordings, never appear there: on
2026-12-30 old test clips stood beside the live camera in iTAK and looked live
(`SIMULATED` with OpenTAKServer 1.8.4's own code; untested in ATAK, iTAK, WinTAK,
TAK Aware and TAKX since the change).

### Recordings of the live camera (*simulated only*)

Off until the administrator turns them on: setup page, **Radios**,
**Recordings**, **Turn recordings on**. Then each turn with the camera is one
recording, from **Start** to the end of the turn. A new turn is always a new
recording; none is overwritten.

- **The person is told first.** Before **Start**, the page says "This is recorded.
  The MULE keeps it 30 days as the exercise record." If recordings were turned on
  after the page said they were off, **Start** is refused once, the note changes,
  and the person taps **Start** again. While sharing, the page says **You are live
  and recorded**.
- **Room.** At most 2 GB, and never the last 3 GB of the card. When either is
  reached, recording stops, the live video goes on, the person is told, and the
  setup page shows **Recordings: on, stopped: no room**. Delete some to record
  again from the next turn. A turn that began unrecorded is never recorded later.
- **The recordings page.** **See the recordings** lists each one as, for example,
  "ALPHA, Sat Jan 23, 14:32, 12 minutes, recorded", newest first, in the node's own
  time. Each plays on the page or downloads. A turn longer than an hour is in parts.
  Only the administrator signed in to the setup page sees it.
- **Kept 30 days,** as the exercise record, then deleted by the node. A node whose
  clock was never set deletes nothing. **Delete** asks first, and the one being
  recorded cannot be deleted. The host's teardown deletes them all with the rest of
  the record.
- **Where they are.** On the node that made them, in
  `/var/lib/private/ftx-video/`, readable by the video program alone. They are
  never copied to the other node. After a takeover the new host's page says that
  the earlier recordings stay on the other node; they are kept and deleted there
  on the same 30 days.

| Shown in | Tested |
| --- | --- |
| The browser map, the person who shares | The note and the refusal, `SIMULATED` (unit and Node tests) |
| The setup page, play and download | `SIMULATED` with synthetic files; no browser has played a real recording from it |
| ATAK, iTAK, WinTAK, TAK Aware, TAKX | Never: recordings are not in their video list |

`test/ftx-2027-iec/recording_run.py` records with the real MediaMTX 1.23.0 and
ffmpeg as the phone: two turns gave two files that play, a MediaMTX killed in the
middle left a file that plays with the last second lost, and no room stopped the
recording while the live video went on (`SIMULATED` on an x86 computer, 2026-12-30).
A real power cut on a Pi, a phone's own camera and 20 phones chatting while it
records are not tested.

A new install brings the video program. `install.sh --configure` downloads
nothing, so a node updated that way shows **Live video: not installed**. To add
it, download the file `ftx_freeze.py` names for this node (`mediamtx_v...`), check
it against the SHA-256 in `install.sh`, unpack it and copy `mediamtx` to
`/opt/fml-ftx/bin/` with mode 0755. The page offers video at once.

Video runs on the TAK host over the ALFA link. When only HaLow or LoRa connects
the nodes, it stays off and the page says why. After a takeover the new host
offers it, and the person sharing taps **Start** again.

### Push-to-talk voice (*simulated only*, B-44)

One channel for everyone who has the **Voice** panel open on the map in their
browser. Off until the administrator turns it on: setup page, **Radios**, **Voice**,
**Turn voice on**. It is an extra, not a radio net: nothing that matters may depend
on it, and it does not reach the handheld radios (`FML-ADR-067`).

**To listen:** map in the browser, **Voice**, **Listen**. **To talk:** hold **Hold
to talk**, or hold Space or Enter on a keyboard, and let go to stop. The page shows
who is talking.

- One person at a time. While one talks, the others' buttons are greyed out and the
  page names the talker. A turn ends when the talker lets go, after 2 seconds with
  no sound arriving (a locked phone, a lost link), or after 30 seconds. After a turn
  that ran out, that person waits 5 seconds, so that someone can answer.
- At most 10 people in voice at once in browsers, and 10 more in ATAK voice; the next
  is told to try again soon.
- About 24 kbit/s of Opus to each listener, encoded by the browser itself. The node
  passes on at most 40 kbit/s from a talker, and drops the oldest sound for a
  listener more than 0.4 s behind: late speech is worse than a gap.
- Not recorded. The node keeps nothing of what is said.
- Sent behind emergencies, chat and positions, and ahead of maps: its own port,
  8447, marked like chat for the Wi-Fi's video queue (`ftx_first.py`). Never over
  LoRa. Off over HaLow alone: someone whose link to the TAK host is only HaLow is
  told so, until voice over HaLow is measured.
- It runs on the TAK host. After a takeover the new host offers it, and people tap
  **Listen** again.

**Browsers.** The page asks the browser whether it can encode and decode Opus
(WebCodecs `AudioEncoder.isConfigSupported()`). One that cannot says "Voice does not
work in this browser." Safari encodes Opus from iOS 26. On an iPhone, voice may stop
when another app is in front or the phone is locked, and the page says so.

Voice uses port 8447 of the TAK host, with the same certificate as the map. A
browser that showed a certificate warning for the map may need to accept it for
this port too, which a voice connection cannot ask for: the panel then says
**Voice did not connect** and offers **Open the voice address**, a page where the
warning shows once. Firefox keeps such an exception for each port.

| App | Voice | Tested |
| --- | --- | --- |
| The browser map | **Voice** panel | Relay and page logic `SIMULATED`; no real browser or phone has talked |
| ATAK | The Vx plugin, once **ATAK voice** is on (below) | With a plain Mumble client (pymumble), `SIMULATED`; with Vx, untested |
| iTAK, WinTAK, TAK Aware, TAKX | No. Their people can use the browser map on the same phone or PC | Not tested |

`test/ftx-2027-iec/voice_run.py sim` sends ffmpeg's Opus at 24 kbit/s through the
node's own nginx settings and the relay: two browsers hear each other packet for
packet, one cannot cut in, a talker is cut off at 30 seconds and told why, and ten
people taking turns for 2 minutes lost no packet and none came later than 0.2 s
(`SIMULATED`, loopback on an x86 computer; the relay used about 6 % of one
processor there). Not tested: a real browser or phone, the Wi-Fi, a Pi, and chat
on time while 10 people listen (validation part B and C).

**ATAK voice** (*untested with Vx*). A switch of its own under **Voice**: **Turn
ATAK voice on**. The node then runs Debian's `mumble-server` for ATAK's Vx plugin,
joined to the same channel. Off, nothing listens on its port. The card then shows
what to type in Vx's Voice Preferences: the server (the TAK host's address), port
64738 and a password the node made once, like `abcd-efgh-jkmn`. Each Android phone
types them by hand: the voice settings in the Android file (B-101) wait for O-23,
which finds Vx's setting names. The phone needs the TAK server's certificate
installed as a CA certificate first (`VOICE-BENCH.md` section 2).

- The browsers show in Mumble as one person, **Browser-map**, and the node's own
  watcher as **SuperUser**. Browser users hear whoever in Mumble talks first, by
  name, for 30 seconds at most; while one of them talks, nobody in a browser can cut
  in, and the other way round. Mumble itself has no turns: people in Vx hear each
  other at any time.
- Someone whose link to the TAK host is HaLow alone is put out of Mumble within
  about 5 seconds, with the reason.
- The server refuses recording (its `allowRecording=false`), has no database on
  the card, and listens on the TAK host's address alone. Its port, 64738, goes
  behind chat as the browsers' voice does.
- A new install brings the package. On a node updated with `install.sh
  --configure`, the card says **ATAK voice is on but not running**. To add it:
  `sudo apt-get install mumble-server`, then `sudo systemctl disable --now
  mumble-server` (the node runs it itself), then `sudo systemctl restart
  ftx-voice`. The start of `ftx-voice` copies the TAK server's certificate. A
  standby that had it when `ftx-voice` started runs ATAK voice after a takeover;
  if its card says **not running**, restart `ftx-voice` there too.

`voice_run.py mumble` runs the node's own code with Mumble's server 1.5.735 (the
version Debian 13 packages, here from Mumble's own image) and pymumble 1.6.1 as the
phone: two browsers and the Mumble client heard each other, each way, and were shown
who talked; neither side could cut in; a client on a link made slow was put out; a
wrong password was refused (`SIMULATED`, 2027-01-01). Broken on purpose, it said
FAIL. Not tested: Vx, ATAK, a phone, the Wi-Fi, a Pi, Debian's own package.

### The TAK-style browser map (*simulated only*, B-111 to B-114)

The map in a browser can look more like a TAK app, for people who know ATAK or WinTAK
but join without one. Off until the administrator turns it on: setup page, **Radios**,
**TAK-style map**, **Turn the TAK-style map on**. People see it when they next open or
reload the map. Off, the map is as it was.

- **Always dark,** whatever the phone says, and the map a little dimmer.
- **A north badge** at the upper left. The map is always north up: there is no Track
  Up and no compass.
- **Your own box,** above the buttons, at the right where there is room: your name as
  everyone else sees it (for example "ALPHA (web)"), and Connected or Not connected. After
  **Find me**, also where your phone says you are, in decimal degrees, how sure it is,
  and its speed and heading when the phone gives them. A blue arrowhead marks you.
  Only your own screen shows this: nothing new is sent. **Share location** works as
  before, once, when pressed.
- **The centre** of the map in decimal degrees, lower left. No MGRS.
- **People as circles** in their team's colour, with ATAK's role letter (TL, HQ, S, +,
  FO, R, K9; none for a team member), the name underneath. Someone not heard for 2
  minutes is dimmed and says how long ago, as before. A camera keeps its own picture.
- **Tap a person** for a short card: name, team and role, when last heard, then
  **Chat**, **Centre** and **Close**. **Chat** opens chat with that person chosen in
  **To**. It shows only when chat is open to this account.
- **People,** a fifth button: everyone on the map by name, with team and when last
  heard. A tap opens their card.
- **Show on the map,** in the layers menu: switches for **People**, **Points and
  circles** and **Lines**. They change only this screen.

It reads one more field from the node, the person's own name, only while the switch is
on and only for that person. The switch goes to a replacement host with the rest of
the settings. It is a simpler map than a TAK app: it has no Alert, no radial menu, no
drawing and no points of its own, and it does not follow your position. Use a TAK app
or your radio for an emergency.

| App | TAK-style map | Tested |
| --- | --- | --- |
| The browser map | The switch, the parts above | Node tests and Chromium page checks on GitHub, `SIMULATED`; no real phone or person |
| ATAK, iTAK, WinTAK, TAK Aware, TAKX | Not changed | Not applicable |

## 9. Offline maps on phones (*untested on phones*)

- **ATAK, main path: the live map.** The ATAK file a person joins with
  already holds each map's live source (B-7, `SIMULATED` on ATAK 5.5.1.8), so after
  joining they pick the map in ATAK's map list (the map icon,
  **Mobile**). Maps added after the file was
  made are not in it, and neither is anything in the iTAK file. Otherwise tap
  "live map" on the portal
  (`http://maps.<domain>/sources/<id>.xml`) and share the file from
  Chrome's Downloads list to ATAK, or copy it into `atak/mobac/mapsources/` (where ATAK's
  imagery scanner looks for map source files), then pick it in the map list. Each node answers
  `maps.<domain>` with its own address, so a phone loads tiles from the node it
  is connected to and keeps its map when HaLow between the nodes drops.
- **ATAK, for leaving Wi-Fi: the offline copy.** Anyone who may walk out of
  range also needs the whole map file. It comes by cable only, so that nobody
  slows the Wi-Fi with gigabytes (Program Owner, 2026-12-22):
  1. Unplug any mule-to-mule cable and connect a laptop to the MULE's Ethernet port.
  2. Wait up to a minute, then open `http://169.254.77.N/`, N being the node's number,
     and download the map. The laptop needs no address set.
  3. Copy the file to the phone's `atak/imagery/` folder, or open it with ATAK. It then
     works with no network.

  A phone with its own Ethernet adapter may get no address this way (*untested*).
- **iTAK, live map:** save each map's source file from the join page or the
  portal. In iTAK open Settings, Map Source, the plus sign, Add Map Source, and
  pick the file; once for each map. Add Map Source takes the `.xml` file only: a
  zip of them fails with an XML error. On 2026-12-22 the Program Owner's iPhone
  (iTAK 2.12.3) added both maps with this menu and drew them from a bench node; the
  files came from this session, not from the join page. In September 2026 the Program Owner's
  iPhone used the same kind of file. The file held only an address, over plain
  `http`; the phone then fetched the tiles from the bench node and kept copies
  (`docs/evidence/TBR-MAP-01/`, 2026-09-04 and 2026-09-05). How that file
  reached the phone was not recorded.
- **Close-up views.** A map source names up to 5 zooms more than the map holds, to
  zoom 21 at most, and the node enlarges its deepest picture for them (BB-87). They
  look soft and show no new detail; for real detail, pull the map to a deeper zoom.
  An area saved on a phone may now include those zooms and take longer to save
  (*untested*). A phone that added a map before this change keeps its old file:
  delete that map in the app and add it again.
- **Map speed.** The node always sends the zoom a phone asks for where the map has it,
  and enlarges the closest it has everywhere else. It keeps the enlarged tiles it has
  made on its card, 512 MB at most, and a phone may keep a tile for an hour. After you
  replace a map, a phone can show the old close-up pictures for that long (B-63).
- **iTAK, offline copy:** with the live map selected and the phone on the MULE's
  Wi-Fi, use iTAK's download-area tool. iTAK does not document MBTiles import.
  Its menu has "Import Saved Maps"; what that accepts is not known. Record the
  result either way (owner test O-6).
- **Places (*on Android, seen only on an emulator*, O-24).** On the node's page open
  **Places**.
  - ATAK: **Download all places** (tap **Keep** if Chrome warns), then share
    `places.zip` from Chrome's Downloads list to ATAK. With places with notes on,
    each kind instead, as for iTAK; WinTAK then takes each kind by Import Manager.
  - iTAK: download each kind, then Layers, the plus sign, Add Mission Package,
    Local Device, and pick the file. One at a time. Show or hide each under
    Layers, Packages.
  - On Android each kind is a layer to show or hide. When the area or the ticked kinds
    change, delete the old place layers in the app first: the node cannot.
  - Notes: a note a person adds to a place stays on that phone. Neither the node nor
    iTAK sends it by itself (seen on an iPhone that was connected). It was kept
    after iTAK restarted; a new import of that kind may
    lose it, so write it down first. If a marker is sent, it goes over any link the
    phone's messages use, LoRa included, where about three go out in ten minutes.
  - A sent note replaces the one others have for that place, so add to it rather
    than starting again. A phone that was disconnected, or joins later, is sent
    the latest version of each point shared with everyone, once, when it connects
    (*simulated only*).
  - A note can say what a team found, so treat it as exercise information. When the
    exercise ends or a phone is handed on, delete the place packages from the app.
    The node cannot delete them, and cannot reach a lost phone.

## 10. Day-of checks

- `http://status.<domain>/` on each node: every line green, once a TAK phone is
  connected and every node is on.
- Two phones on different nodes see each other's positions and exchange a chat
  in All Chat Rooms.
- A message typed in a phone's Meshtastic app on the deployment channel appears
  in TAK chat from the gateway, and a TAK chat reaches the Meshtastic app.

### Before the exercise: what is on (*simulated only*, B-117)

On the setup page, open **Before the exercise**. It lists every feature that is off until you
turn it on, says which are on now, and leads to each switch. Off is a good answer: turn on only
what the exercise needs, and try it on one phone first.

### The Operations page and the log (*simulated only*, B-116)

**Name one person to watch the Operations page on exercise day.** It shows who was heard,
where, and which links between the MULEs work, in one place. It does not call anyone, and
nobody is told when it changes, so it helps only while someone looks at it.

**Open it.** On a laptop or phone, sign in to the TAK host's setup page
(`https://mule.local/setup/`) and choose **Operations** (`https://mule.local/setup/operations`).
Only an administrator signed in there sees it; no phone is given any of it. It reads the TAK
server's records and the MULEs' radios, changes nothing, and updates itself every 10 seconds.
It is laid out for a phone screen too.

**Read it from the top.**

- **An emergency** comes first: who raised it, how long ago, where (coordinates, then the
  distance and direction from the nearest MULE, to read out by radio), and "Call them by
  voice radio now". It did not call 911.
- **Needs you** lists what to act on: a MULE that can't be reached, a link lost or one way,
  a check that failed on the host, with what to do. "Nothing needs you" when there is
  nothing. "Not known" names what could not be read, which is never counted as working.
- **The map** is the topographic map, fitted to the MULEs, every emergency and everyone's
  last place today. **+** and **−** zoom by hand, to 19 at most; **Fit everyone** goes back.
  A hollow dot is someone quiet. Someone far from the rest is an arrow at the edge with name,
  distance and age. Lines are links between MULEs, not how far a signal reaches. A MULE is
  drawn at its nearest phone unless its place is set by hand, under the map.
- **People**, longest silence first: when each was last heard, how (on a MULE's Wi-Fi, by
  LoRa radio, in the browser map, or blocked) and how old their position is. Someone not heard
  for over a day is folded away under its own line.
- **Links between MULEs**: each as working, one way only, lost or unknown. A good Wi-Fi link
  carries video; a good HaLow link carries messages and positions, not video. Two MULEs with
  only a cable between them show that cable.

**What the words mean.**

- **Quiet:** nothing was heard from that person, by any route, for 10 minutes.
- **Quiet may only mean out of range.** A quiet person may have walked out of range, or their
  phone may be asleep. Call them by voice radio before anything else.
- **Not current since** and a time, on top: the page has had nothing new for over 45 seconds,
  and what is below it is old. Use voice radio until it goes. If it stays, look at the host's
  status page.
- **It never says that everyone is accounted for.** There is no list of who is expected
  (Program Owner, 2027-01-01: "No list"), so it lists only who was heard. Count people by
  voice against the paper roster.
- After a takeover, the new host says when it took over, and that what was sent in the minutes
  before may be missing.

**The log.** **Log**, under the Operations page (`https://mule.local/setup/operations-log`),
lists what happened, newest first, at most 300 lines: emergencies and their end, people heard
for the first time, going quiet and heard again, MULEs and links lost and back, then who wrote
to whom and who sent which pin. It never holds the text of a message. **Show** picks one kind.
Times are when the host learned of it, by its own clock. Its first line says when it began; a
line saying that the host "started again" marks a time where something may be missing, and so
does "TAK data can't be read". It is kept on the host that wrote it
(`/var/lib/fml-ftx/operations/log.jsonl`, about 2 MB, then the older half goes), so after a
takeover the new host starts one of its own. The host's teardown deletes it with the rest of
the record (section 13).

**On the standby's status page** (`http://status.<domain>/` on its Wi-Fi) two rows say whether
it still hears the main MULE on LoRa and whether it could take over, with the age of its copy.
While it cannot reach the host by Wi-Fi or HaLow, two more say whether and when a takeover
would start, and that people and emergencies can't be shown until it finishes: use the paper
roster and voice radio then. It shows no names or positions.

### What recovers by itself (*simulated only*)

Each node repairs the faults below without anyone touching it (backlog B-22).
Only the radio swap has been exercised, against simulated radios; none of it has
met hardware.

- **A service crashes:** systemd starts it again after a few seconds.
- **The Meshtastic radio is unplugged or dies:** the gateway stops and tries
  again every 10 seconds. Plug in the same radio or any other one; a different
  radio is set up to the exercise's channel by itself, in about 12 seconds in
  the lab, and becomes the node's radio. Before switching the gateway link,
  the replacement step saves the new radio name and the rest of `node.yml`
  together. After a power cut, leave the replacement connected and check
  the gateway on the status page. A listed USB device alone does not show
  that Meshtastic answered. Check replacement in O-21 and test delivery
  with a second radio before relying on the link.
- **A mesh radio is unplugged:** its `wpa_supplicant@` stops with it, rather
  than running on with no radio, and starts again by itself when that radio, or
  another on the same driver, is plugged back in (`SIMULATED`: a container with
  systemd and udev, no radio). A supplicant that crashes is still restarted
  after 5 seconds, and one stopped by hand stays stopped.
- **The gateway hangs** (BB-121): it starts again by itself in about 45 seconds,
  and nothing crosses LoRa meanwhile. Its radio works on a thread of its own, so a
  radio that stops answering no longer stops the rest. The log line `radio stuck`
  names the line it waited on, and if the gateway itself stood still, the journal
  holds every thread's stack: `journalctl -u ftx-lora-gw`. The status page shows
  **LoRa gateway kept running in the last hour** in red for an hour after each,
  with when and why. Twice on 2026-12-30 it stood for three minutes; the cause is
  not proven yet (`BENCH-BUGS-2026-12-21.md`, BB-121). *Simulated only.* Validation
  steps V-45 to V-47 stop it on purpose and watch it overnight.
- **The TAK server hangs but keeps running:** the host checks its connection
  and web ports every 30 seconds and restarts the stuck process after about 90
  seconds of silence. The status page shows "No TAK restarts in the last hour"
  as red for an hour afterwards.
- **A node's Wi-Fi stops taking phones while the node runs on** (pi-mule-2 on
  the bench, 2026-12-19): every node checks its access point every 30 seconds
  (`ftx-ap-health`) and restarts it after about a minute. Its status page shows
  **Wi-Fi taking phones** in red, with why and how often it was restarted.
  After three restarts in 15 minutes it stops and leaves the row red: restart
  the node or replug its radio. It cannot see a radio that reports itself up
  but sends nothing (*simulated only*). Validation step V-48 turns the access point
  off on purpose and watches it come back.
- **The whole node hangs:** the board's hardware watchdog reboots it after 15
  seconds (`RuntimeWatchdogSec=15s`, on every node since B-22). Owner test O-21
  checks the board has one. A bench test that it works, on a node with nothing
  in use and its card synced: `sudo systemctl show -p RuntimeWatchdogUSec`
  reads 15 s; then `sudo sync; echo 1 | sudo tee /proc/sys/kernel/sysrq; echo c
  | sudo tee /proc/sysrq-trigger` stops the kernel on purpose (the kernel's
  sysrq documentation: "c Will perform a system crash"), so nothing pets the
  watchdog any more. Expected: the Pi restarts by itself within about 15
  seconds of the screen or LEDs freezing, and comes back as the same node.
  Time it, and say in the result which board and which card. Not yet run on a
  Pi. Validation step V-49 watches it from another computer
  (`test/ftx-2027-iec/validate.py watch V-49`).
- **One mesh path drops.** The other path may keep the node reachable.
  Confirm service and path counters separately. An interface presence
  check alone cannot show a working association. Compare the separate
  **Expected mesh driver** row with the configured interface. If the
  driver differs, check for a swapped adapter or reassigned interface.
  An unknown result can mean an older manifest, an unreadable inventory
  or no driver module link. Check the installed configuration before
  testing the peer. A driver match does not establish association.

### When the TAK host is lost (*simulated only*; backlog B-26)

The gateway dates heartbeat receipt on the receiving node. If the
clock moves behind that timestamp, the observation cannot establish
silence or a current handover. Check both clocks and verify a fresh
heartbeat and one active authority before continuing O-22. The local
timestamp check does not protect against forward clock jumps or
guarantee that the standby copy contains the latest account changes.

The first client node (node 2) is the standby. Every 30 seconds it asks the
host whether its copy changed, and fetches it when it has: accounts, the
CA, settings, uploads and radio refusals. The host writes a new copy every 5
minutes, and at once whenever a participant is blocked or unblocked, so a
standby that can still reach the host has the block at its next check
(Program Owner, 2026-12-18).

Files that phones uploaded follow one by one after the accounts and points, so a
large one never holds those back. A file over 50 MB waits while HaLow is the only
path, and the TAK server refuses an upload over 50 MB (`FML-ADR-092`).

**A block the copy does not have.** If the host dies after a block and
before node 2 has fetched the copy with it, the blocked person could sign in
to node 2. Each host heartbeat names the host's blocklist, so node 2 knows
when its copy is older: it still takes over, because the host is gone, and
its status page shows **Blocked list current after takeover** in red. When
it does, open the new host's setup page and block that person again
(*simulated only*). Both nodes
need their Meshtastic radio for the takeover to be automatic, because the
host's heartbeat on LoRa is how the standby tells a dead host from a broken
HaLow link. The heartbeat goes on the nodes' own LoRa channel (channel 1,
`ftx-nodes`), which only the nodes' gateway radios carry, and with a keyed
hash and a counter, so a participant's radio cannot forge or replay it
(Program Owner, 2026-12-18). The key, `NODES_KEY`, is made on the host and
handed to each node it approves. Every node holds it, so a lost node can
still forge a heartbeat. A forged counter far ahead of the receiving node's
clock holds the host's own heartbeats off for 10 minutes at most; a counter
more than 10 minutes ahead is taken but not refused again as a replay until
that clock catches up (unit tests only). A node joined before 2026-12-18 has no key,
sends and accepts no heartbeat, and so never takes over by itself: set it up
again from the host's page. Node 2 counts the host's silence on LoRa only
while its own gateway has been running without a break: if its radio is
unplugged, or its gateway hangs or keeps restarting, it waits until the
gateway has run for the full 3 minutes, rather than take a deafness of its own
for a dead host (*simulated only*). A relay radio in between still repeats the
heartbeat unless it is a ROUTER left at its default rebroadcast mode
(section 7).

On the host, sign in to **Setup** and find **Backup MULE** under **MULEs**. Refresh
the page to read the time of the last copy in UTC. If it says there is no copy yet,
check the host clock, storage and export service. This time comes from the
host manifest. It does not verify archive contents. Below it the page says
whether node 2 holds the newest copy: node 2 names the copy it has each time it
asks for one, every 30 s. It says **No backup MULE is copying this one** when node 2 has
not asked for 2 minutes.
The export and pull timers run separately. Their intervals do not bound
data loss.

Before O-22, check for a successful pull after the latest account change.
A backup transfer requires HTTPS, the retained exercise CA and a matching
DNS subject alternative name on the host. The legacy `opentakserver`
certificate or a common name alone cannot satisfy this check. If TLS
verification fails, keep the trial isolated. Check both clocks, local DNS
and the served certificate against **Local CA trust** in section 8.
Confirm a new transfer before relying on the copy. A rejected download leaves
the last copy in place. It does not disable automatic takeover or make
that copy current. The initial cable join remains a separate trust gap.

A standby refuses a pull that goes backwards in takeover number or, within
the same takeover, export time. Conflicting archives with the same number
and timestamp require another export. A damaged local archive can be fetched
again. Before replacing the database, restore also refuses a copy older than
the locally recorded takeover number. Investigate a refusal using the
replica pull and failover logs. Check the active host and its clock, then
obtain a new export. Do not reset the takeover number to force recovery.

After a battery cut during local publication, node 2 checks its retained
copy before starting the LoRa gateway. The last committed manifest
selects the archive by checksum. If no matching, readable copy is
available or its takeover number is older than the local one, startup
waits. Keep independent communications available. This can delay host
heartbeats. Automatic takeover waits during recovery, including a planned
handover. A timer check that sees the interruption resets the IP silence
interval. Confirm a fresh heartbeat after recovery. Restore the IP link to the verified
host so the standby can pull a valid copy. Check the active host and
confirm the latest refusals before use. Do not remove the transfer
marker to force startup. Seek maintenance if the local manifest is
unreadable. The check applies only to interrupted publication. A normal
gateway start gives no assurance of backup health.

Update the gateway and takeover timer together. After reboot or upgrade,
confirm a new host heartbeat before relying on automatic takeover. The
timer ignores older wall-clock receipts. Both local elapsed times use a
monotonic clock. The IP outage record in `/run/fml-ftx-failover.json`
starts afresh each boot. The report's `state/failover.json` now shows
seconds on that local clock, unsuitable for comparing different nodes.
Check the calendar clock separately before trusting credentials.

For automatic takeover, the recorded host heartbeat and the standby
copy need the same takeover number. An older number than the local
record is refused. This applies to both a planned handover and silence
on both paths. If the timer reports a mismatch, keep the standby
isolated from participants. Identify the active host, confirm its
heartbeat and fetch a matching copy before retrying. Manual promotion
does not compare a heartbeat. Do not use it to bypass a mismatch.

Both paths check the local role and index under the replica lock before
restore. Only the designated standby can proceed. An interrupted transfer
holds both paths until recovery verifies the copy. If a promotion response
is lost, check the role, takeover number and running services before any
retry. A host refuses another promotion. That refusal does not establish
that the preceding restore and service restart finished. A reset can
leave the host role paired with its earlier takeover number. Isolate
that node, use independent communications and reconcile both nodes
before allowing service. Do not edit the counter to force agreement.

**Interrupted role change.** Install the updated units on both nodes
before exercising promotion or return. A node changing roles records
`/etc/fml-ftx/role.pending` before restore or step-down. A returning host
stops its TAK services and host gateway before saving its split copy.
Host startup and automatic takeover stay on hold while unresolved.
A completed install can release the hold on a subsequent boot only if
the role, index, number, rendered settings and live bridge address agree.
This local check cannot establish that the other host stopped.
If the power fails while a host steps down, the next start finishes the step
by itself (BB-70). If it fails while the standby takes over, the next start makes
that node the standby again. It then waits the full three minutes of silence and
takes over if the host is still gone (BB-67). The rest of this section is for a
hold that stays longer than five minutes after a start.

If a gateway radio was replaced during restore, verify the new radio on
the returning node. The role update keeps the latest saved radio name.
A saved name alone does not confirm that the radio responds.

If the hold persists, keep participants off the node. Use independent
communications to identify the current host. Preserve the split copy,
check for missing access changes and inspect the installation and service
logs. A partial restore or unknown role requires maintenance from a
verified recovery source. Do not delete the marker, edit the counter,
force a handover or use a lab install to release it. Check every service
after recovery. Earlier startup attempts can have failed before the
bridge was ready. Record any manual repair as an acceptance failure.

After a host steps down, verify a new successful pull before testing
handover back. The installer keeps the host's CA for this check. If a
previous deployment gave the replica token to other nodes, treat the
backup as accessible to them. Updating software does not withdraw prior
copies. Use fresh synthetic credentials on a clean exercise setup and
refer any earlier exposure to the owner before reuse.

These checks cannot detect a revocation that never reached the standby.
Compare restored access against the latest trusted participant record
before accepting shared service. If uncertain, keep the trial isolated
with synthetic accounts and use the independent communications plan.

- **The host is gone** (no answer over IP and no heartbeat on LoRa for 3
  minutes): with a matching copy, node 2 restores it, takes the host's
  address and restarts as
  the host, about a minute more, then asks whether another host answers before
  it takes the address (BB-37): for 15 s once its mesh radios have joined, a
  minute at most (BB-65). Phones reconnect by themselves with the
  certificates they have; phones that were on the old host's Wi-Fi do so once
  they are in range of node 2's. Anything newer than the last copy is lost.
- **IP is down but the host is heard on LoRa:** no takeover. The LoRa
  fallback carries positions and chat until IP service returns.
- **A planned shutdown of the host** (*simulated only*): sign in to **Setup**, open
  **MULEs**, and choose **Review handover**, then **Hand over now**. The setup
  page then takes no more changes, and nobody can join. The host writes a fresh copy,
  waits until node 2 says it holds that copy and every file people sent, and has it take
  over at once. TAK stops for about 2 minutes. Open the page again: it now comes from
  the new host. Switch the old one off when the page says that the standby holds the
  newest copy. The same without the page: `sudo python3
  /opt/fml-ftx/repo/os/ftx-2027-iec/ftx_failover.py handover`.
  - It needs a working Meshtastic radio on both nodes, and node 2 in reach. Otherwise the
    page says what is missing.
  - A file over 50 MB does not cross HaLow. With one missing on node 2 the handover stops
    and says so: connect the nodes by the Wi-Fi mesh or a cable first.
  - If node 2 does nothing for 2 minutes, or no new host answers within 6, the host goes
    on as before and the page says why. The log is `journalctl -u ftx-handover`.
  - Messages and points sent between the copy and the new host's start are not on the new
    host. The old one keeps them in `/var/lib/fml-ftx/split-<time>`.
- **The old host comes back:** before it takes the host's address it asks
  over the mesh, for up to a minute, whether another host answers for it
  (`ftx-host-gate.service`, BB-37). If one does, it takes no address and
  starts no DHCP, web or TAK server; about 2 minutes after power-on it saves
  what it holds to `/var/lib/fml-ftx/split-<time>` and restarts as the
  standby. With no mesh path it serves until it hears the new host's heartbeat
  with a higher takeover number, and then steps down the same way. Read why
  with `journalctl -u ftx-host-gate`. For a few seconds both may hold the
  address, and the new host can lose it: its 15 s check then takes it back
  (BB-104). If phones have no TAK 2 minutes later, restart the new host.
- **Every host start waits:** once a standby has been approved, the host
  waits up to a minute after power-on before phones can connect, even when it
  is the only host. A host with no standby starts at once. A host whose
  check fails says nothing on LoRa, so its standby takes over after 3 minutes
  (B-37).
- **Check it:** `journalctl -u ftx-failover` on node 2 says each 15 s why it
  waits or takes over; `cat /var/lib/fml-ftx/epoch` is the takeover number.
  Each node keeps its log across restarts, 200 MB at most (BB-64), so
  `journalctl -b -1` shows the start before this one.

### Starting both nodes after a takeover

Start the node that was host last, on its own. Wait until its status page
shows **TAK server reachable** in green, then power the other node. It finds the
running host and becomes the standby.

This is a precaution. The nodes now tell each other their takeover numbers
during the start-up check, and the one with the newer records becomes the host
even if both start together (BB-68). That passed 10 of 10 times on virtual nodes
(`SIMULATED`) and has not run on real ones. If neither serves after 5 minutes with
both on, power one off. If you do not know which node was host last, power
one node at a time with the other off, run `cat /var/lib/fml-ftx/epoch` on
each, and start the node with the higher number first.

### When a mule is lost to someone else (*simulated only*; backlog B-57)

Whoever has a lost host or standby can read its card: the Wi-Fi password, the keys
between nodes, the administrator password and the key that signs every TAK
account. To make those useless on the node you still have:

1. **Wait until that node is the host.** Its status page says so, about 3 minutes
   after the other one went silent.
2. On the administrator page open **A mule is lost**, then **Review starting
   again**. It shows the new Wi-Fi password: **write it down first**, because the
   Wi-Fi goes off right after. Choose a new administrator password and press
   **Start again now**.
3. Join the Wi-Fi with the new password. Add the people again, and let the radios
   scan the new channel code with **Replace**.

From a terminal it is `sudo python3 /opt/fml-ftx/repo/os/ftx-2027-iec/ftx_reset.py
run --yes`.

- **It cannot be undone.** Positions, chat, pins and accounts go. A copy is saved in
  `/root/ftx-record-<date>-<time>-lost` first, and if that fails nothing changes.
- **Maps, places, the exercise's name and its settings stay.**
- **A power cut does no harm.** Before the new settings are stored nothing has
  changed. After that the node finishes the work at its next start, before any
  Wi-Fi or TAK service runs.
- **Any other node** needs the new join code too. The lost one's no longer works.
- **It does not hide what was on the lost card,** or stop someone from reading it.

### Power cuts and the SD card (O-11)

The proposed field routine is plug in the USB-C power bank to boot,
unplug to stop and plug in a charged bank to resume. Physical recovery
is **UNVERIFIED**. Until accepted, use an orderly shutdown when possible.
Keep a tested spare image and an independent communications fallback.
Do not pull power on a live deployment to qualify a card.

#### Battery swap trial

1. Use disposable, recoverable copies on both Pi 4s with synthetic data.
   Record image, card type, bank and cable models, peripherals and RTC
   presence. Check that no PoE or other supply masks a cut. Start with
   a normal shutdown and cold start as the control. Confirm the node
   starts from USB-C without a login, network uplink or terminal.
2. Record the last confirmed configuration, node role and takeover
   number, approved node assignments, latest successful replica,
   enrolled and blocked access,
   refused radio, maps and persisted TAK records. Keep a separate list
   of operations in flight. Use synthetic labels and counts only.
3. Exercise unplug, bank replacement and normal bank exhaustion separately.
   First try idle, then interrupt an active update and repeat immediately
   after confirmation. Test the access node first, then the host with
   takeover inhibited by isolation, then a controlled takeover and
   former-host return. Include a simultaneous cold start. Use the approved
   radio configuration only. Record any intervention and time to usable
   service, including time to acquire a credible clock.
4. Compare against the baseline after every boot. Check for reset loops,
   power warnings, storage or database errors, read-only mounts, missing
   devices, incomplete settings and unexpected setup mode. Verify a single
   authority before reconnecting participants. If time or authority is
   uncertain, keep access isolated and investigate. With an RTC, verify
   retained time independently. Without one, check recovery after time sync.
5. Verify old devices remain denied, permitted devices reconnect without
   re-enrollment and fresh position and chat pass on Android and iOS.
   Check HaLow, Alfa 5 GHz and LoRa independently with alternate paths
   excluded. Confirm map and sensor freshness. Reconcile interrupted
   operations against the last confirmed state before retrying.

Stop acceptance on unexplained loss, silent rollback, duplicate actions,
reopened access, competing hosts, manual repair or unresolved power and
storage errors. Live sockets are re-established. A pending write may be
absent, but partially applied or falsely acknowledged changes fail.
After takeover compare against the last transferred copy as well as the
original host. Flag every missing confirmed change for owner disposition.

The local file flushes in `ftx_durable.py` cover setup inputs, the node registry,
individual access records and the takeover number. Restore also flushes the
copied files and their directories before publishing the host role. Check
upload contents and access records after reboot even if the filesystem
check passes. A flush error stops promotion. Keep that node isolated
until the database and files have been reconciled.
These steps do not make a database update, proxy reload,
configuration bundle or replication atomic as a group. See the
[simulated reset](VERIFICATION-AND-BACKLOG.md#power-interruption-o-11).

- **TAK history is not deleted on a timer.** OpenTAKServer's Delete Old Data
  job is off until an administrator turns it on in its Scheduled Jobs page; if
  turned on, it deletes markers, positions and messages older than one week by
  default (`OTS_DELETE_OLD_DATA_WEEKS`, OpenTAKServer documentation).

## 11. Adding a node

Write a new node file with the next `index` (up to 9) and its own `address`
inside the prefix, install it with the role-specific file and `--maps`, and
fit and start its HaLow HAT with the same mesh profile (section 5). Each node
hands out DHCP from its own /24, so
nodes never collide, and lets a phone that walks over from another node keep
the address it has. Only one node may have `role: authority`. The access
gateway relays during loss of IP service as described in section 7.

### Where the nodes are on the map

A node has no GPS, so the TAK map shows it at the phone it hears best (Program
Owner, 2026-12-21: it "should utilize the gps location of EUD with the strongest
RSSI. If no users are on a mule (dropped as a relay) it should use the location
of the last known / connected phone"). Nobody has to do anything.

- The marker is named after the node and moves at most every 30 s. Its remarks
  name the phone, or say "Last known" and the time. It is drawn 5 m east of that
  phone, so the person's own marker does not hide it.
- **It is not a GPS fix.** Expect it to be off by the distance to that phone.
- To drop a node as a relay, stand beside it with TAK open for a minute first.
- The last person to walk away does not take the marker along: a phone the node
  hears only faintly (`FAINT_DBM` in the gateway) does not move it. That limit
  is a guess until it is tried outdoors.
- A phone more than 50 km from everyone else does not move it (`FAR_M`). That needs
  two others to compare with, people or nodes; with fewer, the phone is believed.
- After a takeover, the lost host stays on the map as "(lost)", where it was last.
- They go to TAK over Wi-Fi. A short form of each also goes over LoRa once an
  hour, and within 10 minutes when it has moved 100 m or someone new is heard, for
  people on radio only (B-68). Tried 2026-12-29: two went between two mules' radios,
  and iTAK on an iPhone off the Wi-Fi showed both.

## 12. Troubleshooting

To send a problem back, run on each node
`sudo python3 /opt/fml-ftx/repo/os/ftx-2027-iec/ftx_collect.py --since 2h`
and send the file it prints. It holds the node's logs and network state with
secrets, account names, callsigns, uids and phones' MAC addresses and host names taken
out; it
still names the exercise and the nodes, so
keep it out of public places and out of this repository.

**Heat and power.** The status page shows each node's temperature: a warning from
75 C, red from 80 C, where a Pi 4 slows itself down. It also says when the power
supply is too weak. Each node keeps a reading a minute for a week in
`/var/lib/fml-ftx/heat/`, and the file above includes them. For one line a day:

```sh
python3 /opt/fml-ftx/ftx_heat.py show
```

A Pi does not measure the power it draws or what a battery has left. That takes a
USB-C power meter.

| Symptom | Look at |
| --- | --- |
| Phone gets no address | `journalctl -u dnsmasq -u ftx-hostapd` on that node; `ip link show br0`. |
| "Wi-Fi taking phones" is red | The row says why. `journalctl -u ftx-ap-health -u ftx-hostapd -k` on that node shows each check, each restart and any driver error. |
| Phone joins but `ots.<domain>` does not resolve | The phone is using cellular DNS: turn mobile data off. |
| Enrollment fails with 401 | User name or password; hyphens are not allowed in user names. |
| A device never appears | Duplicate callsign: the host's status page shows **No callsign used by two devices** in red and its setup page names the callsign; ask the second person to pick another. Otherwise the clock (positions dated before the server's time look stale). |
| No LoRa traffic in TAK | `journalctl -u ftx-lora-gw`; channel name and key; firmware 2.7.26; CLIENT role. |
| Markers about 3 km off | Channel position precision is not 32. |
| Maps blank | The map's `id`, format and zooms must match `deployment.yml`; `ftx-mbtiles.py validate`. |
| Nodes cannot reach each other | `iw dev halow0 station dump` on each node lists the other; `batctl meshif bat0 interface` shows `wlan1: active`; `batctl meshif bat0 neighbors` lists the other node; `bridge link` shows `bat0` in `br0`; `journalctl -u wpa_supplicant@wlan1`; `dmesg \| grep -i morse` for driver errors. |
| A radio is plugged in but does not answer | On a Raspberry Pi 4, `sudo /opt/fml-ftx/gw-venv/bin/python /opt/fml-ftx/repo/os/ftx-2027-iec/ftx_radio.py power-cycle` says what it would do; add `--yes` to cut USB power for 10 s. Every USB device drops, so a USB mesh link goes down for up to a minute, and an ALFA adapter can come back at USB 2 speed until the next restart. It does not help a radio with its own battery. |
| The LoRa gateway keeps restarting | `journalctl -u ftx-lora-gw`: "no Meshtastic radio plugged in" means no radio answered on USB. |
| "No TAK restarts in the last hour" is red | `journalctl -u ftx-heal` names the process restarted; `/var/lib/fml-ftx/heal.json` keeps the last 20. |
| Phones show connected to TAK but nothing new arrives, after RabbitMQ restarted | OpenTAKServer's connection handler does not reconnect to RabbitMQ. Within 30 s `ftx-heal` restarts OpenTAKServer and its two helpers, and the phones reconnect by themselves; the status page then shows "TAK services, after RabbitMQ restarted" as a restart (*simulated only*). If it does not, `sudo systemctl restart opentakserver.service`. |

## 13. After the exercise (*lab-tested on one node*)

Print the participant card, the recording notice and the administrator card
from [EXERCISE-CARDS.md](EXERCISE-CARDS.md) before the exercise; the drills
are there too.

**The record stays on the host for 30 days.** Program Owner, 2026-12-18:
"Keep alive / stored on primary host for 30 days after endex". For the
2027-01-23 exercise that is until 2027-02-22. Keep the host powered and out
of use until then; nothing in this build deletes the record by itself.

**At ENDEX, write the readable record** on the host, as root:

```sh
sudo python3 /opt/fml-ftx/repo/os/ftx-2027-iec/ftx_record.py
```

It reads the TAK database without changing it and writes a new folder
`/root/ftx-record-<date>-<time>/` that only root can read, holding
`report.html` (one page for people without TAK: a map, who was where and when,
pins and chat; opens on a phone with no signal, and prints), `positions.csv`,
`chat.csv` and `pins.csv` (open in a spreadsheet), `tracks.kml` (one
track per callsign, opens in Google Earth or ATAK), `positions.geojson` (opens
in QGIS or any web map) and a `README.txt`. It does not copy accounts,
certificates or the CA. It has been run against a lab database of
synthetic positions, not an exercise one (*simulated*).

The record holds everyone's positions and chat: it is sensitive, it never goes
in this repository, and it is copied off the host only to storage the
exercise's record-keeping rules allow. The recording notice tells participants
it is kept.

**A label:** under **More options** when you name the exercise, a tick puts EXERCISE
across the top of every page, the report and the record. TAK apps have no marking
of their own and do not show it. On a node already set up, add `marking: EXERCISE` to
`/etc/fml-ftx/deployment.yml` on each node; the join page takes it at the next install.

**Clear the nodes:** every node except the host when the exercise ends, the
host on day 30. The host's teardown also deletes the record folders in
`/root` (`ftx-record-*`, and `ftx-record.dump` and `ftx-uploads.tar` from
earlier builds of this guide), so copy anything the rules let you keep first.

The teardown deletes the places (`TBR-DATA-01`) and keeps the maps, which still
show where the exercise was.

```sh
sudo python3 /opt/fml-ftx/repo/os/ftx-2027-iec/ftx_teardown.py plan      # what it deletes
sudo python3 /opt/fml-ftx/repo/os/ftx-2027-iec/ftx_teardown.py run --yes
```

The plan previews files at that moment. The confirmed run stops the
services, including nginx, before listing files again. It includes a
standby or split archive created during shutdown and clears the old
portal status report and temporary status file. It checks the file
inventory and log sizes again before starting setup. If a required
cleanup tool is missing or files remain, keep the node out of service,
resolve the failure and rerun the plan before retrying. A clean file
check alone does not prove that an old credential is refused.

The run deletes the exercise record in `/root`, the TAK database (accounts, positions, chat,
markers, device details), the CA and every certificate it issued, OpenTAKServer's
settings, uploads and logs, RabbitMQ's queued messages, the node's deployment
and secrets (Wi-Fi passphrase, radio channel key, administrator password), the
standby copy and any split files, the web server's logs, the DHCP leases and the
system journal. It keeps the installed software and the map files. The node
then names a **new, open setup Wi-Fi** and restarts in setup mode; note the name,
because the old label no longer applies. The next exercise's setup page makes
a new CA, radio channel key, Wi-Fi password and administrator password, so
nothing from this exercise opens the next one.

**What the teardown cannot reach:** participants' phones and radios keep what
they hold (the server entry and certificate, chat history, the channel key)
until each person deletes them; the participant card asks them to. A
participant's radio still on the old channel cannot reach the next exercise,
whose key is new.

*Lab-tested* (`teardown-lab-2026-12-15.json`): on a used host in a container,
16 of 16 checks on the earlier procedure, including a new CA, the exercise's phone certificate refused
on 8089, no accounts or device records left, the old administrator password
refused and the map file kept. Not tested: the systemd stop, the journal
vacuum, the restart, an access node and a Pi. Repeat the updated
procedure in the disposable lab and on each node role. Confirm the new
setup name, absence of old copies and old status, refusal of the previous
credentials and retention of the intended map files.
