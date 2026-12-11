## COCON/Mule text pilot â€” no new ports

Read docs/cocon-mule-text-pilot-results.md. Temporary clients consumed existing
Chat HTTPS 443 and native TAK mutual TLS 8089; no listener, firewall, Tailscale
grant, DNS, radio or Mule service changes. All synthetic runtime fixtures are
removed. Production connector remains off pending authenticated original-sender
qualification; raw XML UID alone is insufficient.

## Native enrollment checkpoint â€” October 7, 2026 Mountain / October 8 UTC

Read docs/native-enrollment-profile-fix.md and evidence/mule-native-profile-fix.json.
The guarded 8446 enrollment profile now returns authorized HTTP 204. Live
read-only SQL preserves native/identity model decisions without framework startup;
81 isolated checks pass. The enrollment leaf has matching IP CN/SAN for ATAK's
legacy verifier. Native ATAK 5.5.1.8 on disposable Android 15 completed enrollment
and sent CoT without restart, with camera/microphone denied. The profile response
took 7.886 seconds. Seven additional scoped-cutoff tests pass; the worker destroyed
one live enrolled-node 8089 socket after revocation, OTS recorded Disconnected and
fresh 8089/8446 access was denied while baseline Files HTTPS remained reachable.
All test nodes/processes/emulator data/local credentials are removed; only the
fresh disposable common account was disabled. Existing accounts/EUD/CA and all
7 Mule/35 Docker container IDs are preserved. Raw Marti/8443/admin stays closed.
**Unattended monthly renewal remains BLOCKED on client implementation and
physical qualification.** The owner supplied iTAK 2.12.3 (build 651); read
`docs/itak-2.12.3-qualification.md` and its evidence. The app/version gap is
resolved; one connected native record matches 2.12.3.651 and its UID is
protected locally. Installed-leaf expiry and silent renewal remain untested. No
server-only timer can install a leaf in an unsupported app. Full ZIP-only first import, owner-tagged HTTP 400, physical apps, concurrent
onboarding, GeoChat/radio/video/mission-roster gates remain unqualified. Preserve
the historical test receipts; this checkpoint supersedes earlier profile-failure
and existing-session-cutoff-pending statements. See the dedicated fix document
for rollout, cleanup, read-model upgrade tests and remaining client contract.

## Guarded native enrollment deployed â€” October 7, 2026

Read docs/eud-automatic-renewal.md and the guarded/overlay/rollout evidence.
The separate HTTPS <n150-tailscale-ip>:8446 endpoint is live over Tailscale only.
47 isolated guarded tests plus the real disposable Basic overlay pilot pass:
private native package, correct CSR/CN/clientAuth issuance, native 8089 mutual
TLS, same-CSR retries, substituted CN/UID and management denials, and revocation.
The raw OTS 1.7.13 signing API remains unexposed. New per-EUD credentials bind
active common identity, exact original tailnet node, TAK UID/CN, assigned bench
and individual 8089/8446 grant. Leaf expiry does not revive revoked authority.
Frontend is unprivileged with a server leaf only; original CA custody is unchanged.
Only this new listener uses TCP_MAXSEG 1000 after a reproduced full-size upload
stall on the audit overlay path; full-speed uploads now pass. Physical native
app periodic renew/install/reconnect remains PENDING, so do not promise one-time
setup for every ATAK/iTAK/WinTAK version. Live EUD and all 7 Mule/35 Docker
containers are preserved. Native/database/field/mission-roster gates still apply.

## Current checkpoint â€” October 7, 2026 UTC

This checkpoint supersedes the historical trial/Matrix statements below.
Read docs/fluxer-production.md, docs/mule-onboarding.md and docs/phone-voice.md first.
Fluxer is production Chat at https://chat.cocon/ (no trial expiry); 26 long-running
services plus one init job retain immutable pins, persistent systemd/resource guard,
common SSO and separately verified encrypted daily backups. Matrix containers are
retired, but their data/signing volumes and protected DB archives are retained.
Seven-role RBAC, combined roles and existing-session revocation passed; native
RBAC credential expires January 5, 2027. Media TCP 7881/UDP 7882 is overlay-only
for approved COCON sources; API 7880 is unpublished, 4443 owner maintenance.
All seven required Mule containers/AP/DNS/TAK/maps remain required and preserved.

Mule onboarding now offers platform trust/app/import guidance and a local request
composer. Root-only scripts/mule-eud-enrollment.py creates per-EUD credentials
linked to an existing active COCON UUID, actual TAK UID, callsign and assigned bench
Mule. Native accounts start inactive. Existing custodian CA key stays in its original
location; no private package is publicly served. Synthetic real issuance, PKCS12,
clientAuth purpose, three ZIPs and inactive/revoked native rejection passed.
Authenticated request/download UI, real device-specific grant qualification,
physical TAK imports and live-session network revocation are still pending.
The signed Mule mission roster ADR-087/CCR-06 remains authoritative, not a duplicate
COCON recipient registry. No RF/TAK Chat bridge is activated.

Cameron reports phone capture works after OS-setting changes and reopening Chat.
A separately reproduced native cached-denial defect now has a validated microphone/
camera retry fix live: explicit retry makes a fresh browser request; capture remains
live through enumeration and every temporary track is released. Browser/OS denial
and native desktop checks remain. Read docs/phone-voice.md and native-media evidence.
Settings Home/Services ribbon now stays inside the native dialog focus boundary;
1440/390/360px menu/navigation and close/restore tests pass with one ribbon.
The extra Voice setup panel was removed. No navigator interception/default-device
override is installed. Real phone peer hearing/camera, external/cellular, 50+ WAN
and full-host reboot acceptance remain pending; synthetic capture is not hardware
proof. Read docs/mule-self-enrollment-plan.md for camera-free authenticated personal
request/status/download and automatic scoped bench provisioning: not deployed yet.
Keep protected runtime enrollment records/keys in backups and out of Git/web roots.
# COCON and Mule port register

## Active bounded Fluxer candidate

October 6: isolated project cocon-fluxer-pilot now occupies overlay TCP 4443
(trial HTTPS), TCP 7881 and UDP 7882 (native LiveKit media). Only the verified
owner desktop/iPhone are allowed by the full tailnet policy and owned nft table;
no ordinary Mule or Basic grant. API 7880 is trial-container-only. This supersedes
the completed standalone media assessment's empty-port state below. The source
uses a separate internal edge on container 8080; no host 8080 publication conflicts
with Mule. Fixed trial bridge 172.30.21.0/24 and exact IdP proxy backchannel
172.30.20.5 are registered here. Read fluxer-trial.md for lease/cleanup and field
bridge gates. Production Caddy, Mule listeners/AP/DNS and maps are preserved.

## Disposable owner-only voice assessment

October 6: the reserved TCP 7881 and UDP 7882 are used only by an isolated
owner test with full-policy validation and an owned nftables table denying other
sources/physical ingress. API 7880 is host loopback only; Windows loopback 17880
forwards it through SSH-over-Tailscale. See voice-pilot.md and the final
voice-media-pilot receipt for results/cleanup. No persistent media listener or
Basic grant is approved by this pilot. Fluxer's default loopback 8080 conflicts
with Mule wildcard 8080 and shall not be used. A future field bridge and its
identity/scope are governed by cocon-mule-bridge.md; no extra bridge ports or
Mule-to-COCON grants are inferred from these reservations.

## Voice planning update â€” October 6, 2026

Target is 50+ participants in one integrated Chat/voice room. Read
`voice-capacity.md` before activation; measured Internet upload is currently a
capacity gate. The live read-only socket inventory showed no wildcard/scoped
listener on the proposed 7881/7882 ports. Repeat immediately before activation.

| Port/protocol | Proposed role | Binding and access | State |
| --- | --- | --- | --- |
| TCP 443 | Call frontend, SFU signalling, MatrixRTC JWT or native replacement API | Existing private Caddy; same Chat experience | Existing listener; new routes not deployed |
| TCP 7880 | LiveKit API/signalling upstream | Container-internal only; never Basic management access | Planning only |
| TCP 7881 | LiveKit WebRTC TCP fallback | Only <n150-tailscale-ip>; COCON Basic/owner sources after reviewed grants | Reserved; not activated |
| UDP 7882 | LiveKit multiplexed audio media | Only <n150-tailscale-ip>; COCON Basic/owner sources after reviewed grants | Reserved; not activated |

No public TURN, new UDP 443, host 8080, wide UDP port range, Docker API or Mule
listener is authorized by these reservations. Mule-source application/media
connections remain denied. Integration means shared planning/trust and approved
COCON-to-Mule services; it does not mean a raw mesh/RF/PTT bridge. Keep the dirty
canonical Mule as-built tree intact and refresh its existing bounded planning
pointer. Full-policy positive/negative tests and media-path qualification are
required before these reservations become live grants/listeners.

Shared web navigation and the Chat conversation adapter add no port, daemon,
network or grant. They use existing same-origin HTTPS assets on TCP/443 (and
the existing owner Kuma HTML on TCP/3443). Preserve Mule port reservations and
one-way service ingress; visual links do not authorize traffic.

This is the joint device-local planning register. It records COCON reservations
against the inspected Mule listeners and existing ingress catalog. No existing
Mule listener has been changed. Same number is not necessarily a conflict: protocol,
bind address and network namespace all matter; a wildcard binding can conflict.

The read-only check executed on the N150 at 2026-10-03 02:09 UTC found no live
listener conflict on the proposed overlay TCP 80/443/3443 tuples. Existing required
Mule units remained active. DNS 53 was deliberately excluded from new publications
because Mule already owns it. [Recorded evidence](evidence/n150-port-check.json).
This snapshot does not establish effective firewall or full-policy isolation.

October 3 activation now uses the reserved overlay TCP 80/443/3443 tuples for
owner-only Caddy, including the inactive-backend owner status route. Existing DNS
53 was reused with records only. Actual host boundary and preserved Mule checks
passed; see `evidence/n150-home-host-test.json`. Remote client/field tests remain
pending. These bind tuples are now occupied, not merely proposed reservations.

| Port/protocol | Current/planned Mule role | COCON reservation | Coexistence rule |
| --- | --- | --- | --- |
| TCP 22 | Host SSH | Owner management grant only | Preserve current Mule management; no friend grant |
| TCP/UDP 53 | Mule DNS on AP and existing overlay | Reuse existing Mule resolver; records only | No second listener on N150; optional standalone DNS only on another host |
| UDP 67 | Mule DHCP/AP | None | Preserve |
| TCP 80 | Future web redirect possible | `home.cocon` redirect on existing overlay only | Reserve this scoped binding; future Mule redirect must be reconciled |
| TCP 443 | Future Mule HTTPS ingress requires planning coordination | COCON HTTPS on existing overlay IP only | No public listener; reserve this bind tuple. Future Mule HTTPS needs a separate scoped address/service identity or reviewed design |
| TCP 3443 | No observed live Mule listener | Owner-only Kuma HTTPS on COCON overlay | Confirm again at deployment |
| TCP 4369/5672/25672 | RabbitMQ discovery/AMQP/cluster | None published | Preserve; COCON does not deploy RabbitMQ |
| TCP 5432 | Existing TAK PostgreSQL host listener | Separate private Docker DB networks, no published port | No host conflict; no sharing TAK DB |
| TCP 6379 | No observed live Mule listener | Private Nextcloud Redis, no published port | No host publication |
| TCP 8080 | Existing Mule API/web proxy listener | Caddy health only inside its containers | Never publish COCON health 8080 to host |
| TCP 8081 | OpenTAKServer web | None published | Preserve |
| TCP 8088 | Plain CoT backend | None | Never expose as community ingress |
| TCP 8089 | Existing CoT TLS | Optional approved Mule ingress only | Existing service unchanged; gateway uses separate namespace/IP if needed |
| TCP 8090 | Existing loopback map service | None | Preserve |
| TCP 15672/15692 | RabbitMQ admin/metrics | None | No community grants |
| UDP 41641 | Existing Tailscale data plane | Reuse existing daemon | No second listener or enrollment change |
| UDP 5353 | Avahi mDNS | None | `home.cocon` uses split DNS; no multicast requirement |
| TCP 631 | Existing loopback print service | None | Preserve; not a friend service |
| TCP 8008/3001 | No COCON host bindings | Matrix/Kuma container-internal only | No publication |
| TCP 2019/50443/2375/2376 | Caddy/Docker management; unused Headscale port | Disabled, loopback/container-local or not enabled | Never public or friend accessible |

## Plan ownership and reconciliation

- COCON owns the `cocon` private zone and service names in `service-names.md`, scoped
  private bind tuples above. There is no public Headscale/control listener.
- Naming aliases share the existing planned proxy/DNS bindings and reserve no new
  host port. `movie.cocon` is planning only: Plex backend ports must be reviewed
  here before activation; no media listener or grant is currently reserved.
  Optional CA help/downloads at `home.cocon/trust/` share this same 443 listener;
  they add no port, DNS record or grant and expose only the public root certificate.
- Existing Mule owns field DNS/DHCP, RF/AP interfaces, CoT, maps, state, credentials
  and management. COCON does not reserve those wildcard ports or change those roles.
- The authoritative Mule source catalog uses placeholders for several service-plane
  endpoints. This document does not turn those placeholders into a new field specification.
- A planning pointer is placed at `/home/mule1/mule-prototype/COCON-INTEGRATION.md`
  and linked from device-local agent instructions. This joint register must be
  checked before a later Mule ingress implementation reserves 80/443 or DNS binds.
- Before a canonical Mule ADR/catalog change, reconcile this register against the
  current as-built Git tree and its operating rules; preserve the existing dirty work.

## Activation gate

Run `scripts/port-check.py` on the selected host. It checks current listening
sockets against every proposed host bind tuple, flags wildcard conflicts, and
reports required Mule roles for preservation and checks the selected DNS mode. Do not stop a conflicting service merely
to make the check pass. Repeat immediately before activation; old snapshots do
not establish that a port is still free.

No coexistence is approved solely by this register. Reuse the current Tailscale
daemon and DNS resolver. Same-N150 activation requires full live policy, DNS,
firewall/Docker network review and before/after tests of the required Mule stack.
Future Mule 443 grants to this same overlay IP could expose COCON by port identity;
do not add them without a separate ingress address/service boundary and negative tests.

## Windows backup endpoint

Dedicated WSL node cocon-backup-windows (<pc-tailscale-ip>) reserves overlay TCP
8000 only for N150 source <n150-tailscale-ip>. WSL local TCP 18000 binds 127.0.0.1
only. Neither port is reserved on Mule; no existing Mule listener or ingress
changes. Receiver has only tag:cocon-backup-receiver and no reverse COCON grant.
See windows-backups.md and evidence/backup-tailnet.json.

Backup transport uses an output-only MSS adjustment for the exact N150 source
<n150-tailscale-ip> to receiver <pc-tailscale-ip> TCP 8000. No port, route or incoming
authorization is added. See `windows-backups.md` for the measured problem and
reviewed owned-table preflight. Existing Mule/COCON boundaries remain required.

## October 4 application allocation

Nine COCON services now run. All backends remain container-internal; existing
overlay TCP 80/443/3443 are the only COCON publications. No DNS/Mule listener changed.
Fixed frontend addresses within COCON Docker networks reserve Caddy .11.2/.13.2/
.15.2, Nextcloud .11.3, Synapse .13.3, Element .13.4 and Kuma .15.3/.11.4/.13.5
(all prefixed 172.30). This prevents restart allocation conflicts, not new host
ports or grants. Kuma owns supported private SQLite storage; both app databases
remain separate PostgreSQL. Required Mule IDs/units/AP/overlay DNS/TAK passed
post-start and post-address-correction host tests. Future Mule 443 integration
still requires a separate reviewed service boundary; do not grant broad Mule
access to this COCON host port as a shortcut.
## Reserved common-login virtual host (not deployed)

login.cocon is reserved for the newly requested identity service on the existing
Tailscale-only Caddy TCP/443 listener. No additional host port is allocated.
Internal IdP listeners and networks must be checked/pinned before deployment;
current six-name leaf, DNS and proxy do not yet include login.cocon. Read
shared-accounts-and-branding.md. No Mule listener changes are authorized by this
reservation. Keep this in the device-local joint Mule planning pointer.

October 4 trust/mobile follow-up changes no listener or host port. Only public
help metadata permissions, Home deep links and supported Element configuration
were changed; required Mule IDs and units were checked again and preserved.

## Trusted certificate-download virtual host

https://<n150-tailnet-host>/trust/ is active on the existing
<n150-tailscale-ip> TCP/443 Caddy listener. No extra port, DNS policy, grant, Serve/Funnel
or Mule listener was added. Only the trust page and public certificate downloads
are served; other routes return 404. Bootstrap leaf renewal has its own daily
systemd timer; do not add a broad Mule-to-443 grant for this host.
## Deployed common-account networks, October 4

login.cocon is active on the existing overlay TCP/443 listener. Identity server
9000 and PostgreSQL 5432 are container internal, with no host publications. Three
owned internal networks reserve 172.30.18.0/24 (proxy/identity server),
172.30.19.0/24 (identity data/database), and 172.30.20.0/24 (native app OIDC
backchannel). All were checked against Docker/Podman/host routes before use.
Caddy reserves .18.2/.20.2, IdP server .18.3, Nextcloud .20.3, Synapse .20.4.
The existing owned firewall deny set and boot file include .18/.19/.20.
No Mule listener or public listener changed. Read common-account-runbook.md and
latest agent-handoff.md for actual acceptance and pending external/mobile tests.

## Automatic bench EUD enrollment â€” October 7, 2026 UTC

The native cocon_mule extension and root custodian timer add no listener. Existing
private TCP 443 serves request/status/private download; an individual validated
EUD tag adds only the existing bench TAK TLS TCP 8089 on <n150-tailscale-ip>. Basic
without that tag remains denied. Native Mule listeners, AP/DNS, ports and dirty
as-built files remain unchanged. Read mule-self-enrollment.md. No video/radio/
field-Mule port or raw subnet is authorized by issuing this bench credential.

Unattended renewal planning: TAK-native enrollment normally uses HTTPS TCP 8446.
No 8446 listener/grant is deployed by this plan. Check the authoritative Mule plan
and current listeners before reserving/publication; qualify the bounded renewal
protocol first. Existing TAK 8089 admission is not authorization for its general
API or signing endpoint. Read eud-automatic-renewal.md.

## Guarded TAK enrollment TCP 8446

Reserved on <n150-tailscale-ip>, tailnet interface only through an owned nft rule.
Bind conflicts are checked before deployment. Only individual admitted EUD tags
receive bench TCP 8089 and 8446. Basic alone, ordinary Mules and the backup node
are denied enrollment. No raw Marti API or general management path is proxied.
RPC uses /run/cocon-mule-renewal/custodian.sock with root ownership and UID checks.
Required native TAK/AP/DNS/maps and Fluxer listeners remain separate.


## October 8 field-side integration test

Routed-IP test used existing bench native TLS :8089 and private Chat HTTPS :443.
No port reservation or permanent listener was added. Temporary Pi virtual links,
NAT/forwarding/nft rules and the bench output guard were removed. No grants,
DNS, radios or FML source changed. See cocon-mule-field-eud-test-results.md: the
40-message normal workload passed; Pi 2 extended recovery failed. Production
connector remains OFF; gateway/RF/origin/queue reliability remain unqualified.


## October 8 return diagnosis

See cocon-mule-return-diagnostic.md. No permanent listener or port change.
Temporary field veth/NAT/guard and exclusive observer queues are reset. Native
framing reproduction loses 3/9; production connector stays OFF. Mule/provider
framing fix and COCON reliable acknowledgement/outbox remain separate gates.


## October 8 Mountain native OTS reader correction

Read ots-reader-fix.md. The original TLS :8089 listener is unchanged; only its
reader image and generated-container PIDFile drop-in changed. Isolated tests used
loopback ephemeral listeners and removed them. No DNS, grants, Pi network/RF,
public listener or new Mule port reservation was introduced. Bench native image
deviation must be included in FML/provider integration handoff. Bridge stays OFF.
