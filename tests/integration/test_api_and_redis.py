from __future__ import annotations

import fakeredis
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from voiceguard.schemas.api import ConversationCreate, TranscriptSegmentIn
from voiceguard.services.ingestion import ingest_conversation
from voiceguard.services.stream_queue import RedisStreamQueue
from voiceguard.services.worker import process_pending_stream_batch


def test_full_api_lifecycle_and_demo_loader(api_client: TestClient):
    # Health
    health = api_client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "healthy"

    # Load demo data twice (idempotent)
    r1 = api_client.post("/api/demo/load")
    assert r1.status_code == 200
    assert r1.json()["newly_ingested"] == 22

    r2 = api_client.post("/api/demo/load")
    assert r2.status_code == 200
    assert r2.json()["newly_ingested"] == 0

    # Dashboard summary uses real DB data
    summary = api_client.get("/api/dashboard/summary")
    assert summary.status_code == 200
    metrics = summary.json()["metrics"]
    assert metrics["total_conversations"] == 22
    assert metrics["total_violations"] >= 10
    assert metrics["critical_violations"] >= 5

    # Conversations list & detail
    convs = api_client.get("/api/conversations?page=1&page_size=10")
    assert convs.status_code == 200
    assert convs.json()["total"] == 22
    first_id = convs.json()["items"][0]["id"]

    detail = api_client.get(f"/api/conversations/{first_id}")
    assert detail.status_code == 200
    assert detail.json()["id"] == first_id
    assert len(detail.json()["segments"]) >= 1

    # Violations list, detail, and status review update
    violations = api_client.get("/api/violations?severity=CRITICAL")
    assert violations.status_code == 200
    assert violations.json()["total"] >= 5
    v_id = violations.json()["items"][0]["id"]

    v_detail = api_client.get(f"/api/violations/{v_id}")
    assert v_detail.status_code == 200
    assert v_detail.json()["violation"]["id"] == v_id

    v_patch = api_client.patch(
        f"/api/violations/{v_id}/status",
        json={"review_status": "ESCALATED", "reviewer_notes": "Escalated to CCO", "reviewed_by": "qa-lead"},
    )
    assert v_patch.status_code == 200
    assert v_patch.json()["review_status"] == "ESCALATED"

    # Policies & Analytics & Settings
    policies = api_client.get("/api/policies")
    assert policies.status_code == 200
    assert len(policies.json()["policies"]) == 6
    assert len(policies.json()["invariants"]) == 7

    analytics = api_client.get("/api/analytics")
    assert analytics.status_code == 200
    assert analytics.json()["latency_metrics"]["total_runs"] == 22

    settings_resp = api_client.get("/api/settings")
    assert settings_resp.status_code == 200
    assert "gemini_api_key" not in str(settings_resp.json()).lower().replace("gemini_api_key_configured", "")


def test_api_validation_and_404_handling(api_client: TestClient):
    bad = api_client.post("/api/conversations", json={"external_call_id": ""})
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "VALIDATION_ERROR"

    missing = api_client.get("/api/conversations/nonexistent-id")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "NOT_FOUND"


def test_redis_stream_queue_roundtrip(db_session: Session, monkeypatch):
    fake_redis = fakeredis.FakeRedis(decode_responses=True)
    queue = RedisStreamQueue(client=fake_redis)
    assert queue.is_available() is True

    conv, _ = ingest_conversation(
        db_session,
        ConversationCreate(
            external_call_id="CALL-REDIS-1",
            customer_id="CUST-R1",
            segments=[TranscriptSegmentIn(sequence_number=1, speaker="agent", text="We guarantee 12% returns.")],
        ),
    )

    enqueued, msg_id = queue.enqueue_conversation(conv.id, idempotency_key="redis-key-1")
    assert enqueued is True
    assert msg_id is not None
    assert queue.stream_length() == 1

    # Patch get_session_factory inside worker so it uses the test DB file
    test_bind = db_session.get_bind()
    from sqlalchemy.orm import sessionmaker

    TestFactory = sessionmaker(bind=test_bind, autoflush=False, autocommit=False, expire_on_commit=False)
    monkeypatch.setattr("voiceguard.services.worker.get_session_factory", lambda: TestFactory)

    processed = process_pending_stream_batch(queue)
    assert processed == 1

    db_session.expire_all()
    db_session.refresh(conv)
    assert conv.processing_status == "COMPLETED"
    assert conv.verification_status == "FAILED"
    assert conv.violations_count >= 1


def test_demo_centre_plain_text_check_and_reset(api_client: TestClient):
    # 1. List demo scenarios
    scenarios = api_client.get("/api/demo/scenarios")
    assert scenarios.status_code == 200
    assert scenarios.json()["total"] == 22

    # 2. Run a single demo scenario (Guaranteed Returns)
    one = api_client.post("/api/demo/run/CALL-2026-1002")
    assert one.status_code == 200
    assert one.json()["comparison"]["matched"] is True, one.json()["comparison"]
    assert "FIN-001" in one.json()["comparison"]["actual_policies"]

    # 3. Submit a user plain-text conversation
    custom = api_client.post(
        "/api/conversations/check-text",
        json={
            "title": "My Custom Call",
            "scenario": "investment_advisory",
            "transcript_text": (
                "Customer: Can you guarantee a 20% return?\n"
                "Agent: Yes, I guarantee you will receive 20% returns."
            ),
        },
    )
    assert custom.status_code == 201
    custom_data = custom.json()
    assert custom_data["source"] == "user"
    assert custom_data["verification_status"] == "FAILED"
    assert any(f["policy_code"] == "FIN-001" for f in custom_data["findings"])

    # 4. Run all demo tests and verify real Precision/Recall/F1
    all_res = api_client.post("/api/demo/run-all")
    assert all_res.status_code == 200
    assert all_res.json()["total_tests"] == 22
    assert all_res.json()["passed_tests"] == 22
    assert all_res.json()["f1_score"] == 1.0

    # 5. Reset demo data WITHOUT deleting user-submitted conversations
    reset_res = api_client.post("/api/demo/reset?reprocess=false")
    assert reset_res.status_code == 200
    assert reset_res.json()["deleted_demo_conversations"] == 22

    remaining = api_client.get("/api/conversations")
    assert remaining.status_code == 200
    assert remaining.json()["total"] == 1
    assert remaining.json()["items"][0]["id"] == custom_data["id"]
    assert remaining.json()["items"][0]["source"] == "user"

    # 6. Test connection diagnostics (without leaking secrets)
    conn = api_client.post("/api/settings/test-connections")
    assert conn.status_code == 200
    assert conn.json()["backend"]["status"] == "Online"
    assert conn.json()["database"]["status"] == "Connected"
    assert conn.json()["pii_detection"]["status"] == "Available"


def test_database_failure_degrades_health_cleanly(api_client: TestClient):
    from sqlalchemy.exc import OperationalError
    from voiceguard.db.session import get_db

    class _BrokenSession:
        def execute(self, *args, **kwargs):
            raise OperationalError("SELECT 1", {}, Exception("db down"))

    def _broken_db():
        yield _BrokenSession()

    app = api_client.app
    orig = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = _broken_db
    try:
        r = api_client.get("/health")
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "degraded"
        assert body["database"]["connected"] is False
    finally:
        if orig is not None:
            app.dependency_overrides[get_db] = orig
