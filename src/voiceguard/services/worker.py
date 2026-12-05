from __future__ import annotations

import time

from voiceguard.core.logging import configure_logging, get_logger
from voiceguard.db.session import get_session_factory
from voiceguard.services.processor import ConversationProcessor
from voiceguard.services.stream_queue import RedisStreamQueue

logger = get_logger(__name__)


def process_pending_stream_batch(
    queue: RedisStreamQueue,
    processor: ConversationProcessor | None = None,
    consumer_name: str = "worker-1",
    count: int = 10,
) -> int:
    """Consume and process up to `count` messages from the Redis Stream."""
    proc = processor or ConversationProcessor()
    jobs = queue.read_batch(consumer_name=consumer_name, count=count, block_ms=100)
    if not jobs:
        return 0

    SessionLocal = get_session_factory()
    processed = 0
    for msg_id, payload in jobs:
        conv_id = payload.get("conversation_id")
        idem_key = payload.get("idempotency_key") or None
        if not conv_id:
            queue.ack(msg_id)
            continue
        with SessionLocal() as db:
            proc.process_conversation(
                db=db,
                conversation_id=conv_id,
                idempotency_key=idem_key,
                queue_backend="redis_streams",
            )
        queue.ack(msg_id)
        processed += 1
    return processed


def run_worker_loop(poll_interval_seconds: float = 0.5) -> None:
    configure_logging()
    queue = RedisStreamQueue()
    processor = ConversationProcessor()
    logger.info("VoiceGuard Redis Streams worker started on stream '%s'", queue.stream_key)
    while True:
        try:
            count = process_pending_stream_batch(queue, processor=processor)
            if count == 0:
                time.sleep(poll_interval_seconds)
        except KeyboardInterrupt:
            logger.info("Worker shutting down cleanly")
            break
        except Exception as exc:
            logger.exception("Worker loop error: %s", exc)
            time.sleep(2.0)


if __name__ == "__main__":
    run_worker_loop()
