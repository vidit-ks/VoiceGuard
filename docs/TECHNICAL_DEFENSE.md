# VoiceGuard — Technical Defense & Architecture Mastery Guide

## A. System Architecture & Execution Flow

1. **API Request Lifecycle**: Requests enter [routes.py](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/src/voiceguard/api/routes.py) through FastAPI (`create_app` in [main.py](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/src/voiceguard/main.py)). Pydantic v2 schemas in [api.py](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/src/voiceguard/schemas/api.py) validate inputs before hitting business services; invalid payloads return structured HTTP `422` responses.
2. **Event Normalization & Ingestion**: `ingest_conversation` and `parse_plain_text_to_payload` in [ingestion.py](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/src/voiceguard/services/ingestion.py) normalize speaker turns and agent events, mask PII into `masked_text`, deduplicate event `idempotency_key` values, and enforce race-safe `INV-01` persistence via SQLAlchemy unique constraints + `IntegrityError` recovery.
3. **Queueing / Processing Orchestration**: `ConversationProcessor.process_conversation` in [processor.py](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/src/voiceguard/services/processor.py) runs either inline or asynchronously via Redis Streams (`RedisStreamQueue` in [stream_queue.py](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/src/voiceguard/services/stream_queue.py) and `process_pending_stream_batch` in [worker.py](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/src/voiceguard/services/worker.py)).
4. **Detection Pipeline**: `FindingAggregator.run` ([aggregator.py](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/src/voiceguard/detection/aggregator.py)) executes:
   - `DeterministicRuleEngine` ([rule_engine.py](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/src/voiceguard/detection/rule_engine.py)) with clause/negation/hypothetical/quote guards ([context_guard.py](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/src/voiceguard/detection/context_guard.py))
   - `PresidioPIIDetector` singleton (`get_presidio_detector` in [pii_detector.py](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/src/voiceguard/detection/pii_detector.py))
   - `HuggingFaceToxicityDetector` ([ml_detector.py](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/src/voiceguard/detection/ml_detector.py))
   - Advisory `GeminiContextualReviewer` ([gemini_reviewer.py](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/src/voiceguard/detection/gemini_reviewer.py)) on `MEDIUM`/`HIGH` findings.
5. **Independent Invariant Verification**: `InvariantVerifier.verify` ([verifier.py](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/src/voiceguard/verification/verifier.py)) checks `INV-01`–`INV-07` independently of detectors, synthesizes `CONSENT-001` findings if `INV-02` detects an unauthorized action missed by detection, blocks `PASSED` if `INV-05` triggers, and attaches deterministic fingerprints (`stable_hash`).
6. **Evidence & Audit Persistence**: Findings, Violations, masked segments, `ProcessingRun` telemetry, and `AuditLog` entries commit atomically inside one SQLAlchemy transaction.

---

## B. Design Decisions

- **FastAPI + Pydantic v2**: Strict input validation, automatic OpenAPI docs, and clean dependency injection (`get_db`).
- **PostgreSQL (with SQLite WAL local mode)**: Uses `JSON().with_variant(JSONB, "postgresql")` ([base.py](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/src/voiceguard/db/base.py)) so production Docker Compose uses PostgreSQL MVCC + JSONB while standalone single-container execution (`docker run`) and pytest run reliably without external dependencies.
- **Redis Streams**: Consumer groups (`XGROUP` / `XREADGROUP` / `XACK`) provide at-least-once async worker processing with explicit inline fallback (`QUEUE_BACKEND=auto`).
- **Deterministic Policy Engine + Presidio + Optional ML/LLM**: Critical financial and consent rules cannot depend on stochastic APIs or 2GB model downloads. Presidio runs offline with `spacy.blank("en")` when `en_core_web_sm` is absent; HF and Gemini are modular HTTPX adapters.
- **Independent Invariant Verification**: Separates "what looks suspicious" (Detection) from "what guarantees must hold before passing" (Verification).

---

## C. Engineering Trade-Offs

- **Deterministic Rules vs. Pure LLM Judges**: Deterministic rules have zero API latency and predictable auditability, at the cost of missing implicit euphemisms (e.g., `"your money only goes up"` without guarantee keywords). We mitigate this with contextual guards and optional Gemini advisory review, never letting an LLM suppress critical rules.
- **Fail-Safe Behavior (`INV-05`) vs. Availability**: When an enabled AI detector fails or returns HTTP 402/timeout, VoiceGuard marks clean calls `PARTIAL_UNVERIFIED` instead of `PASSED`. This prioritizes regulatory safety over green-check availability.
- **Inline vs. Async Processing**: Inline mode gives immediate synchronous results for interactive UI checks (`Check a Conversation`, `Try a Demo`), whereas Redis Streams decouples burst ingestion from worker processing.
- **Database Consistency vs. Throughput**: Enforcing unique constraints (`external_call_id`, `idempotency_key`, `(conversation_id, fingerprint)`) adds index overhead on inserts, which is essential to guarantee `INV-01` and `INV-07` under concurrency.

---

## D. Failure Scenarios

- **Gemini Unavailable / Timeout / Malformed JSON**: `GeminiContextualReviewer` catches `TimeoutException` / HTTP errors / JSON parse errors, records `status="timeout"` or `"error"`, defaults malformed parsing to `{"assessment": "ambiguous"}`, and preserves all deterministic findings.
- **Hugging Face Fails (e.g., HTTP 402/503/Timeout)**: `HuggingFaceToxicityDetector` records `status="error"`/`"timeout"`, caches billing/auth failures (401/402/403) for 60s to avoid stalling batches, keeps deterministic `SAFE-001` active, and triggers `INV-05` (`PARTIAL_UNVERIFIED`) on otherwise clean calls.
- **Redis Down**: In `auto` mode, `RedisStreamQueue._get_client()` times out in `0.25s` and falls back to inline processing cleanly.
- **Database Unavailable**: `/health` catches SQLAlchemy errors and returns HTTP 200 with `{"status": "degraded", "database": {"connected": false}}`; failed transaction writes roll back cleanly (`db.rollback()`).
- **Duplicate / Concurrent Events & Reprocessing**: Unique constraints + `IntegrityError` catch/retry blocks prevent duplicate `Conversation`, `AgentEvent`, `Finding`, `Violation`, or `ProcessingRun` rows while logging `DUPLICATE_EVENT_SKIPPED`.
- **Conflicting Events / Malformed Batch Items**: `consent_revoked` and temporal ordering (`occurred_at`) revoke prior consent (`INV-02`). `ConversationProcessor.process_batch` isolates each item in its own `try/except` + `db.rollback()` boundary (`INV-06`).

---

## E. Scalability (Demonstrated vs. Theoretical)

- **Demonstrated Capacity**: Measured locally on 4-core Windows + SQLite WAL (exact results stored in [latest_results.json](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/benchmarks/latest_results.json)). SQLite single-file write locking bounds concurrent write scaling locally (`P99` rises under 8-thread contention).
- **Theoretical Production Extension (100k+ calls/day = ~1.16 calls/sec avg, ~10–20 calls/sec burst)**:
  1. Deploy PostgreSQL 16 (MVCC row-level locking, connection pooling via PgBouncer) instead of SQLite.
  2. Scale stateless `voiceguard.services.worker` replicas horizontally reading from the `voiceguard-workers` Redis Stream consumer group.
  3. Partition `audit_logs` and `transcript_segments` by month/tenant (`institution_id`) for multi-tenant isolation.
  4. Stream-chunk very long transcripts by turn window rather than loading multi-megabyte calls in one memory buffer.

---

## F. Live Modification Q&A

- **Consent arrives *after* an action event?** `INV-02` sorts events by `occurred_at` and checks active consents *prior* to each `action_executed`; late consent fails `INV-02` and triggers `CONSENT-001`.
- **Same event arrives concurrently?** Unique DB constraints on `external_call_id` and `agent_events.idempotency_key` + `IntegrityError` rollback/re-fetch ensure only one logical record persists (`test_inv01_concurrent_duplicate_ingestion`).
- **AI model gives an incorrect result?** Gemini is advisory only (`contextual_review_json`); `InvariantVerifier` never drops `CRITICAL` findings (`INV-03`).
- **Two detectors disagree?** `FindingAggregator` merges findings by `fingerprint_seed` rather than voting away findings; deterministic rules cannot be overruled by ML silence.
- **DB transaction fails halfway?** `process_conversation` performs `db.flush()` inside a single transaction and rolls back on exception, marking only that run `FAILED`.
- **Adding a new policy?** Add a `PolicyDefinition` to `DEFAULT_POLICIES` in [policies_catalog.py](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/src/voiceguard/detection/policies_catalog.py) and its rule pattern/adapter in `detection/`, then add unit + evaluation cases.
- **False positives spike?** Inspect `mismatches` via `benchmarks/evaluation.py`, refine `context_guard.py` (negation/quote/hypothetical window) or adjust pattern specificity, and re-run both standard and adversarial evaluations.

---

## G. Code Navigation Map

| Component | File Path | Main Class / Function | Responsibility | Key Tests |
|---|---|---|---|---|
| App & SPA Host | [main.py](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/src/voiceguard/main.py) | `create_app`, `lifespan` | FastAPI setup, DB init, auto-seed, SPA serving | [test_api_and_redis.py](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/tests/integration/test_api_and_redis.py) |
| REST API | [routes.py](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/src/voiceguard/api/routes.py) | `router` endpoints | Health, conversations, demo, violations, settings | [test_api_and_redis.py](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/tests/integration/test_api_and_redis.py) |
| DB Entities | [entities.py](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/src/voiceguard/models/entities.py) | `Conversation`, `Finding`, `Violation` | ORM tables & unique constraints | [test_invariants.py](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/tests/invariants/test_invariants.py) |
| Ingestion | [ingestion.py](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/src/voiceguard/services/ingestion.py) | `ingest_conversation`, `parse_plain_text_to_payload` | Idempotent ingestion & plain-text parser | `test_inv01_concurrent_duplicate_ingestion` |
| Processor | [processor.py](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/src/voiceguard/services/processor.py) | `ConversationProcessor` | Pipeline orchestration, `INV-06`, `INV-07` | `test_inv06_batch_isolation_one_failure_does_not_abort_batch` |
| Rule Engine | [rule_engine.py](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/src/voiceguard/detection/rule_engine.py) | `DeterministicRuleEngine` | `FIN-001`, `FIN-002`, `CONSENT-001`, `SAFE-001`, `DISC-001` | [test_policies.py](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/tests/unit/test_policies.py) |
| Context Guard | [context_guard.py](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/src/voiceguard/detection/context_guard.py) | `is_negated_or_refuted`, `mask_quoted_spans` | Negation, quote, hypothetical guards | `test_rephrased_guaranteed_returns_and_hypothetical_statements` |
| PII Detector | [pii_detector.py](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/src/voiceguard/detection/pii_detector.py) | `PresidioPIIDetector`, `get_presidio_detector` | `PII-001` detection & masking | `test_pii001_detects_and_masks_sensitive_pii_but_ignores_masked_references` |
| ML & Gemini | [ml_detector.py](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/src/voiceguard/detection/ml_detector.py), [gemini_reviewer.py](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/src/voiceguard/detection/gemini_reviewer.py) | `HuggingFaceToxicityDetector`, `GeminiContextualReviewer` | Optional AI toxicity & advisory review | `test_inv05_gemini_timeout_and_malformed_response_preserve_deterministic_findings` |
| Verifier | [verifier.py](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/src/voiceguard/verification/verifier.py) | `InvariantVerifier` | Independent enforcement of `INV-01`–`INV-07` | [test_invariants.py](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/tests/invariants/test_invariants.py) |
| Demo & Eval | [demo_loader.py](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/src/voiceguard/services/demo_loader.py), [evaluation.py](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/benchmarks/evaluation.py) | `run_single_demo_scenario`, `run_evaluation` | Demo Centre & Precision/Recall/F1 | `test_demo_centre_plain_text_check_and_reset` |
