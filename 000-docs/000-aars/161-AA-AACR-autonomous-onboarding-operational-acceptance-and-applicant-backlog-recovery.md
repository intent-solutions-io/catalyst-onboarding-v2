# Autonomous onboarding operational acceptance and applicant backlog recovery

December 22–23, 2026 UTC • catalyst-v2-bbl.24 • [report 160](160-AA-AACR-staff-assistance-and-mail-verification.md)

## 1. Executive business results

**Attention required.** The original 24 still need company action. The December 22 23:19 and
December 23 00:03 UTC censuses both contained 207 applications, 66 open and 113 active.
Ordinary response windows fell from 22 to 15. Seven applications lapsed, five at signing and two
at questions. One direct signing complaint is excluded from normal waits at both observations.
The 15 comprise nine answer waits and six signing waits. Lapse preserves the application history.

There were zero new qualifications recorded, applications advanced or completed, NDAs or User
Agreements issued or countersigned, mailboxes provisioned, members activated, certification
access confirmations or administrative closures in the comparison. Worker evidence showed
seven lapse notices and one reminder accepted by the mail server. No credit for delivery,
reading or progression. The 00:15 UTC collection watermark was current. Both closure selectors
returned zero. Current quiet periods remain 30 and seven calendar days, with lapse after ten
business days. Existing shorter prospective policy was not rolled out.

Three qualification decisions already have business approval. No new admission decision requested.
Two open agreement cases need authorized interpretation beyond routine instructions. A separate
signing complaint needs a determination on the individual fields. Do not treat the rest as owner
decisions. Engineering integration and any release require separate acceptance.

## 2. Original 24 and new arrivals

The restricted worksheet keys each unique case once by verified contact and application.
It joins the Django projection to messages, questions, interpreted suggestions, direct mail,
provider reads, holds and the prior service register. No new primary obligation identified.
The oldest unresolved evidence dates to November 17, about 36 days. This is an evidence age,
not a claim that the company controlled every intervening hour.

| Primary cause | People | Operator and next action |
|---|---:|---|
| Trusted answers | 10 | Authorized reviewer checks 11 readings against 21 questions, records 23 link outcomes and continues eligible assessments |
| Missing address proof | 2 | Identity operations bind historic replies to verified contacts before settlement |
| Previously approved admissions | 3 | Authenticated decision maker records the approved choices against current evidence, including one repeated submission and one technical security referral |
| Unsupported clarification | 1 | Reviewer removes unsupported commitment and approves the corrected question if still needed |
| Programme correspondence | 2 | Reconcile earlier answers through paused review and keep the pause until separately justified |
| Agreement correspondence | 3 | Attach an earlier answer in one case and obtain qualified answers about permitted use or disclosure in two |
| Individual signing problem | 1 | Agreement operator checks field editability and approved individual instructions before further guidance |
| Company countersignature | 1 | Resolve two messages with evidence before the automatic successor retries |
| Mailbox release | 1 | Reconcile unmatched mail and rerun history clearance before automated release |

All 24 remain company obligations, including the protected reviews above. Zero resolved, moved
to a legitimate applicant wait, transferred exclusively to a provider or closed. Four paused
applicants overlap this table. A fifth record is an existing member outside it. All six messages
met the historical review predicates in the 00:16 readback. A fresh locked check after release is
still required. Reopening does not lift a pause, authorize a resend or resolve a message.

The countersignature case has a signed applicant slot and unsigned company slot. The two
inquiries concern individual signing and subsequent delivery. Earlier mail addressed status and
next steps. Verify coverage of the individual-capacity question before dismissing it. The
provider matched the original envelope and no new claim existed. The history check still
holds the successor. The mailbox case has both instruments verified and stored. Its unmatched
correspondence includes disclosure and signature confirmation questions. Resolve each separately
before rechecking the release guard. The editing complaint still had an unexpired unsigned
envelope after the service correction. No reset, duplicate issuance or changed terms.

## 3. Approved admission with an alternate sender

The original verified destination remains on file. Substantive answers exist. The open
change lacks usable confirmation proof. Re-offering it is refused and completing the ordinary
change would replace the destination. Preserve the submission and approved business decision.
Require supported case-bound proof that links the alternate replies while retaining the original
destination. Then settle the questions, capture the authenticated decision and check issuance.
No reapplication, repeat answer or new business decision. No NDA created or sent.

## 4. Autonomous journey proof

The table uses [004](../004-UC-USER-user-journey.md) J-01 onward, the controlling 011
decisions and [039](../039-AT-DECR-autonomous-operating-model-and-authority-matrix.md).
The observation time is December 23 00:04 UTC. Timestamps are elapsed seconds from
submission, medians for the 36 native completed records with full evidence and no staff
item through the review. They are independent medians. Individual UTC timestamps remain
restricted. Source keys identify the timeline queries. No human staff action was observed
through activation in this sample. Applicant action is expected.

| Expected step | Observed actor and evidence | Median T+ seconds | Result |
|---|---|---:|---|
| 1. Submit | Applicant via intake, submission_received | 0 | PASS |
| 2. Verify | System verification_sent then applicant contact_verified | 5, 90 | PASS |
| 3–4. Evaluate work, contribution and goal | Model-assisted system assessment_completed | 158 | PASS for completion |
| 5–7. Clarify only if needed | Separate reply path below, no compulsory question | Variable | BLOCKED for new advisory replies |
| 8. Admit | Deterministic routine_advanced and linked decision | 160 | PASS |
| 9. Issue NDA | Provider and worker, first agreement_link_sent | 180 | PASS |
| 10. Applicant signs | Required recipient on matched provider observation | Before countersign | PASS, exact click time unverified |
| 11. Company signs | Worker and provider, signed claim and agreement_countersigned | 1750 | PASS |
| 12. Verify and store | agreement_signing_verified and agreement_custody_verified, stored document | 1811, 1818 | PASS |
| 13. Issue User Agreement | Provider and worker, second agreement_link_sent | 1831 | PASS |
| 14. Applicant signs | Required recipient on matched observation | Before countersign | PASS, exact click time unverified |
| 15. Company signs | Second signed claim and agreement_countersigned | 3174 | PASS |
| 16. Final custody | Second verified signing and custody, stored document | 3229, 3237 | PASS |
| 17. Provision | System auto-release approval then provisioning_verified | 3261, 3306 | PASS |
| 18. Credential handoff | Worker provisioning_welcome_password_sent | 3314 | PASS for send only |
| 19. Redeem link | Applicant reveal, three current-mode journeys only | 2433 | PASS in link subset |
| 20–21. Verify and activate | Worker activation and active request and application | 3316 | PASS for Catalyst |
| 22. Certification | No external learning system entitlement or exam login established | Unknown | UNVERIFIED |
| 23. Reconcile | No staff item across these 36. External systems not fully audited | At readback | PASS within scope |

The link subset has its own denominator. An earlier credential mode could activate before
a person read the message. Never count those older records as link redemptions. One recent
link journey took about 31 minutes including both applicant signatures and credential
redemption. The restricted timestamp trace records actor and elapsed time for every event.
An active Catalyst record is no guarantee of training access or certification.

### Synthetic scenarios A and B

A separate isolated export at cf4fe45 used PostgreSQL and the actual Django handlers. No production
providers, real identity, staff login, direct qualification write, grant during the case or manual
stage transition. Test fixtures configured synthetic roles, templates and provider substitutes
before intake. The simulator exercises the production selection predicate on the HTTP entry and
admission handoff with a settings snapshot, uses a scripted model and isolated mail, signing,
IMAP and mailbox transports. It invokes the worker until idle and accelerates poll due times
through the existing test helpers. This tests the deterministic policy and worker, not the live
model, full scheduler timing or Bob operating a browser. In particular it supplies the synthetic
model's structured advice, never the qualification decision. The ordinary flow uses system policy,
not a Bob account login. The test does not exercise production relay acceptance.

| December 23 UTC | Elapsed seconds | Actor and recorded event | Result |
|---|---:|---|---|
| 00:27:11.368 | 0 | Applicant submission A | PASS |
| 00:27:12.112 | 0.745 | Applicant verification | PASS |
| 00:27:12.735 | 1.367 | Simulated assessment completed by worker | PASS |
| 00:27:13.073 | 1.706 | Routine policy advances on specific submitted evidence | PASS |
| 00:27:13.915 | 2.548 | Worker issues NDA through fake provider | PASS |
| 00:27:14.755 | 3.387 | Simulated applicant signed, automated countersignature recorded | PASS |
| 00:27:15.265 | 3.898 | Worker verifies NDA custody | PASS |
| 00:27:15.854 | 4.486 | Worker issues User Agreement | PASS |
| 00:27:16.585 | 5.218 | Second applicant signature followed by automatic countersignature | PASS |
| 00:27:17.090 | 5.722 | Final custody verified | PASS |
| 00:27:18.370 | 7.003 | Synthetic mailbox verified | PASS |
| 00:27:19.417 | 8.049 | Worker sends welcome into isolated mail | PASS |
| 00:27:19.922 | 8.555 | Applicant redeems | PASS |
| 00:27:20.548 | 9.180 | Worker activates, no open staff item | PASS |
| 00:27:22.960 | 0 | Applicant submission B | PASS |
| 00:27:23.483 | 0.523 | Applicant verification | PASS |
| 00:27:23.967 | 1.007 | Assessment identifies missing personal contribution | PASS |
| 00:27:24.477 | 1.517 | System asks which parser work the applicant did | PASS |
| 00:27:26.140 | 3.180 | Collector and worker interpret a trusted response | PASS |
| 00:27:26.200 | 3.240 | Advisory reading, unresolved link, reminder held, no admission | BLOCKED |

The second scenario reproduces the boundary. Passing the assertion means it stopped safely.
The first trial without a separate contribution field reached claims_missing in a fixture
without the live proceed_without_claims delegation. That is a harness difference. Earlier
fixture failures included a duplicate fixture principal, an unsupported database reuse option,
mail configuration, a settings snapshot error and an unapproved test verification template.
These are excluded from production counts. A fresh run with additional explicit checks passed
both cases in 73.32 seconds, with five Pydantic usage deprecation warnings. The public intake
form in this exercise does not demonstrate a real device login or certification access.

## 5. Production autonomy metrics

Read-only worker snapshots joined Application, ImportedCase, QualificationDecision, AssessmentRun,
ApplicationEvent, agreement instances, countersign claims, matched provider observations with all
required signatures, stored document rows, provisioning requests and completed credential series.
Count one active application once, cut events at first recorded activation and exclude imports.
This measures application histories. It cannot exclude unrecorded off-platform help, identify
the actual keyboard operator from a username alone, or prove mailbox receipt independently.

Of 207 records, 65 were imports including 40 active. Of 142 native records, 73 were active.
Among these 73, 72 had routine admissions and one an owner-directed admission. One lacked the
standard two-instrument chain. For 42, the linked evidence showed routine qualification,
two signed claims, matching final provider evidence, two custody records, automatic provisioning,
completed credentials and activation without any recorded staff actor, user reference or
owner command before activation. These 42 include 84 automated countersignatures. Five staff
items opened during those journeys were also resolved by automation before activation.

| Exclusive evidence category | Native active journeys |
|---|---:|
| Automated through activation in Catalyst records | 42 |
| Staff account involvement, individual human identity not independently established | 4 |
| Engineering-assisted, historical actor and verb within the bounded A06 window | 3 |
| Operator attribution uncertain, including legacy staff-shaped calls and commands | 23 |
| Insufficient standard agreement evidence | 1 |

The engineering attribution is a historical inference using [096](096-AA-AACR-remediation-a06-operator-authority-effects-and-engineering-efficiency.md)
and the December 2 17:09–17:14 UTC operator window. It is not an inference from the current
agent role alone. Some commands attributed to the system have owner-command references.
Staff-item resolution was the most frequent staff event (61 before activation). The most
common native assessment failure was missing model-use approval (36 attempts), followed by
invalid output after repair (24) and timeout (5). These are historical attempts, not people.

**42/73 = 57.5%** of active native journeys meet the recorded automation test. This is not a
conversion rate for all qualified prospects. Eligibility across incomplete cases is unknown.
All three qualifying one-time-link paths had a recorded reveal. Two automated histories also
showed policy-confirmed answers. Past policy execution does not change current activation.
Median submission to activation was 13.84 hours overall and 1.32 hours in the 42.
Median verification send to confirmation was 1.28 minutes, confirmation to admission
0.96 minutes and completed agreements to mailbox verification 1.24 minutes. Provider waits,
polling and applicant delays overlap. Precise applicant versus company time is unmeasured.

## 6. Engineering, verification and release

[PR 366](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/366#issuecomment-7971482154)
integrated the reviewed staff change as `b98dc38061ea30cfb479928f74034bef48ec6e34`.
[Main CI](https://github.com/intent-solutions-io/catalyst-onboarding-v2/actions/runs/51195665325),
[security](https://github.com/intent-solutions-io/catalyst-onboarding-v2/actions/runs/51195665507)
and [image](https://github.com/intent-solutions-io/catalyst-onboarding-v2/actions/runs/51195665280)
passed. The main workflow attestation matched source and archive. Verified linux/amd64,
34 layers, image label and these distinct SHA-256 digests.

| Object | SHA-256 |
|---|---|
| Runtime index | `9748893071a564ca958306732b1c0696d7a6f83b09c1758274c24f595d8329cb` |
| Manifest | `a505de4f841d9b90b510bc91a67d96b205dd187b4c96f18d7ef990636c1fb82d` |
| Configuration | `b34082ab58ae24b9cd40c0e667bbe5df25abc482140fc2cc76d8c31d8a47d840` |
| Archive | `26cb80cdd320b1477c3dc0ff5c9c2cb3966de99c7dce04054e987bf9785e7629` |

Verified 16 builder outputs for that main revision. It excludes the correspondence change.
The production baseline remains `a46a45b`. No migrations in the proposed delta. Browser access
requires distinct human enrollment and is irrelevant to agent authentication. No deployment,
interruption, credentials or granted privileges in this exercise. Require exact integration,
new main attestation and sealed evidence for the combined release. Reconcile the aged agreements,
pending replies, ownership and proof exceptions, erasure handoff and unshipped journal.
Require an independent restore receipt or a fresh authorized single-use exception, current
recovery material, fresh fenced and verified backup, checked baseline and health, window and
owner GO. Preserve the prior image for guarded rollback. Reconcile effects before any replay.

[PR 365](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/365) at
`cf4fe45d820512c2363d0cd15396d9971d0c5c5c`, tree `f9a6d3d6ca76ba556312b27e2d6532aee419d0cd`,
passed independent static review and [CI](https://github.com/intent-solutions-io/catalyst-onboarding-v2/actions/runs/51201080311).
The reviewer identified stale publication labels and status. The evidence scanner subsequently
flagged a literal role mailbox. Corrected the documentation without modifying the scanner.
All six source commits passed evidence checks. Acceptance covers only the exact reviewed tree.
Reopening an evidenced review preserves the pause. It does not execute staff decisions.

### Interruption and safety controls

The following synthetic cases passed in the four hosted PostgreSQL shards at the revision
above. These are component exercises with isolated providers. They do not demonstrate a live
recovery. An exception becoming visible does not demonstrate that its owner consumed it.

| Exercise | Reproduction in tests | Observed result |
|---|---|---|
| Model outage | test_agent_scenarios, t1x10 scenario 3a | Retry succeeds |
| Malformed output | test_assessment, p3_02_25 | One repair then review, no third request |
| Definitive refusal | test_bounded_retry, dy7915 question | Retry retains one message identity |
| Uncertain delivery | test_link_welcome, bbl143 | No blind replay or active link |
| Expired unopened link | test_agent_scenarios, t1x10 scenario 6a | Eligible reissue through agent |
| Missing or late callback | test_agreement_completion, p4_13_02 and test_countersign_release, bgl9 | Provider reads determine completion, late hints harmless |
| Collector restart | test_inbound, p2_19 and p2_20 | No message duplication |
| Withdrawn, declined, closed | test_agreement_completion p4_32, test_decline_notice oc4_11 | Withdrawal final, ordinary dispatch blocked |
| Member or repeat | test_link_reissue 9kg118, test_agent_scenarios 5 | Refuse reissue to active member and historical automatic admission |
| Alternate sender | test_address_change, original_thread_answer | No transfer or release of an unproved change |
| Duplicate issue | test_agreements p4_03 | Single envelope |
| Missing custody | test_agreements_capture dy796 case11 | Hold first credentials |
| Legal change and agent impersonation | test_agent_correspondence t1x7 and bbl21 | Escalate legal question, refuse staff use of agent attribution |

## 7. Failure and remediation register

These are findings under catalyst-v2-bbl.24. Counts overlap. The letter codes use the
owner's December 22 dependency classification. [039](../039-AT-DECR-autonomous-operating-model-and-authority-matrix.md)
defines current delegated permissions. Tier 3 identity and contract boundaries survive
the requested operational delegation. Implementation gaps are not new owner policies.

| Severity and class | Affected and controlling cause | Minimum remedy and acceptance |
|---|---|---|
| P0 C/D | 10 cases, correspondence/processing.py _apply_by_policy returns below 2 despite delegated grants | Engineer qualifies 037 on staging with authenticated evidence, then requests profile GO. Demonstrate eligible answers continue and unsafe answers stop. Historical readings need separate approved disposition |
| P0 B/F/G | Two unbound changes, correspondence/address_change.py and proofs.py | Identity operator validates old and new possession with non-replayable evidence. Add narrow repair only if needed. Test receipt-only original and alternate without changing the original destination |
| P0 A/B/G | Three decisions, assessments/decisions.py and workflow/owner_execution.py | Authenticate current decision against evidence, verify security and duplicate checks. Owner approval already given. Test stale proposal refusal and exactly one NDA |
| P1 E/I | Six historical replies, five records, correspondence/staff_intervention.py | Release reviewed correction, recheck locked predicates and prove one review restoration under race. Human disposition remains separate |
| P0 B/E | One signature and one mailbox, correspondence/item_resolver.py excludes unmatched known correspondence. workflow/onboarding_continuation.py holds subsequent effects | Qualified reviewer links each message to evidence, addresses any remaining question and verifies existing successor advances once. No new grant inferred |
| P1 A/B/H | Individual editing failure and two remaining agreement interpretations | Check actual registered fields and provider editing access. Obtain approved individual guidance or counsel decision before changing wording. Verify existing signatures and prevent duplicate envelopes |
| P1 D/E | One proposed question with unsupported commitment | Review existing text and factual support. Check recipient, correction, dispatch and resulting obligation |
| P1 C/F | Background assistant responses, no verified unattended channel | Confirm separate scoped tool identity and exercise a synthetic expiring assignment, duplicate and revoked identity. No applicant material or new connector commissioned |
| P1 H | Certification access outside observed activation | Obtain authoritative enrolment receipt from the learning system. Do not infer certification from membership |

The model produced 17 satisfied, four partial and two not-addressed proposals across 23 links.
Six applications have only satisfied suggestions. Four include partial evidence. A follow-up
does not erase its earlier answer. Three terminology referrals describe interfaces, service
boundaries or work context, not contract amendments. This finding is advisory. Neither it nor
a level change automatically settles old links. Verify all current proposals, supporting evidence,
flags, application stage, question count and the cap of three before action.
[037 section 6](../037-AT-DECR-owner-decisions-reply-trust-and-automatic-continuation-2026-12-01.md) requires staged no-header reply proof and owner GO before
production activation. No qualification, production threshold or protected grant changed.

## 8. Direct answers

1. **Yes for the ordinary path through activation.** No blanket proof for every path.
2. Yes, native production records show completed journeys with no recorded staff intervention.
3. Forty-two meet the defined event and receipt test. Three include verified link redemption.
4. 57.5% of the 73 completed native records. A prospect-wide rate is unknown.
5. None required on the ordinary successful path. The first observed clarification stop is outcome confirmation.
6. Level one records advice. The protected reviewer must record outcomes outside the automatic policy.
7. Bob can interpret substantive replies. He cannot finish these readings unattended at level one.
8. Yes. workflow/admission.py checks bound admission policy, provider and approved template.
9. Yes. Automatic countersigning and subsequent issuance require matched provider evidence, clearance and custody.
10. Yes. Automatic release, provisioning verification, link redemption and activation are evidenced.
11. Some failures recover. Bounded retries stop on exhaustion, ambiguous external delivery and unsupported outcomes.
12. None of the original 24 advanced in this window.
13. All 24 remain for the reasons and actions in section 2. The member is separate.
14. No NDA for the approved alternate-sender case.
15. Current reply activation, legacy evidence gaps, protected decisions and unmatched mail stop exceptions.
16. Qualify existing policy first. Prepare evidence-bound historical settlement and address proof repair where absent.
17. No universal human step was observed. Every clarification requiring new substantive settlement faces the current gate.
18. Prove safe settlement under the bound policy, separately commission approved changes, resolve historic evidence and verify downstream receipts. Agent assistance is optional for ordinary admission.

## Engineering efficiency and accountability

The production worker reported assessment_v5, MiniMax M3, routine advance 2, agent correspondence 2,
reply interpretation 1, automatic countersign and mailbox release, and one-time links.
The one agent identity had 21 effective delegated actions. Six system paths were permitted
separately. Shared human credentials would destroy attribution. The assistant's approval-mediated
email is insufficient for authenticated execution. A user may approve a draft after notification.
Do not copy case mail to a headless model.

Reused the four hosted shards rather than rerunning a full suite. The initial combined selection
passed 19 focused tests. Validation included a private isolated PostgreSQL journey exercise,
read-only production and provider comparisons and a protected worksheet. No new production
test account. The telemetry covers Catalyst, not undisclosed external assistance. Preserve
the incident, recovery commitments and the parked Milestone 2 checkpoint.

## Reproduction appendix

Use a disposable source export of the reviewed correspondence candidate, never the serving
environment. Save the Python block below as tests/test_auto_probe.py in that export.
Run `PYTEST_ARGS="-s -vv tests/test_auto_probe.py" scripts/test.sh`. The tests use the
repository fixtures and isolated hosts. A successful second assertion verifies a stop.
The normal P5 staff journey cannot provide this evidence.

```python
import pytest
from django.core import mail
from tests.test_reveal import (
    a,
    c,
    d,
    ev,
    g,
    h,
    k,
    p2,
    tls,
    mx,
    otp,
    link,
    link_template,
    LINK_URL,
    reveal_post,
    run_worker,
)
from tests.test_countersign_release import cs, applicant_signs, reads_now
from tests.test_assessment import scripted
from tests.test_evidence import apply
from tests.test_production_admission import activate
from tests.test_intake_notice import real_version
from tests.test_invitation import ensure_notice_templates
from tests.test_routine_advance import ask, DRAFT, PASS
from tests.test_inbound import collecting_mailbox, reply, collect
from tests.test_clarification import ANSWER, interpretation, answer
from assessments import agent, pack
from workflow.models import PendingAction
from correspondence.models import StaffItem, ApprovedMessage
from applications.models import ApplicationEvent
from django.utils.timezone import now


def trace(app, s):
    app.refresh_from_db()
    print(
        "PROBE",
        s,
        now(),
        app.stage,
        list(
            StaffItem.objects.filter(application=app, status="open").values_list(
                "reason_code", flat=True
            )
        ),
        list(
            PendingAction.objects.exclude(status="done").values_list(
                "kind", "status", "last_error"
            )[:5]
        ),
    )
    print(
        "PROBE events",
        list(
            app.events.order_by("id").values_list("kind", "actor_type", "occurred_at")
        ),
    )
    assert not app.events.filter(actor_type="staff").exists()


@pytest.fixture
def pv(link):
    return link


@pytest.mark.parametrize("clarify", [False, True])
def test_probe(link, tls, cs, privileged_reset, monkeypatch, settings, clarify):
    link_template(link)
    settings.CATALYST_RELEASE_MODE = "automatic"
    settings.CATALYST_REPLY_INTERPRETATION_ACTIVATION = 1
    settings.CATALYST_AGENT_CORRESPONDENCE_ACTIVATION = 2
    settings.CATALYST_ROUTINE_DAILY_SENDS = 5
    settings.CATALYST_INTAKE_MODE = "open"
    ensure_notice_templates()
    from tests.test_verification_wording import approve_real

    approve_real(privileged_reset)
    real_version(
        privileged_reset,
        "data_notice",
        2,
        "MiniMax helps review your submitted information.",
    )
    activate(settings)
    settings.CATALYST_ASSESSMENT_PROMPT_PACK = "assessment_v5"
    settings.CATALYST_SELECTION_POLICY_PACKS = {"SP-PRACTICE-1": "assessment_v5"}
    from types import SimpleNamespace
    from workflow import admission
    from config import parity

    policy = SimpleNamespace(
        **{
            k: getattr(settings, k)
            for k in "CATALYST_ENV CATALYST_PARITY_ACTIVE CATALYST_ASSESSMENT_LIVE_ACTIVATION CATALYST_ROUTINE_ADVANCE_ACTIVATION CATALYST_ASSESSMENT_MODEL CATALYST_SELECTION_POLICY CATALYST_SELECTION_POLICY_PACKS CATALYST_ASSESSMENT_PROMPT_PACK CATALYST_AGREEMENT_PROVIDER_URL".split()
        }
    )
    assert parity.automated_admission_enabled(policy)
    monkeypatch.setattr(admission, "settings", policy)
    settings.CATALYST_ENV = "test"
    settings.CATALYST_ASSESSMENT_MODEL = "test"
    settings.CATALYST_ASSESSMENT_LIVE_ACTIVATION = 0
    text = "I implemented the parser and want to practice testing streaming parsers."
    out = dict(
        schema_version="3",
        criteria=[
            dict(
                criterion_id=x["id"],
                rating="partly_supported",
                summary="A specific applicant statement.",
                citations=[
                    dict(
                        evidence_alias="C1",
                        quote="want to practice testing streaming parsers"
                        if x["id"] == "purpose_fit"
                        else "I implemented the parser",
                    )
                ],
            )
            for x in pack.load().criteria
        ],
        recommendation="admit",
        recommendation_basis="All required statements are specific.",
        basis_criteria=[x["id"] for x in pack.load().criteria],
        confidence="high",
        proposed_questions=[],
        injection_suspected=False,
        injection_citations=[],
        limitations=[],
    )
    if clarify:
        out["criteria"][0]["citations"][0]["quote"] = "The team built the parser"
        out.update(
            recommendation="hold", proposed_questions=ask()["proposed_questions"]
        )
        out["criteria"][1].update(rating="insufficient_evidence", citations=[])
    seen = scripted(monkeypatch, out, DRAFT, PASS, interpretation(answer()))

    with collecting_mailbox(link, tls, settings):
        from tests.test_evidence import BASE, FORM, Client, urlencode, re, Application
        from django.test import override_settings

        data = dict(
            BASE,
            reason=text
            if not clarify
            else "The team built the parser. I want to practice testing streaming parsers.",
        )
        data["contribution"] = data["reason"]

        def public_post(path, data):
            with override_settings(
                CATALYST_ENV="production",
                CATALYST_ASSESSMENT_MODEL=policy.CATALYST_ASSESSMENT_MODEL,
                CATALYST_ASSESSMENT_LIVE_ACTIVATION=1,
            ):
                return Client().post(
                    path,
                    urlencode(data),
                    content_type="application/x-www-form-urlencoded",
                )

        r = public_post(FORM, data)
        print("PROBE intake", r.status_code)
        assert r.status_code == 302
        run_worker()
        path = re.search(
            r"http://catalyst.example.test(/confirm/\S+/)", mail.outbox[-1].body
        ).group(1)
        version = re.search(
            r'name="version" value="([^"]+)"', Client().get(path).content.decode()
        ).group(1)
        assert public_post(path, {"version": version}).status_code == 200
        app = Application.objects.order_by("-id").first()
        run_worker()
        trace(app, "assessed")
        if clarify:
            q = ApprovedMessage.objects.get(kind="question")
            link.imap.deliver(reply(q, body=ANSWER + "."))
            collect()
            trace(app, "advisory")
            from correspondence.models import QuestionReplyLink, ReplyInterpretation

            assert app.stage == "awaiting_answers"
            assert ReplyInterpretation.objects.filter(
                application=app, status="completed"
            ).exists()
            assert QuestionReplyLink.objects.filter(
                question__application=app,
                state="pending",
                inbound_message__trust_decision="trusted",
            ).exists()
            assert not app.events.filter(kind="qualification_admit").exists()
            assert StaffItem.objects.filter(
                application=app, status="open", reason_code="reply_needs_review"
            ).exists()
            return
        for key in ("nda", "user_agreement"):
            applicant_signs(link, app, key)
            reads_now()
            reads_now()
            trace(app, key)
        token = LINK_URL.search(mail.outbox[-1].body).group(1)
        assert reveal_post(token).status_code == 200
        run_worker()
        trace(app, "after-redemption")
        assert app.stage == "active"
        from agreements.models import (
            StoredDocument,
            CountersignClaim,
            ProviderObservation,
        )
        from provisioning.models import ProvisioningRequest, CredentialSetup

        assert (
            StoredDocument.objects.filter(application=app)
            .values("instance")
            .distinct()
            .count()
            == 2
        )
        assert (
            CountersignClaim.objects.filter(
                instance__application=app, state="signed"
            ).count()
            == 2
        )
        assert (
            ProviderObservation.objects.filter(
                application=app,
                identity_match=True,
                recipients_match=True,
                all_required_signed=True,
            )
            .values("instance")
            .distinct()
            .count()
            == 2
        )
        assert (
            ProvisioningRequest.objects.filter(
                application=app, status="active", approved_by="auto-release"
            ).count()
            == 1
        )
        assert (
            CredentialSetup.objects.filter(
                request__application=app, revealed_at__isnull=False, state="completed"
            ).count()
            == 1
        )
        assert not StaffItem.objects.filter(application=app, status="open").exists()
        assert not app.events.filter(actor_ref__startswith="owner_command").exists()
```
