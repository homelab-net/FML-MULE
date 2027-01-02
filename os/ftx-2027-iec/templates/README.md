# FTX node templates

Configuration files `../ftx_render.py` fills with Python `string.Template`
placeholders (`${name}`). A literal `$` that the output needs, such as an nginx
variable, is written `$$`. The renderer refuses a file with a placeholder left
unfilled.

`units/` holds the systemd units: the four OpenTAKServer processes in the shape
OpenTAKServer's own installer writes them, Martin, the access point, the status
page timer, the administrator-password bootstrap, the LoRa gateway, the setup
wizard, the root map install it requests, and access nodes' map copy timer.
`units/ftx-role.conf` holds service startup during an incomplete host change.
`units/ftx-role-failover.conf` lets the takeover check run then, to repair one.
`units/ftx-go.service` runs the common page on every node (B-34); `phone-check.js` shows
the steps one at a time and asks it how far the phone has come; `away.html` is for
someone going out of Wi-Fi range; `join.html` is the
join page it leads to. `do.html` is **What you can do**, in every page's menu: help
first, and which of voice, video and recordings are on (B-116).
`units/ftx-closeup.service` enlarges the deepest map tiles for close-up views (BB-87);
nginx keeps the ones already made on the card, up to 512 MB (B-63).
`units/ftx-video.service` runs live video while the administrator has it on (B-51),
and keeps its recordings while those are on too (B-90).
`units/ftx-voice.service` runs push-to-talk voice while the administrator has it on
(B-44), and the Mumble server for ATAK while ATAK voice is on (B-100). It keeps only
the password for ATAK's Vx plugin.
`units/ftx-web-name.service` keeps `mule.local` answering while the TAK host is away
(B-115).
`units/ftx-operations.service` puts who was heard, where, and which links between the
nodes work in one summary every 10 s, for the setup pages only (B-116).
`units/ftx-leases.service` keeps one address record for each phone (BB-83).
`units/ftx-peer.service` compares takeover numbers with another host (BB-68).
`units/ftx-ap-health.service` and its timer check every node's access point every
30 s and restart it when it stops taking phones (BB-42).
`units/ftx-where.service` and its timer find the phone nearest each node every
30 s, so the TAK map can show the nodes.
`units/ftx-host-gate.service` gives the host its address at start once no other
host answers for it (BB-37); `units/ftx-host-gate.conf` keeps DHCP, the web
server and the TAK server waiting on it. On access nodes `br0.network` holds
the node's own address; on the host it holds none.
`avahi-daemon.conf`, read through `units/avahi-ftx.conf`, answers `mule.local` for the
phones on this node's own access point, with the TAK host's address from `avahi-hosts`;
`bridge-filter.nft`, loaded by
`units/ftx-bridge-filter.service`, keeps multicast DNS off the mesh port so two nodes
never meet the name, and drops a phone that takes an address in the node join range
(B-25).
`wan.network` gives the node internet over a USB tether or adapter, for the
wizard's map pull only.
`system-watchdog.conf` turns on the board's hardware watchdog, so a node that
hangs reboots itself.
`bat0.netdev` and `bat0.network` make the batman-adv mesh interface and bridge
it with the access point. `anchor.netdev` and `anchor.network` make a dummy
interface, the only member networkd adds to `bat0`, so it is always the primary
and the node's batman-adv originator address does not change when a radio or
the cable drops; `ftx_mesh.py`, on `ftx-mesh.timer`, adds the Ethernet port
(`uplink.network`, `FML-ADR-056`) and each radio mesh link after it, once each
has carrier. For each radio mesh link in the node file, `mesh-member.network`
sets its MTU and leaves its membership to `ftx_mesh.py`, `mesh-halow.conf` or
`mesh-wifi.conf` is its 802.11s profile for the distribution's `wpa_supplicant@`
unit, and `wpa-s1g.conf` points that unit at Morse Micro's `wpa_supplicant_s1g`
for the HaLow HAT (backlog B-13). `mesh-radio.link` names each mesh radio by its
driver (`halow0`, `wmesh0`), and `wpa-restart.conf` starts a failed supplicant
again. `ftx-clock-save` keeps the time a node starts from current, because a Pi 4 has
no battery clock.
