# EDUGENAI SCRUM-217: AI-Powered Personalized Recommendation Tool & Service

5-stage AI-Powered Personalized Recommendation Tool & FastAPI AI Recommendation Service aligned with the Personalized Recommendation Tool Architecture on port `8089`.

## Architecture Files

- `config.py`: Service port (`8089`), upstream microservice URLs (`:8081`–`:8088`), Notification Service URL, MySQL/SQLite & Redis settings, and optional LLM settings.
- `models.py`: Typed Pydantic schemas for all 5 pipeline stages, storage bundles, feedback, and activity-completed events.
- `student_data_collection.py`: **Stage 1 — Student Data Collection** (async collectors for User, Course, Activity, Enrollment & Preferences, Progress Tracking, plus client fallback and creator-only activity filtering).
- `student_learning_profile.py`: **Stage 2 — Student Learning Profile**
- `learning_profile_analysis.py`: **Stage 3 — Learning Profile Analysis**
- `recommendation_generation.py`: **Stage 4 — Recommendation Generation**
- `recommendation_ranking.py`: **Stage 5 — Recommendation Ranking**
- `pipeline.py`: End-to-end 5-stage pipeline orchestrator (`RecommendationPipeline`) returning `RecommendationToolOutput`
- `recommendation_db.py`: Recommendation DB persistence (`recommendation_db` via MySQL with SQLite fallback for profiles, recommendations, and feedback)
- `redis_cache.py`: Redis cache layer (`rec:user:<id>:v1`) with TTL and invalidation (plus in-process fallback)
- `notification_client.py`: Non-blocking `RECOMMENDATION_READY` event emitter to Notification Service (`/api/notifications/test`)
- `recommendation_processing.py`: `RecommendationProcessor` coordinating pipeline execution, DB persistence, cache reads/invalidation, and notifications
- `main.py`: FastAPI REST API exposing `/`, `/health`, and `/api/v1/recommendations/...` endpoints

## Feature Branches

1. `feature/setup-and-models`: Foundation (`requirements.txt`, config/env settings, Pydantic schemas, project layout, `Dockerfile`)
2. `feature/student-data-collection`: Stage 1 — Student Data Collection
3. `feature/student-learning-profile`: Stage 2 — Student Learning Profile
4. `feature/learning-profile-analysis`: Stage 3 — Learning Profile Analysis
5. `feature/recommendation-generation`: Stage 4 — Recommendation Generation
6. `feature/recommendation-ranking`: Stage 5 — Recommendation Ranking
7. `feature/recommendation-db-and-redis-cache`: Recommendation DB & Redis Cache
8. `feature/recommendation-processing-api`: AI Recommendation Service (`RecommendationProcessor`, FastAPI endpoints, and Notification Service integration)

## Run Service

```powershell
& "..\EDUGENAI_SCRUM_53_Multi_Agent_Setup\.venv\Scripts\uvicorn.exe" main:app --host 0.0.0.0 --port 8089
```

## Run Tests

```powershell
& "..\EDUGENAI_SCRUM_53_Multi_Agent_Setup\.venv\Scripts\python.exe" -m unittest discover -s tests -v
```
