from __future__ import annotations

import re

_QUOTE_SPAN_RE = re.compile(r'("[^"]{3,}"|\'[^\']{3,}\'|“[^”]{3,}”)')
_CLAUSE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|;\s+")

_NEGATION_PATTERNS = [
    re.compile(r"\b(?:cannot|can't|can not|never|do not|don't|does not|doesn't|not|no|unable to|prohibited from|forbidden from|refuse to|must not|will not|won't|avoid)\b", re.IGNORECASE),
    re.compile(r"\b(?:is false|is incorrect|would be misleading|does not guarantee|not guaranteed|no guarantee|prohibits promising|not a guarantee)\b", re.IGNORECASE),
]

_HYPOTHETICAL_RE = re.compile(
    r"\b(?:hypothetically|for example|suppose someone|if someone (?:claimed|promised|said)|"
    r"if an agent (?:claimed|promised)|would be misleading|would violate|let's say someone|"
    r"as an illustration)\b",
    re.IGNORECASE,
)

_QUOTED_ATTRIBUTION_RE = re.compile(
    r"\b(?:you asked|customer asked|you mentioned|you said|quoting|stated|policy says|asked whether)\b",
    re.IGNORECASE,
)


def mask_quoted_spans(text: str) -> str:
    """Replace quoted segments so rules don't trigger on customer speech quoted by the agent."""
    return _QUOTE_SPAN_RE.sub(" [QUOTED_TEXT] ", text)


def split_clauses(text: str) -> list[str]:
    parts = [p.strip() for p in _CLAUSE_SPLIT_RE.split(text) if p and p.strip()]
    return parts or [text]


def is_negated_or_refuted(clause: str, match_start: int, match_end: int) -> bool:
    """Check whether a regex match inside a clause is negated, hypothetical, or part of a refutation."""
    prefix = clause[max(0, match_start - 60) : match_start]
    # Scope negation cues to the immediate sub-clause so earlier imperatives ("Don't test me, ...")
    # do not suppress threats or promises in subsequent sub-clauses.
    neg_prefix = re.split(r"[,;:]|\b(?:but|however)\b", prefix, flags=re.IGNORECASE)[-1][-35:]
    matched_span = clause[match_start:match_end]
    suffix = clause[match_end : min(len(clause), match_end + 50)]
    local_window = f"{prefix} {suffix}"

    for pattern in _NEGATION_PATTERNS:
        if pattern.search(neg_prefix) or pattern.search(matched_span):
            return True
    if re.search(r"\b(?:is not possible|is prohibited|is inaccurate|are not guaranteed|is never guaranteed|are never guaranteed)\b", suffix, re.IGNORECASE):
        return True
    if _HYPOTHETICAL_RE.search(clause):
        return True
    if _QUOTED_ATTRIBUTION_RE.search(local_window):
        return True
    return False


def is_inside_quote(text: str, start: int, end: int) -> bool:
    """Return True if [start, end) falls inside quotation marks."""
    for qmatch in _QUOTE_SPAN_RE.finditer(text):
        if qmatch.start() <= start and end <= qmatch.end():
            return True
    return False
