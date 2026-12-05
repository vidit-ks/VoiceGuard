from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session, selectinload

from voiceguard import __version__
from voiceguard.config import get_settings
from voiceguard.core.exceptions import NotFoundError
from voiceguard.db.base import utc_now
from voiceguard.db.session import get_db
from voiceguard.detection.policies_catalog import INVARIANTS_CATALOG
from voiceguard.models import AuditLog, Conversation, Violation
from voiceguard.schemas.api import (
    BatchProcessRequest,
    ConversationCreate,
    ConversationDetailOut,
    ConversationSummaryOut,
    PaginatedConversationsOut,
    PaginatedViolationsOut,
    PlainTextConversationIn,
    PolicyOut,
    PolicyToggleIn,
    ProcessRequest,
    ViolationOut,
    ViolationStatusUpdate,
)
from voiceguard.services.analytics import (
    build_analytics_report,
    build_dashboard_summary,
    get_detector_health_snapshot,
    test_all_connections,
)
from voiceguard.services.demo_loader import (
    list_demo_scenarios,
    load_sample_dataset,
    reset_demo_dataset,
    run_all_demo_scenarios,
    run_single_demo_scenario,
)
from voiceguard.services.ingestion import ingest_conversation, parse_plain_text_to_payload
from voiceguard.services.policy_service import seed_policies, toggle_policy
from voiceguard.services.processor import ConversationProcessor
from voiceguard.services.stream_queue import RedisStreamQueue

router = APIRouter()


@router.get("/health", tags=["System"])
def health_check(db: Session = Depends(get_db)) -> dict[str, Any]:
    db_ok = True
    db_error = None
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        db_ok = False
        db_error = str(exc)

    detectors = get_detector_health_snapshot()
    return {
        "status": "healthy" if db_ok else "degraded",
        "version": __version__,
        "database": {"connected": db_ok, "error": db_error},
        "detectors": detectors,
        "timestamp": utc_now().isoformat(),
    }


@router.get("/api/dashboard/summary", tags=["Dashboard"])
def get_dashboard_summary(db: Session = Depends(get_db)) -> dict[str, Any]:
    return build_dashboard_summary(db)


@router.get("/api/conversations", response_model=PaginatedConversationsOut, tags=["Conversations"])
def list_conversations(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: str | None = Query(None),
    processing_status: str | None = Query(None),
    verification_status: str | None = Query(None),
    severity: str | None = Query(None),
    source: str | None = Query(None),
    db: Session = Depends(get_db),
) -> PaginatedConversationsOut:
    stmt = select(Conversation)

    filters = []
    if search:
        like = f"%{search.strip()}%"
        filters.append(
            or_(
                Conversation.external_call_id.ilike(like),
                Conversation.customer_id.ilike(like),
                Conversation.agent_id.ilike(like),
                Conversation.scenario.ilike(like),
            )
        )
    if processing_status:
        filters.append(Conversation.processing_status == processing_status.upper())
    if verification_status:
        filters.append(Conversation.verification_status == verification_status.upper())
    if severity:
        filters.append(Conversation.highest_severity == severity.upper())

    if filters:
        stmt = stmt.where(*filters)

    all_matching = db.scalars(stmt.order_by(Conversation.started_at.desc())).all()
    if source in {"demo", "user"}:
        all_matching = [c for c in all_matching if c.source == source]

    total = len(all_matching)
    start = (page - 1) * page_size
    rows = all_matching[start : start + page_size]

    return PaginatedConversationsOut(
        items=[ConversationSummaryOut.model_validate(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/api/conversations/check-text", response_model=ConversationDetailOut, status_code=status.HTTP_201_CREATED, tags=["Conversations"])
def check_plain_text_conversation(
    payload: PlainTextConversationIn,
    db: Session = Depends(get_db),
) -> ConversationDetailOut:
    conv_create = parse_plain_text_to_payload(payload)
    conv, _ = ingest_conversation(db, conv_create)
    return _load_conversation_detail(db, conv.id)


@router.post("/api/conversations", response_model=ConversationDetailOut, tags=["Conversations"])
def create_conversation(
    payload: ConversationCreate,
    response: Response,
    db: Session = Depends(get_db),
) -> ConversationDetailOut:
    conv, created = ingest_conversation(db, payload)
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return _load_conversation_detail(db, conv.id)


@router.get("/api/conversations/{conversation_id}", response_model=ConversationDetailOut, tags=["Conversations"])
def get_conversation(conversation_id: str, db: Session = Depends(get_db)) -> ConversationDetailOut:
    return _load_conversation_detail(db, conversation_id)


@router.post("/api/conversations/{conversation_id}/process", tags=["Conversations"])
def process_conversation(
    conversation_id: str,
    payload: ProcessRequest | None = None,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    req = payload or ProcessRequest()
    conv = db.scalar(select(Conversation).where(Conversation.id == conversation_id))
    if conv is None:
        raise NotFoundError(f"Conversation '{conversation_id}' not found")

    if req.use_async_queue:
        queue = RedisStreamQueue()
        enqueued, msg_id = queue.enqueue_conversation(conversation_id, req.idempotency_key)
        if enqueued:
            return {
                "queued": True,
                "queue_backend": "redis_streams",
                "message_id": msg_id,
                "conversation_id": conversation_id,
            }

    processor = ConversationProcessor()
    run = processor.process_conversation(
        db=db,
        conversation_id=conversation_id,
        idempotency_key=req.idempotency_key,
        force_reprocess=req.force_reprocess,
        queue_backend="inline",
        simulate_ai_failure=req.simulate_ai_failure,
    )
    return {
        "queued": False,
        "run_id": run.id,
        "conversation_id": run.conversation_id,
        "status": run.status,
        "latency_ms": run.latency_ms,
        "detector_statuses": run.detector_statuses_json,
        "invariant_summary": run.invariant_summary_json,
    }


@router.post("/api/conversations/batch-process", tags=["Conversations"])
def batch_process_conversations(
    payload: BatchProcessRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    processor = ConversationProcessor()
    return processor.process_batch(
        db=db,
        conversation_ids=payload.conversation_ids,
        simulate_ai_failure=payload.simulate_ai_failure,
    )


@router.get("/api/violations", response_model=PaginatedViolationsOut, tags=["Violations"])
def list_violations(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    severity: str | None = Query(None),
    policy_code: str | None = Query(None),
    review_status: str | None = Query(None),
    verification_status: str | None = Query(None),
    date_from: str | None = Query(None),
    date_to: str | None = Query(None),
    search: str | None = Query(None),
    db: Session = Depends(get_db),
) -> PaginatedViolationsOut:
    stmt = select(Violation, Conversation.external_call_id, Conversation.customer_id).join(
        Conversation, Violation.conversation_id == Conversation.id
    )
    count_stmt = select(func.count()).select_from(Violation).join(
        Conversation, Violation.conversation_id == Conversation.id
    )

    filters = []
    if severity:
        filters.append(Violation.severity == severity.upper())
    if policy_code:
        filters.append(Violation.policy_code == policy_code.upper())
    if review_status:
        filters.append(Violation.review_status == review_status.upper())
    if verification_status:
        filters.append(Violation.verification_status == verification_status.upper())
    if date_from:
        try:
            dt_from = datetime.fromisoformat(date_from)
            filters.append(Violation.detected_at >= dt_from)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Invalid date_from ISO format") from exc
    if date_to:
        try:
            dt_to = datetime.fromisoformat(date_to)
            filters.append(Violation.detected_at <= dt_to)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Invalid date_to ISO format") from exc
    if search:
        like = f"%{search.strip()}%"
        filters.append(
            or_(
                Violation.policy_code.ilike(like),
                Violation.policy_name.ilike(like),
                Violation.evidence_summary.ilike(like),
                Conversation.external_call_id.ilike(like),
                Conversation.customer_id.ilike(like),
            )
        )

    if filters:
        stmt = stmt.where(*filters)
        count_stmt = count_stmt.where(*filters)

    total = int(db.scalar(count_stmt) or 0)
    rows = db.execute(
        stmt.order_by(Violation.detected_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    items: list[ViolationOut] = []
    for v, ext_id, cust_id in rows:
        out = ViolationOut.model_validate(v)
        out.external_call_id = ext_id
        out.customer_id = cust_id
        items.append(out)

    return PaginatedViolationsOut(items=items, total=total, page=page, page_size=page_size)


@router.get("/api/violations/{violation_id}", tags=["Violations"])
def get_violation(violation_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    row = db.execute(
        select(Violation, Conversation)
        .join(Conversation, Violation.conversation_id == Conversation.id)
        .where(Violation.id == violation_id)
    ).first()
    if row is None:
        raise NotFoundError(f"Violation '{violation_id}' not found")

    violation, conv = row
    finding = violation.finding
    audit_history = db.scalars(
        select(AuditLog)
        .where(
            or_(
                AuditLog.violation_id == violation.id,
                AuditLog.conversation_id == conv.id,
            )
        )
        .order_by(AuditLog.created_at.desc())
        .limit(20)
    ).all()

    v_out = ViolationOut.model_validate(violation)
    v_out.external_call_id = conv.external_call_id
    v_out.customer_id = conv.customer_id

    return {
        "violation": v_out,
        "finding": {
            "id": finding.id,
            "evidence_text": finding.evidence_text,
            "evidence_span": finding.evidence_span,
            "explanation": finding.explanation,
            "confidence": finding.confidence,
            "detector_status": finding.detector_status,
            "contextual_review": finding.contextual_review_json,
        }
        if finding
        else None,
        "conversation": {
            "id": conv.id,
            "external_call_id": conv.external_call_id,
            "customer_id": conv.customer_id,
            "agent_id": conv.agent_id,
            "scenario": conv.scenario,
            "verification_status": conv.verification_status,
        },
        "audit_history": [
            {
                "id": a.id,
                "event_action": a.event_action,
                "actor": a.actor,
                "details": a.details_json,
                "created_at": a.created_at.isoformat(),
            }
            for a in audit_history
        ],
    }


@router.patch("/api/violations/{violation_id}/status", response_model=ViolationOut, tags=["Violations"])
def update_violation_status(
    violation_id: str,
    payload: ViolationStatusUpdate,
    db: Session = Depends(get_db),
) -> ViolationOut:
    violation = db.scalar(select(Violation).where(Violation.id == violation_id))
    if violation is None:
        raise NotFoundError(f"Violation '{violation_id}' not found")

    previous_status = violation.review_status
    violation.review_status = payload.review_status
    violation.reviewer_notes = payload.reviewer_notes
    violation.reviewed_by = payload.reviewed_by
    violation.reviewed_at = utc_now()

    db.add(
        AuditLog(
            conversation_id=violation.conversation_id,
            violation_id=violation.id,
            event_action="VIOLATION_STATUS_UPDATED",
            actor=payload.reviewed_by,
            details_json={
                "previous_status": previous_status,
                "new_status": payload.review_status,
                "notes": payload.reviewer_notes or "",
            },
        )
    )
    db.commit()
    db.refresh(violation)

    conv = db.scalar(select(Conversation).where(Conversation.id == violation.conversation_id))
    out = ViolationOut.model_validate(violation)
    if conv:
        out.external_call_id = conv.external_call_id
        out.customer_id = conv.customer_id
    return out


@router.get("/api/policies", tags=["Policies"])
def list_policies(db: Session = Depends(get_db)) -> dict[str, Any]:
    policies = seed_policies(db)
    return {
        "policies": [PolicyOut.model_validate(p) for p in policies],
        "invariants": INVARIANTS_CATALOG,
    }


@router.patch("/api/policies/{policy_code}", response_model=PolicyOut, tags=["Policies"])
def patch_policy(
    policy_code: str,
    payload: PolicyToggleIn,
    db: Session = Depends(get_db),
) -> PolicyOut:
    updated = toggle_policy(db, policy_code.upper(), payload.enabled)
    return PolicyOut.model_validate(updated)


@router.get("/api/analytics", tags=["Analytics"])
def get_analytics(db: Session = Depends(get_db)) -> dict[str, Any]:
    return build_analytics_report(db)


@router.get("/api/settings", tags=["System"])
def get_system_settings(db: Session = Depends(get_db)) -> dict[str, Any]:
    settings = get_settings()
    db_ok = True
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        db_ok = False

    redis_queue = RedisStreamQueue()
    return {
        "application": {
            "name": settings.app_name,
            "environment": settings.app_env,
            "version": __version__,
            "queue_backend": settings.queue_backend,
            "auto_seed_demo": settings.auto_seed_demo,
        },
        "database": {
            "connected": db_ok,
            "dialect": "sqlite" if settings.is_sqlite else "postgresql",
            "url_masked": settings.masked_database_url,
        },
        "queue": {
            "redis_available": redis_queue.is_available(),
            "stream_key": settings.redis_stream_key,
            "consumer_group": settings.redis_consumer_group,
        },
        "ai_integrations": {
            "gemini_enabled": settings.gemini_enabled,
            "gemini_api_key_configured": bool(settings.gemini_api_key),
            "gemini_model": settings.gemini_model,
            "huggingface_enabled": settings.hf_enabled,
            "huggingface_token_configured": bool(settings.hf_api_token),
            "huggingface_model": settings.hf_model_id,
            "presidio_enabled": settings.presidio_enabled,
        },
        "detectors": get_detector_health_snapshot(),
    }


@router.post("/api/settings/test-connections", tags=["System"])
def run_settings_connection_tests(db: Session = Depends(get_db)) -> dict[str, Any]:
    return test_all_connections(db)


@router.get("/api/demo/scenarios", tags=["Demo"])
def get_demo_scenarios(db: Session = Depends(get_db)) -> dict[str, Any]:
    scenarios = list_demo_scenarios(db)
    return {"scenarios": scenarios, "total": len(scenarios)}


@router.post("/api/demo/run/{external_call_id}", tags=["Demo"])
def run_demo_scenario(external_call_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    res = run_single_demo_scenario(db, external_call_id)
    return {
        "conversation": ConversationDetailOut.model_validate(res["conversation"]),
        "comparison": res["comparison"],
    }


@router.post("/api/demo/run-all", tags=["Demo"])
def run_all_demos(db: Session = Depends(get_db)) -> dict[str, Any]:
    return run_all_demo_scenarios(db)


@router.post("/api/demo/reset", tags=["Demo"])
def reset_demos(reprocess: bool = Query(True), db: Session = Depends(get_db)) -> dict[str, Any]:
    return reset_demo_dataset(db, reseed=reprocess)


@router.post("/api/demo/load", tags=["Demo"])
def load_demo_data(
    reprocess: bool = Query(False),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return load_sample_dataset(db, reprocess_existing=reprocess)


def _load_conversation_detail(db: Session, conversation_id: str) -> ConversationDetailOut:
    conv = db.scalar(
        select(Conversation)
        .where(Conversation.id == conversation_id)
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
    if conv is None:
        raise NotFoundError(f"Conversation '{conversation_id}' not found")
    return ConversationDetailOut.model_validate(conv)
