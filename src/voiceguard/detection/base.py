from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

DetectorStatusType = Literal["available", "unavailable", "error", "timeout"]


@dataclass
class SegmentContext:
    id: str
    sequence_number: int
    speaker: str
    text: str
    timestamp_offset_ms: int
    metadata_json: dict[str, Any] = field(default_factory=dict)


@dataclass
class EventContext:
    id: str
    idempotency_key: str
    event_type: str
    actor: str
    customer_id: str | None
    action_name: str | None
    occurred_at: datetime
    payload_json: dict[str, Any] = field(default_factory=dict)


@dataclass
class ConversationContext:
    id: str
    external_call_id: str
    customer_id: str
    agent_id: str
    channel: str
    scenario: str | None
    started_at: datetime
    ended_at: datetime | None
    metadata_json: dict[str, Any]
    segments: list[SegmentContext]
    events: list[EventContext]
    enabled_policies: set[str]
    simulate_ai_failure: bool = False


@dataclass
class RawFinding:
    policy_code: str
    policy_name: str
    severity: str
    detector_name: str
    detector_status: DetectorStatusType
    confidence: float | None
    evidence_text: str
    evidence_span: dict[str, Any]
    explanation: str
    fingerprint_seed: str
    raw_snippet_unmasked: str | None = None
    contextual_review: dict[str, Any] | None = None


@dataclass
class DetectorHealth:
    detector_name: str
    status: DetectorStatusType
    detail: str
    latency_ms: float = 0.0
    required_for_full_coverage: bool = False


@dataclass
class DetectorOutput:
    health: DetectorHealth
    findings: list[RawFinding] = field(default_factory=list)
