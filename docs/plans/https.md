# HTTPS for the web page

Goal: open the web page from any device at home, over HTTPS and without a browser warning.

## Decisions

Chosen by the user:

- **Anyone can set it up without touching the code.** The repository is public, so everything is a value in `.env`.
- **For this installation, a subdomain on Cloudflare**, with a Let's Encrypt certificate. Nothing to install on phones and computers. The certificate is requested and renewed through Cloudflare's API, so no port of the router is opened.
- **Home network only.** The page is not reachable from the internet.
- **Only the web page.** The board keeps its unencrypted connection on port 8001: encrypting it needs new firmware, and becomes its own item in the roadmap. Now planned in [https-board.md](https-board.md).

Proposed here:

- **Caddy in front of the server**, as one more container. It gets and renews the certificate, and redirects HTTP to HTTPS. The official image has no Cloudflare support, so we build it with the [caddy-dns/cloudflare](https://github.com/caddy-dns/cloudflare) module, both at a fixed version.
- **Two ways to get the certificate**, chosen with `WEB_CERT`:

  | `WEB_CERT` | For | Needs |
  |---|---|---|
  | `local`, the default | Who has no domain | Nothing to buy and no account, but Caddy's root certificate must be installed once on every device |
  | `cloudflare` | Who has a domain on Cloudflare | An API token; nothing to install on the devices |

  Other DNS providers need another Caddy module each, so they are left out: those users can choose `local`, or move the DNS of the domain to Cloudflare.
- **In `.env`, not in the web page.** The page would need the power to change the proxy in front of it, and a wrong value would lock the user out of the page that fixes it.
- **Optional.** Without these values, Tha works as today on `http://localhost:8000`. Caddy is in the Compose profile `https`, switched on by `COMPOSE_PROFILES=https` in `.env`.
- **`http://localhost:8000` stays**, on `127.0.0.1` only. That traffic never leaves the computer, and it is the way in if the certificate or the DNS has a problem.
- **The cookie gets `Secure` when the request came to the domain**, not always: Safari refuses `Secure` cookies on `http://localhost`. The host is already checked against a fixed list, so no forwarded header has to be trusted. It is compared without port and in lower case, because a client can send `DOMAIN:443`.
- **The voice WebSocket of port 8000 answers only to `localhost`, `127.0.0.1` and `server`.** It is for the test client and asks for no token, so Caddy would otherwise open it to the whole network. A list of accepted names, not of refused ones: an unexpected host stays out.

## How it works

```mermaid
flowchart TB
    D["Phone or computer at home"] -->|"HTTPS, port 443"| C["Caddy"]
    L["Browser on the server computer"] -->|"HTTP, port 8000"| S["Server"]
    C -->|"HTTP, inside Docker"| S
    B["Board"] -->|"port 8001, unchanged"| S
    C <-->|"only with cloudflare"| F["Cloudflare DNS and Let's Encrypt"]
```

## Files

| File | Change |
|---|---|
| `server/caddy/Dockerfile` | New: Caddy 2.11.9 built with the Cloudflare module v0.2.4, with the Caddyfile copied in |
| `server/caddy/Caddyfile` | New: the domain, the two kinds of certificate, HSTS and the proxy to `server:8000` |
| `server/docker-compose.yml` | New `caddy` service in the profile `https`: ports 80 and 443, volume `caddy_data` on `/data` for the certificates, `restart: unless-stopped`. Ports on IPv4 only (`0.0.0.0:443:443`), all Linux capabilities dropped except `NET_BIND_SERVICE`, and `no-new-privileges`. It gets only `WEB_DOMAIN`, `WEB_CERT` and `CLOUDFLARE_API_TOKEN`, through `environment`: with `env_file` it would receive every secret. The `server` service gets an empty `CLOUDFLARE_API_TOKEN`, because `env_file` would hand it the real one |
| `server/process-compose.yml` | Empty `CLOUDFLARE_API_TOKEN` for `server` and `web`, which do not need it |
| `server/.env.example` | `COMPOSE_PROFILES`, `WEB_DOMAIN`, `WEB_CERT`, `CLOUDFLARE_API_TOKEN`, with comments |
| `server/app/config.py` | `web_domain`, from `WEB_DOMAIN`, in lower case |
| `server/app/main.py` | The domain joins the allowed hosts, only if it is set: an empty name would allow an empty host. The WebSocket is closed unless the host is a local one |
| `server/app/api.py` | `secure=` on the login cookie when the host is the domain |
| `server/tests/` | The tests listed below. `conftest.py` sets `WEB_DOMAIN` to a made-up domain before importing `app`: the allowed hosts are read at import, and the tests must not use the domain in the user's `.env` |
| `.github/workflows/ci.yml` | Builds the Caddy image and validates the Caddyfile with a made-up domain and a 40-character token, and checks that Compose lists `caddy` only with the profile |
| `README.md`, `docs/voice-server.md`, `docs/roadmap.md`, `guidelines` skill | Setup, the ports table, status, the rule about port 8000, and the new roadmap item for the board |

The Caddyfile:

```caddyfile
{
	admin off
}

(cert_cloudflare) {
	tls {
		dns cloudflare {env.CLOUDFLARE_API_TOKEN}
		resolvers 1.1.1.1
	}
}

(cert_local) {
	tls internal
}

{$WEB_DOMAIN} {
	import cert_{$WEB_CERT}
	header Strict-Transport-Security "max-age=31536000"
	reverse_proxy server:8000
}
```

Caddy passes the original `Host` to the server, so the origin check of the API works unchanged.

## What the user does once

The README gets both ways, step by step.

With `WEB_CERT=cloudflare`:

1. In Cloudflare, create an API token limited to the one domain, with `Zone.Zone:Read` and `Zone.DNS:Edit`.
2. In Cloudflare, add an `A` record for the subdomain with the private address of the server computer, set to **DNS only** (grey cloud).
3. In the router, reserve that address for the computer, so it does not change.
4. Fill in `.env`, check that `ADMIN_PASSWORD` is long, and run `docker compose up -d --build`.

With `WEB_CERT=local`:

1. Set `WEB_DOMAIN` to a name that the devices at home can resolve, such as the computer's `.local` name.
2. Fill in `.env`, check that `ADMIN_PASSWORD` is long, and run `docker compose up -d --build`.
3. Copy the root certificate out of the container and install it on every device. Only the certificate, never its key: whoever has the key can imitate any site for those devices.

If the server moves to another computer, `cloudflare` needs only a new address in the `A` record. `local` also needs the `caddy_data` volume, or the devices need the new root certificate.

## What becomes public

Only with `cloudflare`:

- The subdomain name: every certificate is listed in public logs. Choose a name that says nothing private.
- The private address in the `A` record. It cannot be reached from outside.

## Security

Checked on 2026-12-28 on the code and with this Caddyfile in a throwaway container.

| Risk | Answer |
|---|---|
| Password or session read on the network | HTTPS from TLS 1.2 up, HTTP only redirects, `Secure` cookie, HSTS |
| Someone at home tries passwords | At most 5 wrong ones a minute, for everyone together. The README asks for a long password |
| Routes without sign-in on the domain | Only the login, the static page and `/health`, which says if the database and the key are ok. The voice WebSocket is refused |
| Another site or another host name | Caddy forwards only the domain, the server checks the host again, and state-changing calls need the same origin |
| Page reachable from the internet | Only if someone opens the port on the router. IPv6 needs no such step on some networks, so Caddy listens on IPv4 only |
| **Stolen Cloudflare token** | The most serious one: it can change **every** DNS record of that domain, email included, because Cloudflare cannot limit it to one name. Only Caddy receives it, it is not in the image or in the logs, and it can be revoked from Cloudflare |
| Stolen root key (`local`) | It can imitate any site for the devices that trust it. It stays in the `caddy_data` volume, readable only by root |
| Caddy itself is attacked | No admin API, no extra privileges, no secret other than the token |
| Lost phone with an open session | Changing `ADMIN_PASSWORD` ends every session. The README says so |

## Errors

| Problem | What happens |
|---|---|
| Profile on, but `WEB_DOMAIN` empty | Caddy stops with an error and restarts; `http://localhost:8000` still works |
| `WEB_CERT` with another value | Caddy stops with `File to import not found` and restarts |
| Root certificate not installed on a device (`local`) | The browser shows a warning |
| Wrong or missing token (`cloudflare`) | No certificate: the browser cannot connect. The reason is in `docker compose logs caddy`; `http://localhost:8000` still works |
| The router hides private addresses in public DNS answers (rebinding protection) | The name does not resolve at home. Allow the domain in the router |
| Port 80 or 443 already used on the computer | Compose reports it and Caddy does not start; the server does |
| Renewal fails | Caddy tries again by itself, long before the certificate expires |
| Server stopped, or replaced by `process-compose` | The domain answers 502; use `localhost` while developing |

The sign-in limit is shared by everyone: a device at home that keeps trying wrong passwords also blocks the user for a minute. Accepted for now; user registration changes it.

## Tasks

1. Server: `web_domain`, allowed host, `Secure` cookie, WebSocket refused on the domain, with tests.
2. Caddy: image, Caddyfile, Compose service, `.env.example`, CI.
3. Docs.
4. Trial with the real domain, then with `local` on one device. The user does the steps above; the token goes only into `.env`.

## Tests

Automatic:

- Login on the domain sets a cookie with `Secure`; on `localhost`, without it.
- The API accepts the domain with an `https` origin and refuses a different origin.
- With `WEB_DOMAIN` empty, the list of allowed hosts holds no empty name.
- The WebSocket closes on the domain, also as `DOMAIN:443` and in capitals, and still works on `127.0.0.1`.
- In CI, not in pytest: `docker compose config --services` lists `caddy` only with the profile, and `caddy validate` accepts the Caddyfile with both values of `WEB_CERT`.

By hand:

- iPhone or iPad, Android, another Mac, a Windows or Linux PC: the page opens with no warning, login works, the Board page updates.
- With `local`, one device with the root certificate installed opens the page with no warning.
- `docker compose logs caddy` does not contain the token.
- `http://<domain>` redirects to HTTPS.
- From another device, port 8000 of the computer does not answer.
- `http://localhost:8000` still signs in, in Safari too.
- The board still connects and answers.
- With the phone off the Wi-Fi, the page does not open.

## Done when

The page opens over HTTPS from another device without a browser warning, and the server accepts no password over plain HTTP from the network: HTTP on the domain only redirects. `http://localhost:8000` still accepts it, because that traffic stays on the computer. The roadmap item gets the same wording.

## Out of scope

- HTTPS for the board, which becomes a roadmap item.
- Access from outside the home.
- User registration.
- DNS providers other than Cloudflare.
