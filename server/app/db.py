import logging

from cryptography.fernet import Fernet, InvalidToken
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from app.config import settings

log = logging.getLogger(__name__)

_pool: AsyncConnectionPool | None = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key text PRIMARY KEY,
    value text NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id bigserial PRIMARY KEY,
    device_id text NOT NULL,
    role text NOT NULL,
    content text,
    tool_calls jsonb,
    tool_call_id text,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS messages_device_id_id ON messages (device_id, id);
CREATE TABLE IF NOT EXISTS llm_usage (
    id bigserial PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT now(),
    model text NOT NULL,
    prompt_tokens int NOT NULL,
    completion_tokens int NOT NULL,
    remaining_requests int
);
"""


async def init_db() -> None:
    global _pool
    _pool = AsyncConnectionPool(settings.database_url, open=False, min_size=1, max_size=5)
    await _pool.open()
    async with _pool.connection() as conn:
        await conn.execute(SCHEMA)


async def close_db() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


async def ping() -> bool:
    if _pool is None:
        return False
    try:
        async with _pool.connection(timeout=2) as conn:
            await conn.execute("SELECT 1")
        return True
    except Exception as e:
        log.warning("database ping failed: %s", type(e).__name__)
        return False


async def get_setting(key: str) -> str | None:
    async with _pool.connection() as conn:
        row = await (await conn.execute("SELECT value FROM settings WHERE key = %s", (key,))).fetchone()
    if row is None:
        return None
    if key == "llm_api_key":
        return _decrypt(row[0])
    return row[0]


async def set_setting(key: str, value: str) -> None:
    if key == "llm_api_key":
        value = _fernet().encrypt(value.encode()).decode()
    async with _pool.connection() as conn:
        await conn.execute(
            "INSERT INTO settings (key, value) VALUES (%s, %s) "
            "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
            (key, value),
        )


def _fernet() -> Fernet:
    if not settings.secret_key:
        raise ValueError("SECRET_KEY is not set")
    return Fernet(settings.secret_key.encode())


def _decrypt(token: str) -> str | None:
    if not settings.secret_key:
        log.warning("llm_api_key is stored but SECRET_KEY is not set")
        return None
    try:
        return _fernet().decrypt(token.encode()).decode()
    except (ValueError, InvalidToken):
        log.warning("llm_api_key cannot be decrypted: wrong SECRET_KEY?")
        return None


async def add_messages(device_id: str, messages: list[dict]) -> None:
    async with _pool.connection() as conn:  # one transaction for the whole batch
        async with conn.cursor() as cur:
            for m in messages:
                tool_calls = m.get("tool_calls")
                await cur.execute(
                    "INSERT INTO messages (device_id, role, content, tool_calls, tool_call_id) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (
                        device_id,
                        m["role"],
                        m.get("content"),
                        Jsonb(tool_calls) if tool_calls else None,
                        m.get("tool_call_id"),
                    ),
                )


async def get_history(device_id: str, limit: int = 20) -> list[dict]:
    async with _pool.connection() as conn:
        rows = await (
            await conn.execute(
                "SELECT role, content, tool_calls, tool_call_id FROM messages "
                "WHERE device_id = %s ORDER BY id DESC LIMIT %s",
                (device_id, limit),
            )
        ).fetchall()
    history = []
    for role, content, tool_calls, tool_call_id in reversed(rows):
        m = {"role": role, "content": content}
        if tool_calls is not None:
            m["tool_calls"] = tool_calls
        if tool_call_id is not None:
            m["tool_call_id"] = tool_call_id
        history.append(m)
    # The window can start in the middle of a tool exchange; the API rejects that.
    while history and history[0]["role"] != "user":
        history.pop(0)
    return history


async def add_usage(
    model: str, prompt_tokens: int, completion_tokens: int, remaining_requests: int | None
) -> None:
    async with _pool.connection() as conn:
        await conn.execute(
            "INSERT INTO llm_usage (model, prompt_tokens, completion_tokens, remaining_requests) "
            "VALUES (%s, %s, %s, %s)",
            (model, prompt_tokens, completion_tokens, remaining_requests),
        )
