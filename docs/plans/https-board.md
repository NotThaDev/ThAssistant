# Encryption for the board

Goal: the voice, the token and the commands of the board travel encrypted on the home network, and the board refuses a server that is not the real one.

It builds on [HTTPS for the web page](https.md): same domain, same Caddy, same certificate. Nothing new goes in `.env`.

## Decisions

- **Caddy also carries the board**, on the port 443 it already uses. It sends `/xiaozhi/*` to the board port of the server (8001) and everything else to the web page (8000). No new port and no second certificate.
- **The board checks the certificate** with the list of public authorities that ESP-IDF already puts in the firmware:

  | `WEB_CERT` | What the board needs |
  |---|---|
  | `cloudflare` | Only the new address: Let's Encrypt is in the list |
  | `local` | The new address, and Caddy's `root.crt` added to the list when the firmware is built |

- **The address is chosen when the firmware is installed**, as today: `./install.sh https://<domain>/xiaozhi/ota/`. With `local`, also `--ca root.crt`.
- **No step back to plain HTTP.** After the update the board still remembers the old `ws://` address until the server answers. A firmware built with an `https://` address ignores it, or the status task would send the token unencrypted.
- **The server answers with the encryption the board used.** The first request tells the board the address for the voice: `wss://` if it came through Caddy, `ws://` if it came straight to 8001. The status address follows from that one, in code that exists already. The server reads it from `X-Forwarded-Proto`, which Caddy always overwrites. A client that writes it by hand on port 8001 only changes its own answer.
- **One connection for the status reports.** The board reports every 2 to 8 seconds. A new encrypted connection each time would cost a full handshake, so with HTTPS the board keeps the same one open (`SetKeepAlive(true)`, and no `Close()` after a good answer). After any failure it closes it, because an unread answer could block the next request. xiaozhi's HTTP client reuses a connection only when the answer says `Connection: keep-alive`, so Caddy adds it to `/xiaozhi/status`. With plain HTTP nothing changes.
- **A bigger stack for the status task**, from 6144 to 8192 bytes: the handshake runs in it.
- **Port 8001 stays open.** Who does not turn on HTTPS still needs it, and so does a board with the old firmware until it is updated. An updated board does not use it.
- **The date of the certificate is not checked.** The board does not know the time before its first contact with the server. It is xiaozhi's default. The name and the signature are checked.

## How it works

```mermaid
flowchart TB
    B["Board with an https address"] -->|"HTTPS and WSS, port 443"| C["Caddy"]
    O["Board with an http address"] -->|"HTTP and WS, port 8001"| S["Server, board port 8001"]
    D["Phone or computer"] -->|"HTTPS, port 443"| C
    C -->|"/xiaozhi/*"| S
    C -->|"everything else"| W["Server, web page port 8000"]
```

A paired board stays paired: Wi-Fi, ids and token are kept when the firmware is installed again.

## Files

| File | Change |
|---|---|
| `server/caddy/Caddyfile` | `/xiaozhi/*` goes to `server:8001`, `Connection: keep-alive` on `/xiaozhi/status` |
| `server/app/boards.py` | `wss://` when `X-Forwarded-Proto` is `https` |
| `server/tests/test_boards.py` | The address with and without the header |
| `firmware/boards/tha-freenove-2.8/tha_board.cc` | One HTTP client kept by the status task, `ws://` ignored with an `https://` firmware, stack of 8192 bytes |
| `firmware/install.sh` | Accepts `https://`, new option `--ca <file>` |
| `docs/firmware.md`, `docs/voice-server.md`, `README.md`, `docs/roadmap.md`, `docs/plans/https.md`, `guidelines` skill | Setup, ports, status |

The site in the Caddyfile:

```caddyfile
{$WEB_DOMAIN} {
	import cert_{$WEB_CERT}
	header Strict-Transport-Security "max-age=31536000"
	# The board reuses its connection only if the answer says so.
	header /xiaozhi/status Connection keep-alive
	# Boards, with their token.
	reverse_proxy /xiaozhi/* server:8001
	reverse_proxy server:8000
}
```

## install.sh

- The address must start with `http://` or `https://`.
- `--ca <file>` needs an `https://` address, and a readable file that has `BEGIN CERTIFICATE` and no `PRIVATE KEY`: `root.key` must never end up in a firmware.
- The file is copied to `tha-root.pem` in the xiaozhi checkout, and removed at the next run. The build gets `CONFIG_MBEDTLS_CUSTOM_CERTIFICATE_BUNDLE=y` and `CONFIG_MBEDTLS_CUSTOM_CERTIFICATE_BUNDLE_PATH="tha-root.pem"`, which add it to the public list.

## Errors

| Case | What happens |
|---|---|
| Wrong or unknown certificate, or Caddy off | The board cannot connect: disconnected face, and it keeps trying |
| Caddy restarts | The kept connection closes, and the next report opens a new one |
| `caddy_data` deleted, with `local` | Caddy makes a new root: install the firmware again with the new `root.crt` |
| HTTPS turned off later | Install the firmware again with the `http://` address |
| The firmware is installed before the server is updated | The board cannot connect until `docker compose up -d --build` |
| Another server address was saved in the board's Wi-Fi setup page | It wins over the one in the firmware, as today: clear it there |

## Tests

- Server: the address is `wss://<domain>/xiaozhi/v1/` with the header, `ws://` without it or with another value.
- Caddy, both kinds of certificate: the configuration is valid. With `local`, through port 443: pairing with the test client, a spoken question, status reports, a wrong token refused, a browser `Origin` refused, two reports on one connection, a client without the root certificate refused, the web page still opens.
- `install.sh`: refuses a bad address, `--ca` with `http://`, a missing file and a private key.
- Firmware: builds with `http://`, and with `https://` and `--ca`; in the second one the root certificate is in the list.
- On the real board: connects, answers with no gaps in the voice, smooth animations, free memory and stack before and after, Caddy stopped and started again.

## Out of scope

- Closing port 8001 or encrypting it without Caddy.
- Changing the address of a board without installing the firmware.
- Client certificates: the token already identifies the board.
