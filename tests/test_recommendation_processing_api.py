"""Tests for Stage 8: RecommendationProcessor, FastAPI REST API, and Notification Emitter."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys
import unittest
from fastapi.testclient import TestClient
import httpx

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from main import create_app
from models import (
    ActivityCompletedEvent,
    LearningProfileAnalysis,
    RecommendationCandidate,
    RecommendationFeedbackRequest,
    RecommendationToolOutput,
    StudentLearningProfile,
)
from notification_client import emit_recommendation_notification
from pipeline import RecommendationPipeline
from recommendation_generation import RecommendationGenerator
from recommendation_processing import RecommendationProcessor
from redis_cache import RecommendationRedisCache
from student_data_collection import StudentDataCollector


def _mock_microservices_transport(counter: dict[str, int] | None = None) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if counter is not None and ":8081/api/users/" in url:
            counter["calls"] = counter.get("calls", 0) + 1
        if ":8081/api/users/42" in url:
            return httpx.Response(200, json={"id": 42, "firstName": "Nethmi", "lastName": "Perera"})
        if ":8084/api/v1/preferences/user/42" in url:
            return httpx.Response(
                200, json={"userId": 42, "learningStyle": "VISUAL", "difficultyLevel": "ADAPTIVE"}
            )
        if ":8084/api/v1/enrollments/user/42" in url:
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "data": [
                        {"enrollmentId": 10, "courseId": 101, "status": "ACTIVE", "studentGrade": "Grade 4"},
                    ],
                },
            )
        if ":8082/api/v1/subjects" in url:
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "data": [
                        {"subjectId": 1, "name": "Mathematics"},
                        {"subjectId": 2, "name": "ICT"},
                    ],
                },
            )
        if ":8082/api/v1/courses" in url:
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "data": [
                        {
                            "courseId": 101,
                            "subjectId": 1,
                            "title": "Fractions & Decimals",
                            "gradeLevel": "Grade 4",
                            "level": "INTERMEDIATE",
                            "status": "PUBLISHED",
                        },
                        {
                            "courseId": 102,
                            "subjectId": 2,
                            "title": "Digital Tools",
                            "gradeLevel": "Grade 4",
                            "level": "BEGINNER",
                            "status": "PUBLISHED",
                        },
                    ],
                },
            )
        if ":8082/api/v1/modules" in url:
            return httpx.Response(
                200,
                json={"success": True, "data": [{"moduleId": 201, "courseId": 101, "title": "Pizza Fractions"}]},
            )
        if ":8083/api/v1/activities" in url:
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "data": [
                        {
                            "activityId": 301,
                            "moduleId": 201,
                            "displayOrder": 1,
                            "title": "Half & Quarter Quiz",
                            "activityType": "MCQ",
                            "difficulty": "MEDIUM",
                            "status": "PUBLISHED",
                            "createdByRole": "CONTENT_CREATOR",
                        },
                        {
                            "activityId": 302,
                            "moduleId": 201,
                            "displayOrder": 2,
                            "title": "Fraction Hotspot",
                            "activityType": "HOTSPOT",
                            "difficulty": "MEDIUM",
                            "status": "PUBLISHED",
                            "createdByRole": "CONTENT_CREATOR",
                        },
                    ],
                },
            )
        if ":8088/api/v1/progress/summary/user/42" in url:
            return httpx.Response(
                200,
                json={
                    "starsEarned": 25,
                    "mapActivitiesDone": 1,
                    "averageScore": 45.0,
                    "subjectProgress": {"Mathematics": {"percentage": 35.0}},
                    "badges": [{"id": "first_quest", "earned": True}],
                },
            )
        if ":8088/api/v1/progress/activities/user/42" in url:
            return httpx.Response(
                200,
                json=[
                    {
                        "activityId": 301,
                        "moduleId": 201,
                        "subjectName": "Mathematics",
                        "scorePercentage": 45.0,
                        "isPassed": True,
                    }
                ],
            )
        return httpx.Response(404, json={"error": "Not found"})

    return httpx.MockTransport(handler)


class _InMemoryRedisSpy:
    def __init__(self) -> None:
        self.data: dict[str, str] = {}

    def ping(self) -> bool:
        return True

    def get(self, key: str):
        return self.data.get(key)

    def setex(self, key: str, _ttl: int, val: str) -> None:
        self.data[key] = val

    def delete(self, key: str) -> None:
        self.data.pop(key, None)


class _FakeMySQLDatabase:
    """Small MySQL-shaped test double; production uses RecommendationDatabase."""

    backend = "mysql"

    def __init__(self) -> None:
        self.bundle = None
        self.dismissed_ids: set[str] = set()

    def get_dismissed_ids(self, _user_id: int) -> set[str]:
        return set(self.dismissed_ids)

    def save_bundle(self, bundle: RecommendationToolOutput) -> None:
        self.bundle = bundle

    def get_saved_profile(self, user_id: int):
        if self.bundle is None:
            return None
        return {
            "userId": user_id,
            "profile": self.bundle.profile.model_dump(),
            "analysis": self.bundle.analysis.model_dump(),
            "mascotTip": self.bundle.mascotTip,
            "updatedAt": self.bundle.generatedAt,
            "storageBackend": self.backend,
        }

    def record_feedback(
        self,
        recommendation_id: str,
        action: str,
        user_id: int | None = None,
        rating: int | None = None,
        comment: str | None = None,
    ) -> int | None:
        del rating, comment
        if action == "DISMISSED":
            self.dismissed_ids.add(recommendation_id)
        return user_id


class RecommendationProcessingAndApiTests(unittest.TestCase):
    def setUp(self) -> None:
        pass

    def _build_processor(self, counter: dict[str, int] | None = None, emitted: list[int] | None = None):
        db = _FakeMySQLDatabase()
        cache = RecommendationRedisCache(ttl_seconds=300, client=_InMemoryRedisSpy())
        pipeline = RecommendationPipeline(
            collector=StudentDataCollector(transport=_mock_microservices_transport(counter)),
            generator=RecommendationGenerator(enable_llm=False),
        )

        async def spy_notifier(bundle: RecommendationToolOutput) -> bool:
            if emitted is not None:
                emitted.append(bundle.userId)
            return True

        return RecommendationProcessor(pipeline=pipeline, db=db, cache=cache, notifier=spy_notifier)

    def test_notification_emitter_posts_event_and_handles_offline_service(self) -> None:
        output = RecommendationToolOutput(
            userId=42,
            generatedAt="2026-11-28T00:00:00Z",
            mascotTip="Try Half & Quarter Quiz next!",
            profile=StudentLearningProfile(userId=42),
            analysis=LearningProfileAnalysis(),
            recommendations=[
                RecommendationCandidate(
                    recommendationId="map-activity-301",
                    itemType="ACTIVITY",
                    actionType="RETRY_MAP",
                    title="Half & Quarter Quiz",
                    description="Math retry",
                    subject="Mathematics",
                    priorityScore=96.0,
                    rank=1,
                )
            ],
            recommendedCourses=[],
            recommendedActivities=[],
            studyTips=[],
            sourceHealth={"activityService": "ok"},
        )

        captured: list[dict] = []

        def ok_handler(request: httpx.Request) -> httpx.Response:
            captured.append({"url": str(request.url), "body": json.loads(request.content.decode())})
            return httpx.Response(202, json={"status": "ACCEPTED"})

        sent = asyncio.run(
            emit_recommendation_notification(
                output,
                notification_service_url="http://localhost:8085",
                transport=httpx.MockTransport(ok_handler),
            )
        )
        self.assertTrue(sent)
        self.assertEqual(captured[0]["url"], "http://localhost:8085/api/notifications/test")
        self.assertEqual(captured[0]["body"]["eventType"], "RECOMMENDATION_READY")
        self.assertEqual(captured[0]["body"]["recipientId"], "42")
        self.assertEqual(captured[0]["body"]["data"]["recommendationId"], "map-activity-301")

        # Empty URL skips emission cleanly without errors
        skipped = asyncio.run(emit_recommendation_notification(output, notification_service_url=""))
        self.assertFalse(skipped)

        # Unreachable service does not raise
        def fail_handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("Notification service down", request=request)

        failed = asyncio.run(
            emit_recommendation_notification(
                output,
                notification_service_url="http://localhost:8085",
                transport=httpx.MockTransport(fail_handler),
            )
        )
        self.assertFalse(failed)

    def test_processor_cache_refresh_feedback_and_activity_completed(self) -> None:
        counter = {"calls": 0}
        emitted: list[int] = []
        processor = self._build_processor(counter=counter, emitted=emitted)

        first = asyncio.run(processor.generate_and_store(user_id=42))
        self.assertFalse(first.cacheHit)
        self.assertEqual(counter["calls"], 1)
        self.assertEqual(emitted, [42])

        # Cached read avoids re-running Stage 1
        second = asyncio.run(processor.get_recommendations(user_id=42))
        self.assertTrue(second.cacheHit)
        self.assertEqual(counter["calls"], 1)

        # refresh=True bypasses cache
        refreshed = asyncio.run(processor.get_recommendations(user_id=42, refresh=True))
        self.assertFalse(refreshed.cacheHit)
        self.assertEqual(counter["calls"], 2)

        # DISMISSED feedback invalidates cache and removes item on next run
        dismiss_target = refreshed.recommendations[-1].recommendationId
        fb = processor.record_feedback(
            dismiss_target,
            RecommendationFeedbackRequest(action="DISMISSED", rating=3),
            user_id=42,
        )
        self.assertEqual(fb["status"], "RECORDED")
        self.assertIsNone(processor.cache.get_bundle(42))

        after_dismiss = asyncio.run(processor.get_recommendations(user_id=42))
        self.assertFalse(after_dismiss.cacheHit)
        self.assertNotIn(dismiss_target, [r.recommendationId for r in after_dismiss.recommendations])

        # Activity completion event invalidates cache
        evt_res = processor.handle_activity_completed(
            ActivityCompletedEvent(userId=42, activityId=301, subjectName="Mathematics", scorePercentage=85.0)
        )
        self.assertEqual(evt_res["status"], "CACHE_INVALIDATED")
        self.assertIsNone(processor.cache.get_bundle(42))

    def test_fastapi_endpoints_end_to_end(self) -> None:
        processor = self._build_processor()
        client = TestClient(create_app(processor=processor))

        root_resp = client.get("/")
        self.assertEqual(root_resp.status_code, 200)
        self.assertEqual(root_resp.json()["service"], "ai-recommendation-service")

        health_resp = client.get("/health")
        self.assertEqual(health_resp.status_code, 200)
        self.assertEqual(health_resp.json()["status"], "UP")
        self.assertEqual(health_resp.json()["recommendationDb"], "mysql")
        self.assertEqual(health_resp.json()["redisCache"], "redis")

        gen_resp = client.post(
            "/api/v1/recommendations/user/42/generate",
            json={"studentName": "Nethmi Perera", "learningStyle": "VISUAL", "forceRefresh": True},
        )
        self.assertEqual(gen_resp.status_code, 200)
        gen_data = gen_resp.json()
        self.assertFalse(gen_data["cacheHit"])
        self.assertEqual(gen_data["userId"], 42)
        self.assertTrue(len(gen_data["recommendations"]) >= 3)

        get_resp = client.get("/api/v1/recommendations/user/42")
        self.assertEqual(get_resp.status_code, 200)
        self.assertTrue(get_resp.json()["cacheHit"])

        profile_resp = client.get("/api/v1/recommendations/user/42/profile")
        self.assertEqual(profile_resp.status_code, 200)
        self.assertIn("Mathematics", profile_resp.json()["analysis"]["weakSubjects"])

        target_id = gen_data["recommendations"][0]["recommendationId"]
        fb_resp = client.post(
            f"/api/v1/recommendations/{target_id}/feedback?userId=42",
            json={"action": "DISMISSED", "rating": 4, "comment": "Practiced offline"},
        )
        self.assertEqual(fb_resp.status_code, 200)
        self.assertEqual(fb_resp.json()["status"], "RECORDED")

        # After dismissal, cache was cleared and dismissed ID is absent on next GET
        rebuilt_resp = client.get("/api/v1/recommendations/user/42")
        self.assertEqual(rebuilt_resp.status_code, 200)
        rebuilt_data = rebuilt_resp.json()
        self.assertFalse(rebuilt_data["cacheHit"])
        self.assertNotIn(target_id, [r["recommendationId"] for r in rebuilt_data["recommendations"]])

        evt_resp = client.post(
            "/api/v1/recommendations/events/activity-completed",
            json={"userId": 42, "activityId": 302, "subjectName": "Mathematics", "scorePercentage": 90},
        )
        self.assertEqual(evt_resp.status_code, 200)
        self.assertEqual(evt_resp.json()["status"], "CACHE_INVALIDATED")


if __name__ == "__main__":
    unittest.main(verbosity=2)
