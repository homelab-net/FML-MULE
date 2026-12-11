# Mule integration

October 8 Mountain: the expressly authorized bench reader correction is deployed;
read [native reader fix](ots-reader-fix.md). This is a local native-image/PIDFile
deviation for FML/provider handoff, not an upstream change. Native framing passes;
production bridging remains disabled pending original-actor/roster authority and
reliable outbox/acknowledgement qualification. Preserve distinct COCON and Mule
systems and the existing one-way authorization contract.

October 6 owner baseline: read [bridge and EUD associations](cocon-mule-bridge.md).
Separate COCON/Mule services shall support an explicit future approved-channel/
voice bridge to WAN-connected field Mules/EUDs without direct WAN. Account/device/
mission/position links consume the selected signed enrollment roster (ADR-087/
CCR-06), not MAC authority or an independent roster. No RF bridge is active.

October 6: co-located Chat/voice now targets 50+ participants in one room.
Read [voice capacity](voice-capacity.md) for the measurement gate, candidate
comparison and current unactivated media reservations. Preserve required Mule
roles, common accounts/history and one-way authorization.

COCON is a community service boundary and an enrollment entry point into approved
Mule services. Mule infrastructure cannot initiate COCON files/calendar/chat
or administrative connections. Existing shared Mule DNS remains a Mule service. Normal protocol replies remain possible.

## Existing roles and configuration

On the N150, existing service assets are in `/home/mule1/mule/` and
`/home/mule1/mule-prototype/`, the as-built repository is `/home/mule1/FML-MULE/`,
and systemd units include `mule-ap.service` and `container-fml-*`. The repository
has uncommitted changes. See `preflight.md`; do not modify that tree to deploy COCON.

Existing relevant decisions include `FML-ADR-082` (managed remote EUDs and assigned
Mule boundary), `FML-ADR-086` (grants scoped to a specific Mule identity), and
`TBR-NET-06` (remote name resolution across multiple Mules). These are integration
references, not a declaration that COCON is a qualified implementation of them.

## Required integration path

Certificate integration now selects the existing Mule CA as the shared device
trust root. See `shared-mule-ca.md` for live verification and the implemented dedicated
web issuer/leaf, export and renewal work. Remaining real-client qualification is separate. This does not grant Mule-to-COCON access
or replace mission/client identities; no signing key is placed in Caddy.

1. Retain an attributable COCON account and managed device tag.
2. Record eligibility for Mule enrollment; create the approved Mule mission/device
   identity separately, preserving its own authorization and revocation records.
3. Use the existing Tailscale tailnet and a specific, tested Mule service ingress.
   Do not change the existing N150 login. A gateway is needed only where a service
   cannot be safely scoped directly; it must not act as a raw subnet bridge.
4. Use one named ingress tag such as `tag:mule-ingress-bench-1`, never the broad
   `tag:mule` class. Include only reviewed ports (e.g. HTTPS or CoT TLS).
5. Populate `.runtime/mule-integrations.json` from the example only AFTER that
   ingress is enrolled and verified. The renderer rejects unverified integrations.
6. Issue user-source grants to that ingress. There are no ingress/Mule-source
   grants to COCON. Revoke source grants, credentials and Mule enrollment together.

This path is not yet deployed. Both community access and approved Mule ingress use
the existing tailnet. No client switching or second control plane is required.
Reconcile the full existing policy: additive broad Mule rules must not accidentally
allow remote Mule nodes into the new community ports.

## DNS constraint

Field continuity baseline: `tak.field` is a stable logical service identity.
Under FML-ADR-031/049 and SAD section 14, another eligible OTS host must be able
to take over without ordinary EUD reconfiguration, with safe authority and
synchronized required state. Assigned-Mule-only rules below concern remote WAN
ingress; they do not forbid this authorized local field backend takeover. Read
[field/WAN structure and qualification](mule-field-wan-structure.md) before
changing enrollment packages. The current bench has one OTS instance and has
not demonstrated multi-host field failover.

The single-Mule split-DNS/resolver pattern is reused for COCON's one ingress.
The existing `TBR-NET-06` analysis demonstrates why a tailnet-global resolver cannot
give every device a different assigned Mule for the same `tak.field` name.
COCON does not close that trade by adding another global resolver. Multiple-Mule
assignment/naming must be reconciled with that trade before integrating a second
ingress. Use explicit ingress records or a reviewed assignment-aware mechanism;
do not silently redirect remote WAN access to an unassigned Mule. Qualify local
field resolver/ingress continuity separately so a WAN DNS route cannot pin the
field service to the bench or defeat authorized field takeover.

## Integration acceptance

- A COCON-tagged test device reaches only its approved Mule ingress.
- It cannot reach Mule SSH, database, broker, another assigned Mule, raw RF mesh,
  home LAN, or homelab management.
- A remote Mule-tagged node cannot initiate COCON 80/443/3443 or new management connections. Shared existing Mule DNS remains available as required.
- COCON responses and Mule service responses still work on initiated connections.
- Removing eligibility/grants terminates access and does not affect other users.
- Existing field client, AP, DNS, TLS CoT and map flows work before and after rollout.
