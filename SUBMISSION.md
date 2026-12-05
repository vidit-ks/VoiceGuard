# VoiceGuard — Submission Summary

## 1. Problem Definition
Financial institutions deploying AI voice agents face regulatory, privacy, and authorization risks when agents promise guaranteed market returns, expose unmasked PII, execute account mutations without explicit consent, omit mandatory disclosures, or use abusive language. Relying solely on an LLM judge for compliance is unsafe because probabilistic models can hallucinate, fail, or treat timeouts as compliant passes. VoiceGuard separates heuristic/AI detection from independent invariant verification and traceable evidence preservation.

## 2. Solution Approach / Use Case
VoiceGuard ingests voice-agent transcripts and structured lifecycle events (`consent_captured`, `consent_revoked`, `action_executed`, `disclosure_delivered`) via FastAPI. A modular pipeline executes contextual deterministic rules, Microsoft Presidio PII detection, an optional Hugging Face toxicity adapter, and optional Gemini contextual review. An independent verification layer checks invariants `INV-01`–`INV-07`, masks PII in stored evidence, writes audit logs, and exposes a plain-English compliance workflow.

## 3. UI
The React + Tailwind dashboard provides a non-technical, plain-English SaaS experience across seven compact views:
- **Home**: Displays live database metrics (`Conversations Checked`, `Issues Found`, `Critical Issues`, `Conversations Without Detected Issues`), primary **Try a Demo** and **Check Your Own Conversation** actions, recent activity, and service status.
- **Try a Demo**: 22 externalized scenarios across 10 categories with **Run Safety Check**, **Expected vs. Actual Comparison**, **Run All Demo Tests** (live Precision/Recall/F1), and **Reset Demo Data** (preserves user submissions).
- **Check a Conversation**: Paste `Customer:` / `Agent:` transcripts for immediate full-pipeline checks.
- **All Conversations & Conversation Result**: Plain-English verdicts, highlighted masked transcripts, safety verification outcomes, and collapsible **Technical Details**.
- **Issues Found, How It Works & Settings**: Audited review workflow preserving critical evidence, 5-step visual explainer, and live **Test Connection** probes without exposing secrets.

## 4. System Architecture / Technical Approach
- **API & Storage**: FastAPI + Pydantic v2 + SQLAlchemy 2 + Alembic (`PostgreSQL 16` + `JSONB` in Docker Compose; `SQLite` WAL mode for standalone Docker/local runs).
- **Queueing**: Redis Streams (`XADD`/`XREADGROUP`/`XACK`) for async workers with `0.25s` timeout inline fallback (`QUEUE_BACKEND=auto`).
- **Detectors**: Contextual rule engine (speaker scoping, sub-clause negation window, quoted-span masking, hypothetical guard), singleton `PresidioPIIDetector` (`spacy.blank("en")` fallback), HTTPX Hugging Face adapter (`router.huggingface.co`), and Gemini REST reviewer (`gemini-3.1-flash-lite-preview`).

## 5. Invariants / Concurrency / Edge Conditions
All seven invariants are enforced in code/DB constraints and verified by 24 pytest tests:
- **INV-01 (Idempotency)**: Unique constraints + `IntegrityError` recovery prevent duplicate events, runs, or concurrent ingestion races.
- **INV-02 (Consent)**: Verifies `ConsentGranted AND CorrectCustomer AND CorrectAction` temporally prior to `action_executed`, rejecting late, mismatched, or revoked consent.
- **INV-03 (Critical Preservation)**: Critical findings cannot disappear or be marked compliant; review updates are rejected on invalid states (`422`) and audited.
- **INV-04 (Evidence Traceability)**: Every violation links to traceable masked transcript or event evidence.
- **INV-05 (Fail-Safe AI)**: AI timeouts, malformed JSON, or HTTP errors block `PASSED`, yielding `PARTIAL_UNVERIFIED` while preserving deterministic findings.
- **INV-06 (Batch Isolation)**: Per-conversation transaction boundaries isolate failures.
- **INV-07 (Reprocessing Safety)**: Deterministic `(conversation_id, fingerprint)` upserts + lock-free detection prevent duplicate violations under concurrent reprocessing.

## 6. Empirical Benchmarks
Measured on Windows 10 (4 CPUs, Python 3.11.9, SQLite WAL):
- **Automated Suite**: `24/24` pytest cases passing (`unit`, `invariants` including concurrency races, `integration` with `fakeredis` Streams & DB failure).
- **Standard Evaluation (`24` cases)**: `TP=20, FP=2, FN=0, Precision=0.9091, Recall=1.0000, F1=0.9524` (`EVAL-023` legitimately overlapped `FIN-001` & `DISC-001`).
- **Adversarial Evaluation (`16` unseen cases)**: `TP=11, FP=0, FN=1, Precision=1.0000, Recall=0.9167, F1=0.9565` (only implicit euphemism `ADV-003` missed).
- **Load Suite (`benchmarks/load_test.py --suite`)**: Normal (`100` calls, `1` worker): `14.86 calls/s`, `P50=63.03 ms`, `P99=169.37 ms`, `0%` error, `38.25 MB` peak traced memory. Burst (`250` calls, `8` workers): `15.46 calls/s`, `P50=160.06 ms`, `P99=6311.04 ms`, `0%` error. With `50ms` simulated AI delay: `10.66 calls/s`, `P50=281.21 ms`. Redis Streams drained `50` jobs in `1.391s`.

## 7. Trade-Offs / Scalability Limits
- **Docker Startup vs. Heavy Weights**: Avoids multi-GB local model downloads; ML toxicity relies on Hugging Face Inference Router (`HF_ENABLED=true`).
- **SQLite vs. PostgreSQL**: Lock-free detection improved 8-thread SQLite P99 from `9491 ms` to `6311 ms` with `0%` errors, but single-file write locking still bounds burst tail latency; production uses PostgreSQL MVCC and horizontal Redis workers.
- **Rule Boundaries**: English deterministic rules cannot detect implicit euphemisms (`ADV-003`) without semantic models.

## 8. AI Assistance Audit Log
During sample validation, generated PII masking code in `core/masking.py` and `pii_detector.py` corrupted evidence: `"4111-1111-1111-1234"` became `"[MASKED_NATIONAL_ID]-1234"` and `"account number 987654321012"` became `"account **mber [MASKED_NATIONAL_ID]"`, leaving `CVV 742` unmasked. Inspecting `Finding` rows showed `_AADHAAR_RE` ran before `_CARD_RE` without digit boundaries, and `_ACCOUNT_RE` matched `"number"` because it did not require digits. Reordering `_CARD_RE` first, enforcing digit lookarounds, requiring digits in `_ACCOUNT_RE`, and adding `_SECRET_CODE_RE` fixed all masking defects.
