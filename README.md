<div align="center">

<img src="docs/assets/logo.svg" alt="Tha logo" width="112" height="112" />

# ThAssistant

**Tha, a self-hosted voice assistant with a face.**
An ESP32 on the desk listens, speaks and shows expressions. A server you run does the thinking.

[![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)](https://docs.docker.com/compose/)
[![ESP-IDF](https://img.shields.io/badge/ESP--IDF-6.0.1+-E7352C?logo=espressif&logoColor=white)](https://github.com/espressif/esp-idf)

[Features](#-features) · [Tha's Face](#-thas-face) · [How It Works](#how-it-works) · [Roadmap](#roadmap)

</div>

---

## ✨ Features

| | Feature | Description |
|---|---------|-------------|
| 🎙️ | **Talk in English or Italian** | Tha understands both and answers in the one you set, English by default. Speech recognition and voice run on your own server |
| 🧠 | **Choose the model** | Groq by default. Any provider with an OpenAI-compatible API and tool support can be configured |
| 💾 | **Persistent memory** | Conversations are stored in PostgreSQL, so they survive a restart |
| 🌤️ | **Weather** | "Che tempo fa?" gets a spoken answer and the weather dashboard on the screen |
| ⏱️ | **Timers** | Set and cancel them by voice, with the countdown on the screen |
| ⚙️ | **Web page** | Pick provider and model, enter the API key, read the chat history, see usage in charts and, with Groq, the requests left today. See the board's state live, control it and write to Tha |

## 👀 Tha's Face

Tha is a minimal amethyst character with two animated eyes, a small smile and a golden halo. It fills the screen, or gets smaller to leave room for a dashboard.

| | State | When |
|---|-------|------|
| 😌 | **Idle** | Waiting for the wake word |
| 👂 | **Listening** | You are speaking |
| 🤔 | **Thinking** | The answer is on its way |
| 💬 | **Speaking** | Tha is answering |
| 😵 | **Error** | The API key is missing or rejected, the limit is reached, or the model cannot be reached |
| 🔌 | **Disconnected** | The device cannot reach the server |

## How It Works

```mermaid
flowchart TB
    U(("You")) <-->|voice| D["ESP32-S3<br/>mic, speaker, face"]
    D <-->|"WebSocket<br/>Opus audio + MCP"| S

    subgraph S["Server (Docker)"]
        direction LR
        STT["faster-whisper<br/>speech to text"] --> LLM["LLM client<br/>+ tools"] --> TTS["Kokoro<br/>text to speech"]
    end

    LLM <--> P["LLM provider"]
    LLM <--> W["Open-Meteo"]
    S <--> DB[("PostgreSQL")]
```

1. The device hears the wake word and streams your voice to the server.
2. faster-whisper turns it into text on the CPU.
3. The model answers and can call tools. The device exposes its own over MCP: `show_face`, `go_to_sleep`, `show_dashboard`, `set_timer` and `cancel_timer`. The weather lookup runs on the server.
4. Kokoro speaks the answer, streamed back to the device.

**What leaves your network:** the text of the conversation goes to the LLM provider you choose, and weather requests go to Open-Meteo. Your voice recordings are processed on your server.

**API key:** the key saved from the web page is encrypted in the database and takes priority. Without one, the server uses the key in `.env`. With no key at all, Tha shows the error face and the web page shows a warning.

## Tech Stack

- **Server**: Python 3.13, FastAPI, WebSocket
- **Speech to text**: [faster-whisper](https://github.com/SYSTRAN/faster-whisper), `small` model
- **Text to speech**: [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M) through [kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx), one English and one Italian voice
- **LLM**: OpenAI-compatible client, [Groq](https://groq.com/) by default
- **Web page**: React, TypeScript, Tailwind CSS and shadcn/ui, built with Vite
- **Database**: PostgreSQL
- **Firmware**: ESP-IDF and LVGL, based on [xiaozhi-esp32](https://github.com/78/xiaozhi-esp32)

## Hardware

**Freenove ESP32-S3 Display 2.8"** (FNK0104, non-touch): 320×240 screen, microphone, speaker output and 8 MB of PSRAM.

The server comes with a test client that stands in for the device, so you can try it from a PC without the board.

## Setup

You need Docker with Compose, and an API key from an OpenAI-compatible provider such as [Groq](https://console.groq.com/).

1. Create the configuration:

   ```bash
   cd server
   cp .env.example .env
   ```

2. Fill in `.env`. The comments in the file explain each variable.
3. Start the server. The first start downloads the speech models, about 2 GB:

   ```bash
   docker compose up -d --build
   ```

4. Check that it is ready. The answer should be `{"db":"ok","llm":"ok"}`:

   ```bash
   curl localhost:8000/health
   ```

5. Ask something. Put a recording named `question.wav` in the `server` folder, then:

   ```bash
   docker compose run --rm --no-deps -v "$PWD":/work server python client/test_client.py /work/question.wav --url ws://server:8000/xiaozhi/v1/ --out /work/answer.wav
   ```

The client prints the transcript, the answer and the tool calls, and saves the voice in `answer.wav`.

To understand what happens in between, read [How the voice server works](docs/voice-server.md).

### Web page

Set `ADMIN_PASSWORD` in `.env`, run `docker compose up -d` again and open <http://localhost:8000>. From there you can change language, provider, model, API key and weather city, test the connection to the provider, and see history and usage. The **Board** page shows the state of the board, changes volume and brightness, and lets you write to Tha instead of speaking. The page is reachable only from the computer that runs the server, unless you turn on [HTTPS](#open-the-page-from-other-devices).

The **Boards** section in Settings pairs a board with the server. Boards use their own port, 8001, open on the home network: see [Ports](docs/voice-server.md#ports).

### Open the page from other devices

Optional. The page can open from phones and computers on your home network, over HTTPS. Everything is set in `server/.env`. Choose a long `ADMIN_PASSWORD` first: every device at home can then reach the login. Do not open ports on your router for this.

**With a domain on Cloudflare**, there is nothing to install on the devices:

1. In Cloudflare, create an API token limited to that domain, with the permissions `Zone.Zone: Read` and `Zone.DNS: Edit`. Keep it safe: it can change every DNS record of the domain.
2. Add an `A` record for a subdomain, with the address of the server on your home network and the proxy off (**DNS only**). The name and this address are public, so choose a name that says nothing private.
3. In your router, reserve that address for the server, so it does not change.
4. Fill in `.env`:

   ```bash
   COMPOSE_PROFILES=https
   WEB_DOMAIN=tha.example.com
   WEB_CERT=cloudflare
   CLOUDFLARE_API_TOKEN=your-token
   ```

5. Run `docker compose up -d --build` and open `https://tha.example.com`. The first certificate can take a few minutes.

**Without a domain**, you install a certificate once on each device:

1. Choose a name that your devices can find, such as the server computer's own name followed by `.local`. On a Mac, `scutil --get LocalHostName` prints it.
2. Fill in `.env`:

   ```bash
   COMPOSE_PROFILES=https
   WEB_DOMAIN=my-computer.local
   WEB_CERT=local
   ```

3. Run `docker compose up -d --build`, then copy the certificate out:

   ```bash
   docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt .
   ```

4. Install `root.crt` on each device as a trusted root certificate, then open `https://my-computer.local`. On iPhone and iPad, also turn it on in **Settings → General → About → Certificate Trust Settings**. Share only this file, never `root.key`.

| Problem | Try |
|---|---|
| The browser cannot connect | `docker compose logs caddy` gives the reason, for example a wrong token |
| The name is not found, only at home | Your router may block public names that point to private addresses: allow the domain in its settings |
| The browser shows a warning | With `local`, the certificate is not installed or not trusted on that device |
| A device with an open session is lost | Change `ADMIN_PASSWORD` and run `docker compose up -d`: every session ends |

The board can use the same domain, so that its voice and its token are encrypted too: see [Encrypted connection](docs/firmware.md#encrypted-connection).

`http://localhost:8000` keeps working on the server computer.

### Develop without rebuilding the image

This runs the server and the web page directly on the computer, and only the database in Docker. You need [process-compose](https://f1bonacc1.github.io/process-compose/installation/), [uv](https://docs.astral.sh/uv/getting-started/installation/) and Node. In the `server` folder, with the same `.env`:

```bash
process-compose up
```

It stops the Docker server and takes its place, with the same ports and **the same database**, so a paired board keeps working. After a change to a Python file the server restarts by itself; the web page is on <http://localhost:5173> and updates by itself. The first start downloads the speech models to `~/.cache/tha`.

To go back to Docker, quit process-compose and run `docker compose up -d --build`.

### Board

With the server running, connect the board by USB and install the firmware:

```bash
cd firmware
./install.sh
```

Then connect it to your Wi-Fi and pair it from the web page: [Tha on the board](docs/firmware.md) explains every step. The wake word is "Thavis", said like "Davis".

## Roadmap

- [x] **1. Voice server**: speech to text, LLM, text to speech, PostgreSQL and the PC test client
- [x] **2. Web page**: login, provider and model, API key, chat history, usage
- [x] **3. Firmware**: audio, connection and Tha's face
- [x] **4. Tools and dashboards**: weather, clock and timer on the screen
- [ ] **5. Wake word**: "Thavis", said "Davis", replacing the built-in one

What each step must deliver, and what is still open: [docs/roadmap.md](docs/roadmap.md).

## Credits

The firmware builds on [xiaozhi-esp32](https://github.com/78/xiaozhi-esp32), an open source (MIT) voice assistant for ESP32 boards. Weather data comes from [Open-Meteo](https://open-meteo.com/).
