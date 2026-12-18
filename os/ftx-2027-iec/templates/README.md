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
`wan.network` gives the node internet over a USB tether or adapter, for the
wizard's map pull only.
`system-watchdog.conf` turns on the board's hardware watchdog, so a node that
hangs reboots itself.
`bat0.netdev` and `bat0.network` make the batman-adv mesh interface and bridge
it with the access point; `uplink.network` makes the Ethernet port a mesh link
(`FML-ADR-056`). For each radio mesh link in the node file, `mesh-member.network`
matches its name and bound driver before adding it. The `wpa-driver.conf`
drop-in checks the module against the manifest before startup. It binds
the instance to the device so a removed radio cannot leave its old
supplicant running indefinitely. A new start checks the module again.
Either `mesh-halow.conf` or `mesh-wifi.conf` is its 802.11s
profile for the distribution's `wpa_supplicant@` unit, and `wpa-s1g.conf` points
that unit at Morse Micro's `wpa_supplicant_s1g` for the HaLow HAT (backlog B-13).
