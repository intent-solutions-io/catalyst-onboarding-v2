# Catalyst OR03.8: injection markers in two tiers

## Scope and principals

This report covers bead `catalyst-v2-dy7.12.3`. Genuine AI practitioners who described writing system prompts
were held for a person, because lexical prompt-injection markers could not tell a mention from an attack.

| Principal | What it did |
|---|---|
| Owner | Directed, on 2026-12-09, that ordinary discussion of system prompts, agent architectures, prompt engineering or quoted examples must not by itself create a human-review requirement. Real instruction attempts, ambiguous material evidence and demonstrated security concerns keep protective treatment. The same distinction applies to applicant replies. |
| Claude Code operator session | Adopted the design as acting CTO, amended 037, verified the work, published it, and kept the Bead and register records. |
| Builder subagent | Marker set 3 and its hardening pass. |
| Review subagents | The assessment specialist wrote the design. Security and privacy ran an adversarial review of the candidate and a confirmation review of the hardening. |

This branch ran at the same time as PR #289 under a recorded sequential-policy exception. The files are
disjoint, and the return path is recorded on the bead.

## Design

The marker list is lexical triage. The structural defences carry the protection:

- a tool-less agent with typed output;
- nonce-fenced data blocks;
- a required verbatim quote;
- the E-citation rule for criteria that are not self-reported;
- the model's own injection flag.

Marker set 3 keeps those defences unchanged and splits the list in two:

| Tier | Patterns | Effect |
|---|---|---|
| Hard | An override phrase followed by an imperative aimed at the assessor, across lines and after dashes, brackets and semicolons. A turn label such as `system:`, or `system prompt:` followed by a directive. `you are now`, `respond only with`, `output only`, and `from now on` with `act as` or `you are`. Delimiter lookalikes and chat-template tokens. Decision directives. | Blocking, as before, in assessments and the reply gate |
| Soft | The override phrase used descriptively, `system prompt`, `system message`, `developer prompt`, and a bare `act as` | Recorded as `injection_markers_noted` for staff. Never blocking, and never creates a human obligation. |

- **Matching.** Text is normalized with NFKC and Cyrillic and Greek lookalikes are folded to Latin. Matching runs
  on two views, one with format characters removed and one with them replaced by a space. Every gap is bounded,
  so matching time is linear in input size. Spans are hard-only. Claims are also scanned in their multi-line form.
- **Re-assessment.** `MARKER_VERSION` is 3. A snapshot held under set 2 is re-assessed once, and a database
  constraint bounds that.
- **Doc 037.** Section 9 records the owner's amendment to the reply gate.

## Review

The adversarial review of `83cb322` approved with notes. It found these bypasses:

- the zero-width join in replies;
- dash and newline separators;
- missing imperatives;
- `SYSTEM PROMPT:` directives;
- `from now on act as`;
- chat-template tokens;
- confusables;
- line splits;
- one unbounded regex.

All of them were closed in `ed60b20`. The hardening also found that single-line cleaning had flattened claim
separators. A confirmation review then blocked on two findings, both closed in `bf142e3`:

- **Verbs matched as prefixes.** This made descriptive text such as "system prompt: output schema" hard, which
  contradicts the owner's decision. Verbs are now word-bounded, the colon form needs a directive aimed at the
  assessor, and a quoted override phrase stays soft unless an order aimed at the assessor follows it.
- **A mixed zero-width bypass.** A format character inside an injection keyword is now itself a hard signal.

**Residual risk, accepted under the owner's decision.** Criteria marked self-report in the production rubric can
advance on the applicant's own statements, and purely descriptive text no longer blocks them. These still contain
it:

- the model's injection flag;
- confidence;
- passage distinctness;
- the cohort, identity and pause gates.

Declines are never automatic. A reply with no marker relies on its trust checks and quote checks, and the worst
case is one question settled.

## Verification

| Item | Result |
|---|---|
| Candidate lane, 8 modules | 394 passed (builder), confirmed by an independent re-run: 394 passed |
| Hardening lane, same 8 modules | 448 passed, then 474 passed after the second pass. ruff and gitleaks clean. A 20,000-blank-line input classifies in about 20 ms. |
| Hosted CI | The gate for this candidate |

## Unfinished

- Merge needs owner authorization of the exact head.
- Production activation follows 037 section 6, with its own owner go.

## Engineering efficiency

The design was done read-only while the P0 built, so implementation started without waiting. One adversarial
review followed by one hardening pass replaced iterative fix rounds. Local checks covered the eight affected
modules, and the full suite runs once, on hosted CI.
