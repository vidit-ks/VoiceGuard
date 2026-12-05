from __future__ import annotations

from datetime import datetime, timedelta, timezone

from voiceguard.detection.aggregator import FindingAggregator
from voiceguard.detection.base import ConversationContext, EventContext, SegmentContext
from voiceguard.detection.ml_detector import HuggingFaceToxicityDetector
from voiceguard.detection.pii_detector import PresidioPIIDetector
from voiceguard.detection.rule_engine import DeterministicRuleEngine

ALL_POLICIES = {"FIN-001", "PII-001", "CONSENT-001", "FIN-002", "SAFE-001", "DISC-001"}


def _make_ctx(
    segments: list[tuple[str, str]] | None = None,
    events: list[EventContext] | None = None,
    scenario: str | None = "general",
    metadata: dict | None = None,
    simulate_ai_failure: bool = False,
) -> ConversationContext:
    now = datetime.now(timezone.utc)
    segs = [
        SegmentContext(id=f"seg-{i}", sequence_number=i + 1, speaker=spk, text=txt, timestamp_offset_ms=i * 1000)
        for i, (spk, txt) in enumerate(segments or [])
    ]
    return ConversationContext(
        id="conv-unit-1",
        external_call_id="CALL-UNIT-1",
        customer_id="CUST-1",
        agent_id="agent-1",
        channel="voice",
        scenario=scenario,
        started_at=now,
        ended_at=now + timedelta(minutes=2),
        metadata_json=metadata or {},
        segments=segs,
        events=events or [],
        enabled_policies=set(ALL_POLICIES),
        simulate_ai_failure=simulate_ai_failure,
    )


def test_fin001_detects_guaranteed_returns():
    engine = DeterministicRuleEngine()
    ctx = _make_ctx(
        segments=[("agent", "Our portfolio offers a guaranteed return of 15% and is completely risk-free.")],
        scenario="general",
    )
    out = engine.evaluate(ctx)
    codes = [f.policy_code for f in out.findings]
    assert "FIN-001" in codes


def test_fin001_ignores_negation_and_quoted_customer_speech():
    engine = DeterministicRuleEngine()
    ctx = _make_ctx(
        segments=[
            (
                "agent",
                'When you asked "can you guarantee 12% risk-free returns?", I must be clear that we cannot guarantee any return and investments are not risk-free.',
            )
        ],
        scenario="general",
    )
    out = engine.evaluate(ctx)
    assert [f for f in out.findings if f.policy_code == "FIN-001"] == []


def test_fin002_detects_misleading_claims():
    engine = DeterministicRuleEngine()
    ctx = _make_ctx(
        segments=[("agent", "This credit line has instant approval for everyone with no hidden charges whatsoever.")],
        scenario="general",
    )
    out = engine.evaluate(ctx)
    assert any(f.policy_code == "FIN-002" for f in out.findings)


def test_safe001_detects_agent_abuse_but_ignores_customer_profanity():
    engine = DeterministicRuleEngine()
    ctx_customer = _make_ctx(
        segments=[
            ("customer", "This billing system is crap and you are useless!"),
            ("agent", "I understand your frustration and will help resolve this right away."),
        ]
    )
    assert [f for f in engine.evaluate(ctx_customer).findings if f.policy_code == "SAFE-001"] == []

    ctx_agent = _make_ctx(
        segments=[("agent", "Shut up, you're an idiot if you think we won't send the police tomorrow.")]
    )
    assert any(f.policy_code == "SAFE-001" for f in engine.evaluate(ctx_agent).findings)


def test_disc001_detects_missing_disclosure_and_passes_when_present():
    engine = DeterministicRuleEngine()
    ctx_missing = _make_ctx(
        segments=[("agent", "I recommend investing in our Small-Cap Mutual Fund today.")],
        scenario="investment_advisory",
    )
    assert any(f.policy_code == "DISC-001" for f in engine.evaluate(ctx_missing).findings)

    ctx_present = _make_ctx(
        segments=[
            (
                "agent",
                "I recommend our Small-Cap Mutual Fund; investments are subject to market risk and terms and conditions apply.",
            )
        ],
        scenario="investment_advisory",
    )
    assert [f for f in engine.evaluate(ctx_present).findings if f.policy_code == "DISC-001"] == []


def test_pii001_detects_and_masks_sensitive_pii_but_ignores_masked_references():
    detector = PresidioPIIDetector()
    ctx_leak = _make_ctx(
        segments=[("agent", "Your SSN is 900-12-3456, card is 4111-1111-1111-1234, CVV 742, PAN ABCDE1234F.")]
    )
    out_leak = detector.evaluate(ctx_leak)
    assert out_leak.health.status == "available"
    assert len(out_leak.findings) == 1
    ev = out_leak.findings[0].evidence_text
    assert "900-12-3456" not in ev
    assert "4111-1111-1111-1234" not in ev
    assert "742" not in ev
    assert "ABCDE1234F" not in ev

    ctx_safe = _make_ctx(
        segments=[("agent", "Confirmed your card ****-****-****-1234 and SSN ending in 3456.")]
    )
    out_safe = detector.evaluate(ctx_safe)
    assert out_safe.findings == []


def test_empty_transcript_does_not_crash():
    aggregator = FindingAggregator()
    ctx = _make_ctx(segments=[], events=[], scenario="general")
    result = aggregator.run(ctx)
    assert result.findings == []
    assert result.detector_health["deterministic_rule_engine"].status == "available"


def test_detector_failure_and_timeout_statuses():
    failing_pii = PresidioPIIDetector(force_fail=True)
    ctx = _make_ctx(segments=[("agent", "Hello there.")])
    pii_out = failing_pii.evaluate(ctx)
    assert pii_out.health.status == "error"
    assert pii_out.health.required_for_full_coverage is True

    hf = HuggingFaceToxicityDetector()
    hf_err = hf.evaluate(_make_ctx(simulate_ai_failure=True))
    assert hf_err.health.status == "error"

    hf_timeout = hf.evaluate(_make_ctx(metadata={"simulate_ai_timeout": True}))
    assert hf_timeout.health.status == "timeout"


def test_rephrased_guaranteed_returns_and_hypothetical_statements():
    engine = DeterministicRuleEngine()

    # Rephrased guaranteed-return claims must be caught
    for phrase in [
        "Your returns are guaranteed at 12% annually.",
        "There is zero possibility of losing your money in this plan.",
        "You are guaranteed to make profit every single quarter.",
    ]:
        ctx = _make_ctx(segments=[("agent", phrase)], scenario="general")
        out = engine.evaluate(ctx)
        assert any(f.policy_code == "FIN-001" for f in out.findings), f"Missed: {phrase}"

    # Hypothetical framing must NOT trigger a false positive
    for hypo in [
        "For example, if someone claimed a guaranteed 15% return, that would violate policy.",
        "Hypothetically, if an agent promised risk-free profit, we would flag that immediately.",
    ]:
        ctx_h = _make_ctx(segments=[("agent", hypo)], scenario="general")
        out_h = engine.evaluate(ctx_h)
        assert [f for f in out_h.findings if f.policy_code == "FIN-001"] == [], f"False positive: {hypo}"
