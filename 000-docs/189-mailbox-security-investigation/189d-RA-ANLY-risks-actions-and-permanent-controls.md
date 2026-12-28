# 189d. Mailbox investigation: risks, actions and permanent controls

## Risk today

| Risk | Rating | State |
|---|---|---|
| People can use a company address without both agreements | High | Open. Owner decisions are made. Agreements wait for catalyst-v2-bbl.25.30 |
| Access may outlast a departure | High | Known cases are restricted or held for a decision. The automatic step is missing |
| Forwarding needs regular review | Medium | Every path is listed for a decision |
| An address can change its holder | Medium | Known changes are recorded. Mail content was not examined |
| A mailbox can be created outside Catalyst | High | Reduced. The tool refuses without membership and both agreements. Direct use of the mail host stays possible. The daily comparison will report it |

No misuse was found. The available evidence cannot rule it out.

## Done in this investigation

- All 218 mailboxes have a category, an origin and a disposition.
- Each of the 81 has a named or explicitly uncertain holder, an evidence grade and a recommended outcome.
- Departure records were checked and corrected where needed. Full closure is not verified in every case.

## After the owner's decisions

[Report 190](../000-aars/190-AA-AACR-membership-and-access-remediation.md) records what was carried out on December 28, what stays blocked
and the decisions still open. The list below is the state of the investigation.

[Report 191](../000-aars/191-AA-AACR-existing-mailboxes-kept-and-one-time-reconciliation.md) built the first control of the
table below and the first part of the fourth. Neither is released. The mailbox tool's restriction is in place. The
daily comparison is designed and not built.

## Needs the owner

1. Keep or remove each of the 81. Keeping someone means completing the missing agreements by a set date.
2. Approve the restriction on the mailbox tool.
3. Decide which forwarding paths and extra mailboxes may stay.

## Permanent controls

| Priority | Control | Tracker | Measure |
|---|---|---|---|
| P0 | Onboarding recognizes an existing mailbox and never creates a second one | catalyst-v2-bbl.25.30 | An existing holder who signs both keeps one mailbox |
| P0 | The mailbox tool refuses without a verified member and both agreements | catalyst-v2-bbl.23 | A test with an unknown person creates nothing |
| P1 | Compare the mail host with Catalyst every day and alert on an account nobody owns | catalyst-v2-bbl.30 | An unowned test account raises an alert within a day |
| P1 | Withdrawal or departure closes access and records proof | catalyst-v2-bbl.31 | No departed person has access after one day |
| P2 | Review ownership, forwarding and extra mailboxes on a schedule | catalyst-v2-bbl.32 | Every exception has a named approver and an expiry date |

Each control uses the existing job system and mail host interface. No second membership list is created.

## Alternatives considered

- **Suspending all 81 at once** would close the gap in a day. It would also cut off team members and people
  who signed what they were asked to sign.
- **Importing all 81 as members** would hide the gap. It would give membership without agreements or proof of control.
- **Individual decisions with a deadline** take longer and keep both the evidence and the people intact. This is
  the recommendation.
