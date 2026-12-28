import logging
import os
from dataclasses import dataclass, field

from app.providers import PRESETS, normalize_url

log = logging.getLogger(__name__)

DEFAULT_LANGUAGE = "en"
LANGUAGES = ("en", "it")
SPEECH_LANGUAGES = ("auto", "it", "en")  # what the user speaks; "auto" guesses it for each sentence


def _env(name: str, default: str) -> str:
    # Empty values in .env (e.g. WEATHER_LAT=) fall back to the default too.
    return os.environ.get(name) or default


class Settings:
    def __init__(self) -> None:
        self.llm_base_url = _env("LLM_BASE_URL", "https://api.groq.com/openai/v1")
        self.llm_api_key: str | None = os.environ.get("LLM_API_KEY") or None
        self.llm_model = _env("LLM_MODEL", "openai/gpt-oss-120b")
        self.secret_key = os.environ.get("SECRET_KEY", "")
        self.admin_password = os.environ.get("ADMIN_PASSWORD", "")
        self.web_domain = os.environ.get("WEB_DOMAIN", "").lower()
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
    key_source: str = "env"  # db | env | none | unreadable | not_needed


_OLLAMA_URL = normalize_url(next(p["base_url"] for p in PRESETS if p["id"] == "ollama"))


async def get_llm_config() -> LLMConfig:
    # Imported here: db.py imports settings from this module.
    from app import db

    values = await db.get_settings(["llm_base_url", "llm_api_key", "llm_model"])
    base_url = normalize_url(values["llm_base_url"] or settings.llm_base_url)
    stored_key = values["llm_api_key"]
    env_url = normalize_url(settings.llm_base_url)
    # The env key belongs to the env endpoint only: never send it to another provider.
    if stored_key == "":
        api_key, source = None, "unreadable"  # never fall back to .env: the stored key was replaced
    elif stored_key is not None:
        api_key, source = stored_key, "db"
    elif base_url == env_url and settings.llm_api_key:
        api_key, source = settings.llm_api_key, "env"
    elif base_url == _OLLAMA_URL:
        api_key, source = "ollama", "not_needed"  # Ollama ignores the key, but the client requires one
    else:
        api_key, source = None, "none"
    return LLMConfig(
        base_url=base_url,
        api_key=api_key,
        model=values["llm_model"] or settings.llm_model,
        key_source=source,
    )


async def key_for(url: str) -> str | None:
    # Key for a URL typed in the form: only the endpoint it belongs to gets a key.
    url = normalize_url(url)
    effective = await get_llm_config()
    if url == effective.base_url:
        return effective.api_key
    if url == normalize_url(settings.llm_base_url):
        return settings.llm_api_key
    return None


async def get_language() -> str:
    # Imported here: db.py imports settings from this module.
    from app import db

    try:
        language = await db.get_setting("language")
    except Exception:
        log.warning("cannot read the language setting, using %s", DEFAULT_LANGUAGE)
        return DEFAULT_LANGUAGE
    return language if language in LANGUAGES else DEFAULT_LANGUAGE


async def get_speech_language() -> str:
    # Imported here: db.py imports settings from this module.
    from app import db

    try:
        language = await db.get_setting("speech_language")
    except Exception:
        log.warning("cannot read the speech language setting, using auto")
        return "auto"
    return language if language in SPEECH_LANGUAGES else "auto"
