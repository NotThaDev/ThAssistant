import logging
from datetime import datetime, timedelta, timezone

import psycopg
from cryptography.fernet import Fernet, InvalidToken
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from app.config import settings
from app.providers import first_day

log = logging.getLogger(__name__)

_pool: AsyncConnectionPool | None = None
ENCRYPTED = {"llm_api_key", "computer_tls_key"}  # stored encrypted with SECRET_KEY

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
ALTER TABLE messages ADD COLUMN IF NOT EXISTS source text;  -- 'ai' or 'local'; NULL for older rows
CREATE INDEX IF NOT EXISTS messages_device_id_id ON messages (device_id, id);
CREATE TABLE IF NOT EXISTS llm_usage (
    id bigserial PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT now(),
    model text NOT NULL,
    prompt_tokens int NOT NULL,
    completion_tokens int NOT NULL,
    remaining_requests int
);
ALTER TABLE llm_usage ADD COLUMN IF NOT EXISTS base_url text;
ALTER TABLE llm_usage ADD COLUMN IF NOT EXISTS limit_requests int;
CREATE TABLE IF NOT EXISTS boards (
    device_id text PRIMARY KEY,
    client_id text NOT NULL,
    token_hash text,
    created_at timestamptz NOT NULL DEFAULT now(),
    last_seen timestamptz
);
ALTER TABLE boards ADD COLUMN IF NOT EXISTS last_state jsonb;  -- last report and last 5 minutes, overwritten
ALTER TABLE boards DROP COLUMN IF EXISTS updating;
ALTER TABLE boards ADD COLUMN IF NOT EXISTS update_target text;  -- "<source> <version>" during an update
CREATE TABLE IF NOT EXISTS computers (
    id text PRIMARY KEY,
    name text NOT NULL,
    token_hash text NOT NULL,
    is_default boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    last_seen timestamptz
);
"""


async def init_db() -> None:
    global _pool
    try:  # one direct connection: the pool hides why a connection fails
        async with await psycopg.AsyncConnection.connect(settings.database_url, connect_timeout=5):
            pass
    except psycopg.OperationalError as e:
        if "password authentication failed" in str(e):
            log.error(
                "The database refuses the password: POSTGRES_PASSWORD was set or changed after the first start. "
                "Put the old password back, or set the new one in the database with "
                "`docker compose exec db psql -U tha -d tha -c '\\password'`."
            )
        raise
    _pool = AsyncConnectionPool(settings.database_url, open=False, min_size=1, max_size=5, timeout=5)
    await _pool.open()
    async with _pool.connection() as conn:
        await conn.execute(SCHEMA)
    settings.password_hash = await get_setting("admin_password_hash") or ""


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


async def get_settings(keys: list[str]) -> dict[str, str | None]:
    async with _pool.connection() as conn:
        rows = await (
            await conn.execute("SELECT key, value FROM settings WHERE key = ANY(%s)", (keys,))
        ).fetchall()
    values: dict[str, str | None] = dict.fromkeys(keys)
    for key, value in rows:
        values[key] = _decrypt(key, value) if key in ENCRYPTED else value
    return values


async def get_setting(key: str) -> str | None:
    return (await get_settings([key]))[key]


async def save_settings(values: dict[str, str | None]) -> None:
    async with _pool.connection() as conn:  # one transaction: all or nothing
        async with conn.cursor() as cur:
            for key, value in values.items():
                if value is None:
                    await cur.execute("DELETE FROM settings WHERE key = %s", (key,))
                    continue
                if key in ENCRYPTED:
                    value = _fernet().encrypt(value.encode()).decode()
                await cur.execute(
                    "INSERT INTO settings (key, value) VALUES (%s, %s) "
                    "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
                    (key, value),
                )


async def set_setting(key: str, value: str) -> None:
    await save_settings({key: value})


async def add_password_hash(value: str) -> bool:
    # False when a password is already there: of two requests at once only one wins.
    async with _pool.connection() as conn:
        cur = await conn.execute(
            "INSERT INTO settings (key, value) VALUES ('admin_password_hash', %s) ON CONFLICT (key) DO NOTHING",
            (value,),
        )
        return cur.rowcount == 1


def _fernet() -> Fernet:
    if not settings.secret_key:
        raise ValueError("SECRET_KEY is not set")
    return Fernet(settings.secret_key.encode())


def _decrypt(key: str, token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except (ValueError, InvalidToken):  # ValueError: SECRET_KEY unset or invalid
        log.warning("%s cannot be decrypted: SECRET_KEY missing or changed", key)
        return ""  # "" means stored but unreadable; None means not stored


async def add_messages(device_id: str, messages: list[dict], source: str | None = None) -> None:
    async with _pool.connection() as conn:  # one transaction for the whole batch
        async with conn.cursor() as cur:
            for m in messages:
                tool_calls = m.get("tool_calls")
                await cur.execute(
                    "INSERT INTO messages (device_id, role, content, tool_calls, tool_call_id, source) "
                    "VALUES (%s, %s, %s, %s, %s, %s)",
                    (
                        device_id,
                        m["role"],
                        m.get("content"),
                        Jsonb(tool_calls) if tool_calls else None,
                        m.get("tool_call_id"),
                        source,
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
    model: str, base_url: str, prompt_tokens: int, completion_tokens: int, remaining_requests: int | None,
    limit_requests: int | None = None,
) -> None:
    async with _pool.connection() as conn:
        await conn.execute(
            "INSERT INTO llm_usage (model, base_url, prompt_tokens, completion_tokens, remaining_requests, limit_requests) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            (model, base_url, prompt_tokens, completion_tokens, remaining_requests, limit_requests),
        )


async def get_devices() -> list[dict]:
    async with _pool.connection() as conn:
        rows = await (
            await conn.execute(
                "SELECT device_id, max(created_at) FROM messages GROUP BY device_id ORDER BY max(created_at) DESC"
            )
        ).fetchall()
    return [{"id": device_id, "last_seen": last_seen} for device_id, last_seen in rows]


async def get_last_answer_at() -> datetime | None:
    async with _pool.connection() as conn:
        row = await (
            await conn.execute(
                "SELECT created_at FROM messages WHERE role = 'assistant' AND content IS NOT NULL AND content <> '' "
                "ORDER BY id DESC LIMIT 1"
            )
        ).fetchone()
    return row[0] if row else None


async def get_turns(device_id: str, before: int | None, limit: int) -> list[dict]:
    # A turn starts at a user message and runs up to the next one, so a page never splits a tool exchange.
    async with _pool.connection() as conn:
        ids = [
            row[0]
            for row in await (
                await conn.execute(
                    "SELECT id FROM messages WHERE device_id = %s AND role = 'user' "
                    "AND (%s::bigint IS NULL OR id < %s) ORDER BY id DESC LIMIT %s",
                    (device_id, before, before, limit),
                )
            ).fetchall()
        ]
        if not ids:
            return []
        rows = await (
            await conn.execute(
                "SELECT id, role, content, tool_calls, tool_call_id, created_at, source FROM messages "
                "WHERE device_id = %s AND id >= %s AND (%s::bigint IS NULL OR id < %s) ORDER BY id",
                (device_id, min(ids), before, before),
            )
        ).fetchall()

    turns: list[dict] = []
    calls: dict[str, dict] = {}  # tool_call_id -> tool, within the current turn
    for message_id, role, content, tool_calls, tool_call_id, created_at, source in rows:
        if role == "user":
            turns.append({
                "id": message_id, "created_at": created_at, "question": content,
                "tools": [], "answer": None, "source": None,
            })
            calls = {}
        elif role == "assistant":
            turn = turns[-1]
            for call in tool_calls or []:
                tool = {"name": call["function"]["name"], "arguments": call["function"]["arguments"], "result": None}
                calls[call["id"]] = tool
                turn["tools"].append(tool)
            if content:
                turn["answer"] = content
                turn["source"] = source  # NULL for rows saved before the column existed
        elif role == "tool" and tool_call_id in calls:
            calls[tool_call_id]["result"] = content
    return turns[::-1]


async def get_usage(model: str, base_url: str) -> dict:
    # Rows of all models and URLs per day in Europe/Rome; summing and prices live in providers.summarize_usage.
    async with _pool.connection() as conn:
        today = (await (await conn.execute("SELECT (now() AT TIME ZONE 'Europe/Rome')::date")).fetchone())[0]
        rows = await (
            await conn.execute(
                "SELECT (created_at AT TIME ZONE 'Europe/Rome')::date AS day, model, base_url, count(*), "
                "sum(prompt_tokens), sum(completion_tokens) FROM llm_usage "
                "WHERE (created_at AT TIME ZONE 'Europe/Rome')::date >= %s "
                "GROUP BY day, model, base_url ORDER BY day",
                (first_day(today),),
            )
        ).fetchall()
        last = await (
            await conn.execute(
                "SELECT remaining_requests, limit_requests, created_at FROM llm_usage WHERE model = %s AND base_url = %s "
                "ORDER BY id DESC LIMIT 1",
                (model, base_url),
            )
        ).fetchone()
    remaining = limit = limits_at = None
    if last and last[2] > datetime.now(timezone.utc) - timedelta(hours=24):
        remaining, limit, limits_at = last[0], last[1], last[2]
    return {
        "today": today,
        "rows": [
            {"day": day, "model": row_model, "base_url": row_url,
             "requests": requests, "prompt_tokens": prompt, "completion_tokens": completion}
            for day, row_model, row_url, requests, prompt, completion in rows
        ],
        "remaining_requests": remaining,
        "limit_requests": limit,
        "limits_at": limits_at,
    }


async def save_board(device_id: str, client_id: str) -> None:
    # A new pairing replaces the old one: its token stops working once the new code is approved.
    async with _pool.connection() as conn:
        await conn.execute(
            "INSERT INTO boards (device_id, client_id) VALUES (%s, %s) "
            "ON CONFLICT (device_id) DO UPDATE SET client_id = EXCLUDED.client_id, token_hash = NULL, "
            "created_at = now(), last_seen = NULL, last_state = NULL, update_target = NULL",
            (device_id, client_id),
        )


async def get_board(device_id: str) -> dict | None:
    async with _pool.connection() as conn:
        row = await (
            await conn.execute("SELECT client_id, token_hash FROM boards WHERE device_id = %s", (device_id,))
        ).fetchone()
    return {"client_id": row[0], "token_hash": row[1]} if row else None


async def claim_board_token(device_id: str, client_id: str, token_hash: str) -> bool:
    # The WHERE clause makes the token go out only once, even for two simultaneous requests.
    async with _pool.connection() as conn:
        cur = await conn.execute(
            "UPDATE boards SET token_hash = %s WHERE device_id = %s AND client_id = %s AND token_hash IS NULL",
            (token_hash, device_id, client_id),
        )
        return cur.rowcount == 1


async def touch_board(device_id: str) -> None:
    async with _pool.connection() as conn:
        await conn.execute("UPDATE boards SET last_seen = now() WHERE device_id = %s", (device_id,))


async def get_state(device_id: str) -> dict | None:
    async with _pool.connection() as conn:
        row = await (
            await conn.execute("SELECT last_state FROM boards WHERE device_id = %s", (device_id,))
        ).fetchone()
    return row[0] if row else None


async def save_state(device_id: str, state: dict) -> None:
    async with _pool.connection() as conn:
        await conn.execute("UPDATE boards SET last_state = %s WHERE device_id = %s", (Jsonb(state), device_id))


async def set_updating(device_id: str, target: str | None) -> None:
    async with _pool.connection() as conn:
        await conn.execute("UPDATE boards SET update_target = %s WHERE device_id = %s", (target, device_id))


async def updating_ids() -> list[tuple[str, str]]:
    async with _pool.connection() as conn:
        rows = await (await conn.execute("SELECT device_id, update_target FROM boards WHERE update_target IS NOT NULL")).fetchall()
    return [(row[0], row[1]) for row in rows]


async def list_boards() -> list[dict]:
    async with _pool.connection() as conn:
        rows = await (
            await conn.execute("SELECT device_id, created_at, last_seen FROM boards ORDER BY created_at DESC")
        ).fetchall()
    return [{"id": device_id, "created_at": created, "last_seen": seen} for device_id, created, seen in rows]


async def delete_board(device_id: str) -> bool:
    async with _pool.connection() as conn:
        cur = await conn.execute("DELETE FROM boards WHERE device_id = %s", (device_id,))
        return cur.rowcount == 1


COMPUTER_LOCK = 743210001  # one transaction at a time for the names and the default, across all the server's connections


async def _lock(conn) -> None:
    await conn.execute("SELECT pg_advisory_xact_lock(%s)", (COMPUTER_LOCK,))


def _free_name(name: str, taken: set[str]) -> str:
    candidate, number = name, 2
    while candidate.lower() in taken:
        suffix = f" {number}"
        candidate = name[: 32 - len(suffix)].rstrip() + suffix
        number += 1
    return candidate


async def save_computer(computer_id: str, name: str, token_hash: str) -> str:
    # A new pairing of a known computer keeps its name and default; only the token changes.
    async with _pool.connection() as conn:
        await _lock(conn)
        row = await (await conn.execute("SELECT name FROM computers WHERE id = %s", (computer_id,))).fetchone()
        if row:
            await conn.execute("UPDATE computers SET token_hash = %s WHERE id = %s", (token_hash, computer_id))
            return row[0]
        taken = {r[0].lower() for r in await (await conn.execute("SELECT name FROM computers")).fetchall()}
        name = _free_name(name, taken)
        await conn.execute(
            "INSERT INTO computers (id, name, token_hash, is_default) VALUES (%s, %s, %s, "
            "NOT EXISTS (SELECT 1 FROM computers WHERE is_default))",
            (computer_id, name, token_hash),
        )
        return name


async def get_computer(computer_id: str) -> dict | None:
    async with _pool.connection() as conn:
        row = await (
            await conn.execute("SELECT id, name, token_hash FROM computers WHERE id = %s", (computer_id,))
        ).fetchone()
    return {"id": row[0], "name": row[1], "token_hash": row[2]} if row else None


async def list_computers() -> list[dict]:
    async with _pool.connection() as conn:
        rows = await (
            await conn.execute(
                "SELECT id, name, is_default, created_at, last_seen FROM computers ORDER BY created_at, id"
            )
        ).fetchall()
    return [
        {"id": cid, "name": name, "is_default": default, "created_at": created, "last_seen": seen}
        for cid, name, default, created, seen in rows
    ]


async def rename_computer(computer_id: str, name: str) -> str:
    async with _pool.connection() as conn:
        await _lock(conn)
        if not await (await conn.execute("SELECT 1 FROM computers WHERE id = %s", (computer_id,))).fetchone():
            return "missing"
        clash = await (
            await conn.execute(
                "SELECT 1 FROM computers WHERE lower(name) = lower(%s) AND id <> %s", (name, computer_id)
            )
        ).fetchone()
        if clash:
            return "taken"
        await conn.execute("UPDATE computers SET name = %s WHERE id = %s", (name, computer_id))
        return "ok"


async def set_default_computer(computer_id: str) -> bool:
    async with _pool.connection() as conn:
        await _lock(conn)
        if not await (await conn.execute("SELECT 1 FROM computers WHERE id = %s", (computer_id,))).fetchone():
            return False
        await conn.execute("UPDATE computers SET is_default = (id = %s)", (computer_id,))
        return True


async def delete_computer(computer_id: str) -> bool:
    async with _pool.connection() as conn:
        await _lock(conn)
        row = await (
            await conn.execute("DELETE FROM computers WHERE id = %s RETURNING is_default", (computer_id,))
        ).fetchone()
        if row is None:
            return False
        if row[0]:  # the oldest one left takes the default
            await conn.execute(
                "UPDATE computers SET is_default = true WHERE id = "
                "(SELECT id FROM computers ORDER BY created_at, id LIMIT 1)"
            )
        return True


async def touch_computer(computer_id: str) -> None:
    async with _pool.connection() as conn:
        await conn.execute("UPDATE computers SET last_seen = now() WHERE id = %s", (computer_id,))
