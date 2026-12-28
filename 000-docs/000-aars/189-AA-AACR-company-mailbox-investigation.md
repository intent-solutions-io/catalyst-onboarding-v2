# 189. Who holds the company's mailboxes, and how the gap arose

## Owner report

**What happened.** The company has 218 mailboxes. Of these, 127 belong to verified active members and 10 are
functional. The other 81 are held outside active membership. For 75 of them, at least one of the two agreements
is missing for the recorded holder. One attribution is unconfirmed, and signatures under another address can exist.

**How and when.** 74 of the 81 were created before September 28, 2026, when the first NDA was issued. One roster
run on July 28 moved 47 of them from the earlier mail platform. Another 27 were created later, up to September. No agreement existed that these people could have signed first.

**The current route works.** Every active member's mailbox was created after both agreements were completed.
All 20 mailboxes added since December 18 came through Catalyst V2.

**What was missing.** A mailbox tool outside Catalyst has no agreement check. Nobody regularly compared the mail
host with the membership record. Leaving did not close access automatically. Most individual creations
have no recorded approver.

**People.** We estimate 285 to 292 people associated with the company. About 205 hold a mailbox.

**Exposure.** People without both agreements can use a company address. Some company mail can leave the domain
through forwarding. We found no misuse. The available evidence cannot rule it out.

**What changed.** Every one of the 81 now has a holder, stated with its certainty, and a recommended outcome.
Departure records were checked. Access changes made in this investigation have a provider receipt. Full closure is
not verified. No member was contacted, merged or attached. Membership stays at 127.

**What did not run.** We requested no logs or support from the mail provider, by owner decision. We did not sign in to any
mailbox or examine the content of reassigned ones. The two access outcomes left open in
[188](188-AA-AACR-production-release-and-member-support.md) remain unconfirmed.

**Decisions and recommendations**

| Decision | Recommendation | Action |
|---|---|---|
| Keep or remove each of the 81 | Keep 54. Remove the rest or decide individually | Mark the private sheet |
| Restrict the mailbox tool | Approve now. Nobody uses it for a person until then | Approve the first part of catalyst-v2-bbl.23 |
| Unsigned requests that expire soon | Let them lapse. Issue both agreements in order to those who are kept | Confirm, or name who should get a reminder |
| Forwarding and extra mailboxes | Keep only those with a purpose and an approver | Mark the private sheet |

The private companion holds the names, the sheet, one dossier per mailbox, the 22 answers and the evidence manifest.
[Folder 189](../189-mailbox-security-investigation/189a-RA-ANLY-scope-method-and-limits.md) holds the public analysis.

## 1. Summary and business value

The owner can now decide person by person who keeps a company address. The history shows that the gap came mostly from
the time before agreements, so the remedy is to finish or end each old case and close the remaining side route.

## 2. Scope and results

- The snapshot of December 28, 04:08 UTC matched the December 27 mailbox list exactly. Production served `3d7b5d0`.
- [189b](../189-mailbox-security-investigation/189b-RA-ANLY-timeline-and-root-causes.md) gives the timeline and causes.
- [189c](../189-mailbox-security-investigation/189c-RA-ANLY-aggregate-reconciliation.md) reconciles the totals.
- [189d](../189-mailbox-security-investigation/189d-RA-ANLY-risks-actions-and-permanent-controls.md) lists risks and controls.

## 3. Architecture and tradeoffs

Nothing in the application changed. Catalyst V2 remains the only membership record. The investigation's register is
evidence and must not be used to choose recipients. We chose individual decisions over suspending the whole
group, because the group includes team members and people who signed everything they were sent.

## 4. Verification evidence

- Sixteen source files were frozen with SHA-256. An independent recount confirmed the hashes and the main mailbox
  counts. The split of accounts outside active membership relies on report 187. People counts are estimates.
- The recount corrected five of eleven conclusions before publication. The most important: 36 mailboxes
  first described as hand-made came from the first-generation system after both signatures.
- Restricted access was read again separately. The restriction itself rests on the provider's confirmation.
- The document lint and index check passed. A comparison with 1,318 private identifiers and 331 names found no match.
- An independent review of the first commit and of the second requested changes, eleven in all. All were made. The
  [pull request](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/398) records the test results, the final review and the hosted checks.

## 5. Issues and root causes

The six causes are in [189b](../189-mailbox-security-investigation/189b-RA-ANLY-timeline-and-root-causes.md). During the
work, departure evidence in the earlier register needed correction. The investigation's own record reflects it.

## 6. Lessons learned

- Date the accounts first. The dates explained most of the gap within an hour.
- A label such as "departed" needs the person's own statement or a recorded removal, and no later contrary act.
- An access change counts only with a receipt.

## 7. Operational impact and cost

No message went to a member, and no agreement or membership changed. The private record lists access changes.

## 8. Rollback and validation

Reverting this record changes no mailbox. If a former holder returns, normal onboarding gives access again.

## 9. Next steps

1. The owner marks the private sheet and decides on the mailbox tool.
2. An agent carries out the marked actions under catalyst-v2-bbl.23, one person at a time.
3. The permanent controls follow in catalyst-v2-bbl.30, catalyst-v2-bbl.31 and catalyst-v2-bbl.32.
4. catalyst-v2-bbl.25.29 and catalyst-v2-dy7.11.15 stay open for the owner's audit.

## SDLC and CI/CD efficiency

- One lead and three specialists did the work. Duplicates and agreements ran in parallel. The lead traced mailbox
  history itself, because the sources were already open. The recount started after both had finished.
- The planned order put the list of 81 first. It was ready within 15 minutes of the snapshot.
- MiniMax-M4 reviewed the method with invented cases. Two earlier attempts ran out of output. No private data was sent.
- Only Markdown changed, so the documentation lane applies. Local checks cover the documents and their five test modules.

## PR handoff

Business acceptance: The owner can decide on each mailbox from named evidence and approve the permanent controls.

Verification: Independent recount, document checks, disclosure comparison and review of the exact commit.

Migration: None.

Privacy: Aggregates only. Names, addresses, case references and dossiers stay in restricted custody.

Release prerequisites: None. No application code changed.

Rollback and external effects: Reverting the documents does not undo an access restriction.
