# Control the computer

Tha opens and closes apps, changes the volume, controls what is playing, and locks, suspends, restarts or shuts down a Mac by voice. A small program on the Mac connects to Tha's server and runs the commands. Windows and Linux are planned: see the [roadmap](roadmap.md).

## Install it on a Mac

You need:

- Tha's server running, with `SECRET_KEY` set in `server/.env`;
- a board that is on, with firmware that has the pairing screen: run `firmware/install.sh` again if it is older;
- [uv](https://docs.astral.sh/uv/getting-started/installation/) on the Mac;
- a network you trust, at least during the pairing.

On the computer that runs the server, from the project folder:

```bash
./computer/install.sh
```

On another Mac, add the address or the `.local` name of the server:

```bash
./computer/install.sh <server address>
```

Then type the 8 digits shown on Tha's screen. They are valid for 2 minutes. If macOS asks to let the program control "System Events", choose OK: restarting and shutting down need it.

From then on the program starts at every login. Its log is `~/Library/Logs/tha-computer.log`. Run the same command again to update it or after the server's address changes.

To remove it, run this and then remove the computer in the web page, under **Settings → Computers**:

```bash
./computer/install.sh --uninstall
```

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
| "Update the board's firmware first." | Run `firmware/install.sh`, see [firmware.md](firmware.md) |
| "Could not reach the server on port 8002." | Check the address and that the server runs. In its log, look for a warning about `SECRET_KEY`. On the server's Mac, allow incoming connections in the firewall |
| "MacBook is not connected." | Look at the log. After a change of `SECRET_KEY`, pair again |
| "MacBook did not give me the permission." | System Settings, Privacy & Security, Automation: allow the program to control System Events |

The design and the reasons are in the [plan](plans/computer-control.md).
