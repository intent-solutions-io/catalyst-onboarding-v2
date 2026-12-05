## Summary and business justification

Describe the problem, approved requirement, intended outcome, included scope and exclusions.

## Traceability

Record the Bead, epic, requirement, ADR, relevant issues, dependencies and required owner approval.

## Implementation and architecture

Explain the change and alternatives. Identify affected boundaries, persistence, state transitions,
permissions, agent authority, provider effects, operations and infrastructure. Name changed invariants.

## Tests and independent review

List commands and actual results, regression and acceptance coverage, review findings, limitations and
unrun checks with reasons. Link CI and distinguish local, synthetic and production evidence.

## Security, privacy and production impact

Explain data handling and access impact, migrations, configuration, activation, deployment prerequisites,
external effects and applicant-facing changes.

## Rollback

Give the rollback steps. Identify effects requiring reconciliation after code rollback.

## Acceptance and remaining work

List Bead acceptance criteria with evidence for each and identify genuinely deferred work.

## Merge readiness

- [ ] Authorized scope and acceptance complete
- [ ] Required tests and CI pass with linked evidence
- [ ] Independent review complete and blocking findings resolved
- [ ] Documentation synchronized and required owner approval recorded
- [ ] Branch contains only this initiative

For each material claim record its category and minimum evidence under [evidence requirements in document 009 §2.1](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/main/000-docs/009-DR-STND-developer-workflow-and-quality-contract.md#21-evidence-for-material-claims). Record the exact head, acceptance authority and supporting private reference where authorized.

For an engineering report, link the repository AAR, index, register 090 and shared Bead under 009 §2.1. Record consequential decision scope under §2.2.

Numbered remediations from A05 follow 009 §2.3. Publish the candidate AAR, PR URL, exact HEAD and verification results, then stop before merge. Keep the Bead open until independent pre-merge review and explicit owner authorization for that SHA, followed by guarded merge and verified main.

## Engineering efficiency

State the risk category, affected consumers, checks run locally and why, evidence reused or deliberately omitted, full-suite justification, CI run references and measured resource use. Record outstanding inefficiencies and any proposed gate change under document 009 §5.7.
