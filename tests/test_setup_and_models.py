"""Tests for Personalized Recommendation Tool Foundation setup, config, and Pydantic schemas."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import Settings, load_env_configuration, settings
from models import (
    ActivityCompletedEvent,
    BadgeOpportunity,
    ClientContextPayload,
    CollectedStudentData,
    LearningProfileAnalysis,
    RecommendationBundleResponse,
    RecommendationCandidate,
    RecommendationFeedbackRequest,
    RecommendationToolOutput,
    StudentLearningProfile,
    SubjectLearningStat,
)


class SetupAndModelsTests(unittest.TestCase):
    def test_settings_defaults_match_microservices_architecture(self) -> None:
        cfg = Settings()
        self.assertEqual(cfg.port, 8092)
        self.assertEqual(cfg.tool_port, 8001)
        self.assertEqual(cfg.user_service_url, "http://localhost:8081")
        self.assertEqual(cfg.course_service_url, "http://localhost:8082")
        self.assertEqual(cfg.activity_service_url, "http://localhost:8083")
        self.assertEqual(cfg.enrollment_service_url, "http://localhost:8084")
        self.assertEqual(cfg.settings_service_url, "http://localhost:8084")
        self.assertEqual(cfg.progress_service_url, "http://localhost:8088")
        self.assertEqual(cfg.notification_service_url, "")
        self.assertEqual(cfg.mysql_database, "recommendation_db")
        self.assertEqual(cfg.redis_host, "localhost")
        self.assertEqual(cfg.redis_port, 6379)
        self.assertEqual(cfg.cache_ttl_seconds, 900)

    def test_load_env_configuration_supports_file_and_folder_with_fallback(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            local_file = root / "local.env"
            fallback_file = root / "fallback.env"
            local_file.write_text("GEMINI_API_KEY=local-gem\nOPENAI_API_KEY=\n", encoding="utf-8")
            fallback_file.write_text(
                "GEMINI_API_KEY=fb-gem\nOPENAI_API_KEY=fb-oa\nXAI_API_KEY=fb-xai\n",
                encoding="utf-8",
            )
            env_map = {}
            loaded = load_env_configuration(local_file, fallback_file, environ=env_map)
            self.assertEqual(loaded, [local_file, fallback_file])
            self.assertEqual(env_map["GEMINI_API_KEY"], "local-gem")
            self.assertEqual(env_map["OPENAI_API_KEY"], "fb-oa")
            self.assertEqual(env_map["XAI_API_KEY"], "fb-xai")

            env_dir = root / ".env_dir"
            env_dir.mkdir()
            (env_dir / ".env.ai").write_text("XAI_API_KEY=dir-xai\n", encoding="utf-8")
            dir_map = {}
            dir_loaded = load_env_configuration(env_dir, fallback_file, environ=dir_map)
            self.assertEqual(dir_loaded, [env_dir / ".env.ai", fallback_file])
            self.assertEqual(dir_map["XAI_API_KEY"], "dir-xai")
            self.assertEqual(dir_map["GEMINI_API_KEY"], "fb-gem")

    def test_collected_student_data_and_profile_defaults(self) -> None:
        ctx = ClientContextPayload(studentName="Nethmi", gradeLevel="Grade 4")
        collected = CollectedStudentData(userId=12, clientContext=ctx)
        self.assertEqual(collected.userId, 12)
        self.assertTrue(collected.collectedAt)

        stat = SubjectLearningStat(subject="Mathematics", masteryPercentage=45.0, averageScore=52.5)
        profile = StudentLearningProfile(userId=12, subjectStats={"Mathematics": stat})
        self.assertEqual(profile.gradeLevel, "Grade 4")
        self.assertEqual(profile.subjectStats["Mathematics"].trend, "NOT_STARTED")

    def test_recommendation_tool_output_schema(self) -> None:
        profile = StudentLearningProfile(userId=5)
        analysis = LearningProfileAnalysis(
            badgeOpportunities=[
                BadgeOpportunity(
                    badgeId="first_quest",
                    badgeName="First Quest",
                    icon="twemoji:star",
                    requirement="Pass 1 Activity Map exercise",
                    progressText="0/1",
                )
            ]
        )
        candidate = RecommendationCandidate(
            recommendationId="course-1",
            itemType="COURSE",
            actionType="ENROLL",
            title="Fractions Quest",
            description="Grade 4 Math",
            subject="Mathematics",
            priorityScore=88.5,
            rank=1,
        )
        output = RecommendationToolOutput(
            userId=5,
            generatedAt="2026-11-27T00:00:00Z",
            mascotTip="Start with Fractions Quest!",
            profile=profile,
            analysis=analysis,
            recommendations=[candidate],
            recommendedCourses=[candidate],
            recommendedActivities=[],
            studyTips=[],
            sourceHealth={"courseService": "ok"},
        )
        self.assertEqual(output.recommendations[0].rank, 1)
        bundle = RecommendationBundleResponse(**output.model_dump(), cacheHit=True, storageBackend="mysql")
        self.assertTrue(bundle.cacheHit)
        self.assertEqual(bundle.storageBackend, "mysql")
        fb = RecommendationFeedbackRequest(action="DISMISSED", rating=4, comment="Too easy")
        self.assertEqual(fb.action, "DISMISSED")
        evt = ActivityCompletedEvent(userId=5, activityId=101, subjectName="Mathematics", scorePercentage=80.0)
        self.assertEqual(evt.userId, 5)
        self.assertFalse((ROOT / "ai_recommendation_service").exists())
        self.assertFalse((ROOT / "personalized_recommendation_tool").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
