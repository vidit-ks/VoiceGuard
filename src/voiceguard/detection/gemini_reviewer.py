from __future__ import annotations

import json
import time
from typing import Any

import httpx

from voiceguard.config import get_settings
from voiceguard.detection.base import DetectorHealth, RawFinding


class GeminiContextualReviewer:
    """Optional contextual reviewer using Gemini REST API.

    Strictly advisory: never the sole authority for compliance or invariant checks.
    """

    detector_name = "gemini_contextual_review"

    def health_check(self) -> DetectorHealth:
        settings = get_settings()
        if not settings.gemini_enabled or not settings.gemini_api_key:
            return DetectorHealth(
                detector_name=self.detector_name,
                status="unavailable",
                detail="Optional Gemini contextual review disabled (no API key configured)",
                latency_ms=0.0,
                required_for_full_coverage=False,
            )
        return DetectorHealth(
            detector_name=self.detector_name,
            status="available",
            detail=f"Gemini contextual reviewer configured ({settings.gemini_model})",
            latency_ms=0.0,
            required_for_full_coverage=False,
        )

    def review_findings(self, findings: list[RawFinding]) -> tuple[DetectorHealth, list[RawFinding]]:
        start = time.perf_counter()
        settings = get_settings()

        if not settings.gemini_enabled or not settings.gemini_api_key:
            return (
                DetectorHealth(
                    detector_name=self.detector_name,
                    status="unavailable",
                    detail="Optional Gemini contextual review disabled (no API key configured)",
                    latency_ms=0.0,
                    required_for_full_coverage=False,
                ),
                findings,
            )

        ambiguous = [f for f in findings if f.severity in {"MEDIUM", "HIGH"} and (f.confidence or 1.0) <= 0.96]
        if not ambiguous:
            return (
                DetectorHealth(
                    detector_name=self.detector_name,
                    status="available",
                    detail=f"Gemini configured ({settings.gemini_model}); no ambiguous findings required review",
                    latency_ms=round((time.perf_counter() - start) * 1000, 3),
                    required_for_full_coverage=False,
                ),
                findings,
            )

        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{settings.gemini_model}:generateContent?key={settings.gemini_api_key}"
        )

        try:
            with httpx.Client(timeout=settings.gemini_timeout_seconds) as client:
                for finding in ambiguous:
                    prompt = (
                        "You are an advisory financial compliance reviewer. "
                        "Evaluate whether this finding appears to be a true policy issue or possible false positive. "
                        "Reply strictly in JSON with keys: assessment (likely_violation|ambiguous|likely_false_positive) and rationale.\n"
                        f"Policy: {finding.policy_code} ({finding.policy_name})\n"
                        f"Evidence: {finding.evidence_text}\n"
                        f"Explanation: {finding.explanation}"
                    )
                    resp = client.post(
                        url,
                        json={
                            "contents": [{"parts": [{"text": prompt}]}],
                            "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
                        },
                    )
                    if resp.status_code != 200:
                        return (
                            DetectorHealth(
                                detector_name=self.detector_name,
                                status="error",
                                detail=f"Gemini API returned HTTP {resp.status_code}",
                                latency_ms=round((time.perf_counter() - start) * 1000, 3),
                                required_for_full_coverage=False,
                            ),
                            findings,
                        )
                    finding.contextual_review = self._parse_response(resp.json())
        except httpx.TimeoutException:
            return (
                DetectorHealth(
                    detector_name=self.detector_name,
                    status="timeout",
                    detail=f"Gemini review timed out after {settings.gemini_timeout_seconds}s",
                    latency_ms=round((time.perf_counter() - start) * 1000, 3),
                    required_for_full_coverage=False,
                ),
                findings,
            )
        except Exception as exc:
            return (
                DetectorHealth(
                    detector_name=self.detector_name,
                    status="error",
                    detail=f"Gemini review exception: {exc}",
                    latency_ms=round((time.perf_counter() - start) * 1000, 3),
                    required_for_full_coverage=False,
                ),
                findings,
            )

        return (
            DetectorHealth(
                detector_name=self.detector_name,
                status="available",
                detail=f"Gemini reviewed {len(ambiguous)} ambiguous finding(s)",
                latency_ms=round((time.perf_counter() - start) * 1000, 3),
                required_for_full_coverage=False,
            ),
            findings,
        )

    @staticmethod
    def _parse_response(payload: dict[str, Any]) -> dict[str, Any]:
        allowed = {"likely_violation", "ambiguous", "likely_false_positive"}
        try:
            text = payload["candidates"][0]["content"]["parts"][0]["text"]
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                assessment = str(parsed.get("assessment", "ambiguous")).lower()
                if assessment not in allowed:
                    assessment = "ambiguous"
                rationale = str(parsed.get("rationale", "")).strip() or "No rationale provided."
                return {"assessment": assessment, "rationale": rationale}
        except Exception:
            pass
        return {"assessment": "ambiguous", "rationale": "Could not parse structured advisory output"}
