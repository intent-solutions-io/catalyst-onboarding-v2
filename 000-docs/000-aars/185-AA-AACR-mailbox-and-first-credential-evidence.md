# Mailbox and first credential evidence

December 27, 2026 UTC • catalyst-v2-dy7.9.5 • [report 184](184-AA-AACR-completed-import-and-membership.md)

## Owner report

Catalyst can now check whether the reserved mailbox is free, whether this case created it after
checking for absence, and whether its first credential was delivered. A mailbox already on the host,
a disputed owner or an uncertain delivery holds the affected step. A missing or stale listing
is a fault. The synthetic journey resumed its original verification once with all seven sources
present. Production remains on `58e0ba5`. No applicant advanced in this session.

All seven sources now have implementation paths. The next engineering task is
`catalyst-v2-dy7.9.17`, the User Agreement signing link. It depends on an executed and verified
NDA and the existing signing-link producer. Until that work is complete the later link holds.

## Evidence and limits

The mail host supplier uses its two existing reads. Its second document binds suspended accounts,
conflicting address forms and forwarding destinations to the exact identity listing. An unusual
destination is counted. The producer checks domain, ownership, prior requests, imported mailbox
history, the creation attempt and the matching verification event. Its positive result is specific
to one reservation, one setup and one case. The publisher checks every stream against the obligation.

| Situation | Result |
|---|---|
| Approved reservation, absent account, no earlier activity | Creation can proceed |
| Same account, recorded absence and successful creation, matching provider read | First credential can proceed |
| One completed first series with its delivery evidence | Activation or the applicable welcome can proceed |
| Replaced link, second request, changed address or manual creation | Hold. Bob checks the series, ownership and address history. Staff reconcile manual work before any further action |
| Missing, inconsistent or expired supplier evidence | Withdraw the pin and repair the source |

The completed import, Django history, identity, membership, mailbox, agreements and correspondence
each have a source. The agreement link above and separate member service, invitation and adoption
contracts still limit the journey. The mail host gives no total. A short list above the floors can
escape detection. Before commissioning, verify coverage and obtain owner acceptance of the reliance
on the shared listing and the application's own prior observations. The earlier membership decision
covers members known only under another address. See [141](../141-OD-CHNG-commissioning-the-seven-onboarding-history-sources.md).

## Verification

The supplier tests exercise two reads and the digest projection. PostgreSQL tests exercise the
dedicated login, denied secret reads and writes, new and disputed addresses, first delivery and
activation. The seven-source test uses the mailbox producer and synthetic captures for the other
external sources. A mismatched listing withdraws the pin. The deployment checks cover the
generated stacks, migration inventory, role provisioning, the cycle and the runbook. Systemd 255
verified the unit definitions in an isolated container. The exact revision, review decision and
hosted result belong to the pull request.

## Engineering efficiency and model use

Codex integrated the supplier, producer, migration, tests and runbook. MiniMax-M4 used the existing
international M Plan endpoint. Six requests reported 82,788 tokens. Four produced usable material.
The matrix informed stream checks, the supplier test draft informed address-form cases and the
review prompted event binding and effect-specific status checks. The runbook review improved the
rollback order. Codex retained the rule that an unusual destination alone cannot hold everybody
and used the verifier's own action reference. Two requests exhausted their budgets. Plan credit
units were unavailable.

One lead, one model assistant and one independent review assignment. The first tests exposed
two incorrect hold expectations, an omitted migration in the inventory and an outdated drop-in
count. The corrected tests use the first failing stream and retain both migration entries. The independent reviewer identified excessive
access to imported JSON, invalid historical digests, conflicting delivery payloads and duplicate
verification events. Two restricted views and exact event checks address those findings. The
first retest correctly denied the application login access to the views. The test harness now
uses the dedicated login for every mailbox read. The raw database cursor returned event JSON
as text, which held a valid delivery. The producer now decodes it before comparing the payload.
The session resumed after two premature stops. The final implementation pass began at 03:27 UTC.
The PR records elapsed time through review and hosted verification.

## PR handoff

Business acceptance: A new reservation can proceed when absent. Only the same verified mailbox and its first credential qualify for continuation. A disputed claim holds the step.

Verification: Synthetic PostgreSQL, supplier and seven-source cycle tests, role reversal and unit verification. Independent review and hosted checks are recorded against the exact PR revision.

Migration: Provision the separate capture_mailbox login before workflow 0020. Verify six readable tables, two restricted views and zero writes.

Privacy: The supplier writes digests only. The capture login cannot read tokens or sealed passwords.

Release prerequisites: Guarded integration, attested image, release approval, a restore receipt or exception, owner decisions and provider coverage checks in [141](../141-OD-CHNG-commissioning-the-seven-onboarding-history-sources.md).

Rollback and external effects: Hold dispatches, stop the cycle, withdraw pins and verify revocation of workflow 0020 grants before retiring the login. No live provider action.
