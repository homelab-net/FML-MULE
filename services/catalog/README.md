# Service catalog

The set of services approved to run on a MULE node, and what each one is for.

**Two entries: `opentakserver` and `martin`** (`catalog.yml`, `FML-ADR-078`).
Martin is the enabled v0.0.1 service: its loadable rootless Quadlet pins the
official Martin 1.16.1 multi-architecture image by immutable digest and mounts
one mission MBTiles file read-only. OpenTAKServer remains a disabled contract;
its build and image digest are not selected. Martin's target-hardware resource
envelope remains `TBD` under `TBR-COMP-01`; enabling the already measured
software profile does not turn the x86-64 bench into a hardware claim.

## Why a catalog exists

A node has a bounded compute and power budget (`TBR-COMP-01`, `TBR-PWR-01`) and
one compute element shared between the network plane and the mission-service
plane (`FML-ADR-021`). Every service competes with routing for resources, and
the failure mode is specific: a service takes memory, the routing daemon is
starved, mesh links flap, and the node appears to have a radio fault when it
has a scheduling fault.

A catalog makes adding a service a decision with a record, rather than a file
appearing in `quadlets/`.

## What a catalog entry records

| Field | Notes |
| --- | --- |
| Name | Stable identifier used by the Quadlet unit and the ingress configuration. |
| Enabled | True only when the deployment unit exists and a mission may select it. |
| Aliases | Optional alternate mission references; every alias resolves uniquely. |
| Unit | Deployment root. One `.container` for a single-unit capability, or one `.target` when the capability owns a bundle. `TBD` only while that root is not chosen. A disabled contract keeps the name and stores the file with a `.disabled` suffix. |
| Bundle | Optional internal units the capability owns, by deployment name. Not mission-selectable. |
| Purpose | One line. Why a node runs this. |
| Image | OCI reference **by immutable digest**, never by tag. |
| Upstream | Project, licence, and where its source lives. |
| Rootless | Yes, or rootful with the reason recorded here. `FML-ADR-029`. |
| Resource envelope | Measured memory and CPU under representative load. `TBR-COMP-01`. |
| Exposed to | The mesh, the EUD access point, or the node only. These are different trust levels; see `os/config/nftables.conf.template`. |
| Durable state | What it stores, and whether that state must survive node loss. `TBR-TAK-01`. |
| Recovery | What a restart costs. `TBR-HA-01`. |
| Region dependency | Whether anything about it is region-specific. |
| ADR | The decision that approved it. |

The **resource envelope** field is deliberately "measured", not "estimated". An
entry with an estimated envelope has not been evaluated.

## Rules

- **Digest, never tag.** Anywhere in this repository. See `services/README.md`.
- **No service is added without a catalog entry.** A loadable container with
  no enabled owner is a defect. An internal unit is not a second service: it
  is listed in the owning capability's `bundle` and cannot be selected by a
  mission. Enabling a bundle keeps the `.target` root and requires each
  member file, without the `.disabled` suffix.
  `example.container.disabled` is the convention reference and is not bundled.
- **No disabled service is enabled by a mission.** A contract with a `TBD` unit
  is retained for planning but cannot become generated configuration.
- **Aliases and units resolve exactly once.** Duplicate names, ambiguous aliases,
  absent units and loadable units with no enabled catalog entry fail CI.
- **No service is added without a resource measurement**, once `TBR-COMP-01`
  has established how the budget is measured.
- **Durable state is declared**, not discovered. `TBR-TAK-01` classifies
  mission state as transient or durable, and a service whose durable state was
  never declared will lose it during a rollback.

## Expected entries

Martin is enabled for the v0.0.1 slice. OpenTAKServer is a selected catalog
contract but is not enabled for deployment. MediaMTX is a contract for live
video, not enabled; the 2027 field exercise runs it as a recorded departure
(`docs/experiments/ftx-2027-iec/INITIAL-CAPABILITY.md`). Other entries below name what the
plane may eventually hold, not a commitment:

- Browser-based field services beyond the selected map service.
- An identity and mission trust layer. See `services/identity/`.
- An operator status surface, fed by the status aggregator, which is a
  placeholder and must not be implemented yet.

None of those additional entries has been selected, sized, or approved.
