# Roadmap

What we want to build, and what each step must deliver. Read this first when you start a session on a step.

## The goal

A small friendly robot face on the desk, called Tha. You say "Ehi Tha", ask something, and it answers by voice. It shows how it feels with its face, and shows weather, clock and timers on its screen. The software that listens and speaks runs at home; only the text of the conversation goes to the language model you choose.

A normal day, when everything is done:

1. Tha waits on the desk with its eyes open.
2. You say "Ehi Tha, che tempo fa?". The eyes show that it is listening, then thinking.
3. Tha moves to the top-left corner, the weather fills the rest of the screen, and the voice tells you the forecast.
4. You say "Ehi Tha, metti un timer di dieci minuti". The countdown appears, and Tha calls you when it ends.
5. If the API key is missing or the server is off, the face shows it, so you know what to fix.
6. From a web page you change language, model or key, and read past conversations.

## The parts

```mermaid
flowchart TB
    B["Board: microphone, speaker, face, dashboards"] <-->|"voice and tools"| S["Server: speech, tools, memory"]
    P["Web page: settings, history, usage"] <--> S
    S <--> L["Language model"]
    S <--> D[("PostgreSQL")]
```

## Steps

| Step | Result | Needs | Status |
|---|---|---|---|
| 1. Voice server | Ask with a recording from a PC, get a spoken answer | nothing | Done |
| 2. Web page | Configure Tha from the browser | 1 | In progress |
| 3. Firmware | Talk to the real board and see the face | 1, the board | In progress |
| 4. Tools and dashboards | Weather, clock and timer on the screen | 3 | To plan |
| 5. Wake word | "Ehi Tha" instead of the built-in one | 3 | To plan |

Steps 2 and 3 can go on at the same time. Steps 4 and 5 both change the firmware: do one at a time.

### 1. Voice server

Done. How it works: [voice-server.md](voice-server.md). Plan: [step-1-voice-server.md](plans/step-1-voice-server.md).

### 2. Web page

- **Result:** after login, choose language, provider, model, API key and weather city; read conversations and usage; see a warning when the key is missing.
- **Plan:** `docs/plans/step-2-web-page.md`.
- **Done when:** every setting changes how Tha really behaves, checked in the browser and with the test client.

### 3. Firmware

- **Result:** press the button or say the built-in wake word, ask, and hear the answer from the board, while the face follows the conversation.
- **To build:**
  - our version of [xiaozhi-esp32](https://github.com/78/xiaozhi-esp32), connected to our server instead of the default one
  - the face, with the six states and the halo described in the `styles` skill
  - `show_face`, so the model can change expression
  - on the server: the endpoint that gives the board its connection settings, and a token for the board
- **Already known:**
  - xiaozhi supports our board (`freenove-esp32s3-display-2.8-lcd`) and needs ESP-IDF 6.0.1 or later
  - the board gets the server address from the "OTA" endpoint, set with `CONFIG_OTA_URL`; the answer must contain `websocket` and no `mqtt`
  - the server already speaks this protocol: the test client sends the same messages as the board
  - a missing key arrives as an alert with `emotion` set to `error`; "disconnected" must be a different face
  - the board resets the face each time it starts listening, so the server sends the alert again
  - xiaozhi recommends a new board type instead of changing an existing one, so an update cannot replace our firmware with the original
- **To decide first:** where the firmware code lives (this repository or a fork), which built-in wake word to use until step 5, and how the board is allowed on the home network, since the server port is now closed to it.
- **Done when:** a full conversation works on the board, all six states were seen on the display, and unplugging the server shows "disconnected".

### 4. Tools and dashboards

- **Result:** Tha moves to the top-left corner and the rest of the screen shows weather and clock, or a timer.
- **To build:** `show_dashboard`, `set_timer` and `cancel_timer` on the board, with the same names and arguments as in `server/client/test_client.py`; the small layout of the face; the screens.
- **Already known:**
  - the server asks the board for its tools when it connects, so new tools need no server change
  - `show_dashboard("meteo")` carries only a name, while the weather data is on the server: a way to send it to the board is needed
  - the countdown should run on the board, so it still rings if the server is off
- **To decide first:** how the weather data reaches the board, how a timer rings, whether more than one timer can run, and when the dashboard closes.
- **Done when:** weather, clock, setting, cancelling and a timer that rings all work on the board by voice.

### 5. Wake word

- **Result:** "Ehi Tha" wakes the board. It is fixed, not configurable.
- **Already known:**
  - xiaozhi uses Espressif's wake word engines; microWakeWord, our first idea, is not included and must be added
  - microWakeWord is trained on generated voices, so Italian ones are needed
  - xiaozhi also has a custom wake word option based on MultiNet, which needs no training; its documentation mentions only Chinese pinyin, so check whether it can work for "Ehi Tha"
- **To decide first:** which of the two ways to use, after a short trial of both.
- **Done when:** measured on the real board, it wakes up reliably at normal distance and does not wake up by itself during a day of normal use. Agree on the numbers in the plan.

## After the steps

- **Custom error messages.** The phrases Tha says and shows when something fails, such as "I can't reach the AI service", are fixed in the code. Let the user change their wording.
- **A better voice.** The current one is temporary. No local voice tried so far was good enough, and an online one could be used.
- **Usage dashboard on the board.** A view on Tha's screen, next to the weather and the clock, with what the language model used: requests, tokens and cost. Builds on step 4; the charts in the web page are a separate item below.
  - **To decide first:** which period it shows (today, the current month or both), how it is opened by voice, and what it shows when the price of the model is not known.
  - **Already known:** requests and tokens are stored for each request, and the server calculates the cost for the models whose price it knows. The server can send the data when it opens the view, as planned for the weather.
  - **Done when:** asked by voice, the view opens on the board with the same numbers as the Usage tab.
- **Board status dashboard.** A view on Tha's screen with brightness, battery and power consumption of the board. Builds on step 4.
  - **To decide first:** how to get the power consumption (an external sensor or an estimate), whether brightness can also be changed by voice, and how the view is opened.
  - **Already known:** the board's battery reading comes from the voltage, which gives the level but not the consumption.
  - **Done when:** the view shows the real brightness and battery level, and the consumption was compared with a USB power meter.
- **Animations and improvements to Tha.** Three parts, which can be done one at a time:
  - **Face:** new expressions, smoother transitions, more movement of the eyes and the halo.
  - **Dashboards:** transitions when Tha moves to the corner and when a view opens, changes or closes.
  - **Conversation:** more natural and faster answers, more personality, better understanding of what the user says.
  - **To decide first:** which animations, on a mock-up approved before writing firmware, and which conversation problems to fix, starting from real examples.
  - **Done when:** the animations are smooth on the real board without disturbing the audio, and the chosen examples get a better answer, with the answer time measured before and after.
- **HTTPS for the web page.** Today the password and the session travel unencrypted, which is acceptable only because the page is open just on the computer that runs the server. Do this before opening the page to the home network, even if that happens in step 3.
  - **To decide first:** how to get a certificate that browsers accept on a home network, and whether the board uses the encrypted connection too.
  - **Already known:** the session cookie needs the `Secure` flag, and the server accepts only the host names listed in `server/app/main.py`.
  - **Done when:** the page opens over HTTPS from another device without a browser warning, and plain HTTP no longer accepts the password.
- **User registration.** Today there is one user, with the password in `ADMIN_PASSWORD`. Do it after HTTPS.
  - **To decide first:** who can register (anyone on the network, or only with an invitation), whether settings, history and API key are shared or separate for each user, which user a board belongs to, and how to recover a password.
  - **Already known:** it needs a users table with hashed passwords, and the sign-in limit, now shared by everyone, must count each user separately.
  - **Done when:** two users can sign in, and each sees only what was decided.
- **Move the web page to a structured UI library**, such as React or Vue. Today it is TypeScript without a framework, and every update of the page is written by hand.
  - **To decide first:** which library. FastAPI stays the backend, so the page only needs to build to static files.
  - **Already known:** the API and its types in `server/web/app.ts` can stay, and the Docker build already has a Node stage. Doing this before the charts avoids writing them twice.
  - **Done when:** the page does everything it does today, checked in the browser.
- **Charts in the Usage tab**, like the ones in the Groq console, next to today's tables:
  - requests over time, with the provider's limit as a dashed line
  - tokens over time, split into cached input, uncached input and output
  - cost per day of the current month, with the total

  Requests, tokens and time are already stored for each request. Cached tokens and the provider's limits are not, so they must be saved first and will only cover requests made from then on.
- **Two AI levels.** Today every request that the fixed commands do not cover goes to one model. The goal is to spend fewer tokens: a small local model handles simple requests, and the configured provider gets only what the local one should not answer.

  ```mermaid
  flowchart TB
      U["What the user said"] --> R{"Fixed command?"}
      R -->|"yes: time, weather, sleep, face"| A["Answer"]
      R -->|no| F{"Level 1: fast model, optional"}
      F -->|"tool or small talk"| A
      F -->|"hard, unsure or unreachable"| S["Level 2: smart model"]
      S --> A
  ```

  - **Result:** the web page has two AI levels, each with its own address, model and key. Both are external services with an OpenAI-compatible API, so the server does not care where they run: the local model can be on another computer with a GPU. Level 2 is the model configured today. Without level 1, Tha works as it does now.
  - **To build:** the settings for level 1, its form and connection test in the web page, and the step that chooses the level. Level 1 does not judge whether it knows the answer, because small models often invent one. It only picks a known tool, small talk, or "ask the smart model", which is also the choice when in doubt.
  - **To decide first:** which local model and on which computer, whether level 1 may answer small talk or only call tools, and what Tha does when level 2 is unreachable.
  - **Already known:**
    - [Ollama](https://docs.ollama.com/api/openai-compatibility) has an OpenAI-compatible API, and the web page already has a preset for it, not tested yet
    - the key is optional only for the address of that preset, so a model on another computer is reported as "missing key" today
    - a model request can wait up to 10 seconds; level 1 needs a much shorter limit, or Tha looks stuck when that computer is off
    - Ollama has no password of its own, so its port must be open only to the server
    - usage is already stored for each model and address, so the two levels can be compared
  - **Before building:** try two local models on real questions, and measure how often they choose the right level and how long they take. Go on only if level 1 clearly reduces the requests to level 2 without making answers noticeably slower. Agree on the numbers in the plan.
  - **Done when:** simple requests are answered with no call to level 2, hard ones reach it, and Tha still answers with level 1 switched off, all tried by voice.
- **Move to the home server.** The server runs in Docker on a PC today. When it moves, measure the answer time again.

## Rules that apply to every step

Decisions, security and git rules are in the `guidelines` skill, colors and face in `styles`. In short: Tha speaks English by default and Italian as an option, the web page is in English, keys are never logged, and a step is done only after a real test.

## Start a session on a step

Replace the number and paste this:

```text
Read docs/roadmap.md and the project skills guidelines and docs, then work on step N.
1. If docs/plans/ has no plan for this step, ask me what is listed under "To decide first", then write the plan and open a PR with only the plan.
2. Do not write code until I approve the plan.
3. Work in a separate git worktree, because other sessions use this repository.
4. When the step is finished and tested for real, update its status in docs/roadmap.md and in the README.
Ask me if anything is unclear.
```
