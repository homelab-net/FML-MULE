# Why the three-node Mule trial did not persist

## Finding

The owner requires mesh membership and recognition of the bench OTS to survive
reboots. The working October 1–2 laboratory trial did not deliver that persistence.
This audit changes documentation only; no network/service/radio settings changed.

The active source's
`docs/evidence/TBR-LINUX-01/2026-10-01-infrastructure-wifi-prototype.md`
explicitly records that the trial was runtime-only, its Pi NetworkManager profiles
were stored under `/run/NetworkManager/system-connections/`, and autoconnect was
disabled. Runtime files/interfaces vanish on reboot unless recreated. No reboot
startup installer was part of that trial.

## Recorded changes and their effects

| Event | Evidence | Effect |
| --- | --- | --- |
| October 1 selected mesh-point creation failed on the tested Pi drivers | Infrastructure-WiFi record: brcmfmac rejected creation with EOPNOTSUPP; authorized temporary infrastructure AP alternative | Working lab bearer was AP-dependent BATMAN, not selected 802.11s deployment |
| Wi-Fi/BATMAN trial created as runtime state | Same record: profiles in `/run`, autoconnect disabled | Reboot would not rejoin or recreate fmlbat0 automatically |
| Routed-transit and SSL-worker movement tests ended | `TBR-HA-01/2026-10-01-routed-marker-streaming-host.md`: routes, filter, sysctls restored; temporary proxy/worker and tunnels removed | Forced Pi 2 -> Pi 1 -> bench transit and moved worker were intentionally temporary; bench native SSL restored |
| Pi 1 power change/reboot and bench reboot | `TBR-LINUX-01/2026-10-01-power-ble-followup-node-a.md`: temporary BATMAN trial was not recreated | Historical successful overlay was absent afterward |
| Further AP/radio trials ended | `TBR-NET-02/2026-10-02-three-node-lab-boundaries.md`: route/profile changes removed | Assisted RF delivery remained evidence, not installed autonomous gateway |
| Current boots | Read-only uptime: all three report October 5 boots | Current state follows further reboots; uptime alone does not identify who requested them or why |

The records identify desktop orchestration under owner direction for the original
temporary trials. They do not establish who caused every subsequent reboot or
whether any unrecorded later persistence attempt existed. Do not invent that
history or attribute overlay loss to COCON wrapper/enrollment changes.

## Current corroboration

Read-only inspection October 7 Mountain / October 8 UTC found:

- No fmlbat0/bat0 on any of the three hosts.
- Pi 1 has an autoconnecting Ethernet profile and no active Wi-Fi profile; Pi 2
  has autoconnecting home Ethernet/Wi-Fi, not the former trial overlay profile.
- No literal references to fmlbat0, batman-adv or the trial overlay prefix in
  inspected systemd/network, NetworkManager dispatcher, modules-load or network
  configuration. Pi netplan and user systemd/Quadlet directories also had none.
  This is a scoped configuration search, not a claim about every file on disk.
- Existing service recovery configuration restores TAK containers; its
  Ethernet-readiness gate explicitly is not a mesh gate.
- Both Pis reach bench LAN TCP 8089. Pi 1 validates bench TLS for tak.field with
  the retained public Mule CA. Neither Pi currently resolves tak.field through
  its system resolver. Reachability by IP does not establish service discovery.
- A retained synthetic sender targets old bench address 192.168.8.158 while the
  current bench is 192.168.8.170. Its original address became stale; this audit
  does not establish the timing or cause of that address change.

## Ownership and upstream follow-up

The owner clarified that Mule infrastructure is FML development work, outside
this COCON integration task. The findings below are an upstream backlog record.
They do not authorize permanent mesh/DNS/radio/OTS changes or gate the COCON-side
connector pilot. Use available interfaces and exact, reversible test fixtures;
restore their before-state afterward. The retained COCON connector consumes
Mule's approved service identity/admission and handles disconnect/reconnect.

Within FML development, make the supported three-node lab bearer reproducible and
reboot-persistent, with explicit ownership of radio, BATMAN creation/membership,
addressing, routes and bench service discovery. Preserve independent SSH and the
working owner EUD. Existing AP-dependent BATMAN may serve a clearly labeled lab
mode; do not silently relabel it selected 802.11s or bypass the FML trade process.

Use protected persistent Wi-Fi configuration and an idempotent boot/reconnect
mechanism appropriate to the existing network owner. Do not simply enable stale
private setup scripts or put credentials in Git. Separate lab bearer persistence
from full OTS backend failover and persistent radio gateway work.

Acceptance requires each node rebooted individually, then a controlled cold start
of the testbed, without desktop setup commands. Verify automatic radio association,
BATMAN membership/routes, tak.field discovery, authenticated fake-EUD two-way
TAK delivery, intended-recipient denial and preserved management/community service
boundaries. Include underlay interruption/reconnect and an explicit no-LAN-bypass
control. Record boot/rejoin time and configuration revisions. Check current host
resources and backups first; COCON and required native services remain preserved.

See [three-node integration plan](cocon-mule-three-node-pilot.md) and
[sanitized audit receipt](evidence/cocon-mule-three-node-audit.json).
