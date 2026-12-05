from __future__ import annotations

import json
from typing import Any

from redis import Redis

from voiceguard.config import get_settings
from voiceguard.core.logging import get_logger

logger = get_logger(__name__)


class RedisStreamQueue:
    """Optional Redis Streams producer/consumer for asynchronous conversation processing.

    Falls back gracefully to inline processing when Redis is unavailable or disabled.
    """

    def __init__(self, client: Redis | None = None) -> None:
        settings = get_settings()
        self.stream_key = settings.redis_stream_key
        self.consumer_group = settings.redis_consumer_group
        self.backend_mode = settings.queue_backend
        self.redis_url = settings.redis_url
        self._client = client

    def _get_client(self) -> Redis | None:
        if self._client is not None:
            return self._client
        if self.backend_mode == "inline":
            return None
        try:
            client = Redis.from_url(self.redis_url, decode_responses=True, socket_connect_timeout=0.25)
            client.ping()
            self._client = client
            return client
        except Exception as exc:
            if self.backend_mode == "redis":
                logger.warning("Redis configured as required backend but unreachable: %s", exc)
            return None

    def is_available(self) -> bool:
        client = self._get_client()
        if client is None:
            return False
        try:
            return bool(client.ping())
        except Exception:
            return False

    def ensure_consumer_group(self) -> bool:
        client = self._get_client()
        if client is None:
            return False
        try:
            client.xgroup_create(self.stream_key, self.consumer_group, id="0", mkstream=True)
        except Exception as exc:
            if "BUSYGROUP" not in str(exc):
                logger.warning("Could not create Redis consumer group: %s", exc)
                return False
        return True

    def enqueue_conversation(self, conversation_id: str, idempotency_key: str | None = None) -> tuple[bool, str | None]:
        """Publish a conversation processing job to Redis Stream.

        Returns (enqueued, message_id).
        """
        client = self._get_client()
        if client is None:
            return False, None
        self.ensure_consumer_group()
        payload: dict[str, Any] = {
            "conversation_id": conversation_id,
            "idempotency_key": idempotency_key or "",
        }
        msg_id = client.xadd(self.stream_key, {"payload": json.dumps(payload)})
        return True, str(msg_id)

    def read_batch(self, consumer_name: str = "worker-1", count: int = 10, block_ms: int = 100) -> list[tuple[str, dict[str, Any]]]:
        client = self._get_client()
        if client is None:
            return []
        self.ensure_consumer_group()
        entries = client.xreadgroup(
            groupname=self.consumer_group,
            consumername=consumer_name,
            streams={self.stream_key: ">"},
            count=count,
            block=block_ms,
        )
        jobs: list[tuple[str, dict[str, Any]]] = []
        for _, messages in entries:
            for msg_id, fields in messages:
                raw = fields.get("payload", "{}")
                jobs.append((str(msg_id), json.loads(raw)))
        return jobs

    def ack(self, message_id: str) -> None:
        client = self._get_client()
        if client is not None:
            client.xack(self.stream_key, self.consumer_group, message_id)

    def stream_length(self) -> int:
        client = self._get_client()
        if client is None:
            return 0
        try:
            return int(client.xlen(self.stream_key))
        except Exception:
            return 0
