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
        STT["Parakeet<br/>speech to text"] --> LLM["LLM client<br/>+ tools"] --> TTS["Kokoro<br/>text to speech"]
    end

    LLM <--> P["LLM provider"]
    LLM <--> W["Open-Meteo"]
    S <--> DB[("PostgreSQL")]
```

1. The device hears the wake word and streams your voice to the server.
2. Parakeet turns it into text on the CPU.
3. The model answers and can call tools. The device exposes its own over MCP: `show_face`, `go_to_sleep`, `show_dashboard`, `set_timer` and `cancel_timer`. The weather lookup runs on the server.
4. Kokoro speaks the answer, streamed back to the device.

**What leaves your network:** the text of the conversation goes to the LLM provider you choose, and weather requests go to Open-Meteo. Your voice recordings are processed on your server.

**API key:** the key saved from the web page is encrypted in the database and takes priority. Without one, the server uses the key in `.env`. With no key at all, Tha shows the error face and the web page shows a warning.

## Tech Stack

- **Server**: Python 3.13, FastAPI, WebSocket
- **Speech to text**: [Parakeet TDT 0.6B v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) through [onnx-asr](https://github.com/istupakov/onnx-asr). It recognizes by itself if you speak English or Italian
- **Text to speech**: [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M) through [kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx), one English and one Italian voice
- **LLM**: OpenAI-compatible client, [Groq](https://groq.com/) by default
- **Web page**: React, TypeScript, Tailwind CSS and shadcn/ui, built with Vite
- **Database**: PostgreSQL
- **Firmware**: ESP-IDF and LVGL, based on [xiaozhi-esp32](https://github.com/78/xiaozhi-esp32)

## Hardware

**Freenove ESP32-S3 Display 2.8"** (FNK0104, non-touch): 320×240 screen, microphone, speaker output and 8 MB of PSRAM.

The server comes with a test client that stands in for the device, so you can try it from a PC without the board.

## Setup

You need Docker with Compose 2.24 or later, and an API key from an OpenAI-compatible provider such as [Groq](https://console.groq.com/).

1. Start the server. The first start downloads the speech models, about 1 GB:

   ```bash
   cd server
   docker compose up -d --build
   ```

2. On the same computer, open <http://localhost:8000> and choose the password of the web page.
3. In **Settings**, choose the provider and the model, and enter the API key.
4. Check that it is ready. The answer should be `{"db":"ok","llm":"ok"}`:

   ```bash
   curl localhost:8000/health
   ```

   If you used Tha before Parakeet, the old Whisper model still takes up to 2 GB. To delete it:

   ```bash
   docker compose run --rm --no-deps server rm -rf /models/whisper
   ```

5. Ask something. Put a recording named `question.wav` in the `server` folder, then:

   ```bash
   docker compose run --rm --no-deps -v "$PWD":/work server python client/test_client.py /work/question.wav --url ws://server:8000/xiaozhi/v1/ --out /work/answer.wav
   ```

The client prints the transcript, the answer and the tool calls, and saves the voice in `answer.wav`.

To understand what happens in between, read [How the voice server works](docs/voice-server.md).

### Web page

<http://localhost:8000>, with the password chosen at the first start. From there you can change language, provider, model, API key and weather city, test the connection to the provider, and see history and usage. The **Board** page shows the state of the board, changes volume and brightness, and lets you write to Tha instead of speaking. Who else can open it is set in Settings: see [Who can open the web page](#who-can-open-the-web-page).

The **Boards** section in Settings pairs a board with the server. Boards use their own port, 8001, open on the home network: see [Ports](docs/voice-server.md#ports).

### Who can open the web page

| In Settings | Address | Who can open it | Encrypted |
|---|---|---|---|
| Always | `http://localhost:8000` | Only the computer that runs the server | Not needed: it never leaves the computer |
| **Local**, the default, with **Visible on the home network** on | `http://<address of the computer>:8080` | Every device on the home network, with the password | **No** |
| **Local**, with the switch off | none | Nobody else | — |
| **Cloudflare** | `https://<your domain>` | Every device on the home network, with the password | **Yes** |

**In HTTP, the password and the conversations can be read by whoever controls the network. On a network you do not trust, choose "Only this computer" or Cloudflare.**

**Local.** In **Settings**, section **Who can open this page**, turn on **Visible on the home network**. The first start asks this, and the switch is on by default. An installation updated from an older version stays closed until you choose.

**Cloudflare**, with a domain managed by Cloudflare:

1. Create an API token limited to your domain, with **Zone: Read** and **DNS: Edit**. Whoever has it can change every DNS record of that domain.
2. Add an `A` record with the address of the server on your home network, and the proxy off (**DNS only**). The name and the address become public: choose a name that says nothing private.
3. Reserve the address of the server in your router, so the record stays right.
4. In **Settings**, on <http://localhost:8000>, type the domain and the token. It can take a few minutes. By turning it on you accept the [terms of Let's Encrypt](https://letsencrypt.org/repository/).

The board keeps its unencrypted connection until you give it the domain too: see [Encrypted connection](docs/firmware.md#encrypted-connection).

**Your own proxy.** Put it in front of port 8080, keep the original `Host` header, and set `X-Forwarded-Proto` to `https`. The page must be visible on the network.

**Never forward ports 8000, 8001, 8080 or 443 in the router.** Tha is not made to be on the internet.

**`ADMIN_PASSWORD` in `.env` must have at least 8 characters,** or the page stays closed to the network. On `localhost` it still works.

**Computer without a screen:** the first password is chosen only at <http://localhost:8000>. From another computer, run `ssh -L 8000:localhost:8000 <server>`, then open <http://localhost:8000>.

#### If something goes wrong

| Problem | What to do |
|---|---|
| Port 8080 or 443 already in use | The server does not start, `localhost` included. Set `NETWORK_PORT` or `HTTPS_PORT` in `.env`. This applies also if you never use HTTPS, and after an update |
| The name does not open at home | Some routers block public names that point to a private address: allow the domain in the router |
| Certificate not obtained | Run `docker compose logs server` |
| Docker Engine older than 28 on Linux | Update Docker. Older versions can let a device on the same network reach ports meant only for this computer |

### Settings in a file

Everything works without a configuration file. The first start generates the password of the database and the key that encrypts the API key, and keeps them in the Docker volume `secrets`: include it in your backups. To set the values yourself, copy the example **before the first start**. A value in `.env` wins, and nothing is generated for it:

```bash
cp .env.example .env
```

- **Forgotten password:** set `ADMIN_PASSWORD` in `.env` and run `docker compose up -d`. Or delete the saved one, and the page asks for a new one:

  ```bash
  docker compose exec db psql -U tha -d tha -c "DELETE FROM settings WHERE key = 'admin_password_hash'"
  docker compose restart server
  ```

- **Read the database:** `docker compose exec db psql -U tha -d tha` needs no password.

### Develop without rebuilding the image

This runs the server and the web page directly on the computer, and only the database in Docker. You need [process-compose](https://f1bonacc1.github.io/process-compose/installation/), [uv](https://docs.astral.sh/uv/getting-started/installation/) and Node. It needs a `.env` with `POSTGRES_PASSWORD` and `SECRET_KEY`. If the first start generated them, print them and copy them there:

```bash
docker compose run --rm --no-deps server sh -c 'for f in postgres_password secret_key; do echo "$f: $(cat /secrets/$f)"; done'
```

Then, in the `server` folder:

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

Then connect it to your Wi-Fi and pair it from the web page: [Tha on the board](docs/firmware.md) explains every step. The web page can install it too, with no script: [Install from the browser](docs/firmware.md#install-from-the-browser). The wake word is "Thavis", said like "Davis".

Later updates need no cable. The page installs the latest release, or builds and installs the code of this repository: [Update over Wi-Fi](docs/firmware.md#update-over-wi-fi).

## Roadmap

- [x] **1. Voice server**: speech to text, LLM, text to speech, PostgreSQL and the PC test client
- [x] **2. Web page**: login, provider and model, API key, chat history, usage
- [x] **3. Firmware**: audio, connection and Tha's face
- [x] **4. Tools and dashboards**: weather, clock and timer on the screen
- [ ] **5. Wake word**: "Ehi Thavis", said "Ehi Davis" with the English "Davis", replacing the built-in one

What each step must deliver, and what is still open: [docs/roadmap.md](docs/roadmap.md).

## Credits

The firmware builds on [xiaozhi-esp32](https://github.com/78/xiaozhi-esp32), an open source (MIT) voice assistant for ESP32 boards. Weather data comes from [Open-Meteo](https://open-meteo.com/). Speech to text uses [Parakeet TDT 0.6B v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) by NVIDIA, licence [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), [converted to ONNX](https://huggingface.co/istupakov/parakeet-tdt-0.6b-v3-onnx) by istupakov.

## License

[MIT](LICENSE). The libraries inside the firmware keep their own licenses.
