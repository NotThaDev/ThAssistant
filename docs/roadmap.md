# Roadmap

What we want to build, and what each step must deliver. Read this first when you start a session on a step.

## The goal

A small friendly robot face on the desk, called Tha. You say "Ehi Thavis", ask something, and it answers by voice. It shows how it feels with its face, and shows weather, clock and timers on its screen. The software that listens and speaks runs at home; only the text of the conversation goes to the language model you choose.

A normal day, when everything is done:

1. Tha waits on the desk with its eyes open.
2. You say "Ehi Thavis, che tempo fa?". The eyes show that it is listening, then thinking.
3. Tha moves to the top-left corner, the weather fills the rest of the screen, and the voice tells you the forecast.
4. You say "Ehi Thavis, metti un timer di dieci minuti". The countdown appears, and Tha calls you when it ends.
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
| 2. Web page | Configure Tha from the browser | 1 | Done |
| 3. Firmware | Talk to the real board and see the face | 1, the board | Done |
| 4. Tools and dashboards | Weather, clock and timer on the screen | 3 | Done |
| 5. Wake word | "Ehi Thavis" instead of the built-in one | 3 | In progress |

### 1. Voice server

Done. How it works: [voice-server.md](voice-server.md). Plan: [step-1-voice-server.md](plans/step-1-voice-server.md).

### 2. Web page

Done. How to open it: [Web page](../README.md#web-page). Plan: [step-2-web-page.md](plans/step-2-web-page.md).

### 3. Firmware

Done. How to install and use it: [firmware.md](firmware.md). Plan: [step-3-firmware.md](plans/step-3-firmware.md).

### 4. Tools and dashboards

Done. What each view does: [Dashboards and timer](firmware.md#dashboards-and-timer). Plan: [step-4-dashboards.md](plans/step-4-dashboards.md). The Board page of the web app came with it: [board-page.md](plans/board-page.md).

### 5. Wake word

- **Result:** "Ehi Thavis", with "Thavis" said like the English "Davis", wakes the board. It is fixed, not configurable. "Thavis" alone was often missed. The first idea was "Ehi Tha", probably too short to be recognised reliably (not measured).
- **Plan:** [step-5-wake-word.md](plans/step-5-wake-word.md). It works from close up; the trial at a distance and the day of normal use are still to do. In daily use it is often missed, and the words said right after it are lost: [wake-word-reliability.md](plans/wake-word-reliability.md) is the plan to fix both.
- **Done when:** at least 18 wake-ups out of 20 at 2 metres in a quiet room, and at most 1 false wake-up in a day of normal use.

## After the steps

- **Custom error messages.** The phrases Tha says and shows when something fails, such as "I can't reach the AI service", are fixed in the code. Let the user change their wording.
- **A better voice.** The current one is temporary. No local voice tried so far was good enough, and an online one could be used.
- **Usage dashboard on the board.** A view on Tha's screen, next to the weather and the clock, with what the language model used today and this month: requests, tokens and cost. Builds on step 4; the charts in the web page are a separate item below.
  - **Plan:** [usage-dashboard.md](plans/usage-dashboard.md).
  - **Done when:** asked by voice, the view opens on the board with the same numbers as the Usage page.
- **Board status dashboard.** A view on Tha's screen with brightness, battery and estimated power consumption of the board, and the brightness changed by voice. Builds on step 4.
  - **Plan:** [board-status-dashboard.md](plans/board-status-dashboard.md).
  - **Done when:** the view shows the real brightness and battery level, and the consumption was compared with a USB power meter.
- **Live board status in the web page.** The Status page shows how the board is doing right now, with new data such as charging, uptime, free memory and chip temperature.
  - **Plan:** [live-status.md](plans/live-status.md).
  - **Done when:** on the real board the values change by themselves about every 2 seconds, and the audio of a conversation has no gaps while the page is open.
- **History of the board status.** Charts of battery and Wi-Fi over the last 24 hours, and how many times the board disconnected. Builds on the live board status, which keeps only the last 5 minutes, in memory.
  - **To decide first:** how often to save a value, and how long to keep it.
  - **Already known:** it needs a new table in the database, and old rows must be deleted.
  - **Done when:** after a day of use the charts cover the last 24 hours, also after a restart of the server.
- **Control the computer.** By voice, Tha opens and closes apps, changes volume and music, and locks, suspends, restarts or shuts down a PC. Dashboards on its screen show the state of the PC. Builds on step 4.
  - **Decided:**
    - a small program on the PC, for macOS, Windows and Linux, connects to Tha's server over the home network. A USB cable alone could only act as a keyboard: it cannot read the state of the PC, and opening apps that way is not reliable
    - closing an app, suspending, restarting and shutting down need a confirmation by voice; the other actions are immediate
    - three dashboards, on the approved mock-up [computer-mockup.html](assets/computer-mockup.html), to open in a browser: a grid of apps with a mark on the open ones; the music, with Tha wearing headphones; the state of the PC in tiles, with the last minutes of each value
    - the state shows load and temperature of CPU and GPU, memory, disk and battery, but only the values that the PC lets a program read: a MacBook, for example, may show no temperatures
    - when something is playing on the PC, the other views show its picture and moving sound bars in a small black pill next to the battery, similar to macOS
    - the dashboards are only to look at: commands are by voice, not by touch
  - **To decide first:** how Tha chooses the PC if more than one is connected, and how to read the temperatures on each system without asking for more permissions than needed.
  - **Already known:** the server runs in Docker and cannot control the computer around it. The program on the PC must accept commands only from Tha's server and run only actions from a fixed list, never free commands written by the language model.
  - **Done when:** on a real PC for each system, every action works by voice, the risky ones wait for the confirmation, the dashboards show the new state, and an action outside the list is refused.
- **Choose the apps in the dashboards from the web page.** The user picks which apps the computer dashboards show, and can add, edit, reorder and remove them without a new firmware. Builds on "Control the computer".
  - **Decided:** for each app the user sets the name, the icon from a ready-made set, the program to open and the position. At most 6 apps, in a grid of 3 by 2. The other dashboards, such as weather and clock, stay as they are.
  - **Already known:** settings are stored in the database, and the server can send the data when it opens a view, as it does for the weather. The icons must be in a format and a size that the board can draw.
  - **Done when:** an app added, edited, moved or removed in the web page changes on the board the next time the dashboard opens.
- **Animations and improvements to Tha.** Three parts, which can be done one at a time:
  - **Face:** new expressions, smoother transitions, more movement of the eyes and the halo.
  - **Dashboards:** written: three transitions picked at random when a view opens, changes or closes. Still to try on the real board.
  - **Conversation:** more natural and faster answers, more personality, better understanding of what the user says. Plan for the speed, which comes first: [answer-speed.md](plans/answer-speed.md).
  - **To decide first:** which animations, on a mock-up approved before writing firmware, and which conversation problems to fix, starting from real examples.
  - **Done when:** the animations are smooth on the real board without disturbing the audio, and the chosen examples get a better answer, with the answer time measured before and after.
- **HTTPS for the web page.** Today the password and the session travel unencrypted, which is acceptable only because the page is open just on the computer that runs the server. Do this before opening the page to the home network.
  - **To decide first:** how to get a certificate that browsers accept on a home network, and whether the board uses the encrypted connection too.
  - **Already known:** the session cookie needs the `Secure` flag, and the server accepts only the host names listed in `server/app/main.py`.
  - **Done when:** the page opens over HTTPS from another device without a browser warning, and plain HTTP no longer accepts the password.
- **Easy install and updates over Wi-Fi.** Anyone with the same board starts Tha with one command, does the rest from the web page, and updates the board without a cable.
  - **Plan:** [easy-install.md](plans/easy-install.md).
  - **Already known:** the license of the repository is MIT. The first firmware is published only after an update has worked on a real board.
  - **Done when:** a board erased completely becomes a paired Tha by following only the README, and a later update needs no cable.
- **Encryption for the board.** In progress. Plan: [https-board.md](plans/https-board.md). How to turn it on: [Encrypted connection](firmware.md#encrypted-connection).
  - **Left:** the trial on the real board, with the memory and the audio measured again.
  - **Done when:** the board connects only over an encrypted connection, and the audio has no gaps.
- **User registration.** Today there is one user, with one password. Do it after HTTPS.
  - **To decide first:** who can register (anyone on the network, or only with an invitation), whether settings, history and API key are shared or separate for each user, which user a board belongs to, and how to recover a password.
  - **Already known:** it needs a users table with hashed passwords, and the sign-in limit, now shared by everyone, must count each user separately.
  - **Done when:** two users can sign in, and each sees only what was decided.
- **Web page in React.** Done. Plan: [react-web-page.md](plans/react-web-page.md).
- **Charts in the Usage page.** Requests, tokens and cost by day, with the daily request limit that Groq reports. Plan: [usage-charts.md](plans/usage-charts.md).
  - **Left for later:** cached input tokens, split from the rest as in the Groq console. They are not stored yet, so they will only cover requests made from then on.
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
