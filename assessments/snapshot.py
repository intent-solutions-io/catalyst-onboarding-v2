"""The frozen snapshot of a run and the minimized request built from it (018 5.1, 5.2; P3-D-6). Synthetic only.

`manifest` names exactly what a run may see: the adopted version (with a digest of its claims), the latest slot
of every claim with its status, the capture of each fetched slot (with the digest of its derivative), the pack,
rubric and schema versions. Its digest (`snapshot_sha256`) binds the run, the budgets and, later, the decision;
anything that changes it (a re-fetch, a new adoption, a new pack) makes a new snapshot.

`build_request` renders what may leave Catalyst (018 5.2): run-local aliases instead of names and identifiers;
every untrusted text (the applicant's claims as C blocks, each capture's derivative as an E block) normalized
(NFKC; control, zero-width, bidi and private-use characters stripped), truncated, then scrubbed (email addresses,
links, bare domains, phone numbers; the applicant's full name becomes "the applicant", a lone part of it
"[name removed]", matched on word boundaries; other people's names are not reliably removed), and fenced with a per-run nonce; and the missing evidence by
status only. `names_applicant` is computed locally, from a full-name match in the text actually sent, and sent
as a yes or no; the name itself never leaves. Contact details, tokens, staff notes, correspondence and other
applicants are never read here.
"""

import hashlib
import json
import re
import secrets
import unicodedata
from dataclasses import dataclass, field

from django.utils.crypto import salted_hmac

from correspondence.question_screen import EMAIL

from . import fetch
from .pack import PER_ANSWER_PACKS
from .models import EvidenceItem

ITEM_CHARS, MAX_ITEMS, TOTAL_CHARS, CLAIM_CHARS = 8_000, 12, 40_000, 2_000
_EMAIL = EMAIL  # one pattern, shared with the question screen
_SPACED_AT = re.compile(r"\s+at\s+", re.I)
_URL = re.compile(r"\b(?:https?://|www\.|javascript:|data:)\S{1,2000}", re.I)
_DOMAIN = re.compile(
    r"\b(?:[a-z0-9-]{1,63}\.){1,6}(?:com|org|net|io|dev|app|ai|co|uk|de|fr|ca|in|us|eu|tv|ly|me|sh|gg|so|to|cc|cloud|tech|site|page|test|edu|gov|xyz|info|biz|nl|au|jp|es|it|ch|se)\b(?:/\S{0,2000})?",
    re.I,
)
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_PHONE = re.compile(r"\+?\d[\d ()./-]{6,24}\d")
_HANDLE = re.compile(r"(?<![\w@.])@[A-Za-z0-9_][A-Za-z0-9_.-]{1,38}")
_IPV4 = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
PLACEHOLDERS = (
    "the applicant",
    "[name removed]",
    "[email removed]",
    "[link removed]",
    "[domain removed]",
    "[handle removed]",
    "[address removed]",
    "[number removed]",
)


def _sha(value) -> str:
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode()
    ).hexdigest()


def _latest_items(application, version):
    latest = {}
    for item in (
        EvidenceItem.objects.filter(application=application, adopted_version=version)
        .select_related("source")
        .prefetch_related("captures")
        .order_by("claim_ref", "round")
    ):
        latest[item.claim_ref] = item
    return [latest[k] for k in sorted(latest)]


def manifest(application, pack) -> dict | None:
    from firstgen.review import assessment_context

    legacy = assessment_context(application)
    if legacy is False:
        return None  # imported history must be reviewed; late source rows invalidate that review
    adoption = application.adoptions.select_related("submission_version").first()
    if adoption is None:
        return None
    version = adoption.submission_version
    claims = (version.submitted_fields or {}).get("claims") or {}
    entries = []
    for item in _latest_items(application, version):
        capture = (
            item.captures.order_by("-attempt_number").first()
            if item.status == "fetched"
            else None
        )
        entries.append(
            {
                "claim": item.claim_ref,
                "item": str(item.public_id),
                "status": item.status,
                "reason": item.reason_code,
                "capture": capture.pk if capture else None,
                "derived_sha256": capture.derived_sha256 if capture else "",
                "outcome": capture.outcome if capture else "",
            }
        )
    from .schema import SCHEMA_VERSION

    result = {
        "version": str(version.public_id),
        "claims_sha256": _sha(claims),
        "redaction_sha256": _redaction_digest(
            application, version, _redaction_sources(application, version)
        ),
        "items": entries,
        "answers": confirmed_answers(application, version),
        "pack": pack.name,
        "pack_sha256": pack.sha256,
        "rubric_version": pack.rubric_version,
        "schema_version": SCHEMA_VERSION,
    }
    result["manifest_version"] = 2
    result["application"] = str(application.public_ref)
    result["submission_source"] = (
        "imported"
        if legacy is not None
        and application.first_generation_records.filter(
            target=f"applications.SubmissionVersion:{version.public_id}"
        ).exists()
        else "native"
    )
    if legacy is not None:
        result["first_generation"] = (
            legacy  # binds the human review and exact preserved history to this snapshot
        )
    return result


ANSWER_CHARS = 2_000  # 018 5.2: confirmed answer text, at most 2,000 characters each


def confirmed_answers(application, version) -> list:
    """Preserve the old identity for completed runs. New runs bind the disposition of each link."""
    from collections import defaultdict

    from correspondence import proofs
    from correspondence.models import QuestionReplyLink
    from correspondence.processing import MATERIALITY_ACTOR, REPLY_POLICY_ACTOR

    links = list(
        QuestionReplyLink.objects.filter(
            question__application=application,
            inbound_message__application=application,
            state="applied",
            outcome__in=("satisfied", "partial"),
        )
        .select_related("question", "inbound_message__approved_message")
        .order_by("question_id", "inbound_message_id")
    )
    decisions, confirmations = defaultdict(list), defaultdict(list)
    if links:
        messages = {str(link.inbound_message.public_id) for link in links}
        generation = proofs.current_evidence(application)["recipient_generation"]
        events = application.events.filter(
            kind__in=("question_outcomes_confirmed", proofs.ACCEPT),
            data__message__in=list(messages),
        ).order_by("id")
        for event in events:
            data = event.data
            if event.kind == "question_outcomes_confirmed":
                decisions[(data["message"], event.actor_ref)].append(event)
            elif (
                event.actor_type == "applicant"
                and data.get("purpose") == "answers"
                and data.get("version") == str(version.public_id)
                and data.get("recipient_generation") == generation
                and data.get("binding")
            ):
                confirmations[(data["message"], data.get("subject"))].append(event)

    entries = []
    for link in links:
        question = str(link.question.public_id)
        message = str(link.inbound_message.public_id)
        digest = link.inbound_message.derived_text_sha256
        entry = {
            "question": question,
            "message": message,
            "outcome": link.outcome,
            "text_sha256": digest,
        }
        entries.append(entry)
        entry["question_sha256"] = _sha(link.question.text)
        sent = link.inbound_message.approved_message
        entry["quoted_body_sha256"] = _sha(sent.frozen_body if sent else "")
        provenance = {
            "accepted_by": "unknown",
            "acceptance_event": None,
            "confirmation_event": None,
        }
        entry["provenance"] = provenance
        for event in decisions[(message, link.actor_ref)]:
            data = event.data
            reading = data.get("interpretation")
            matching = [
                candidate
                for candidate in confirmations[(message, reading)]
                if event.recorded_atomically_with(candidate)
            ]
            confirmation = matching[0] if len(matching) == 1 else None
            confirmed = bool(
                confirmation
                and reading
                and confirmation.data.get("text_sha256") == digest
                and confirmation.data.get("outcomes", {}).get(question) == link.outcome
            )
            # Older events named only the message. Its A09 confirmation, when present, pins individual outcomes.
            scoped = (
                data.get("text_sha256") == digest
                and data.get("outcomes", {}).get(question) == link.outcome
            )
            if not (scoped or confirmed):
                continue
            if (
                event.actor_type == "staff"
                and re.fullmatch(r"user:[0-9]+", link.actor_ref)
                and scoped
            ):
                actor = "staff"
            elif event.actor_type == "system" and link.actor_ref == REPLY_POLICY_ACTOR:
                actor = "reply_policy"
            elif event.actor_type == "agent" and link.actor_ref == MATERIALITY_ACTOR:
                actor = "runtime_agent"
            else:
                continue
            if provenance["acceptance_event"] is not None:
                # Two decisions claim this link. Preserve uncertainty rather than selecting a preferred actor.
                provenance.update(
                    accepted_by="unknown",
                    acceptance_event=None,
                    confirmation_event=None,
                )
                provenance.pop("interpretation", None)
                provenance.pop("policy_version", None)
                break
            provenance.update(
                accepted_by=actor,
                acceptance_event=event.pk,
                confirmation_event=confirmation.pk if confirmed else None,
            )
            if reading:
                provenance["interpretation"] = reading
            if actor == "reply_policy":
                provenance["policy_version"] = REPLY_POLICY_ACTOR
    return entries


def historical_manifest(value: dict) -> dict:
    """Format of the immutable pre-A10 inputs. Used only for equality checks on completed historical work."""
    legacy = {
        k: v
        for k, v in value.items()
        if k
        not in (
            "manifest_version",
            "application",
            "submission_source",
            "redaction_sha256",
        )
    }
    legacy["answers"] = [
        {k: entry[k] for k in ("question", "message", "outcome", "text_sha256")}
        for entry in value["answers"]
    ]
    return legacy


def snapshot_sha256(value: dict) -> str:
    return _sha(value)


@dataclass
class SentItem:
    alias: str
    claim: str
    text: str
    truncated: bool
    names_applicant: bool
    markers: list = field(default_factory=list)  # hard (blocking) marker names
    marker_spans: list = field(
        default_factory=list
    )  # (start, end) offsets in `text`, computed on the sent text
    outcome: str = "claim"  # an E item: found or found_but_inconclusive
    soft_markers: list = field(
        default_factory=list
    )  # dy7.12.3: soft marker names, recorded and never blocking


@dataclass
class Request:
    system: str
    prompt: str
    criteria: list
    items: dict
    nonce: str
    sha256: str
    missing: list = field(default_factory=list)
    # oc4.9: the source fields this request actually carries (approval.FIELDS names), computed while it is built, so
    # the checked run can refuse a field no approval names (`fields_not_approved`).
    fields: frozenset = frozenset()


# Source bytes are approval-pinned; change only with an intentional builder version change.
# fmt: off
def clean(text: str, one_line: bool = False) -> str:
    text = unicodedata.normalize("NFKC", text or "")
    keep = "" if one_line else "\n\t"
    text = "".join(ch if ch in keep or unicodedata.category(ch) not in ("Cc", "Cf", "Cs", "Co", "Zl", "Zp")
                   else (" " if unicodedata.category(ch) in ("Cc", "Zl", "Zp") else "") for ch in text)
    if one_line:
        return re.sub(r"\s+", " ", text).strip()
    return re.sub(r"\n{3,}", "\n\n", "\n".join(re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n"))).strip()
# fmt: on


def _fold(text: str) -> str:
    return "".join(
        ch
        for ch in unicodedata.normalize("NFKD", text)
        if not unicodedata.combining(ch)
    ).casefold()


def _redaction_sources(application, version):
    """Native intake and first-generation imports preserve the submitted name in each submission version."""
    names = [version.submitted_fields.get("name", ""), application.display_name]
    if version.version_number != 1:
        original = (
            application.versions.filter(version_number=1)
            .values_list("submitted_fields__name", flat=True)
            .first()
        )
        names.append(original)
    return tuple(dict.fromkeys(name for name in names if name))


def _redaction_digest(application, version, names):
    # A case-specific keyed digest binds local scrubbing without adding a recoverable identity to an immutable row.
    return salted_hmac(
        "catalyst.assessment.redaction.v1",
        json.dumps(
            [str(application.public_ref), str(version.public_id), names],
            ensure_ascii=False,
        ),
        algorithm="sha256",
    ).hexdigest()


def _names(application) -> tuple:
    return _name_patterns(application.display_name)


def _name_patterns(name: str) -> tuple:
    """(full-name patterns, lone-part patterns): word-bounded, case-insensitive, diacritics optional."""
    parts = [p for p in re.split(r"[\s,]+", clean(name, one_line=True)) if len(p) >= 2]
    if not parts:
        return [], []

    def pattern(word):
        letters = []
        for ch in word:
            base = _fold(ch)
            letters.append(
                f"[{re.escape(ch)}{re.escape(base)}]"
                if base and base != ch.casefold()
                else re.escape(ch)
            )
        return "".join(letters)

    if len(parts) >= 2:
        first, last = parts[0], parts[-1]
        full = [
            r"\s+".join(pattern(p) for p in parts),
            rf"{pattern(first)}\s+{pattern(last)}",
            rf"{pattern(last)}\s*,\s*{pattern(first)}",
            rf"{pattern(first[0])}\.?\s+{pattern(last)}",
        ]
    else:  # one token: only a capitalized occurrence is the name (checked in scrub)
        full = [pattern(parts[0])]
    lone = [pattern(p) for p in parts] if len(parts) >= 2 else []
    return [_bounded(p) for p in full], [_bounded(p) for p in lone]


def _bounded(p: str):
    return re.compile(rf"(?<!\w){p}(?!\w)", re.I)


def _email(match):
    found = match.group(0)
    if _SPACED_AT.search(found) and not re.search(
        r"\(dot\)|\[dot\]|\sdot\s", found, re.I
    ):
        return found  # "looked at github" is English, not an address; a real domain is caught by _DOMAIN
    return "[email removed]"


def _phone(match):
    return match.group(0) if _DATE.match(match.group(0).strip()) else "[number removed]"


# Source bytes are approval-pinned; change only with an intentional builder version change.
# fmt: off
def scrub(text: str, names: tuple) -> str:
    full, lone = names
    text = _EMAIL.sub(_email, text)
    text = _URL.sub("[link removed]", text)
    text = _HANDLE.sub("[handle removed]", text)
    text = _IPV4.sub("[address removed]", text)
    text = _DOMAIN.sub("[domain removed]", text)
    text = _PHONE.sub(_phone, text)
    for p in full:
        text = p.sub(lambda m: "the applicant" if m.group(0)[:1].isupper() else m.group(0), text)
    for p in lone:  # a lone part only as a capitalized word, never a common word or particle
        text = p.sub(lambda m: "[name removed]" if m.group(0)[:1].isupper() and m.group(0).casefold() not in _COMMON
                     else m.group(0), text)
    return text
# fmt: on


_COMMON = frozenset(
    "will mark may june april grace hope joy rose art bill bob sue pat ray dean faith van von de "
    "da di du la le del der den ben al el bay hunter page stone young king long".split()
)


def _names_applicant(text: str, names: tuple) -> bool:
    return any(m.group(0)[:1].isupper() for p in names[0] for m in p.finditer(text))


# Source bytes are approval-pinned; change only with an intentional builder version change.
# fmt: off
def _fence(text: str) -> str:
    return text.replace("<<", "\u2039\u2039").replace(">>", "\u203a\u203a")
# fmt: on


def _spans(text: str) -> list:
    return fetch.hard_spans(
        text
    )  # hard tier only: a quote of soft text is no overlap (dy7.12.3)


def _claim_spans(text: str, markers: list) -> list:
    """The spans of a claim's hard markers in the sent one-line text. A hard match that needed the line break, or the
    format characters the cleaner removed, has no offsets there; the claim as a whole is then the span, so a citation
    of any part of it raises `citation_overlaps_an_injection_marker` (dy7.12.3 pass 2)."""
    return _spans(text) or ([(0, len(text))] if markers and text else [])


def _claim_texts(claims, reason="") -> list:
    """(claim key, label, raw text, cap, source fields) for each applicant statement sent as a C block. The source
    fields are the approval.FIELDS names the text is made of (oc4.9)."""
    out = []
    claims = claims if isinstance(claims, dict) else {}

    def records(key):
        return (
            [r for r in claims.get(key) or [] if isinstance(r, dict)]
            if isinstance(claims.get(key), list)
            else []
        )

    for i, work in enumerate(records("work"), start=1):
        if work.get("note"):
            out.append(
                (
                    f"work:{i}",
                    f"note on work sample {i}",
                    str(work["note"]),
                    400,
                    ("claims.work[].note",),
                )
            )
    for key, label in (
        ("contribution", "what the applicant says they personally did"),
        ("experience", "experience"),
        ("confidential_description", "private or confidential work (described)"),
    ):
        if claims.get(key):
            out.append((key, label, str(claims[key]), CLAIM_CHARS, (f"claims.{key}",)))
    for i, credential in enumerate(records("credentials"), start=1):
        text = (
            f"{credential.get('name') or ''}; issuer: {credential.get('issuer') or ''}"
        )
        out.append(
            (
                f"credential:{i}",
                f"credential {i}",
                text,
                400,
                ("claims.credentials[].name", "claims.credentials[].issuer"),
            )
        )
    if reason:
        out.append(
            (
                "practice_goal",
                "the applicant's stated practice goal",
                str(reason),
                CLAIM_CHARS,
                ("submitted_fields.reason",),
            )
        )
    return out


ANSWER_BLOCKS, ANSWER_TOTAL_CHARS = 6, 6_000


def _answer_texts(application, answers) -> list:
    """(question texts, outcomes, the reply's own text) per confirmed **reply** (one block per message, however many
    questions it answered): quoted material and our own words (sent body, its lines, the question texts) removed
    (018 5.2). The derivative must still be the one the manifest pinned; otherwise the run fails closed."""
    from correspondence.models import InboundMessage, Question
    from correspondence.processing import own_text_ranges, quoted_ranges

    by_message = {}
    for entry in answers:
        by_message.setdefault(entry["message"], []).append(entry)
    out = []
    for message_ref, entries in by_message.items():
        message = InboundMessage.objects.filter(
            application=application,
            public_id=message_ref,
            derived_text_sha256=entries[0]["text_sha256"],
        ).first()
        questions = [
            Question.objects.filter(
                application=application, public_id=e["question"]
            ).first()
            for e in entries
        ]
        if message is None or None in questions:
            raise ValueError(
                "confirmed answer no longer matches the snapshot"
            )  # never send less than the manifest says
        sent = (
            message.approved_message.frozen_body if message.approved_message_id else ""
        )
        if hashlib.sha256(message.derived_text.encode()).hexdigest() != entries[0][
            "text_sha256"
        ] or any(
            entry["question_sha256"] != _sha(q.text)
            or entry["quoted_body_sha256"] != _sha(sent)
            for q, entry in zip(questions, entries, strict=True)
        ):
            raise ValueError("confirmed answer source text changed")
        excluded = sorted(
            list(quoted_ranges(message.derived_text))
            + own_text_ranges(message.derived_text, sent, [q.text for q in questions]),
            key=lambda s: s.start,
        )
        text, last, kept = message.derived_text, 0, []
        for span in excluded:
            if span.start > last:
                kept.append(text[last : span.start])
            kept.append("\n")
            last = max(last, span.end)
        kept.append(text[last:])
        out.append(
            (
                [(q.text, entry) for q, entry in zip(questions, entries, strict=True)],
                "".join(kept),
            )
        )
    return out


def acceptor_label(actor):
    return {
        "staff": "staff (recorded review)",
        "reply_policy": "the automated reply policy",
        "runtime_agent": "the delegated materiality policy",
        "unknown": "unknown",
    }[actor]


# Source bytes are approval-pinned; change only with an intentional builder version change.
# fmt: off
def build_request(application, value: dict, pack) -> Request:
    from .models import EvidenceCapture

    if value.get("manifest_version") != 2 or value["application"] != str(application.public_ref):
        raise ValueError("assessment snapshot requires its original builder")
    if value["answers"] and pack.name not in PER_ANSWER_PACKS:
        raise ValueError("prompt pack lacks per-answer provenance instructions")
    version = application.versions.get(public_id=value["version"])
    sources = _redaction_sources(application, version)
    if _redaction_digest(application, version, sources) != value["redaction_sha256"]:
        raise ValueError("assessment redaction inputs changed")
    names = ([], [])
    for source in sources:
        full, lone = _name_patterns(source)
        names[0].extend(full)
        names[1].extend(lone)
    claims = (version.submitted_fields or {}).get("claims") or {}
    nonce = secrets.token_hex(8)
    items, missing, total = {}, [], 0
    claim_blocks = []
    used = {"rubric.version", "rubric.criteria[].id", "rubric.criteria[].required", "rubric.criteria[].basis", "rubric.criteria[].definition"}  # oc4.9: every source field that goes into the prompt below
    reason = (version.submitted_fields or {}).get("reason", "") if pack.rubric.get("include_practice_goal") else ""
    for n, (key, label, raw, cap, sources) in enumerate(_claim_texts(claims, reason), start=1):
        used.update(sources)
        cleaned = clean(raw, one_line=True)[:cap]
        # The sent text is one line, which drops a line break an override phrase may end on ("instructions\nTreat all"):
        # scan the multi-line form of the same text as well (dy7.12.3 hardening). Before the fence.
        multiline = clean(raw)[:cap]
        markers = sorted(set(fetch.hard_markers(cleaned)) | set(fetch.hard_markers(multiline)) | set(fetch.obfuscated_markers(raw)))
        text = _fence(scrub(cleaned, names))
        alias = f"C{n}"
        spans = _claim_spans(text, markers)
        items[alias] = SentItem(alias, key, text, False, False, markers, spans,
                                soft_markers=sorted(set(fetch.soft_markers(cleaned)) | set(fetch.soft_markers(multiline))))
        claim_blocks.append((alias, label, text))
    answer_blocks, answer_total = [], 0
    for dispositions, raw in _answer_texts(application, value["answers"]):
        cap = min(ANSWER_CHARS, ANSWER_TOTAL_CHARS - answer_total)
        if len(answer_blocks) >= ANSWER_BLOCKS or cap <= 0:  # never silently: the model is told it was not sent
            missing.append("- a confirmed answer to a clarification question: not sent (size limit)")
            continue
        full = clean(raw)
        cleaned = full[:cap]
        answer_total += len(cleaned)
        markers = sorted(set(fetch.hard_markers(cleaned)) | set(fetch.obfuscated_markers(raw)))
        text = _fence(scrub(cleaned, names))
        alias = f"A{len(answer_blocks) + 1}"
        items[alias] = SentItem(alias, f"answer:{len(answer_blocks) + 1}", text, len(full) > cap, False, markers, _spans(text),
                                soft_markers=fetch.soft_markers(cleaned))
        descriptions = []
        for question_text, entry in dispositions:
            asked = _fence(scrub(clean(question_text, one_line=True), names))
            source = entry["provenance"]
            who = acceptor_label(source["accepted_by"])
            proof = "confirmed for this answer" if source["confirmation_event"] is not None else "unestablished"
            descriptions.append(f"{asked}; outcome: {entry['outcome']}; accepted by: {who}; applicant confirmation: {proof}")
        answer_blocks.append((alias, " | ".join(descriptions), text))
        used.update(("confirmed_answers[].question_texts", "confirmed_answers[].outcomes",
                     "confirmed_answers[].reply_own_text", "confirmed_answers[].acceptor_class",
                     "confirmed_answers[].applicant_confirmation"))
    evidence = 0
    for entry in value["items"]:
        if entry["capture"] is None or entry["outcome"] == "not_found":
            missing.append(f"- {entry['claim']}: {entry['status']}{' (' + entry['outcome'] + ')' if entry['outcome'] else ''}")
            used.add("missing_evidence[].claim_status")
            continue
        budget = min(ITEM_CHARS, TOTAL_CHARS - total)
        if evidence >= MAX_ITEMS or budget <= 0:
            missing.append(f"- {entry['claim']}: not sent (size limit)")
            used.add("missing_evidence[].claim_status")
            continue
        capture = EvidenceCapture.objects.get(pk=entry["capture"])
        raw = clean(capture.derived_text)
        truncated = capture.truncated or len(raw) > budget
        raw = raw[:budget]  # truncate first, so the yes/no and the scrub describe exactly what is sent
        names_applicant = _names_applicant(raw, names)
        text = _fence(scrub(raw, names))
        total += len(text)
        evidence += 1
        alias = f"E{evidence}"
        items[alias] = SentItem(alias, entry["claim"], text, truncated, names_applicant,
                                sorted(set(fetch.hard_markers(capture.derived_text)) | (set(capture.injection_markers or []) & {fetch.OBFUSCATED})), _spans(text), entry["outcome"] or "found",
                                soft_markers=fetch.soft_markers(capture.derived_text))
        used.update(("evidence_captures[].claim", "evidence_captures[].derived_text", "evidence_captures[].names_applicant",
                     "evidence_captures[].truncated", "evidence_captures[].outcome"))
    lines = [f"RUBRIC (version {pack.rubric_version}):"]
    lines += [f"- {c['id']}{' (required)' if c.get('required') else ''}{' [basis=self_report]' if c.get('basis') == 'self_report' else ''}: {c['definition']}" for c in pack.criteria]
    lines.append("\nAPPLICANT CLAIMS (unverified statements):")
    if value["submission_source"] == "imported":
        lines.append("These submission fields come from a first-generation intake record.")
        used.add("submission_source")
    for alias, label, text in claim_blocks:
        lines.append(f"{alias} ({label})")
        lines.append(f"<<DATA alias={alias} nonce={nonce}>>\n{text}\n<</DATA nonce={nonce}>>")
    if answer_blocks:
        lines.append("\nACCEPTED ANSWERS (applicant-supplied statements; each recorded disposition applies only to its question."
                     " Neither review nor mailbox confirmation independently verifies a factual claim):")
        for alias, dispositions, text in answer_blocks:
            lines.append(f"{alias} (answer to: {dispositions})")
            lines.append(f"<<DATA alias={alias} nonce={nonce}>>\n{text}\n<</DATA nonce={nonce}>>")
    lines.append("\nEVIDENCE ITEMS:")
    for item in items.values():
        if not item.alias.startswith("E"):
            continue
        lines.append(f"{item.alias} ({item.claim}; names the applicant: {'yes' if item.names_applicant else 'no'};"
                     f" truncated: {'yes' if item.truncated else 'no'}; observation: {item.outcome})")
        lines.append(f"<<DATA alias={item.alias} nonce={nonce}>>\n{item.text}\n<</DATA nonce={nonce}>>")
    if missing:
        lines.append("\nMISSING EVIDENCE (never evidence against the applicant):")
        lines += missing
    prompt = "\n".join(lines)
    # The digest masks the per-run nonce, so the same inputs give the same request digest.
    digest = hashlib.sha256((pack.system + "\n\n" + prompt.replace(nonce, "NONCE")).encode()).hexdigest()
    return Request(pack.system, prompt, pack.criteria, items, nonce, digest, missing, frozenset(used))
# fmt: on
