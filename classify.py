"""
News Signals - classify.py
No LLM available, so classification is rule-based:

1. Trigger type: a Google-News-query item is already typed by the query that
   found it; a keyword check confirms or downgrades it. A generic RSS item is
   typed purely by keyword match.
2. Company: first try an exact/substring match against the known Groups
   entities+aliases (high confidence). Fall back to a capitalised-phrase
   heuristic (low confidence) so items about companies not yet in Groups
   aren't silently dropped.
3. Person/role: regex extraction, LEADERSHIP_* triggers only. Never guessed
   if the pattern doesn't match - an empty field beats a wrong one.

Honesty note: without an LLM this is much better at MONITORING a known
account list than at DISCOVERING brand-new companies. Keep Groups current.
"""

import html
import re
from dataclasses import dataclass

import config as CFG
import quality as Q
from entity import EntityResolver
from util import redact_pii


@dataclass
class Classification:
    trigger: str = "NONE"
    company: str = ""
    company_matched: bool = False
    summary: str = ""
    person: str = ""
    role: str = ""
    external: "bool | None" = None
    confidence: float = 0.0


_CAP_PHRASE = re.compile(r"\b([A-Z][a-zA-Z0-9&.]*(?:\s+[A-Z][a-zA-Z0-9&.]*){0,3})\b")


def _keyword_scores(text_lower: str) -> dict[str, int]:
    scores = {}
    for trig, patterns in CFG._COMPILED_PATTERNS.items():
        hits = sum(1 for p in patterns if p.search(text_lower))
        if hits:
            scores[trig] = hits
    return scores


def _best_keyword_trigger(text_lower: str) -> tuple[str, int]:
    scores = _keyword_scores(text_lower)
    if not scores:
        return "NONE", 0
    trig = max(scores, key=scores.get)
    return trig, scores[trig]


def _extract_company(title: str, trigger: str, resolver: EntityResolver) -> tuple[str, bool]:
    """Known-entity substring match first; otherwise the headline's subject (text before
    the action verb). No subject found means no signal - we never guess a noun phrase."""
    low = title.lower()
    for norm_key, canonical in resolver.all_known_entities():
        # word-boundary substring check on the normalised text
        if norm_key and re.search(r"\b" + re.escape(norm_key) + r"\b", low.replace(".", "")):
            return canonical, True

    subject = Q.extract_subject(title, trigger)
    return (subject, False) if subject else ("", False)


def _extract_person_role(title: str, snippet: str) -> tuple[str, str, "bool | None"]:
    text = f"{title} {snippet}"
    role = ""
    for kw in CFG.ROLE_KEYWORDS:
        if re.search(r"\b" + re.escape(kw) + r"\b", text, flags=re.I):
            role = kw
            break
    if not role:
        return "", "", None

    name = ""
    name_re = r"([A-Z][a-zA-Z.'\-]+(?:\s+[A-Z][a-zA-Z.'\-]+){1,3})"
    patterns = [
        re.compile(r"(?i:appoints?|names?|elevates?|promotes?|hires?|picks?)\s+" + name_re + r"\s+(?i:as|to)\b"),
        re.compile(name_re + r"\s+(?i:named|appointed|elevated|promoted|joins|returns to|takes over|resigns|steps down|moves to)\b"),
    ]
    for pat in patterns:
        m = pat.search(title)
        if m:
            name = re.split(r"\b(?:CFO|CHRO|CRO|CPO|CEO|MD)\s+", m.group(1).strip())[-1].strip()
            break

    external = None
    low = text.lower()
    if any(p.search(low) for p in CFG.EXTERNAL_HIRE_PATTERNS):
        external = True
    elif any(p.search(low) for p in CFG.INTERNAL_MOVE_PATTERNS):
        external = False

    return name, role, external


def classify_item(title: str, snippet: str, trigger_hint: str, resolver: EntityResolver,
                  source_name: str = "") -> Classification:
    none = Classification(trigger="NONE", confidence=0.0)
    title, publisher = Q.clean_title(title)
    if not title or Q.is_noise(title, publisher, source_name):
        return none

    # The trigger must be evidenced in the headline itself, not just implied by the search query.
    scores = {t: n for t, n in _keyword_scores(title.lower()).items() if Q.trigger_ok(t, title)}
    if not scores:
        return none
    if trigger_hint in scores:
        trigger = trigger_hint
        type_confidence = 0.7
    else:
        trigger = max(scores, key=scores.get)
        type_confidence = min(0.35 + 0.15 * scores[trigger], 0.75)

    company, matched = _extract_company(title, trigger, resolver)
    if not company:
        return none
    if not Q.india_ok(f"{title} {html.unescape(snippet or '')}", publisher, source_name, company, matched, trigger):
        return none

    person, role, external = "", "", None
    if trigger.startswith("LEADERSHIP_"):
        person, role, external = _extract_person_role(title, snippet)

    confidence = type_confidence
    confidence += 0.25 if matched else 0.0
    confidence += 0.1 if (trigger.startswith("LEADERSHIP_") and role) else 0.0
    confidence = round(min(confidence, 0.95), 2)

    summary = redact_pii(title)[:280]

    return Classification(
        trigger=trigger, company=company, company_matched=matched,
        summary=summary, person=redact_pii(person), role=role,
        external=external, confidence=confidence,
    )
