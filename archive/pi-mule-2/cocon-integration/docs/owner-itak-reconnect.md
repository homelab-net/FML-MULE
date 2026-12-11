## COCON owner personal iTAK restored — bench checkpoint af3b83f

Owner reports Connected October 9. Native iTAK 2.12.3.651 Connected with fresh
13:29:49 UTC event, one phone TLS stream, personal account/UID active and portal
ready. Scheduled reconciliation at 13:30:52 UTC preserved enrollment. Existing
certificate/password/package unchanged; legacy account retained for rollback.
Keep prototype disabled. Bench enrollment timer active; production bridge OFF.
Unattended app renewal/field failover/radios remain separate pending tests.
Current bench details: /home/mule1/cocon-server/docs/owner-itak-reconnect.md
and docs/evidence/owner-itak-reconnect-restored.json. Historical notes follow.

# Owner iTAK reconnect diagnosis — October 8, 2026 Mountain

The phone screenshot shows the personal **COCON Bench Mule** connection failed,
while the old **prototype** connection is active. Physical personal reconnect
remains **PENDING**, superseding the earlier successful import checkpoint.

Verified on the live bench:

- The phone reaches native TCP 8089. Certificate authentication then encounters
  the inactive-account path. Native OTS 1.7.13 references an unbound `username`
  variable when logging an inactive certificate account; the exception conceals
  the actual account rejection. Do not bypass inactive-account enforcement.
- The personal native account is inactive and ordinary/nonadmin. Its existing
  client certificate remains valid through November 7. No credential was reissued.
- The custodian record is `credentials-disabled`, the portal request is `error`,
  and its individual grant has been removed. The original node remains authorized
  and tagged, and the owner remains eligible with the original immutable identity.
- Native audit records show the first disable at **2026-10-08 19:21:25 UTC**, then
  repeated quarantine attempts. The first diagnostic was overwritten; the exact
  initiating event is **UNPROVEN**. Do not label a hypothetical API outage as the
  established cause.
- The live UID is currently bound to the legacy account; the screenshot and native
  readback show the old profile connected. Do not delete either account, its
  certificate rows, the UID, or the working old profile.

## Worker correction deployed

`scripts/mule-self-enrollment.py` now distinguishes an unavailable read of an
existing ready enrollment from a confirmed authorization change. API inspection
errors retain existing state for retry. Confirmed loss of node/tag/grant access,
person ineligibility, expiry and explicit revocation still follow the existing
quarantine path. This does not activate a disabled account or grant new access.
The ready check also rejects mismatched subjects and disabled/revoked records.
New incidents retain a first-failure diagnostic as well as the latest error.

The 53-test repository suite passes, including five new ready-verification tests.
The separate three-case revocation-order simulation also passes: native disable
precedes grant removal, foreign-tag API denial remains closed, and unrelated
requests remain untouched. The enrollment timer is active. No container or native
OTS image was changed for this correction; the reader hotfix remains deployed.

## Guarded recovery awaiting phone action

Cameron was asked to disable **Enabled** on the old **prototype** profile while
leaving **COCON Bench Mule** enabled. Both profiles use the same physical UID.
Do not claim recovery complete before the personal native connection is verified.

Protected bench recovery artifacts are in
`/opt/cocon-server/.runtime/owner-reconnect/`; they must remain outside Git.
`recover.py` performs a read-only preflight by default. The verified preflight
currently reports `legacy_connection_closed: false`, so apply is blocked.

After Cameron confirms the old profile is disabled, rerun the preflight. The
prepared `--apply` transaction checks the original person/node/UID/certificate,
rejects a requested revocation, and requires no live phone 8089 stream. It pauses
only the enrollment timer, saves protected before-state, restores only the exact
individual 8089/8446 grant with full policy tests and readback, conditionally moves
the existing UID from the known legacy account to the known personal account,
uses the existing activation backend, and redelivers the identical private ZIP.
It preserves the legacy account and restarts the timer in `finally`. If any step
fails, inspect the protected checkpoints; do not blindly rerun or overwrite them.

Then reconcile only this request, verify native active/UID ownership and the
phone connection, and observe a subsequent scheduled run. Record the result here
and in the active device handoffs. Unattended real-client certificate renewal,
field failover and LoRa/HaLow qualification remain separate pending tests.
The production community-to-Mule bridge remains **OFF**.
