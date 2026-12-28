# Board status dashboard

Goal: ask Tha how the board is doing and see brightness, battery and estimated power on its screen, and change the brightness by voice. Builds on the [usage dashboard](usage-dashboard.md).

## Decisions

Chosen by the user:

- **The brightness can be changed by voice**, for example "luminosità al 50%".
- **The power consumption comes from Freenove's documentation.**
- **Three gauges instead of a table**, chosen on the mock-up: a graphic shows the state at a glance.
- **One pull request for each dashboard.** This one is stacked on the usage dashboard.

Proposed here:

- **The power is an estimate, shown with `~`.** See below: the documents give typical values, not a way to measure.
- **The server fills the gauges.** The board already reports brightness, battery and Wi-Fi to the server, so all numbers, texts and the battery level come from there. The firmware only draws them.
- **The values do not refresh while the view is open**, except after a brightness command. The report is at most about 10 seconds old.
- **Same rule for closing as the other dashboards**: by name it stays open; after a question or a brightness command it closes after 30 seconds.
- **At least 10% brightness**, as in the web page: a black screen looks broken.

### What Freenove documents

Sources: `Tutorial.pdf`, chapter 5, and `ES3C28P_ES2N28P_Specification_V1.0.pdf`, section 3.6, both in [Freenove's repository](https://github.com/Freenove/Freenove_ESP32_S3_Display).

| What | Value |
|---|---|
| Battery voltage, the only formula | voltage at GPIO9 × 2 |
| Backlight | 79 mA |
| Only the display works | 140 mA, 0.7 W at 5 V |
| Display, speaker and battery charging | 560 mA, 2.8 W at 5 V |

The board has no current sensor: GPIO9 reads a voltage, and the firmware already turns it into the battery level. The estimate therefore uses the typical values:

```text
power = 5 V × (61 mA + 79 mA × brightness)      61 = 140 − 79
```

That is about 0.3 W at 10%, 0.5 W at 50% and 0.7 W at 100%. The backlight is driven by PWM with a duty equal to the brightness, so its average current follows it. The estimate leaves out Wi-Fi, the voice and battery charging, which the documents do not separate. **It must be compared with a USB power meter**: the 61 mA is the number to correct, because Tha keeps Wi-Fi and the microphone on.

## Screen

Title beside the small Tha, then three arc gauges, each with its value in the middle, an icon under it and its name at the bottom:

| Gauge | Arc | Colour |
|---|---|---|
| Brightness, `80%` | the brightness | lilac |
| Battery, `76%` | the level | green, orange at 35% or less, red at 15% or less |
| Power, `~0.6 W` | share of the estimate at full brightness | lilac |

The mock-up is in `docs/assets/dashboard-mockup.html`, approved by the user.

### Data for the board

```json
{"title": "Board status", "gauges": [
  {"label": "Brightness", "text": "80%", "percent": 80},
  {"label": "Battery", "text": "76%", "percent": 76, "level": "good"},
  {"label": "Power", "text": "~0.6 W", "percent": 89}]}
```

There are always three gauges in this order, so the icons belong to the firmware. `percent` is 0 to 100. `level` is `good`, `low` or `critical`, only for the battery, and missing when it is not reported: the text is then `n/a` and the arc is empty. The board refuses anything else with an error.

## Flow

```mermaid
sequenceDiagram
    participant U as User
    participant B as Board
    participant S as Server
    B->>S: report: brightness, battery (every few seconds)
    U->>B: "Luminosità al 50%"
    B->>S: voice
    S->>B: set_brightness(50)
    S->>B: show_dashboard("stato", gauges with 50%)
    S-->>B: "Brightness at 50 percent."
```

### Voice

| Kind | English | Italian |
|---|---|---|
| By name, stays open | "show the board status", "board status dashboard", "show the power usage" | "mostrami lo stato della board / scheda", "dashboard dello stato", "mostrami i consumi" |
| Question, 30 seconds | "how much battery is left", "how is the board doing", "how much power is the board using" | "quanta batteria hai", "come sta la board", "quanta energia consuma la scheda", "quanto sta consumando la scheda" |
| Brightness, 30 seconds | "brightness at 50 percent", "set the brightness to 50", "maximum / minimum brightness" | "luminosità al 50 per cento", "metti la luminosità a 50", "luminosità al massimo / minimo" |
| Close | "close the board status" | "chiudi lo stato" |

- Whole sentence only, answered without the model. `50%` and `50 per cento` are both accepted: the current clean-up of the sentence removes the `%` sign.
- Below 10 it is set to 10, and Tha says the value really set. Above 100 the model answers.
- "Alza la luminosità" goes to the model, which already sees the board's brightness tool.

### On the server

- A new `board_status.py` holds the estimate, the gauges and the sentence.
- The brightness uses `self.screen.set_brightness`, a tool that xiaozhi already gives to the board. **The model can call it today with 0, which turns the screen black**: `Session.call_tool` raises it to 10.
- After a brightness change that worked, by voice or by the model, the new value is also written in the board's last report in `live.py`. Otherwise "stato della board" asked right away would show the old one.
- The model can open the view with `show_dashboard("stato")`; the server fills in the data and returns the three names and values to the model.

## Files

```text
docs/assets/dashboard-mockup.html    the status gauges, approved
server/app/board_status.py           new: estimate, gauges, sentence
server/app/intents.py                status, brightness, close
server/app/session.py                local answers, minimum brightness, data for the model's call
server/app/live.py                   new brightness in the last report
server/app/texts.py                  words and sentences
server/client/test_client.py         accepts stato, brightness tool, sends a status report
server/tests/                        tests below
firmware/boards/tha-freenove-2.8/
  tha_dashboard.{h,cc}               gauge view
  tha_display.{h,cc}                 show it, place of Tha
  tha_board.cc                       parsing, name stato, description of the tool
docs/                                firmware.md, voice-server.md, roadmap.md
```

No new dependency, table, column or setting, and no change to the web page.

## Errors

| Case | What the user notices |
|---|---|
| No recent report from the board | "I can't read the board status right now.", no view |
| Battery not reported | `n/a` and an empty arc |
| Board without the brightness tool, or no answer | The general error sentence, and the old value stays |
| Board with the old firmware | The spoken answer arrives anyway, without the view |

## Tasks

1. Mock-up. **Stop: the user approves it.**
2. `board_status.py` and `texts.py`, with tests.
3. `intents.py` and `session.py`: status, brightness, minimum for the model, with tests. The test client sends no status report today, so it must send one for this check.
4. Firmware: the gauge view, its transitions, the name `stato`. `./install.sh --build-only`.
5. On the board with the user: measure with a USB power meter at 10%, 50% and 100%, with no battery charging, and correct the 61 mA.
6. Docs.

## Tests

- pytest:
  - the estimate at 10, 50 and 100%: 0.3, 0.5 and 0.7 W
  - gauges and sentence with and without the battery, battery levels, and with no report
  - every sentence of the table; `50%`, `50 per cento`, 5, 100 and 101; "luminosità della luna" goes to the model
  - a brightness command calls the tool, then opens the view with the new value, not the one in the last report; asking for the status right after gives the new value too
  - the model's `set_brightness` with 0 becomes 10
- The firmware builds.
- On the board, with the user: both languages; the brightness changes, stays after a restart and matches the Board tab; the battery matches the one in the corner; the estimate against the meter.

## Risks

- **The estimate can be far from the truth.** It stays marked with `~`. If the meter shows more than 20% of difference after the correction, take the gauge out and tell the user.
- **Without a battery connected, the level may still show a number**, because the pin reads the charger's voltage. The corner icon has the same limit today. Check it on the board.

## Out of scope

A current sensor, consumption over time or in kWh, hours of battery left, Wi-Fi signal, volume by voice, a button for this dashboard in the Board tab.
