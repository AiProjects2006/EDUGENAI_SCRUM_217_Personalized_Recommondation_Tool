"""Configuration settings for the Personalized Recommendation Tool."""

from dataclasses import dataclass
import os
from pathlib import Path
from typing import List, MutableMapping, Optional
from dotenv import dotenv_values

_ROOT_DIR = Path(__file__).resolve().parent
_ENV_FILE = _ROOT_DIR / ".env"
_AI_SERVICE_ENV_FILE = _ROOT_DIR.parent / "EDUGENAI_SCRUM_53_Multi_Agent_Setup" / ".env"


def _iter_env_files(path: Path) -> List[Path]:
    """Resolve an env path as a single file or a directory of env files."""
    if not path.exists():
        return []
    if path.is_file():
        return [path]
    if path.is_dir():
        files = sorted(p for p in path.iterdir() if p.is_file())
        env_named = [p for p in files if p.name.startswith(".env") or p.suffix == ".env"]
        return env_named or files
    return []


def load_env_configuration(
    primary_env: Path = _ENV_FILE,
    fallback_env: Path = _AI_SERVICE_ENV_FILE,
    environ: Optional[MutableMapping[str, str]] = None,
) -> List[Path]:
    """Load env vars with priority: process env > local .env (file or folder) > Multi-Agent .env."""
    target_env = os.environ if environ is None else environ
    loaded_files: List[Path] = []
    for source in (primary_env, fallback_env):
        for env_path in _iter_env_files(source):
            parsed = dotenv_values(env_path)
            for key, value in parsed.items():
                if not key or value is None:
                    continue
                cleaned = str(value).strip()
                if not cleaned:
                    continue
                if not str(target_env.get(key, "")).strip():
                    target_env[key] = cleaned
            loaded_files.append(env_path)
    return loaded_files


load_env_configuration()


def _as_bool(raw: str) -> bool:
    return str(raw).strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    """Runtime settings loaded from environment variables."""

    port: int = int(os.getenv("PORT", "8092"))
    tool_port: int = int(os.getenv("TOOL_PORT", "8001"))
    user_service_url: str = os.getenv("USER_SERVICE_URL", "http://localhost:8081").rstrip("/")
    course_service_url: str = os.getenv("COURSE_SERVICE_URL", "http://localhost:8082").rstrip("/")
    activity_service_url: str = os.getenv("ACTIVITY_SERVICE_URL", "http://localhost:8083").rstrip("/")
    enrollment_service_url: str = os.getenv("ENROLLMENT_SERVICE_URL", "http://localhost:8084").rstrip("/")
    settings_service_url: str = os.getenv(
        "SETTINGS_SERVICE_URL",
        os.getenv("ENROLLMENT_SERVICE_URL", "http://localhost:8084"),
    ).rstrip("/")
    progress_service_url: str = os.getenv("PROGRESS_SERVICE_URL", "http://localhost:8088").rstrip("/")
    notification_service_url: str = os.getenv("NOTIFICATION_SERVICE_URL", "").rstrip("/")

    http_timeout_seconds: float = float(os.getenv("SERVICE_HTTP_TIMEOUT_SECONDS", "2.5"))

    enable_llm: bool = _as_bool(os.getenv("RECOMMENDATION_ENABLE_LLM", "true"))
    llm_timeout_seconds: float = float(os.getenv("RECOMMENDATION_LLM_TIMEOUT_SECONDS", "4.0"))
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "").strip()
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "").strip()
    xai_api_key: str = os.getenv("XAI_API_KEY", "").strip()

    mysql_host: str = os.getenv("MYSQL_HOST", "localhost")
    mysql_port: int = int(os.getenv("MYSQL_PORT", "3306"))
    mysql_user: str = os.getenv("MYSQL_USER", "root")
    mysql_password: str = os.getenv("MYSQL_PASSWORD", "root123")
    mysql_database: str = os.getenv("MYSQL_DATABASE", "recommendation_db")

    redis_host: str = os.getenv("REDIS_HOST", "localhost")
    redis_port: int = int(os.getenv("REDIS_PORT", "6379"))
    redis_db: int = int(os.getenv("REDIS_DB", "0"))
    cache_ttl_seconds: int = int(os.getenv("RECOMMENDATION_CACHE_TTL_SECONDS", "900"))


settings = Settings()
