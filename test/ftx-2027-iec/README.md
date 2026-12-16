# FTX 2027 laboratory run

The end to end check of an FTX node on an ordinary Linux machine, after
`os/ftx-2027-iec/install.sh --lab`:

- `lab-up.sh` starts the installed services by hand, for a machine without
  systemd as PID 1, on a bridge holding the node address.
- `lab_smoke.py` drives the node the way a phone does, with synthetic clients:
  administrator password replacement, enrollment over 8446, mutual-TLS CoT on
  8089, chat between two clients, tile and offline-map delivery. Stage at
  least one MBTiles file before running; an empty map store is a failed
  prerequisite, not a passing smoke test. An unexpected self-enrollment
  page also records a failure even if it returns HTTP 200. The unit tests
  in `test/unit/test_ftx_lab_smoke.py` exercise these reporting paths.
  Future scenarios reuse `enroll_clients`, `sa`, `geochat`, `cot_connect`
  and `EventReader`; keep one reader per stream across observation windows.
  `matching_chat` matches message IDs and retains duplicate deliveries.
  These helpers are for synthetic lab participants, not a live exercise.
- `pins-twin.py` passes map pins between two simulated Meshtastic radios
  through the LoRa gateway's code, both apps' forms both ways (backlog B-20).
- `radio-swap-twin.py` pulls the gateway's simulated radio, checks the gateway
  stops, then plugs a second radio in its place and checks it is set up and the
  gateway comes back on it (backlog B-22).
- `dm-twin.py` sends direct messages both ways between a phone on node B and a
  person behind node A while HaLow is down, through node B's gateway and two
  simulated radios, and checks the other phones on node B do not get them.
- `failover-twin.py` sends the TAK host's heartbeat between two simulated
  radios and lets the takeover check decide: no takeover while the host is
  heard on LoRa, a takeover after 3 minutes silent, the old host stepping down
  (backlog B-26).

- `mesh-hwsim.sh`, on a Linux VM or machine with `mac80211_hwsim` (not CI):
  two nodes from the renderer's own files, linked by batman-adv over an 802.11s
  mesh and an Ethernet cable, each with its access point, and a phone on node
  B reaching the host on node A (backlog B-13). A Wi-Fi mesh stands in for
  HaLow.

Every result is `SIMULATED`. No radio, no phone, no Raspberry Pi. The recorded
run is in `docs/experiments/ftx-2027-iec/VERIFICATION-AND-BACKLOG.md`.

## WAN-denied lab smoke (Epic 1.3)

Use a disposable Linux VM, not a field node or a shared development host.
Install the lab software and stage at least one map before the test. Stop
any existing lab services (including PostgreSQL, RabbitMQ and nginx) in the
VM before entering the isolated lab; the new PID namespace does not see
processes in the parent namespace. The test uses the VM's installed files,
database and configuration, so take a snapshot first.

From the repository root on the disposable VM:

```sh
sudo unshare --net --pid --fork --mount-proc --kill-child \
  /opt/fml-ftx/ots-venv/bin/python test/ftx-2027-iec/offline_smoke.py \
  --secrets /etc/fml-ftx/ots-admin.env --out /tmp/ftx-offline.json
```

The runner checks that it is PID 1 and has only loopback before starting
the lab. The bridge created by the lab is allowed, but no uplink or default
route (IPv4 or IPv6) is allowed. The existing smoke scenario runs inside
that same namespace with the server processes. The result records the
isolation checks and returns the smoke exit code. Failure to create a
namespace or satisfy its prerequisites is not a passing offline run.

This demonstrates the single-node lab's WAN independence when executed.
It does not qualify physical Wi-Fi, a second node, browser assets, handset
GPS, real radios or physical reboot. Those remain separate scenarios.
