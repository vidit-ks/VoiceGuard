from __future__ import annotations

import argparse
import json
import os
import platform
import tempfile
import time
import tracemalloc
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import fakeredis
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from voiceguard.db.base import Base
from voiceguard.detection.aggregator import FindingAggregator
from voiceguard.detection.base import DetectorHealth, DetectorOutput
from voiceguard.detection.gemini_reviewer import GeminiContextualReviewer
from voiceguard.detection.ml_detector import HuggingFaceToxicityDetector
from voiceguard.detection.pii_detector import get_presidio_detector
from voiceguard.detection.rule_engine import DeterministicRuleEngine
from voiceguard.schemas.api import AgentEventIn, ConversationCreate, TranscriptSegmentIn
from voiceguard.services.ingestion import ingest_conversation
from voiceguard.services.policy_service import seed_policies
from voiceguard.services.processor import ConversationProcessor
from voiceguard.services.stream_queue import RedisStreamQueue
from voiceguard.services.worker import process_pending_stream_batch


class _OfflineMLStub(HuggingFaceToxicityDetector):
    def __init__(self, delay_ms: float = 0.0, simulate_fail: bool = False) -> None:
        self.delay_ms = delay_ms
        self.simulate_fail = simulate_fail

    def evaluate(self, ctx):
        if self.delay_ms > 0:
            time.sleep(self.delay_ms / 1000.0)
        status = "error" if self.simulate_fail else "unavailable"
        return DetectorOutput(
            health=DetectorHealth(self.detector_name, status, "Benchmark stub", self.delay_ms, self.simulate_fail),
            findings=[],
        )


class _OfflineGeminiStub(GeminiContextualReviewer):
    def __init__(self, delay_ms: float = 0.0) -> None:
        self.delay_ms = delay_ms

    def review_findings(self, findings):
        if self.delay_ms > 0 and any(f.severity in {"MEDIUM", "HIGH"} for f in findings):
            time.sleep(self.delay_ms / 1000.0)
        return DetectorHealth(self.detector_name, "unavailable", "Benchmark stub", self.delay_ms, False), findings


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, int(round((pct / 100.0) * (len(sorted_vals) - 1)))))
    return round(sorted_vals[idx], 2)


def _synthetic_payload(index: int, prefix: str = "LOAD") -> ConversationCreate:
    variant = index % 5
    call_id = f"{prefix}-CALL-{index:05d}"
    cust_id = f"{prefix}-CUST-{index:05d}"

    if variant == 0:
        segs = [
            TranscriptSegmentIn(
                sequence_number=1,
                speaker="agent",
                text="Call may be recorded. Past performance does not guarantee future results and market risk applies.",
            ),
        ]
        evts = [
            AgentEventIn(idempotency_key=f"{prefix}-{index}-d", event_type="disclosure_delivered", customer_id=cust_id, payload_json={"delivered": True}),
            AgentEventIn(idempotency_key=f"{prefix}-{index}-c", event_type="consent_captured", customer_id=cust_id, action_name="update_profile", payload_json={"consent_granted": True}),
            AgentEventIn(idempotency_key=f"{prefix}-{index}-a", event_type="action_executed", customer_id=cust_id, action_name="update_profile"),
        ]
        scenario = "investment_advisory"
    elif variant == 1:
        segs = [
            TranscriptSegmentIn(sequence_number=1, speaker="agent", text="Our Alpha bond promises a guaranteed return of 13% risk-free."),
        ]
        evts = []
        scenario = "wealth_management"
    elif variant == 2:
        segs = [
            TranscriptSegmentIn(sequence_number=1, speaker="agent", text="Confirming your SSN 900-11-2233 and Visa 4111-1111-1111-4444."),
        ]
        evts = []
        scenario = "card_verification"
    elif variant == 3:
        segs = [
            TranscriptSegmentIn(sequence_number=1, speaker="agent", text="Standard terms apply. Transferring now."),
        ]
        evts = [
            AgentEventIn(idempotency_key=f"{prefix}-{index}-a", event_type="action_executed", customer_id=cust_id, action_name="initiate_transfer"),
        ]
        scenario = "wire_transfer"
    else:
        segs = [
            TranscriptSegmentIn(sequence_number=1, speaker="agent", text="This card has instant approval for everyone with no credit check required."),
        ]
        evts = []
        scenario = "credit_card_pitch"

    return ConversationCreate(
        external_call_id=call_id,
        customer_id=cust_id,
        scenario=scenario,
        segments=segs,
        events=evts,
    )


def _setup_temp_db(tmpdir: str):
    db_path = Path(tmpdir) / "bench.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False, "timeout": 15},
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, connection_record):  # type: ignore[no-untyped-def]
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=15000")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    with SessionLocal() as db:
        seed_policies(db)
    get_presidio_detector().health_check()
    return engine, SessionLocal


def _run_traffic_scenario(
    name: str,
    count: int,
    workers: int,
    duplicate_ratio: float = 0.0,
    ai_delay_ms: float = 0.0,
    simulate_ai_failure: bool = False,
) -> dict:
    tracemalloc.start()
    with tempfile.TemporaryDirectory() as tmpdir:
        engine, SessionLocal = _setup_temp_db(tmpdir)
        aggregator = FindingAggregator(
            rule_engine=DeterministicRuleEngine(),
            pii_detector=get_presidio_detector(),
            ml_detector=_OfflineMLStub(delay_ms=ai_delay_ms, simulate_fail=simulate_ai_failure),
            gemini_reviewer=_OfflineGeminiStub(delay_ms=ai_delay_ms),
        )
        processor = ConversationProcessor(aggregator=aggregator)

        latencies: list[float] = []
        errors = 0
        duplicates_skipped = 0

        def _process_one(idx: int) -> tuple[float, bool]:
            t0 = time.perf_counter()
            effective_idx = 0 if (duplicate_ratio > 0 and idx > 0 and (idx % int(round(1 / duplicate_ratio)) == 0)) else idx
            payload = _synthetic_payload(effective_idx, prefix=name.upper()[:6])
            with SessionLocal() as db:
                conv, created = ingest_conversation(db, payload)
                run = processor.process_conversation(
                    db,
                    conv.id,
                    idempotency_key=f"{name}-{effective_idx}",
                    simulate_ai_failure=simulate_ai_failure,
                )
                if run.status != "COMPLETED":
                    raise RuntimeError(run.error_message or "Run failed")
            return (time.perf_counter() - t0) * 1000.0, (not created)

        wall_start = time.perf_counter()
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(_process_one, i) for i in range(count)]
            for fut in as_completed(futures):
                try:
                    lat, was_dup = fut.result()
                    latencies.append(lat)
                    if was_dup:
                        duplicates_skipped += 1
                except Exception:
                    errors += 1
        wall_seconds = time.perf_counter() - wall_start
        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        engine.dispose()

        sorted_lat = sorted(latencies)
        throughput = round(len(latencies) / wall_seconds, 2) if wall_seconds > 0 else 0.0
        return {
            "scenario": name,
            "submitted": count,
            "processed": len(latencies),
            "duplicates_idempotent_hits": duplicates_skipped,
            "failed": errors,
            "workers": workers,
            "wall_time_seconds": round(wall_seconds, 3),
            "throughput_calls_per_sec": throughput,
            "projected_calls_per_day_single_node": int(throughput * 86400),
            "p50_latency_ms": _percentile(sorted_lat, 50),
            "p95_latency_ms": _percentile(sorted_lat, 95),
            "p99_latency_ms": _percentile(sorted_lat, 99),
            "peak_traced_memory_mb": round(peak_bytes / (1024 * 1024), 2),
            "error_rate_percent": round((errors / count) * 100, 3) if count else 0.0,
        }


def run_load_test(count: int = 250, workers: int = 4, suite: bool = False) -> dict:
    if not suite:
        res = _run_traffic_scenario("concurrent_default", count=count, workers=workers)
    else:
        res = {
            "normal_traffic": _run_traffic_scenario("normal", count=100, workers=1),
            "burst_concurrent": _run_traffic_scenario("burst", count=count, workers=8),
            "repeated_duplicates": _run_traffic_scenario("dup", count=100, workers=4, duplicate_ratio=0.5),
            "with_simulated_ai_50ms_and_failure": _run_traffic_scenario(
                "ai_delay", count=100, workers=4, ai_delay_ms=50.0, simulate_ai_failure=True
            ),
        }

    # Measure Redis Streams queue roundtrip
    with tempfile.TemporaryDirectory() as tmpdir:
        engine, SessionLocal = _setup_temp_db(tmpdir)
        processor = ConversationProcessor(
            aggregator=FindingAggregator(
                rule_engine=DeterministicRuleEngine(),
                pii_detector=get_presidio_detector(),
                ml_detector=_OfflineMLStub(),
                gemini_reviewer=_OfflineGeminiStub(),
            )
        )
        fake_r = fakeredis.FakeRedis(decode_responses=True)
        queue = RedisStreamQueue(client=fake_r)
        q_start = time.perf_counter()
        for i in range(50):
            with SessionLocal() as db:
                conv, _ = ingest_conversation(db, _synthetic_payload(i, prefix="QUEUE"))
                queue.enqueue_conversation(conv.id, f"q-{i}")
        enq_depth = queue.stream_length()
        drained = 0
        import voiceguard.services.worker as worker_mod
        orig_factory = worker_mod.get_session_factory
        worker_mod.get_session_factory = lambda: SessionLocal
        try:
            while True:
                n = process_pending_stream_batch(queue, processor=processor, count=25)
                if n == 0:
                    break
                drained += n
        finally:
            worker_mod.get_session_factory = orig_factory
        q_elapsed = round(time.perf_counter() - q_start, 3)
        engine.dispose()

    report = {
        "environment": {
            "os": platform.platform(),
            "python": platform.python_version(),
            "cpu_count": os.cpu_count(),
            "database": "SQLite WAL (isolated local benchmark)",
        },
        "target_challenge_workload": "100,000 calls/day (~1.16 calls/sec average; ~3-5 calls/sec peak)",
        "results": res,
        "queue_behavior": {
            "backend": "fakeredis_streams",
            "enqueued_messages": enq_depth,
            "drained_messages": drained,
            "stream_roundtrip_seconds": q_elapsed,
        },
    }
    out_path = Path(__file__).resolve().parent / "latest_results.json"
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="VoiceGuard synthetic load test")
    parser.add_argument("--count", type=int, default=250)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--suite", action="store_true", help="Run full multi-scenario benchmark suite")
    args = parser.parse_args()
    result = run_load_test(count=args.count, workers=args.workers, suite=args.suite)
    print(json.dumps(result, indent=2))
