# EDUGENAI SCRUM-217: AI-Powered Personalized Recommendation Tool & Service

5-stage AI-Powered Personalized Recommendation Tool & FastAPI AI Recommendation Service aligned with the Personalized Recommendation Tool Architecture on port `8092`.

## Architecture Files

- `config.py`: Service port (`8092`), upstream microservice URLs (`:8081`–`:8088`), Notification Service URL, mandatory MySQL and Redis settings, and LLM keys/timeouts (auto-loads `.env` file or `.env/` folder in this service first, filling any missing/blank values from `EDUGENAI_SCRUM_53_Multi_Agent_Setup/.env`).
- `llm_client.py`: Multi-provider AI client (Gemini `gemini-2.5-flash` / `gemini-2.0-flash` / `gemini-1.5-flash` primary -> OpenAI `gpt-4.1-mini` fallback -> xAI `grok-4` fallback).
- `models.py`: Typed Pydantic schemas for all 5 pipeline stages, storage bundles, feedback, and activity-completed events.
- `student_data_collection.py`: **Stage 1 — Student Data Collection** (async collectors for User, Course, Activity, Enrollment & Preferences, Progress Tracking, plus client fallback and creator-only activity filtering).
- `student_learning_profile.py`: **Stage 2 — Student Learning Profile Agent**
- `learning_profile_analysis.py`: **Stage 3 — Learning Profile Analysis Agent**
- `recommendation_generation.py`: **Stage 4 — Multi-Agent Recommender** (runs the **Course Advisor AI Agent** and **Activity & Practice Strategist AI Agent** in parallel over grounded catalog items + generates targeted AI Practice and Bubbles mascot tips, with deterministic fallback when LLM is disabled or offline).
- `recommendation_ranking.py`: **Stage 5 — Multi-Factor & AI Fit Ranking Agent** (`weaknessUrgency`, `curriculumContinuity`, `gradeAndDifficultyFit`, `learningStyleMatch`, `badgeOpportunity`, and `aiAgentFit`).
- `pipeline.py`: End-to-end 5-stage pipeline orchestrator (`RecommendationPipeline`) returning `RecommendationToolOutput`
- `recommendation_db.py`: Recommendation DB persistence in MySQL (`recommendation_db`) for profiles, recommendations, and feedback
- `redis_cache.py`: Required Redis cache layer (`rec:user:<id>:v1`) with TTL and invalidation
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

MySQL and Redis must be running before starting the service. The MySQL database and required tables are created automatically. Configure these values in `.env` when your local credentials differ from the defaults:

```env
MYSQL_HOST=localhost
MYSQL_PORT=3306
MYSQL_USER=root
MYSQL_PASSWORD=your_mysql_password
MYSQL_DATABASE=recommendation_db
REDIS_HOST=localhost
REDIS_PORT=6379
REDIS_DB=0
```

```powershell
& "..\EDUGENAI_SCRUM_53_Multi_Agent_Setup\.venv\Scripts\uvicorn.exe" main:app --host 0.0.0.0 --port 8092
```

The service stops with a clear error if MySQL or Redis cannot be reached; both services are required at runtime.

## Run Tests

```powershell
& "..\EDUGENAI_SCRUM_53_Multi_Agent_Setup\.venv\Scripts\python.exe" -m unittest discover -s tests -v
```
