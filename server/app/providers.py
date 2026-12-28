from datetime import date, timedelta


def normalize_url(url: str) -> str:
    return url.strip().rstrip("/")


PRESETS = [
    {
        "id": "groq", "name": "Groq", "base_url": "https://api.groq.com/openai/v1",
        "models": ["openai/gpt-oss-120b", "openai/gpt-oss-20b"], "needs_key": True, "tested": True,
    },
    {
        "id": "claude", "name": "Claude", "base_url": "https://api.anthropic.com/v1/",
        "models": ["claude-haiku-5-5"], "needs_key": True, "tested": False,
    },
    {
        "id": "gemini", "name": "Gemini", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "models": [], "needs_key": True, "tested": False,
    },
    {
        "id": "ollama", "name": "Ollama", "base_url": "http://host.docker.internal:11434/v1",
        "models": [], "needs_key": False, "tested": False,
    },
]


def reports_daily_limit(base_url: str) -> bool:
    # Groq documents its x-ratelimit-*-requests headers as per day; other providers count per minute.
    return normalize_url(base_url) == PRESETS[0]["base_url"]


# USD per 1M tokens (input, output), keyed by (normalized base_url, model).
PRICES: dict[tuple[str, str], tuple[float, float]] = {
    # https://console.groq.com/docs/models
    ("https://api.groq.com/openai/v1", "openai/gpt-oss-120b"): (0.33, 0.71),
    ("https://api.groq.com/openai/v1", "openai/gpt-oss-20b"): (0.17, 0.36),
    # https://platform.claude.com/docs/en/about-claude/pricing
    # shortcut: prompts above 100k tokens cost more, add the second tier if turns ever get that long
    ("https://api.anthropic.com/v1", "claude-haiku-5-5"): (0.10, 0.50),
}


def cost(base_url: str | None, model: str, prompt_tokens: int, completion_tokens: int) -> float | None:
    if base_url is None:  # rows from before base_url was stored
        return None
    price = PRICES.get((normalize_url(base_url), model))
    if price is None:
        return None
    return (prompt_tokens * price[0] + completion_tokens * price[1]) / 1_000_000


def _summary(rows: list[dict]) -> dict:
    requests = sum(r["requests"] for r in rows)
    priced = [(r, cost(r["base_url"], r["model"], r["prompt_tokens"], r["completion_tokens"])) for r in rows]
    priced = [(r, c) for r, c in priced if c is not None]
    priced_requests = sum(r["requests"] for r, _ in priced)
    return {
        "requests": requests,
        "prompt_tokens": sum(r["prompt_tokens"] for r in rows),
        "completion_tokens": sum(r["completion_tokens"] for r in rows),
        # None when there are requests but none has a known price
        "cost_usd": None if requests and not priced_requests else round(sum(c for _, c in priced), 6),
        "cost_partial": 0 < priced_requests < requests,
    }


def first_day(today: date) -> date:
    """The first day the usage is read from: the 30-day window, or the whole month if it is longer."""
    return min(today - timedelta(days=29), today.replace(day=1))


def summarize_usage(rows: list[dict], today: date) -> dict:
    """rows: one per (day, model, base_url) with requests, prompt_tokens, completion_tokens."""
    days = [today - timedelta(days=i) for i in range(29, -1, -1)]
    in_window = [r for r in rows if r["day"] in days]
    return {
        "today": _summary([r for r in rows if r["day"] == today]),
        "this_month": _summary([r for r in rows if today.replace(day=1) <= r["day"] <= today]),
        "last_30_days": _summary(in_window),
        "days": [
            {"date": day.isoformat(), **_summary([r for r in in_window if r["day"] == day])}
            for day in days
        ],
    }
