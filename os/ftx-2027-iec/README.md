# FTX 2027 experimental node software

**Experimental track.** This directory installs the January 2027 initial
experimental capability: two or more Raspberry Pi nodes on a standard Debian
installation, one OpenTAKServer, local maps, an access point, enrollment and a
LoRa gateway. It is not the production image (`os/image/`) and it does not
change any production decision. Every place it departs from one is listed in
`docs/experiments/ftx-2027-iec/INITIAL-CAPABILITY.md`, and how to use it is in
`docs/experiments/ftx-2027-iec/DEPLOYMENT-GUIDE.md`.

## What is here

| File or directory | What it answers |
| --- | --- |
| `bootstrap.sh` | The one-line install: run by `curl ... \| sudo sh` on a fresh node, it installs git and Python, clones or updates this branch in `/opt/fml-ftx/src`, runs `install.sh` and restarts. Run again, it updates the node and keeps its settings. |
| `install.sh` | Installs one node from a checkout: pinned OpenTAKServer, Martin, the gateway, the rendered configuration. `--standard` installs every node the same way and puts it in setup mode; `--configure` applies what the setup page chose, offline; `--lab` leaves the host network alone. |
| `ftx_render.py` | Turns the shared deployment file and one node file into that node's configuration, and refuses inputs that would field a broken or non-compliant node. |
| `ftx_status.py` | Writes the status page participants and the administrator read, including each HaLow link to the other nodes and when it went down. |
| `ftx_callsign.py` | Installed into OpenTAKServer on the TAK host: records a callsign that a second device tries to use, which OpenTAKServer drops without a word, so the status and setup pages can name it. |
| `ftx_channel.py` | Installed into OpenTAKServer on the TAK host: sends each phone connection's message-broker calls from the broker loop's own thread, as pika requires. Without it a phone could go silent after reconnecting. |
| `queue-limit.sh` | Keeps at most 2,000 messages waiting for each phone, and drops the oldest first (B-50); run by `install.sh` and by `ftx_teardown.py` |
| `ftx_warm.py` | Installed into OpenTAKServer on the TAK host: loads modules and prepares database queries once, before the first phone, so each phone's process starts ready (B-49) |
| `ftx_team_points.py` | Installed into OpenTAKServer on the TAK host: when someone edits a place in the mission "Team points", passes the new version to everyone without a Send, and leaves every other note private (BB-82). Nothing changes while there is no such mission. |
| `ftx_chats.py` | Gives a phone that was away the chats it missed, newest 50, oldest first, each once: those to everyone it would have heard, and its own direct ones that were lost on the way. It keeps which chats each phone acknowledged. None of it goes over LoRa. |
| `ftx_start_points.py` | The administrator's starting points, at most 50: keeps the list, gives new and changed ones to connected phones (`ftx-start-points.service`) and the rest to each phone as it arrives. Somebody's later edit or removal wins, the standby has the list, and none of it goes over LoRa. |
| `ftx_start_page.py` | The setup page's Starting points step: search and tick places, drop points on the map, then share. For `ftx_setup.py`. |
| `patch-ots-position.py` | Patches the pinned OpenTAKServer 1.8.4 at install: map positions, GeoChat audience, the callsign report hook, and a new TAK connection waiting for its RabbitMQ channel so a phone's first position cannot leave it receiving nothing. Each patch refuses a source that differs from 1.8.4. |
| `ftx_hardware.py` | Finds this node's radios and network ports, says what each can do and suggests its job (B-28). `show` prints it. |
| `ftx_parts.py` | The setup page's list of those parts, and the page to change their jobs. For `ftx_setup.py`. |
| `ftx_team.py` | The setup page's choice of who shows on LoRa: everyone, or one marker for each node's team (B-48). For `ftx_setup.py`. |
| `patch-ots-files.py` | Patches the pinned OpenTAKServer 1.8.4 at install (B-61): a range and bearing line that cannot be stored still reaches everyone, two files or data packages with one name are both kept, and mission files are stored where the standby copies them |
| `ftx_heat.py` | On every node, once a minute: records temperature, power warnings, processor speed and load, and keeps a week. `show` prints one line for each day. |
| `ftx_clock.py` | On the TAK host, sets its clock from the phones' own clocks (three that agree, or one after a start that left it behind; read from their TAK positions by the LoRa gateway) or from the administrator's phone on the setup page, only while it has no network time; otherwise changes nothing. |
| `ftx_freeze.py` | At the freeze, makes the offline rebuild kit (pinned packages, release files, Debian packages, a repository bundle) and each node's CycloneDX package list. |
| `requirements-ots.in`, `requirements-ots.txt`, `requirements-ots-build.txt` | The TAK host's Python packages, and the tools to build its four source-only ones, pinned by version and hash; generated, not hand-edited. |
| `ftx_go.py` | On every node, the start page at `mule.local`, and the common page `http://go.ftx.lan`: sends each device to its next step (setup, status, join, or the browser map), and answers a phone's internet check so a page that says where to go opens by itself (B-34). |
| `ftx_video.py` | On the TAK host, live video from one phone at a time (B-51): who may share, for how long, who may watch, and the switch on the setup page. Runs MediaMTX only while video is on, and tells it when to record. |
| `ftx_voice.py` | On the TAK host, push-to-talk voice on the browser map (B-44): one talker at a time for 30 seconds, who may listen, and the switch on the setup page. Passes each talker's Opus packets on and keeps nothing of them. With ATAK voice on, runs Debian's Mumble server for ATAK's Vx plugin and joins it to the same channel (B-100). |
| `ftx_recordings.py` | Recordings of the live camera, off until the administrator turns them on: one for each turn, kept 30 days on the MULE that made them, 2 GB at most and never the last 3 GB of the card, and the administrator's page to play, download or delete them. |
| `patch-ots-video.py` | Lists **Live camera** in the TAK apps' video lists while video is on. |
| `ftx-map-tools.ts`, `ftx-live-video.ts`, `ftx-participant.css` | The browser map's chat, sharing a location, live video, voice, and look. `patch-ots-map.mjs` builds them in. |
| `ftx_closeup.py` | On every node, map tiles closer than the stored ones, enlarged from the deepest stored tile, so a map goes soft up close and not blank (BB-87). A satellite map's add-ons are looked in first. |
| `ftx_sharper.py`, `ftx_sharper_page.py` | On the host, after the setup page's maps are in use: downloads sharper satellite pictures (zooms 17 and 18) square by square, in the order of what matters there, into add-on maps the other nodes copy (B-65). The second is its part of the setup page. |
| `ftx_web_name.py` | On every node, gives `mule.local` this node's address while the TAK host does not answer, so phones get a page that says what is happening, and gives it back at the host's first answer (B-115). |
| `ftx_leases.py` | On every node, compares phones' address records with the other nodes and drops this node's older one, so a phone keeps its address when it walks between nodes (BB-83). |
| `ftx_ap_health.py` | On every node, every 30 s: is the access point's radio up, does hostapd answer, is the access point enabled. Restarts it after about a minute bad (at most three times in 15 minutes) and feeds the status page's "Wi-Fi taking phones" row (BB-42). |
| `ftx_ap_left.py` | On every node, every 30 s: removes phones that left without a word from the access point's list, or it refuses them when they come back (BB-74). |
| `ftx_where.py` | On every node, every 30 s: how strongly the access point hears each phone. The TAK host puts the nodes' lists together so the LoRa gateway can show each node on the TAK map at its strongest phone, or where it was last. It also writes what this node's mesh radios and LoRa radio hear of the other nodes, for the Operations page (B-116). |
| `ftx_before.py` | "Before the exercise": every optional feature, on or off, with a link to its switch. |
| `ftx_operations.py` | On the TAK host, run by `templates/units/ftx-operations.service`: every 10 s, one summary of who was heard, where, and which links between the nodes work, from the TAK database read only and the radios, for the Operations page (B-116). Nothing of it is given to phones. |
| `ftx_operations_words.py` | What a summary means, in words: quiet after 10 minutes, not current after 45 s, what needs the administrator. It never says that everyone is accounted for (B-116). |
| `ftx_operations_page.py` | The Operations page at `/setup/operations` and its log page, for `ftx_setup.py` (B-116). |
| `ftx_operations_map.py` | The Operations page's topographic map: fits itself to the nodes, every emergency and everyone's last place, and says where an emergency is from the nearest node (B-116). |
| `ftx_operations_links.py` | Decides whether each link between two nodes works, works one way, is lost or is unknown (B-116). |
| `ftx_operations_log.py` | The exercise log beside the Operations page: emergencies, people, nodes and links, and who sent pins and messages to whom, never the text (B-116). |
| `ftx_radios.py` | Reads what this node's mesh radios hear of the other nodes (`batctl meshif bat0 neighbors`, `iw station dump`), and changes nothing (B-116). |
| `ftx_standby.py` | The standby's rows on its status page: whether it hears the main node on LoRa, whether it could take over, and when a takeover would start. No names or positions (B-116). |
| `ftx_heal.py` | On the TAK host, restarts an OpenTAKServer process that is running but has stopped answering on its port, and restarts OpenTAKServer after RabbitMQ restarts, because its connection handler does not reconnect to it. |
| `ftx_mesh.py` | On both nodes the status timer also requests a separate check of configured mesh radio membership. A down member can be detached when another has carrier. A returned, unassigned radio with carrier can rejoin. Interface presence alone does not prove connectivity. |
| `ots_config.py` | Sets the few OpenTAKServer options an offline node needs. |
| `ots_schema_head.py` | Prints the newest database version, so the installer skips an upgrade with nothing to do. |
| `ots_bootstrap.py` | Replaces OpenTAKServer's published default administrator password, once. |
| `ftx_setup.py` | The setup wizard: sign-in with the TAK administrator's password, the area of operations and its map pull, issuing and blocking participant accounts, reviewing a native client disconnect, and copying maps between nodes. Installed by `install.sh`: the wizard on the host, the map copy on access nodes, and the root map install (`ftx-maps-apply`) on both. **In progress** (backlog B-16). |
| `ftx_join.py` | Joining with a callsign and the exercise code, which the administrator turns on and off. For `ftx_setup.py`. |
| `ftx_look.py` | How every page a person sees looks: colours, type, the mark, and the signal line that shows how far a phone's connection reaches. Used by the setup pages, `ftx_go.py`, `ftx_places.py` and the page templates. |
| `ftx_pictures.py` | Our own small drawings of where to tap, for the Android steps (BB-99). |
| `ftx_person.py` | One person's TAK connection file and the short-lived private link to it, for `ftx_setup.py` (B-36). |
| `ftx_trust.py` | The file that lets an ATAK which has never seen this host trust it, so the page's buttons can open ATAK directly. It holds the public certificate only, and `install.sh` makes it. |
| `templates/` | The configuration files the renderer fills: network, access point, DNS and DHCP, nginx, Martin, and the systemd units in `templates/units/`. |
| `examples/` | An example deployment and two example nodes in `examples/nodes/`, with fake values only. |
| `ftx_radio.py` | Checks for a local Meshtastic response without changing settings. Separately sets a Meshtastic radio plugged in by USB to the exercise's channel, region and settings (and, on a node's own gateway radio, the nodes' channel for the TAK host's heartbeat), and writes the channel as the Meshtastic apps' share link for the setup page's QR code. Runs as root in the LoRa gateway's environment. Before each gateway start it finds the node's radio, or sets up a replacement plugged in its place. |
| `ftx_ap.py` | The access point's password: a new node is open until it is set on the setup page; the administrator can change it there later, and the other nodes take the change from the host once a minute. |
| `ftx_usb_power.py` | Cuts a Raspberry Pi 4's USB power for 10 s to revive a hung radio, by hand only, through `ftx_radio.py power-cycle`. |
| `ftx_durable.py` | Serializes radio selection and role updates to node.yml. Publishes each rendered networkd definition through a synced replacement. Flushes setup inputs and recovery records, the private node registry, public account map, gateway radio selection in node.yml, radio refusal list and takeover number before reporting a completed replacement. See O-11 for power-loss checks. |
| `ftx_replica.py` | Keeps a standby copy of the TAK host on node 2 (accounts, the CA, settings, uploads and refused radios), finishes interrupted transfers under the promotion lock, reconciles radio refusals before a standby gateway restart after interruption and checks the standby role and interruption marker before manual or automatic restore. Flushes restored files and reconciles interrupted role changes before service startup (backlog B-26). |
| `ftx_uploads.py` | Copies the files phones upload from the host to its standby one by one, after the accounts and points, and keeps those over 50 MB off HaLow (`FML-ADR-092`). |
| `ftx_own_package.py` | The administrator's own TAK data package: checked when it is uploaded on the setup page, 50 MB at most, copied to the standby with the uploads, and offered when people join (`offer()`). |
| `ftx_failover.py` | Times IP and LoRa silence on this boot’s monotonic clock, requires a matching standby takeover number for automatic promotion, counts LoRa silence only while the standby's own gateway has run without a break, and decides when a returning old host steps down (backlog B-26). At start the host takes its address only once no other host answers for it over the mesh (`gate`, BB-37). |
| `ftx_again.py` | The setup pages for doing one thing after another from the same phone: **Set up radios** by USB, **Set up another MULE**, and the way back to setup |
| `ftx_handover.py` | Hands the TAK host over to the standby when the administrator asks: a fresh copy, proof that the standby holds it, then the takeover, or the reason it did not happen |
| `ftx_peer.py` | On the TAK host, says its takeover number to another host over the mesh, signed and without needing an address, so that when both nodes start together the one with the newer records serves (BB-68). |
| `ftx_points.py` | Downloads places (hospitals, police, water plants and so on) from public sources for a square, one map layer for each kind (`TBR-DATA-01`). Runs by hand too: `--list`. |
| `ftx_tiles.py` | Reads one area out of a world-wide file of places on the internet, without downloading the rest (`TBR-DATA-01`). |
| `ftx_places.py` | Installs those layers on the node, makes the page and the ATAK package people take them from, and copies them between nodes. For `ftx_setup.py`. |
| `ftx_record.py` | At ENDEX on the host, writes the readable exercise record (positions and chat as CSV, tracks as KML, positions as GeoJSON) into a root-only folder in `/root`, which the host's teardown deletes on day 30 (DEPLOYMENT-GUIDE.md section 13). |
| `ftx_teardown.py` | After the exercise, stops writers, clears exercise files and keys, checks for residual files and returns to setup mode with software and maps retained (DEPLOYMENT-GUIDE.md section 13). |
| `ftx_collect.py` | After an owner test: one command that gathers the node's version, settings, service states, logs and network and mesh state into one file to send back, with secrets, callsigns, uids and phones' MAC addresses and host names taken out. |
| `halow-hat/` | Optional: Wi-Fi HaLow on the node itself with a Heltec HT-HC01P HAT, by a Morse-patched kernel bundle and a bench test. `install.sh` installs it when `FML_FTX_HALOW` names a folder of its files. |

## Three kinds of data, kept apart

- **Common software:** this directory and the files it installs. The same on
  every node.
- **Deployment configuration:** one `deployment.yml` shared by every node of a
  deployment. No secret and no real identity belongs in it, and the renderer
  refuses a key that looks like a secret.
- **Node identity and credentials:** one node file per node, and a
  `secrets.env` generated on the authority node, mode 0600, never committed.
  The wizard shares network keys and the public host CA. Only the
  designated standby also receives the replica token. Protect it like
  the host because the archive includes the CA key and administrator
  credentials. The installer checks access-node files against the same
  list before copying them. Before the first standby pull, prepare the
  DNS certificate for `ots.<domain>` on the host as described in the
  deployment guide. The standby checks the service name and host CA.

## Tests

`test/unit/test_ftx_render.py`, `test_ftx_status.py`, `test_ftx_heal.py`,
`test_ftx_radio.py`, `test_ftx_mbtiles.py`, `test_ftx_replica.py`,
`test_ftx_failover.py`, `test_ftx_teardown.py`, `test_ftx_record.py`,
`test_ftx_clock.py`, `test_ftx_heat.py`, `test_ftx_freeze.py`, `test_ftx_callsign.py`, `test_ftx_channel.py`,
`test_ftx_warm.py`, `test_ftx_hardware.py`, `test_ftx_parts.py`,
`test_ftx_team_points.py`, `test_ftx_start_points.py`, `test_ftx_start_page.py`,
`test_ftx_chats.py`, `test_ftx_collect.py`, `test_ftx_halow_hat.py`, `test_ftx_ap.py`,
`test_ftx_usb_power.py`, `test_ftx_points.py`, `test_ftx_tiles.py`, `test_ftx_places.py`,
`test_ftx_sharper.py`, `test_ftx_own_package.py` and
the FTX section of `test_fml_lora_gw.py` run with the rest of `pytest`;
`ftx_browser_tls.bats` and `ftx_install_db.bats` with `bats test/unit`. The end
to end laboratory run is `test/ftx-2027-iec/`.
