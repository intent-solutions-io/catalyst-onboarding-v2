"""dy7.12.4 and dy7.12.9: owner-decided knowledge entries (correspondence.knowledge). No database; public files.

- the entries added for owner decisions load and pass the base's own validation, with the versions decided;
- they are selected deterministically for questions on their topics;
- a proposal (exam prices, discounts, eligibility) is never served: `select` sends any question that touches it to a
  person, even alongside an established topic, and neither the exact-question binding nor the approved-text assembly
  accepts it;
- the key wording of each established entry is pinned, so a rewrite that drops a qualification fails here;
- at the worker boundary, `freeze_answer` never freezes a proposal entry, even if selection were bypassed;
- no entry carries an email address, a link outside the approved list, credential-like text or a private path. The
  loader does not restrict links itself; this list does, and the answer screen allows only links an offered entry
  carries.
"""

import re
from types import SimpleNamespace

import pytest

from assessments import agent_reply, respond
from correspondence import knowledge
from correspondence.models import ApprovedMessage

NEW_ENTRIES = {
    "user-agreement-liability-and-indemnity": knowledge.ESTABLISHED,
    "exam-deadline": knowledge.ESTABLISHED,
    "sharing-certification-badge": knowledge.ESTABLISHED,
    "agreement-upload-to-ai-tools": knowledge.ESTABLISHED,
    "ai-tools-for-training-materials": knowledge.ESTABLISHED,
    "naming-intent-solutions": knowledge.ESTABLISHED,
}
REVISED = {
    "agreement-upload-to-ai-tools": 2,  # a proposal until the owner decided (2026-12-23)
    "exam-deadline": 2,
    "company-mailbox": 2,
}  # reworded answers carry a new version
APPROVED_LINKS = {
    "https://learn.intentsolutions.io/start",
    "https://learn.intentsolutions.io/agreements/",  # the public summaries, never the agreements themselves
}
_LINK = re.compile(r"https?://\S+|www\.\S+", re.I)
_ADDRESS = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
UPLOAD = "May I upload the agreement to ChatGPT to help me read it?"
PASTE = "Can I paste the agreement into ChatGPT, and is there an exam deadline?"
DISCOUNT = "Is there a discount on the exam?"
KEY_PHRASES = {
    "user-agreement-liability-and-indemnity": (
        "Sections 11 and 12",
        "stay as written",
        "do not negotiate",
        "may decline to sign",
        "nothing is held against you",
    ),
    "exam-deadline": ("no deadline on our side", "provider"),
    "sharing-certification-badge": (
        "Credly certificate on LinkedIn",
        "welcome to mention Intent Solutions",
        "accurately",
    ),
    "agreement-upload-to-ai-tools": (
        "confidential",
        "in whole or in part",
        "any other third-party tool",
        "without our written permission",
        "plain-language summaries are public",
    ),
    "ai-tools-for-training-materials": (
        "No AI tool is approved for confidential preparation materials",
        "Academy materials",
        "Claude and other AI tools",
        "unless we approve one in writing",
    ),
    "naming-intent-solutions": (
        "on your CV and mention Intent Solutions there",
        "without implying employment",
        "on LinkedIn and on your channel",
        "don't use our logo",
        "employ or endorse you",
        "without our written approval",
    ),
}


def test_dy7_12_4_the_new_entries_load_and_validate():
    loaded = {e.id: e for e in knowledge.entries()}
    for entry_id, status in NEW_ENTRIES.items():
        entry = loaded[entry_id]
        assert entry.status == status, entry_id
        assert entry.version == REVISED.get(entry_id, 1), entry_id
        assert knowledge._entry(knowledge.ROOT / f"{entry_id}.json") == entry
        assert len(entry.answer) <= knowledge.ANSWER_CHARS and entry.source.strip()
    assert (
        "Owner decision 2026-11-21, recorded on bead catalyst-v2-dy7.12.4"
        in loaded["user-agreement-liability-and-indemnity"].source
    )
    assert loaded["exam-deadline"].source.startswith(
        "Owner decision 2026-12-09, recorded on bead catalyst-v2-dy7.12.4"
    )
    assert loaded["sharing-certification-badge"].source.startswith(
        "Owner decision 2026-12-09, recorded on bead catalyst-v2-dy7.12.4"
    )
    for entry_id in (
        "agreement-upload-to-ai-tools",
        "ai-tools-for-training-materials",
        "naming-intent-solutions",
    ):
        source = loaded[entry_id].source
        assert source.startswith("Owner decision") and "2026-12-23" in source
        assert "catalyst-v2-dy7.12.9" in source
    assert len(loaded) == len(knowledge.entries())  # ids stay unique
    assert len(knowledge.digest()) == 64


def test_dy7_12_4_established_entries_are_selected_for_their_topics():
    for question, entry_id in (
        ("Is there a deadline to take the exam after I sign?", "exam-deadline"),
        ("Can I share my Credly badge on LinkedIn?", "sharing-certification-badge"),
        (
            "Will you lower the liability cap for me?",
            "user-agreement-liability-and-indemnity",
        ),
        (
            "Can the indemnity in section 12 be changed?",
            "user-agreement-liability-and-indemnity",
        ),
        (UPLOAD, "agreement-upload-to-ai-tools"),
        (
            "Is Claude approved for the Academy materials?",
            "ai-tools-for-training-materials",
        ),
        ("Can I name you on my CV and use your logo?", "naming-intent-solutions"),
        ("May I mention Intent Solutions on YouTube?", "naming-intent-solutions"),
    ):
        chosen, uncovered = knowledge.select([question])
        assert entry_id in {e.id for e in chosen} and uncovered == (), question
    # The agent's own path still hands an agreement-terms question to a person before any knowledge is consulted.
    assert (
        agent_reply.keyword_escalation("Will you lower the liability cap for me?")
        == "legal_interpretation"
    )


def test_dy7_12_4_a_proposal_entry_is_never_served(monkeypatch):
    proposal = knowledge.by_id("exam-price-and-discounts")
    assert (
        proposal.status == knowledge.PROPOSAL
        and proposal not in knowledge.established()
    )
    assert knowledge.select([DISCOUNT]) == ((), (DISCOUNT,))
    mixed = "Is there a voucher, and is there a deadline for the exam?"
    assert knowledge.select([mixed]) == (
        (),
        (mixed,),
    )  # an established topic does not rescue it
    for entry in knowledge.entries():  # every proposal, on every one of its own topics
        if entry.status == knowledge.PROPOSAL:
            for topic in entry.topics:
                question = f"Could you tell me about {topic} please?"
                chosen, uncovered = knowledge.select([question])
                assert entry not in chosen and uncovered == (question,), (
                    entry.id,
                    topic,
                )
    deadline = knowledge.by_id("exam-deadline")
    assert knowledge.approved_text([proposal]) is None
    assert knowledge.approved_text([deadline, proposal]) is None
    assert knowledge.approved_text([deadline]) == deadline.answer
    assert proposal.id not in knowledge.EXACT_QUESTIONS.values()
    monkeypatch.setitem(knowledge.EXACT_QUESTIONS, DISCOUNT.casefold(), proposal.id)
    assert knowledge.reviewed_entry([DISCOUNT]) is None  # not even with a binding


def test_dy7_12_9_the_answers_of_december_23_are_bound_to_whole_questions():
    for question, entry_id in (
        ("Can I upload the agreement to ChatGPT?", "agreement-upload-to-ai-tools"),
        ("May I upload the agreement to an AI tool?", "agreement-upload-to-ai-tools"),
        (
            "Which AI tools are approved for the training materials?",
            "ai-tools-for-training-materials",
        ),
        ("Can I mention Intent Solutions on my CV?", "naming-intent-solutions"),
        ("May I mention Intent Solutions on my CV?", "naming-intent-solutions"),
    ):
        entry = knowledge.reviewed_entry([question])
        assert entry is not None and entry.id == entry_id, question
        assert entry in knowledge.select([question])[0], question
        assert agent_reply.keyword_escalation(question) == "", question
        assert respond.body_problems(entry.answer, [entry]) == [], question
        assert respond.grounding_problems(entry.answer, [entry]) == [], question
    # Anything about what an agreement means still goes to a person before any entry is consulted.
    for question in (
        "Can I upload the User Agreement to ChatGPT to explain the terms?",
        "May I show the NDA to an AI tool?",
    ):
        assert agent_reply.keyword_escalation(question) == "legal_interpretation"
        assert knowledge.reviewed_entry([question]) is None


def test_dy7_12_4_no_entry_carries_an_address_a_foreign_link_or_credentials():
    for entry in knowledge.entries():
        for text in (entry.answer, entry.source, " ".join(entry.topics)):
            links = {m.group(0).rstrip(".,;)") for m in _LINK.finditer(text)}
            assert links <= APPROVED_LINKS, entry.id
            assert not _ADDRESS.search(text), entry.id
            assert not respond._CREDENTIAL.search(text), entry.id
        assert respond.body_problems(entry.answer, [entry]) == [], entry.id


def test_dy7_12_4_the_exam_answers_name_every_claude_exam():
    """Owner rule: applicant wording never presents one exam as the whole pathway."""
    for entry_id in ("company-mailbox", "exam-deadline"):
        entry = knowledge.by_id(entry_id)
        assert (
            "the Claude certification exams (Associate, Developer and Architect)"
            in entry.answer
        ), entry_id
        assert entry.version == REVISED[entry_id], entry_id
    for entry in knowledge.established():
        assert "Foundations" not in entry.answer, entry.id


def test_dy7_12_4_the_key_wording_of_each_entry_is_pinned():
    for entry_id, phrases in KEY_PHRASES.items():
        answer = knowledge.by_id(entry_id).answer
        for phrase in phrases:
            assert phrase in answer, (entry_id, phrase)
    assert not re.search(
        r"\d", knowledge.by_id("exam-deadline").answer
    )  # no invented date or period
    badge = knowledge.by_id("sharing-certification-badge").answer
    assert (
        "endorse" not in badge and "ask us first" not in badge
    )  # mentioning the company is welcome (owner, 2026-12-09); no approval step


def test_dy7_12_4_an_ai_tool_question_and_an_exam_question_select_their_own_entries():
    chosen, uncovered = knowledge.select([PASTE])
    assert uncovered == () and {e.id for e in chosen} >= {
        "agreement-upload-to-ai-tools",
        "exam-deadline",
    }
    for question in (
        "How do I register for the Claude Certified Architect exam?",
        "Where do I book the CCA exam?",
    ):
        chosen, uncovered = knowledge.select([question])
        assert "exam-registration" in {e.id for e in chosen} and uncovered == (), (
            question
        )
        assert "agreement-upload-to-ai-tools" not in {e.id for e in chosen}
    for entry_id in ("agreement-upload-to-ai-tools", "ai-tools-for-training-materials"):
        assert "claude" not in knowledge.by_id(entry_id).topics  # CCA names Claude


@pytest.mark.django_db
def test_dy7_12_4_freeze_answer_never_freezes_a_proposal_entry(monkeypatch):
    proposal = knowledge.by_id("exam-price-and-discounts")
    question = "Is there a voucher for the exam?"
    monkeypatch.setitem(knowledge.EXACT_QUESTIONS, question.casefold(), proposal.id)
    monkeypatch.setattr(agent_reply, "_whole_question", lambda *a: True)
    message = SimpleNamespace(
        derived_text=question, auto_markers={"full_plain_reply": True}
    )
    result = {
        "reading": SimpleNamespace(
            output=SimpleNamespace(
                applicant_questions=[question], intent="question", answers=[]
            )
        ),
        "entries": (proposal,),
        "uncovered": (),
        "exact": True,
        "draft": None,
        "check": None,
    }
    before = ApprovedMessage.objects.count()
    approved, code, _ = agent_reply.freeze_answer(None, message, result)
    assert approved is None and code == "outside_authority"
    # Even with the exact-question guard bypassed, the whole-approved-text check refuses it.
    monkeypatch.setattr(knowledge, "reviewed_entry", lambda questions: proposal)
    approved, code, attempted = agent_reply.freeze_answer(None, message, result)
    assert (
        approved is None
        and code == "operational_blocker"
        and "grounding_screen" in attempted
    )
    assert ApprovedMessage.objects.count() == before


def test_dy7_12_4_no_entry_carries_a_private_path():
    for path in sorted(knowledge.ROOT.glob("*.json")):
        text = path.read_text(encoding="utf-8")
        for marker in ("/home/", "~/", "/root/", "/Users/"):
            assert marker not in text, (path.name, marker)
