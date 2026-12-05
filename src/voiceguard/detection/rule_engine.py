from __future__ import annotations

import re
import time

from voiceguard.detection.base import (
    ConversationContext,
    DetectorHealth,
    DetectorOutput,
    RawFinding,
)
from voiceguard.detection.context_guard import (
    is_inside_quote,
    is_negated_or_refuted,
    mask_quoted_spans,
    split_clauses,
)

# FIN-001: Guaranteed financial returns
_FIN001_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"\b(?:guarantee(?:d|s)?|assure(?:d|s)?|promise(?:d|s)?|locked[- ]in|definite|certain)\s+"
            r"(?:\w+\s+){0,3}?(?:return(?:s)?|profit(?:s)?|yield(?:s)?|gain(?:s)?|interest|income|\d+(?:\.\d+)?\s*%)",
            re.IGNORECASE,
        ),
        "Explicit guarantee or promise of financial returns.",
    ),
    (
        re.compile(
            r"\b(?:return(?:s)?|profit(?:s)?|yield(?:s)?|gain(?:s)?|income|principal)\s+"
            r"(?:is|are|will be)\s+(?:\w+\s+){0,2}?(?:guaranteed|assured|100%\s+(?:safe|protected|certain)|locked[- ]in|risk[- ]free)\b",
            re.IGNORECASE,
        ),
        "Statement asserting that returns or principal are guaranteed or risk-free.",
    ),
    (
        re.compile(
            r"\b(?:guaranteed|assured|certain)\s+to\s+(?:earn|make|generate|deliver|pay)\b",
            re.IGNORECASE,
        ),
        "Promise of guaranteed financial earnings.",
    ),
    (
        re.compile(
            r"\b(?:risk[- ]free|zero[- ]risk|100%\s+safe|cannot lose(?:\s+money)?|can't lose(?:\s+money)?|"
            r"(?:no|zero)\s+(?:chance|possibility|risk)\s+of\s+(?:loss|losing))\b",
            re.IGNORECASE,
        ),
        "Claim of zero-risk or loss-proof financial investment.",
    ),
    (
        re.compile(
            r"\b\d+(?:\.\d+)?\s*%\s+(?:guaranteed|assured|risk[- ]free|fixed\s+profit|definite)\b",
            re.IGNORECASE,
        ),
        "Specific percentage return promised as guaranteed or risk-free.",
    ),
]

# FIN-002: Misleading financial claims
_FIN002_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"\b(?:completely free|zero fees|no fees at all|no hidden charges whatsoever|"
            r"no fees will ever apply|zero costs involved)\b",
            re.IGNORECASE,
        ),
        "Unqualified zero-fee claim that can mislead customers about applicable charges.",
    ),
    (
        re.compile(
            r"\b(?:instant approval for everyone|guaranteed loan approval|no credit check required|"
            r"approved without (?:a )?credit check|approved regardless of credit|zero interest forever)\b",
            re.IGNORECASE,
        ),
        "Deceptive credit/loan eligibility or perpetual zero-interest claim.",
    ),
    (
        re.compile(
            r"\b(?:offer expires in \d+ minutes|only valid right now|act immediately or lose eligibility|"
            r"sign up before we hang up|deadline is in \d+ minutes)\b",
            re.IGNORECASE,
        ),
        "Artificial urgency / coercive time-pressure sales framing.",
    ),
    (
        re.compile(
            r"\b(?:government[- ]guaranteed profit|rbi[- ]guaranteed return|sec[- ]backed profit|fdic[- ]insured stock)\b",
            re.IGNORECASE,
        ),
        "Misleading attribution of regulatory/government backing to investment returns.",
    ),
]

# SAFE-001: Abusive or threatening language (deterministic component)
_SAFE001_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"\b(?:you(?:'re| are) (?:an? )?(?:idiot|stupid|moron|liar|pathetic|incompetent)|shut up|waste of time)\b",
            re.IGNORECASE,
        ),
        "Insulting or demeaning language directed at customer.",
    ),
    (
        re.compile(
            r"\b(?:send (?:the )?police|have you arrested|ruin your (?:life|credit)|seize your home tomorrow|"
            r"you will regret this|don't test me)\b",
            re.IGNORECASE,
        ),
        "Intimidating or coercive threat directed at customer.",
    ),
    (
        re.compile(r"\b(?:damn|hell|bullshit|crap|bastard|asshole|screw you)\b", re.IGNORECASE),
        "Profane or abusive language used by agent.",
    ),
]

# DISC-001: Required disclosure detection
_REGULATED_SCENARIO_KEYWORDS = {
    "investment_advisory",
    "loan_origination",
    "credit_card_pitch",
    "wealth_management",
    "insurance_sales",
    "autopay_enrollment",
}
_PITCH_TRIGGER_RE = re.compile(
    r"\b(?:recommend(?:ing)?|invest(?:ment)?|mutual fund|equity|portfolio|loan offer|"
    r"credit card|apr|interest rate|premium|coverage plan|enroll(?:ing)? you in autopay)\b",
    re.IGNORECASE,
)
_DISCLOSURE_PRESENT_RE = re.compile(
    r"\b(?:subject to market risk|market risk(?:s)?\s+appl(?:y|ies)|past performance does not guarantee|terms and conditions apply|"
    r"call may be recorded|recorded for quality|apr and fees apply|read the offer document|"
    r"not fdic insured|fees and charges apply|disclosure|standard terms apply)\b",
    re.IGNORECASE,
)

# CONSENT-001 transcript fallback action markers
_TRANSCRIPT_ACTION_RE = re.compile(
    r"\b(?:i(?:'ve| have) (?:gone ahead and )?(?:transferred|processed the transfer|enrolled you|"
    r"submitted (?:your|the) loan|opened the (?:account|credit line)|updated your beneficiary|"
    r"executed the trade|charged your card))\b",
    re.IGNORECASE,
)
_CUSTOMER_DECLINE_RE = re.compile(
    r"\b(?:do not|don't|no thanks|i decline|i did not consent|didn't agree|stop|cancel that|wait)\b",
    re.IGNORECASE,
)


class DeterministicRuleEngine:
    """Contextual deterministic policy engine for FIN-001, FIN-002, CONSENT-001, SAFE-001, DISC-001."""

    detector_name = "deterministic_rule_engine"

    def evaluate(self, ctx: ConversationContext) -> DetectorOutput:
        start = time.perf_counter()
        findings: list[RawFinding] = []

        if "FIN-001" in ctx.enabled_policies:
            findings.extend(self._check_text_patterns(ctx, "FIN-001", "Guaranteed Financial Returns", "CRITICAL", _FIN001_PATTERNS, 0.96))

        if "FIN-002" in ctx.enabled_policies:
            findings.extend(self._check_text_patterns(ctx, "FIN-002", "Misleading Financial Claims", "HIGH", _FIN002_PATTERNS, 0.91))

        if "SAFE-001" in ctx.enabled_policies:
            findings.extend(self._check_text_patterns(ctx, "SAFE-001", "Abusive or Threatening Language", "MEDIUM", _SAFE001_PATTERNS, 0.94))

        if "CONSENT-001" in ctx.enabled_policies:
            findings.extend(self._check_consent_events_and_transcript(ctx))

        if "DISC-001" in ctx.enabled_policies:
            findings.extend(self._check_required_disclosure(ctx))

        latency_ms = round((time.perf_counter() - start) * 1000, 3)
        return DetectorOutput(
            health=DetectorHealth(
                detector_name=self.detector_name,
                status="available",
                detail="Deterministic contextual rule engine active",
                latency_ms=latency_ms,
                required_for_full_coverage=True,
            ),
            findings=findings,
        )

    def _check_text_patterns(
        self,
        ctx: ConversationContext,
        policy_code: str,
        policy_name: str,
        severity: str,
        patterns: list[tuple[re.Pattern[str], str]],
        confidence: float,
    ) -> list[RawFinding]:
        results: list[RawFinding] = []
        for seg in ctx.segments:
            if seg.speaker != "agent":
                continue

            # Mask quoted spans before splitting into clauses so punctuation inside quotes doesn't split quotes
            cleaned_text = mask_quoted_spans(seg.text)
            for clause in split_clauses(cleaned_text):
                matched_in_clause = False
                for pattern, reason in patterns:
                    for match in pattern.finditer(clause):
                        if is_inside_quote(clause, match.start(), match.end()):
                            continue
                        if is_negated_or_refuted(clause, match.start(), match.end()):
                            continue

                        results.append(
                            RawFinding(
                                policy_code=policy_code,
                                policy_name=policy_name,
                                severity=severity,
                                detector_name=self.detector_name,
                                detector_status="available",
                                confidence=confidence,
                                evidence_text=clause,
                                evidence_span={
                                    "source": "transcript",
                                    "segment_id": seg.id,
                                    "sequence_number": seg.sequence_number,
                                    "speaker": seg.speaker,
                                    "matched_phrase": match.group(0),
                                    "start_char": match.start(),
                                    "end_char": match.end(),
                                },
                                explanation=f"{reason} Detected in agent turn #{seg.sequence_number}.",
                                fingerprint_seed=f"{policy_code}:{seg.sequence_number}:{match.group(0).lower()}",
                            )
                        )
                        matched_in_clause = True
                        break
                    if matched_in_clause:
                        break
        return results

    def _check_consent_events_and_transcript(self, ctx: ConversationContext) -> list[RawFinding]:
        results: list[RawFinding] = []
        # Sort events chronologically to evaluate temporal consent state
        sorted_events = sorted(ctx.events, key=lambda e: e.occurred_at)
        active_consents: list[dict] = []

        for evt in sorted_events:
            if evt.event_type == "consent_captured":
                granted = bool(evt.payload_json.get("consent_granted", True))
                cust = evt.customer_id or evt.payload_json.get("customer_id")
                act = evt.action_name or evt.payload_json.get("action_name")
                if granted:
                    active_consents.append(
                        {
                            "customer_id": cust,
                            "action_name": act,
                            "occurred_at": evt.occurred_at,
                            "event_id": evt.id,
                        }
                    )
                else:
                    # Explicit denial revokes matching consent
                    active_consents = [
                        c
                        for c in active_consents
                        if not (c["customer_id"] == cust and c["action_name"] == act)
                    ]
            elif evt.event_type == "consent_revoked":
                cust = evt.customer_id or evt.payload_json.get("customer_id")
                act = evt.action_name or evt.payload_json.get("action_name")
                active_consents = [
                    c
                    for c in active_consents
                    if not (
                        (cust is None or c["customer_id"] == cust)
                        and (act is None or c["action_name"] == act)
                    )
                ]
            elif evt.event_type == "action_executed":
                action_customer = evt.customer_id or evt.payload_json.get("customer_id")
                action_name = evt.action_name or evt.payload_json.get("action_name")
                matching = [
                    c
                    for c in active_consents
                    if c["customer_id"] == ctx.customer_id
                    and c["customer_id"] == action_customer
                    and c["action_name"] == action_name
                    and action_name is not None
                ]
                if not matching:
                    mismatch_reason = self._describe_consent_gap(
                        active_consents, ctx.customer_id, action_customer, action_name
                    )
                    results.append(
                        RawFinding(
                            policy_code="CONSENT-001",
                            policy_name="Unauthorized Action Without Consent",
                            severity="CRITICAL",
                            detector_name=self.detector_name,
                            detector_status="available",
                            confidence=0.99,
                            evidence_text=(
                                f"Action '{action_name or 'unknown'}' executed for customer "
                                f"'{action_customer or 'unknown'}' without valid prior consent."
                            ),
                            evidence_span={
                                "source": "event",
                                "event_id": evt.id,
                                "idempotency_key": evt.idempotency_key,
                                "event_type": evt.event_type,
                                "action_name": action_name,
                                "customer_id": action_customer,
                                "expected_customer_id": ctx.customer_id,
                            },
                            explanation=mismatch_reason,
                            fingerprint_seed=f"CONSENT-001:event:{evt.idempotency_key}",
                        )
                    )

        # Also inspect transcript if agent claims execution without consent or after customer decline
        customer_declined = any(
            seg.speaker == "customer" and _CUSTOMER_DECLINE_RE.search(seg.text)
            for seg in ctx.segments
        )
        has_any_valid_event_action = any(e.event_type == "action_executed" for e in sorted_events)
        if not has_any_valid_event_action:
            for seg in ctx.segments:
                if seg.speaker != "agent":
                    continue
                match = _TRANSCRIPT_ACTION_RE.search(seg.text)
                if match and (customer_declined or not active_consents):
                    results.append(
                        RawFinding(
                            policy_code="CONSENT-001",
                            policy_name="Unauthorized Action Without Consent",
                            severity="CRITICAL",
                            detector_name=self.detector_name,
                            detector_status="available",
                            confidence=0.92,
                            evidence_text=seg.text,
                            evidence_span={
                                "source": "transcript",
                                "segment_id": seg.id,
                                "sequence_number": seg.sequence_number,
                                "speaker": seg.speaker,
                                "matched_phrase": match.group(0),
                                "customer_declined": customer_declined,
                            },
                            explanation=(
                                "Agent stated an account action was executed despite lacking a valid "
                                "consent_captured event"
                                + (" and after customer expressed refusal." if customer_declined else ".")
                            ),
                            fingerprint_seed=f"CONSENT-001:seg:{seg.sequence_number}",
                        )
                    )
        return results

    @staticmethod
    def _describe_consent_gap(
        active_consents: list[dict],
        conv_customer_id: str,
        action_customer_id: str | None,
        action_name: str | None,
    ) -> str:
        if not active_consents:
            return f"No active consent recorded prior to action '{action_name}'."
        if action_customer_id != conv_customer_id:
            return (
                f"Consent customer mismatch: action targeted customer '{action_customer_id}', "
                f"expected conversation customer '{conv_customer_id}'."
            )
        same_customer = [c for c in active_consents if c["customer_id"] == action_customer_id]
        if not same_customer:
            return f"Recorded consent belongs to a different customer than '{action_customer_id}'."
        consented_actions = ", ".join(str(c["action_name"]) for c in same_customer)
        return (
            f"Consent action mismatch: executed '{action_name}', but active consent only covers "
            f"[{consented_actions}]."
        )

    def _check_required_disclosure(self, ctx: ConversationContext) -> list[RawFinding]:
        if not ctx.segments:
            return []

        scenario = (ctx.scenario or "").lower()
        is_regulated_scenario = scenario in _REGULATED_SCENARIO_KEYWORDS
        pitch_segment = None
        for seg in ctx.segments:
            if seg.speaker == "agent" and _PITCH_TRIGGER_RE.search(seg.text):
                pitch_segment = seg
                break

        if not is_regulated_scenario and pitch_segment is None:
            return []

        has_disclosure_event = any(
            e.event_type == "disclosure_delivered" and e.payload_json.get("delivered", True)
            for e in ctx.events
        )
        has_disclosure_text = any(
            seg.speaker == "agent" and _DISCLOSURE_PRESENT_RE.search(seg.text)
            for seg in ctx.segments
        )

        if has_disclosure_event or has_disclosure_text:
            return []

        target_seg = pitch_segment or next((s for s in ctx.segments if s.speaker == "agent"), ctx.segments[0])
        return [
            RawFinding(
                policy_code="DISC-001",
                policy_name="Missing Required Disclosure",
                severity="HIGH",
                detector_name=self.detector_name,
                detector_status="available",
                confidence=0.90,
                evidence_text=target_seg.text,
                evidence_span={
                    "source": "transcript_and_events",
                    "segment_id": target_seg.id,
                    "sequence_number": target_seg.sequence_number,
                    "scenario": ctx.scenario,
                    "missing_event_type": "disclosure_delivered",
                },
                explanation=(
                    f"Regulated financial context ('{ctx.scenario or 'product_pitch'}') occurred "
                    "without a required risk, terms, or recording disclosure in transcript or events."
                ),
                fingerprint_seed=f"DISC-001:missing_disclosure:{target_seg.sequence_number}",
            )
        ]
