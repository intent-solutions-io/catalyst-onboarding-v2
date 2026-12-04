# Catalyst Remediation A01 -- Evidence Integrity and Governance

**December 4, 2026.** The original audit established a boundary for evidence and publication. This remediation
makes the boundary durable across handoffs, tests its disclosure assumptions and records exactly which
historical artifacts an authorized reviewer could recover. This report is the dated amendment required by the rollback section of 040. The historical audit reports retain their original dates and conclusions.

| Identification | Reference |
|---|---|
| Original report | A01 · document [040](040-AA-AACR-audit-evidence-boundaries.md) · `catalyst-v2-6dt.1` |
| Historical source | `cedaaf760c904d4b7f5f323d535faee4c0f7be1f` |
| Remediation | `catalyst-v2-fex` · branch `docs/catalyst-v2-fex-evidence-integrity` · [PR #238](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/238) |
| Starting main | `7b05d156b010eee4c5f23125553613a8bda74f28` |
| Final implementation commit and merge SHA | Resolve from the PR head and merge record. The delivered edition and shared Bead record the literal SHAs after the guard verifies main. |

## Findings and dispositions

| Original problem | Verified cause | Correction and location | Verification and remaining limit |
|---|---|---|---|
| A repository change, a test and a production result could be reported as the same outcome. Owner authorization could be inferred from an agent narrative. | Original 040 described evidence boundaries for the investigation. The durable workflow lacked minimum records for all eight claim types and an explicit independent acceptance step. | [009 §2.1](../009-DR-STND-developer-workflow-and-quality-contract.md#21-evidence-for-material-claims) specifies evidence, four authority classifications, public/private custody and post-merge recording. Agent and contributor instructions, blueprint, status, templates and Beads memory point to it. | The register and AAR link pending decisions separately. The policy does not independently establish any disputed historical authorization. |
| A clean scan could be overread as disclosure clearance. | The existing scanner recognizes specific lexical patterns. Some document classes fall outside its default file globs. | Scan explicit publication files and review context manually. Keep restricted originals with the owner. See [scanner source](../../config/personal_data_scan.py) and [scanner regressions](../../tests/test_personal_data_scan.py). | Fifteen three-class synthetic checks passed. Five synthetic context examples passed the scanner despite requiring human judgment. Full historical coverage required explicitly selecting all 47 files. |
| 040 stated private receipts could be retrieved by epic and document. | Report delivery and file manifests were indexed more consistently than the source evidence behind each historical conclusion. | Created a restricted relative-path digest index using the existing evidence store, linked to the audit IDs, source Beads and baseline revision. It distinguishes historical report, delivery receipt, related source and unresolved claim coverage. | 33 reports retrieved and checked. The new locator verified 123 artifact references, including directly related source artifacts for 19 reports. A related artifact is not automatic proof of every finding. Separate reviewer access and restoration remain unverified. |
| Subsequent sessions needed an authoritative remediation inventory and consistent completion record. | The audit, shared Beads, privately prepared governance text and later branch dispositions had different evidence states. | [Register 090](../090-RA-REFF-remediation-register.md) maps all 33 original reports and 14 supporting documents; the [AAR template](../000-AA-TMPL-after-action-report.md#required-remediation-record) covers every required remediation field. The public copies of reports 087–089 record preceding dispositions. | Only A01 has a remediation Bead. The register identifies historical scope, restricted records and future authorization. Original audit findings remain attributable to their original revision. |

## Engineering verification

The implemented controls are in document 009 lines 68–132, including owner authority at line 91
and disclosure at line 104. The existing scanner defines file classes at `config/personal_data_scan.py:43`
and file selection at line 161. The inventory and status keys are in 090. Source documents remain
pinned to their own revision; report 040 supplies the historical baseline.

The isolated command `PYTEST_ARGS='-q tests/test_personal_data_scan.py' scripts/test.sh` passed
14 cases on the publication candidate. It exercises the repository scanner, fixture coverage and
the receipt boundary. Hosted CI and the guarded merge are pending in this candidate edition. PR #238 and the shared Bead will identify the final head and its results.

- Independent QA explicitly scanned all 47 historical Markdown records. The scan covered 2,570 lines and returned zero configured pattern hits. The default evidence set omitted 073–076 and 078. A wider preparation directory contained copies of the scanner and shell script and generated bytecode. None belongs in the historical documentation import.
- Reproduce the class checks with `python3 -m config.personal_data_scan --class CLASS FILE`, selecting `evidence`, `receipt` and `alert` in turn. For each class, two ordinary synthetic inputs, including one using a reserved domain, returned 0. A repository fixture name wrapped across two lines returned 1 without printing the name. Empty and invalid UTF-8 inputs each returned 2. Independent QA also checked five innocuous context examples analogous to a locator, a contractual passage, a small cohort, transcript text and an unsupported authorization statement. All returned 0. The tool cannot adjudicate disclosure or owner authority.
- Independent release operations followed the 33 Beads references and matched the report bytes to the working package and final archive. All 50 checksum entries in the 51-member archive verified. All 33 had historical SMTP acceptance and Sent-copy receipts. Thirty-two had a separate per-epic digest receipt; A01 had a matching source copy. Acceptance by a mail server cannot establish who read the report.
- The original private workspace contained 23 text receipts, four SQL source files and nine analyses. The final archive did not include those 23 receipts or nine analyses. Empty bookkeeping markers were excluded from evidence. The recovery exercise used the owner's existing filesystem principal. A separate authorized principal, backup restore, specific retention term and historical point-in-time replay remain unverified.
- The explicit scan of all 32 complete changed files produced four pattern hits on pre-existing lines. Document 032 contributed two assignment-pattern hits and one email-pattern hit; the contributor guide contributed one email-pattern hit. Comparison with the starting Git blobs confirmed identical lines and categories, with zero new matched lines. The redacted diff secret scan found zero leaks. No matched value is reproduced here.
- After verification, the custodian records the exact candidate checks, independent disposition, hosted results and verified merge in the PR, shared Bead and delivered report. Read each record as of its timestamp.

## Governance and architecture

This branch resumed after the guarded merges of [PR #237](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/237), [PR #212](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/212) and [PR #213](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/213). Each preceding Bead was closed with merge evidence and its owner report was emailed separately. One active docs initiative combined historical publication and the A01 evidence standard. Unrelated local exports and historical worktrees were preserved.

The canonical contract records the owner's sequential branch policy and the retirement of CodeRabbit. Independent specialists, the existing disclosure scanner, Beads, CI, the merge guard and the restricted evidence directory continue to serve their existing roles. No new framework, production component, permission or infrastructure was added. Commit and PR records use the project handoff requirements.

## Production, risk and completion

This change affects engineering records only. It establishes no new deployment, activation or applicant outcome. Reviewers must still apply contextual disclosure judgment, verify access before sharing and respect applicable retention and legal holds. The private archive remains authoritative for restricted texts. For the public corpus, 14 individual historical reports are reproduced byte-for-byte and 040 changes two Markdown hard breaks to paragraph breaks; register 090 provides disclosure-reviewed abstracts for the 18 other individual reports and the 14 consolidated documents. The more detailed originals remain available through the owner-controlled evidence store.

The owner directly authorized A01 and guarded integration in the sequential program. Independent owner acceptance remains a separate decision after delivery. The candidate records pending merge fields using the stable PR reference; the Bead remains open until its independent acceptance criterion is met. A02 requires a new owner directive.
