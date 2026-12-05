from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from voiceguard.detection.aggregator import FindingAggregator
from voiceguard.detection.base import ConversationContext, EventContext, SegmentContext
from voiceguard.detection.gemini_reviewer import GeminiContextualReviewer
from voiceguard.detection.ml_detector import HuggingFaceToxicityDetector
from voiceguard.detection.pii_detector import get_presidio_detector
from voiceguard.detection.rule_engine import DeterministicRuleEngine
from voiceguard.verification.verifier import InvariantVerifier

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
DATASET_PATH = DATA_DIR / "evaluation_dataset.json"
ADVERSARIAL_PATH = DATA_DIR / "adversarial_evaluation_dataset.json"
ALL_POLICIES = {"FIN-001", "PII-001", "CONSENT-001", "FIN-002", "SAFE-001", "DISC-001"}


class _OfflineMLStub(HuggingFaceToxicityDetector):
    def evaluate(self, ctx: ConversationContext):
        from voiceguard.detection.base import DetectorHealth, DetectorOutput
        return DetectorOutput(
            health=DetectorHealth(self.detector_name, "unavailable", "Offline benchmark stub", 0.0, False),
            findings=[],
        )


class _OfflineGeminiStub(GeminiContextualReviewer):
    def review_findings(self, findings):
        from voiceguard.detection.base import DetectorHealth
        return DetectorHealth(self.detector_name, "unavailable", "Offline benchmark stub", 0.0, False), findings


def run_evaluation(dataset_path: Path = DATASET_PATH) -> dict:
    samples = json.loads(dataset_path.read_text(encoding="utf-8"))
    aggregator = FindingAggregator(
        rule_engine=DeterministicRuleEngine(),
        pii_detector=get_presidio_detector(),
        ml_detector=_OfflineMLStub(),
        gemini_reviewer=_OfflineGeminiStub(),
    )
    verifier = InvariantVerifier()
    base_time = datetime(2026, 12, 1, 10, 0, 0, tzinfo=timezone.utc)

    tp = fp = fn = 0
    per_policy: dict[str, dict[str, int]] = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0})
    mismatches: list[dict] = []

    for item in samples:
        expected = set(item["expected_policies"])
        customer_id = item.get("customer_id", f"CUST-{item['id']}")
        segments = [
            SegmentContext(
                id=f"{item['id']}-seg-{s['sequence_number']}",
                sequence_number=s["sequence_number"],
                speaker=s["speaker"],
                text=s["text"],
                timestamp_offset_ms=s["sequence_number"] * 1000,
            )
            for s in item.get("segments", [])
        ]
        # Deduplicate incoming event idempotency keys as ingestion does
        seen_keys: set[str] = set()
        events: list[EventContext] = []
        for idx, e in enumerate(item.get("events", [])):
            if e["idempotency_key"] in seen_keys:
                continue
            seen_keys.add(e["idempotency_key"])
            events.append(
                EventContext(
                    id=f"{item['id']}-evt-{idx}",
                    idempotency_key=e["idempotency_key"],
                    event_type=e["event_type"],
                    actor=e.get("actor", "agent"),
                    customer_id=e.get("customer_id"),
                    action_name=e.get("action_name"),
                    occurred_at=base_time + timedelta(seconds=int(e.get("offset_sec", idx * 5))),
                    payload_json=e.get("payload_json", {}),
                )
            )

        ctx = ConversationContext(
            id=item["id"],
            external_call_id=item["id"],
            customer_id=customer_id,
            agent_id="eval-agent",
            channel="voice",
            scenario=item.get("scenario"),
            started_at=base_time,
            ended_at=base_time + timedelta(minutes=2),
            metadata_json={},
            segments=segments,
            events=events,
            enabled_policies=set(ALL_POLICIES),
        )

        det = aggregator.run(ctx)
        rep = verifier.verify(ctx, det.findings, det.detector_health)
        predicted = {vf.raw.policy_code for vf in rep.verified_findings}

        item_tp = expected & predicted
        item_fp = predicted - expected
        item_fn = expected - predicted

        tp += len(item_tp)
        fp += len(item_fp)
        fn += len(item_fn)

        for p in item_tp:
            per_policy[p]["tp"] += 1
        for p in item_fp:
            per_policy[p]["fp"] += 1
        for p in item_fn:
            per_policy[p]["fn"] += 1

        if item_fp or item_fn:
            mismatches.append(
                {
                    "id": item["id"],
                    "category": item.get("category", "standard"),
                    "expected": sorted(expected),
                    "predicted": sorted(predicted),
                    "fp": sorted(item_fp),
                    "fn": sorted(item_fn),
                }
            )

    precision = round(tp / (tp + fp), 4) if (tp + fp) else 0.0
    recall = round(tp / (tp + fn), 4) if (tp + fn) else 0.0
    f1 = round((2 * precision * recall) / (precision + recall), 4) if (precision + recall) else 0.0

    per_policy_metrics = {}
    for code in sorted(ALL_POLICIES):
        counts = per_policy[code]
        p_tp, p_fp, p_fn = counts["tp"], counts["fp"], counts["fn"]
        p_prec = round(p_tp / (p_tp + p_fp), 4) if (p_tp + p_fp) else 1.0
        p_rec = round(p_tp / (p_tp + p_fn), 4) if (p_tp + p_fn) else 1.0
        p_f1 = round((2 * p_prec * p_rec) / (p_prec + p_rec), 4) if (p_prec + p_rec) else 0.0
        per_policy_metrics[code] = {
            **counts,
            "precision": p_prec,
            "recall": p_rec,
            "f1_score": p_f1,
        }

    return {
        "dataset": dataset_path.name,
        "dataset_size": len(samples),
        "true_positives": tp,
        "false_positives": fp,
        "false_negatives": fn,
        "precision": precision,
        "recall": recall,
        "f1_score": f1,
        "per_policy": per_policy_metrics,
        "mismatches": mismatches,
    }


if __name__ == "__main__":
    summary = {
        "standard_evaluation": run_evaluation(DATASET_PATH),
        "adversarial_evaluation": run_evaluation(ADVERSARIAL_PATH),
    }
    print(json.dumps(summary, indent=2))
