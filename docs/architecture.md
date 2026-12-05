# VoiceGuard Architecture

## Logical Pipeline

VoiceGuard enforces strict separation between **candidate detection**, **independent invariant verification**, **traceable evidence persistence**, and **human compliance review**.

```mermaid
flowchart TD
    A[Voice Agent / Simulator] --> B[FastAPI API Gateway]
    B --> C[Pydantic Input Validation & Normalization]
    C --> D[Idempotency Check - external_call_id & event keys]
    D --> E{Queue Backend}
    E -->|Redis Streams| F[Redis Stream Worker]
    E -->|Inline / Fallback| G[ConversationProcessor]
    F --> G
    G --> H1[Deterministic Rule Engine]
    G --> H2[Presidio PII Detector]
    G --> H3[Hugging Face Toxicity Adapter]
    H1 --> I[Finding Aggregator]
    H2 --> I
    H3 --> I
    I --> J[Optional Gemini Contextual Review]
    J --> K[Independent Invariant Verification Layer]
    K --> L[Evidence Masking & Audit Service]
    L --> M[(PostgreSQL / SQLite)]
    M --> N[Analytics & Summary API]
    N --> O[React Enterprise Dashboard]
```

## Key Design Principles

1. **No AI Sole Authority**: LLMs and toxicity models are strictly advisory or supplementary. Deterministic rules and independent invariants enforce critical financial and consent compliance.
2. **Fail-Safe Degradation (INV-05)**: If an optional or required AI detector is unavailable, disabled when requested, errors out, or times out, VoiceGuard records its status explicitly and blocks an unqualified `PASSED` verdict (`PARTIAL_UNVERIFIED`).
3. **Traceability & Masking (INV-04)**: Every violation links to a specific `Finding`, `TranscriptSegment` or `AgentEvent`, and `AuditLog`. Sensitive PII values are masked before storage in `evidence_text` and `masked_text`.
4. **Concurrency & Idempotency (INV-01, INV-06, INV-07)**: Unique constraints on `external_call_id`, `agent_events.idempotency_key`, `processing_runs.idempotency_key`, and `(conversation_id, fingerprint)` protect against duplicate ingestion or reprocessing, while per-conversation transaction boundaries isolate batch failures.
