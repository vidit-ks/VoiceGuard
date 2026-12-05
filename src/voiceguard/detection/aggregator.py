from __future__ import annotations

from dataclasses import dataclass

from voiceguard.detection.base import ConversationContext, DetectorHealth, RawFinding
from voiceguard.detection.gemini_reviewer import GeminiContextualReviewer
from voiceguard.detection.ml_detector import HuggingFaceToxicityDetector
from voiceguard.detection.pii_detector import PresidioPIIDetector, get_presidio_detector
from voiceguard.detection.rule_engine import DeterministicRuleEngine


@dataclass
class DetectionPipelineResult:
    findings: list[RawFinding]
    detector_health: dict[str, DetectorHealth]


class FindingAggregator:
    """Runs all detection adapters, deduplicates overlapping findings, and attaches advisory review."""

    def __init__(
        self,
        rule_engine: DeterministicRuleEngine | None = None,
        pii_detector: PresidioPIIDetector | None = None,
        ml_detector: HuggingFaceToxicityDetector | None = None,
        gemini_reviewer: GeminiContextualReviewer | None = None,
    ) -> None:
        self.rule_engine = rule_engine or DeterministicRuleEngine()
        self.pii_detector = pii_detector or get_presidio_detector()
        self.ml_detector = ml_detector or HuggingFaceToxicityDetector()
        self.gemini_reviewer = gemini_reviewer or GeminiContextualReviewer()

    def run(self, ctx: ConversationContext) -> DetectionPipelineResult:
        outputs = [
            self.rule_engine.evaluate(ctx),
            self.pii_detector.evaluate(ctx),
            self.ml_detector.evaluate(ctx),
        ]

        health_map: dict[str, DetectorHealth] = {}
        merged: list[RawFinding] = []
        seen_seeds: set[str] = set()

        for output in outputs:
            health_map[output.health.detector_name] = output.health
            for finding in output.findings:
                if finding.fingerprint_seed in seen_seeds:
                    continue
                seen_seeds.add(finding.fingerprint_seed)
                merged.append(finding)

        review_health, reviewed = self.gemini_reviewer.review_findings(merged)
        health_map[review_health.detector_name] = review_health

        return DetectionPipelineResult(findings=reviewed, detector_health=health_map)
