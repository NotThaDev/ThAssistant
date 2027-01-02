# Tha for the computer: an app

Today the program that lets Tha control a Mac needs a terminal, `uv` and a copy of this repository. This plan puts it in an app: download the `.dmg`, drag Tha to Applications, type the code shown on the board.

The app is made once for macOS, Windows and Linux. This step builds and tries it on macOS only.

Builds on [Control the computer](computer-control.md). The live trials of that step are done with this app.

## What the user does

1. Downloads `Tha-<version>.dmg` from the [releases](https://github.com/NotThaDev/ThAssistant/releases) and drags Tha to Applications.
2. Opens it. The first time macOS blocks it, because the app is not signed with a paid Apple account: **System Settings → Privacy & Security → Open Anyway**.
3. Types the address of the server, then the 8 digits shown on the board.
4. Says yes to the two questions of macOS: the local network, and the control of System Events.

From then on Tha is in the menu bar and starts at login.

## Decisions

| Question | Choice | Why |
|---|---|---|
| Which program runs the commands | The same `tha_computer.py`, unchanged in what it does | It is tested, and Windows and Linux will use it too |
| How it runs without `uv` | A Python inside the app, with `websockets` | Nothing to install. It is the same standalone Python that `uv` downloads |
| The window and the menu | [Tauri](https://tauri.app/) 2: Rust and one small web page, with no framework | One interface for the three systems, with Tha's colors, and its own installers. A Swift version, written first, would have needed two more apps later |
| Signature | Ad hoc, free | Apple Silicon refuses code with no signature at all. The paid one is 99 dollars a year |
| Processors | Apple Silicon only | An Intel Mac can still use `install.sh` |
| macOS | 14 or later | Tried only on macOS 27 |
| Updates | By hand: download and replace | No automatic updates in this step |
| `install.sh` | Stays, for developers | Shorter than building the app after each change |

## How it works

```mermaid
flowchart LR
    U["Menu and window, Tauri"] -->|"address, code"| P["tha_computer.py pair"]
    U -->|"starts, watches, stops"| R["tha_computer.py run"]
    R -->|"TLS, port 8002"| S["Tha's server"]
    R --> M["macOS: apps, volume, media, lock"]
```

- **Pairing.** The app starts `pair <server>` and talks to it as the Terminal does: it reads both outputs in pieces, because `Code on the board: ` has no end of line, shows the code field when it arrives, and writes the code to its input. Closing the window stops the pairing. The cryptography stays in one place. The code is never in the arguments, which other programs can read.
- **Running.** The app starts `run`, copies its lines to `~/Library/Logs/tha-computer.log` and reads the state from them. If the program stops, the app starts it again after 10 seconds. It does not run on a Mac that is not paired, and it stops during a pairing, so it starts again with the new data.
- **No orphans.** With the new option `run --with-parent` the program ends when its input closes: a daemon thread, started before the permission check, which can wait 60 seconds, reads the input to its end and then exits. So it stops even if the app is killed, and two copies never fight for the same connection.
- **Same data.** The pairing stays in `~/Library/Application Support/Tha/computer.json`, so an update keeps it, and a Mac paired with `install.sh` stays paired. At the start the app removes the LaunchAgent of `install.sh`, if there is one, and `install.sh` refuses to run, `--uninstall` too, while Tha is in Applications.
- **Start at login** with the autostart plugin of Tauri: on macOS a LaunchAgent, `Tha.plist`. It is turned on after the first pairing, and the menu has a switch.
- **One copy.** Opening Tha again shows the window of the one that is running.
- **The app never changes itself.** Python runs with `-I -B -u`: without `-B` it writes its cache inside the app, and the signature is no longer valid (tried: 167 files).
- **Permissions.** macOS gives them to the app, because it starts the program. `Info.plist` has the reasons for System Events (`NSAppleEventsUsageDescription`) and the local network (`NSLocalNetworkUsageDescription`).

### Menu

| Item | When |
|---|---|
| The state: "Connected to `<server>`", "Connecting…", "Not paired", "Pair again: the server changed or removed this computer" | always, not clickable |
| "Permissions: ok" or "Permission missing: open System Settings", from the line that the program logs when it starts | always |
| "Pair with a server…" | always |
| "Start at login", with a check mark | always |
| "Open the log" | always |
| "Quit Tha" | always |

### Window

One window with two steps: the address (`localhost` already written, with "On this Mac leave localhost" under it), then the code. Errors of the program are shown in red under the field, in its own words. At the end: "Paired as `<name>`." It opens by itself when the Mac is not paired.

The page only draws the state that the Rust side sends, and can call only four commands. It is made when it opens and destroyed when it closes, so the app uses little memory the rest of the time.

Outside `/Applications` and `~/Applications` the start at login would break. Then the app starts nothing, and the window only says "Move Tha to Applications, then open it from there."

## Files

| File | Change |
|---|---|
| `computer/app/src/main.rs` | new: menu, window, pairing, connection |
| `computer/app/src/program.rs` | new: one run of `tha_computer.py` |
| `computer/app/src/status.rs` | new: from the lines of the program to the state, with its tests |
| `computer/app/ui/` | new: the page of the window |
| `computer/app/tauri.conf.json`, `Info.plist`, `capabilities/` | new: what goes in the app, the two reasons, what the page can do |
| `computer/app/icons/` | new: the logo in one color for the menu bar. The other icons are made from the logo by the build |
| `computer/app/build.sh` | new: Python + program + Tauri → `computer/app/.build/Tha-<version>.dmg`, then the checks on it |
| `computer/VERSION` | new: `1.0.0` |
| `computer/tha_computer.py` | `run --with-parent`; messages say "Pair the computer again" without naming `install.sh` |
| `computer/install.sh` | refuses when the app is installed |
| `.gitignore` | what the build makes |
| `computer/test_tha_computer.py` | the option; the exact texts that the app looks for |
| `.github/workflows/ci.yml` | a job on macOS: tests, build, checks on the `.dmg`, and the `.dmg` as an artifact |
| `.github/workflows/computer.yml` | new: a tag `computer-v<version>` publishes the release, like `firmware.yml` |
| `server/web/src/pages/settings/computers.tsx` | the steps with the app instead of `install.sh` |
| `docs/computer.md`, `README.md`, `docs/roadmap.md` | the app first, `install.sh` for developers |

The server looks for firmware releases by their tag `firmware-v…`, so these releases do not touch the updates of the board.

## Build

1. `uv python install` of an exact version in a folder of the build, copied in `Contents/Resources/python` without tests, Tk, IDLE and headers.
2. `websockets`, exact version, in its `site-packages`, with `--break-system-packages`: that Python is ours, not the system's.
3. `tauri build`, after the tests and `clippy`. Rust, Tauri and its plugins are at exact versions, the other crates in `Cargo.lock`.
4. `codesign --force --sign -` on each binary inside, then on the app, then `codesign --verify --deep --strict`.
5. `hdiutil create` with the app and a link to Applications.

## Risks

- **macOS says that the app is not verified.** Expected without a paid account. The guide and the release text show the steps. A company Mac can forbid it.
- **macOS could still block the libraries inside the app after "Open Anyway".** To try first, with a `.dmg` downloaded by the browser, before the rest of the live trials.
- **After an update macOS can ask for the permissions again**, because an ad hoc signature changes at each build. Nothing to do about it for free.
- **A refused local network looks like a server that is off.** When the server cannot be reached, the app adds under the error: "If macOS asked about the local network, allow it and try again."
- **Who replaces the file in the release replaces the program.** The release text has the SHA-256. Only who can publish in this repository can do it.

- **Windows and Linux are not ready.** The window and the pairing will work there, but the actions, the paths of Python and the installers are still to write.

## Tests

Automatic: the Rust state tests, the Python tests, and in CI on the `.dmg`: mount it, verify the signature, run the Python inside with `import websockets`, `ssl` and the program itself, with no `uv` and no repository, then verify the signature again. A test starts the real program with `--with-parent` and closes its input.

By hand, on a Mac:

- first, install from a `.dmg` downloaded with the browser, so macOS really blocks it;
- wrong code, right code, server off, app opened from the `.dmg`;
- start at login, quit, force quit: the program never stays alone;
- every voice command of [Control the computer](computer-control.md), suspend, restart and shut down last.
