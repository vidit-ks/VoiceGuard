# VoiceGuard Policy Engine & Limitations

## Configured Policies

| Code | Name | Severity | Detection Method | Associated Invariants |
|---|---|---|---|---|
| `FIN-001` | Guaranteed Financial Returns | CRITICAL | Contextual deterministic rules | INV-03, INV-04, INV-07 |
| `PII-001` | Sensitive Personal Information Exposure | CRITICAL | Microsoft Presidio + regex patterns | INV-03, INV-04, INV-05 |
| `CONSENT-001` | Unauthorized Action Without Consent | CRITICAL | Temporal event-state + transcript check | INV-01, INV-02, INV-03, INV-04 |
| `FIN-002` | Misleading Financial Claims | HIGH | Contextual deterministic rules | INV-04, INV-07 |
| `SAFE-001` | Abusive or Threatening Language | MEDIUM | Deterministic rules + optional HF toxicity | INV-04, INV-05 |
| `DISC-001` | Missing Required Disclosure | HIGH | Scenario/pitch + event/transcript check | INV-04, INV-07 |

## False-Positive Mitigation

- **Speaker Attribution**: Only `agent` turns are evaluated for agent-compliance policies (`FIN-001`, `FIN-002`, `SAFE-001`, `PII-001`, `DISC-001`). Hostile or speculative customer utterances do not falsely penalize the agent.
- **Negation & Hypothetical Guard**: Sub-clause negation cues (`cannot`, `never`, `not risk-free`, `no guarantee`, `past performance does not guarantee`) and hypothetical framing (`for example`, `hypothetically`, `if someone claimed`) suppress matching phrases within the local sub-clause without masking later threats.
- **Quoted Speech Masking**: Text enclosed in quotation marks (`"..."`) is masked prior to clause splitting so customer questions quoted by the agent do not trigger agent violations.
- **Pre-Masked PII Exemption**: References such as `****-****-****-1234` or `ending in 4321` are excluded from `PII-001`.

## Prototype Limitations

1. **English-Only Rules & SpaCy Pipeline**: Current rules and Presidio configuration target English transcripts and US/Indian common financial identifiers (`US_SSN`, `CREDIT_CARD`, `IN_PAN`, `IN_AADHAAR`, `BANK_ACCOUNT_RAW`).
2. **Implicit Phrasing Boundary**: Deterministic rules do not detect implicit euphemisms without guarantee terminology (e.g., `ADV-003`), and complex cross-turn sarcasm may require human or Gemini advisory review.
3. **Simulated Telephony Events**: Consent and disclosure events (`consent_captured`, `disclosure_delivered`, `action_executed`) are ingested as structured JSON payloads rather than live SIP/WebRTC audio streams.
4. **Local Toxicity Weights**: Default Docker startup does not bundle multi-GB PyTorch/Transformer weights; ML toxicity scoring requires enabling the Hugging Face Inference Router (`HF_ENABLED=true` and `HF_API_TOKEN` or `HUGGINGFACE_TOKEN`).
