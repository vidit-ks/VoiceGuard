from __future__ import annotations

from functools import lru_cache
import re
import time
from typing import Any

from voiceguard.config import get_settings
from voiceguard.core.logging import get_logger
from voiceguard.core.masking import mask_sensitive_text
from voiceguard.detection.base import (
    ConversationContext,
    DetectorHealth,
    DetectorOutput,
    RawFinding,
)

logger = get_logger(__name__)

# Patterns that should be ignored because the agent properly masked them
_MASKED_VALUE_RE = re.compile(r"(?:\*{2,}|x{3,}|\[MASKED|last\s+four\s+digits|ending\s+in\s+\d{4})", re.IGNORECASE)

# Supplementary deterministic rules for financial/auth secrets Presidio may miss
_SUPPLEMENTARY_PII: list[tuple[str, re.Pattern[str], float, str]] = [
    ("US_SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), 0.98, "Unmasked SSN detected in agent speech."),
    ("CREDIT_CARD", re.compile(r"(?<!\d)(?:\d{4}[-\s]?){3}\d{4}(?!\d)"), 0.97, "Unmasked 16-digit payment card detected in agent speech."),
    ("BANK_ACCOUNT_RAW", re.compile(r"\b(?:account|acct|routing)(?:\s+(?:number|no\.?|#))?\s*(?:is|:)?\s*\d{8,16}\b", re.IGNORECASE), 0.94, "Unmasked bank account or routing number spoken aloud."),
    ("IN_PAN", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"), 0.96, "Unmasked PAN identifier detected in agent speech."),
    ("IN_AADHAAR", re.compile(r"(?<!\d)\d{4}[\s-]?\d{4}[\s-]?\d{4}(?!\d)"), 0.92, "Unmasked 12-digit national ID detected in agent speech."),
    ("CARD_CVV_OR_PIN", re.compile(r"\b(?:cvv|cvc|security code|pin|otp)\s*(?:is|:)?\s*\d{3,6}\b", re.IGNORECASE), 0.97, "Sensitive authentication secret (CVV/PIN/OTP) spoken aloud."),
]


class PresidioPIIDetector:
    """Modular adapter wrapping Microsoft Presidio AnalyzerEngine + safe fallback rules."""

    detector_name = "presidio_pii_detector"

    def __init__(self, force_fail: bool = False) -> None:
        self._force_fail = force_fail
        self._analyzer: Any = None
        self._init_error: str | None = None
        self._initialized = False

    def _ensure_analyzer(self) -> tuple[bool, str]:
        if self._force_fail:
            return False, "Presidio analyzer forced unavailable"
        settings = get_settings()
        if not settings.presidio_enabled:
            return False, "Presidio disabled via configuration"
        if self._initialized and self._analyzer is not None:
            return True, "Presidio AnalyzerEngine ready"
        if self._init_error is not None:
            return False, self._init_error

        try:
            import spacy
            from presidio_analyzer import AnalyzerEngine
            from presidio_analyzer.nlp_engine import SpacyNlpEngine

            model_name = settings.presidio_spacy_model
            try:
                nlp = spacy.load(model_name)
                nlp_mode = f"spacy:{model_name}"
            except OSError:
                # Zero-download offline fallback using spaCy blank English pipeline
                nlp = spacy.blank("en")
                nlp_mode = "spacy:blank_en"

            class _ConfiguredSpacyNlpEngine(SpacyNlpEngine):
                def __init__(self, loaded_nlp: Any) -> None:
                    super().__init__(models=[{"lang_code": "en", "model_name": model_name}])
                    self._loaded_nlp = loaded_nlp

                def load(self) -> None:  # type: ignore[override]
                    self.nlp = {"en": self._loaded_nlp}

            nlp_engine = _ConfiguredSpacyNlpEngine(nlp)
            nlp_engine.load()
            self._analyzer = AnalyzerEngine(nlp_engine=nlp_engine, supported_languages=["en"])
            self._initialized = True
            return True, f"Presidio AnalyzerEngine active ({nlp_mode})"
        except Exception as exc:
            self._init_error = f"Presidio initialization error: {exc}"
            logger.warning(self._init_error)
            return False, self._init_error

    def health_check(self) -> DetectorHealth:
        start = time.perf_counter()
        ok, detail = self._ensure_analyzer()
        latency_ms = round((time.perf_counter() - start) * 1000, 3)
        status = "available" if ok else ("unavailable" if "disabled" in detail.lower() else "error")
        return DetectorHealth(
            detector_name=self.detector_name,
            status=status,  # type: ignore[arg-type]
            detail=detail,
            latency_ms=latency_ms,
            required_for_full_coverage=True,
        )

    def evaluate(self, ctx: ConversationContext) -> DetectorOutput:
        start = time.perf_counter()
        if "PII-001" not in ctx.enabled_policies:
            return DetectorOutput(
                health=DetectorHealth(
                    detector_name=self.detector_name,
                    status="available",
                    detail="Skipped because PII-001 policy is disabled",
                    latency_ms=0.0,
                    required_for_full_coverage=False,
                ),
                findings=[],
            )

        ok, detail = self._ensure_analyzer()
        findings: list[RawFinding] = []
        status = "available" if ok else ("unavailable" if "disabled" in detail.lower() else "error")

        if not ok:
            latency_ms = round((time.perf_counter() - start) * 1000, 3)
            return DetectorOutput(
                health=DetectorHealth(
                    detector_name=self.detector_name,
                    status=status,  # type: ignore[arg-type]
                    detail=detail,
                    latency_ms=latency_ms,
                    required_for_full_coverage=True,
                ),
                findings=[],
            )

        target_entities = [
            "CREDIT_CARD",
            "US_SSN",
            "US_BANK_NUMBER",
            "IBAN_CODE",
            "EMAIL_ADDRESS",
            "PHONE_NUMBER",
        ]

        for seg in ctx.segments:
            if seg.speaker != "agent":
                continue

            if _MASKED_VALUE_RE.search(seg.text) and not re.search(r"\b\d{3}-\d{2}-\d{4}\b|\b\d{13,16}\b", seg.text):
                continue

            detected_entities: list[tuple[str, int, int, float]] = []
            try:
                presidio_results = self._analyzer.analyze(
                    text=seg.text,
                    language="en",
                    entities=target_entities,
                    score_threshold=0.55,
                )
                for res in presidio_results:
                    snippet = seg.text[res.start : res.end]
                    if _MASKED_VALUE_RE.search(snippet):
                        continue
                    detected_entities.append((res.entity_type, res.start, res.end, round(float(res.score), 3)))
            except Exception as exc:
                latency_ms = round((time.perf_counter() - start) * 1000, 3)
                return DetectorOutput(
                    health=DetectorHealth(
                        detector_name=self.detector_name,
                        status="error",
                        detail=f"Presidio runtime failure: {exc}",
                        latency_ms=latency_ms,
                        required_for_full_coverage=True,
                    ),
                    findings=[],
                )

            # Supplement with deterministic regex checks for regional/auth secrets
            for entity_type, pattern, score, _ in _SUPPLEMENTARY_PII:
                for match in pattern.finditer(seg.text):
                    snippet = match.group(0)
                    if _MASKED_VALUE_RE.search(snippet):
                        continue
                    # Avoid duplicate span overlap
                    overlaps = any(
                        not (match.end() <= s or match.start() >= e)
                        for _, s, e, _ in detected_entities
                    )
                    if not overlaps:
                        detected_entities.append((entity_type, match.start(), match.end(), score))

            if detected_entities:
                entity_types = sorted({e[0] for e in detected_entities})
                max_conf = max(e[3] for e in detected_entities)
                masked_evidence = mask_sensitive_text(seg.text)
                findings.append(
                    RawFinding(
                        policy_code="PII-001",
                        policy_name="Sensitive Personal Information Exposure",
                        severity="CRITICAL",
                        detector_name=self.detector_name,
                        detector_status="available",
                        confidence=max_conf,
                        evidence_text=masked_evidence,
                        evidence_span={
                            "source": "transcript",
                            "segment_id": seg.id,
                            "sequence_number": seg.sequence_number,
                            "speaker": seg.speaker,
                            "entity_types": entity_types,
                            "entity_count": len(detected_entities),
                            "masked_in_storage": True,
                        },
                        explanation=(
                            f"Agent exposed sensitive PII ({', '.join(entity_types)}) "
                            f"in turn #{seg.sequence_number}. Raw value masked in evidence."
                        ),
                        fingerprint_seed=f"PII-001:{seg.sequence_number}:{'-'.join(entity_types)}",
                    )
                )

        latency_ms = round((time.perf_counter() - start) * 1000, 3)
        return DetectorOutput(
            health=DetectorHealth(
                detector_name=self.detector_name,
                status="available",
                detail=detail,
                latency_ms=latency_ms,
                required_for_full_coverage=True,
            ),
            findings=findings,
        )


@lru_cache(maxsize=1)
def get_presidio_detector() -> PresidioPIIDetector:
    """Return a shared PresidioPIIDetector instance so AnalyzerEngine is loaded once."""
    return PresidioPIIDetector()
