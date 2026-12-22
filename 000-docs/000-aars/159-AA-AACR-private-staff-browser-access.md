# Private staff browser access

## Catalyst operational health — Attention required

Staff need a private way to establish credentials before they can record protected
decisions. An owner instruction by itself cannot authenticate a browser session.
This candidate prepares that path. It does not record any applicant decision or
change the status of an agreement. No new live activation is claimed.

The owner authorized parking [PR 365](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/365)
for this review on 22 December 2026. Its branch was preserved at `a9ec543`.
Numbers 156–158 remain with the earlier work. The return point is the preserved
draft after guarded integration and verification of the ordinary slot.
Milestone 2 remains parked. The controlling incident is `catalyst-v2-bbl.24`.
See the [remediation register](../090-RA-REFF-remediation-register.md) and
[authority matrix](../039-AT-DECR-autonomous-operating-model-and-authority-matrix.md).

## Proposed change and limits

The existing protected operator verifies an approved staff member and contact
independently. The new preparation command requires an approval reference. It
refuses existing devices and usable accounts, preserves roles and prepares devices
under the owner database role. While enrollment is pending the password is unusable.
The web role retains its existing database restrictions.

The private page asks for a username. The person must prove control of the bound
mailbox in the same browser. Preparation lasts 30 minutes and the mail code lasts
10 minutes. Claiming first enrollment changes the account binding. The browser
renders the QR locally and offers manual setup on a single device. It verifies
a time-based code before saving a usable password and showing one-time recovery
codes. The user then signs in normally. Refresh during a valid setup session
can restore the setup screen. Losing the session after claiming the invitation
may require protected owner recovery.

The recovery path covers accounts enrolled through this process. It requires
the existing factor or an unused recovery code. A signed-in password change
also requires the current password. Reset does not replace the authenticator.
Previously enrolled accounts retain their existing recovery procedure. There is
no self-registration, runtime user sign-in or new external agent connection.

## Engineering efficiency and evidence

On 22 December 2026 the first PostgreSQL test exposed a device name exceeding
the existing field limit. The corrected binding fits the schema. An intermediate
88-test run passed. After further work on explicit device selection and session
recovery, the final targeted run passed 96 tests in 202.25 seconds by 20:10 UTC.
It used `scripts/test.sh` with the browser access, staff two-factor, web security,
throttle, selector, staging compose and effect registry modules. Nine browser
access cases cover successful activation, wrong browser, expiry, disabled access,
recovery, change, competing claims and protected devices. Tests use synthetic
mail. Competing claims were exercised sequentially.

Playwright rendered seven synthetic screens at 320, 390, 768 and 1280 pixels.
These layout checks are separate from the Django client tests and do not establish
a live authenticated session. Ruff 0.17.6 passed. At publication preparation the
implementation tree matched the tested export exactly before adding this report,
its index entry and register reference. The private test receipts remain with
the incident. The affected boundaries require the existing full hosted checks.
No repeated local full suite was run. Total CPU cost and independent review
effort were not measured. Hosted and independent results belong to the exact PR.

### Dependency audit correction

The first [hosted audit](https://github.com/intent-solutions-io/catalyst-onboarding-v2/actions/runs/51162923420/job/158012612528)
blocked the candidate on sqlparse 0.6.0. The [maintainer advisory](https://github.com/advisories/GHSA-xmww-55xg-h3vc)
identifies 0.6.1 as the patched version for CVE-2026-112307. Only that dependency changed
in the runtime and development locks. Both published distribution hashes matched independently
downloaded PyPI artifacts. The five-lock pip-audit 2.10.1 check passed on 22 December at
21:25 UTC. Recheck all hosted gates on the corrected revision before integration.

### Independent review correction, December 22

The owner reported independent ChatGPT approval and authorized integration of
[d92156e](https://github.com/intent-solutions-io/catalyst-onboarding-v2/commit/d92156eab12903f6fb7b3414c697a25387195d42)
only. That review did not exercise live login or run local tests independently.
A separate engineering review identified two blockers on that same tree. The
authorization was not used and does not cover the revised candidate.

1. The deployed web role cannot submit mail. A read-only check confirmed the
   missing transport configuration, consistent with production isolation. The
   corrected web path creates a single-attempt ledger action. Only the worker
   sends. Both services must have the browser switch enabled. No mail network
   or mailbox credential was added to web. A short-lived browser proof and a
   signed request binding keep the code and recipient out of the ledger.
   The worker rechecks eligibility, device, account binding and expiry before
   sending. Unknown SMTP outcomes are never automatically retried.
2. Two usernames could simultaneously prepare the same verified mailbox.
   Preparation now locks the normalized recipient before checking ownership.
   Issuance, worker dispatch and browser completion reject conflicting ownership.

The engineering reviewer found both corrections satisfactory on the working diff.
The targeted PostgreSQL run passed 86 tests in 166.32 seconds. It included
competing owner processes with case variants,
a duplicate after issuance, worker-only mail, a disabled worker and uncertain
delivery. Synthetic delivery is separate from actual receipt and login. Record
the final immutable review and hosted disposition on the incident before merge.
No applicant, assistant grant, database migration or legal change is included.

## Release classification correction

[Hosted CI on 7cfbe99](https://github.com/intent-solutions-io/catalyst-onboarding-v2/actions/runs/51185977413)
failed the exact handler inventory on shard one. The worker could send a private
staff proof, but release verification would count that action as unknown applicant
work. The release reader now classifies it as an external staff effect outside
the applicant onboarding guard. The classification grants no dispatch permission.
The two focused inventory and classification tests passed. Applicant verification
and unknown actions retain their guarded classification. The earlier merge
approval does not carry over to this change.

## Release verification and return path

The browser switch defaults off. Preserve the named-device restriction, MFA,
the authenticated actor boundary and the protected lost-factor procedure.
Before enabling, review template delivery, event handling, throttles, storage,
the dependency lock, generated configuration and first-use expiration. Verify
static assets through the private proxy and refusal of public staff requests.
Use a separate guarded release with fresh recovery evidence. Verify the actual
authorized mobile login independently of mail acceptance and applicant progress.
Keep the incident open through operational acceptance.

## PR handoff

Business acceptance: Candidate only. A verified human must complete enrollment and a real private login before acceptance.

Verification: The tested implementation passed 96 targeted tests, Ruff and synthetic mobile layout checks. Independent review, hosted gates and live verification remain separate.

Migration: No database migration or new grant. The protected operator prepares the existing staff account and devices.

Privacy: No applicant data or provider change. Use an independently verified staff address, short-lived browser proof, local QR and protected recovery codes.

Release prerequisites: Require independent review, protected integration, separate release approval, recovery checks, verified private routing and explicit web and worker activation.

Rollback and external effects: Disable the feature and revert through the guarded release path. Review incomplete invitations individually. Preserve working factors and reconcile mail before any new attempt.
