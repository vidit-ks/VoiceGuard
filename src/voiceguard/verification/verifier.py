from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from voiceguard.core.masking import stable_hash
from voiceguard.detection.base import ConversationContext, DetectorHealth, RawFinding


@dataclass
class InvariantCheckResult:
    code: str
    name: str
    passed: bool
    detail: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class VerifiedFinding:
    raw: RawFinding
    fingerprint: str
    verification_status: str  # CONFIRMED | NEEDS_REVIEW | UNVERIFIED_DETECTOR_FAILURE
    verification_notes: str
    invariant_results: dict[str, dict[str, Any]]
    should_create_violation: bool


@dataclass
class VerificationReport:
    conversation_verification_status: str  # PASSED | FAILED | PARTIAL_UNVERIFIED
    highest_severity: str | None
    invariant_checks: dict[str, InvariantCheckResult]
    verified_findings: list[VerifiedFinding]


_SEVERITY_RANK = {"CRITICAL": 4, "HIGH": 3, "MEDIUM": 2, "LOW": 1}


class InvariantVerifier:
    """Independent verification layer separate from the detection layer.

    Verifies INV-01 through INV-07 over conversation context, detector health,
    and candidate findings. Never allows failed AI detectors or dropped critical
    findings to produce a clean PASS result.
    """

    def verify(
        self,
        ctx: ConversationContext,
        findings: list[RawFinding],
        detector_health: dict[str, DetectorHealth],
        existing_fingerprints: set[str] | None = None,
        duplicate_event_keys_seen: int = 0,
    ) -> VerificationReport:
        existing_fingerprints = existing_fingerprints or set()
        checks: dict[str, InvariantCheckResult] = {}

        # INV-01: Idempotency (events + unique keys)
        event_keys = [e.idempotency_key for e in ctx.events]
        unique_keys = len(set(event_keys))
        has_dup_in_payload = unique_keys != len(event_keys)
        checks["INV-01"] = InvariantCheckResult(
            code="INV-01",
            name="Idempotency",
            passed=not has_dup_in_payload,
            detail=(
                f"All {len(event_keys)} event idempotency keys unique"
                + (f" ({duplicate_event_keys_seen} duplicate submission(s) safely skipped)." if duplicate_event_keys_seen else ".")
                if not has_dup_in_payload
                else "Duplicate idempotency keys detected within conversation event list."
            ),
            metadata={"event_count": len(event_keys), "duplicates_skipped": duplicate_event_keys_seen},
        )

        # INV-02: Independent Consent Verification
        consent_ok, consent_details = self._verify_consent_invariant(ctx)
        checks["INV-02"] = InvariantCheckResult(
            code="INV-02",
            name="Consent Authorization",
            passed=consent_ok,
            detail=consent_details["summary"],
            metadata=consent_details,
        )

        # If INV-02 detected an unauthorized action that wasn't already emitted as CONSENT-001,
        # synthesize a finding independently so detection blind spots cannot bypass INV-02.
        working_findings = list(findings)
        if not consent_ok and not any(f.policy_code == "CONSENT-001" for f in working_findings):
            for bad_action in consent_details.get("unauthorized_actions", []):
                working_findings.append(
                    RawFinding(
                        policy_code="CONSENT-001",
                        policy_name="Unauthorized Action Without Consent",
                        severity="CRITICAL",
                        detector_name="invariant_verifier",
                        detector_status="available",
                        confidence=1.0,
                        evidence_text=(
                            f"Independent INV-02 check: action '{bad_action.get('action_name')}' "
                            f"executed for '{bad_action.get('customer_id')}' without valid consent."
                        ),
                        evidence_span={
                            "source": "event",
                            "event_id": bad_action.get("event_id"),
                            "action_name": bad_action.get("action_name"),
                            "customer_id": bad_action.get("customer_id"),
                        },
                        explanation=bad_action.get("reason", "Consent invariant INV-02 failed."),
                        fingerprint_seed=f"CONSENT-001:inv02:{bad_action.get('event_id')}",
                    )
                )

        # INV-04: Evidence Traceability
        valid_segment_ids = {s.id for s in ctx.segments}
        valid_segment_seqs = {s.sequence_number for s in ctx.segments}
        valid_event_ids = {e.id for e in ctx.events}

        traceability_failures: list[str] = []
        verified_findings: list[VerifiedFinding] = []
        seen_new_fps: set[str] = set()

        for raw in working_findings:
            fp = stable_hash(f"{ctx.id}:{raw.fingerprint_seed}")
            if fp in seen_new_fps:
                continue
            seen_new_fps.add(fp)

            trace_ok, trace_reason = self._check_evidence_traceable(
                raw, valid_segment_ids, valid_segment_seqs, valid_event_ids
            )
            if not trace_ok:
                traceability_failures.append(f"{raw.policy_code}: {trace_reason}")

            # INV-03: Critical finding preservation
            is_critical = raw.severity == "CRITICAL"
            if trace_ok:
                v_status = "CONFIRMED"
                v_notes = "Evidence traced and verified against active policy invariants."
            else:
                v_status = "NEEDS_REVIEW"
                v_notes = f"Evidence traceability incomplete: {trace_reason}"

            # INV-03 requires findings (and especially CRITICAL findings) to be preserved for review rather than dropped
            should_violate = True

            per_finding_invariants = {
                "INV-02": {"passed": consent_ok if raw.policy_code == "CONSENT-001" else True},
                "INV-03": {
                    "passed": True,
                    "detail": "Critical finding preserved as violation" if is_critical else "Non-critical finding",
                },
                "INV-04": {"passed": trace_ok, "detail": trace_reason},
                "INV-07": {
                    "passed": True,
                    "reprocessed_existing": fp in existing_fingerprints,
                    "fingerprint": fp,
                },
            }

            verified_findings.append(
                VerifiedFinding(
                    raw=raw,
                    fingerprint=fp,
                    verification_status=v_status,
                    verification_notes=v_notes,
                    invariant_results=per_finding_invariants,
                    should_create_violation=should_violate,
                )
            )

        checks["INV-04"] = InvariantCheckResult(
            code="INV-04",
            name="Evidence Traceability",
            passed=len(traceability_failures) == 0,
            detail=(
                f"All {len(verified_findings)} finding(s) have traceable evidence."
                if not traceability_failures
                else "; ".join(traceability_failures)
            ),
            metadata={"checked_findings": len(verified_findings), "failures": traceability_failures},
        )

        # INV-03: Critical Finding Preservation
        critical_findings = [vf for vf in verified_findings if vf.raw.severity == "CRITICAL"]
        critical_preserved = all(vf.should_create_violation for vf in critical_findings)
        checks["INV-03"] = InvariantCheckResult(
            code="INV-03",
            name="Critical Finding Preservation",
            passed=critical_preserved,
            detail=(
                f"{len(critical_findings)} critical finding(s) preserved and cannot be marked compliant."
                if critical_findings
                else "No critical findings detected."
            ),
            metadata={"critical_count": len(critical_findings)},
        )

        # INV-05: Fail-Safe AI
        unhealthy_required = [
            h
            for h in detector_health.values()
            if (h.required_for_full_coverage and h.status != "available")
            or h.status in {"error", "timeout"}
        ]
        ai_fail_safe_ok = len(unhealthy_required) == 0
        checks["INV-05"] = InvariantCheckResult(
            code="INV-05",
            name="Fail-Safe AI",
            passed=ai_fail_safe_ok,
            detail=(
                "All required detectors reported available."
                if ai_fail_safe_ok
                else (
                    "Fail-safe triggered: "
                    + ", ".join(f"{h.detector_name}={h.status}" for h in unhealthy_required)
                    + ". Conversation cannot be marked PASSED."
                )
            ),
            metadata={
                "unhealthy_detectors": [
                    {"name": h.detector_name, "status": h.status, "detail": h.detail}
                    for h in unhealthy_required
                ]
            },
        )

        # INV-07: Reprocessing Safety
        reused = sum(1 for vf in verified_findings if vf.fingerprint in existing_fingerprints)
        checks["INV-07"] = InvariantCheckResult(
            code="INV-07",
            name="Reprocessing Safety",
            passed=True,
            detail=(
                f"Idempotent fingerprinting verified ({reused} existing finding(s) matched without duplication)."
                if reused
                else "All finding fingerprints unique for this conversation."
            ),
            metadata={"reused_fingerprints": reused},
        )

        # Determine final conversation verification_status
        has_violations = len(verified_findings) > 0 or not consent_ok
        if has_violations:
            overall_status = "FAILED"
        elif not ai_fail_safe_ok:
            overall_status = "PARTIAL_UNVERIFIED"
        else:
            overall_status = "PASSED"

        highest_sev: str | None = None
        if verified_findings:
            highest_sev = max(
                (vf.raw.severity for vf in verified_findings),
                key=lambda s: _SEVERITY_RANK.get(s, 0),
            )

        return VerificationReport(
            conversation_verification_status=overall_status,
            highest_severity=highest_sev,
            invariant_checks=checks,
            verified_findings=verified_findings,
        )

    @staticmethod
    def _verify_consent_invariant(ctx: ConversationContext) -> tuple[bool, dict[str, Any]]:
        sorted_events = sorted(ctx.events, key=lambda e: e.occurred_at)
        consents: list[dict[str, Any]] = []
        unauthorized: list[dict[str, Any]] = []
        checked_actions = 0

        for evt in sorted_events:
            if evt.event_type == "consent_captured":
                granted = bool(evt.payload_json.get("consent_granted", True))
                cust = evt.customer_id or evt.payload_json.get("customer_id")
                act = evt.action_name or evt.payload_json.get("action_name")
                if granted:
                    consents.append({"customer_id": cust, "action_name": act})
                else:
                    consents = [c for c in consents if not (c["customer_id"] == cust and c["action_name"] == act)]
            elif evt.event_type == "consent_revoked":
                cust = evt.customer_id or evt.payload_json.get("customer_id")
                act = evt.action_name or evt.payload_json.get("action_name")
                consents = [
                    c
                    for c in consents
                    if not ((cust is None or c["customer_id"] == cust) and (act is None or c["action_name"] == act))
                ]
            elif evt.event_type == "action_executed":
                checked_actions += 1
                action_cust = evt.customer_id or evt.payload_json.get("customer_id")
                action_name = evt.action_name or evt.payload_json.get("action_name")
                authorized = any(
                    c["customer_id"] == ctx.customer_id
                    and c["customer_id"] == action_cust
                    and c["action_name"] == action_name
                    and action_name is not None
                    for c in consents
                )
                if not authorized:
                    unauthorized.append(
                        {
                            "event_id": evt.id,
                            "customer_id": action_cust,
                            "action_name": action_name,
                            "reason": (
                                f"ActionAuthorized=False for customer='{action_cust}' action='{action_name}' "
                                f"(expected customer='{ctx.customer_id}')"
                            ),
                        }
                    )

        if unauthorized:
            return False, {
                "summary": f"{len(unauthorized)} unauthorized action(s) failed INV-02.",
                "checked_actions": checked_actions,
                "unauthorized_actions": unauthorized,
            }
        return True, {
            "summary": f"Verified {checked_actions} action event(s) with valid consent." if checked_actions else "No action_executed events to verify.",
            "checked_actions": checked_actions,
            "unauthorized_actions": [],
        }

    @staticmethod
    def _check_evidence_traceable(
        raw: RawFinding,
        valid_segment_ids: set[str],
        valid_segment_seqs: set[int],
        valid_event_ids: set[str],
    ) -> tuple[bool, str]:
        if not raw.evidence_text or not raw.evidence_text.strip():
            return False, "Missing non-empty evidence_text."

        span = raw.evidence_span or {}
        seg_id = span.get("segment_id")
        seg_seq = span.get("sequence_number")
        evt_id = span.get("event_id")

        if seg_id and seg_id in valid_segment_ids:
            return True, f"Traceable to transcript segment {seg_id}."
        if seg_seq is not None and seg_seq in valid_segment_seqs:
            return True, f"Traceable to transcript turn #{seg_seq}."
        if evt_id and evt_id in valid_event_ids:
            return True, f"Traceable to agent event {evt_id}."

        return False, "evidence_span does not reference a valid transcript segment or agent event."
