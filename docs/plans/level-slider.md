# Volume and brightness slider

Goal: when the volume or the brightness changes, Tha's screen shows an iOS-like slider that moves from the old value to the new one. The time and the battery leave the top of the screen.

## Decisions

Chosen by the user:

- **One horizontal slider, at the top centre, over Tha.** The same for volume and brightness: only the icon changes.
- **Look: a thick pill like the iOS Control Center**, lilac fill (changed on the mock-up: thinner, and in the project's colors instead of almost white), icon inside the fill, translucent background so that what is under it stays visible.
- **The slider moves**: from 100% to 50% it is seen going down to 50.
- **A brightness command shows only the slider.** It no longer opens the board status dashboard.
- **The corner time and battery are removed.** The time is in the clock dashboard only, the battery in the board status dashboard. The board status dashboard does not get the time.
- **Direct phrases, without the model**: "volume al 50", and "alza / abbassa" for both volume and brightness, 10 points at a time.

Proposed here:

- **The display watches the two values instead of being told.** Voice, the model's tools and the web page all end in the codec and the backlight, so one check in `Tick()` covers every way to change them, with no change to `xiaozhi.patch`. Consequence: setting the value it already has shows no slider; Tha still says the value.
- **It moves for 0.5 seconds and stays 2 seconds after the last change**, then slides out at the top. Another change meanwhile moves it from where it is.
- **"Abbassa" and "minimo" stop at 10**, for the volume too: at 0 Tha could not be heard answering. Only an explicit "volume a 0" gives 0.
- **An open board status view gets the new brightness in its gauge.** Otherwise the slider would say 50% above a gauge with 80%. Its power estimate updates at the next opening.
- **The timer's time left stays at the top centre.** The slider covers it for the 2 seconds.

## Screen

| Part | Value |
|---|---|
| Pill | 200×32, x 60, y 10, radius 16 |
| Background | `kTrack`, 70% opaque |
| Fill | `kLilac`, as wide as the value (50% is half of the pill), clipped by the pill |
| Icon | centred 20 px from the left: speaker (`LV_SYMBOL_VOLUME_MAX`, `LV_SYMBOL_MUTE` at 0) or sun |
| Icon color | `kInk` on the fill, `kLilac` on the background. At 10% the edge of the fill crosses the icon, which is half and half |

## Flow

```mermaid
flowchart TB
    V["Voice: direct phrase"] --> T["Board tools: set_volume, set_brightness"]
    M["Voice: the model"] --> T
    W["Web page: Board tab"] --> C["Codec and backlight"]
    T --> C
    C --> K["Tick() sees a new value"]
    K --> R["ThaLevel: what to show, from where, until when"]
    R --> S["Slider on the screen"]
```

### On the board

1. `tha_level.h`, new, only rules, without LVGL, like `tha_timer.h`:
   - `Update(now_ms, volume, brightness)`, called at every tick, is true when a value has changed. The first call only takes the values.
   - It gives: visible or not, kind (volume or brightness), old value, new value.
   - If both change in the same tick, it shows the brightness.
   - Visible until 2.7 s after the last change: 0.2 s to come in, 0.5 s of movement and 2 s still.
2. `Tick()` does not call it in the states Unknown and Starting: the codec does not exist yet or has not read the saved volume, and that is not a command.
3. The brightness to watch is the **target**, not `brightness()`, which moves one point every 5 ms. `target_brightness_` is protected in xiaozhi's `Backlight`, so a new `tha_backlight.h` holds `class ThaBacklight : public PwmBacklight` with its constructor and `int target() const`. `ThaBoard::GetBacklight()` creates it and `Tick()` casts to it.
4. The drawing goes in `ThaDashboard`, next to the sun and the shape helpers it reuses:
   - The pill is an `lv_obj` with `clip_corner`. Inside it: the icon in `kLilac`, then the fill, an `lv_obj` without radius, and inside the fill the same icon in `kInk`. LVGL cuts a child at the edge of its parent, so the icon changes color exactly where the fill ends.
   - One `lv_anim` of 500 ms, ease out, on the width of the fill. It starts from the width shown now, or from the old value when the kind changes or the slider was hidden. Not `lv_bar`: in LVGL 9.5 a new value during its animation starts from the previous end, so the fill would jump.
   - One `lv_anim` on `y` for coming in and going out, 200 ms. Delete the running one before starting another.
   - A sun like the one of the gauge: a circle and 8 rays, in the two colors.
   - Created on the screen, and moved to the foreground after the timer's label exists, so it is above everything.
5. `SetGaugeBrightness(int percent)` in `ThaDashboard`: changes `gauges_data_.items[0]` and calls `LayoutGauges()`, so a change of font does not bring the old value back. Called on each change.
6. Remove from `tha_display.{h,cc}`: `clock_label_`, the four `batt_*` objects, `UpdateClock()`, `UpdateBattery()`, `clock_min_`, `battery_read_*`, `kBatteryMs`, the block that hides the corner clock, and includes left unused. **Keep** `ThaDashboard::UpdateClock()`, `chip_label_` and `GetBatteryLevel()`: the clock view, the timer and the status report use them.

### On the server

| Command | English | Italian |
|---|---|---|
| Exact value | "volume at 50", "set the volume to 50 percent" | "volume al 50", "metti il volume a 50 per cento" |
| Limits | "maximum / minimum volume", "volume to the max" | "volume al massimo / minimo" |
| Up, down | "volume up / down", "turn up / down the volume", "turn the volume up / down", "raise / lower the volume", "increase / decrease the brightness" | "alza / abbassa il volume", "aumenta / diminuisci la luminosità" |

- Whole sentence only, like the brightness today. The up and down phrases accept both nouns. "Alza il volume di 20" and anything else go to the model.
- Found in the trial on the board: the article ("il volume al…"), numbers in words ("sessanta", "fifty five") and a misheard "percento" are accepted. For every local command, when the sentence does not match and starts with one word and a stop ("Degis. Luminosità all'80%"), the rest is tried alone.
- `Intent` gets the kind `volume`, and `step: int | None` (+10 or −10) used instead of `level`. Above 100 the model answers, as today.
- Up and down start from `live.snapshot()`: result between 10 and 100. If the volume is already under 10, "abbassa" leaves it as it is.
- `live.set_brightness()` becomes `live.set_level(device_id, name, value)`, for `volume` and `brightness`: two "alza" in a row must not start from the same old report.
- One `_set_level()` in `session.py` for both, using `self.audio_speaker.set_volume` or `self.screen.set_brightness`. The model's calls to both tools go through it, so the report is right after them too. The minimum of 10 for the model stays only on the brightness.
- `_brightness_reply` no longer calls `_show("stato", …)`.
- New sentence `volume_set` in both languages: "Volume at {volume} percent.", "Volume impostato: {volume} per cento."

## Files

```text
docs/assets/dashboard-mockup.html    slider; no time and battery at the top
docs/assets/face-mockup.html         no time and battery at the top
docs/assets/transition-mockup.html   no time at the top
firmware/boards/tha-freenove-2.8/
  tha_level.h                        new: when and what to show
  tha_backlight.h                    new: gives the target brightness
  tha_dashboard.{h,cc}               draws the slider, brightness of the open gauge
  tha_display.{h,cc}                 calls them; corner time and battery removed
  tha_board.cc                       uses ThaBacklight
firmware/tests/test_level.cc         new
.github/workflows/ci.yml             runs test_level
server/app/intents.py                volume, up and down
server/app/session.py                one way to set both, no dashboard
server/app/live.py                   set_level
server/app/texts.py                  volume_set
server/client/test_client.py         volume tool, volume in its report
server/tests/test_status_voice.py    tests below
docs/                                firmware.md, voice-server.md, plans/board-status-dashboard.md
```

No new dependency, setting, table or protocol message.

## Errors

| Case | What the user notices |
|---|---|
| Up or down with no recent report from the board | `status_unknown`: "I can't read the board status right now.", nothing changes |
| Board without the tool, or no answer | The general error sentence, no slider, and the old value stays in the report |
| Board with the old firmware | The value changes and Tha says it, without the slider |

## Tasks

1. Mock-up in `dashboard-mockup.html`: volume from 100 to 50, brightness from 20 to 80, volume at 5 and at 0, over the full face, over the clock with a timer, over the board status. Remove the corner time and battery from the three mock-ups. **Stop: the user approves it.**
2. `tha_level.h`, `test_level.cc` and the CI step.
3. Firmware: slider, `ThaBacklight`, gauge update. `./install.sh --build-only`.
4. Firmware: remove the corner time and battery. `./install.sh --build-only`.
5. Server: `intents.py`, `live.py`, `session.py`, `texts.py`, test client, tests. Docker build and pytest. Two changes to `test_status_voice.py` that are easy to miss: "alza la luminosità" is now local, so it leaves the list of phrases for the model, and `fresh_report()` needs a `volume`.
6. Docs: remove the line on the corner clock and battery in `firmware.md`, describe the slider there, the phrases and the test client's new tool in `voice-server.md`, and correct in `board-status-dashboard.md` every place that says a brightness command opens the view or "alza la luminosità" goes to the model.
7. On the board with the user: the checks below.

Tasks 2, 3 and 4 go one after the other: 3 needs 2, and 3 and 4 edit the same files. Task 5 touches only the server and can run next to them after task 1.

## Tests

- `test_level.cc`: nothing at start; a change shows old and new value; hidden after 2.7 s; a second change restarts the time; volume then brightness changes the kind and starts from the old brightness; both together; same value shows nothing.
- pytest:
  - every phrase of the table, in both languages, with `50%` and `50 per cento`
  - "alza il volume di 20", "volume al 150" and "abbassa la voce del film" go to the model
  - up from 95 gives 100, down from 15 gives 10, down from 5 stays 5, "volume a 0" gives 0
  - two "alza il volume" in a row from 50 give 60 and 70
  - a brightness command calls only the brightness tool. This replaces the check that the status view opens
  - no report: `status_unknown` and no call to the board; no tool: general error
  - the model's `set_volume` updates the report, also with 0
- The firmware builds, the Docker image builds.
- On the board: from 100 to 50 the slider is seen moving, for both; from the voice and from the Board tab; the slider while Tha speaks does not disturb the audio; no slider at the restart; the slider over the face, each dashboard and a running timer; the colors on the real display.

## Risks

- **No warning of a low battery any more.** The red battery in the corner was the only one, and now it is seen only by asking for the board status. The user chose to remove it; a warning can be added later.
- **Drawing load.** The translucent pill redraws the face under it at each frame. If the audio stutters or the movement is not smooth, make the background opaque first, then shorten the movement.

## Out of scope

- Touch control of the slider.
- Steps other than 10, and "muto" as a phrase.
- The time in the board status dashboard.
