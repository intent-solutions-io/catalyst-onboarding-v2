# Applicant-release reconciliation

**December 4, 2026 · A01.1 applicant-release after-action report**

| Record | Evidence |
|---|---|
| Bead and branch | `catalyst-v2-t1x.14` · `fix/signed-applicant-not-held-by-mail` |
| Starting revision | `cedaaf760c904d4b7f5f323d535faee4c0f7be1f` |
| Implementation revision | `7fa37e127ef6eb915be722434a05bc3adcf3a4f6` |
| First tree tested | `5d5e5bd2d4447efc5e4ebd33acfed474629a383d` |
| Candidate reviewed by owner | `a31638abbf29e80f604f8f78b1c6b260654af85f` · tree `42d497a73de1dc1f766f97c41972dca9631ef812` |
| Implementation review | [PR #237](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/237) |
| Merge and production | See final disposition below. |

This public edition generalizes the size of the original case set. The owner received the complete report.

## Business problem and root cause

The release worker treated open case items as a reason to hold provisioning. Legal-term substring matching also interpreted ordinary technical prose about reliability as legal language. Both behaviors are reproducible with synthetic data. Their contribution to the originally reported production cases was not independently established.

The preserved five-file patch added 88 lines and removed four. It exempted five entire reason codes. Independent tracing established that the same codes are produced for a personal reply, untrusted unmatched mail, a legal question or a genuine case-level blocker. No five-code exception was justified.

## Preservation and tracker reconciliation

The original patch has SHA-256 `b1808b570fdd1540a75f969f1dafbec2d7ff10a4fa2fda40ad31282a3715361c`. Its recovery was checked against a clean copy of the starting revision. The owner received a private recovery copy with the original blocker report. Two tracking exports contained separate local changes and were excluded from the application commit.

The issue existed in local Dolt history and was absent from the freshly synchronized shared tracker. Export, scoped import and shared Dolt push preserved its ID and parent. A fresh clone verified recovery. The observed divergence explains why agents had different task lists. It does not establish who omitted an earlier push. The shared acceptance criteria record the December 4 owner decision.

## Corrective action

Document 023 §17 records the owner's direct authorization for the existing human qualification decision-maker to clear one review item for one message and one case. The existing event ledger records who decided, when, the material reviewed and a bounded justification. A clearance leaves the underlying message open. It grants Bob no additional authority.

| Source | Effect on automatic release |
|---|---|
| Trusted human mail awaiting processing or personal review | Only complete, proven routine content can proceed on its own. The collector verifies a complete plain-text body and empty or unchanged matched subject. A changed subject, other content or historical message requires affirmative review. |
| Unmatched mail attached by sender address | Holds until association and trust are resolved. |
| Legal interpretation, withdrawal or identity concern | Remains subject to its existing protective process. A withdrawal confirmation's expiry is insufficient evidence of rescission. |
| Agent outside authority | A message-specific item with matching agent-reply evidence may qualify. A case-level coordinator item remains blocking. |
| Operational blocker | A specific, proven routine reply held solely by the answer daily limit can proceed. Unattributed, provider, grounding, delivery and case-level blockers stay open and hold release. |

The event is scoped to the open item and reviewed derivative. A different item or new message gets its own check. Existing signature, custody, identity, pause, reservation and duplicate safeguards continue to apply. The worker rechecks eligibility after provider reads and at credential delivery. A newly observed hold before creation is recorded as provably unsent. A later provider conflict receives the existing foreign-mailbox handling.

## Independent review and verification

Two project specialists traced the original code and reviewed the candidate. They identified missing subject/body provenance, recoveries blocked by their own item, lost origin across named approval, a create known to be unsent that could be misclassified, and loss of a hold after an automated answer. Their findings led to changes in the service boundaries and tests. The project independent QA reviewer identified a withdrawal regression involving “cannot proceed” and “cannot continue.” Both phrases now retain the original protective behavior. QA approved the corrected code by inspection, subject to the test correction, CI and owner approval.

An exact-tree run in the repository's isolated environment passed 20 targeted PostgreSQL results. It exercised a qualified person's scoped clearance, the original-message fallback, pending withdrawal, Bob's answer-only daily limit and the legal/withdrawal screens. Earlier development runs tested distinct controls, including synthetic IMAP subject/body provenance and withholding a credential after a hold arrived during login. The first nine-case feedback run reported eight passes and one fixture-permission failure. The corrected scenario passed using the authorized clearance path.

The first hosted full-suite run caught an upstream assessment dependency on downstream mailbox code. The correction placed shared reply evidence in correspondence and the human permission predicate in assessments. The original gate was preserved and six exact-tree PostgreSQL tests passed on the final candidate. Independent QA approved that final tree and executed the original static gate.

A wider development run had 213 passes and one failing test that queried a nonexistent relationship. The corrected assertion uses the stored staff-item ID. A frozen intermediate candidate subsequently passed 81 tests.

The locked staged-file gate passed on 18 Python files. The published-file archive passed Markdown and document-index checks. A checkout-wide Markdown invocation also included installed tool documentation under Git metadata and failed there. The changed specification passed the existing evidence scanner, and gitleaks reported zero findings on the staged patch.

## Remaining limits and operational status

The positive language list is intentionally narrow. Ambiguous messages, incomplete derivatives and inaccessible historical originals can require a person. External effects already dispatched require reconciliation. No production deployment, switch change, applicant mutation or live mailbox receipt was authorized or verified in this work. The production impact on the original cases remains unknown.

The active applicant-release branch was reused. Parked dependency PRs and the private audit package remained separate during this implementation. A02 remediation has not started.

## Owner-authorized final revision

On December 4 the owner authorized a guarded merge of PR #237 after independent QA and successful final-revision checks. The owner separately retired CodeRabbit and retained the requirement for independent engineering review. The checkout preserved the original five-file patch and its digest was rechecked before merge.

The review reproduced a legal escalation miss on the owner-reviewed revision. “What is covered in Terms of Service?” passed the deterministic legal screen because the ordinary “in terms of” exemption removed the word “terms.” The corrected screen preserves a reference to Terms of Service or Terms of Use. Independent QA also identified two ordinary technical phrases concerning use cases and service reliability. The final tests cover those phrases separately and in combination with a legal question. The production worker test exercises the existing human escalation even when the model would have returned an answer.

## Final disposition

**Merged** via the estate guard. The GitHub merge commit was `8629b876d99e6356d9b92c497ab3542c9d13f5c9`. Main and the independent QA candidate have identical trees. The shared Bead was closed with merge evidence and synchronized. The merged feature branch was retired. The main checkout, unrelated tracking exports and pre-existing worktrees were preserved.

| Verification | Result |
|---|---|
| Candidate | `50f24824db71af3f03d8d0c081f9525abfe39264` · tree `ab0bc67d0149b3d6b63b97c54b12784d13f65b4d` |
| Local PostgreSQL | `PYTEST_ARGS='-q tests/test_agent_correspondence.py -k n2' scripts/test.sh` · 27 passed, 25 deselected |
| Independent QA | Final tree approved. Nine independent classifier cases passed. QA inspected the diff against the previously approved authority and provisioning code. |
| Hosted runtime | PASS: all 2989 tests executed exactly once across 4 shards; all 340 acceptance groups passed |
| CI and image | Both successful on the candidate revision. |
| Disclosure | Final two-commit delta scanned with gitleaks, zero findings. |
| Deployment, activation and applicant outcomes | Unverified. This initiative authorized engineering and merge only. |

The owner supplied the clearance policy and the conditional merge authorization. No further owner decision is outstanding for this merge. PR #212 is the next authorized initiative.

[PR #237](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/237) · [Merge](https://github.com/intent-solutions-io/catalyst-onboarding-v2/commit/8629b876d99e6356d9b92c497ab3542c9d13f5c9) · [Final CI](https://github.com/intent-solutions-io/catalyst-onboarding-v2/actions/runs/47428753599) · [Image](https://github.com/intent-solutions-io/catalyst-onboarding-v2/actions/runs/47428753742) · [Clearance decision](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/50f24824db71af3f03d8d0c081f9525abfe39264/000-docs/023-AT-DSGN-p5-provisioning-specification.md#17-mailbox-release-with-outstanding-correspondence)
