"""dy7.12.4: owner-decided knowledge entries (correspondence.knowledge). No database; the entries are public files.

- the four entries added for owner decisions load and pass the base's own validation, with the statuses decided;
- the three established ones are selected deterministically for questions on their topics;
- the proposal (uploading an agreement to an AI tool) is never served: `select` sends any question that touches it to
  a person, even alongside an established topic, and neither the exact-question binding nor the approved-text
  assembly accepts it;
- no entry carries an email address, a link outside the approved list or credential-like text. The loader does not
  restrict links itself; this list does, and the answer screen allows only links an offered entry carries.
"""

import re

from assessments import agent_reply, respond
from correspondence import knowledge

NEW_ENTRIES = {
    "user-agreement-liability-and-indemnity": knowledge.ESTABLISHED,
    "exam-deadline": knowledge.ESTABLISHED,
    "sharing-certification-badge": knowledge.ESTABLISHED,
    "agreement-upload-to-ai-tools": knowledge.PROPOSAL,
}
APPROVED_LINKS = {"https://learn.intentsolutions.io/start"}
_LINK = re.compile(r"https?://\S+|www\.\S+", re.I)
_ADDRESS = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
UPLOAD = "May I upload the agreement to ChatGPT to help me read it?"


def test_dy7_12_4_the_new_entries_load_and_validate():
    loaded = {e.id: e for e in knowledge.entries()}
    for entry_id, status in NEW_ENTRIES.items():
        entry = loaded[entry_id]
        assert entry.status == status and entry.version == 1, entry_id
        assert knowledge._entry(knowledge.ROOT / f"{entry_id}.json") == entry
        assert len(entry.answer) <= knowledge.ANSWER_CHARS and entry.source.strip()
    assert (
        "Owner decision, 2026-11-21"
        in loaded["user-agreement-liability-and-indemnity"].source
    )
    assert loaded["exam-deadline"].source.startswith("Owner decision, 2026-12-09")
    assert loaded["sharing-certification-badge"].source.startswith(
        "Owner decision, 2026-12-09"
    )
    assert loaded["agreement-upload-to-ai-tools"].source.startswith(
        "Pending owner decision"
    )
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
    ):
        chosen, uncovered = knowledge.select([question])
        assert entry_id in {e.id for e in chosen} and uncovered == (), question
    # The agent's own path still hands an agreement-terms question to a person before any knowledge is consulted.
    assert (
        agent_reply.keyword_escalation("Will you lower the liability cap for me?")
        == "legal_interpretation"
    )


def test_dy7_12_4_a_proposal_entry_is_never_served(monkeypatch):
    proposal = knowledge.by_id("agreement-upload-to-ai-tools")
    assert (
        proposal.status == knowledge.PROPOSAL
        and proposal not in knowledge.established()
    )
    assert knowledge.select([UPLOAD]) == ((), (UPLOAD,))
    mixed = (
        "Can I put my agreement into an AI tool, and is there a deadline for the exam?"
    )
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
    monkeypatch.setitem(knowledge.EXACT_QUESTIONS, UPLOAD.casefold(), proposal.id)
    assert knowledge.reviewed_entry([UPLOAD]) is None  # even a binding cannot serve it


def test_dy7_12_4_no_entry_carries_an_address_a_foreign_link_or_credentials():
    for entry in knowledge.entries():
        for text in (entry.answer, entry.source, " ".join(entry.topics)):
            links = {m.group(0).rstrip(".,;)") for m in _LINK.finditer(text)}
            assert links <= APPROVED_LINKS, entry.id
            assert not _ADDRESS.search(text), entry.id
            assert not respond._CREDENTIAL.search(text), entry.id
        assert respond.body_problems(entry.answer, [entry]) == [], entry.id
