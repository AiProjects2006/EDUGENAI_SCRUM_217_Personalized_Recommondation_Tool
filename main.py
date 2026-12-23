"""FastAPI Entrypoint for the AI Personalized Recommendation Service."""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from fastapi import FastAPI, Header, Query
from fastapi.middleware.cors import CORSMiddleware

from config import settings
from models import (
    ActivityCompletedEvent,
    ClientContextPayload,
    RecommendationBundleResponse,
    RecommendationFeedbackRequest,
)
from recommendation_processing import RecommendationProcessor

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)


def _get_processor(application: FastAPI) -> RecommendationProcessor:
    proc: Optional[RecommendationProcessor] = getattr(application.state, "processor", None)
    if proc is None:
        proc = RecommendationProcessor()
        application.state.processor = proc
    return proc


def create_app(processor: Optional[RecommendationProcessor] = None) -> FastAPI:
    """Create the FastAPI application wired to a RecommendationProcessor instance."""
    application = FastAPI(
        title="EduGenAI AI Personalized Recommendation Service",
        version="1.0.0",
        description=(
            "Collects student, course, progress, settings, enrollment, and activity signals; "
            "analyzes learning profiles; generates and ranks personalized recommendations; "
            "and persists results in Recommendation DB and Redis Cache."
        ),
    )
    application.state.processor = processor

    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.get("/")
    def home() -> Dict[str, Any]:
        proc = _get_processor(application)
        return {
            "service": "ai-recommendation-service",
            "status": "RUNNING",
            "port": settings.port,
            "dbBackend": proc.db.backend,
            "cacheBackend": proc.cache.backend,
        }

    @application.get("/health")
    def health() -> Dict[str, Any]:
        proc = _get_processor(application)
        return {
            "status": "UP",
            "recommendationDb": proc.db.backend,
            "redisCache": proc.cache.backend,
        }

    @application.get(
        "/api/v1/recommendations/user/{user_id}",
        response_model=RecommendationBundleResponse,
    )
    async def get_recommendations_for_user(
        user_id: int,
        refresh: bool = Query(default=False, description="Bypass Redis cache and recompute"),
        authorization: Optional[str] = Header(default=None),
    ) -> RecommendationBundleResponse:
        return await _get_processor(application).get_recommendations(
            user_id=user_id,
            refresh=refresh,
            auth_header=authorization,
        )

    @application.post(
        "/api/v1/recommendations/user/{user_id}/generate",
        response_model=RecommendationBundleResponse,
    )
    async def generate_recommendations_for_user(
        user_id: int,
        client_context: Optional[ClientContextPayload] = None,
        authorization: Optional[str] = Header(default=None),
    ) -> RecommendationBundleResponse:
        return await _get_processor(application).generate_and_store(
            user_id=user_id,
            client_context=client_context,
            auth_header=authorization,
        )

    @application.get("/api/v1/recommendations/user/{user_id}/profile")
    async def get_student_learning_profile(
        user_id: int,
        authorization: Optional[str] = Header(default=None),
    ) -> Dict[str, Any]:
        return await _get_processor(application).get_profile_and_analysis(
            user_id=user_id,
            auth_header=authorization,
        )

    @application.post("/api/v1/recommendations/{recommendation_id}/feedback")
    def submit_recommendation_feedback(
        recommendation_id: str,
        request: RecommendationFeedbackRequest,
        userId: Optional[int] = Query(default=None),
    ) -> Dict[str, Any]:
        return _get_processor(application).record_feedback(
            recommendation_id=recommendation_id,
            req=request,
            user_id=userId,
        )

    @application.post("/api/v1/recommendations/events/activity-completed")
    def on_activity_completed(event: ActivityCompletedEvent) -> Dict[str, Any]:
        return _get_processor(application).handle_activity_completed(event)

    return application


app = create_app()
