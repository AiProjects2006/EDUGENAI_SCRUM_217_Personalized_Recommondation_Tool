"""Recommendation processing service coordinating the 5-stage pipeline, DB, cache, and notifications."""

from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable, Dict, Optional

from models import (
    ActivityCompletedEvent,
    ClientContextPayload,
    RecommendationBundleResponse,
    RecommendationFeedbackRequest,
    RecommendationToolOutput,
)
from notification_client import emit_recommendation_notification
from pipeline import RecommendationPipeline
from recommendation_db import RecommendationDatabase
from redis_cache import RecommendationRedisCache

log = logging.getLogger(__name__)


class RecommendationProcessor:
    """Coordinates pipeline execution, Recommendation DB persistence, Redis cache, and alerts."""

    def __init__(
        self,
        pipeline: Optional[RecommendationPipeline] = None,
        db: Optional[RecommendationDatabase] = None,
        cache: Optional[RecommendationRedisCache] = None,
        notifier: Optional[Callable[[RecommendationToolOutput], Awaitable[Any]]] = None,
    ) -> None:
        self.pipeline = pipeline or RecommendationPipeline()
        self.db = db or RecommendationDatabase()
        self.cache = cache or RecommendationRedisCache()
        self.notifier = notifier or emit_recommendation_notification

    def _to_bundle(
        self,
        output: RecommendationToolOutput,
        cache_hit: bool = False,
    ) -> RecommendationBundleResponse:
        return RecommendationBundleResponse(
            **output.model_dump(),
            cacheHit=cache_hit,
            storageBackend=self.db.backend,
        )

    @staticmethod
    def _has_live_client_signals(ctx: ClientContextPayload) -> bool:
        return any(
            [
                ctx.learningStyle,
                ctx.difficultyLevel,
                ctx.completedMapActivities,
                ctx.recentScores,
                ctx.subjectProgress,
                ctx.lastScorePercentage is not None,
            ]
        )

    async def get_recommendations(
        self,
        user_id: int,
        refresh: bool = False,
        auth_header: Optional[str] = None,
    ) -> RecommendationBundleResponse:
        """Fetch cached recommendations unless refresh=True, else compute and store."""
        if not refresh:
            cached = self.cache.get_bundle(user_id)
            if cached is not None:
                return cached.model_copy(
                    update={"cacheHit": True, "storageBackend": self.db.backend}
                )

        return await self.generate_and_store(
            user_id=user_id,
            client_context=None,
            auth_header=auth_header,
        )

    async def generate_and_store(
        self,
        user_id: int,
        client_context: Optional[ClientContextPayload] = None,
        auth_header: Optional[str] = None,
    ) -> RecommendationBundleResponse:
        """Run the 5-stage pipeline, persist results, update Redis cache, and notify."""
        if (
            client_context is not None
            and not client_context.forceRefresh
            and not self._has_live_client_signals(client_context)
        ):
            cached = self.cache.get_bundle(user_id)
            if cached is not None:
                return cached.model_copy(
                    update={"cacheHit": True, "storageBackend": self.db.backend}
                )

        dismissed_ids = self.db.get_dismissed_ids(user_id)
        output = await self.pipeline.run(
            user_id=user_id,
            client_context=client_context,
            auth_header=auth_header,
            dismissed_ids=dismissed_ids,
        )
        bundle = self._to_bundle(output, cache_hit=False)

        self.db.save_bundle(bundle)
        self.cache.set_bundle(bundle)
        try:
            await self.notifier(bundle)
        except Exception as exc:
            log.debug("Notification emitter failed cleanly: %s", exc)
        return bundle

    async def get_profile_and_analysis(
        self,
        user_id: int,
        auth_header: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Return persisted profile/analysis or compute it if not yet stored."""
        saved = self.db.get_saved_profile(user_id)
        if saved:
            return saved

        bundle = await self.generate_and_store(user_id=user_id, auth_header=auth_header)
        return {
            "userId": user_id,
            "profile": bundle.profile.model_dump(),
            "analysis": bundle.analysis.model_dump(),
            "mascotTip": bundle.mascotTip,
            "updatedAt": bundle.generatedAt,
            "storageBackend": self.db.backend,
        }

    def record_feedback(
        self,
        recommendation_id: str,
        req: RecommendationFeedbackRequest,
        user_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Record feedback in DB and invalidate stale cache for DISMISSED/COMPLETED actions."""
        resolved_uid = self.db.record_feedback(
            recommendation_id=recommendation_id,
            action=req.action,
            user_id=user_id,
            rating=req.rating,
            comment=req.comment,
        )
        if resolved_uid is not None and req.action in {"DISMISSED", "COMPLETED"}:
            self.cache.invalidate(resolved_uid)
        return {
            "status": "RECORDED",
            "recommendationId": recommendation_id,
            "action": req.action,
            "userId": resolved_uid,
        }

    def handle_activity_completed(self, event: ActivityCompletedEvent) -> Dict[str, Any]:
        """Invalidate cached recommendations whenever a student completes an activity."""
        self.cache.invalidate(event.userId)
        return {
            "status": "CACHE_INVALIDATED",
            "userId": event.userId,
        }
