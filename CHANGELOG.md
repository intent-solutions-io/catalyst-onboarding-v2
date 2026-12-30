# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed

- Add a host policy to retry the public request form and signing proxy after a slow network start. [Report 202](000-docs/000-aars/202-AA-AACR-request-form-boot-recovery.md)
- Stop repeat countersignatures after a lost reply, a worker interruption or a restore. [Report 200](000-docs/000-aars/200-AA-AACR-countersignature-recovery.md)
- Recheck holds before sending a verification and refuse ambiguous receipts or inconsistent supplier lists. [Report 199](000-docs/000-aars/199-AA-AACR-first-verification-evidence.md)
- Count quiet days only after the final signing reminder is accepted. A reply linked by staff stops a pending closing note. ([Report 198](000-docs/000-aars/198-AA-AACR-closing-after-accepted-reminders.md))
- Check each clarification reminder against its own question, earlier deliveries and incoming replies before sending. ([Report 197](000-docs/000-aars/197-AA-AACR-clarification-reminder-evidence.md))
- Refuse incomplete Sent listings and allow one recheck for new mail within the same deadline. ([Report 196](000-docs/000-aars/196-AA-AACR-complete-sent-listing.md))
- A signing reminder and its numbered link can each be checked against earlier deliveries and the still unsigned agreement. ([Report 195](000-docs/000-aars/195-AA-AACR-signing-reminder-evidence.md))
- The correspondence check can distinguish a completed NDA’s link from a duplicate User Agreement link. ([PR #404](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/404), [report 194](000-docs/000-aars/194-AA-AACR-later-signing-links.md))

## [v0.3.0] - 2026-12-28

This is a version of the repository, not a deployment. Production has served `cab5bee` (PR #401) since 2026-12-28
22:39 UTC. The tagged commit is later and differs from it by documentation, changelog and version files only. The
entry covers the changes merged after `v0.2.0`. Statements such as "switched off" describe a change as it was merged.

For operators: this range adds database migrations in `applications`, `correspondence`, `erasure`, `provisioning`
and `workflow`, removes two mail retry settings (see Removed)
and shortens two waiting times (see Changed).

### Added

- Production now supports password recovery through a verified agreement signer when a member lacks a confirmed private address. Four of eight people still need a company decision. New tests protect reply review and incomplete case history. All 76 unresolved mailbox links and 27 signed claims remain held. ([PR #397](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/397), [report 188](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/188-AA-AACR-production-release-and-member-support.md))
- Catalyst checks the reserved mailbox against the mail host and the case’s creation, verification and credential history. A disputed address or earlier delivery holds the step. ([#394](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/394), [185](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/185-AA-AACR-mailbox-and-first-credential-evidence.md))
- Catalyst checks the completed import and the signing and mail host listings for prior onboarding and membership. It no longer needs a separate address list from the retired system. ([#393](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/393), [184](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/184-AA-AACR-completed-import-and-membership.md))
- Before the system writes to somebody for the first time, two lists from outside the application can show whether the address already belongs to somebody: one from the mail host, asked anew every minute, and one from the first system. The programs that collect such evidence now accept their key the way the server hands it over. When this was merged, nothing of it was set up on the server. (#391, [182](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/182-AA-AACR-two-lists-that-show-who-is-already-known.md))
- Members who came over from the first system and never confirmed a private address can use the page for a lost mailbox password too. The link goes to the address that signed their User Agreement, and nowhere else. (#388, [179](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/179-AA-AACR-a-password-link-without-a-confirmed-address.md))
- A letter that arrives after somebody's data was erased can be erased too, or kept, by a decision that a restore carries out again. Until now such a letter kept a restored system locked. (#387, [178](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/178-AA-AACR-letters-that-arrive-after-an-erasure.md))
- A signed agreement counts as stored only when the signing service, our own records and a separate measurement of the sealed files agree. When this was merged, nothing of it ran yet: its programs still had to be set up on the server. (#386, [177](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/177-AA-AACR-independent-proof-of-stored-agreements.md))
- Mail that belongs to no application is counted in the daily report until somebody has looked at it, and raises an alarm after a day. (#383, [174](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/174-AA-AACR-mail-without-an-application-stays-in-the-report.md))
- Whoever answers the closing email gets the signing link once more by itself, then one reminder and one closing date. (#382, [173](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/173-AA-AACR-signing-link-again-after-a-return.md))
- Shorter reminder and closing times for new requests are built and switched off. (#380, [171](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/171-AA-AACR-shorter-times-for-new-requests-only.md))
- Three answers of the owner, on AI tools and on naming the company, are approved answers. (#378, [169](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/169-AA-AACR-the-owners-answers-on-ai-tools-and-naming.md))
- Each newly completed agreement brings its signer an email with the way to the signed document, once the text of that email is approved. (#377, [168](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/168-AA-AACR-a-copy-of-every-signed-agreement.md))
- An active member who lost the mailbox password can choose a new one through a link to the verified private address. (#375, [166](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/166-AA-AACR-last-blocked-applicants-and-member-password-reset.md))
- One command, `scripts/production_restore.sh`, restores a real backup into a throwaway target on the production host, applies recorded erasures again, reviews the result, removes it and writes the receipt the release gate asks for. Until now nothing could write that receipt, so every release needed an owner exception. The gate accepts only a receipt of that kind for the live effect journal, never one from a synthetic drill. A restore no longer carries request counters into the new database, where they stopped the replay of recorded erasures, and a finished erasure no longer counts as an uncertain effect. An erasure that was interrupted after its change stays open until it is finished, also when a later attempt or a restored database refuses it. A restore that accepts a missing or empty off-host journal copy says that its hold can then not be lifted. No real restore had been made when this was merged; the [monthly procedure](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/deploy/production/production-restore.md) says what has to be true first. (#371, [165](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/165-AA-AACR-production-recovery-access-and-applicant-delivery.md))
- The two journeys to an activated account that need no staff member (the ordinary one, and one with a question the applicant answers and confirms) and the two places where a reply must stop for a person are now permanent synthetic tests. Reply automation stays advisory: the evidence for promoting it is not there yet. (#369, [164](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/164-AA-AACR-permanent-journeys-and-reply-automation-readiness.md))
- An applicant who answered from a second address can keep the verified one: an owner-run command (`correspondence_retain_address`, dry run by default) asks both mailboxes to confirm, then the held reply goes to a person. Nothing about the contact record moves. An attempt that is not completed opens a staff item and restarts only on a new owner approval; a second address that belongs to another case, a member or a company mailbox is refused, and no other case is offered, or can finish, a move to it. Once the command has been applied for anyone, repair forward instead of putting the previous image back (bead bbl.24.2). (#368)
- A person who applied through this system passes the duplicate check on this system's own records, for a time the owner has limited. (#343, [149](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/149-AA-AACR-december-19-production-release-and-bob-activation.md))
- The programs that can collect independent evidence for three of the seven sources of the duplicate check are built: identity, correspondence and agreements. They are switched off and have collected nothing yet. (#355, #356, #358, #359, #361, [152](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/152-AA-AACR-december-20-milestone-capture-producers-released-census-and-january-15-risk.md), [153](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/153-AA-AACR-december-21-milestone-1-correspondence-retry-and-agreements-history-capture.md))
- A question, a staff reply or a welcome that the mail server clearly refused is sent again, a limited number of times. (#360, [153](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/153-AA-AACR-december-21-milestone-1-correspondence-retry-and-agreements-history-capture.md))
- Bob closes his own note once a case has an owner again, opens a stopped link round again, repeats a failed assessment and repeats a routine step that a missing approval had stopped. The health report names approvals that no longer fit. (#324, #349, #353, [150](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/150-AA-AACR-december-19-second-release-containment-recoveries-and-link-welcome.md), [151](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/151-AA-AACR-december-20-release-approval-health-routine-requeue-and-the-receipt-step-root-cause.md))
- Staff set up their sign-in in a private browser session, a recovery keeps the second factor, and replies on paused cases reach a person again. (#365, #366, [156](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/156-AA-AACR-operational-recovery-and-applicant-obligations.md), [159](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/159-AA-AACR-private-staff-browser-access.md))
- Releases are guarded: the package comes from a reviewed builder, every stage is checked on the host, and the application stops when a check fails. Without a recent receipt of a restore, a release needs the owner's exception for that one release. (#328 to #333, #335, #338, #340, #344, #345, #347, #354, [149](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/149-AA-AACR-december-19-production-release-and-bob-activation.md), [151](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/151-AA-AACR-december-20-release-approval-health-routine-requeue-and-the-receipt-step-root-cause.md))
- The record of outside effects can be copied to a second machine. The installer and the drill exist; it is not switched on. (#336, #337, #339)
- First audit of the tests, with coverage and a code scan as advice only. Two tests no longer depend on the load of the machine. (#318, #325)

### Changed

- A person who already holds a company mailbox keeps that one mailbox when they finish onboarding: Catalyst attaches the case to it and creates no second mailbox, password or setup link. The holders outside active membership are reconciled once by a temporary command, with no permanent workflow. Three named imported cases can finish on an owner decision, a recorded holder who leaves gets an access decision, and a member becomes active after a link reissued on the staff screen. Released December 28, 2026. ([PR #400](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/400), [report 191](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/191-AA-AACR-existing-mailboxes-kept-and-one-time-reconciliation.md))
- Catalyst shows one current membership population. Seven independent checks protect case links. Discretionary mail requires verified ownership and permission for the exact audience. ([PR #395](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/395), [report 186](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/186-AA-AACR-one-membership-record.md))
- If the connection to the model provider is refused or breaks off while an application is assessed or a reply is read, the system tries again for up to a day before it asks a person. Until now it gave up after two tries. (#389, [180](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/180-AA-AACR-a-broken-model-connection-is-retried.md))
- Two waiting times are shorter by default. A step that waits for evidence about prior onboarding is held for a person after six hours instead of 72 (`CATALYST_SOURCE_WAIT_LIMIT_SECONDS`), and a held step nobody could release goes to the owner after one hour instead of seven days (`CATALYST_HELD_WAIT_ESCALATE_SECONDS`). (#343)
- Our own bookkeeping notes no longer hold an applicant's next step. (#379, [170](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/170-AA-AACR-fewer-of-our-own-notes-hold-a-step.md))
- The page that asks for access names all Claude certification exams. (#370, [165](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/165-AA-AACR-production-recovery-access-and-applicant-delivery.md))
- Mailbox passwords no longer travel by email. A new member gets a link that shows the password once and stops working after a day. An unopened link becomes a note for a person, and Bob can send a fresh one with a fresh password. (#315, #319 to #322, #334, #352, [147](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/147-AA-AACR-bbl-14-one-time-link-credential-delivery.md))
- The release of `cab5bee` is live and verified, and the one-time reconciliation ran: 41 holders of existing company mailboxes are recorded on one case each, with no second mailbox, new password or new application for any of them. Five are active, 25 have an NDA to sign, and 11 start on December 30. The status page shows the live revision. ([PR #402](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/402), [report 193](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/193-AA-AACR-release-live-and-holders-attached.md))
- Each of the 81 mailbox holders outside active membership has a status, a next action and a responsible party. One waiting applicant was admitted. Agreements for existing holders were held at that point, because V2 would normally create a second mailbox for them. The mailbox tool outside Catalyst also refuses a mailbox that already exists. ([PR #399](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/399), [report 190](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/190-AA-AACR-membership-and-access-remediation.md))
- The origin of all 218 company mailboxes is traced, with dates or bounds where evidence allows, and each has a recommended outcome. Of the 81 held outside active membership, 74 were created before the first agreement existed. Every active member's mailbox followed both signatures. The owner decides on each of the 81. ([PR #398](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/398), [report 189](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/189-AA-AACR-company-mailbox-investigation.md))
- The membership review excludes nine test applications, distinguishes 127 verified members from estimated contacts and accounts for all 78 mailbox reviews and 27 signed claims. Four matching files were located. No membership or mailbox changed. ([PR #396](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/396), [report 187](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/187-AA-AACR-membership-and-identity-review.md))
- One report closes the engineering session of December 23 to 25: where every applicant and every phase of the plan stands, what is merged and not live, ten open decisions, what the session cost and why, and exactly which piece comes next. The owner's practices for sessions, reviews, tests, scope and reporting are in the workflow contract. (#390, [181](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/181-AA-AACR-session-closeout-efficiency-and-milestone-2-handoff.md))
- Everything from #375 to #383 is live since December 25, 2026. The status page, the authority matrix and the release record match production again, and one report closes the recovery: who still waits, how far Bob works alone, and what the first restore of a real backup showed. (#385, [176](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/176-AA-AACR-release-live-and-recovery-closed.md))
- One report counts every application, names every open decision and compares the work with the original plan. The status page, the entry files and the rule documents match production again. (#384, [175](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/175-AA-AACR-operational-continuity-and-consolidated-release.md))
- [Reply continuation qualification](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/162-AA-AACR-reply-continuation-qualification-and-release-readiness.md) records the combined release candidate and the separate production promotion gates.
- [Autonomous onboarding acceptance](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/161-AA-AACR-autonomous-onboarding-operational-acceptance-and-applicant-backlog-recovery.md) verifies ordinary activation and records the remaining reply and operational blockers.
- Status page, decisions of the owner and reports of these weeks. (#341, #342, #346, #351, #357, #363, #364, #367, #372)

### Removed

- The settings `CATALYST_MAIL_TRANSPORT_BLOCK_LIMIT` and `CATALYST_MAIL_TRANSPORT_BACKOFF_SECONDS` are no longer read; `CATALYST_MAIL_REFUSAL_RETRY_SECONDS` now times the retries of refused sends. Drop the old names from any host that sets them. (#360)

### Fixed

- A member who signed and set their password now becomes active when the mail host's login check failed once during setup and Catalyst opened a second setup round by itself. A round with a sent mail, a link, another closing reason or an unmatched record is refused as before ([#401](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/401)).
- The health report of the seven sources that say who is already known tells somebody who is held on purpose from a fault. Members and people from the first system no longer look like a broken source, and a real fault is named even when it happens beside them. A trial with real services found three more faults that would have raised false alarms or held everybody, and all three are corrected. When this was merged, none of the sources was set up on the server. (#392, [183](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/183-AA-AACR-the-alarm-tells-known-people-from-a-fault.md))
- A reply that has only a formatted version keeps its line breaks. (#381, [172](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/172-AA-AACR-line-breaks-of-an-html-only-reply.md))
- The note about an unanswered question closes once the answer is recorded, and the key of a reset link stays out of the proxy log. (#376, [167](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/167-AA-AACR-two-corrections-before-the-next-release.md))
- Our own holds no longer let a person's request run out, and staff can confirm that two forms belong to one case. (#373, [165](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/165-AA-AACR-production-recovery-access-and-applicant-delivery.md))
- A signing reminder, and an agreement that a decision-maker sends again, can leave again. While the owner's records rule is in force, the duplicate check knew only the first signing link of an agreement. A later one was refused for six hours, then held and handed to the owner while the closing clock kept running. A later link now passes only when the system itself recorded it for that case. The reminder, a repeated link and the closing note also wait while an earlier link can still leave and count from the day it left, so nobody gets two copies at once or a closing note right behind a late link. If the first link failed before it was sent, or is held, the reminder brings it, provided the cause has cleared by the time the reminder is due. A mailbox release that waits for new mail tries again instead of going to the owner at its first look, and goes to a person after six hours if nothing changes. (#371, [165](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/165-AA-AACR-production-recovery-access-and-applicant-delivery.md))
- Four obstacles between a staff decision and an applicant's next step are gone. A signed-in person's recorded admission now stands when the live assessment version refuses to reread confirmed answers (any other failed run still needs a new review), and recording it settles the alert that refusal opened, which would otherwise have stopped the person's mailbox. One email delivered twice by the mail provider can be settled from its staff page, once a person has compared the originals and everything stored about both is equal, instead of holding the sender's case for good. An approved admission the worker could not finish opened an alert that no screen could close; a person's decision on the case now settles it, and none opens after a final decision. (#368, [163](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/163-AA-AACR-applicant-recovery-window-and-missing-operations.md))
- Reminders no longer stop while the mail collector works, an answer is found across line breaks, a missing address confirmation is shown to staff, and an activation counts after a replaced link. (#316, #350, #362, [154](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/154-AA-AACR-applicant-recovery-and-automation-integrity.md), [155](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/155-AA-AACR-production-release-and-applicant-recovery.md))
- Bob can't mark a reply as answered without an answer. What the owner promised to do himself stays on the list until it is recorded, and a member's reply never loses its owner. (#323, #326, #327)

### Security

- A welcome password that somebody quotes in a reply is no longer stored, and stored ones can be removed. (#348, [150](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/v0.3.0/000-docs/000-aars/150-AA-AACR-december-19-second-release-containment-recoveries-and-link-welcome.md))

## [v0.2.0] - 2026-12-11

Everything below is merged code on `main` (PRs #3 to #314, 2026-10-09 to 2026-12-11), not a deployment. Production
still serves an earlier revision; deploying is a separate, owner-reserved act that waits on seven-source
commissioning and the recovery gates (AAR 137). Only synthetic data is used in development and staging.

Where this stands: phases P1 to P5 are implemented and accepted for synthetic work (GATE-S1 2026-10-11, GATE-P2
2026-10-13, GATE-P3 2026-10-17, GATE-P4 2026-10-18, GATE-P5 2026-10-18, each recorded in `000-docs/011` section 4).
P6 staging (PRs #58 to #80) was signed off on 2026-10-22 (GATE-STAGING, D-50). The internal production launch is
planned in `000-docs/029`; nothing in the plan authorizes a deployment. `v0.1.0` was tagged automatically by the
templated workflow on the first push to `main` and was not a planned release; the release workflow was corrected in
PR #41 and is now manual, dry-run by default, and publishes only an already-merged, CI-green commit of `main`.

### Added

- Onboarding workflow and Bob's authority:
  - Bob's onboarding agent: the authority matrix with Bob's own account and actor type (#221); re-sending expired links, closing unverified and inactive cases, and acting on a stated withdrawal (#224); two-sided confirmation of a new applicant address (#226), also offered to sender-mismatch replies held before that change (#297); knowledge-base answers checked twice with everything else handed to a person (#227); the case coordinator, fifteen-minute reconciler, case timeline and owner digest (#228); the owner's directive run as end-to-end scenarios (#232).
  - Owner-decided knowledge-base answers on liability terms, exam timing and badge sharing (#287).
  - The authority matrix organised around the owner's four decision classes, with the production profile snapshot and evidence-based promotion criteria (#307). Bob's system-run onboarding actions are delegated actions in that one matrix (#303).
  - A delegated resolver lets Bob close moot routine staff items, bound to an allow-list of deterministic predicates (#308). Bob can run four allow-listed owner backfills from the coordinator sweep, enabled per command, lock-safe and actor-checked (#309).
  - Rows held past the history-wait limit or refused by the authority matrix are released through one receipt-gated function that Bob applies, with a named owner and one case item (#305).
  - A new owner-run command records an applicant's pause or withdrawal that arrived outside the onboarding mailbox, attributed to the command rather than a staff account; dry run by default, idempotent, nothing is sent to the applicant (#313).
  - Signing reminders, lapse notices and question reminders are held while a person owes the applicant a reply, and orphaned replies are re-owned (#312).
  - A dry-run repair command for replies, and a reply settles when its last review duty is resolved (#291).
  - The owner digest repeats every still-active health anomaly (#293); health classifies failed ledger rows as superseded, internal or outstanding (#294).
  - Staff path back from a hold through the decision service and form, and a staff verification resend with its limit (`9kg.50`); a recurring sweep opens one `verification_expired` staff item when an unverified application's only link expires (`9kg.66`); plain labels on every resolution and decision button (`9kg.67`); the `aged_waits` and `held_followons` health classes (`9kg.51`, `9kg.57`).
  - The human-only assessment path for a launch with model advice disabled: suspension record, structured reason, decision digest, policy-to-pack binding guard and the selection scorecard command (`oc4.12`).
  - The decline notice: a recorded decline queues one `send_decline`, frozen from the `decline_notice` template, sent through the one sender, with staff decisions for uncertain, failed and blocked sends (`oc4.11`). A once-only still-in-review note ten business days after a hold, off by default (D-55).
  - Staff screens for the shell-only agreement states (`9kg.47`); the staff role matrix, owner-run `grant_staff_role`, append-only grant record and read-only `--audit` with a `staff_roles` health part (`9kg.56`); company addresses in the staff application directory (#208).
- Agreements and signing:
  - Agreement custody, privacy, retention and subject-bound erasure (A11, #248); the worker deletes an erased person's mail copies for the mail handoffs (#233).
  - Custody documents sealed at rest with AES-256-GCM under per-document data keys, wrapped under one wrapping key kept outside the database, custody directory and backups, with `catalyst_custody_keys` to report, migrate, recover and rotate keys (`9kg.34`, `9kg.69`) and a custody health part that pages each fault under its own code (`9kg.70`).
  - After a restore, envelopes created after the backup are found at the provider and opened as staff items, so a signer cannot receive a second envelope unnoticed (`9kg.76`).
  - `catalyst_member_on_file` records which first-generation agreements are on file for a known member; a covered agreement type is referenced, never issued (`030` Q4).
- Provisioning and credentials:
  - Inert `one_time_link` credential mode: schema, a database trigger that governs the sealed password's lifetime (armed once, nulled on every exit path, reveal timestamp write-once) and an AES-256-GCM sealing module keyed from the one-time link token. The mode is not selectable yet and no link is sent (#311).
  - The outage wait before setting a mailbox password, with the reopen command (#219).
  - Django's own mails (contact confirmation, password setup, withdrawal link) go through the one SMTP path in production (`9kg.77`).
- Correspondence:
  - Hard bounces block every send, correspondence evidence is append-only and system pauses need a decision-maker (#44 to #46).
  - The read-only Sent-folder evidence source and the denied-mailbox rule keeping the first-generation mailbox from ever being a v2 source (`9kg.49`).
  - The inbox collector recovery runbook (#215).
- Recovery, custody and erasure:
  - The effect journal: one hash-chained record outside the backup's rollback domain, replayed per app after a restore, with torn-tail repair, a content allow-list and `prepare`/`send_begun` entries (`9kg.33`, PR #89 fix-ups).
  - The effect registry classifying every irreversible effect in seven families, enforced by a test (`9kg.62`).
  - Erasure replay after a restore (`catalyst_erasure_replay`, `9kg.25`); `catalyst_erasure_subjects` to name a person to the erasure (`9kg.72`).
  - Journal shipping off the host (`catalyst_journal_ship`, `catalyst_restore --shipped-from`, `9kg.60`), and an owner-run `journal-ship` service in production (`9kg.78.2`).
  - Independent recovery and operational assurance (A12.1, #250; A12.3, #252); application health connected to the estate alert route (#251); sealed journal operations bound to isolated source privileges, command-outcome audit without payloads and verifier retrieval bound to the scoped receiver (#274 to #276).
- History sources and duplicate-onboarding prevention:
  - First-generation continuity: existing members attach as active cases (#207), reviewed imported cases continue on the normal assessment path (#222), identity and agreement ownership are preserved (A15, #255).
  - Backlog accounting and duplicate checks (A13, #253); historical-source publication for initial verification (#280); recovery of clarification handoffs (OR03.1, #281); staff intervention bound to authenticated evidence and delivery receipts (OR03.2, #282); an authenticated admission through the existing worker (OR03.3, #283); continuation evidence so an applicant already in progress clears the guard against their own history only (#284).
  - Every onboarding guard effect is discovered, held or exempted, and held effects are tracked to resolution (OR03.6 and OR03.7, #288, #289).
  - Source-evidence waits are bounded, counted and backed off in the one ledger, with discovery deduplicated by original obligation (dy7.10.1, #298); scheduled publication resumes the original row (dy7.10.2, #299).
  - Staff mailbox approval clears through the worker under a scoped history receipt (dy7.11.8, #300); approved checklist records are exempted with duplicate checks kept, and agreement reissue is refused by name until history can attest it (#304).
  - Least-privilege unit definitions and a commissioning request for each onboarding-history role (dy7.21, #301, #302).
- Operations and CI:
  - Verification of native community onboarding from intake to credential delivery (#239).
  - Production admitted in code behind every live refusal, with rendered production definitions, a production mail route and stack-aware deploy adapters (`9kg.31.11`, `9kg.79`, `9kg.78.1`, `9kg.78.3`); the deploy operation binds the pre-deploy backup to the deploy and gates the receipt (`9kg.37`, `9kg.38`).
  - Every public endpoint rate-limited in PostgreSQL; invitation-only intake by default with owner-run `catalyst_invite` (PL-A item 1); the intake data notice as an owner-approved template.
  - A fail-closed docs lane and exact-tree reuse of PR results on `main` (#286); targeted test selection (`scripts/select_tests.py`, `9kg.45`); Python lint and dependency audit in CI (`9kg.46`).
  - Incident and tranche reports 142 to 146, and the leak-decision and no-prefix-dump rules in runbook 027 (#314).
- Foundations from the planning-to-P6 build: Django skeleton with PostgreSQL-only guards, the three-role data model, access-request intake, the worker, contact confirmation and the read-only staff dossier (#9 to #15); the correspondence loop (P2, #20 to #27); evidence and assessment (P3, #28 to #36); agreements against a fake Documenso (P4, #37 to #47); the staging stack, backup and restore, staff two-factor and deploy adapters (P6, #58 to #80); governance, specialist subagents and filed planning documents; README, LICENSE, CODE_OF_CONDUCT, CONTRIBUTING, SECURITY, SUPPORT, issue and PR templates, Dependabot and Beads task tracking.

### Changed

- **BREAKING:** `CATALYST_STACK_ENV` is required (`staging` or `production`; unset or empty is refused) and labels every alert; outside staging the outside-in probes verify TLS. Set it in each host's environment before deploying (`9kg.78.1`).
- Assessment: the injection marker set is split into hard and soft tiers across assessment, evidence and replies (#292) after first telling technical prose from injected instructions (#223); provider failures are retried for a day and the model timeout is 120 seconds (#225); a rejected answer is asked once more with the failing fields recorded (#216, #218); the model is told who accepted each answer (#235); cases with no claims move on (#234); per-answer evidence is frozen and model repairs are fenced (A10, #247); operator activation is linked to its queued work (#243).
- Correspondence: a threaded reply from the verified address is trusted and a held reply is rechecked (#214); unmatched mail is filed by rule (#234); consequential mail is bound to verified applicant intent (A09, #246); mailbox holds are bound to reviewed correspondence (#237).
- Workflow: an unverified case past intake waits on the applicant (#230); internal bookkeeping items and a refused clarification draft no longer hold an applicant (#236); Bob's delegated boundaries are enforced (A05, #242); concurrent obligations are reconciled (A07, #244); lifecycle evidence is preserved across closure and recovery (A08, #245); provider cancellation is guarded (A17, #257).
- Public pages state the terms of joining (free to apply, reviewed, mutual NDA and User Agreement, company mailbox, exam fee paid by the member, no guarantee of employment, work, certification or partner program); the received and signing return pages name the next email; the footer links Terms and Acceptable use (`bgl.24`). The Select partner badge is shown (#31).
- The decline notice's real wording (D-55) is added for `catalyst_seed_wording` as a draft; a live environment sends it only after the owner approves it. Held `send_decline` actions from earlier releases are cancelled, never released.
- The worker pins the PydanticAI boundary: a tool, toolset, MCP server or instrumentation fails the build (#295).
- The container image installs Wolfi packages from the official repository (#290).
- The release workflow publishes only an already-merged, CI-green commit of `main`, never commits or pushes to it, runs only by hand and refuses to tag unless every required check succeeded (#18, #41). Dependabot no longer proposes Django major-version bumps (#29).
- Dependencies: eight Python packages (#213) and the GitHub Actions group (#212).
- Records: the README describes the system as built (#220); governance and audit records A01 to A21 and G01 to G12, shared integration records and the recovery commissioning reports (#238, #240, #241, #256, #258 to #273, #277 to #279).
- `pyproject.toml` declares version 0.1.0 matching `version.txt`, and the CI docs job installs its dependency hash-locked (`9kg.48`).
- Staff and public screens: forms keep what was typed after a refusal, the dossier labels actions held on policy, the agreements screen shows the countersignature wait and each agreement's age, and the public pages wrap at phone width (`9kg.41`).

### Removed

- `registry.REPLAY_BUILT` and the `replay:not_built` refusal, now that erasure replay exists; a decided registry is enough for a live backup (`9kg.25`).

### Fixed

- Mailbox collection recovers after a temporary connection outage (#209).
- The queue backlog signal leaves out actions for paused subjects (#205).
- The required image scan passes again: zlib1g (#206) and openssl-4.0 (#231); the Wolfi package install no longer breaks on mirror redirects (#290).
- The owner can record approvals for the knowledge-base purposes (#229).
- A release preserves erasure containment and reconciles retention reviews (#249).
- Legacy handover no longer depends on the CRM projection queued by import or staff audit events; review, envelope adoption, release and mailbox reconciliation preserve CRM work and its retries.
- Dead reserved assessment runs no longer hold a global concurrency slot, a handler defect with attempts left returns the run to queued, and a run that ends leaves no invocation `started` (`oc4.10`).
- Bob's held-row release no longer blocks on cases another process has locked (#310).
- Flaky tests made deterministic: the address-change collision outcome (#306) and the health clock in the aged-wait test (#296).

### Security

- Least privilege and containment: the `django_history` observer runs as a column-scoped read-only database role (OR03.6, #288); the one-time-link sealed password is cleared by the database on every exit path and is refused by erasure and key rotation while outstanding (#311); inbound message provenance and outbound identity columns are frozen for every role (correspondence migration 0017); the administrator database login reaches only role provisioning.
- Data at rest and erasure: custody documents encrypted at rest with destroyable per-document keys, key rotation, erasure replay after a restore and subject-bound erasure (see Added).
- Model and input safety: live-call protections before any live model call, with a standing terms-bound approval, lease fences, timeouts and field-list binding (`oc4.9`); tiered injection markers (#292); the PydanticAI boundary pinned (#295).
- Network: the fetcher's egress proxy refuses the estate's own production hosts by name and by every resolved address (`9kg.39`); production's mail route is limited to the worker and the post-restore service (`9kg.79`); public endpoints are rate-limited per client and per address or token.
- Supply chain and CI: a personal-data scan over committed evidence and receipts (`9kg.40`); `pip-audit` and ruff in CI (`9kg.46`); image scan fixes (#206, #231).

## [v0.1.0] - 2026-10-09

- feat: initial project setup with governance, filed planning docs and beads (planning phase, no code) (d0f6719)
- bd init: initialize beads issue tracking (e585d2e)
- bd init: initialize beads issue tracking (8dc5045)

[Unreleased]: https://github.com/intent-solutions-io/catalyst-onboarding-v2/compare/v0.3.0...HEAD
[v0.3.0]: https://github.com/intent-solutions-io/catalyst-onboarding-v2/compare/v0.2.0...v0.3.0
[v0.2.0]: https://github.com/intent-solutions-io/catalyst-onboarding-v2/compare/v0.1.0...v0.2.0
[v0.1.0]: https://github.com/intent-solutions-io/catalyst-onboarding-v2/releases/tag/v0.1.0
