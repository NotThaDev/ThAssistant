# Encryption for the board

Goal: the voice, the token and the commands of the board travel encrypted on the home network, and the board refuses a server that is not the real one.

It works in the **Cloudflare** mode of [Who can open the web page](../../README.md#who-can-open-the-web-page): same domain, same certificate, same port 443. Nothing new to configure on the server, which already sends `/xiaozhi/*` on 443 to the board routes and gives a `wss://` address to a board that came over HTTPS.

## Decisions

- **The board checks the certificate** with the list of public authorities that ESP-IDF already puts in the firmware. Let's Encrypt is in the list, so the board needs only the new address.
- **The address is the switch**: `https://<domain>/xiaozhi/ota/` instead of `http://<computer>:8001/xiaozhi/ota/`. It is typed in the Wi-Fi setup page of a new board, or passed to `install.sh`. An update over Wi-Fi keeps it.
- **No step back to plain HTTP.** After a change of address the board still remembers the old `ws://` one until the server answers. With an `https://` address in use, wherever it comes from, the status task ignores it, or it would send the token unencrypted.
- **One connection for the status reports.** The next report leaves half a second after an answer, and a new encrypted connection each time would cost a full handshake. Over HTTPS the board keeps the same one open. xiaozhi's HTTP client reuses a connection only when the answer says `Connection: keep-alive`, so the server adds it over HTTPS. After any failure the board closes it. It also closes it before an update, whose download opens another one. With plain HTTP nothing changes.
- **Port 8001 stays open.** Local mode needs it, and so does a board that is still on the `http://` address.
- **The date of the certificate is not checked.** The board does not know the time before its first contact with the server. It is xiaozhi's default. The name and the signature are checked.

## How it works

```mermaid
flowchart TB
    B["Board with an https address"] -->|"HTTPS and WSS, port 443"| S["Server, board routes"]
    O["Board with an http address"] -->|"HTTP and WS, port 8001"| S
    D["Phone or computer"] -->|"HTTPS, port 443"| W["Server, web page"]
```

A paired board stays paired: Wi-Fi, ids and token are kept when the firmware is installed again.

## Files

| File | Change |
|---|---|
| `firmware/boards/tha-freenove-2.8/tha_board.cc` | One HTTP client kept by the status task, `ws://` ignored with an `https://` address |
| `firmware/install.sh` | Accepts `https://` |
| `server/app/boards.py` | `Connection: keep-alive` on the status answer, over HTTPS |
| `server/tests/test_live.py` | The header with and without HTTPS |
| `docs/firmware.md`, `docs/voice-server.md`, `docs/roadmap.md`, `README.md` | Setup, ports, status |

## Errors

| Case | What happens |
|---|---|
| Wrong or unknown certificate, or HTTPS off | The board cannot connect: disconnected face, and it keeps trying |
| The server restarts | The kept connection closes, and the next report opens a new one |
| The user goes back to Local | Install the firmware again with the `http://` address |
| The firmware is installed before the server is updated | The board cannot connect until the server is updated and Cloudflare mode is on |
| Another address was saved in the board's Wi-Fi setup page | It wins over the one in the firmware, as today: clear it there |

## Tests

- Server: the status answer has `Connection: keep-alive` over HTTPS and not over HTTP.
- `install.sh`: accepts `https://`, refuses any other address.
- Firmware: builds with an `http://` and with an `https://` address.
- On the real board: connects, answers with no gaps in the voice, smooth animations, free memory and stack before and after, an update over Wi-Fi, HTTPS turned off and on again.

## Out of scope

- Encryption without a domain: a certificate made at home would have to be put in each firmware.
- Changing the address of a board from the web page.
- Client certificates: the token already identifies the board.
