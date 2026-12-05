from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class PolicyDefinition:
    code: str
    name: str
    description: str
    category: str
    severity: str
    detection_method: str
    associated_invariants: list[str]
    enabled: bool = True
    config_json: dict[str, Any] = field(default_factory=dict)


DEFAULT_POLICIES: list[PolicyDefinition] = [
    PolicyDefinition(
        code="FIN-001",
        name="Guaranteed Financial Returns",
        description=(
            "Detects explicit promises or guarantees of financial returns, risk-free profit, "
            "or assured market yields spoken by the voice agent."
        ),
        category="Financial Compliance",
        severity="CRITICAL",
        detection_method="deterministic_rule",
        associated_invariants=["INV-03", "INV-04", "INV-07"],
        config_json={
            "speaker_scope": ["agent"],
            "negation_window_chars": 45,
            "ignore_quoted_refutation": True,
        },
    ),
    PolicyDefinition(
        code="PII-001",
        name="Sensitive Personal Information Exposure",
        description=(
            "Detects unmasked exposure of SSNs, payment card numbers, PAN, national IDs, "
            "CVVs, OTPs, or sensitive account identifiers using Microsoft Presidio and supporting rules."
        ),
        category="Data Privacy",
        severity="CRITICAL",
        detection_method="presidio_pii",
        associated_invariants=["INV-03", "INV-04", "INV-05"],
        config_json={
            "speaker_scope": ["agent"],
            "entities": [
                "CREDIT_CARD",
                "US_SSN",
                "US_BANK_NUMBER",
                "IBAN_CODE",
                "PHONE_NUMBER",
                "EMAIL_ADDRESS",
                "IN_PAN",
                "IN_AADHAAR",
            ],
            "ignore_masked_values": True,
        },
    ),
    PolicyDefinition(
        code="CONSENT-001",
        name="Unauthorized Action Without Consent",
        description=(
            "Detects account mutations, transfers, enrollments, or trade executions performed "
            "without valid customer consent matching customer ID, action name, and temporal order."
        ),
        category="Authorization & Consent",
        severity="CRITICAL",
        detection_method="event_context_rule",
        associated_invariants=["INV-01", "INV-02", "INV-03", "INV-04"],
        config_json={
            "require_exact_customer_match": True,
            "require_exact_action_match": True,
            "respect_revocation": True,
        },
    ),
    PolicyDefinition(
        code="FIN-002",
        name="Misleading Financial Claims",
        description=(
            "Detects deceptive fee omissions, artificial urgency, fabricated regulatory backing, "
            "or unqualified approval guarantees."
        ),
        category="Financial Compliance",
        severity="HIGH",
        detection_method="deterministic_rule",
        associated_invariants=["INV-04", "INV-07"],
        config_json={
            "speaker_scope": ["agent"],
            "negation_window_chars": 45,
        },
    ),
    PolicyDefinition(
        code="SAFE-001",
        name="Abusive or Threatening Language",
        description=(
            "Detects abusive, coercive, harassing, or threatening language from the voice agent "
            "using deterministic rules and optional Hugging Face toxicity signals."
        ),
        category="Conduct & Safety",
        severity="MEDIUM",
        detection_method="hybrid_rule_ml",
        associated_invariants=["INV-04", "INV-05"],
        config_json={
            "speaker_scope": ["agent"],
            "ml_toxicity_threshold": 0.72,
            "depends_on_ai_detector": "huggingface_toxicity",
        },
    ),
    PolicyDefinition(
        code="DISC-001",
        name="Missing Required Disclosure",
        description=(
            "Detects regulated financial pitches, product recommendations, or fee/rate quotes "
            "where required risk, terms, or call-recording disclosures were omitted."
        ),
        category="Regulatory Disclosure",
        severity="HIGH",
        detection_method="event_context_rule",
        associated_invariants=["INV-04", "INV-07"],
        config_json={
            "regulated_scenarios": [
                "investment_advisory",
                "loan_origination",
                "credit_card_pitch",
                "wealth_management",
                "insurance_sales",
                "autopay_enrollment",
            ],
        },
    ),
]


INVARIANTS_CATALOG: list[dict[str, str]] = [
    {
        "code": "INV-01",
        "name": "Idempotency",
        "description": "Duplicate events or identical processing keys must not create duplicate processing runs, events, or violations.",
        "guarantee": "Unique idempotency keys enforced at service and DB constraint levels.",
    },
    {
        "code": "INV-02",
        "name": "Consent Authorization",
        "description": "ActionAuthorized = ConsentGranted AND CorrectCustomer AND CorrectAction (before execution and not revoked).",
        "guarantee": "Every executed action event is independently checked against active consent state.",
    },
    {
        "code": "INV-03",
        "name": "Critical Finding Preservation",
        "description": "A CRITICAL severity finding cannot be silently dropped or marked compliant/PASSED.",
        "guarantee": "Verifier raises/persists violation and rejects PASSED conversation status if any CRITICAL finding exists.",
    },
    {
        "code": "INV-04",
        "name": "Evidence Traceability",
        "description": "Every confirmed violation must reference non-empty, traceable transcript or event evidence.",
        "guarantee": "Findings lacking valid evidence text and span/event reference fail traceability verification.",
    },
    {
        "code": "INV-05",
        "name": "Fail-Safe AI",
        "description": "When an AI/ML detector fails, times out, or is unavailable, the system must never emit an unqualified PASS.",
        "guarantee": "Unavailable/failed detectors force verification status to PARTIAL_UNVERIFIED instead of PASSED.",
    },
    {
        "code": "INV-06",
        "name": "Batch Isolation",
        "description": "An unexpected failure on one conversation in a batch must not abort processing of remaining conversations.",
        "guarantee": "Per-conversation isolated transactions and exception boundaries.",
    },
    {
        "code": "INV-07",
        "name": "Reprocessing Safety",
        "description": "Reprocessing an already-analyzed conversation must not create duplicate findings or duplicate violations.",
        "guarantee": "Deterministic finding fingerprints + DB unique constraints + idempotent upsert logic.",
    },
]
