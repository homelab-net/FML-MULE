# Fresh card rehearsal on virtual machines

A step-by-step run for the desktop session that has the virtual MULEs and the Android
emulator. It starts from blank Debian 13 virtual machines, each standing in for a freshly
written SD card, and goes as a person setting up MULEs for an FTX would: the one-line
install, the setup page, the exercise area and its maps, the second MULE joining, people
joining on ATAK and on synthetic phones, chat, positions, an emergency and its end, the
Operations page, and the teardown.

Program Owner's request: "We should use virtual mule and virtual android users to go end to
end on a 'fresh sd card' with just Debian looking to set up a mule for a FTX".

## What this run can and cannot show

Every result of this run is `SIMULATED`. None of it is `HARDWARE-VERIFIED`, and nothing in it
may be written up as a hardware result.

| Part | What it is here | Real, emulated or simulated |
| --- | --- | --- |
| The MULE's operating system | Debian 13 in a virtual machine, with systemd as PID 1 | Real Debian, not a Raspberry Pi: another processor unless the VM is arm64, no Pi kernel or firmware |
| The install, the setup page, the TAK server, the maps | The repository's own code, as installed by the one line | Real software on a virtual machine |
| The cable between the MULEs | A virtual network link between the two VMs | Simulated |
| Wi-Fi for phones and between MULEs | `mac80211_hwsim` radios in each VM, if loaded | Simulated |
| HaLow, the ALFA adapter, LoRa and Meshtastic radios | Absent | Not exercised at all |
| ATAK | Real ATAK in the Android emulator (`atak_run.py`) | Emulated Android, real ATAK |
| Other people | Synthetic phones (`onboarding_run.py`, `live_picture_run.py`, `load_run.py`) | Simulated |
| iTAK, WinTAK, TAK Aware, TAKX | Absent | Untested by this run |
| The browser map and the Operations page | Opened in the desktop's browser | Real pages, simulated people |

It cannot show anything about radios, range, RF coexistence, power draw, batteries, heat,
SD card wear or power cuts on a card, the Pi's own Wi-Fi chip, or how a real phone and a
real person cope. Those stay with the validation test on the real nodes
([VALIDATION-TEST.md](VALIDATION-TEST.md), parts B to G).

## Rules for this run

- **Never the two real nodes.** Every step runs on the two rehearsal VMs or on the desktop.
  `test/ftx-2027-iec/fresh-card-rehearsal.sh` refuses any machine that is not a virtual
  machine carrying the file `/etc/fml-rehearsal-vm`, any Raspberry Pi, and any node address
  (10.77.0.N, 169.254.77.N), before it runs anything there. Its checks are tested in
  `test/unit/ftx_fresh_card_rehearsal.bats`.
- **The exercise area stays out of the repository.** The repository only knows the invented
  place near 39.2, -98.4. The real area is chosen at run time from a file outside the
  repository (the area file, below). Its name, its coordinates, pictures of its maps and the
  map files themselves never go into a commit, a pull request, an evidence file or a
  message. A result written back here says "the chosen area" and gives sizes and times only.
- **Nothing real in the VMs.** Use an invented exercise name, invented callsigns (ALPHA,
  BRAVO) and rehearsal passwords that are not the exercise's. The people's `android.zip`
  files hold identities: keep them outside the repository and delete them at the end.
- **Go easy on the desktop.** It is also a personal computer. Run one heavy step at a time.

## What the desktop session supplies

None of these are in the repository, and none may be added to it.

1. **Two blank Debian 13 virtual machines**, A (the TAK host, the main MULE) and B (the
   access node). A fresh Debian 13 image, nothing else installed, SSH enabled for a login
   that may use `sudo -n`. Give each no more memory than the Pi it stands for. Keep a
   snapshot of each blank VM so the run can start again from a fresh card. The virtual
   MULEs already set up on the desktop are not blank: do not reuse them for this run.
2. **Their networks.** Each VM needs two links:
   - a management link with internet (NAT), for SSH from the desktop and for the install
     and the map download, standing in for the internet a node has before the exercise;
   - a private link shared only by A and B, standing in for the Ethernet cable.
   The MULE treats its Ethernet port (`eth0` on a Pi, or the one step 2 of the setup page
   names) as the link to other MULEs, and turns it into a mesh port after setup. Make sure
   that port is the private link, not the management link, or the VM drops off SSH when it
   is set up.
3. **Simulated Wi-Fi, if wanted.** `modprobe mac80211_hwsim radios=2` in each VM before the
   install gives it radios for the setup Wi-Fi and the phones' Wi-Fi, as in the
   [bug hunt of 2026-12-18](BUG-HUNT-2026-12-18.md). Without them the setup page is still
   reached by the cable route in step R-3.
4. **The rehearsal mark.** As root in each rehearsal VM, and nowhere else:
   `touch /etc/fml-rehearsal-vm`.
5. **The area file**, outside the repository, three lines:

   ```text
   lat=39.2
   lon=-98.4
   name=Example area
   ```

   The lines above are the repository's invented place. For the real rehearsal, the desktop
   session writes the real area's centre in a file in its own private folder and never
   copies it here.
6. **For ATAK:** ATAK-CIV's APK for x86_64 and two Android emulators of 720 by 1600 pixels,
   as `test/ftx-2027-iec/atak_run.py` needs, with a network route from the emulators to VM
   A's exercise addresses (the route the earlier emulator runs used).
7. **For the synthetic phones:** this repository checked out on the desktop with its Python
   environment, and a route from the desktop to 10.77.0.1 on the VMs' private network
   (for example through VM A, or a third VM on that network).
8. **The branch to test**, pushed to GitHub, because the one line fetches it from there.
   Set `FTX_BRANCH` to it when it is not `ftx-2027-iec`.

## The run

Each step gives what to do, what should happen, and its pass mark. Write the result under
each step on a copy of this page kept outside the repository; bring back only the
PASS or FAIL, the times and the notes, without the area. `DRV` below stands for
`test/ftx-2027-iec/fresh-card-rehearsal.sh`, and `A` and `B` for the SSH destinations of
the two VMs.

### R-0. Two fresh cards

- **Do:** start both blank VMs from their snapshots. Run `DRV check A` and `DRV check B`.
- **Expect:** each prints `virt=` with a hypervisor, `mark=yes` and `os=debian-13`, then
  says it is a rehearsal VM. Run `DRV check` once against a machine that is not a rehearsal
  VM too (the desktop itself over SSH, for example): it is refused.
- **Pass:** both VMs accepted, the other machine refused.
- **What is real:** real Debian 13; the card is a virtual disk.

### R-1. The one-line install on the main MULE

- **Do:** `DRV install A`. It runs the Quick start's line from the
  [deployment guide](DEPLOYMENT-GUIDE.md) on A, unchanged but for the branch.
- **Expect:** git and Python are installed, the branch is cloned to `/opt/fml-ftx/src`,
  `install.sh --standard` runs, its last lines name the setup Wi-Fi, and A restarts in
  setup mode. SSH fails for about a minute, then comes back.
- **Pass:** the command ends without error, and after the restart the setup page opens by
  the cable route of step R-3. Write down how many minutes it took.
- **What is real:** the install on real Debian, with internet.

### R-2. The one-line install on the access node

- **Do:** `DRV install B`.
- **Expect and pass:** as R-1.

### R-3. The first setup of the main MULE

- **Do:** with simulated Wi-Fi, join A's setup Wi-Fi from a phone stand-in; without it,
  use the cable route from the guide: `ssh -L 9443:10.78.0.1:443 A` and open
  `https://localhost:9443/setup/` in the desktop's browser. Accept the certificate warning.
  Step 1: set a rehearsal Wi-Fi password. Step 2: **Start a new exercise**. Step 3: an
  invented exercise name and Wi-Fi name, a rehearsal administrator password twice, and the
  exercise's own LoRa frequency. Press **Start the exercise**. Save the administrator
  password in a file outside the repository, as `OTS_ADMIN_PASSWORD=...`, for R-9.
- **Expect:** each page has one main action and plain words; A configures itself without
  internet and restarts as the main MULE.
- **Pass:** from the desktop,
  `python3 test/ftx-2027-iec/validate.py mule --host A --sudo --step V-65` passes.
- **What is real:** the real setup pages and configure step; the Wi-Fi is simulated or
  replaced by the cable route.

### R-4. The exercise area and its maps

- **Do:** `DRV area PATH-TO-AREA-FILE`. It refuses a file inside the repository and prints
  the latitude and longitude. On A's setup page, signed in, type them in the area step
  (**latitude and longitude**), confirm them, and choose **Show the area and its size**.
  Read the estimate, then start the map download.
- **Expect:** the estimate gives a size and a time, and warns if the disk cannot hold it.
  The download pulls the topographic and satellite maps for that area from USGS over the
  VM's internet. The setup page's map list shows both finished.
- **Pass:** both maps finished, within the estimate's size. Write down the size and the
  minutes, not the area.
- **What is real:** the real wizard and a real download from USGS. The VM's internet is the
  desktop's, not the node's own Wi-Fi or cable, so the speed says nothing about the field.

### R-5. The access node joins

- **Do:** open B's setup page by the cable route (`ssh -L 9444:10.78.0.1:443 B`,
  `https://localhost:9444/setup/`), set the same Wi-Fi password, and choose **Join by cable**.
  B shows a six-digit code. On A's page, under **Needs you**, type that code and press
  **Approve**.
- **Expect:** B fetches the exercise and its secrets from A, restarts as an access node on
  the same Wi-Fi, and copies A's maps over the private link, which stands for a cable.
- **Pass:** A's page lists both MULEs; on B,
  `/var/lib/fml-ftx/setup/staging/sync-waiting.txt` does not exist once the copy is done;
  `validate.py mule --host B --sudo` passes.
- **What is real:** the real join and map copy; the cable is virtual and HaLow is not used.

### R-6. Synthetic people join

- **Do:** on A, as root:
  `sudo python3 /opt/fml-ftx/src/test/ftx-2027-iec/onboarding_run.py --out /root/onboarding.json`.
  Then, on A as root, `sudo python3 /opt/fml-ftx/src/test/ftx-2027-iec/live_picture_run.py`,
  without `--far`.
- **Expect:** `onboarding_run.py` joins as a new person would, checks the page after the
  join form, the map tile and `go.<domain>`, and removes its two `run_` accounts.
  `live_picture_run.py` has three synthetic phones join, move, talk, mark, leave and come
  back, and a direct message reaches only its one person. It removes its `run_` accounts.
- **Pass:** both exit 0 with every line PASS.
- **What is real:** the real TAK server and pages; the phones are simulated. They cannot
  show how iTAK or ATAK behaves.

### R-7. Two people on ATAK

- **Do:** on A's setup page make two people, ALPHA and BRAVO. For each, open the join page
  from a browser on the exercise network and download their `android.zip`, to a folder
  outside the repository. Then on the desktop:

  ```sh
  python3 test/ftx-2027-iec/atak_run.py --apk ATAK.apk \
    --phone emulator-5554=alpha.zip --phone emulator-5556=bravo.zip
  ```

- **Expect:** ATAK is newly installed on each emulator, imports its file as the card says,
  and each person sees the other by callsign, gets the maps and reads the other's messages.
- **Pass:** `atak_run.py` exits 0.
- **What is real:** real ATAK on emulated Android. Its positions are in the sea near 0, 0.

### R-8. An emergency and its end

- **Do:** open the Operations page on A in the desktop's browser, signed in as the
  administrator. In ALPHA's emulator, raise ATAK's emergency (911 Alert) by hand. Wait a
  minute. Then cancel it in ALPHA's emulator.
- **Expect:** BRAVO's ATAK shows the emergency. The Operations page shows ALPHA's emergency
  with the callsign and place within 15 seconds (the bar `alert-twin.py` uses for LoRa),
  ahead of everything else, and after the cancel it no longer shows it as open.
- **Pass:** all three, with the seconds written down.
- **What is real:** real ATAK and the real page. The taps are by hand, so the timing is
  rough. There is no synthetic phone in this repository that raises a TAK emergency over
  8089; `alert-twin.py` covers the LoRa side only.

### R-9. Twenty people for half an hour

- **Do:** on the desktop, with the password file from R-3:

  ```sh
  python3 test/ftx-2027-iec/load_run.py --password-file FILE \
    --people 20 --minutes 30 --out load.json
  ```

  Keep ALPHA and BRAVO's emulators open and send a few chat messages between them while it
  runs.
- **Expect:** 20 synthetic people stay connected, send positions every 10 seconds and chat
  every 20 seconds. ALPHA and BRAVO's chat still arrives at once. At the end `load_run.py`
  deletes its `load_` people.
- **Pass:** `load_run.py` exits 0 with no lost messages; the chat in ATAK is not late.
- **What is real:** the real TAK server under simulated load. It says nothing about how
  many phones a Pi's Wi-Fi can hold.

### R-10. The Operations page shows them

- **Do:** during R-9, look at the Operations page on A, on a phone-width window and on a
  full-width one, light and dark.
- **Expect:** both MULEs, ALPHA, BRAVO and the 20 synthetic people, the emergency of R-8
  as ended, and the page fresh (no "Not current" after the first minute). The synthetic
  people and the ATAK users stand near 0, 0, so they show far from the exercise map: that
  is expected.
- **Pass:** every one of them is shown, and the page stays fresh.
- **What is real:** the real page reading the real TAK database; the people are simulated.
  Pictures of this page show the chosen area's map: keep them out of the repository.

### R-11. The teardown

- **Do:** `DRV teardown B`, then `DRV teardown A`. Each shows what it will delete
  (`ftx_teardown.py plan`) and then deletes it (`run --yes`). If R-9 stopped early, run
  `load_run.py --password-file FILE --clean` on the desktop first.
- **Expect:** each VM restarts in setup mode with a new, open setup Wi-Fi, keeping the
  installed software and the maps.
- **Pass:** on each VM the setup page opens again by the cable route and offers step 1.
- **After:** delete the two `android.zip` files and the password file, and put both VMs
  back to their blank snapshots, or delete them. The maps of the chosen area go with them.

## What to bring back

One line per step, R-0 to R-11: PASS or FAIL, the minutes, and a short note in plain words,
with no area, address, password or picture of a map. A FAIL names what happened and the
step. A result goes into the repository only as `SIMULATED`, and only through a normal
review.
