---
id: FML-ADR-090
title: The agency issues identities and the MULE verifies them offline
status: PROPOSED
date: 2026-12-19
supersedes: none
superseded-by: none
trades: [TBR-ID-01, TBR-SEC-01]
verification: TBD
---

# FML-ADR-090 The agency issues identities and the MULE verifies them offline

## Context

The Program Owner stated on 2026-12-19 that the product is meant to be sold to
fire departments and police. Existing records decide the parts: certificate
admission (`FML-ADR-038`), an offline root (`FML-ADR-036`), distributed trust
state (`FML-ADR-047`) and an isolated onboarding network (`FML-ADR-084`). None
says who issues a person's identity, or how a person gets it.

CONOPS section 14 requires credentials before deployment. Section 13 requires
that each EUD's credential be individual, revocable and time-bounded, and that a
shared WLAN password not be sufficient. Sections 7.6 and 17 put issuance in a
standing function, held more tightly than network administration. Section 66
requires that a normal user only connect, authenticate and work.

Agencies differ. Some manage every phone, some let members use their own, and an
incident brings mutual aid from outside. One method does not serve all three.

Not known when this was written: whether iTAK or ATAK can be configured by
mobile device management, and which current FBI CJIS Security Policy
requirements would apply if criminal justice information reached a MULE.

## Decision

The agency **shall** decide who a person is. The MULE **shall** verify an
identity offline and **shall not** be the place where a production identity is
first established.

Three ways to obtain a credential **shall** lead to the same result, an
individual, revocable, time-bounded certificate under the mission authority:

1. **Managed phone.** The agency's device management installs it before the shift.
2. **Member's own phone.** The member signs in once with the agency's login while
   the internet is available.
3. **Mutual aid, volunteers and walk-ins.** An authorized issuer gives a personal,
   single-use join card that expires with the incident.

A credential **shall** grant access only. Roles **shall** be granted separately.
Issuance, revocation and replacement **shall** be recorded.

## Status

`PROPOSED`. Awaiting the Program Owner's review. It carries no weight until then.

**Exercise deviation.** For FTX 2027 the Program Owner chose on 2026-12-19 that
a person joins with a callsign and one shared exercise code, with no
administrator (`docs/experiments/ftx-2027-iec/`). That does not meet this
decision or CONOPS sections 13 and 14, because a shared code shows that someone
was told it, not who they are. It is for the exercise only.

## Consequences

- The product depends on an agency having an issuing function. A volunteer team
  without one relies on join cards and a named issuer.
- Two integrations are needed, device management and an agency login. Each adds
  a supplier interface to test and sustain.
- Mutual aid works without joining two agencies' login systems in the field.
- Revocation keeps the lag that `FML-ADR-047` accepts, so lifetimes stay short.
- A contributor without hardware can develop all three against synthetic issuers.
- `THREAT_MODEL.md` needs an entry for a lost or copied join card.

## Accepted cost

More work before an incident, and no way for an unknown person to admit
themselves. Someone will later argue that this cost a team minutes when help
arrived. The size of the integration work is not yet understood; `TBR-ID-01`
would need widening to measure it.

## Fallback

Join cards alone, issued by a named person, for every user. This needs no
integration and still meets CONOPS section 13. The signal to take it is that
device management cannot configure the TAK applications.

## Superseded by

None.

## Verification dependency

`TBD`, to be defined in `TBR-ID-01`. At least: each of the three ways shown on a
real iPhone and Android phone with no internet at the MULE, revocation of one
credential from each, and the current CJIS policy read against the design.
