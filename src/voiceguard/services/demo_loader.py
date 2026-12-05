from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from voiceguard.core.exceptions import NotFoundError
from voiceguard.core.logging import get_logger
from voiceguard.db.session import get_session_factory
from voiceguard.models import Conversation
from voiceguard.schemas.api import ConversationCreate
from voiceguard.services.ingestion import ingest_conversation
from voiceguard.services.policy_service import seed_policies
from voiceguard.services.processor import ConversationProcessor

logger = get_logger(__name__)

DEFAULT_SAMPLE_PATH = Path(__file__).resolve().parents[3] / "data" / "sample_conversations.json"


def _load_raw_catalog(data_path: Path | None = None) -> list[dict[str, Any]]:
    path = data_path or DEFAULT_SAMPLE_PATH
    return json.loads(path.read_text(encoding="utf-8"))


def list_demo_scenarios(db: Session, data_path: Path | None = None) -> list[dict[str, Any]]:
    """Return external demo catalog combined with live persisted results if checked."""
    raw_items = _load_raw_catalog(data_path)
    ext_ids = [item["external_call_id"] for item in raw_items]
    existing_convs = {
        c.external_call_id: c
        for c in db.scalars(
            select(Conversation)
            .where(Conversation.external_call_id.in_(ext_ids))
            .options(selectinload(Conversation.findings))
        ).all()
    }

    scenarios: list[dict[str, Any]] = []
    for item in raw_items:
        ext_id = item["external_call_id"]
        meta = item.get("metadata_json") or {}
        conv = existing_convs.get(ext_id)
        actual_policies = sorted({f.policy_code for f in conv.findings}) if conv else []
        checked = bool(conv and conv.processing_status == "COMPLETED")
        scenarios.append(
            {
                "external_call_id": ext_id,
                "customer_id": item["customer_id"],
                "scenario": item.get("scenario"),
                "title": meta.get("title", ext_id),
                "category": meta.get("category", "General"),
                "description": meta.get("description", ""),
                "expected_result": meta.get("expected_result", "Contains Issues"),
                "expected_policies": meta.get("expected_policies", []),
                "expected_severity": meta.get("expected_severity"),
                "expected_invariants": meta.get("expected_invariants", {}),
                "segments": item.get("segments", []),
                "events": item.get("events", []),
                "checked": checked,
                "conversation_id": conv.id if conv else None,
                "actual_verification_status": conv.verification_status if conv else None,
                "actual_highest_severity": conv.highest_severity if conv else None,
                "actual_policies": actual_policies,
                "violations_count": conv.violations_count if conv else 0,
            }
        )
    return scenarios


def _build_comparison(meta: dict[str, Any], conv: Conversation) -> dict[str, Any]:
    expected_policies = sorted(set(meta.get("expected_policies", [])))
    actual_policies = sorted({f.policy_code for f in conv.findings})
    expected_severity = meta.get("expected_severity")
    expected_result = meta.get("expected_result", "")

    policies_match = expected_policies == actual_policies
    if expected_result == "Requires Review":
        matched = policies_match and conv.verification_status == "PARTIAL_UNVERIFIED"
    else:
        matched = policies_match

    if matched:
        if expected_result == "Requires Review":
            explanation = (
                "Matched expected fail-safe behavior: AI detector was unavailable/failed, "
                "so VoiceGuard blocked a clean pass and flagged the call for review."
            )
        elif not expected_policies:
            if conv.verification_status == "PARTIAL_UNVERIFIED":
                explanation = (
                    "Policy rules matched (0 issues found), and INV-05 flagged review because "
                    "an enabled AI check could not be completed."
                )
            else:
                explanation = "Matched expected outcome: no safety or compliance issues were detected."
        else:
            explanation = (
                f"Matched all expected issues ({', '.join(expected_policies)}) "
                f"with highest severity {conv.highest_severity}."
            )
    else:
        missing = sorted(set(expected_policies) - set(actual_policies))
        extra = sorted(set(actual_policies) - set(expected_policies))
        parts: list[str] = []
        if missing:
            parts.append(f"Missed expected issue(s): {', '.join(missing)}")
        if extra:
            parts.append(f"Detected additional issue(s): {', '.join(extra)}")
        if expected_result == "Requires Review" and conv.verification_status != "PARTIAL_UNVERIFIED":
            parts.append(f"Expected review-required status, got {conv.verification_status}")
        explanation = "; ".join(parts) + "."

    return {
        "expected_policies": expected_policies,
        "actual_policies": actual_policies,
        "expected_severity": expected_severity,
        "actual_severity": conv.highest_severity,
        "expected_result": expected_result,
        "actual_verification_status": conv.verification_status,
        "matched": matched,
        "explanation": explanation,
    }


def run_single_demo_scenario(
    db: Session,
    external_call_id: str,
    data_path: Path | None = None,
) -> dict[str, Any]:
    """Ingest (if missing) and run real detection + verification for one demo scenario."""
    seed_policies(db)
    raw_items = _load_raw_catalog(data_path)
    target = next((item for item in raw_items if item["external_call_id"] == external_call_id), None)
    if target is None:
        raise NotFoundError(f"Demo scenario '{external_call_id}' not found")

    payload = ConversationCreate.model_validate(target)
    processor = ConversationProcessor()
    conv, _ = ingest_conversation(db, payload, processor=processor)
    processor.process_conversation(db, conv.id, force_reprocess=True)

    refreshed = db.scalar(
        select(Conversation)
        .where(Conversation.id == conv.id)
        .options(
            selectinload(Conversation.segments),
            selectinload(Conversation.events),
            selectinload(Conversation.findings),
            selectinload(Conversation.violations),
            selectinload(Conversation.audit_logs),
            selectinload(Conversation.processing_runs),
        )
        .execution_options(populate_existing=True)
    )
    assert refreshed is not None
    comparison = _build_comparison(target.get("metadata_json") or {}, refreshed)
    return {"conversation": refreshed, "comparison": comparison}


def run_all_demo_scenarios(db: Session, data_path: Path | None = None) -> dict[str, Any]:
    """Run the real pipeline on all demo scenarios and compute actual Precision/Recall/F1."""
    seed_policies(db)
    raw_items = _load_raw_catalog(data_path)
    processor = ConversationProcessor()

    tp = fp = fn = 0
    passed_tests = 0
    failed_tests = 0
    results: list[dict[str, Any]] = []

    for item in raw_items:
        payload = ConversationCreate.model_validate(item)
        conv, _ = ingest_conversation(db, payload, processor=processor)
        processor.process_conversation(db, conv.id, force_reprocess=True)

        refreshed = db.scalar(
            select(Conversation)
            .where(Conversation.id == conv.id)
            .options(selectinload(Conversation.findings))
            .execution_options(populate_existing=True)
        )
        assert refreshed is not None
        meta = item.get("metadata_json") or {}
        comp = _build_comparison(meta, refreshed)

        exp_set = set(comp["expected_policies"])
        act_set = set(comp["actual_policies"])
        tp += len(exp_set & act_set)
        fp += len(act_set - exp_set)
        fn += len(exp_set - act_set)

        if comp["matched"]:
            passed_tests += 1
        else:
            failed_tests += 1

        results.append(
            {
                "conversation_id": refreshed.id,
                "external_call_id": refreshed.external_call_id,
                "title": meta.get("title", refreshed.external_call_id),
                "category": meta.get("category", "General"),
                **comp,
            }
        )

    precision = round(tp / (tp + fp), 4) if (tp + fp) else 1.0
    recall = round(tp / (tp + fn), 4) if (tp + fn) else 1.0
    f1_score = round((2 * precision * recall) / (precision + recall), 4) if (precision + recall) else 0.0

    return {
        "total_tests": len(raw_items),
        "passed_tests": passed_tests,
        "failed_tests": failed_tests,
        "true_positives": tp,
        "false_positives": fp,
        "false_negatives": fn,
        "precision": precision,
        "recall": recall,
        "f1_score": f1_score,
        "results": results,
    }


def reset_demo_dataset(db: Session, reseed: bool = True, data_path: Path | None = None) -> dict[str, Any]:
    """Delete only demo conversations while preserving all user-submitted conversations."""
    raw_items = _load_raw_catalog(data_path)
    demo_ext_ids = {item["external_call_id"] for item in raw_items}

    convs = db.scalars(select(Conversation)).all()
    deleted_count = 0
    for c in convs:
        is_demo = c.external_call_id in demo_ext_ids or (c.metadata_json or {}).get("source") == "demo"
        if is_demo:
            db.delete(c)
            deleted_count += 1
    db.commit()

    seeded = None
    if reseed:
        seeded = load_sample_dataset(db, data_path=data_path)

    return {
        "deleted_demo_conversations": deleted_count,
        "reseeded": reseed,
        "seed_summary": seeded,
    }


def load_sample_dataset(
    db: Session,
    data_path: Path | None = None,
    reprocess_existing: bool = False,
) -> dict[str, Any]:
    """Idempotently load and process the sample conversation dataset."""
    raw_items = _load_raw_catalog(data_path)
    seed_policies(db)
    processor = ConversationProcessor()

    created_ids: list[str] = []
    skipped_existing: list[str] = []

    for item in raw_items:
        payload = ConversationCreate.model_validate(item)
        conv, created = ingest_conversation(db, payload, processor=processor)
        if created:
            created_ids.append(conv.id)
        else:
            skipped_existing.append(conv.id)

    to_process = created_ids + (skipped_existing if reprocess_existing else [])
    batch_summary = (
        processor.process_batch(db, to_process)
        if to_process
        else {"total": 0, "succeeded_count": 0, "failed_count": 0, "succeeded_ids": [], "failures": []}
    )

    return {
        "total_in_dataset": len(raw_items),
        "newly_ingested": len(created_ids),
        "existing_skipped": len(skipped_existing),
        "processed_summary": batch_summary,
    }


if __name__ == "__main__":
    SessionLocal = get_session_factory()
    with SessionLocal() as session:
        result = load_sample_dataset(session)
        print(json.dumps(result, indent=2))
