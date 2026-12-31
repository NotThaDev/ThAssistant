# Easy install and firmware updates over Wi-Fi

Goal: anyone with the same board clones the project, runs `docker compose up -d --build` on a home server and does the rest from the web page. The USB cable is needed once, for the first firmware.

## Phases

Each phase is one pull request, stacked on the one before.

| Phase | Result |
|---|---|
| 1. Start without `.env` | Tha starts right after the clone; the password is chosen in the web page |
| 2. Updates over Wi-Fi | The web page installs the latest GitHub release, or builds and installs the code of this repository; the board downloads it from the server |
| 3. First install from the browser | "Install over USB" writes the firmware from the web page, without ESP-IDF or `install.sh` |

## The steps for a new user, when all phases are done

1. `git clone`, then `docker compose up -d --build` in `server/`.
2. Open the page, choose the password, enter the API key of the provider.
3. Connect the board by USB to the computer with the browser and press "Install over USB".
4. From the phone, choose the Wi-Fi and enter the server's address in the setup page of the board.
5. Approve the pairing code in the web page.

To update the firmware: "Update" in the web page. To install your own changes: change the code, then "Build and install".

## Decisions

Chosen by the user:

- **Only the code and the firmware file are published.** No Docker image: each user builds the server at home, as today. The firmware is about 7 MB, but its compiler is an image of 13 GB, too much to ask of every user.
- **The first firmware needs USB.** A new board runs the software of the factory, which does not know our server.
- **`.env` becomes optional, and wins when it has a value.** A value in `.env` is used and nothing is generated for it.
- **"Reinstall" is always available**, not only when there is a new version.

- **Two sources, chosen in the page.** The latest GitHub release, found and downloaded by the server; or the code of this repository as it is now, built when the button is pressed. Change the code, press the button, the board has it.

Proposed here:

- **The firmware file is attached to a GitHub release**, built by CI from a tag. Publishing is only pushing the tag: the server finds the release by itself, with no `git pull`.
- **The user presses "Update".** The board restarts, so the moment is the user's choice.
- **The database stays readable.** Only the API key of the provider is encrypted.

## Phase 1: start without `.env`

### Where each value comes from

For each value on its own:

```mermaid
flowchart TB
    A{"Value in .env?"} -->|yes| B["Use it"]
    A -->|"no, or empty"| C{"Saved in the secrets volume?"}
    C -->|yes| D["Use the saved one"]
    C -->|no| E["Generate and save it"]
```

| Variable | Without `.env` |
|---|---|
| `POSTGRES_PASSWORD`, `SECRET_KEY` | Generated at the first start |
| `ADMIN_PASSWORD` | Never generated: chosen in the web page |
| Provider, model, API key, weather city | In Settings, as today |

- A new one-shot service, `setup`, runs before the database. It uses the image of Postgres, already needed, and writes the two values in the volume `secrets`. A value in `.env` is copied there too, so the database and the server always read the same file.
- Postgres takes its password from the file with `POSTGRES_PASSWORD_FILE`, the server builds its address from it. `DATABASE_URL` still wins if set, for `process-compose` and the tests.
- The volume is mounted read-only by the database and the server. Only root and the user of the server can read the files.
- An optional `.env` needs Docker Compose 2.24 or later.
- `process-compose`, for development, still needs `.env`: it runs outside Docker and cannot read the volume. After a first start with no `.env`, the README says how to copy the two values from the volume.

### The password of the web page

- With no `ADMIN_PASSWORD` and no saved password, the page shows "Choose a password" instead of the login. At least 8 characters, typed twice.
- The database keeps a scrypt hash with a random salt, never the password. scrypt is in the standard library. It runs outside the event loop, which also carries the voice.
- The server reads the hash once at the start and keeps it in memory. The session check stays as it is, also in the live status stream, and works while the database is down.
- An attempt counts toward the limit of 5 a minute before the hash is computed, so parallel requests cannot pass it.
- `ADMIN_PASSWORD` in `.env` wins over the saved one, and the screen does not appear.
- **The first password can be chosen only from `localhost` or `127.0.0.1`.** When the page is open on the home network ([HTTPS](https://github.com/NotThaDev/ThAssistant/pull/43)), nobody else can choose it first. The real barrier is that port 8000 is open only on this computer: a proxy in front of it must pass on the real host name, as the HTTPS one does. On a server without a screen: `ssh -L 8000:localhost:8000 <server>`, then `http://localhost:8000`.
- The insert does nothing if a password is already there, so of two requests at once only one wins.
- Forgotten password: set `ADMIN_PASSWORD` in `.env`, or delete the saved hash with a command in the README and restart the server. Changing it from Settings is out of scope.

| Method and path | Access | Answer |
|---|---|---|
| `GET /api/setup` | open | `{"needed": true}` when there is no password |
| `POST /api/setup` | open, `localhost` only, only while needed | 204 and the session cookie. 409 `already_set`, 403 `local_only`, 422 `invalid_input`, 503 `bad_secret_key` before anything is saved |

The session cookie keeps a digest of the password in `.env`, or of the saved hash, so a change still ends every session.

### Files

| File | Change |
|---|---|
| `server/docker-compose.yml` | `setup` service, `secrets` volume, `.env` optional |
| `server/setup.sh` | new: writes the two files |
| `server/app/config.py` | reads the two values from the environment or the volume |
| `server/app/auth.py`, `api.py`, `db.py` | first password, hash, digest; clear error for a wrong database password |
| `server/web/src/` | "Choose a password" screen, texts of the errors |
| `.github/workflows/ci.yml` | no more `.env`: CI starts as a new user does |
| `server/.env.example`, `README.md`, `docs/` | all variables optional, new setup |

### Errors

| Case | What happens |
|---|---|
| `POSTGRES_PASSWORD` added or changed after the first start | Postgres sets it only when it creates the database. The server says so in the log, with the command that changes it, and does not start |
| `SECRET_KEY` added or changed later | The saved API key cannot be read: the page already says so and asks for it again. Sessions end |
| Volume `secrets` deleted, database kept | Same two cases above |
| `ADMIN_PASSWORD` empty in an existing `.env` | Before, it disabled the sign-in; now the page asks to choose a password |
| Existing installation with a full `.env` | Nothing changes, nothing is generated |

### Tasks

1. `setup.sh` and compose. Done when the server is healthy with no `.env`, and with an existing `.env` and database.
2. Server: values from the volume, first password, errors, tests.
3. Web page: the screen, and a check in the browser.
4. CI without `.env`, docs.

### Tests

- pytest: value from the environment, from the file, from neither; choose the password, wrong one, second attempt, too short, from another host, with `ADMIN_PASSWORD` set; sessions end when the password changes; the password is never in the database.
- By hand, in a separate Compose project: a start with no `.env`, a restart that keeps the values, only one value in `.env`, and an existing `.env` with its database.

## Phase 2: updates over Wi-Fi

### Where the firmware comes from

| Source | What the button does |
|---|---|
| **GitHub** | The server finds the latest release `firmware-v<version>`, downloads it, checks the SHA-256 and installs it |
| **This repository** | Builds the code in `firmware/` as it is now, then installs it |

```mermaid
flowchart TB
    P["Web page"] --> S["Server"]
    S -->|"latest release"| G["GitHub"]
    S -->|"POST /build"| B["builder: the ESP-IDF image"]
    F["firmware/, read-only"] --> B
    B -->|"files and manifest"| L["server/firmware/local/"]
    L --> S
    S --> T["Board, over Wi-Fi or USB"]
```

- **A separate container builds.** `builder` is a Compose service with the ESP-IDF image. The server never controls Docker, which would mean full control of the computer. The builder sees only `firmware/` (read-only), `LICENSE` and the folder for the result, so not the `.env`. It has no port on the computer, takes no parameters, and does one thing: run `install.sh --local`.
- **It is optional**, in the Compose profile `builder`, because its image is 13 GB. `COMPOSE_PROFILES=builder` in `.env` turns it on for good. Without it the page shows how to start it.
- **No build when nothing changed.** The builder keeps a hash of `firmware/`, so a reinstall starts at once.
- **The page asks GitHub only when it is open**, at most once every 10 minutes. The files go in the volume of the models, so a reinstall works with GitHub not reachable. The SHA-256 comes from the same release as the files: it protects from a broken download, not from someone who can change the release.
- **Each update remembers its source**, also after a restart of the server, so the assets always match the app.
- **The server drives the sequence** build, then install, so closing the page changes nothing: every page that opens shows the same state. If the board is busy when the build ends, the server waits up to a minute. Only a USB install needs the page open, because the browser writes to the board. A server restart during the build forgets the install: pressing again starts at once if the build is complete.

### How it gets to the board

```mermaid
sequenceDiagram
    participant P as Web page
    participant S as Server
    participant B as Board
    P->>S: Update or Reinstall
    S-->>B: "update" command with two one-time addresses
    B->>S: Download the app, restart
    B->>S: Next report, with its version: the new app is confirmed
    S-->>B: Address of the assets, if they differ
    B->>S: Download fonts, images and wake word, restart
    B->>S: Next report, with the version of the assets
    S-->>P: Updated
```

- **What exists already in xiaozhi:** two app partitions, download with progress on the screen, download of the assets, and a new app that is confirmed only after the server answered.
- **Our own version.** The board always reported `2.6.1`, the version of xiaozhi. `firmware/VERSION` has ours, and `install.sh` writes it in the build. "Update" shows when it differs from the one of the release. The board also computes the SHA-256 of its assets from the flash, so wrong or incomplete ones are sent again.
- **App first, assets after.** xiaozhi downloads the assets before it confirms the app, so a restart in the middle would put the old app back on new assets. The server therefore sends the assets only to a confirmed app, and again with a new ticket until the board reports the right SHA-256, three times at most. A cut download or a restart of the server is repaired this way.
- **Release.** A tag `firmware-v<version>` starts a workflow that runs `install.sh --release`, a build with no address, then attaches the files, their SHA-256 and the licenses to the release.
- **Download.** The addresses hold a random ticket, valid 10 minutes and only for that board, because the download code of xiaozhi sends no token. Port 8001 keeps answering only to boards.
- **The address of the server.** The published firmware has none. xiaozhi already has the field "Custom OTA URL" in its Wi-Fi setup page, and that value wins. Before an update the board saves the address in use, or a board installed with `install.sh` would lose the server. The saved one comes last, after the compiled one, so a later `install.sh` with a new address still works. With no address at all, a new check in our patch opens the Wi-Fi setup: xiaozhi would retry forever.
- **A firmware that does not work goes back.** xiaozhi confirms the new app after the first answer of the server, but our patch retries forever, so it would never restart and go back. If a new app, still to be confirmed, gets no answer for 5 minutes, the board restarts with the previous one.
- **Bigger app partitions.** The app is 3.6 MB of 3.9: too close to the limit. Two partitions of 5 MB, and 5.9 MB for the assets, which now take 3.7: our own partition table, set in the configuration of the board. Changing them later would need the cable again, so it goes in this phase. Wi-Fi and pairing stay where they are.
- **Refused with a clear reason:** board not connected, in a conversation, with a timer (a restart would lose it), or battery below 30% and not charging.
- **The boards in use need `install.sh` once more**, for the new partitions and the new command.

Done when, on the real board: an update and a reinstall work with no cable and keep Wi-Fi and pairing; a download cut in the middle leaves a board that works or can be reinstalled; a firmware that cannot reach the server goes back by itself.

## Phase 3: first install from the browser

- It has the same two sources as phase 2.
- Espressif's `esptool-js` writes the files from the page, through Web Serial. The files come from the server, so the content policy of the page does not change.
- Web Serial works in Chrome and Edge, on `localhost` or HTTPS only. Elsewhere the page says why.
- The manifest has all five files with their addresses, read from the build, so the page and `install.sh` write the same.
- All the files are downloaded before the board is touched, a board of another kind is refused before writing, and every file is checked with its MD5 in the flash.
- The published firmware has no address, so the page shows the one to type in the setup page of the board.
- It writes each part at its own address, as `install.sh` does, so a second install keeps Wi-Fi and pairing.

Done when a board erased completely becomes a paired Tha by following only the README.

## Before publishing the first firmware

The license of the repository is MIT, chosen by the user. The release also has the notices of xiaozhi (MIT) and of the libraries in the firmware, in `licenses.txt`. Before the first tag, the update must work on a real board.

## Out of scope

Automatic updates without a click, several users, changing the password from Settings, other boards, opening the page to the home network (it has its own plan), signed firmware.
