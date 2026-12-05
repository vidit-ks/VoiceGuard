# VoiceGuard

**AI Voice Agent Safety & Invariant Verification Platform**  
*Built for the Yubi Engineering Campus Challenge — Problem 4*

---

## 1. Project Overview & Problem Statement

Financial services organizations deploying AI voice agents face severe compliance, privacy, and authorization risks if an agent guarantees investment returns, exposes unmasked PII, executes actions without customer consent, makes misleading claims, uses abusive language, or omits mandatory disclosures. Relying solely on an LLM judge for compliance is unsafe because probabilistic models can hallucinate, time out, or fail silently.

VoiceGuard separates **candidate detection** from **independent invariant verification**, **masked evidence preservation**, and **human compliance review**—with a plain-English interface designed for both non-technical reviewers and engineers.

---

## 2. Key Features

- **Try a Demo Centre**: 22 realistic sample conversations across 10 categories with live **Run Safety Check**, **Expected vs. Actual Comparison**, **Run All Demo Tests** (live Precision/Recall/F1), and **Reset Demo Data** (preserves user submissions).
- **Check Your Own Conversation**: Paste any `Customer:` / `Agent:` transcript for immediate safety checks and plain-English explanations.
- **6 Configurable Detection Policies**: `FIN-001` (Guaranteed Returns), `PII-001` (Sensitive PII Exposure via Microsoft Presidio + regex), `CONSENT-001` (Unauthorized Action), `FIN-002` (Misleading Financial Claims), `SAFE-001` (Abusive/Threatening Language), `DISC-001` (Missing Required Disclosure).
- **7 Independent System Invariants (`INV-01`–`INV-07`)**: Idempotency, Consent Authorization, Critical Finding Preservation, Evidence Traceability, Fail-Safe AI, Batch Isolation, and Reprocessing Safety.
- **Optional AI Integrations**: Modular Hugging Face toxicity adapter (`unitary/toxic-bert`) and Gemini advisory reviewer (`gemini-3.1-flash-lite-preview`), with live **Test Connection** diagnostics in **Settings** and safe fallback when unavailable.

---

## 3. Architecture Diagram & Execution Flow

```mermaid
flowchart TD
    A[User / Voice Agent Simulator] --> B[FastAPI API Gateway]
    B --> C[Pydantic v2 Validation & Normalization]
    C --> D[Idempotency Check - INV-01]
    D --> E{Queue Mode}
    E -->|Redis Streams| F[Stream Worker]
    E -->|Inline / Standalone| G[ConversationProcessor]
    F --> G
    G --> H1[Deterministic Rule Engine + Context Guard]
    G --> H2[Presidio PII Detector]
    G --> H3[Optional HF Toxicity Adapter]
    H1 --> I[Finding Aggregator]
    H2 --> I
    H3 --> I
    I --> J[Optional Gemini Contextual Review]
    J --> K[Independent Invariant Verifier - INV-01..07]
    K --> L[PII Masking & Audit Trail]
    L --> M[(SQLite WAL / PostgreSQL)]
    M --> N[Analytics & Summary API]
    N --> O[React Compliance Dashboard]
```

**Execution Flow**: Requests enter `FastAPI` → validate via Pydantic v2 → ingest idempotently (`external_call_id` & `idempotency_key`) → run all available detectors → pass candidate findings to `InvariantVerifier` → persist masked findings, violations, and audit logs in a single transaction → display plain-English results and collapsible technical details in React.

---

## 4. Technology Stack

- **Backend**: Python 3.11, FastAPI `0.115.8`, Pydantic `2.10.6`, SQLAlchemy `2.0.38`, Alembic `1.14.1`, `psycopg[binary] 3.2.4`, `redis 5.2.1`, `httpx 0.28.1`
- **Detection**: Deterministic Python contextual rules, Microsoft Presidio `2.2.357` + spaCy `3.8.4`, optional Hugging Face Inference Router adapter, optional Gemini REST API reviewer
- **Frontend**: React `18.3.1`, Vite `6.1.0`, Tailwind CSS `3.4.17`, React Router `7.1.5`, Axios `1.7.9`, Lucide React `0.475.0`
- **Testing & Quality**: Pytest `8.3.4`, `fakeredis 2.27.0`, Ruff `0.9.6`

---

## 5. Repository Structure

```text
VoiceGuard/
├── README.md
├── SUBMISSION.md
├── Dockerfile                     # Standalone full-stack multi-stage build (Frontend + Backend)
├── docker-compose.yml             # Full PostgreSQL 16 + Redis 7 + Backend + Worker + Nginx stack
├── Makefile
├── pyproject.toml
├── requirements.lock              # Exact pinned Python lockfile
├── .env.example                   # Safe template without secrets
├── alembic/                       # Database migrations
├── src/
│   └── voiceguard/
│       ├── main.py                # FastAPI lifecycle, auto-seed, SPA static serving
│       ├── config.py              # Pydantic Settings
│       ├── api/routes.py          # REST endpoints
│       ├── core/                  # Exceptions, logging, PII masking
│       ├── db/                    # SQLAlchemy base & WAL/Postgres session config
│       ├── models/entities.py     # ORM schema & constraints
│       ├── schemas/api.py         # Request/response models
│       ├── detection/             # Rule engine, context guard, Presidio, HF, Gemini adapters
│       ├── verification/          # Independent InvariantVerifier (INV-01..INV-07)
│       └── services/              # Ingestion, processor, demo loader, analytics, Redis queue
├── tests/
│   ├── unit/                      # Policy & edge-case unit tests
│   ├── invariants/                # INV-01..INV-07 & concurrency tests
│   └── integration/               # API, DB failure, Demo Centre, Redis Streams tests
├── frontend/                      # React + Vite + Tailwind web application (with package-lock.json)
├── data/
│   ├── sample_conversations.json  # 22 categorized demo scenarios (externalized from logic)
│   ├── evaluation_dataset.json    # 24 labeled standard evaluation cases
│   └── adversarial_evaluation_dataset.json  # 16 unseen adversarial cases
├── benchmarks/
│   ├── evaluation.py              # Precision/Recall/F1 evaluator
│   └── load_test.py               # Multi-scenario load & stress benchmark
└── docs/
    ├── TECHNICAL_DEFENSE.md       # Architecture, trade-offs, failure modes, scalability, Q&A
    ├── EVALUATION_RUNBOOK.md      # 10-step live demo walkthrough
    ├── architecture.md
    └── policies.md
```

---

## 6. One-Command Execution

### Primary Standalone Command (No External Services Required)

```bash
docker build -t voiceguard .
docker run --rm -p 8000:8000 voiceguard
```

This builds the React UI (`npm ci`), installs pinned Python dependencies (`requirements.lock`), runs Alembic migrations automatically, loads the 22 demo conversations, and serves both the web dashboard and API on **http://localhost:8000** (API docs at **http://localhost:8000/docs**).

### Full Multi-Container Stack (PostgreSQL + Redis Streams + Worker + Nginx)

```bash
docker compose up --build
```

Opens the frontend at **http://localhost:3000** and backend at **http://localhost:8000**.

### Local Development Setup

```bash
python -m venv .venv
# Windows: .\.venv\Scripts\Activate.ps1 | macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
alembic upgrade head
uvicorn voiceguard.main:app --reload --host 127.0.0.1 --port 8000

# In a second terminal:
cd frontend && npm ci && npm run dev
```

---

## 7. Environment Variables

Copy `.env.example` to `.env` for local overrides (`.env` is gitignored; never commit real keys):

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./voiceguard.db` | Database DSN (`postgresql+psycopg://...` in Docker Compose) |
| `QUEUE_BACKEND` | `auto` | `auto`, `redis`, or `inline` |
| `PRESIDIO_ENABLED` | `true` | Enables Microsoft Presidio PII detection |
| `HF_ENABLED` | `false` | Enables optional Hugging Face toxicity check (`HF_API_TOKEN` or `HUGGINGFACE_TOKEN`) |
| `HF_MODEL_ID` | `unitary/toxic-bert` | Hugging Face model on `router.huggingface.co` |
| `GEMINI_ENABLED` | `false` | Enables optional Gemini contextual review (`GEMINI_API_KEY`) |
| `GEMINI_MODEL` | `gemini-3.1-flash-lite-preview` | Gemini REST model |
| `AUTO_SEED_DEMO` | `true` | Seeds demo dataset on empty DB startup |

---

## 8. API Documentation

- `GET /health` — Service, database, and detector status
- `GET /api/dashboard/summary` — Live counts, recent conversations/issues, detector health
- `GET /api/conversations` & `POST /api/conversations` — Paginated listing (`source=demo|user`) and idempotent ingestion
- `POST /api/conversations/check-text` — Plain-text transcript parser + full check
- `GET /api/conversations/{id}` & `POST /api/conversations/{id}/process` — Detailed result and reprocessing
- `POST /api/conversations/batch-process` — Batch execution with `INV-06` isolation
- `GET /api/violations`, `GET /api/violations/{id}`, `PATCH /api/violations/{id}/status` — Issues queue & audited review
- `GET /api/demo/scenarios`, `POST /api/demo/run/{id}`, `POST /api/demo/run-all`, `POST /api/demo/reset`, `POST /api/demo/load` — Demo Centre endpoints
- `GET /api/policies`, `PATCH /api/policies/{code}` — Policy configuration
- `GET /api/settings`, `POST /api/settings/test-connections` — Secret-masked diagnostics & live probes

---

## 9. Sample Dataset & Testing

- **Sample Dataset**: [data/sample_conversations.json](data/sample_conversations.json) stores 22 synthetic calls across 10 categories outside detection logic.
- **Automated & Invariant Tests**:
  ```bash
  pytest tests -v
  ```
  Covers policy rules, `INV-01`–`INV-07`, multi-threaded concurrent ingestion and processing races, invalid review status transitions, Gemini timeouts/malformed JSON, DB failures, and `fakeredis` Streams.
- **Accuracy & Adversarial Evaluation**:
  ```bash
  python benchmarks/evaluation.py
  ```
  Evaluates both [data/evaluation_dataset.json](data/evaluation_dataset.json) (24 cases) and [data/adversarial_evaluation_dataset.json](data/adversarial_evaluation_dataset.json) (16 unseen adversarial cases).
- **Performance Benchmark Suite**:
  ```bash
  python benchmarks/load_test.py --suite --count 250
  ```
  Saves reproducible multi-scenario latency, throughput, memory, and queue metrics to [benchmarks/latest_results.json](benchmarks/latest_results.json).

---

## 10. Known Limitations

- Rules and Presidio pipeline currently target English-language text and common US/Indian financial identifiers.
- Implicit euphemisms without explicit guarantee terms (e.g., `"your money only goes up"`) are not caught by deterministic rules alone (`ADV-003`).
- Standalone `docker run` uses SQLite WAL; multi-worker high-concurrency deployments should use `docker compose` (PostgreSQL + Redis Streams).
- See [docs/TECHNICAL_DEFENSE.md](docs/TECHNICAL_DEFENSE.md) and [docs/EVALUATION_RUNBOOK.md](docs/EVALUATION_RUNBOOK.md) for deep technical details.
