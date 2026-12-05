from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from voiceguard.db.base import Base, JSONType, utc_now


def new_uuid() -> str:
    return str(uuid.uuid4())


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    external_call_id: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    customer_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    agent_id: Mapped[str] = mapped_column(String(128), nullable=False, default="voice-agent-v1")
    channel: Mapped[str] = mapped_column(String(32), nullable=False, default="voice")
    scenario: Mapped[str | None] = mapped_column(String(128), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    processing_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING", index=True)
    verification_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING", index=True)
    highest_severity: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)
    findings_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    violations_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    processing_latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    metadata_json: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    segments: Mapped[list[TranscriptSegment]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="TranscriptSegment.sequence_number",
    )
    events: Mapped[list[AgentEvent]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="AgentEvent.occurred_at",
    )
    findings: Mapped[list[Finding]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="Finding.detected_at",
    )
    violations: Mapped[list[Violation]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="Violation.detected_at",
    )
    audit_logs: Mapped[list[AuditLog]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="AuditLog.created_at",
    )
    processing_runs: Mapped[list[ProcessingRun]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="ProcessingRun.created_at",
    )

    @property
    def source(self) -> str:
        return str((self.metadata_json or {}).get("source", "user"))

    @property
    def title(self) -> str | None:
        val = (self.metadata_json or {}).get("title")
        return str(val) if val else None


class TranscriptSegment(Base):
    __tablename__ = "transcript_segments"
    __table_args__ = (
        UniqueConstraint("conversation_id", "sequence_number", name="uq_transcript_conv_seq"),
        Index("ix_transcript_conv_seq", "conversation_id", "sequence_number"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    conversation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)
    speaker: Mapped[str] = mapped_column(String(32), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    masked_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    timestamp_offset_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    metadata_json: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict)

    conversation: Mapped[Conversation] = relationship(back_populates="segments")


class AgentEvent(Base):
    __tablename__ = "agent_events"
    __table_args__ = (
        Index("ix_agent_events_conv_type", "conversation_id", "event_type"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    conversation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    actor: Mapped[str] = mapped_column(String(64), nullable=False, default="agent")
    customer_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    action_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    payload_json: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict)
    processed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    conversation: Mapped[Conversation] = relationship(back_populates="events")


class Policy(Base):
    __tablename__ = "policies"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    detection_method: Mapped[str] = mapped_column(String(64), nullable=False)
    associated_invariants: Mapped[list] = mapped_column(JSONType, nullable=False, default=list)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    config_json: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


class Finding(Base):
    __tablename__ = "findings"
    __table_args__ = (
        UniqueConstraint("conversation_id", "fingerprint", name="uq_finding_conv_fingerprint"),
        Index("ix_findings_conv_policy", "conversation_id", "policy_code"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    conversation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    policy_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("policies.id", ondelete="SET NULL"), nullable=True
    )
    policy_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    policy_name: Mapped[str] = mapped_column(String(160), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    detector_name: Mapped[str] = mapped_column(String(64), nullable=False)
    detector_status: Mapped[str] = mapped_column(String(32), nullable=False, default="available")
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    evidence_text: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_span: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(128), nullable=False)
    verification_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING")
    verification_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    contextual_review_json: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    conversation: Mapped[Conversation] = relationship(back_populates="findings")
    violation: Mapped[Violation | None] = relationship(back_populates="finding", uselist=False)


class Violation(Base):
    __tablename__ = "violations"
    __table_args__ = (
        Index("ix_violations_sev_status", "severity", "review_status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    conversation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    finding_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("findings.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    policy_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    policy_name: Mapped[str] = mapped_column(String(160), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    detector_name: Mapped[str] = mapped_column(String(64), nullable=False)
    evidence_summary: Mapped[str] = mapped_column(Text, nullable=False)
    verification_status: Mapped[str] = mapped_column(String(32), nullable=False, default="CONFIRMED")
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="OPEN", index=True)
    reviewer_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    invariant_results_json: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    conversation: Mapped[Conversation] = relationship(back_populates="violations")
    finding: Mapped[Finding] = relationship(back_populates="violation")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    conversation_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=True, index=True
    )
    violation_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("violations.id", ondelete="SET NULL"), nullable=True, index=True
    )
    event_action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    actor: Mapped[str] = mapped_column(String(64), nullable=False, default="system")
    details_json: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)

    conversation: Mapped[Conversation | None] = relationship(back_populates="audit_logs")


class ProcessingRun(Base):
    __tablename__ = "processing_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    conversation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    queue_backend: Mapped[str] = mapped_column(String(32), nullable=False, default="inline")
    latency_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    detector_statuses_json: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict)
    invariant_summary_json: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)

    conversation: Mapped[Conversation] = relationship(back_populates="processing_runs")
