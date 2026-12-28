# 189a. Mailbox investigation: scope, method and limits

**Investigated:** December 28, 2026. **Snapshot:** 04:08 UTC (December 27, 22:08 US Central, -06:00).
**Tracker:** catalyst-v2-bbl.25.29. **Report:** [AAR 189](../000-aars/189-AA-AACR-company-mailbox-investigation.md).

## Question

The company domain has 218 mailboxes and 127 verified active members. The investigation asked who holds
the others, how they got them, what risk that creates and how to stop it.

## Method

1. One fresh read-only snapshot of the mail host, the Catalyst database and the signing service was compared
   with the December 27 baseline in [187](../000-aars/187-AA-AACR-membership-and-identity-review.md).
2. Earlier evidence was added: the July account export and roster, dated host lists, company
   correspondence, repository history and the timestamps of mailbox commands in local session logs.
3. Every source file was frozen with its row count and SHA-256 before analysis.
4. Separate specialists examined duplicates and agreements. A third recounted the totals from the
   frozen files with its own scripts and tried to refute each conclusion.
5. One external model reviewed the method using invented cases only.

## Evidence rules

- **Dates** are labelled *event*, *no later than* or *unknown*. A discovery date never replaces an event date.
- **Duplicates** are confirmed only by the same verified contact, matching administrator or directory
  records, or a confirmed address change. Names,
  similar spellings and forwarding produce candidates. Nothing was merged.
- **Earlier rules** are judged by what applied at the time. A mailbox created before agreements existed
  did not break the later rule.
- **Agreements** count when the signing service shows them completed. An unsigned request does not count.

## Limits

- The mail host's interface does not cover the full history of an account. "No sign of use" means none in the available evidence.
- Local session logs for late July to mid-August are incomplete. Many individual creations from that
  period have no recorded creator or approver.
- An agreement on paper or with another provider would not appear.
- The July export shows who was recorded then. It cannot prove who controls a mailbox today.
- The division between unresolved, inactive and functional accounts relies on the reviewed 187 register.
- The retired first system was not restored. Its records already imported into Catalyst V2 were used.

Names, addresses, case references and the individual files are in restricted custody.
