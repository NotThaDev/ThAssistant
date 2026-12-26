import logging
import os
from dataclasses import dataclass, field


log = logging.getLogger(__name__)

DEFAULT_LANGUAGE = "en"
LANGUAGES = ("en", "it")


def _env(name: str, default: str) -> str:
    # Empty values in .env (e.g. WEATHER_LAT=) fall back to the default too.
    return os.environ.get(name) or default


class Settings:
    def __init__(self) -> None:
        self.llm_base_url = _env("LLM_BASE_URL", "https://api.groq.com/openai/v1")
        self.llm_api_key: str | None = os.environ.get("LLM_API_KEY") or None
        self.llm_model = _env("LLM_MODEL", "openai/gpt-oss-120b")
        self.secret_key = os.environ.get("SECRET_KEY", "")
        self.database_url = _env("DATABASE_URL", "postgresql://tha:tha@localhost:5432/tha")
        self.weather_city = _env("WEATHER_CITY", "Roma")
        self.weather_lat = float(_env("WEATHER_LAT", "41.9"))
        self.weather_lon = float(_env("WEATHER_LON", "12.5"))
        self.models_dir = _env("MODELS_DIR", "/models")


settings = Settings()


@dataclass(frozen=True)
class LLMConfig:
    base_url: str
    api_key: str | None = field(repr=False)
    model: str


async def get_llm_config() -> LLMConfig:
    # Imported here: db.py imports settings from this module.
    from app import db

    db_base_url = await db.get_setting("llm_base_url")
    api_key = await db.get_setting("llm_api_key")
    if api_key is None and (db_base_url is None or db_base_url == settings.llm_base_url):
        # The env key belongs to the env endpoint only: never send it to another provider.
        api_key = settings.llm_api_key
    return LLMConfig(
        base_url=db_base_url or settings.llm_base_url,
        api_key=api_key,
        model=await db.get_setting("llm_model") or settings.llm_model,
    )


async def get_language() -> str:
    # Imported here: db.py imports settings from this module.
    from app import db

    try:
        language = await db.get_setting("language")
    except Exception:
        log.warning("cannot read the language setting, using %s", DEFAULT_LANGUAGE)
        return DEFAULT_LANGUAGE
    return language if language in LANGUAGES else DEFAULT_LANGUAGE
