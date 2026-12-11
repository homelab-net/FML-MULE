# COCON independent work and parked MULE integration

Decision date: October 9, 2026, America/Denver.

## Owner decision and resumption criteria

The owner chose to park unified field/WAN TAK integration for later. Preserve the
[reviewed plan](tak-field-unified-entry-plan.md),
[red-team findings](tak-field-unified-entry-review.md), failed test evidence and
protected rollback artifacts. This is an execution hold, not removal of the
working bench TAK service or community services. Keep prototype disabled and
production COCON/TAK chat bridge OFF. Do not start even the proposed path-selection
experiment unless the owner resumes integration work.

Do not wait for all of FML-MULE to be finished. Reassess when the relevant MULE
interfaces are implemented and qualified: signed device/mission admission and
offline validity/revocation, authenticated native actor/UID, authoritative host
selection and state synchronization/fencing. Require actual versioned interfaces
and evidence, not ADR text alone. COCON follows MULE authority and never becomes
its offline runtime dependency. Native phone path selection, portable lifecycle
and real-app silent renewal remain separate gates after resumption.

Maintain existing bench enrollment operations and validity while held. The last
recorded owner client-leaf expiry is November 7, 2026; confirm protected live state
before any intervention. Silent native renewal remains unproven. Do not imply the
integration hold eliminates the need to maintain existing credentials. No scheduled
reminder or new automation is created by this document.

## COCON-only backlog in recommended order

These are proposed next tasks, not newly executed work. Evidence status reflects
repository checkpoints; refresh runtime state before operational actions. Legacy
Matrix instructions are historical: current Chat is Fluxer. Existing common SSO,
seven-role RBAC, Nextcloud file/calendar restore and logical Fluxer restore have
passed representative tests; do not rebuild them without a concrete failure.

| Priority | Work | Current gap / purpose | Completion evidence |
| --- | --- | --- | --- |
| 1 | Real mobile chat/voice/video acceptance | Synthetic decoded two-browser voice passed; owner reports capture works. Physical peer hearing/camera and external Wi-Fi/cellular remain unconfirmed. | Two separate real identities/devices hear each other both ways; camera optional; permission denial/retry, reconnect and phone route results recorded. Never displace owner's live voice session with automated Owner joins. |
| 2 | Onboarding and single-session regression | Shared sign-in exists, but repeated login and wrapper regressions previously caused friction. Newly provisioned native DM defaults remain open. | Fresh Basic account connects, trusts supported endpoint, creates account, reaches Home/Files/Calendar/Chat with one common sign-in; nonfriend DM default verified. Warm, expired and revoked sessions, password reset and mobile navigation have explicit results. |
| 3 | Owner/COMMO/identity administration | Native seven-role and session-downgrade checks passed; qualify complete operator workflows and service boundaries. | Privileged admin can create/disable/reset/assign permitted roles; Basic cannot. Owner-protection and COMMO delegation follow current role policy; privilege changes propagate across services and existing sessions. No public admin/reset shortcuts. |
| 4 | Current backup freshness and application recovery | Encrypted Windows F: core/Fluxer backups and representative restores exist; last cited full pair is October 7. Do not infer daily success from installed timers. | Recent paired snapshots and transfer/failure reporting checked; isolated identity+Files+Chat recovery verifies files/calendar permissions, users/channels/messages/attachments and preserved SSO identifiers. Keep Windows receiver available and avoid live restores. |
| 5 | Monitoring and deliberate restart recovery | Chat outage monitoring passed; full-host reboot acceptance remains open. Host carries required MULE roles. | Current service/backup/certificate/resource checks and outage recovery recorded. Plan a controlled reboot with owner when appropriate, preserving required roles and independent access; do not reboot merely for this backlog. |
| 6 | Shared documents, calendars and storage policy | Nextcloud provides files/calendar; baseline access and later privileged folders need an explicit usable policy. | New Basic member automatically gets approved general documents and shared calendar; private/tiered areas denied; role change/revoke, quotas, recycle-bin recovery, uploads and mobile layouts tested. |
| 7 | Voice capacity and operating limits | Phone-voice checkpoint records only 1.65–1.93 Mbps Wi-Fi upload; 50+ WAN callers unqualified. CPU alone cannot establish capacity. | Refresh sustained upload/latency/loss and host headroom, then stepped audio-only test with actual receive/playout and dropouts. Separate configured room capacity from supported simultaneous callers. Preserve required MULE workloads. |
| 8 | Release and credential upkeep | Pinned production and local media-retry patch need deliberate upgrade validation; scoped native RBAC key expires January 5, 2027. | Document patch/rebase/rollback, current secret/certificate expiry checks and rotation runbook. No broad automatic application upgrades or exposed secrets. |

Recommended next execution: real mobile media acceptance plus fresh-user onboarding,
then backup freshness/recovery and administration. These close user-facing and
operational gaps without introducing a new product or depending on field MULE.
Any physical phone interactions require participant confirmation; browser fixtures
cannot substitute for device hardware evidence.

## Source checkpoints

- [Production Chat](fluxer-production.md) and [phone media](phone-voice.md).
- [Common account runbook](common-account-runbook.md) and [onboarding](onboarding.md).
- [Backup/restore](backup-restore.md), [Windows receiver](windows-backups.md).
- [Acceptance history](acceptance-tests.md); preserve historical results and dates.
- [Owner bench reconnect](owner-itak-reconnect.md).

This hold/backlog changes documentation only. It does not start any listed task,
shut down services, modify grants/DNS/ports/keys or publish an upstream change.
