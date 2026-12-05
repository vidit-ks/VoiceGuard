# VoiceGuard — Submission Summary

- **Problem Number & Title**: Problem 4 – AI Voice Agent Safety & Invariant Verification
- **Candidate Name**: Vidit Kumar Singh
- **Institution**: Vellore Institute of Technology Bhopal, Madhya Pradesh
- **Roll Identifier**: 23BAI10196
- **GitHub Repository Link**: https://github.com/vidit-ks/VoiceGuard
- **Target Commit Hash**: `74f855f31de7e4176329671e1e2d21d21f19cadd`

## 1. Problem Definition
Financial AI voice agents create compliance, privacy, and authorization risks when promising guaranteed returns, exposing PII, acting without consent, omitting disclosures, or using abusive language. Sole reliance on an LLM judge is unsafe because models hallucinate, time out, or fail silently. VoiceGuard separates detection from independent invariant verification and evidence preservation.

## 2. Solution Approach with Use Case
VoiceGuard monitors simulated financial call transcripts and lifecycle events (`consent_captured`, `consent_revoked`, `action_executed`, `disclosure_delivered`). Candidate findings come from deterministic rules, Microsoft Presidio, an optional Hugging Face toxicity adapter, and optional Gemini review. An independent verifier enforces `INV-01`–`INV-07`, masks PII in stored evidence, writes audit logs, and supports human review.

## 3. User Interface Design wherever applicable
A React 18 + Tailwind dashboard provides seven plain-English views:
- **Home**: Live DB counts (`Conversations Checked`, `Issues Found`, `Critical Issues`, `Conversations Without Detected Issues`) and empty states.
- **Try a Demo**: 22 scenarios across 10 categories with **Run Safety Check** (Expected vs. Actual comparison), **Run All Demo Tests** (Precision/Recall/F1), and **Reset Demo Data** (preserves user submissions).
- **Check a Conversation**: Parses `Customer:`/`Agent:` text (`POST /api/conversations/check-text`).
- **All Conversations & Result View**: Verdicts, highlighted masked transcripts, verification outcomes, and collapsible **Technical Details**.
- **Issues Found, How It Works & Settings**: Audited review preserving evidence, 5-step explainer, and secret-safe **Test Connection** probes.

## 4. System Architecture & Technical Approach
- **API & Storage**: FastAPI, Pydantic v2, SQLAlchemy 2, Alembic (`0001_initial_schema.py`, 8 tables) with `JSON().with_variant(JSONB, "postgresql")`—tested on SQLite WAL; configured for PostgreSQL 16 in `docker-compose.yml` (unexecuted locally without Docker).
- **Queueing**: `RedisStreamQueue` (`XADD`/`XREADGROUP`/`XACK`) verified via `fakeredis`, with `0.25s` inline fallback (`QUEUE_BACKEND=auto`).
- **Detectors**: Contextual rules (`rule_engine.py`) enforce speaker scoping, sub-clause negation, quotes, and hypotheticals. `PresidioPIIDetector` falls back to `spacy.blank("en")`. Optional `HuggingFaceToxicityDetector` (`router.huggingface.co`) and `GeminiContextualReviewer` (`gemini-3.1-flash-lite-preview`) are supporting/advisory only; deterministic rules govern critical policies (`FIN-001`, `PII-001`, `CONSENT-001`).

## 5. Invariants, Concurrency & Edge Conditions
`InvariantVerifier` and DB unique constraints enforce seven invariants across 24 pytest tests:
- **INV-01**: Unique keys (`external_call_id`, `agent_events.idempotency_key`, `processing_runs.idempotency_key`) plus `IntegrityError` recovery block sequential and 6-thread concurrent duplicates.
- **INV-02**: Sorts events by `occurred_at`; requires `ConsentGranted AND CorrectCustomer AND CorrectAction` before `action_executed`, catching missing, mismatched, late, or revoked consent.
- **INV-03**: Preserves critical findings, rejects invalid transitions (`422`), and audits `VIOLATION_STATUS_UPDATED`.
- **INV-04**: Links findings to non-empty masked evidence and segment/event IDs.
- **INV-05**: Blocks `PASSED` (`PARTIAL_UNVERIFIED`) on AI errors, timeouts, or malformed JSON while retaining deterministic findings.
- **INV-06**: Isolates batch failures per transaction.
- **INV-07**: Lock-free detection, `(conversation_id, fingerprint)` upserts, and retries prevent duplicate violations under 4-thread reprocessing.

## 6. Empirical Benchmarks & Performance Metrics
Measured on `d109ffd` code; results stored in `74f855f` (Windows 10, 4 CPUs, Python 3.11.9, SQLite WAL, offline AI stubs):
- **Tests**: `24/24` passing (`9` unit, `10` invariant/concurrency, `5` API/`fakeredis`/DB-failure).
- **Standard Eval** (`24` cases): `TP=20, FP=2, FN=0, Precision=0.9091, Recall=1.0000, F1=0.9524` (`EVAL-023` overlapped `FIN-001`/`DISC-001`).
- **Adversarial Eval** (`16` unseen cases): `TP=11, FP=0, FN=1, Precision=1.0000, Recall=0.9167, F1=0.9565` (`ADV-003` missed).
- **Load Suite** (`benchmarks/load_test.py --suite`): Normal (`100`, `1` worker): `13.97/s`, `P50=66.16 ms`, `P99=194.81 ms`, `0%` err, `38.25 MB` peak. Burst (`250`, `8` workers): `14.71/s`, `P50=159.23 ms`, `P99=5747.01 ms`, `0%` err. Duplicates (`100`, `49` dups, `4` workers): `23.39/s`, `P99=1532.12 ms`. `50ms` AI delay (`100`, `4` workers): `12.97/s`, `P50=259.39 ms`, `P99=805.88 ms`. `fakeredis` Streams drained `50` jobs in `1.22s`.

## 7. Trade-Off Analysis & Scalability Limits
- **10x Workload & Bottlenecks**: SQLite single-writer locking raised 8-thread `P99` to `5747 ms`. Sustaining 10x traffic (~1M calls/day) requires PostgreSQL MVCC, pooling, and horizontal Redis workers instead of SQLite.
- **Fail-Safe Strictness**: Live probes confirmed Gemini `200 OK`, while Hugging Face returned `HTTP 402` (credits required), causing `INV-05` to mark safe calls `PARTIAL_UNVERIFIED` when `HF_ENABLED=true`.
- **Rule Limits**: Deterministic patterns miss implicit wording (`ADV-003`).

## 8. AI Assistance Audit Log (Mandatory)
- **Development Tools**:
  - **Coding Assistant**: Google Antigravity IDE using Gemini 4 Hydrogen.
  - **Development Guidance**: ChatGPT (OpenAI) for architecture planning, technical explanations, development guidance, and reviewing implementation decisions.
- **Runtime Integrations** (separate from development tools):
  - **Gemini 3.1 Flash Lite Preview** – contextual review.
  - **Hugging Face `unitary/toxic-bert`** – toxicity detection.
  - **Microsoft Presidio** (`spacy:blank_en`) – non-LLM rule/NLP PII detection.
- **Defect & Fix**: Generated masking in `core/masking.py` and `pii_detector.py` corrupted `"4111-1111-1111-1234"` to `"[MASKED_NATIONAL_ID]-1234"` and `"account number 987654321012"` to `"account **mber [MASKED_NATIONAL_ID]"`, leaving `CVV 742` unmasked. Inspecting `Finding` rows showed `_AADHAAR_RE` ran before `_CARD_RE` without digit boundaries and `_ACCOUNT_RE` matched `"number"` without digits. Reordering `_CARD_RE` first, adding digit lookarounds, requiring digits in `_ACCOUNT_RE`, and adding `_SECRET_CODE_RE` fixed masking, verified by `test_pii001_detects_and_masks_sensitive_pii_but_ignores_masked_references` (`tests/unit/test_policies.py`).
