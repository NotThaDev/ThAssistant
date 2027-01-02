# Who can open the web page

Goal: from the web page, the user chooses who can open it: only this computer, the home network, or every device at home over HTTPS. Each choice says clearly what it exposes.

## The choices

| In Settings | Address | Who can open it | Encrypted |
|---|---|---|---|
| Always | `http://localhost:8000` | Only the computer that runs the server | Not needed: it never leaves the computer |
| **Local**, the default, with **Visible on the home network** on | `http://<address of the computer>:8080` | Every device on the home network, with the password | **No** |
| **Local**, with the switch off | none | Nobody else | |
| **Cloudflare** | `https://<your domain>` | Every device on the home network, with the password | **Yes** |

Nothing here opens the page to the internet, as long as the router forwards no port to this computer.

## Decisions

Chosen by the user:

- **Two modes, Local and Cloudflare**, chosen in the web page. No certificate to install on the devices and no other DNS service.
- **Visible on the home network by default** in a new installation, with a switch to turn it off. An installation updated from an older version stays closed until the user chooses: proposed here, because the page would otherwise be open before anyone reads the notice.
- **What each choice exposes must be very visible.** See [What the user sees](#what-the-user-sees).
- **Anyone can set it up**: the repository is public. Nothing is needed in `.env`.
- **Who wants HTTPS in another way** puts their own proxy in front of port 8080. Tha does not manage it.

Proposed here:

- **No Caddy.** The server serves HTTPS itself. With the setup in the page, a second container would only be one more thing to configure, and one more that knows the token.
- **A port for each kind of access**, because Docker opens the ports when it starts, and the page cannot change them. The server knows which port a request came to, so it cannot be deceived, as it could be with the `Host` header. Docker publishes 8080 and 443 as `0.0.0.0:…`, IPv4 only: with IPv6 some home networks would expose them to the internet.


  | Port on the computer | Open to | What it serves |
  |---|---|---|
  | 8000 | this computer | The page, the first password, the voice WebSocket of the test client |
  | 8001 | the home network | Boards, as today |
  | 8080 | the home network, IPv4 | The page, only while it is visible. In Cloudflare mode it only redirects to HTTPS |
  | 443 | the home network, IPv4 | The page over HTTPS, only in Cloudflare mode |

  8080 and 443 can be changed with `NETWORK_PORT` and `HTTPS_PORT` in `.env`, if another program uses them.
- **[lego](https://go-acme.github.io/lego/) gets the certificate** from Let's Encrypt. It is one program with no dependencies, copied in the image from its official one, at a fixed version. The same command asks for the certificate the first time and renews it when it is due. It proves that the domain is yours through Cloudflare, so no port of the router is opened.
- **The token is encrypted in the database**, like the API key, and never sent back to the page. It goes to lego in its environment, not on the command line, where other programs could read it. That environment has nothing else of the server, `SECRET_KEY` included.
- **Certificate and private key are in a Docker volume**, `certs`, readable only by the user of the server. The key that encrypts the database is in a volume of the same kind, so encrypting them would add nothing.

## How it works

```mermaid
flowchart TB
    L["This computer"] -->|"HTTP 8000"| S["Server"]
    D["Other devices at home"] -->|"HTTP 8080, if visible"| S
    D -->|"HTTPS 443, with Cloudflare"| S
    B["Board"] -->|"8001, or 443 with Cloudflare"| S
    S -->|"token"| G["lego"]
    G --> C["Cloudflare and Let's Encrypt"]
```

The voice, the page and the password never go through Cloudflare. It only says at which address the name is, and proves who owns it.

### Turning on Cloudflare

1. The user types domain and token. The form works only on port 8000, or on 443: on 8080 the token would travel unencrypted, so the page says to open it on the server computer. `X-Forwarded-Proto` does not count here, because anyone can write it.
2. The server asks Cloudflare if the token is valid and can see the domain. A wrong value gets a clear answer at once, and does not use up the attempts that Let's Encrypt allows. A token that can read but not change the DNS is found only in the next step.
3. lego gets the certificate, with the public DNS server `1.1.1.1`, because the one of the router or of Docker may not answer for the domain, and with a limit of 5 minutes. The page shows that it is working, and the user can leave it.
4. The server starts HTTPS and the page shows the address, as a link. Only now port 8080 becomes a redirect. If something fails, everything stays as it was.

The server runs lego again at every start and every 12 hours: it does nothing until the certificate is due. After a failure it waits at least an hour, also across restarts, so a container that keeps restarting does not reach the limits of Let's Encrypt. A new certificate is used from the next connection, with no restart.

### Rules for each port

- **8000** accepts only the names `localhost`, `127.0.0.1` and `server`, as today. The voice WebSocket without a token answers only here. Outside Docker the server listens only on `127.0.0.1` by default; the image sets `0.0.0.0`, and there Docker keeps the port on this computer.
- **8080** depends on the state:

  | State | The page | `/xiaozhi/*` |
  |---|---|---|
  | No password yet, or database not reachable at the start | Only "Finish the setup on the computer that runs Tha" | refused |
  | Local, visible | yes | board routes |
  | Local, not visible | refused | refused |
  | Cloudflare, working | redirect to the saved domain, never to the name in the request | refused |

  Port 8001 keeps working for the boards in every state.
- **443** has the page and the board routes, so one address is enough for both.
- **8080 and 443 accept any host name**, so that an address, a `.local` name or the user's proxy work with nothing to set. A page on another site cannot use the session, and cannot send a request that changes something, because `Origin` must match. With DNS tricks such a page can still try passwords, as any device at home can: 5 attempts a minute, and a password of at least 8 characters.
- **`ADMIN_PASSWORD` shorter than 8 characters keeps 8080 and 443 closed**, and the section says why. On `localhost` it still works.
- **The first password is chosen only on 8000.**
- **The wrong passwords of the network are counted apart**, or a device at home could keep the user out of `localhost` too.
- **Two session cookies**, one for HTTP and one for HTTPS. The HTTPS one is `Secure` and is called `__Host-…`: with the same name, browsers would refuse to replace it from an HTTP address, and the sign-in would fail after going back to Local. Each one says inside for which of the two it was made, so a cookie read on the network from HTTP does not open HTTPS.
- **Behind the user's own proxy**, `X-Forwarded-Proto: https` selects the HTTPS cookie and gives the board a `wss://` address. A client that writes it by hand only changes its own answer.
- **Turning the switch off closes the page at once**, live updates included: they check the state at every message.
- **No HSTS**: a user who goes back to Local, or changes `HTTPS_PORT`, must not be locked out by the browser.

### Two servers in one process

`uvicorn` uses one TLS setting for all the ports of a server, so 443 needs a second one, which starts and stops while the first runs. Only the first one handles the stop signals and the start of the application, and it stops the second: otherwise the second would take the signals and Docker would have to kill the container.

## What the user sees

**At the first start**, on the page where the password is chosen, a switch, on:

> **Visible on the home network**
> Phones and computers at home can open this page, with the password. The connection is **not encrypted**: who controls your network can read the password and the conversations. You can change this in Settings.

**In Settings**, the first section is **Who can open this page**. At the top it always has the current state, with an icon and a color as well as the words:

| State | Color | Text |
|---|---|---|
| Local, visible | orange | **Home network, not encrypted.** Every device on your network can open this page with the password, at `http://<address of this computer>:8080` |
| Local, not visible | green | **Only this computer.** No other device can open this page |
| Cloudflare, working | green | **Home network, encrypted.** Every device on your network can open this page with the password, at `https://tha.example.com`. Certificate valid until 31 March 2027 |
| Cloudflare, getting the certificate | neutral | **Getting the certificate.** It can take a few minutes. Until then nothing changes |
| Cloudflare, renewal failed | red | **The certificate was not renewed.** It works until 31 March 2027. Then the reason, and what to do |

Under it, the two modes, each with what it needs and what it exposes. Next to the Cloudflare one:

- the steps to create the token, limited to one domain, with `Zone: Read` and `DNS: Edit`, and the warning that who has it can change every DNS record of that domain;
- the `A` record to add, with the proxy of Cloudflare off, and the address of the server reserved in the router;
- "The name and this address become public. Choose a name that says nothing private";
- "By turning it on you accept the [terms of Let's Encrypt](https://letsencrypt.org/repository/)".

**On every page opened over plain HTTP from another device**, a line at the top: "Not encrypted: do not type an API key here". It links to the section. The API key field repeats it.

**After an update from an older version**, the page is still only on `localhost`. A notice stays at the top until the user chooses: "Other devices at home can now open this page, not encrypted", with **Make it visible** and **Only this computer**.

**Turning the switch off from another device** first asks for confirmation: that device loses the page at once. **Going back to Local** also asks: a board installed with the `https://` address stops working until its firmware is installed again.

The **README** and [voice-server.md](../voice-server.md#ports) have the table of the choices at the start of their sections, with the same words.

## API

| Request | Where | Result |
|---|---|---|
| `GET /api/access` | signed in | `mode`, `network`, `chosen`, `domain`, `has_token`, `state`, `expires`, `error`, `network_port`, `https_port`. Never the token |
| `PUT /api/access` `{"mode": "local", "network": true}` | signed in | 204. Going back to Local stops HTTPS and deletes token and certificate |
| `PUT /api/access` `{"mode": "cloudflare", "domain", "token"}` | signed in, on 8000 or 443 | 202, then `GET` says how it goes. An empty token keeps the saved one, only for the same domain |
| `POST /api/setup` | port 8000 | as today, plus `network` |

Errors: 403 `local_only`, 409 `busy`, 422 `bad_domain`, 422 `token_rejected`, 422 `domain_not_found`, 502 `cloudflare_unreachable`, 503 `bad_secret_key`. In the state: `certificate_failed`, `rate_limited`.

## Files

| File | Change |
|---|---|
| `server/app/serve.py` | The rules for each port, port 8080, the HTTPS server that starts and stops while the server runs |
| `server/app/access.py` | New: check with Cloudflare, lego, renewal, state |
| `server/app/main.py`, `auth.py`, `api.py`, `config.py`, `db.py` | Host check only on 8000, attempts counted apart, two cookies, routes, saved values, live updates that check the state |
| `server/app/boards.py`, `updates.py` | `wss://` and `https://` addresses for a board that came over HTTPS |
| `server/Dockerfile` | lego from `goacme/lego:v5.10.3`, pinned by digest, the folder `/certs`, `MAIN_HOST=0.0.0.0` |
| `server/docker-compose.yml` | Ports 8080 and 443, volume `certs` |
| `server/process-compose.yml` | Development on the computer has 8000 and 8080, no HTTPS |
| `server/web/src/` | The section, the notices, the switch in the first page. The USB install suggests the `https://` address in Cloudflare mode |
| `server/tests/`, `README.md`, `docs/`, `guidelines` skill | Tests, setup, ports, the rule about port 8000 |

## Errors

| Case | What happens |
|---|---|
| Wrong token, or without the domain | Said at once in the form, nothing changes |
| No internet during a renewal | The old certificate stays, a new attempt after 12 hours |
| The certificate expires | Browsers show a warning. `http://localhost:8000` still works, and the page says why |
| `SECRET_KEY` changed | The token cannot be read: the page asks for it again. HTTPS keeps working until the certificate expires |
| The volume `certs` is deleted | A new certificate is requested at the start |
| The name does not open at home | Some routers block public names with a private address: the README says what to allow |
| Port 8080 or 443 already in use | Docker does not start the server, `localhost` included, and names the port: change `NETWORK_PORT` or `HTTPS_PORT`. The README says it in the setup and in the notes for who updates, because it happens also to who never uses HTTPS |
| Docker Engine older than 28 on Linux | A device on the same network could reach ports meant only for this computer: the README asks for 28 or later. To confirm in Docker's notes while writing it |
| Tha on a computer without a screen | The first password and the token through `ssh -L 8000:localhost:8000 <server>` |

## Tried

In a throwaway container, on 31 December 2026, with [Pebble](https://github.com/letsencrypt/pebble), the test authority of Let's Encrypt:

- lego 5.10.3 gets a certificate in 8 seconds, does nothing when it is not due, and renews it when forced. The private key is readable only by its owner.
- `uvicorn` uses the new certificate from the next connection, without a restart. A connection already open keeps working. A broken certificate file is refused and the old one stays.
- With a wrong token, both Cloudflare and lego answer "Invalid access token".

Not tried: a real domain and Let's Encrypt itself.

## Tasks

The code needs the first password and the start without `.env` ([pull request 49](https://github.com/NotThaDev/ThAssistant/pull/49)), so it starts from there.

1. Ports and rules: 8080, the switch, the first password only on 8000, separate attempts. Done when a second device sees what the table of the choices says.
2. Cloudflare: check, lego, HTTPS, renewal. Done when it works against Pebble.
3. The page: section, notices, first start.
4. Documentation, then the trial with a real domain.

[Pull request 45](https://github.com/NotThaDev/ThAssistant/pull/45), made with Caddy, is replaced by this. [Pull request 54](https://github.com/NotThaDev/ThAssistant/pull/54) keeps the firmware part, without `--ca`: a board installed with `https://<domain>/xiaozhi/ota/` uses the encrypted connection.

## Tests

Automatic:

- For each port: which host names, the first password, the voice WebSocket, the board routes, the page visible or not, the redirect.
- A request to 8080 that pretends to be `localhost` gets no more than any other.
- The token is never in an answer, in a log or in the arguments of lego. It is refused on 8080.
- Wrong token, missing domain, no internet, lego that fails: the state is right and nothing else changes.
- Wrong passwords from the network do not block `localhost`.
- The certificate is changed while the server runs.
- An installation from an older version stays closed and gets the notice; a new one is visible.
- Sign-in works after each change of mode, and a cookie made on HTTP is refused on HTTPS.
- The container stops in time with HTTPS on, and with a page open.
- 8080 and 443 are published on IPv4 only.
- The live updates stop when the switch is turned off.

By hand:

- With Pebble, in a separate Compose project: turn on, renew, go back to Local.
- In the browser: every state of the section, on a computer and on a phone, light and dark.
- With a real domain: iPhone or iPad, Android, another Mac, Windows or Linux, with no warning. The board on 443.
- From another device: 8000 does not answer.

## Out of scope

- Access from the internet.
- Creating the `A` record from the page: inside Docker, the server does not know the address of the computer.
- Other DNS services, and certificates made or uploaded by the user.
- Closing or encrypting port 8001.
