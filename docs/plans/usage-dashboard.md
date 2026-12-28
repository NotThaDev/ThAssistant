# Usage dashboard on the board

Goal: ask Tha how much the AI was used and see requests, tokens and cost on its screen, with the same numbers as the Usage tab. Builds on [step 4](step-4-dashboards.md).

## Decisions

Chosen by the user:

- **Two periods: today and the current month.** The Usage tab gets a "This month" row too, so the two can be compared. It keeps its last 30 days.
- **One pull request for each dashboard.** The board status one comes next and reuses the view built here.

Proposed here:

- **Bars for the last 7 days** under the table: requests for each day, today highlighted. Added by the user after the first mock-up.
- **One generic table view on the board**, not a view made for usage: a title, up to two column heads and up to three rows of text. Reason: the board status dashboard is a table too, so the LVGL work is done once.
- **All the text comes from the server**, already formatted and in Tha's language, as the words of the weather do. The board only places it.
- **Same place for Tha as with the weather**: small, top left.
- **Same rule for closing as the other dashboards**: asked for by name, it stays open; opened by a question ("quanto ho speso oggi?"), it closes after 30 seconds.
- **Answered without the model.** Asking for the usage must not add to it.
- **Price not known:** the cost is `n/a` / `n.d.`. If only some requests have a known price, the known part is shown with a plus, `$0.0312+`. Tha does not say a cost that is not known.
- **The numbers do not refresh while the view is open**, like the weather.

## Screen

Display 320×240, small Tha at the top left, battery in its corner.

| AI usage | Today | This month |
|---|---|---|
| Requests | 42 | 1310 |
| Tokens | 86.4k | 2.7M |
| Cost | $0.0312 | $0.9700 |

- Under the table, seven bars scaled to the highest day. A day without requests is a thin line.
- Tokens are input plus output. From 1000 they are shortened to one decimal, `k` or `M`.
- The cost has four decimals below one dollar and two above, as in the Usage tab.
- A mock-up in `docs/assets/dashboard-mockup.html` comes before the firmware code. The user approves it.

## Flow

```mermaid
sequenceDiagram
    participant U as User
    participant B as Board
    participant S as Server
    participant D as PostgreSQL
    U->>B: "Mostrami i costi"
    B->>S: voice
    S->>D: usage by day
    D-->>S: rows
    S->>B: show_dashboard("consumi", table)
    S-->>B: spoken answer with the same numbers
```

### Data for the board

```json
{"title": "Consumi AI", "columns": ["Oggi", "Questo mese"],
 "rows": [["Richieste", "42", "1310"], ["Token", "86.4k", "2.7M"], ["Costo", "$0.0312", "$0.9700"]],
 "chart": {"label": "Richieste 7g", "values": [12, 30, 25, 0, 48, 61, 42]}}
```

`columns` has zero to two texts, `rows` one to three. Each row has a label, then one or two values. `chart` is optional: a label and one to seven whole numbers from 0, the last one is today. The board refuses anything else with an error, and cuts texts that are too long with dots.

### Voice

| Kind | English | Italian |
|---|---|---|
| By name, stays open | "show usage", "show the AI usage", "show the costs", "usage dashboard" | "mostrami i consumi dell'AI", "mostrami i costi", "mostrami i token", "dashboard dei costi" |
| Question, 30 seconds | "how much have I spent", "how many tokens / requests have I used", with or without "today" or "this month" | "quanto ho speso", "quanto mi costa l'AI", "quanti token / quante richieste ho usato", with or without "oggi" or "questo mese" |
| Close | "close the usage" | "chiudi i consumi", "chiudi i costi" |

- All of them match the whole sentence only, as the other dashboards do. "Quanto ho speso al supermercato" goes to the model.
- The answer always gives both periods: "Today 42 requests, for 3 cents. This month 1310, for 97 cents." The cost is said in cents below one dollar, in dollars above, and "less than one cent" below one. A period without requests has no cost: "Today no requests." With a partly known price: "at least 3 cents". One request is singular.
- The model can also open it with `show_dashboard("consumi")`. The server fills in the data, as for `meteo`, and the model never sees `data` as an argument. The result it gets back is the table, so it does not invent the numbers it says.

### On the server

- `db.get_usage` reads from the earlier of 29 days ago and the first day of the month. Today it reads 30 days, so on the 31st the first day of the month would be missing. A small function without the database, `providers.first_day(today)`, chooses the day, so a test can give it any date.
- `providers.summarize_usage` adds `this_month`. `last_30_days` and `days` do not change.
- The bars come from the last 7 entries of `days`, so no other query is needed.
- A new `usage.py` holds the table and the spoken sentence, as `weather.board_data` does for the weather.
- `Session.call_tool` fills the data for `consumi` as it does for `meteo`.

### On the board

- `ThaDashboard` gets `View::kTable`, `SetTable` and its pieces for the transitions. `SpotOf` puts Tha in the corner for it.
- `ShowDashboard` accepts `consumi`. The description of `self.show_dashboard` names it.

## Files

```text
docs/assets/dashboard-mockup.html    the table view, for approval
server/app/db.py                     first day read by get_usage
server/app/providers.py              this_month, first_day
server/app/usage.py                  new: table and sentence
server/app/intents.py                usage by name, usage question, close
server/app/session.py                local answer, data for the model's call
server/app/texts.py                  words and sentences
server/client/test_client.py         accepts consumi
server/tests/                        tests below
server/web/                          "This month" row in the Usage tab
firmware/boards/tha-freenove-2.8/
  tha_dashboard.{h,cc}               table view
  tha_display.{h,cc}                 ShowTable, place of Tha
  tha_board.cc                       parsing, name, description of the tool
docs/                                firmware.md, voice-server.md, roadmap.md
```

No new dependency, table, column or setting.

## Errors

| Case | What the user notices |
|---|---|
| No requests yet | Zeros, and "No requests yet this month." |
| Price not known | `n/a`, and a sentence without the cost |
| Board with the old firmware, or data refused | The spoken answer arrives anyway, without the view |
| Database not reachable | The same general error as for any other question |

## Tasks

1. Mock-up of the table with real lengths, in both languages. **Stop: the user approves it.**
2. `db.py` and `providers.py`: the current month, with tests.
3. `usage.py` and `texts.py`: table and sentence, with tests.
4. `intents.py` and `session.py`: the sentences above and the model's call, with tests. Check with the test client.
5. Firmware: table view, transitions, `consumi`. `./install.sh --build-only`.
6. Usage tab: "This month" row. The page is being rebuilt in [PR 35](https://github.com/NotThaDev/ThAssistant/pull/35): do this on the new page, after that PR is merged. If it is not merged when the rest is ready, the row becomes a small follow-up and does not hold this PR: until then the month is compared with `this_month` in `/api/usage`.
7. Checks on the board with the user, then the docs.

## Tests

- pytest:
  - `first_day` on the 1st, the 30th and the 31st, and in March; `summarize_usage` on the 31st counts the first day in the month and not in `last_30_days`; on the 1st, today and the month are equal
  - a month with no price known, with some and with all; no rows at all
  - sentences with no requests today, none in the month, one request, and a partly known price
  - tokens at 999, 1000, 999 950 and 1 000 000; cost at 0, below one cent, below and above one dollar
  - every sentence of the table opens the view with the right duration and without the model; "quanto ho speso al supermercato" goes to the model; "quanto tempo ci vuole" is not usage
  - the model's `show_dashboard("consumi")` gets the server's data, a value it sends is replaced, and the result has the numbers
  - the answer arrives with a board that does not know `consumi`
- The firmware builds, and the CI rules for timer and motion still pass.
- In the browser: "This month" in the Usage tab, light and dark, desktop and phone.
- On the board, with the user: both languages; accented letters; the three transitions to and from the table; same numbers as the Usage tab; a timer running and ringing over the table; closing by voice and after 30 seconds.

## Risks

- **"Consumi" can also mean electricity.** The AI usage opens only when the sentence names the AI, tokens, requests or money. "Consumi" alone, energy or the board mean the board status dashboard (changed after the first trial on the board).
- **Whisper may write "consumi" or "token" in other ways.** Try the sentences by voice before closing the PR, and add the spellings found.
- **Long values may not fit** in 320 px. The mock-up uses the longest ones expected.

## Out of scope

Other charts, usage by model, the provider's remaining quota, a button for this dashboard in the Board tab, numbers that refresh by themselves.
