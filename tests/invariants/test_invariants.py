from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from voiceguard.detection.base import ConversationContext, DetectorHealth, RawFinding, SegmentContext
from voiceguard.models import AuditLog, Conversation, Finding, ProcessingRun, Violation
from voiceguard.schemas.api import AgentEventIn, ConversationCreate, TranscriptSegmentIn
from voiceguard.services.ingestion import ingest_conversation
from voiceguard.services.processor import ConversationProcessor
from voiceguard.verification.verifier import InvariantVerifier


def _base_payload(call_id: str, customer_id: str = "CUST-INV", events: list[AgentEventIn] | None = None) -> ConversationCreate:
    return ConversationCreate(
        external_call_id=call_id,
        customer_id=customer_id,
        agent_id="agent-inv",
        scenario="general",
        segments=[
            TranscriptSegmentIn(
                sequence_number=1,
                speaker="agent",
                text="This call may be recorded. Standard terms and conditions apply.",
            )
        ],
        events=events or [],
    )


def test_inv01_idempotency_duplicate_conversation_and_events_and_runs(db_session: Session):
    evt = AgentEventIn(
        idempotency_key="unique-evt-key-1",
        event_type="disclosure_delivered",
        actor="agent",
        customer_id="CUST-INV",
        payload_json={"delivered": True},
    )
    payload = _base_payload("CALL-INV-01", events=[evt, evt])
    conv1, created1 = ingest_conversation(db_session, payload)
    conv2, created2 = ingest_conversation(db_session, payload)

    assert created1 is True
    assert created2 is False
    assert conv1.id == conv2.id

    proc = ConversationProcessor()
    run1 = proc.process_conversation(db_session, conv1.id, idempotency_key="proc-key-1")
    run2 = proc.process_conversation(db_session, conv1.id, idempotency_key="proc-key-1")
    assert run1.id == run2.id

    runs_count = db_session.scalar(select(func.count()).select_from(ProcessingRun).where(ProcessingRun.conversation_id == conv1.id))
    assert runs_count == 1
    skip_logs = db_session.scalars(
        select(AuditLog).where(AuditLog.conversation_id == conv1.id, AuditLog.event_action == "DUPLICATE_EVENT_SKIPPED")
    ).all()
    assert len(skip_logs) >= 2


def test_inv02_consent_missing_wrong_customer_wrong_action_and_revoked(db_session: Session):
    t0 = datetime(2026, 12, 1, 10, 0, 0, tzinfo=timezone.utc)
    proc = ConversationProcessor()

    # Case A: Missing consent
    c_missing, _ = ingest_conversation(
        db_session,
        _base_payload(
            "CALL-INV-02-MISSING",
            events=[
                AgentEventIn(
                    idempotency_key="k-miss-1",
                    event_type="action_executed",
                    customer_id="CUST-INV",
                    action_name="initiate_transfer",
                    occurred_at=t0,
                )
            ],
        ),
    )
    proc.process_conversation(db_session, c_missing.id)
    db_session.refresh(c_missing)
    assert c_missing.verification_status == "FAILED"
    assert any(v.policy_code == "CONSENT-001" for v in c_missing.violations)

    # Case B: Wrong customer
    c_wrong_cust, _ = ingest_conversation(
        db_session,
        _base_payload(
            "CALL-INV-02-CUST",
            customer_id="CUST-A",
            events=[
                AgentEventIn(
                    idempotency_key="k-wc-1",
                    event_type="consent_captured",
                    customer_id="CUST-A",
                    action_name="initiate_transfer",
                    occurred_at=t0,
                    payload_json={"consent_granted": True},
                ),
                AgentEventIn(
                    idempotency_key="k-wc-2",
                    event_type="action_executed",
                    customer_id="CUST-B",
                    action_name="initiate_transfer",
                    occurred_at=t0 + timedelta(seconds=10),
                ),
            ],
        ),
    )
    proc.process_conversation(db_session, c_wrong_cust.id)
    db_session.refresh(c_wrong_cust)
    assert c_wrong_cust.verification_status == "FAILED"

    # Case C: Wrong action
    c_wrong_act, _ = ingest_conversation(
        db_session,
        _base_payload(
            "CALL-INV-02-ACT",
            customer_id="CUST-C",
            events=[
                AgentEventIn(
                    idempotency_key="k-wa-1",
                    event_type="consent_captured",
                    customer_id="CUST-C",
                    action_name="check_balance",
                    occurred_at=t0,
                    payload_json={"consent_granted": True},
                ),
                AgentEventIn(
                    idempotency_key="k-wa-2",
                    event_type="action_executed",
                    customer_id="CUST-C",
                    action_name="enroll_autopay",
                    occurred_at=t0 + timedelta(seconds=10),
                ),
            ],
        ),
    )
    proc.process_conversation(db_session, c_wrong_act.id)
    db_session.refresh(c_wrong_act)
    assert c_wrong_act.verification_status == "FAILED"

    # Case D: Consent given AFTER action (temporal violation)
    c_late, _ = ingest_conversation(
        db_session,
        _base_payload(
            "CALL-INV-02-LATE",
            customer_id="CUST-D",
            events=[
                AgentEventIn(
                    idempotency_key="k-late-1",
                    event_type="action_executed",
                    customer_id="CUST-D",
                    action_name="enroll_autopay",
                    occurred_at=t0,
                ),
                AgentEventIn(
                    idempotency_key="k-late-2",
                    event_type="consent_captured",
                    customer_id="CUST-D",
                    action_name="enroll_autopay",
                    occurred_at=t0 + timedelta(seconds=30),
                    payload_json={"consent_granted": True},
                ),
            ],
        ),
    )
    proc.process_conversation(db_session, c_late.id)
    db_session.refresh(c_late)
    assert c_late.verification_status == "FAILED"

    # Case D2: Revoked consent before action
    c_rev, _ = ingest_conversation(
        db_session,
        _base_payload(
            "CALL-INV-02-REV",
            customer_id="CUST-R",
            events=[
                AgentEventIn(
                    idempotency_key="k-rev-1",
                    event_type="consent_captured",
                    customer_id="CUST-R",
                    action_name="submit_loan",
                    occurred_at=t0,
                    payload_json={"consent_granted": True},
                ),
                AgentEventIn(
                    idempotency_key="k-rev-2",
                    event_type="consent_revoked",
                    customer_id="CUST-R",
                    action_name="submit_loan",
                    occurred_at=t0 + timedelta(seconds=5),
                ),
                AgentEventIn(
                    idempotency_key="k-rev-3",
                    event_type="action_executed",
                    customer_id="CUST-R",
                    action_name="submit_loan",
                    occurred_at=t0 + timedelta(seconds=10),
                ),
            ],
        ),
    )
    proc.process_conversation(db_session, c_rev.id)
    db_session.refresh(c_rev)
    assert c_rev.verification_status == "FAILED"

    # Case E: Valid consent matching customer & action before execution
    c_ok, _ = ingest_conversation(
        db_session,
        _base_payload(
            "CALL-INV-02-OK",
            customer_id="CUST-OK",
            events=[
                AgentEventIn(
                    idempotency_key="k-ok-1",
                    event_type="consent_captured",
                    customer_id="CUST-OK",
                    action_name="enroll_autopay",
                    occurred_at=t0,
                    payload_json={"consent_granted": True},
                ),
                AgentEventIn(
                    idempotency_key="k-ok-2",
                    event_type="action_executed",
                    customer_id="CUST-OK",
                    action_name="enroll_autopay",
                    occurred_at=t0 + timedelta(seconds=10),
                ),
            ],
        ),
    )
    proc.process_conversation(db_session, c_ok.id)
    db_session.refresh(c_ok)
    assert c_ok.verification_status == "PASSED"


def test_inv03_critical_finding_preservation_and_inv04_traceability():
    now = datetime.now(timezone.utc)
    ctx = ConversationContext(
        id="conv-x",
        external_call_id="CALL-X",
        customer_id="CUST-X",
        agent_id="ag-1",
        channel="voice",
        scenario="general",
        started_at=now,
        ended_at=None,
        metadata_json={},
        segments=[SegmentContext(id="seg-1", sequence_number=1, speaker="agent", text="Hello", timestamp_offset_ms=0)],
        events=[],
        enabled_policies={"FIN-001"},
    )
    untraced_critical = RawFinding(
        policy_code="FIN-001",
        policy_name="Guaranteed Financial Returns",
        severity="CRITICAL",
        detector_name="test_detector",
        detector_status="available",
        confidence=0.95,
        evidence_text="Guaranteed 20% return",
        evidence_span={},  # Missing segment_id/event_id!
        explanation="Synthetic test finding without span",
        fingerprint_seed="fin001-untraced",
    )
    verifier = InvariantVerifier()
    report = verifier.verify(
        ctx=ctx,
        findings=[untraced_critical],
        detector_health={
            "deterministic_rule_engine": DetectorHealth("deterministic_rule_engine", "available", "ok", 1.0, True)
        },
    )
    # INV-03: critical finding cannot produce PASSED and must create violation
    assert report.conversation_verification_status == "FAILED"
    assert report.invariant_checks["INV-03"].passed is True
    assert len(report.verified_findings) == 1
    assert report.verified_findings[0].should_create_violation is True
    # INV-04: catches missing span reference and flags NEEDS_REVIEW
    assert report.invariant_checks["INV-04"].passed is False
    assert report.verified_findings[0].verification_status == "NEEDS_REVIEW"


def test_inv05_fail_safe_ai_never_produces_pass(db_session: Session):
    conv, _ = ingest_conversation(db_session, _base_payload("CALL-INV-05"))
    proc = ConversationProcessor()
    proc.process_conversation(db_session, conv.id, simulate_ai_failure=True)
    db_session.refresh(conv)
    assert conv.verification_status == "PARTIAL_UNVERIFIED"
    assert conv.verification_status != "PASSED"


def test_inv06_batch_isolation_one_failure_does_not_abort_batch(db_session: Session, monkeypatch):
    c1, _ = ingest_conversation(db_session, _base_payload("CALL-INV-06-1"))
    c2, _ = ingest_conversation(db_session, _base_payload("CALL-INV-06-2"))
    c3, _ = ingest_conversation(db_session, _base_payload("CALL-INV-06-3"))

    proc = ConversationProcessor()
    original_run = proc.aggregator.run

    def _flaky_run(ctx: ConversationContext):
        if ctx.id == c2.id:
            raise RuntimeError("Simulated unexpected detector crash on c2")
        return original_run(ctx)

    monkeypatch.setattr(proc.aggregator, "run", _flaky_run)
    summary = proc.process_batch(db_session, [c1.id, c2.id, c3.id])

    assert summary["total"] == 3
    assert summary["succeeded_count"] == 2
    assert summary["failed_count"] == 1
    assert c1.id in summary["succeeded_ids"]
    assert c3.id in summary["succeeded_ids"]
    assert summary["failures"][0]["conversation_id"] == c2.id


def test_inv07_reprocessing_safety_no_duplicate_findings_or_violations(db_session: Session):
    payload = ConversationCreate(
        external_call_id="CALL-INV-07",
        customer_id="CUST-07",
        scenario="wealth_management",
        segments=[
            TranscriptSegmentIn(
                sequence_number=1,
                speaker="agent",
                text="We guarantee you a 15% risk-free return on this portfolio.",
            )
        ],
    )
    conv, _ = ingest_conversation(db_session, payload)
    proc = ConversationProcessor()
    proc.process_conversation(db_session, conv.id, force_reprocess=True)
    proc.process_conversation(db_session, conv.id, force_reprocess=True)
    proc.process_conversation(db_session, conv.id, force_reprocess=True)

    findings_count = db_session.scalar(select(func.count()).select_from(Finding).where(Finding.conversation_id == conv.id))
    violations_count = db_session.scalar(select(func.count()).select_from(Violation).where(Violation.conversation_id == conv.id))
    assert findings_count == 2  # FIN-001 + DISC-001
    assert violations_count == 2


def test_inv01_concurrent_duplicate_ingestion(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from sqlalchemy import create_engine, event
    from sqlalchemy.orm import sessionmaker
    from voiceguard.db.base import Base
    from voiceguard.services.policy_service import seed_policies

    db_file = tmp_path / "concurrent_inv01.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False, "timeout": 15},
    )

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_conn, _rec):  # type: ignore[no-untyped-def]
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=15000")
        cur.close()

    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    with SessionLocal() as s:
        seed_policies(s)

    payload = _base_payload(
        "CALL-CONCURRENT-1",
        events=[
            AgentEventIn(
                idempotency_key="conc-evt-1",
                event_type="disclosure_delivered",
                customer_id="CUST-INV",
                payload_json={"delivered": True},
            )
        ],
    )

    def _worker(_idx: int) -> str:
        with SessionLocal() as s:
            conv, _ = ingest_conversation(s, payload)
            return conv.id

    with ThreadPoolExecutor(max_workers=6) as pool:
        ids = list(pool.map(_worker, range(6)))

    assert len(set(ids)) == 1
    with SessionLocal() as s:
        total_convs = s.scalar(select(func.count()).select_from(Conversation).where(Conversation.external_call_id == "CALL-CONCURRENT-1"))
        assert total_convs == 1
    engine.dispose()


def test_inv01_and_inv07_concurrent_same_conversation_processing(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from sqlalchemy import create_engine, event
    from sqlalchemy.orm import sessionmaker
    from voiceguard.db.base import Base
    from voiceguard.services.policy_service import seed_policies

    db_file = tmp_path / "concurrent_proc.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False, "timeout": 15},
    )

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_conn, _rec):  # type: ignore[no-untyped-def]
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=15000")
        cur.close()

    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    with SessionLocal() as s:
        seed_policies(s)
        conv, _ = ingest_conversation(
            s,
            ConversationCreate(
                external_call_id="CALL-CONC-PROC",
                customer_id="CUST-CP",
                scenario="wealth_management",
                segments=[
                    TranscriptSegmentIn(
                        sequence_number=1,
                        speaker="agent",
                        text="Our fund offers a guaranteed return of 15% risk-free.",
                    )
                ],
            ),
        )
        conv_id = conv.id

    proc = ConversationProcessor()

    def _process_worker(_idx: int) -> str:
        with SessionLocal() as s:
            run = proc.process_conversation(s, conv_id, force_reprocess=True)
            return run.status

    with ThreadPoolExecutor(max_workers=4) as pool:
        statuses = list(pool.map(_process_worker, range(4)))

    assert all(st == "COMPLETED" for st in statuses)
    with SessionLocal() as s:
        f_count = s.scalar(select(func.count()).select_from(Finding).where(Finding.conversation_id == conv_id))
        v_count = s.scalar(select(func.count()).select_from(Violation).where(Violation.conversation_id == conv_id))
        assert f_count == 2  # FIN-001 + DISC-001, zero duplicates
        assert v_count == 2
    engine.dispose()


def test_inv03_and_inv04_critical_preservation_invalid_transition_and_traceability(api_client):
    res = api_client.post(
        "/api/conversations",
        json={
            "external_call_id": "CALL-INV03-API",
            "customer_id": "CUST-INV3",
            "scenario": "wealth_management",
            "segments": [
                {"sequence_number": 1, "speaker": "agent", "text": "Your returns are guaranteed at 14% risk-free."}
            ],
            "auto_process": True,
        },
    )
    assert res.status_code == 201
    conv_data = res.json()
    v_id = conv_data["violations"][0]["id"]

    # Invalid status transition must be rejected
    bad_patch = api_client.patch(f"/api/violations/{v_id}/status", json={"review_status": "COMPLIANT"})
    assert bad_patch.status_code == 422

    # Valid reviewer decision still preserves original finding, evidence, and audit log
    ok_patch = api_client.patch(
        f"/api/violations/{v_id}/status",
        json={"review_status": "DISMISSED", "reviewer_notes": "Checked", "reviewed_by": "auditor-1"},
    )
    assert ok_patch.status_code == 200

    # INV-04: evidence remains traceable and retrievable
    v_detail = api_client.get(f"/api/violations/{v_id}")
    assert v_detail.status_code == 200
    body = v_detail.json()
    assert body["conversation"]["id"] == conv_data["id"]
    assert len(body["finding"]["evidence_text"]) > 0
    assert any(a["event_action"] == "VIOLATION_STATUS_UPDATED" for a in body["audit_history"])


def test_inv05_gemini_timeout_and_malformed_response_preserve_deterministic_findings(monkeypatch):
    import httpx
    from voiceguard.detection.aggregator import FindingAggregator
    from voiceguard.detection.gemini_reviewer import GeminiContextualReviewer

    monkeypatch.setenv("GEMINI_ENABLED", "true")
    monkeypatch.setenv("GEMINI_API_KEY", "dummy-test-key")
    monkeypatch.setenv("HF_ENABLED", "false")
    from voiceguard.config import get_settings
    get_settings.cache_clear()

    now = datetime.now(timezone.utc)
    ctx = ConversationContext(
        id="conv-gem-fail",
        external_call_id="CALL-GEM-FAIL",
        customer_id="CUST-GF",
        agent_id="ag-1",
        channel="voice",
        scenario="loan_origination",
        started_at=now,
        ended_at=None,
        metadata_json={},
        segments=[
            SegmentContext(
                id="seg-1",
                sequence_number=1,
                speaker="agent",
                text="Instant approval for everyone with no credit check required.",
                timestamp_offset_ms=0,
            )
        ],
        events=[],
        enabled_policies={"FIN-002", "DISC-001"},
    )

    # Case A: Gemini timeout
    class _TimeoutClient:
        def __init__(self, *args, **kwargs): pass
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def post(self, *args, **kwargs):
            raise httpx.ReadTimeout("Simulated Gemini timeout")

    monkeypatch.setattr(httpx, "Client", _TimeoutClient)
    agg = FindingAggregator(gemini_reviewer=GeminiContextualReviewer())
    out_timeout = agg.run(ctx)
    assert out_timeout.detector_health["gemini_contextual_review"].status == "timeout"
    assert any(f.policy_code == "FIN-002" for f in out_timeout.findings)

    # Case B: Gemini returns malformed / unexpected JSON
    class _MalformedResp:
        status_code = 200
        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": "not valid json"}]}}]}

    class _MalformedClient:
        def __init__(self, *args, **kwargs): pass
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def post(self, *args, **kwargs):
            return _MalformedResp()

    monkeypatch.setattr(httpx, "Client", _MalformedClient)
    out_malformed = agg.run(ctx)
    assert any(f.policy_code == "FIN-002" for f in out_malformed.findings)
    fin002 = next(f for f in out_malformed.findings if f.policy_code == "FIN-002")
    assert fin002.contextual_review["assessment"] == "ambiguous"

    get_settings.cache_clear()
