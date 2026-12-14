# FTX node templates

Configuration files `../ftx_render.py` fills with Python `string.Template`
placeholders (`${name}`). A literal `$` that the output needs, such as an nginx
variable, is written `$$`. The renderer refuses a file with a placeholder left
unfilled.

`units/` holds the systemd units: the four OpenTAKServer processes in the shape
OpenTAKServer's own installer writes them, Martin, the access point, the status
page timer, the administrator-password bootstrap, the LoRa gateway, the setup
wizard, the root map install it requests, and access nodes' map copy timer.
`wan.network` gives the node internet over a USB tether or adapter, for the
wizard's map pull only.
`system-watchdog.conf` turns on the board's hardware watchdog, so a node that
hangs reboots itself.
