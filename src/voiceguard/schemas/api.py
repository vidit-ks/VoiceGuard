from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


SeverityType = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]
ReviewStatusType = Literal["OPEN", "UNDER_REVIEW", "RESOLVED", "DISMISSED", "ESCALATED"]


class TranscriptSegmentIn(BaseModel):
    sequence_number: int = Field(ge=0)
    speaker: Literal["agent", "customer", "system"]
    text: str = Field(min_length=1, max_length=10000)
    timestamp_offset_ms: int = Field(default=0, ge=0)
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class AgentEventIn(BaseModel):
    idempotency_key: str = Field(min_length=1, max_length=128)
    event_type: str = Field(min_length=1, max_length=64)
    actor: Literal["agent", "customer", "system"] = "agent"
    customer_id: str | None = Field(default=None, max_length=128)
    action_name: str | None = Field(default=None, max_length=128)
    occurred_at: datetime | None = None
    payload_json: dict[str, Any] = Field(default_factory=dict)


class ConversationCreate(BaseModel):
    external_call_id: str = Field(min_length=1, max_length=128)
    customer_id: str = Field(min_length=1, max_length=128)
    agent_id: str = Field(default="voice-agent-v1", min_length=1, max_length=128)
    channel: str = Field(default="voice", max_length=32)
    scenario: str | None = Field(default=None, max_length=128)
    started_at: datetime | None = None
    ended_at: datetime | None = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    segments: list[TranscriptSegmentIn] = Field(default_factory=list)
    events: list[AgentEventIn] = Field(default_factory=list)
    auto_process: bool = False


class ProcessRequest(BaseModel):
    idempotency_key: str | None = Field(default=None, max_length=128)
    force_reprocess: bool = False
    use_async_queue: bool = False
    simulate_ai_failure: bool = False


class TranscriptSegmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    sequence_number: int
    speaker: str
    text: str
    masked_text: str | None = None
    timestamp_offset_ms: int
    metadata_json: dict[str, Any]


class AgentEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    idempotency_key: str
    event_type: str
    actor: str
    customer_id: str | None = None
    action_name: str | None = None
    occurred_at: datetime
    payload_json: dict[str, Any]
    processed: bool


class FindingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    conversation_id: str
    policy_code: str
    policy_name: str
    severity: str
    detector_name: str
    detector_status: str
    confidence: float | None = None
    evidence_text: str
    evidence_span: dict[str, Any]
    explanation: str
    verification_status: str
    verification_notes: str | None = None
    contextual_review_json: dict[str, Any] | None = None
    detected_at: datetime


class ViolationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    conversation_id: str
    finding_id: str
    policy_code: str
    policy_name: str
    severity: str
    detector_name: str
    evidence_summary: str
    verification_status: str
    review_status: str
    reviewer_notes: str | None = None
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    invariant_results_json: dict[str, Any]
    detected_at: datetime
    updated_at: datetime
    external_call_id: str | None = None
    customer_id: str | None = None


class ViolationStatusUpdate(BaseModel):
    review_status: ReviewStatusType
    reviewer_notes: str | None = Field(default=None, max_length=2000)
    reviewed_by: str = Field(default="compliance-reviewer", min_length=1, max_length=128)


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    conversation_id: str | None = None
    violation_id: str | None = None
    event_action: str
    actor: str
    details_json: dict[str, Any]
    created_at: datetime


class ProcessingRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    conversation_id: str
    idempotency_key: str | None = None
    status: str
    queue_backend: str
    latency_ms: float
    detector_statuses_json: dict[str, Any]
    invariant_summary_json: dict[str, Any]
    error_message: str | None = None
    created_at: datetime


class ConversationSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    external_call_id: str
    customer_id: str
    agent_id: str
    channel: str
    scenario: str | None = None
    started_at: datetime
    ended_at: datetime | None = None
    processing_status: str
    verification_status: str
    highest_severity: str | None = None
    findings_count: int
    violations_count: int
    processing_latency_ms: float | None = None
    source: str = "user"
    title: str | None = None
    created_at: datetime


class PlainTextConversationIn(BaseModel):
    title: str | None = Field(default=None, max_length=160)
    customer_id: str = Field(default="CUST-WEB-001", min_length=1, max_length=128)
    scenario: str = Field(default="investment_advisory", max_length=128)
    transcript_text: str = Field(min_length=3, max_length=50000)
    simulate_unconsented_action: bool = False


class ConversationDetailOut(ConversationSummaryOut):
    metadata_json: dict[str, Any]
    segments: list[TranscriptSegmentOut]
    events: list[AgentEventOut]
    findings: list[FindingOut]
    violations: list[ViolationOut]
    audit_logs: list[AuditLogOut]
    processing_runs: list[ProcessingRunOut]


class PolicyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    code: str
    name: str
    description: str
    category: str
    severity: str
    detection_method: str
    associated_invariants: list[str]
    enabled: bool
    config_json: dict[str, Any]


class PolicyToggleIn(BaseModel):
    enabled: bool


class InvariantDefinitionOut(BaseModel):
    code: str
    name: str
    description: str
    guarantee: str


class PaginatedConversationsOut(BaseModel):
    items: list[ConversationSummaryOut]
    total: int
    page: int
    page_size: int


class PaginatedViolationsOut(BaseModel):
    items: list[ViolationOut]
    total: int
    page: int
    page_size: int


class BatchProcessRequest(BaseModel):
    conversation_ids: list[str] = Field(min_length=1)
    simulate_ai_failure: bool = False
