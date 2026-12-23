"""Redis cache client with TTL and key invalidation."""

from __future__ import annotations

import json
import logging
from typing import Any, Iterable, Optional

from config import settings
from models import RecommendationBundleResponse, RecommendationToolOutput

log = logging.getLogger(__name__)


class RecommendationRedisCache:
    """Caches per-student recommendation bundles in Redis with TTL and invalidation."""

    def __init__(
        self,
        host: str = settings.redis_host,
        port: int = settings.redis_port,
        db: int = settings.redis_db,
        ttl_seconds: int = settings.cache_ttl_seconds,
        client: Optional[Any] = None,
    ) -> None:
        self.ttl_seconds = max(1, int(ttl_seconds))
        self._client: Any

        if client is not None:
            try:
                if callable(getattr(client, "ping", None)):
                    client.ping()
                self._client = client
            except Exception as exc:
                raise RuntimeError("Redis is required but the configured Redis client is unavailable.") from exc
        else:
            try:
                import redis

                self._client = redis.Redis(
                    host=host,
                    port=port,
                    db=db,
                    decode_responses=True,
                    socket_connect_timeout=1.0,
                    socket_timeout=1.0,
                )
                self._client.ping()
                log.info("Connected to Redis Cache at %s:%s", host, port)
            except Exception as exc:
                raise RuntimeError(
                    f"Redis is required but unavailable at {host}:{port}. "
                    "Start Redis or check REDIS_HOST, REDIS_PORT, and REDIS_DB."
                ) from exc

        self.backend = "redis"

    @staticmethod
    def _key(user_id: int) -> str:
        return f"rec:user:{user_id}:v1"

    def get(self, user_id: int) -> Optional[str]:
        """Return raw cached JSON for a student, or None on miss/expiry."""
        return self._client.get(self._key(user_id))

    def set(
        self,
        user_id: int,
        payload_json: str,
        ttl_seconds: Optional[int] = None,
    ) -> None:
        """Store raw JSON in Redis with a TTL."""
        ttl = max(1, int(self.ttl_seconds if ttl_seconds is None else ttl_seconds))
        self._client.setex(self._key(user_id), ttl, payload_json)

    def get_bundle(self, user_id: int) -> Optional[RecommendationBundleResponse]:
        """Deserialize a cached recommendation bundle, flagging cacheHit=True."""
        raw = self.get(user_id)
        if not raw:
            return None
        try:
            data = json.loads(raw)
            data["cacheHit"] = True
            return RecommendationBundleResponse(**data)
        except Exception as exc:
            log.debug("Cache deserialize error for user %s: %s", user_id, exc)
            self.invalidate(user_id)
            return None

    def set_bundle(
        self,
        bundle: RecommendationToolOutput,
        ttl_seconds: Optional[int] = None,
    ) -> None:
        """Serialize and cache a RecommendationToolOutput or RecommendationBundleResponse."""
        self.set(bundle.userId, bundle.model_dump_json(), ttl_seconds=ttl_seconds)

    def invalidate(self, user_id: int) -> None:
        """Delete a student's cached recommendation bundle from Redis."""
        self._client.delete(self._key(user_id))

    def invalidate_users(self, user_ids: Iterable[int]) -> None:
        """Invalidate cached recommendation bundles for multiple students."""
        for uid in user_ids:
            self.invalidate(int(uid))
