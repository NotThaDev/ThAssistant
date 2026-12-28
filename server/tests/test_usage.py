from app import usage


def stat(requests=0, prompt=0, completion=0, cost=None, partial=False):
    return {
        "requests": requests,
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "cost_usd": cost,
        "cost_partial": partial,
    }


def table(today, month=None, language="en"):
    month = month or stat()
    return usage.board_data({"today": today, "this_month": month, "days": [stat(requests=i) for i in range(30)]}, language)


def tokens_cell(n):
    return table(stat(prompt=n))["rows"][1][1]


def test_tokens_below_thousand_are_plain():
    assert tokens_cell(999) == "999"


def test_tokens_thousand_is_k():
    assert tokens_cell(1000) == "1.0k"


def test_tokens_rounds_to_million_instead_of_1000k():
    assert tokens_cell(999950) == "1.0M"


def test_tokens_million():
    assert tokens_cell(1000000) == "1.0M"


def test_tokens_sum_prompt_and_completion():
    assert table(stat(prompt=86000, completion=400))["rows"][1][1] == "86.4k"


def test_table_structure_en():
    data = table(stat(requests=42, prompt=600, completion=100, cost=0.0312),
                 stat(requests=1310, prompt=90000, completion=10000, cost=0.97))
    assert data == {
        "title": "AI usage",
        "columns": ["Today", "This month"],
        "rows": [
            ["Requests", "42", "1310"],
            ["Tokens", "700", "100.0k"],
            ["Cost", "$0.0312", "$0.9700"],
        ],
        "chart": {"label": "Requests 7d", "values": [23, 24, 25, 26, 27, 28, 29]},
    }


def test_table_structure_it():
    data = table(stat(requests=42), stat(requests=1310), "it")
    assert data["title"] == "Consumi AI"
    assert data["columns"] == ["Oggi", "Questo mese"]
    assert [row[0] for row in data["rows"]] == ["Richieste", "Token", "Costo"]
    assert data["rows"][0] == ["Richieste", "42", "1310"]


def test_table_cost_zero():
    assert table(stat(cost=0))["rows"][2][1] == "$0.0000"


def test_table_cost_small():
    assert table(stat(cost=0.004))["rows"][2][1] == "$0.0040"


def test_table_cost_dollars_two_decimals():
    assert table(stat(cost=2.5))["rows"][2][1] == "$2.50"


def test_table_cost_none():
    data = table(stat(cost=None), stat(cost=None))
    assert data["rows"][2] == ["Cost", "n/a", "n/a"]
    assert table(stat(cost=None), stat(cost=None), "it")["rows"][2] == ["Costo", "n.d.", "n.d."]


def test_table_cost_partial_adds_plus():
    assert table(stat(cost=0.0312, partial=True))["rows"][2][1] == "$0.0312+"


def test_sentence_en_example():
    summary = {
        "today": stat(requests=42, cost=0.03),
        "this_month": stat(requests=1310, cost=0.97),
    }
    assert usage.sentence(summary, "en") == (
        "Today 42 requests, for 3 cents. This month 1310, for 97 cents."
    )


def test_sentence_it_example():
    summary = {
        "today": stat(requests=42, cost=0.03),
        "this_month": stat(requests=1310, cost=0.97),
    }
    assert usage.sentence(summary, "it") == (
        "Oggi 42 richieste, per 3 centesimi. Questo mese 1310, per 97 centesimi."
    )


def test_sentence_cost_zero_and_below_cent():
    summary = {"today": stat(requests=2, cost=0), "this_month": stat(requests=5, cost=0.004)}
    assert usage.sentence(summary, "en") == (
        "Today 2 requests, for less than one cent. This month 5, for less than one cent."
    )
    assert usage.sentence(summary, "it").endswith("per meno di un centesimo.")


def test_sentence_one_cent():
    summary = {"today": stat(requests=2, cost=0.01), "this_month": stat(requests=2, cost=0.01)}
    assert usage.sentence(summary, "en") == "Today 2 requests, for 1 cent. This month 2, for 1 cent."


def test_sentence_two_dollars_fifty():
    summary = {"today": stat(requests=3, cost=2.5), "this_month": stat(requests=9, cost=2.5)}
    assert usage.sentence(summary, "en") == "Today 3 requests, for 2.50 dollars. This month 9, for 2.50 dollars."
    assert usage.sentence(summary, "it") == "Oggi 3 richieste, per 2,50 dollari. Questo mese 9, per 2,50 dollari."


def test_sentence_cost_none_has_no_cost_part():
    summary = {"today": stat(requests=42, cost=None), "this_month": stat(requests=1310, cost=None)}
    assert usage.sentence(summary, "en") == "Today 42 requests. This month 1310."


def test_sentence_partial_cost():
    summary = {"today": stat(requests=42, cost=0.03, partial=True), "this_month": stat(requests=1310, cost=0.97, partial=True)}
    assert usage.sentence(summary, "en") == (
        "Today 42 requests, for at least 3 cents. This month 1310, for at least 97 cents."
    )
    assert usage.sentence(summary, "it") == (
        "Oggi 42 richieste, per almeno 3 centesimi. Questo mese 1310, per almeno 97 centesimi."
    )


def test_sentence_partial_below_cent_omits_cost():
    summary = {"today": stat(requests=4, cost=0.004, partial=True), "this_month": stat(requests=4, cost=0.004, partial=True)}
    assert usage.sentence(summary, "en") == "Today 4 requests. This month 4."


def test_sentence_no_requests_today():
    summary = {"today": stat(cost=0), "this_month": stat(requests=7, cost=0.05)}
    assert usage.sentence(summary, "en") == "Today no requests. This month 7, for 5 cents."
    assert usage.sentence(summary, "it") == "Oggi nessuna richiesta. Questo mese 7, per 5 centesimi."


def test_sentence_none_this_month():
    summary = {"today": stat(), "this_month": stat()}
    assert usage.sentence(summary, "en") == "No requests yet this month."
    assert usage.sentence(summary, "it") == "Questo mese ancora nessuna richiesta."


def test_sentence_one_request_today():
    summary = {"today": stat(requests=1, cost=0.02), "this_month": stat(requests=1, cost=0.02)}
    assert usage.sentence(summary, "en") == "Today 1 request, for 2 cents. This month 1, for 2 cents."
    assert usage.sentence(summary, "it") == "Oggi 1 richiesta, per 2 centesimi. Questo mese 1, per 2 centesimi."


def test_table_chart_is_the_requests_of_the_last_7_days():
    assert table(stat())["chart"] == {"label": "Requests 7d", "values": [23, 24, 25, 26, 27, 28, 29]}
