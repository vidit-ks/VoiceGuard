"""Initial VoiceGuard database schema.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-05
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

json_type = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.create_table(
        "conversations",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("external_call_id", sa.String(length=128), nullable=False),
        sa.Column("customer_id", sa.String(length=128), nullable=False),
        sa.Column("agent_id", sa.String(length=128), nullable=False),
        sa.Column("channel", sa.String(length=32), nullable=False),
        sa.Column("scenario", sa.String(length=128), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("processing_status", sa.String(length=32), nullable=False),
        sa.Column("verification_status", sa.String(length=32), nullable=False),
        sa.Column("highest_severity", sa.String(length=16), nullable=True),
        sa.Column("findings_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("violations_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("processing_latency_ms", sa.Float(), nullable=True),
        sa.Column("metadata_json", json_type, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_conversations_external_call_id", "conversations", ["external_call_id"], unique=True)
    op.create_index("ix_conversations_customer_id", "conversations", ["customer_id"])
    op.create_index("ix_conversations_processing_status", "conversations", ["processing_status"])
    op.create_index("ix_conversations_verification_status", "conversations", ["verification_status"])
    op.create_index("ix_conversations_highest_severity", "conversations", ["highest_severity"])

    op.create_table(
        "policies",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("detection_method", sa.String(length=64), nullable=False),
        sa.Column("associated_invariants", json_type, nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("config_json", json_type, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_policies_code", "policies", ["code"], unique=True)
    op.create_index("ix_policies_severity", "policies", ["severity"])

    op.create_table(
        "transcript_segments",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("conversation_id", sa.String(length=36), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column("speaker", sa.String(length=32), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("masked_text", sa.Text(), nullable=True),
        sa.Column("timestamp_offset_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("metadata_json", json_type, nullable=False),
        sa.UniqueConstraint("conversation_id", "sequence_number", name="uq_transcript_conv_seq"),
    )
    op.create_index("ix_transcript_segments_conversation_id", "transcript_segments", ["conversation_id"])
    op.create_index("ix_transcript_conv_seq", "transcript_segments", ["conversation_id", "sequence_number"])

    op.create_table(
        "agent_events",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("conversation_id", sa.String(length=36), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("actor", sa.String(length=64), nullable=False),
        sa.Column("customer_id", sa.String(length=128), nullable=True),
        sa.Column("action_name", sa.String(length=128), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payload_json", json_type, nullable=False),
        sa.Column("processed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_agent_events_conversation_id", "agent_events", ["conversation_id"])
    op.create_index("ix_agent_events_idempotency_key", "agent_events", ["idempotency_key"], unique=True)
    op.create_index("ix_agent_events_event_type", "agent_events", ["event_type"])
    op.create_index("ix_agent_events_conv_type", "agent_events", ["conversation_id", "event_type"])

    op.create_table(
        "findings",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("conversation_id", sa.String(length=36), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("policy_id", sa.String(length=36), sa.ForeignKey("policies.id", ondelete="SET NULL"), nullable=True),
        sa.Column("policy_code", sa.String(length=32), nullable=False),
        sa.Column("policy_name", sa.String(length=160), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("detector_name", sa.String(length=64), nullable=False),
        sa.Column("detector_status", sa.String(length=32), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("evidence_text", sa.Text(), nullable=False),
        sa.Column("evidence_span", json_type, nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("fingerprint", sa.String(length=128), nullable=False),
        sa.Column("verification_status", sa.String(length=32), nullable=False),
        sa.Column("verification_notes", sa.Text(), nullable=True),
        sa.Column("contextual_review_json", json_type, nullable=True),
        sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("conversation_id", "fingerprint", name="uq_finding_conv_fingerprint"),
    )
    op.create_index("ix_findings_conversation_id", "findings", ["conversation_id"])
    op.create_index("ix_findings_policy_code", "findings", ["policy_code"])
    op.create_index("ix_findings_severity", "findings", ["severity"])
    op.create_index("ix_findings_conv_policy", "findings", ["conversation_id", "policy_code"])

    op.create_table(
        "violations",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("conversation_id", sa.String(length=36), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("finding_id", sa.String(length=36), sa.ForeignKey("findings.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("policy_code", sa.String(length=32), nullable=False),
        sa.Column("policy_name", sa.String(length=160), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("detector_name", sa.String(length=64), nullable=False),
        sa.Column("evidence_summary", sa.Text(), nullable=False),
        sa.Column("verification_status", sa.String(length=32), nullable=False),
        sa.Column("review_status", sa.String(length=32), nullable=False),
        sa.Column("reviewer_notes", sa.Text(), nullable=True),
        sa.Column("reviewed_by", sa.String(length=128), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("invariant_results_json", json_type, nullable=False),
        sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_violations_conversation_id", "violations", ["conversation_id"])
    op.create_index("ix_violations_policy_code", "violations", ["policy_code"])
    op.create_index("ix_violations_severity", "violations", ["severity"])
    op.create_index("ix_violations_review_status", "violations", ["review_status"])
    op.create_index("ix_violations_detected_at", "violations", ["detected_at"])
    op.create_index("ix_violations_sev_status", "violations", ["severity", "review_status"])

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("conversation_id", sa.String(length=36), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=True),
        sa.Column("violation_id", sa.String(length=36), sa.ForeignKey("violations.id", ondelete="SET NULL"), nullable=True),
        sa.Column("event_action", sa.String(length=64), nullable=False),
        sa.Column("actor", sa.String(length=64), nullable=False),
        sa.Column("details_json", json_type, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_audit_logs_conversation_id", "audit_logs", ["conversation_id"])
    op.create_index("ix_audit_logs_violation_id", "audit_logs", ["violation_id"])
    op.create_index("ix_audit_logs_event_action", "audit_logs", ["event_action"])
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"])

    op.create_table(
        "processing_runs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("conversation_id", sa.String(length=36), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("queue_backend", sa.String(length=32), nullable=False),
        sa.Column("latency_ms", sa.Float(), nullable=False),
        sa.Column("detector_statuses_json", json_type, nullable=False),
        sa.Column("invariant_summary_json", json_type, nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_processing_runs_conversation_id", "processing_runs", ["conversation_id"])
    op.create_index("ix_processing_runs_idempotency_key", "processing_runs", ["idempotency_key"], unique=True)
    op.create_index("ix_processing_runs_created_at", "processing_runs", ["created_at"])


def downgrade() -> None:
    op.drop_table("processing_runs")
    op.drop_table("audit_logs")
    op.drop_table("violations")
    op.drop_table("findings")
    op.drop_table("agent_events")
    op.drop_table("transcript_segments")
    op.drop_table("policies")
    op.drop_table("conversations")
