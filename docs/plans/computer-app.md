# Tha for Mac: an app in a .dmg

Today the program that lets Tha control a Mac needs a terminal, `uv` and a copy of this repository. This plan puts it in an app: download the `.dmg`, drag Tha to Applications, type the code shown on the board.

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
| The window | One small SwiftUI file, built with `swiftc`, without an Xcode project | Native menu bar, permissions and start at login. Tk would add a second look and no menu bar |
| Signature | Ad hoc, free | Apple Silicon refuses code with no signature at all. The paid one is 99 dollars a year |
| Processors | Apple Silicon only | An Intel Mac can still use `install.sh` |
| macOS | 14 or later | `MenuBarExtra` and `SMAppService` work the same from there |
| Updates | By hand: download and replace | No automatic updates in this step |
| `install.sh` | Stays, for developers | Shorter than building the app after each change |

## How it works

```mermaid
flowchart LR
    U["Menu and window, Swift"] -->|"address, code"| P["tha_computer.py pair"]
    U -->|"starts, watches, stops"| R["tha_computer.py run"]
    R -->|"TLS, port 8002"| S["Tha's server"]
    R --> M["macOS: apps, volume, media, lock"]
```

- **Pairing.** The app starts `pair <server>` and talks to it as the Terminal does: it reads both outputs in pieces, because `Code on the board: ` has no end of line, shows the code field when it arrives, and writes the code to its input. Closing the window stops the pairing. The cryptography stays in one place. The code is never in the arguments, which other programs can read.
- **Running.** The app starts `run`, copies its lines to `~/Library/Logs/tha-computer.log` and reads the state from them. If the program stops, the app starts it again after 10 seconds. It does not run on a Mac that is not paired, and it stops during a pairing, so it starts again with the new data.
- **No orphans.** With the new option `run --with-parent` the program ends when its input closes: a daemon thread, started before the permission check, which can wait 60 seconds, reads the input to its end and then exits. So it stops even if the app is killed, and two copies never fight for the same connection.
- **Same data.** The pairing stays in `~/Library/Application Support/Tha/computer.json`, so an update keeps it, and a Mac paired with `install.sh` stays paired. At the start the app removes the LaunchAgent of `install.sh`, if there is one, and `install.sh` refuses to run, `--uninstall` too, while Tha is in Applications.
- **Start at login** with `SMAppService.mainApp`. It is turned on after the first pairing, and the menu has a switch.
- **The app never changes itself.** Python runs with `-I -B -u`: without `-B` it writes its cache inside the app, and the signature is no longer valid (tried: 167 files).
- **Permissions.** macOS gives them to the app, because it starts the program. `Info.plist` has the reasons for System Events (`NSAppleEventsUsageDescription`) and the local network (`NSLocalNetworkUsageDescription`).

### Menu

| Item | When |
|---|---|
| The state: "Connected to `<server>`", "Connecting…", "Not paired", "Pair again: the server changed or removed this Mac" | always, not clickable |
| "Permission missing: open System Settings" | the program logged `Permission: missing` |
| "Pair with a server…" | always |
| "Start at login", with a check mark | always |
| "Open the log" | always |
| "Quit Tha" | always |

### Window

One window with two steps: the address (`localhost` already written, with "On this Mac leave localhost" under it), then the code. Errors of the program are shown in red under the field, in its own words. At the end: "Paired as `<name>`." It opens by itself when the Mac is not paired.

It is an `NSWindow` of the app delegate with the SwiftUI view inside: a SwiftUI window can only be opened from a view that already exists. An Edit menu is needed for ⌘V.

Outside `/Applications` and `~/Applications` the start at login would break. Then the app starts nothing, and the window only says "Move Tha to Applications, then open it from there."

## Files

| File | Change |
|---|---|
| `computer/mac/Tha.swift` | new: menu, window, the two processes |
| `computer/mac/Status.swift` | new: from the lines of the program to the state, with no interface, so a test can run it |
| `computer/mac/test_status.swift` | new: its test |
| `computer/mac/Info.plist` | new: identifier `com.thassistant.mac`, version filled by the build, `LSUIElement`, the two reasons |
| `computer/mac/build.sh` | new: Python + program + Swift + logo → `computer/mac/.build/Tha-<version>.dmg`, then the checks on it |
| `computer/VERSION` | new: `1.0.0` |
| `computer/tha_computer.py` | `run --with-parent`; messages say "Pair the computer again" without naming `install.sh` |
| `computer/install.sh` | refuses when the app is installed |
| `.gitignore` | `computer/mac/.build/` |
| `computer/test_tha_computer.py` | the option; the exact texts that the app looks for |
| `.github/workflows/ci.yml` | a job on macOS: test, build, checks on the `.dmg`, and the `.dmg` as an artifact |
| `.github/workflows/computer.yml` | new: a tag `computer-v<version>` publishes the release, like `firmware.yml` |
| `server/web/src/pages/settings/computers.tsx` | the steps with the app instead of `install.sh` |
| `docs/computer.md`, `README.md`, `docs/roadmap.md` | the app first, `install.sh` for developers |

The server looks for firmware releases by their tag `firmware-v…`, so these releases do not touch the updates of the board.

## Build

1. `uv python install` of an exact version in a folder of the build, copied in `Contents/Resources/python` without tests, Tk, IDLE and headers.
2. `websockets`, exact version, in its `site-packages`, with `--break-system-packages`: that Python is ours, not the system's.
3. `swiftc -O -target arm64-apple-macos14`.
4. `codesign --force --sign -` on each binary inside, then on the app, then `codesign --verify --deep --strict`.
5. `hdiutil create` with the app and a link to Applications.

## Risks

- **macOS says that the app is not verified.** Expected without a paid account. The guide and the release text show the steps. A company Mac can forbid it.
- **macOS could still block the libraries inside the app after "Open Anyway".** To try first, with a `.dmg` downloaded by the browser, before the rest of the live trials.
- **After an update macOS can ask for the permissions again**, because an ad hoc signature changes at each build. Nothing to do about it for free.
- **A refused local network looks like a server that is off.** When the server cannot be reached, the app adds under the error: "If macOS asked about the local network, allow it and try again."
- **Who replaces the file in the release replaces the program.** The release text has the SHA-256. Only who can publish in this repository can do it.

## Tests

Automatic: the Swift state test, the Python tests, and in CI on the `.dmg`: mount it, verify the signature, run the Python inside with `import websockets`, `ssl` and the program itself, with no `uv` and no repository, then verify the signature again. A test starts the real program with `--with-parent` and closes its input.

By hand, on a Mac:

- first, install from a `.dmg` downloaded with the browser, so macOS really blocks it;
- wrong code, right code, server off, app opened from the `.dmg`;
- start at login, quit, force quit: the program never stays alone;
- every voice command of [Control the computer](computer-control.md), suspend, restart and shut down last.
