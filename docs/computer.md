# Control the computer

Tha opens and closes apps, changes the volume, controls what is playing, and locks, suspends, restarts or shuts down a Mac by voice. A small program on the Mac connects to Tha's server and runs the commands. Windows and Linux are planned: see the [roadmap](roadmap.md).

## Install it on a Mac

You need:

- a Mac with Apple Silicon and macOS 14 or later. For an Intel Mac, see [For developers](#for-developers);
- Tha's server running;
- a board that is on, with firmware that has the pairing screen: update it from the web page if it is older;
- a network you trust, at least during the pairing.

1. Download `Tha-<version>.dmg` from the latest "Tha for Mac" in the [releases](https://github.com/NotThaDev/ThAssistant/releases), open it and drag Tha to Applications.
2. Open Tha from Applications. macOS says that it cannot verify it, because the app is free and not signed with a paid Apple account. Choose **Done**, then **System Settings → Privacy & Security → Open Anyway**.
3. Type the address of the server: `localhost` on the Mac that runs it, otherwise its name, such as `my-mac.local`. If macOS asks about the local network, allow it.
4. Type the 8 digits shown on Tha's screen. They are valid for 2 minutes.
5. If macOS asks to let Tha control "System Events", allow it: restarting and shutting down need it.

![The window that asks for the address of the server](assets/computer-app/address.png)

From then on Tha is in the menu bar and starts at login. Its face is faded until it is connected. The menu has the state, a new pairing, the start at login and the log, which is `~/Library/Logs/tha-computer.log` and starts again each time Tha opens.

**To update it,** quit Tha, then put the new version in Applications. The pairing stays. macOS can ask for the permissions again.

**To remove it,** turn off "Start at login", quit Tha, move it to the Trash, delete the folder `~/Library/Application Support/Tha`, and remove the computer in the web page, under **Settings → Computers**.

### For developers

`install.sh` runs the same program without the app, with [uv](https://docs.astral.sh/uv/getting-started/installation/), also on an Intel Mac. It refuses to run while the app is installed.

```bash
./computer/install.sh <server address>
```

On the computer that runs the server, the address can be left out. `./computer/install.sh --uninstall` removes it.

The app is made with [Tauri](https://tauri.app/): a small window and menu in `computer/app/`, which start the same program. To build it you need a Mac with Apple Silicon, the Xcode command line tools, [Rust](https://rustup.rs/), Node and uv:

```bash
./computer/app/build.sh
```

To publish it, set the version in `computer/VERSION`, then push the tag `computer-v<version>`: CI builds the `.dmg` and attaches it to a GitHub release.

## What you can say

| Say, for example | What happens | Asks first |
|---|---|---|
| "Open Spotify", "Apri la Calcolatrice" | Opens an installed app | no |
| "Close Safari" | Closes it, as from its menu: an app with unsaved work can ask you what to do | yes |
| "Set the Mac volume to 30", "Muta il computer" | Changes the volume of the Mac | no |
| "Pause the video", "Prossima canzone" | Controls what macOS shows as "Now Playing", also a video in the browser | no |
| "Lock the computer" | Locks the screen | no |
| "Suspend", "restart" or "shut down the Mac" | An app with unsaved work can stop a restart or a shutdown | yes |

- When Tha asks, answer "yes" or "no" by voice. Anything else, BOOT or silence cancels. A "yes" written in the web page does not count.
- Volume, brightness and "go to sleep" without a computer in the sentence are about Tha itself.
- These sentences go through the language model, so they need its key.
- "Next" and "previous" depend on the site: on a film they may do nothing.

## More than one computer

The first one paired is the default. In **Settings → Computers** you can change the default and the names. To use another one, say its name: "shut down the studio".

## Security

- The connection uses its own port, 8002, and is encrypted. The server makes its certificate at the first start. The program saves it at the pairing and refuses any other server.
- The code on the board proves to each side that the other one is real. It is never sent: only a proof made from it is.
- The program runs only the actions above. The name of an app is looked up among the installed ones and never reaches a shell.
- The provider of the language model sees the names of your computers, the apps you name and, when one is not found, up to 5 similar names. It never gets the list of your apps.
- The board still talks to the server without encryption. Somebody who already intercepts its traffic could read the code while it is on the screen.
- If a Mac falls asleep just as a command is sent, Tha says it is not answering, but the Mac can still run the command if it wakes up within about 40 seconds.

## If something goes wrong

| Problem | What to do |
|---|---|
| "Turn on the board, then try again." | The code is shown on a board: turn one on and wait until it is connected |
| "Update the board's firmware first." | Update it from the web page, see [firmware.md](firmware.md) |
| "Move Tha to Applications, then open it from there." | Drag it from the `.dmg` to Applications: elsewhere the start at login would not work |
| "Could not reach the server on port 8002." | Allow Tha in System Settings, Privacy & Security, Local Network. Check the address and that the server runs. In its log, look for a warning about `SECRET_KEY`. On the server's Mac, allow incoming connections in the firewall |
| "MacBook is not connected." | Look at the log. After a change of `SECRET_KEY`, pair again |
| "MacBook did not give me the permission." | System Settings, Privacy & Security, Automation: allow Tha to control System Events, then quit Tha and open it again |

The design and the reasons are in the plans of the [commands](plans/computer-control.md) and of the [app](plans/computer-app.md).
