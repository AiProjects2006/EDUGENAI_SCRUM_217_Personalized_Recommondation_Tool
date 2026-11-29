"""Non-blocking Notification Service event emitter for newly generated recommendations."""

from __future__ import annotations

from datetime import datetime, timezone
import logging
from typing import Any, Dict, Optional
import uuid
import httpx

from config import settings
from models import RecommendationToolOutput

log = logging.getLogger(__name__)


def build_recommendation_notification_event(bundle: RecommendationToolOutput) -> Dict[str, Any]:
    """Build a NotificationEvent payload compatible with the Java Notification Service."""
    top = bundle.recommendations[0]
    return {
        "eventId": str(uuid.uuid4()),
        "eventType": "RECOMMENDATION_READY",
        "recipientId": str(bundle.userId),
        "recipientEmail": None,
        "subject": f"New Recommendation: {top.title}",
        "message": bundle.mascotTip or f"Try {top.title} next to boost your {top.subject} progress!",
        "occurredAt": datetime.now(timezone.utc).isoformat(),
        "data": {
            "recommendationId": top.recommendationId,
            "itemType": top.itemType,
            "actionType": top.actionType,
            "priorityScore": top.priorityScore,
            "subject": top.subject,
        },
    }


async def emit_recommendation_notification(
    bundle: RecommendationToolOutput,
    notification_service_url: Optional[str] = None,
    transport: Optional[httpx.AsyncBaseTransport] = None,
) -> bool:
    """Emit RECOMMENDATION_READY to Notification Service without failing pipeline requests."""
    raw_url = (
        settings.notification_service_url
        if notification_service_url is None
        else notification_service_url
    )
    base_url = str(raw_url or "").strip().rstrip("/")
    if not base_url or not bundle.recommendations:
        return False

    event = build_recommendation_notification_event(bundle)
    client_kwargs: Dict[str, Any] = {"timeout": httpx.Timeout(1.5)}
    if transport is not None:
        client_kwargs["transport"] = transport

    try:
        async with httpx.AsyncClient(**client_kwargs) as client:
            resp = await client.post(f"{base_url}/api/notifications/test", json=event)
            return resp.is_success
    except Exception as exc:
        log.debug("Notification Service emit skipped: %s", exc)
        return False
