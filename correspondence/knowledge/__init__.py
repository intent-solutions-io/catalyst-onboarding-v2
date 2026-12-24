"""The onboarding agent's knowledge base (039 slice F): versioned, approved answers to routine applicant questions.

One JSON file per entry under `entries/`, in this public repository, so every entry is PII-free and reviewed like
code. Each entry has:

- `id`: a short kebab-case name, unique, and the file name;
- `version`: a positive integer, raised whenever the answer text changes (a message records the versions it used);
- `status`: `established` (approved program information, usable in an answer) or `proposal` (not approved; never
  offered to the model and never used in an answer; a question it would cover goes to a person);
- `source`: the approved document the answer restates;
- `topics`: lower-case words or phrases that select the entry for an applicant question (a deterministic preselection;
  the model may cite only the entries offered to it);
- `answer`: the approved text, at most 600 characters.

A malformed entry refuses the whole base (`KnowledgeRefused`), so a broken file can never silently shrink what the
agent may say. Exam prices, discounts, vouchers and country eligibility are deliberately not established: nothing in
the approved program copy states them.
"""

import hashlib
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "entries"
ESTABLISHED, PROPOSAL = "established", "proposal"
ANSWER_CHARS = 600
_ID = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+){0,7}$")
_WORD = re.compile(r"[a-z0-9@.]+")


class KnowledgeRefused(Exception):
    """The message is a reason code."""


@dataclass(frozen=True)
class Entry:
    id: str
    version: int
    status: str
    source: str
    topics: tuple
    answer: str

    @property
    def ref(self) -> dict:
        return {"id": self.id, "version": self.version}


def _entry(path: Path) -> Entry:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except OSError, UnicodeDecodeError, ValueError:
        raise KnowledgeRefused("knowledge_entry_unreadable") from None
    keys = {"id", "version", "status", "source", "topics", "answer"}
    if not isinstance(raw, dict) or set(raw) != keys:
        raise KnowledgeRefused("knowledge_entry_malformed")
    entry_id, version, status = raw["id"], raw["version"], raw["status"]
    topics, answer, source = raw["topics"], raw["answer"], raw["source"]
    if (
        not isinstance(entry_id, str)
        or not _ID.match(entry_id)
        or path.stem != entry_id
        or type(version) is not int
        or version < 1
        or status not in (ESTABLISHED, PROPOSAL)
        or not isinstance(source, str)
        or not source.strip()
        or not isinstance(topics, list)
        or not topics
        or not all(isinstance(t, str) and t.strip() and t == t.lower() for t in topics)
        or not isinstance(answer, str)
        or not answer.strip()
        or len(answer) > ANSWER_CHARS
    ):
        raise KnowledgeRefused("knowledge_entry_malformed")
    return Entry(entry_id, version, status, source, tuple(topics), answer)


@lru_cache(maxsize=1)
def entries() -> tuple:
    """Every entry, sorted by id; KnowledgeRefused if any file is malformed or two share an id."""
    found = tuple(sorted((_entry(p) for p in ROOT.glob("*.json")), key=lambda e: e.id))
    if len({e.id for e in found}) != len(found):
        raise KnowledgeRefused("knowledge_entry_duplicate")
    return found


def established() -> tuple:
    return tuple(e for e in entries() if e.status == ESTABLISHED)


def by_id(entry_id: str) -> Entry | None:
    return next((e for e in entries() if e.id == entry_id), None)


def digest() -> str:
    """The base as reviewed: every entry's id, version, status and answer."""
    payload = [[e.id, e.version, e.status, e.answer] for e in entries()]
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def _words(text: str) -> set:
    return set(_WORD.findall((text or "").lower()))


def matches(entry: Entry, question: str) -> bool:
    """A topic word (or every word of a topic phrase) appears in the question."""
    words = _words(question)
    lowered = (question or "").lower()
    for topic in entry.topics:
        parts = topic.split()
        if len(parts) == 1 and parts[0] in words:
            return True
        if len(parts) > 1 and topic in lowered:
            return True
    return False


def select(questions) -> tuple[tuple, tuple]:
    """For applicant questions, the established entries any of them selects, and the questions that only proposal
    entries or no entry select (those go to a person). A question that selects a proposal entry is never answered,
    even when an established entry also matches: an unapproved topic is in it."""
    chosen, uncovered = {}, []
    for question in questions:
        hits = [e for e in entries() if matches(e, question)]
        if not hits or any(e.status == PROPOSAL for e in hits):
            uncovered.append(question)
            continue
        for e in hits:
            chosen[e.id] = e
    return tuple(chosen[k] for k in sorted(chosen)), tuple(uncovered)


# Only whole, reviewed questions. Entry topics are retrieval hints and do not authorize an exact answer.
EXACT_QUESTIONS = {
    "are there any fees to join the programme at all?": "cost-of-joining",
    "is it free to apply?": "cost-of-joining",
    "is it free to join?": "cost-of-joining",
    "is there a membership fee?": "cost-of-joining",
    "must i pay something when i apply to join the programme?": "cost-of-joining",
    "what does it cost to join the programme?": "cost-of-joining",
    "how do i register for the exam?": "exam-registration",
    "where do i book the exam?": "exam-registration",
    "what account do i use to register for the exam?": "company-mailbox",
    "what are the onboarding steps?": "onboarding-steps",
    "does joining guarantee me a job?": "what-joining-means",
    "can i upload the agreement to chatgpt?": "agreement-upload-to-ai-tools",
    "may i upload the agreement to an ai tool?": "agreement-upload-to-ai-tools",
    "which ai tools are approved for the training materials?": "ai-tools-for-training-materials",
    "can i mention intent solutions on my cv?": "naming-intent-solutions",
    "may i mention intent solutions on my cv?": "naming-intent-solutions",
}
GROUNDING_VERSION = "complete_entries_v1"


def reviewed_entry(questions):
    """A positive whole-question intent binding; retrieval keywords alone never authorize a reply."""
    if len(questions) != 1:
        return None
    key = " ".join(questions[0].casefold().split())
    entry = by_id(EXACT_QUESTIONS[key]) if key in EXACT_QUESTIONS else None
    return entry if entry and entry.status == ESTABLISHED else None


def covers_whole_message(body: str, questions) -> bool:
    """One complete question with at most a salutation and closing. Other obligations stay open."""
    if len(questions) != 1:
        return False
    question = questions[0]
    if (
        not question.endswith("?")
        or question.count("?") != 1
        or re.search(r"[.!;]\s", question)
    ):
        return False
    before, match, after = body.strip().partition(question)
    greeting = before.strip().casefold().rstrip(".,!")
    closing = after.strip().casefold().rstrip(".!")
    return (
        bool(match)
        and greeting in {"", "hi", "hello", "hello team", "hi team"}
        and closing in {"", "thanks", "thank you"}
    )


def approved_text(cited):
    """Send whole established entries with their qualifications. Never reconstruct facts from model prose."""
    if not cited or any(e.status != ESTABLISHED or by_id(e.id) != e for e in cited):
        return None
    return "\n\n".join(e.answer for e in cited)
