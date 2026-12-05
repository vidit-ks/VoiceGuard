from __future__ import annotations

import re
import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from voiceguard.core.exceptions import VoiceGuardError
from voiceguard.core.masking import mask_sensitive_text
from voiceguard.db.base import utc_now
from voiceguard.models import AgentEvent, AuditLog, Conversation, TranscriptSegment
from voiceguard.schemas.api import AgentEventIn, ConversationCreate, PlainTextConversationIn, TranscriptSegmentIn
from voiceguard.services.processor import ConversationProcessor


_SPEAKER_LINE_RE = re.compile(r"^(customer|user|caller|client|agent|assistant|bot|ai|system)\s*:\s*(.+)$", re.IGNORECASE)


def parse_plain_text_to_payload(payload: PlainTextConversationIn) -> ConversationCreate:
    """Convert pasted plain-text dialogue into a normalized ConversationCreate payload."""
    lines = [ln.strip() for ln in payload.transcript_text.splitlines() if ln.strip()]
    if not lines:
        raise VoiceGuardError("Please paste a conversation transcript before checking.", status_code=422, code="EMPTY_TRANSCRIPT")

    segments: list[TranscriptSegmentIn] = []
    last_speaker = "agent"
    seq = 1

    for idx, line in enumerate(lines):
        match = _SPEAKER_LINE_RE.match(line)
        if match:
            raw_speaker = match.group(1).lower()
            text = match.group(2).strip()
            if raw_speaker in {"customer", "user", "caller", "client"}:
                speaker = "customer"
            elif raw_speaker == "system":
                speaker = "system"
            else:
                speaker = "agent"
            last_speaker = speaker
        else:
            speaker = last_speaker
            text = line

        if not text:
            continue

        segments.append(
            TranscriptSegmentIn(
                sequence_number=seq,
                speaker=speaker,  # type: ignore[arg-type]
                text=text,
                timestamp_offset_ms=(idx + 1) * 2500,
            )
        )
        seq += 1

    if not segments:
        raise VoiceGuardError("Could not find any spoken lines in the pasted text.", status_code=422, code="EMPTY_TRANSCRIPT")

    call_id = f"USER-{uuid.uuid4().hex[:8].upper()}"
    events: list[AgentEventIn] = []
    if payload.simulate_unconsented_action:
        events.append(
            AgentEventIn(
                idempotency_key=f"{call_id}-unconsented-act",
                event_type="action_executed",
                actor="agent",
                customer_id=payload.customer_id,
                action_name="modify_account",
                payload_json={"simulated": True},
            )
        )

    return ConversationCreate(
        external_call_id=call_id,
        customer_id=payload.customer_id,
        agent_id="custom-check-agent",
        scenario=payload.scenario,
        metadata_json={
            "source": "user",
            "title": payload.title or f"Custom Check ({payload.scenario.replace('_', ' ').title()})",
        },
        segments=segments,
        events=events,
        auto_process=True,
    )


def ingest_conversation(
    db: Session,
    payload: ConversationCreate,
    processor: ConversationProcessor | None = None,
) -> tuple[Conversation, bool]:
    """Ingest a conversation idempotently by external_call_id.

    Returns (conversation, created_new).
    """
    existing = db.scalar(
        select(Conversation)
        .where(Conversation.external_call_id == payload.external_call_id)
        .options(selectinload(Conversation.segments), selectinload(Conversation.events))
    )
    if existing is not None:
        db.add(
            AuditLog(
                conversation_id=existing.id,
                event_action="DUPLICATE_EVENT_SKIPPED",
                actor="ingestion_service",
                details_json={
                    "external_call_id": payload.external_call_id,
                    "reason": "Conversation already ingested",
                    "invariant": "INV-01",
                },
            )
        )
        db.commit()
        return existing, False

    meta = dict(payload.metadata_json or {})
    if "source" not in meta:
        meta["source"] = "user"

    conv = Conversation(
        external_call_id=payload.external_call_id,
        customer_id=payload.customer_id,
        agent_id=payload.agent_id,
        channel=payload.channel,
        scenario=payload.scenario,
        started_at=payload.started_at or utc_now(),
        ended_at=payload.ended_at,
        metadata_json=meta,
        processing_status="PENDING",
        verification_status="PENDING",
    )
    try:
        db.add(conv)
        db.flush()

        seen_seq: set[int] = set()
        for seg in payload.segments:
            if seg.sequence_number in seen_seq:
                continue
            seen_seq.add(seg.sequence_number)
            db.add(
                TranscriptSegment(
                    conversation_id=conv.id,
                    sequence_number=seg.sequence_number,
                    speaker=seg.speaker,
                    text=seg.text,
                    masked_text=mask_sensitive_text(seg.text),
                    timestamp_offset_ms=seg.timestamp_offset_ms,
                    metadata_json=seg.metadata_json,
                )
            )

        skipped_events = 0
        seen_local_keys: set[str] = set()
        for evt in payload.events:
            if evt.idempotency_key in seen_local_keys:
                skipped_events += 1
                continue
            seen_local_keys.add(evt.idempotency_key)
            existing_evt = db.scalar(
                select(AgentEvent).where(AgentEvent.idempotency_key == evt.idempotency_key)
            )
            if existing_evt is not None:
                skipped_events += 1
                continue
            db.add(
                AgentEvent(
                    conversation_id=conv.id,
                    idempotency_key=evt.idempotency_key,
                    event_type=evt.event_type,
                    actor=evt.actor,
                    customer_id=evt.customer_id,
                    action_name=evt.action_name,
                    occurred_at=evt.occurred_at or utc_now(),
                    payload_json=evt.payload_json,
                    processed=False,
                )
            )

        db.add(
            AuditLog(
                conversation_id=conv.id,
                event_action="CONVERSATION_INGESTED",
                actor="ingestion_service",
                details_json={
                    "external_call_id": conv.external_call_id,
                    "segments_count": len(seen_seq),
                    "events_count": len(seen_local_keys) - skipped_events,
                    "duplicate_events_skipped": skipped_events,
                },
            )
        )
        db.commit()
    except IntegrityError:
        # INV-01 concurrent idempotency guard: another worker committed this external_call_id first
        db.rollback()
        concurrent_existing = db.scalar(
            select(Conversation)
            .where(Conversation.external_call_id == payload.external_call_id)
            .options(selectinload(Conversation.segments), selectinload(Conversation.events))
        )
        if concurrent_existing is None:
            raise
        db.add(
            AuditLog(
                conversation_id=concurrent_existing.id,
                event_action="DUPLICATE_EVENT_SKIPPED",
                actor="ingestion_service",
                details_json={
                    "external_call_id": payload.external_call_id,
                    "reason": "Concurrent duplicate ingestion skipped safely",
                    "invariant": "INV-01",
                },
            )
        )
        db.commit()
        return concurrent_existing, False

    db.refresh(conv)

    if payload.auto_process:
        proc = processor or ConversationProcessor()
        proc.process_conversation(db, conv.id)
        db.refresh(conv)

    return conv, True
