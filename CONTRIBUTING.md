# Contributing to catalyst-onboarding-v2

Thank you for your interest in contributing to **catalyst-onboarding-v2**! This guide will help you get started.

## Sequential development

The owner requires one authorized initiative, one active implementation branch and one implementation
PR through reviewed merge and evidence-backed closure. Before editing, run the session preflight in
[the workflow contract](000-docs/009-DR-STND-developer-workflow-and-quality-contract.md#owner-governance-for-sequential-development-2026-12-04).
Resume the active Bead after handoff. Inventory conflicts and preserve unique work. Owner-authorized
exceptions require a recorded return path. This policy takes precedence over managed Beads defaults. For task authority, product decisions and fresh-checkout guidance, see [009 §1.1](000-docs/009-DR-STND-developer-workflow-and-quality-contract.md#11-finding-the-governing-source).

## Getting Started

### Prerequisites

<!-- Language: generic — the skill customizes this section -->
- Git
- GitHub account
- Development environment for generic

### Development Setup

```bash
# Clone the repository
git clone https://github.com/intent-solutions-io/catalyst-onboarding-v2.git
cd catalyst-onboarding-v2

# Set up your development environment
# (language-specific setup instructions go here)
```

## How to Contribute

### Reporting Bugs

1. Search [existing issues](https://github.com/intent-solutions-io/catalyst-onboarding-v2/issues) first
2. Open a [bug report](https://github.com/intent-solutions-io/catalyst-onboarding-v2/issues/new?template=bug_report.md)
3. Include reproduction steps, expected vs actual behavior, and environment details

### Suggesting Enhancements

1. Check [existing feature requests](https://github.com/intent-solutions-io/catalyst-onboarding-v2/issues?q=label%3Aenhancement)
2. Open a [feature request](https://github.com/intent-solutions-io/catalyst-onboarding-v2/issues/new?template=feature_request.md)

### Pull Requests

Select an authorized Bead, run the session preflight and complete the existing initiative first.
Use a branch such as `docs/<bead-id>-architecture-audit` only after preflight clears.
From the implementation checkout, run the [active Bead and branch check](000-docs/009-DR-STND-developer-workflow-and-quality-contract.md#82-before-creating-a-branch)
against the authorized synchronized tracker before editing and before publication.
Open one documented draft PR for the initiative. Record independent review, resolved findings,
required checks and owner approval before an approved merge.

## Development process

Run `scripts/check-docs.sh` for documentation. Runtime changes use the isolated PostgreSQL
suite in `scripts/test.sh` and the required gates in the workflow contract.

## Style Guides

### Commit Messages

Use an imperative Conventional Commit subject and the required body in
[the commit template](.gitmessage). Record the reason, change, architectural impact, verification,
risk and rollback, and references. The tracked template can be supplied to Git with
`git commit -t .gitmessage`. This repository does not enable it in a developer's local Git config.
Before publishing an implementation candidate, run the [source commit evidence check](000-docs/009-DR-STND-developer-workflow-and-quality-contract.md#commit-and-review-evidence)
over its exact base and head. Identify the preparer and directing authority separately from Git identity
and obtain independent review on the resulting revision.

### Code Style

<!-- Language: generic — style varies by language -->
- Follow the project's existing conventions
- Run linting before committing
- Write clear, self-documenting code
- Add comments only where logic isn't obvious

## Community

- **Questions**: [GitHub Issues](https://github.com/intent-solutions-io/catalyst-onboarding-v2/issues)
- **Bugs**: [Issue Tracker](https://github.com/intent-solutions-io/catalyst-onboarding-v2/issues)
- **Email**: jeremy@intentsolutions.io

## License

By contributing, you agree that your contributions will be licensed under the
project's [Apache-2.0 License](LICENSE).

---

*Thank you for helping improve catalyst-onboarding-v2!*

Every handoff and completion claim follows the [evidence requirements in document 009 §2.1](000-docs/009-DR-STND-developer-workflow-and-quality-contract.md#21-evidence-for-material-claims).

## Verification scope

Use the risk matrix and input-equivalence rules in [the workflow contract](000-docs/009-DR-STND-developer-workflow-and-quality-contract.md#57-proportionate-verification-and-reuse). Record the selected checks and reasons in Beads, the PR and the AAR.
