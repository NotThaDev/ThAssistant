# Charts and limits in the Usage page

Goal: open the Usage page and see at a glance how much Tha uses the language model, and how close it is to the provider's limit. Today the page has only tables and one line, "Requests left today".

## What the page shows

```
Usage
+--------------+ +--------------+ +------------------+
| Today        | | Today        | | This month       |
| 52 requests  | | 54k tokens   | | $0.0805          |
+--------------+ +--------------+ +------------------+
+----------------------------------------------------+
| Request limit                     29 of 100 left   |
| [##############################------------]       |
| Reported by the provider on 28 Dec 2026, 15:12     |
+----------------------------------------------------+
+-------------------------+ +------------------------+
| Requests by day         | | Tokens by day          |
| 30 columns, limit as a  | | input + output stacked |
| dashed line             | | with a legend          |
+-------------------------+ +------------------------+
+----------------------------------------------------+
| Estimated cost by day                              |
+----------------------------------------------------+
> Show the numbers   (the two tables of today, closed)
```

On a phone everything is in one column.

## Decisions

Chosen by the user: the charts use shadcn's `chart` component, not columns made by hand.

Proposed here:

- **`chart` brings Recharts**, pinned to 3.8.0, the version shadcn asks for. The page's Content Security Policy blocks `<style>` tags, and `chart` adds one only when its config has colors. So the config has only labels, and the colors are `var(--chart-1)` and `var(--chart-2)` from `index.css`.
- **The limit comes from the provider's answers**, header `x-ratelimit-limit-requests`, saved next to `remaining_requests`. Nothing is hard-coded, because it depends on the user's plan.
- **Only Groq's limit is shown.** Groq documents the header as per day. Claude counts per minute, and a custom address may do the same, so today's "Requests left today" would be wrong for them. `/usage` returns the limit, the remaining requests and their time only for Groq's address, and only all together: otherwise the three are `null` and the card is not there.
- **The number has its time.** It is the one in the last answer, and Groq gives requests back during the day, so the card says when it was reported. As today, it is dropped after 24 hours.
- **The axis follows the columns, not the limit.** With 52 requests and a limit of 1,000 the columns would be flat. The dashed line is drawn, with its name and number, when the limit is at most twice the highest day; otherwise a caption says "Limit 1,000 a day, above this scale".
- **The dashed line is the current limit.** It is a reference for the past days, not the limit they had. Groq's window may not match the calendar day, so a column can pass the line.
- **Meter color by what is used**: amethyst below 75%, `warning` from 75%, `destructive` from 90%, with an icon and text ("Almost used up") and never color alone.
- **Tokens: input in amethyst, output in a new teal token** `--chart-2` (`#0B7FA3` light, `#0E9AB5` dark), with `--chart-1` `#7C3AED` light and `#9F67FF` dark. No chart has animations. Checked for contrast and color blindness on the card background of both themes. The stacked parts have a 2 px gap, and the teal is added to the `styles` skill.
- **Accessibility.** Recharts gives one tab stop for each chart, arrows to move between the days and the tooltip on hover, focus and tap. Added here: a name for each chart, a visible focus ring, which shadcn removes, and a tooltip read by screen readers. The limit bar has `role="meter"` with its values. The tables stay, inside a native `<details>`.
- **Cost by day covers 30 days**, like the other two charts, so the days line up. The roadmap asked for the current month: its total is in the tile.

## Changes

| File | Change |
|---|---|
| `server/app/llm.py` | `_remaining(headers)` becomes `_int_header(headers, name)`; `Usage` gets `limit_requests: int \| None = None` |
| `server/app/db.py` | `ALTER TABLE llm_usage ADD COLUMN IF NOT EXISTS limit_requests int`; `add_usage(..., limit_requests=None)`; `get_usage` also returns `limit_requests` and `limits_at` from the last row, with the same 24-hour rule |
| `server/app/session.py` | passes `spent.limit_requests` |
| `server/app/providers.py` | `reports_daily_limit(base_url)`: true for Groq's address |
| `server/app/api.py` | `/usage` returns `limit_requests` and `limits_at`, and `null` for the three values as decided above |
| `server/web/src/lib/usage.ts` | new fields and `this_month`, already sent by the API |
| `server/web/src/lib/format.ts` | `formatDay(date)`: "28 Dec", with `timeZone: 'UTC'`, because the days are already in Europe/Rome and must not move |
| `server/web/src/lib/chart.ts` | `limitLevel(remaining, limit)`: used share and level; `limitFits(limit, highest)`: whether to draw the line |
| `server/web/src/components/ui/chart.tsx`, `package.json` | shadcn's `chart` and Recharts |
| `server/web/src/components/day-chart.tsx` | `DayChart`: columns for each day, one or two series, optional dashed line |
| `server/web/src/pages/usage.tsx` | the layout above |
| `server/web/src/components/skeletons.tsx` | `UsageSkeleton` with the new shape |
| `server/web/src/index.css` | `--chart-1`, `--chart-2` in both themes, and `--color-chart-1`, `--color-chart-2` in `@theme inline` |
| `.claude/skills/styles/SKILL.md` | the two chart colors |
| `server/tests/`, `server/web/src/lib/chart.test.ts` | tests listed below |
| `docs/roadmap.md`, `README.md` | the roadmap item is closed, cached tokens stay as a separate item |

## Edge cases

- No requests in 30 days: tiles at 0, no charts, today's sentence "No requests in the last 30 days."
- Rows from before the change have no limit: the card appears after the next answer from the provider.
- `limit_requests` of 0, or remaining higher than the limit: the bar stays between 0 and 100%, with no division by zero.
- No known price in 30 days (Ollama, Gemini, custom models): no cost chart, "unknown" in the tile.
- One day with an unknown price: no cost column, "unknown" in the tooltip. A partly known one uses the existing `costText`.
- The board's usage dashboard uses the same summary and does not change.

## Tasks

1. **Server.** Done when: tests cover the header present, missing and not a number; limit and time from the last row; older than 24 hours gives `None`; and `/api/usage` has the values for Groq and `null` for another address or when one is missing.
2. **`chart.ts` and `DayChart`.** Done when: `npm test` covers `formatDay`, `limitFits` (100 with 52 yes, 100 with 49 no, 0 days no) and `limitLevel` with a limit of 100 (26 left is normal, 25 warning, 10 and 0 danger, 120 left is 0% used) and with a limit of 0, and `npm run build` passes.
3. **Page, skeleton, colors.** Done when: `npm run build` passes and the page matches the layout.
4. **Docs.** Done when: roadmap and README match the page.
5. **Check.** Server tests and Docker build, then the page in the browser from the Docker image: light and dark, 375 px and desktop, keyboard, no policy errors in the console, and the states with limit, without limit, almost used up and empty. The states come from rows inserted in a throwaway database, in a separate Compose project with its own ports: never in the real one.

## Out of scope

- Cached input tokens, which are in the roadmap item: they need another saved column and would show only from now on.
- The token limits. Groq reports only tokens per minute, which is old by the time the page opens; the daily token limit is in no header.
- A choice of period or model.
