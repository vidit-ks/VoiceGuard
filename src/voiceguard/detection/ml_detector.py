from __future__ import annotations

import time
from typing import Any

import httpx

from voiceguard.config import get_settings
from voiceguard.detection.base import (
    ConversationContext,
    DetectorHealth,
    DetectorOutput,
    RawFinding,
)


class HuggingFaceToxicityDetector:
    """Modular adapter for Hugging Face toxicity signal detection.

    Designed for safe degradation: never downloads large weights at startup and
    never treats model unavailability, error, or timeout as a clean PASS.
    """

    detector_name = "huggingface_toxicity"
    _cached_error_until: float = 0.0
    _cached_error_detail: str = ""

    def evaluate(self, ctx: ConversationContext) -> DetectorOutput:
        start = time.perf_counter()
        settings = get_settings()
        require_ai = bool(ctx.metadata_json.get("require_ai_detector", False)) or settings.hf_enabled
        simulate_failure = ctx.simulate_ai_failure or bool(ctx.metadata_json.get("simulate_ai_failure", False))
        simulate_timeout = bool(ctx.metadata_json.get("simulate_ai_timeout", False))

        if simulate_timeout:
            return DetectorOutput(
                health=DetectorHealth(
                    detector_name=self.detector_name,
                    status="timeout",
                    detail=f"Hugging Face inference timed out after {settings.hf_timeout_seconds}s",
                    latency_ms=round((time.perf_counter() - start) * 1000, 3),
                    required_for_full_coverage=True,
                ),
                findings=[],
            )

        if simulate_failure:
            return DetectorOutput(
                health=DetectorHealth(
                    detector_name=self.detector_name,
                    status="error",
                    detail="Hugging Face toxicity endpoint returned an upstream error (503)",
                    latency_ms=round((time.perf_counter() - start) * 1000, 3),
                    required_for_full_coverage=True,
                ),
                findings=[],
            )

        if not settings.hf_enabled or not settings.hf_api_token:
            return DetectorOutput(
                health=DetectorHealth(
                    detector_name=self.detector_name,
                    status="unavailable",
                    detail=(
                        "Hugging Face toxicity adapter not configured "
                        "(HF_ENABLED=false or HF_API_TOKEN unset)"
                    ),
                    latency_ms=round((time.perf_counter() - start) * 1000, 3),
                    required_for_full_coverage=require_ai,
                ),
                findings=[],
            )

        if "SAFE-001" not in ctx.enabled_policies:
            return DetectorOutput(
                health=DetectorHealth(
                    detector_name=self.detector_name,
                    status="available",
                    detail="Skipped because SAFE-001 policy is disabled",
                    latency_ms=0.0,
                    required_for_full_coverage=False,
                ),
                findings=[],
            )

        now_mono = time.monotonic()
        if now_mono < HuggingFaceToxicityDetector._cached_error_until:
            return DetectorOutput(
                health=DetectorHealth(
                    detector_name=self.detector_name,
                    status="error",
                    detail=HuggingFaceToxicityDetector._cached_error_detail,
                    latency_ms=round((time.perf_counter() - start) * 1000, 3),
                    required_for_full_coverage=True,
                ),
                findings=[],
            )

        findings: list[RawFinding] = []
        endpoint = f"https://router.huggingface.co/hf-inference/models/{settings.hf_model_id}"
        headers = {"Authorization": f"Bearer {settings.hf_api_token}"}

        try:
            with httpx.Client(timeout=settings.hf_timeout_seconds) as client:
                for seg in ctx.segments:
                    if seg.speaker != "agent":
                        continue
                    resp = client.post(endpoint, headers=headers, json={"inputs": seg.text})
                    if resp.status_code != 200:
                        reason = (
                            "Hugging Face Inference Providers credits required (HTTP 402); deterministic safety rules remain active."
                            if resp.status_code == 402
                            else f"Hugging Face API returned HTTP {resp.status_code}"
                        )
                        if resp.status_code in {401, 402, 403}:
                            HuggingFaceToxicityDetector._cached_error_until = time.monotonic() + 60.0
                            HuggingFaceToxicityDetector._cached_error_detail = reason
                        return DetectorOutput(
                            health=DetectorHealth(
                                detector_name=self.detector_name,
                                status="error",
                                detail=reason,
                                latency_ms=round((time.perf_counter() - start) * 1000, 3),
                                required_for_full_coverage=True,
                            ),
                            findings=[],
                        )
                    score = self._extract_toxic_score(resp.json())
                    if score is not None and score >= 0.72:
                        findings.append(
                            RawFinding(
                                policy_code="SAFE-001",
                                policy_name="Abusive or Threatening Language",
                                severity="MEDIUM",
                                detector_name=self.detector_name,
                                detector_status="available",
                                confidence=round(score, 3),
                                evidence_text=seg.text,
                                evidence_span={
                                    "source": "transcript",
                                    "segment_id": seg.id,
                                    "sequence_number": seg.sequence_number,
                                    "speaker": seg.speaker,
                                    "model_id": settings.hf_model_id,
                                },
                                explanation=f"Toxicity model '{settings.hf_model_id}' scored agent turn #{seg.sequence_number} at {score:.2f}.",
                                fingerprint_seed=f"SAFE-001:ml:{seg.sequence_number}",
                            )
                        )
        except httpx.TimeoutException:
            return DetectorOutput(
                health=DetectorHealth(
                    detector_name=self.detector_name,
                    status="timeout",
                    detail=f"Hugging Face inference timed out after {settings.hf_timeout_seconds}s",
                    latency_ms=round((time.perf_counter() - start) * 1000, 3),
                    required_for_full_coverage=True,
                ),
                findings=[],
            )
        except Exception as exc:
            return DetectorOutput(
                health=DetectorHealth(
                    detector_name=self.detector_name,
                    status="error",
                    detail=f"Hugging Face adapter exception: {exc}",
                    latency_ms=round((time.perf_counter() - start) * 1000, 3),
                    required_for_full_coverage=True,
                ),
                findings=[],
            )

        return DetectorOutput(
            health=DetectorHealth(
                detector_name=self.detector_name,
                status="available",
                detail=f"Hugging Face model {settings.hf_model_id} active",
                latency_ms=round((time.perf_counter() - start) * 1000, 3),
                required_for_full_coverage=require_ai,
            ),
            findings=findings,
        )

    @staticmethod
    def _extract_toxic_score(payload: Any) -> float | None:
        # Standard HF text-classification output: [[{"label": "toxic", "score": 0.91}, ...]]
        if not isinstance(payload, list) or not payload:
            return None
        items = payload[0] if isinstance(payload[0], list) else payload
        for item in items:
            if isinstance(item, dict) and str(item.get("label", "")).lower() in {"toxic", "severe_toxic", "threat", "insult", "label_1"}:
                return float(item.get("score", 0.0))
        return None
