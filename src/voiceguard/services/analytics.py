from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

import httpx
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from voiceguard.detection.gemini_reviewer import GeminiContextualReviewer
from voiceguard.detection.ml_detector import HuggingFaceToxicityDetector
from voiceguard.detection.pii_detector import get_presidio_detector
from voiceguard.models import AuditLog, Conversation, ProcessingRun, Violation
from voiceguard.services.stream_queue import RedisStreamQueue


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, int(round((pct / 100.0) * (len(sorted_vals) - 1)))))
    return round(sorted_vals[idx], 2)


def get_detector_health_snapshot() -> list[dict[str, Any]]:
    from voiceguard.config import get_settings

    settings = get_settings()
    pii_health = get_presidio_detector().health_check()
    gemini_health = GeminiContextualReviewer().health_check()
    hf_status = "available" if (settings.hf_enabled and settings.hf_api_token) else "unavailable"
    hf_detail = (
        f"Hugging Face toxicity adapter ({settings.hf_model_id})"
        if hf_status == "available"
        else "Hugging Face adapter unavailable (HF_ENABLED=false or token unset); deterministic SAFE-001 rules active"
    )
    redis_ok = RedisStreamQueue().is_available()

    return [
        {
            "name": "deterministic_rule_engine",
            "label": "Deterministic Policy Engine",
            "status": "available",
            "detail": "Contextual rules for FIN-001, FIN-002, CONSENT-001, SAFE-001, DISC-001",
            "required": True,
        },
        {
            "name": pii_health.detector_name,
            "label": "Microsoft Presidio PII Detector",
            "status": pii_health.status,
            "detail": pii_health.detail,
            "required": True,
        },
        {
            "name": HuggingFaceToxicityDetector.detector_name,
            "label": "Hugging Face Toxicity Adapter",
            "status": hf_status,
            "detail": hf_detail,
            "required": False,
        },
        {
            "name": gemini_health.detector_name,
            "label": "Gemini Contextual Reviewer",
            "status": gemini_health.status,
            "detail": gemini_health.detail,
            "required": False,
        },
        {
            "name": "redis_streams",
            "label": "Redis Streams Queue",
            "status": "available" if redis_ok else "unavailable",
            "detail": "Async stream worker ready" if redis_ok else "Running in reliable inline processing mode",
            "required": False,
        },
    ]


def build_dashboard_summary(db: Session) -> dict[str, Any]:
    conversations = db.scalars(select(Conversation).order_by(Conversation.started_at.desc())).all()
    violations = db.scalars(select(Violation).order_by(Violation.detected_at.desc())).all()
    recent_audits = db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(10)).all()
    runs = db.scalars(select(ProcessingRun).order_by(ProcessingRun.created_at.desc())).all()

    total_conversations = len(conversations)
    completed = [c for c in conversations if c.processing_status == "COMPLETED"]
    passed = [c for c in conversations if c.verification_status == "PASSED"]
    critical_violations = [v for v in violations if v.severity == "CRITICAL"]
    open_violations = [v for v in violations if v.review_status in {"OPEN", "UNDER_REVIEW", "ESCALATED"}]

    compliance_rate = round((len(passed) / total_conversations) * 100, 1) if total_conversations else 0.0
    processing_success_rate = round((len(completed) / total_conversations) * 100, 1) if total_conversations else 0.0

    # Severity breakdown
    sev_counts = Counter(v.severity for v in violations)
    severity_distribution = [
        {"severity": sev, "count": sev_counts.get(sev, 0)}
        for sev in ("CRITICAL", "HIGH", "MEDIUM", "LOW")
    ]

    # Policy breakdown
    policy_counts = Counter(v.policy_code for v in violations)
    policy_breakdown = [
        {"policy_code": code, "count": count}
        for code, count in sorted(policy_counts.items())
    ]

    # Trend by date (using conversation started_at)
    trend_map: dict[str, dict[str, int]] = defaultdict(lambda: {"conversations": 0, "violations": 0, "critical": 0})
    conv_date_lookup: dict[str, str] = {}
    for c in conversations:
        day = c.started_at.strftime("%Y-%m-%d")
        conv_date_lookup[c.id] = day
        trend_map[day]["conversations"] += 1
    for v in violations:
        day = conv_date_lookup.get(v.conversation_id) or v.detected_at.strftime("%Y-%m-%d")
        trend_map[day]["violations"] += 1
        if v.severity == "CRITICAL":
            trend_map[day]["critical"] += 1

    violation_trends = [
        {"date": day, **counts}
        for day, counts in sorted(trend_map.items())
    ]

    flagged_convs = [c for c in conversations if c.violations_count > 0][:6]
    recent_flagged = [
        {
            "id": c.id,
            "external_call_id": c.external_call_id,
            "customer_id": c.customer_id,
            "scenario": c.scenario,
            "highest_severity": c.highest_severity,
            "violations_count": c.violations_count,
            "verification_status": c.verification_status,
            "started_at": c.started_at.isoformat(),
        }
        for c in flagged_convs
    ]

    recent_activity = [
        {
            "id": a.id,
            "conversation_id": a.conversation_id,
            "violation_id": a.violation_id,
            "event_action": a.event_action,
            "actor": a.actor,
            "details": a.details_json,
            "created_at": a.created_at.isoformat(),
        }
        for a in recent_audits
    ]

    recent_convs = [
        {
            "id": c.id,
            "external_call_id": c.external_call_id,
            "title": c.title,
            "source": c.source,
            "customer_id": c.customer_id,
            "scenario": c.scenario,
            "highest_severity": c.highest_severity,
            "violations_count": c.violations_count,
            "verification_status": c.verification_status,
            "started_at": c.started_at.isoformat(),
        }
        for c in conversations[:6]
    ]

    recent_issues = [
        {
            "id": v.id,
            "conversation_id": v.conversation_id,
            "policy_code": v.policy_code,
            "policy_name": v.policy_name,
            "severity": v.severity,
            "evidence_summary": v.evidence_summary,
            "review_status": v.review_status,
            "detected_at": v.detected_at.isoformat(),
        }
        for v in violations[:6]
    ]

    latencies = sorted([r.latency_ms for r in runs if r.latency_ms is not None])

    return {
        "metrics": {
            "total_conversations": total_conversations,
            "passed_conversations": len(passed),
            "total_violations": len(violations),
            "critical_violations": len(critical_violations),
            "open_violations": len(open_violations),
            "compliance_rate": compliance_rate,
            "processing_success_rate": processing_success_rate,
            "avg_latency_ms": round(sum(latencies) / len(latencies), 2) if latencies else 0.0,
        },
        "violation_trends": violation_trends,
        "severity_distribution": severity_distribution,
        "policy_breakdown": policy_breakdown,
        "recent_conversations": recent_convs,
        "recent_issues": recent_issues,
        "recent_flagged_conversations": recent_flagged,
        "recent_activity": recent_activity,
        "detector_health": get_detector_health_snapshot(),
    }


def test_all_connections(db: Session) -> dict[str, Any]:
    """Actively probe Gemini, Hugging Face, Presidio, Database, and Backend without exposing secrets."""
    from voiceguard.config import get_settings

    settings = get_settings()

    # 1. Database
    db_connected = True
    db_detail = f"Connected to {'SQLite' if settings.is_sqlite else 'PostgreSQL'} database"
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        db_connected = False
        db_detail = f"Database check failed: {exc}"

    # 2. Presidio PII
    pii = get_presidio_detector().health_check()
    pii_status = "Available" if pii.status == "available" else "Unavailable"

    # 3. Gemini
    if not settings.gemini_api_key:
        gemini_result = {
            "status": "Not Configured",
            "detail": "GEMINI_API_KEY is not set in the server environment.",
        }
    elif not settings.gemini_enabled:
        gemini_result = {
            "status": "Not Configured",
            "detail": "Gemini integration is disabled (GEMINI_ENABLED=false).",
        }
    else:
        g_url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{settings.gemini_model}:generateContent?key={settings.gemini_api_key}"
        )
        try:
            with httpx.Client(timeout=settings.gemini_timeout_seconds) as client:
                resp = client.post(
                    g_url,
                    json={
                        "contents": [{"parts": [{"text": 'Reply strictly with JSON: {"ok": true}'}]}],
                        "generationConfig": {"responseMimeType": "application/json"},
                    },
                )
            if resp.status_code == 200:
                gemini_result = {
                    "status": "Connected",
                    "detail": f"Gemini model '{settings.gemini_model}' responded successfully.",
                }
            else:
                gemini_result = {
                    "status": "Connection Failed",
                    "detail": f"Gemini API returned HTTP {resp.status_code} for model '{settings.gemini_model}'.",
                }
        except Exception as exc:
            gemini_result = {
                "status": "Connection Failed",
                "detail": f"Could not reach Gemini API: {exc.__class__.__name__}",
            }

    # 4. Hugging Face
    if not settings.hf_api_token:
        hf_result = {
            "status": "Not Configured",
            "detail": "HUGGINGFACE_TOKEN / HF_API_TOKEN is not set in the server environment.",
        }
    elif not settings.hf_enabled:
        hf_result = {
            "status": "Not Configured",
            "detail": "Hugging Face integration is disabled (HF_ENABLED=false).",
        }
    else:
        headers = {"Authorization": f"Bearer {settings.hf_api_token}"}
        try:
            with httpx.Client(timeout=settings.hf_timeout_seconds) as client:
                auth_resp = client.get("https://huggingface.co/api/whoami-v2", headers=headers)
                inf_resp = client.post(
                    f"https://router.huggingface.co/hf-inference/models/{settings.hf_model_id}",
                    headers=headers,
                    json={"inputs": "Hello, thank you for calling customer support."},
                )
            if inf_resp.status_code == 200:
                hf_result = {
                    "status": "Configured",
                    "detail": f"Hugging Face model '{settings.hf_model_id}' is active and responding.",
                }
            elif auth_resp.status_code == 200 and inf_resp.status_code == 402:
                hf_result = {
                    "status": "Model Unavailable",
                    "detail": (
                        f"Token is valid, but Inference Providers returned HTTP 402 (credits required) "
                        f"for '{settings.hf_model_id}'. Core deterministic safety checks remain operational."
                    ),
                }
            else:
                hf_result = {
                    "status": "Model Unavailable",
                    "detail": f"Hugging Face endpoint returned HTTP {inf_resp.status_code}. Core safety checks remain operational.",
                }
        except Exception as exc:
            hf_result = {
                "status": "Model Unavailable",
                "detail": f"Could not reach Hugging Face: {exc.__class__.__name__}. Core safety checks remain operational.",
            }

    return {
        "backend": {"status": "Online", "detail": "FastAPI backend is online and responsive."},
        "database": {"status": "Connected" if db_connected else "Disconnected", "detail": db_detail},
        "pii_detection": {"status": pii_status, "detail": pii.detail},
        "gemini": gemini_result,
        "huggingface": hf_result,
    }


def build_analytics_report(db: Session) -> dict[str, Any]:
    summary = build_dashboard_summary(db)
    violations = db.scalars(select(Violation)).all()
    runs = db.scalars(select(ProcessingRun)).all()

    review_counts = Counter(v.review_status for v in violations)
    verification_counts = Counter(v.verification_status for v in violations)
    detector_counts = Counter(v.detector_name for v in violations)

    # Aggregate observed detector run statuses across processing runs
    detector_run_stats: dict[str, dict[str, int]] = defaultdict(lambda: {"available": 0, "unavailable": 0, "error": 0, "timeout": 0})
    for run in runs:
        for det_name, info in (run.detector_statuses_json or {}).items():
            st = str(info.get("status", "unavailable"))
            if st not in detector_run_stats[det_name]:
                detector_run_stats[det_name][st] = 0
            detector_run_stats[det_name][st] += 1

    latencies = sorted([r.latency_ms for r in runs if r.latency_ms is not None])

    return {
        "violation_trends": summary["violation_trends"],
        "severity_distribution": summary["severity_distribution"],
        "policy_breakdown": summary["policy_breakdown"],
        "review_status_breakdown": [
            {"status": status, "count": count}
            for status, count in sorted(review_counts.items())
        ],
        "verification_status_breakdown": [
            {"status": status, "count": count}
            for status, count in sorted(verification_counts.items())
        ],
        "findings_by_detector": [
            {"detector": det, "count": count}
            for det, count in sorted(detector_counts.items())
        ],
        "detector_availability_runs": [
            {"detector": det, **counts}
            for det, counts in sorted(detector_run_stats.items())
        ],
        "latency_metrics": {
            "total_runs": len(runs),
            "p50_ms": _percentile(latencies, 50),
            "p95_ms": _percentile(latencies, 95),
            "p99_ms": _percentile(latencies, 99),
            "min_ms": round(min(latencies), 2) if latencies else 0.0,
            "max_ms": round(max(latencies), 2) if latencies else 0.0,
        },
        "detector_health": summary["detector_health"],
    }
