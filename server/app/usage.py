"""AI usage as the board's table and as a spoken sentence: words in Tha's language."""

from app.texts import TEXTS


def _tokens(s: dict) -> str:
    """Prompt plus completion tokens: 999, 1.0k, 86.4k, 1.0M. Rounds half up in tenths."""
    n = s["prompt_tokens"] + s["completion_tokens"]
    if n < 1000:
        return str(n)
    tenths_k = (n + 50) // 100
    if tenths_k < 10000:
        return f"{tenths_k // 10}.{tenths_k % 10}k"
    tenths_m = (n + 50_000) // 100_000
    return f"{tenths_m // 10}.{tenths_m % 10}M"


def _cost_cell(s: dict, t: dict) -> str:
    c = s["cost_usd"]
    if c is None:
        return t["usage_na"]
    text = f"${c:.4f}" if c < 1 else f"${c:.2f}"
    return text + "+" if s["cost_partial"] else text


def _cost_phrase(s: dict, t: dict, language: str) -> str | None:
    """'for 3 cents' or None when the sentence should say nothing about cost."""
    c = s["cost_usd"]
    if c is None or (s["cost_partial"] and c < 0.01):
        return None
    cents = round(c * 100)
    if c < 0.01:
        phrase = t["usage_cent_less"]
    elif cents >= 100:
        dollars = f"{cents / 100:.2f}"
        if language == "it":
            dollars = dollars.replace(".", ",")
        phrase = t["usage_dollars"].format(d=dollars)
    elif cents == 1:
        phrase = t["usage_cent_one"]
    else:
        phrase = t["usage_cent_many"].format(n=cents)
    if s["cost_partial"]:
        phrase = t["usage_cost_least"].format(cost=phrase)
    return t["usage_cost_for"].format(cost=phrase)


def _clause(head: str, s: dict, t: dict, language: str) -> str:
    cost = _cost_phrase(s, t, language)
    return head + "." if cost is None else f"{head}, {cost}."


def board_data(summary: dict, language: str) -> dict:
    """The usage as the board's table, all texts as strings, and the requests of the last 7 days as bars."""
    t = TEXTS[language]
    today, month = summary["today"], summary["this_month"]
    return {
        "title": t["usage_title"],
        "columns": [t["usage_today_col"], t["usage_month_col"]],
        "rows": [
            [t["usage_label_requests"], str(today["requests"]), str(month["requests"])],
            [t["usage_label_tokens"], _tokens(today), _tokens(month)],
            [t["usage_label_cost"], _cost_cell(today, t), _cost_cell(month, t)],
        ],
        "chart": {"label": t["usage_chart"], "values": [d["requests"] for d in summary["days"][-7:]]},
    }


def sentence(summary: dict, language: str) -> str:
    """What Tha says about the usage, one sentence for today and one for the month."""
    t = TEXTS[language]
    today, month = summary["today"], summary["this_month"]
    if month["requests"] == 0:
        return t["usage_no_month"]
    if today["requests"] == 0:
        first = t["usage_today_none"]
    else:
        head = t["usage_today_one"] if today["requests"] == 1 else t["usage_today"].format(n=today["requests"])
        first = _clause(head, today, t, language)
    second = _clause(t["usage_month"].format(n=month["requests"]), month, t, language)
    return f"{first} {second}"
