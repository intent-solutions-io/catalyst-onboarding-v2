# Testing Context — catalyst-onboarding-v2

<!-- Managed by audit-tests + implement-tests. Policy sections engineer-owned. -->
<!-- 2026-12-12: first audit. The policy sections below are PROPOSED by the acting CTO (owner delegation of
     2026-12-12) and become binding when the owner or acting CTO pins them with `audit-harness init`. Repository
     standards take precedence: 009 §5 (CI lanes, hosted full suite as the gate), tests/acceptance.py (requirements
     register). -->

## Classification (policy)

Repo type: service (+ agent definitions under `.claude/agents/`)
Primary language(s): python (Django 5.2, PostgreSQL 16)
Applicable layers: L1, L2, L3, L4-integration, L4-contract, L4-migration, L5-security, L5-perf, L6-smoke, L7
Waived layers: L5-a11y (staff and applicant screens are server-rendered forms; phone layout is checked by `tests/browser_phone_check.py`), L6-BDD (journeys are tested over real HTTP instead of Gherkin), L6-visual
Compliance overlay: none

## Thresholds (policy, hash-pinned)

coverage.line: 86         # PROPOSED: first hosted baseline 86.7% (run 48940499122) minus slack; ratchet up only
coverage.branch: 76       # PROPOSED: first hosted baseline 77.0% minus slack; ratchet up only. Not yet enforced:
                          # re-baseline after subprocess coverage, then pin as a required check after ~5 stable main runs
mutation.kill_rate: deferred  # PROPOSED: scoped first to workflow/ledger.py, workflow/journal.py, provisioning/reveal.py
crap.prod_max: 30         # PROPOSED: enforced on new and changed functions; existing offenders listed in a baseline file
crap.test_max: 15         # PROPOSED: advisory until the baseline exists
crap.project_avg: 10      # PROPOSED: advisory
flaky.tolerance: 0/3runs  # investigate, never rerun until green (bbl.4, bbl.13, bbl.19)
security.sast: required   # PROPOSED: Bandit or CodeQL on every PR

## Installed gates (observational)

L0: @intentsolutions/audit-harness v3.0.0 (vendored, scripts/audit-harness)
L1: staged hook `scripts/install_fast_checks.py` (ruff format + check, whitespace) chained after the Beads hooks; CI shards + required `runtime`, `docs`, image `build`; merge guard `safe-merge` outside the repo
L2: ruff 0.17.6 (default rules E4 E7 E9 F), gitleaks 8.30.1 over history, pip-audit over all locked requirement files, Grype image scan, markdownlint-cli2 + doc index check; no type checker (deliberate, pyproject.toml; waiver to be pinned)
L3: pytest 9.2 + pytest-django against PostgreSQL 16.15 by digest (`scripts/test.sh`, `compose.yaml`); architecture as tests (`tests/test_effect_registry.py`, `tests/test_dispatch_coverage.py`, `tests/test_pydanticai_boundary.py`); coverage.py measured in the CI shards (advisory, no floor yet); no mutation, CRAP or property tests
L4-integration: real database, worker child processes, loopback SMTP and IMAP servers
L4-migration: approved migration set, `makemigrations --check`, EXPAND_SAFE review (`config/release.py`), reverse-and-reapply tests
L4-contract: hand-modelled provider fakes (Documenso, MXroute, Twenty, MiniMax test models); no schema verification
L5-security: guard, throttle, egress, two-factor, injection-marker and personal-data tests; SAST: CodeQL (advisory, `.github/workflows/codeql.yml`)
L6-smoke: `scripts/live_canary.py`, `scripts/staging_check.sh` (run by hand)
L7: `tests/acceptance.py` register enforced by `tests/conftest.py`, `scripts/ci_shards.py`, `tests/test_acceptance.py`

## Frameworks (observational)

unit: pytest 9.2
coverage: coverage.py 7.17.5 (advisory, measured in CI; floor set from the first baseline) — first baseline 86.7% line / 77.0% branch (run 48940499122); not measured: worker subprocesses, manage.py, deploy/, scripts/
SAST: CodeQL (advisory)
mutation: none
e2e: pytest journey tests over Django HTTP; Playwright phone-width check (`browser.yml`, dispatch only)
bdd: none

## Last audit (observational)

date: 2026-12-12
grade: C (70/100)
auditor: audit-tests (audit-harness 3.0.0 via npx)
commit: 21c29a5
p0_gaps: 4 (no coverage measurement or floor; no CRAP gate on real coverage; no SAST; REQ-023 uncovered, linked to catalyst-v2-6dt.6.2)
p1_gaps: 8 (see TEST_AUDIT.md)
p2_gaps: 5

## Traceability (observational, updated by audit-tests)

rtm.source_of_truth: tests/acceptance.py (tests/RTM.md is a derived view)
rtm.total_requirements: 39 PRD requirements (002 §7)
rtm.by_moscow:
  must: 39 (38 covered, 1 uncovered: REQ-023)
  should: 0
  could: 0
rtm.register_cases: 227 numbered (all mapped; 13 P6 cases partial) + 133 supporting groups
rtm.orphaned_tests: 248 of 2,719 test functions
personas.declared: 11
personas.under_threshold: 0 (counsel at exactly 80%)
journeys.declared: 1 (J-01 to J-16)
journeys.steps_covered: 16 of 16 (all at L4; 12 also end-to-end)

## Hash manifest

version: 2
last_init: none (not yet pinned)
protected_files: tests/TESTING.md#policy
