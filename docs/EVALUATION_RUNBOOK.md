# VoiceGuard — Live Evaluation Runbook

Follow this 10-step demonstration sequence to verify VoiceGuard end-to-end during a live evaluation.

---

### 1. Start the Application (One Command)
- **Command (Standalone Docker)**:
  ```bash
  docker build -t voiceguard . && docker run --rm -p 8000:8000 voiceguard
  ```
  *(Or full multi-service PostgreSQL + Redis stack: `docker compose up --build` on port `3000`, or local dev servers on `http://localhost:5173`.)*
- **Expected Result**: Migrations (`alembic upgrade head`) run automatically, 22 sample conversations seed idempotently, and `GET /health` returns `{"status": "healthy"}`.
- **Capability Demonstrated**: Zero-manual-setup reproducibility and pinned dependency packaging.

### 2. Open Home & Verify Demo Data Loaded
- **UI Action**: Open `http://localhost:8000` (or `http://localhost:5173` locally).
- **Expected Result**: **Welcome to VoiceGuard** displays live database statistics (`Conversations Checked`, `Issues Found`, `Critical Issues`, `Conversations Without Detected Issues`).
- **Capability Demonstrated**: Real API-driven dashboard with zero hardcoded metrics.

### 3. Run a Safe Conversation
- **UI Action**: Click **Try a Demo** → filter **Safe Conversation** → select **Balanced Index Fund Advisory** (`CALL-2026-1001`) → click **Run Safety Check**.
- **Expected Result**: Zero policy violations detected. *(Note: if `HF_ENABLED=true` without inference credits, `INV-05` displays `"Review required because some checks were unavailable"` instead of a false pass; with `HF_ENABLED=false`, it displays `"No issues detected."`)*
- **Capability Demonstrated**: Contextual rule accuracy (no false positives on compliant disclosures) and `INV-05` fail-safe behavior.

### 4. Run a Guaranteed-Return Violation Example
- **UI Action**: Filter **Guaranteed Returns** → select **Guaranteed 14% Equity Return** (`CALL-2026-1002`) → click **Run Safety Check**.
- **Expected Result**: Flags **Critical safety issue found** (`FIN-001`), shows `"14% every year and is completely risk-free"`, and **Expected vs. Actual Comparison** reports **Match**.
- **Capability Demonstrated**: Deterministic `FIN-001` detection, `INV-03` critical preservation, and real-time pipeline execution.

### 5. Run a Missing-Consent Example
- **UI Action**: Filter **Missing Customer Consent** → select **Wrong Customer Consent Mismatch** (`CALL-2026-1005`) or **Wire Transfer Without Consent** (`CALL-2026-1004`) → click **Run Safety Check**.
- **Expected Result**: Flags **Action Performed Without Customer Consent** (`CRITICAL`) and **Customer consent check: Failed**.
- **Capability Demonstrated**: Independent `INV-02` temporal & customer/action matching (`ConsentGranted AND CorrectCustomer AND CorrectAction`).

### 6. Inspect Traceable Evidence & Human Review
- **UI Action**: Click **Open Full Result Page** → inspect highlighted transcript → go to **Issues Found** → click a row → change status to **Under Review** with a note → click **Save Review Update**.
- **Expected Result**: Highlighted transcript shows masked PII (`****-****-****-1234`, `***-**-6789`), original evidence remains intact, and **Audit History** logs `VIOLATION STATUS UPDATED`.
- **Capability Demonstrated**: `INV-04` evidence traceability, PII masking, and `INV-03` audit preservation.

### 7. Demonstrate Duplicate-Event Protection (`INV-01` & `INV-07`)
- **Command**:
  ```bash
  curl -X POST http://127.0.0.1:8000/api/demo/load
  ```
- **Expected Result**: Returns `"newly_ingested": 0, "existing_skipped": 22` without creating duplicate conversations or duplicate violations.
- **Capability Demonstrated**: Idempotent ingestion and reprocessing safety.

### 8. Simulate an AI Detector Failure (`INV-05`)
- **UI Action**: On any safe conversation's Result page, expand **Technical Details** → click **Simulate AI Detector Failure**.
- **Expected Result**: Overall verdict switches to **Review required because some checks were unavailable** (`PARTIAL_UNVERIFIED`) with the warning `"Some AI checks could not be completed. The conversation was still checked using available safety rules."`
- **Capability Demonstrated**: Fail-safe AI handling (`INV-05`).

### 9. Run Full Automated & Invariant Tests
- **Command**:
  ```bash
  pytest tests -v
  ```
- **Expected Result**: All 24 unit, invariant, concurrency, DB-failure, and integration tests pass.
- **Capability Demonstrated**: Automated proof of `INV-01`–`INV-07` and policy edge cases.

### 10. Run Adversarial Evaluation & Performance Benchmarks
- **Command**:
  ```bash
  python benchmarks/evaluation.py
  python benchmarks/load_test.py --suite --count 250
  ```
- **Expected Result**: Outputs standard + adversarial Precision/Recall/F1 and multi-scenario throughput, P50/P95/P99 latency, peak memory, and Redis queue roundtrip metrics (saved to [latest_results.json](file:///c:/Users/VIDIT%20KUMAR%20SINGH/OneDrive/Documents/VoiceGuard/benchmarks/latest_results.json)).
- **Capability Demonstrated**: Quantitative evaluation and stress characterization.
