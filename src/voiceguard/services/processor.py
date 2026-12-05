from __future__ import annotations

import random
import time
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, selectinload

from voiceguard.core.exceptions import NotFoundError
from voiceguard.core.logging import get_logger
from voiceguard.core.masking import mask_sensitive_text
from voiceguard.db.base import utc_now
from voiceguard.detection.aggregator import FindingAggregator
from voiceguard.detection.base import ConversationContext, EventContext, SegmentContext
from voiceguard.models import (
    AuditLog,
    Conversation,
    Finding,
    ProcessingRun,
    Violation,
)
from voiceguard.services.policy_service import get_enabled_policy_codes
from voiceguard.verification.verifier import InvariantVerifier

logger = get_logger(__name__)


class ConversationProcessor:
    """Orchestrates Detection -> Verification -> Evidence/Audit persistence."""

    def __init__(
        self,
        aggregator: FindingAggregator | None = None,
        verifier: InvariantVerifier | None = None,
    ) -> None:
        self.aggregator = aggregator or FindingAggregator()
        self.verifier = verifier or InvariantVerifier()

    def process_conversation(
        self,
        db: Session,
        conversation_id: str,
        idempotency_key: str | None = None,
        force_reprocess: bool = False,
        queue_backend: str = "inline",
        simulate_ai_failure: bool = False,
        _attempt: int = 0,
    ) -> ProcessingRun:
        start = time.perf_counter()

        # INV-01: Idempotency check on processing key
        if idempotency_key and not force_reprocess:
            existing_run = db.scalar(
                select(ProcessingRun).where(ProcessingRun.idempotency_key == idempotency_key)
            )
            if existing_run is not None:
                db.add(
                    AuditLog(
                        conversation_id=existing_run.conversation_id,
                        event_action="DUPLICATE_EVENT_SKIPPED",
                        actor="system",
                        details_json={
                            "idempotency_key": idempotency_key,
                            "original_run_id": existing_run.id,
                            "invariant": "INV-01",
                        },
                    )
                )
                db.commit()
                return existing_run

        conv = db.scalar(
            select(Conversation)
            .where(Conversation.id == conversation_id)
            .options(
                selectinload(Conversation.segments),
                selectinload(Conversation.events),
                selectinload(Conversation.findings),
            )
            .execution_options(populate_existing=True)
        )
        if conv is None:
            raise NotFoundError(f"Conversation '{conversation_id}' not found")

        # Keep read-only detection/verification lock-free before opening write operations
        enabled_policies = get_enabled_policy_codes(db)

        ctx = ConversationContext(
            id=conv.id,
            external_call_id=conv.external_call_id,
            customer_id=conv.customer_id,
            agent_id=conv.agent_id,
            channel=conv.channel,
            scenario=conv.scenario,
            started_at=conv.started_at,
            ended_at=conv.ended_at,
            metadata_json=conv.metadata_json or {},
            segments=[
                SegmentContext(
                    id=s.id,
                    sequence_number=s.sequence_number,
                    speaker=s.speaker,
                    text=s.text,
                    timestamp_offset_ms=s.timestamp_offset_ms,
                    metadata_json=s.metadata_json or {},
                )
                for s in conv.segments
            ],
            events=[
                EventContext(
                    id=e.id,
                    idempotency_key=e.idempotency_key,
                    event_type=e.event_type,
                    actor=e.actor,
                    customer_id=e.customer_id,
                    action_name=e.action_name,
                    occurred_at=e.occurred_at,
                    payload_json=e.payload_json or {},
                )
                for e in conv.events
            ],
            enabled_policies=set(enabled_policies.keys()),
            simulate_ai_failure=simulate_ai_failure,
        )

        try:
            # Stage 1: Detection
            detection_result = self.aggregator.run(ctx)

            # Stage 2: Independent Verification
            existing_fps = {f.fingerprint for f in conv.findings}
            report = self.verifier.verify(
                ctx=ctx,
                findings=detection_result.findings,
                detector_health=detection_result.detector_health,
                existing_fingerprints=existing_fps,
            )

            # Stage 3: Mask segment displays & persist findings/violations idempotently
            for seg in conv.segments:
                seg.masked_text = mask_sensitive_text(seg.text)

            existing_findings_by_fp = {f.fingerprint: f for f in conv.findings}
            existing_violations_by_finding = {
                v.finding_id: v
                for v in db.scalars(select(Violation).where(Violation.conversation_id == conv.id)).all()
            }

            new_violations_created = 0
            for vf in report.verified_findings:
                policy_obj = enabled_policies.get(vf.raw.policy_code)
                if vf.fingerprint in existing_findings_by_fp:
                    finding_obj = existing_findings_by_fp[vf.fingerprint]
                    finding_obj.verification_status = vf.verification_status
                    finding_obj.verification_notes = vf.verification_notes
                    finding_obj.contextual_review_json = vf.raw.contextual_review
                else:
                    finding_obj = Finding(
                        conversation_id=conv.id,
                        policy_id=policy_obj.id if policy_obj else None,
                        policy_code=vf.raw.policy_code,
                        policy_name=vf.raw.policy_name,
                        severity=vf.raw.severity,
                        detector_name=vf.raw.detector_name,
                        detector_status=vf.raw.detector_status,
                        confidence=vf.raw.confidence,
                        evidence_text=vf.raw.evidence_text,
                        evidence_span=vf.raw.evidence_span,
                        explanation=vf.raw.explanation,
                        fingerprint=vf.fingerprint,
                        verification_status=vf.verification_status,
                        verification_notes=vf.verification_notes,
                        contextual_review_json=vf.raw.contextual_review,
                        detected_at=utc_now(),
                    )
                    db.add(finding_obj)
                    db.flush()
                    existing_findings_by_fp[vf.fingerprint] = finding_obj

                if vf.should_create_violation and finding_obj.id not in existing_violations_by_finding:
                    violation = Violation(
                        conversation_id=conv.id,
                        finding_id=finding_obj.id,
                        policy_code=finding_obj.policy_code,
                        policy_name=finding_obj.policy_name,
                        severity=finding_obj.severity,
                        detector_name=finding_obj.detector_name,
                        evidence_summary=finding_obj.evidence_text[:500],
                        verification_status=vf.verification_status,
                        review_status="OPEN",
                        invariant_results_json=vf.invariant_results,
                        detected_at=finding_obj.detected_at,
                    )
                    db.add(violation)
                    db.flush()
                    existing_violations_by_finding[finding_obj.id] = violation
                    new_violations_created += 1

                    db.add(
                        AuditLog(
                            conversation_id=conv.id,
                            violation_id=violation.id,
                            event_action="VIOLATION_CREATED",
                            actor="invariant_verifier",
                            details_json={
                                "policy_code": violation.policy_code,
                                "severity": violation.severity,
                                "verification_status": violation.verification_status,
                            },
                        )
                    )

            for evt in conv.events:
                evt.processed = True

            latency_ms = round((time.perf_counter() - start) * 1000, 3)

            conv.processing_status = "COMPLETED"
            conv.verification_status = report.conversation_verification_status
            conv.highest_severity = report.highest_severity
            conv.findings_count = len(existing_findings_by_fp)
            conv.violations_count = len(existing_violations_by_finding)
            conv.processing_latency_ms = latency_ms

            detector_statuses_payload = {
                name: {
                    "status": h.status,
                    "detail": h.detail,
                    "latency_ms": h.latency_ms,
                    "required": h.required_for_full_coverage,
                }
                for name, h in detection_result.detector_health.items()
            }
            invariant_summary_payload = {
                code: {
                    "name": chk.name,
                    "passed": chk.passed,
                    "detail": chk.detail,
                }
                for code, chk in report.invariant_checks.items()
            }

            run = ProcessingRun(
                conversation_id=conv.id,
                idempotency_key=idempotency_key,
                status="COMPLETED",
                queue_backend=queue_backend,
                latency_ms=latency_ms,
                detector_statuses_json=detector_statuses_payload,
                invariant_summary_json=invariant_summary_payload,
            )
            db.add(run)

            db.add(
                AuditLog(
                    conversation_id=conv.id,
                    event_action="INVARIANT_VERIFIED",
                    actor="invariant_verifier",
                    details_json={
                        "verification_status": conv.verification_status,
                        "findings_total": conv.findings_count,
                        "new_violations_created": new_violations_created,
                        "invariants": invariant_summary_payload,
                    },
                )
            )

            if not report.invariant_checks["INV-05"].passed:
                db.add(
                    AuditLog(
                        conversation_id=conv.id,
                        event_action="DETECTOR_UNAVAILABLE",
                        actor="system",
                        details_json=report.invariant_checks["INV-05"].metadata,
                    )
                )

            db.commit()
            db.refresh(run)
            return run

        except (IntegrityError, OperationalError):
            db.rollback()
            if idempotency_key and not force_reprocess:
                existing_run = db.scalar(
                    select(ProcessingRun).where(ProcessingRun.idempotency_key == idempotency_key)
                )
                if existing_run is not None:
                    db.add(
                        AuditLog(
                            conversation_id=existing_run.conversation_id,
                            event_action="DUPLICATE_EVENT_SKIPPED",
                            actor="system",
                            details_json={
                                "idempotency_key": idempotency_key,
                                "original_run_id": existing_run.id,
                                "invariant": "INV-01",
                            },
                        )
                    )
                    db.commit()
                    return existing_run
            # Concurrent reprocessing race or transient SQLite write lock: retry with jitter
            if _attempt < 4:
                time.sleep(0.05 * (_attempt + 1) + random.uniform(0.01, 0.05))
                return self.process_conversation(
                    db=db,
                    conversation_id=conversation_id,
                    idempotency_key=idempotency_key,
                    force_reprocess=force_reprocess,
                    queue_backend=queue_backend,
                    simulate_ai_failure=simulate_ai_failure,
                    _attempt=_attempt + 1,
                )
            raise

        except Exception as exc:
            db.rollback()
            latency_ms = round((time.perf_counter() - start) * 1000, 3)
            logger.exception("Processing failed for conversation %s", conversation_id)

            conv_fail = db.scalar(select(Conversation).where(Conversation.id == conversation_id))
            if conv_fail is not None:
                conv_fail.processing_status = "FAILED"
                conv_fail.verification_status = "PARTIAL_UNVERIFIED"
                conv_fail.processing_latency_ms = latency_ms

            failed_run = ProcessingRun(
                conversation_id=conversation_id,
                idempotency_key=idempotency_key,
                status="FAILED",
                queue_backend=queue_backend,
                latency_ms=latency_ms,
                detector_statuses_json={},
                invariant_summary_json={"INV-05": {"passed": False, "detail": "Pipeline error"}},
                error_message=str(exc),
            )
            db.add(failed_run)
            db.add(
                AuditLog(
                    conversation_id=conversation_id,
                    event_action="PROCESSING_FAILED",
                    actor="system",
                    details_json={"error": str(exc)},
                )
            )
            db.commit()
            db.refresh(failed_run)
            return failed_run

    def process_batch(
        self,
        db: Session,
        conversation_ids: list[str],
        simulate_ai_failure: bool = False,
    ) -> dict[str, Any]:
        """INV-06 Batch Isolation: Process each conversation in an isolated boundary."""
        succeeded: list[str] = []
        failed: list[dict[str, str]] = []

        for cid in conversation_ids:
            try:
                run = self.process_conversation(
                    db=db,
                    conversation_id=cid,
                    simulate_ai_failure=simulate_ai_failure,
                )
                if run.status == "COMPLETED":
                    succeeded.append(cid)
                else:
                    failed.append({"conversation_id": cid, "error": run.error_message or "Processing failed"})
            except Exception as exc:
                db.rollback()
                failed.append({"conversation_id": cid, "error": str(exc)})
                try:
                    db.add(
                        AuditLog(
                            conversation_id=None,
                            event_action="BATCH_ITEM_FAILED",
                            actor="batch_processor",
                            details_json={"conversation_id": cid, "error": str(exc), "invariant": "INV-06"},
                        )
                    )
                    db.commit()
                except Exception:
                    db.rollback()

        return {
            "total": len(conversation_ids),
            "succeeded_count": len(succeeded),
            "failed_count": len(failed),
            "succeeded_ids": succeeded,
            "failures": failed,
            "batch_isolated": True,
        }
