"""Tests for mandatory MySQL persistence and Redis caching."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from models import CollectedStudentData
from pipeline import RecommendationPipeline
from recommendation_db import RecommendationDatabase
from recommendation_generation import RecommendationGenerator
from redis_cache import RecommendationRedisCache


def _build_ranked_output(user_id: int = 42):
    data = CollectedStudentData(
        userId=user_id,
        userProfile={"id": user_id, "firstName": "Nethmi", "lastName": "Perera"},
        preferences={"learningStyle": "VISUAL", "difficultyLevel": "ADAPTIVE"},
        enrollments=[
            {"enrollmentId": 10, "courseId": 101, "status": "ACTIVE", "studentGrade": "Grade 4"},
        ],
        subjects=[
            {"subjectId": 1, "name": "Mathematics"},
            {"subjectId": 2, "name": "ICT"},
        ],
        courses=[
            {"courseId": 101, "subjectId": 1, "title": "Fractions & Decimals", "gradeLevel": "Grade 4", "status": "PUBLISHED"},
            {"courseId": 102, "subjectId": 2, "title": "Digital Tools", "gradeLevel": "Grade 4", "status": "PUBLISHED"},
        ],
        modules=[{"moduleId": 201, "courseId": 101, "title": "Pizza Fractions"}],
        activities=[
            {"activityId": 301, "moduleId": 201, "displayOrder": 1, "title": "Half & Quarter Quiz", "activityType": "MCQ", "difficulty": "MEDIUM", "status": "PUBLISHED", "createdByRole": "CONTENT_CREATOR"},
        ],
        progressSummary={"starsEarned": 25, "mapActivitiesDone": 1, "averageScore": 45.0},
        progressHistory=[
            {"activityId": 301, "moduleId": 201, "subjectName": "Mathematics", "scorePercentage": 45.0, "isPassed": True},
        ],
    )
    pipeline = RecommendationPipeline(generator=RecommendationGenerator(enable_llm=False))
    return data, pipeline, pipeline.run_from_collected(data)


class _FakeRedisClient:
    """Minimal in-memory mock implementing ping/get/setex/delete for Redis tests."""

    def __init__(self, fail_ping: bool = False) -> None:
        self.fail_ping = fail_ping
        self.store: dict[str, tuple[int, str]] = {}
        self.now = 100.0

    def ping(self) -> bool:
        if self.fail_ping:
            raise ConnectionError("Redis unreachable")
        return True

    def setex(self, key: str, ttl: int, value: str) -> None:
        self.store[key] = (ttl, value)
        self._expiry = getattr(self, "_expiry", {})
        self._expiry[key] = self.now + ttl

    def get(self, key: str):
        exp = getattr(self, "_expiry", {}).get(key)
        if exp is None or self.now >= exp:
            self.store.pop(key, None)
            return None
        return self.store[key][1]

    def delete(self, key: str) -> None:
        self.store.pop(key, None)
        getattr(self, "_expiry", {}).pop(key, None)


class RecommendationDbAndCacheTests(unittest.TestCase):
    def test_mysql_backend_initialization_and_upsert_queries(self) -> None:
        executed_sql: list[str] = []

        class FakeCursor:
            def __init__(self) -> None:
                self._rows: list[tuple[object, ...]] = []

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def execute(self, sql: str, _params=None) -> None:
                executed_sql.append(" ".join(sql.split()))
                if sql.strip().upper().startswith("SELECT RECOMMENDATION_ID"):
                    self._rows = []

            def fetchall(self):
                return self._rows

            def fetchone(self):
                return None

        class FakeMySQLConnection:
            def cursor(self):
                return FakeCursor()

            def close(self) -> None:
                pass

            def rollback(self) -> None:
                pass

        fake_pymysql = type(
            "FakePyMySQLModule",
            (),
            {"connect": staticmethod(lambda **_kw: FakeMySQLConnection())},
        )()

        with patch.dict(sys.modules, {"pymysql": fake_pymysql}):
            db = RecommendationDatabase(
                mysql_database="recommendation_db",
            )
            self.assertEqual(db.backend, "mysql")
            _, _, output = _build_ranked_output(user_id=10)
            db.save_bundle(output)
            db.record_feedback("course-101", "COMPLETED", user_id=10, rating=5)

        joined = "\n".join(executed_sql)
        self.assertIn("CREATE DATABASE IF NOT EXISTS `recommendation_db`", joined)
        self.assertIn("ON DUPLICATE KEY UPDATE", joined)
        self.assertIn("INSERT INTO recommendation_feedback", joined)

    def test_mysql_is_required_when_connection_fails(self) -> None:
        def fail_connect(**_kw):
            raise ConnectionError("MySQL offline")

        failing_pymysql = type(
            "FailingPyMySQLModule",
            (),
            {"connect": staticmethod(fail_connect)},
        )()
        with patch.dict(sys.modules, {"pymysql": failing_pymysql}):
            with self.assertRaisesRegex(RuntimeError, "MySQL is required"):
                RecommendationDatabase()

    def test_redis_cache_ttl_bundle_roundtrip_and_invalidation(self) -> None:
        fake_client = _FakeRedisClient()
        cache = RecommendationRedisCache(ttl_seconds=60, client=fake_client)
        self.assertEqual(cache.backend, "redis")

        _, _, output = _build_ranked_output(user_id=42)
        cache.set_bundle(output, ttl_seconds=30)

        cached = cache.get_bundle(42)
        self.assertIsNotNone(cached)
        self.assertTrue(cached.cacheHit)
        self.assertEqual(cached.userId, 42)
        self.assertEqual(len(cached.recommendations), len(output.recommendations))

        # Invalidating removes the Redis entry
        cache.invalidate(42)
        self.assertIsNone(cache.get_bundle(42))

        # Expired TTL returns None
        cache.set_bundle(output, ttl_seconds=10)
        fake_client.now += 15.0
        self.assertIsNone(cache.get(42))

    def test_redis_is_required_when_unavailable(self) -> None:
        unreachable_client = _FakeRedisClient(fail_ping=True)

        with patch("redis.Redis", side_effect=ConnectionError("Redis offline")):
            with self.assertRaisesRegex(RuntimeError, "Redis is required"):
                RecommendationRedisCache(ttl_seconds=5)

        with self.assertRaisesRegex(RuntimeError, "Redis is required"):
            RecommendationRedisCache(ttl_seconds=5, client=unreachable_client)


if __name__ == "__main__":
    unittest.main(verbosity=2)
