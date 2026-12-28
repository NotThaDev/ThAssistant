# Web page in React

Goal: rebuild the web page with React and shadcn/ui, with a navigation bar instead of the tabs, so that new pages and charts are easy to add. It does everything it does today.

## Decisions

Chosen by the user:

- **React**, built with Vite to static files. FastAPI stays the backend, and Node is not in the final image. The step 2 plan named Vue as the first option; the user prefers React.
- **shadcn/ui with our own theme**: the components are copied into the repository and take the amethyst palette.
- **React Router**, with one page for each address: `/`, `/board`, `/settings`, `/history` and `/usage`.
- **Navigation bar**: a sidebar on a computer, a bar with 5 icons at the bottom on a phone.

Proposed here:

- **shadcn on Base UI**, its default, not on Radix. The server's Content Security Policy blocks `<style>` tags added by scripts, and Radix Select, Radix ScrollArea and the Sonner toasts add them. The Base UI components listed below do not.
- **The Content Security Policy does not change.**
- **Native selects** (`native-select`), as today. The Base UI select adds a `<style>` tag, and the native one works better on a phone.
- **Our own navigation component**, not shadcn's `sidebar`. That one opens as a drawer on a phone, which the bottom bar replaces. One `<nav>` changes position with the screen width, so the links are written once.
- **React Router in "data" mode** (`createBrowserRouter`), because only that mode can stop the user from leaving a page with unsaved changes. Its data loaders are not used: each page loads its own data.
- **The server answers an unknown address with the page**, so `/board` works when it is opened directly or reloaded. Addresses under `/api` and names with a dot, such as a missing file, still get a 404.
- **No state library, form library or data library.**
- **System font**, as today. shadcn installs the Geist font: it is removed, because the font is not decided yet.
- **One PR.** Half a page cannot replace the current one. The generated files are in their own commit, to make the review easier.

Tried on 2026-12-27 in a throwaway project, with the same Content Security Policy: the build with TypeScript 7.1, slider, popover, alert dialog, native select and React Router work, with no violation, and so do direct links, the back button and the question about unsaved changes. A slider needs its value in a list, `value={[40]}`: with a number it shows two handles. The page was about 130 kB of compressed JavaScript.

## What changes for the user

| Today | After |
|---|---|
| Tabs at the top | Sidebar, or bottom bar on a phone |
| Warnings about the key and the database at the top of every tab | Only in Status, next to what they are about |
| The browser's own confirm window | A dialog in the page, for the same three questions |
| Sign out at the top right | At the bottom of the sidebar; on a phone, in the top bar next to the logo |
| Clicking the open tab loads it again | Nothing happens; Status has its Refresh button, and every page loads again when it is opened |
| Addresses such as `/#usage` | `/usage`. Old bookmarks open Status |
| Unsaved settings stay in the form when another tab is opened | A dialog asks before leaving Settings with unsaved changes; leaving loses them |
| The chosen device in History and board in Board are kept when changing tab | They go back to the first one |
| A board message not sent yet stays in its field when changing tab | It is lost when leaving Board |
| Unsaved settings survive an expired session, except the key | They are lost with the session |

Texts, checks and error messages stay the same.

## Look

Colors come from the `styles` skill. New shades, only for surfaces, borders and secondary text:

| shadcn token | Light | Dark |
|---|---|---|
| `background` / `foreground` | `#FFFFFF` / `#1E1038` | `#1E1038` / `#F5F0FF` |
| `card`, `popover`, `sidebar` | `#F5F0FF` | `#2B1A4D` |
| their `-foreground` | `#1E1038` | `#F5F0FF` |
| `primary` / `primary-foreground` | `#7C3AED` / `#F5F0FF` | same |
| `secondary`, `muted`, `accent`, `sidebar-accent` | `#EBE1FF` | `#3A2566` |
| `secondary-foreground`, `accent-foreground` | `#1E1038` | `#F5F0FF` |
| `sidebar-accent-foreground` | `#7C3AED` | `#C4B5FD` |
| `muted-foreground` | `#5F4B8B` | `#B9A9DB` |
| `border`, `sidebar-border` | `#D9CFF0` | `#4A3570` |
| `input` | `#8B74BD` | `#8B74BD` |
| `ring`, `sidebar-ring` | `#7C3AED` | `#C4B5FD` |
| `destructive` | `#B42318` | `#FDA29B` |
| `warning`, `success` (added) | `#A34704`, `#067647` | `#FF9C66`, `#6CE9A6` |

- Text pairs reach 4.5:1 and control borders 3:1. The light warning is a little darker than in the `styles` skill, because `#B54708` on `muted` is only 4.3:1.
- shadcn makes some colors lighter with transparency, and they fall below those limits. In the generated components, replace them with solid ones:
  - main button on hover: `#6D28D9` instead of `bg-primary/80`
  - focus ring: `ring-ring` instead of `ring-ring/50`
  - slider track: `bg-input` instead of `bg-muted`
  - text and links: never `text-primary` in dark; use `sidebar-accent-foreground`
- Buttons, inputs, selects and links in the navigation are at least 44 px high, as today. shadcn's are 32 px.
- `color-scheme` stays `light` and `dark`, so native controls follow the theme.
- The theme follows the system: the dark values are in `@media (prefers-color-scheme: dark)`, and `@custom-variant dark` uses the same media query instead of the `.dark` class.
- Amethyst is for the main action and the active link. Gold stays only in the logo.
- Each page is a title and a few cards, in a column of at most 768 px.
- The state of something always has an icon and text.

```text
Computer                              Phone
+-----------+---------------------+   +------------------+
| (o) Tha   |  Status             |   | (o) Tha      [->]|
|           |  +---------------+  |   +------------------+
| > Status  |  | Database   ok |  |   | Status           |
|   Board   |  | API key    ok |  |   | +--------------+ |
|   Settings|  +---------------+  |   | | Database  ok | |
|   History |                     |   | +--------------+ |
|   Usage   |                     |   +------------------+
|           |                     |   | o  o  o  o  o    |
| Sign out  |                     |   +------------------+
+-----------+---------------------+
```

## Files

All in `server/web/`. `app.ts` and `style.css` are deleted and `index.html` is replaced in task 1: Vite needs the same path, so the two pages cannot live together. Today's page stays available from an image built from `main`.

| File | Content |
|---|---|
| `index.html` | `lang="en"`, the `no-referrer` meta tag, title "Tha", icon `/logo.svg`, `<div id="root">` |
| `public/logo.svg` | the logo, moved from `logo.svg` |
| `vite.config.ts` | React and Tailwind plugins, `@` alias, `build.assetsInlineLimit: 0`, proxy for `npm run dev` |
| `tsconfig.json`, `tsconfig.app.json`, `tsconfig.node.json` | strict, `@/*` in `paths` without `baseUrl`; tests are left out of the app one |
| `components.json` | shadcn configuration, style `base-nova` |
| `src/index.css` | theme, defined once |
| `src/main.tsx` | starts the page, with the list of addresses |
| `src/App.tsx` | loading, sign-in or app; navigation around the open page (`<Outlet />`) |
| `src/lib/api.ts` | the client only: `api.get()`, `api.post()`, `api.put()`, `api.del()`, `ApiFailure`, `errorText()` and its texts |
| `src/lib/auth.ts` | `signIn`, `signOut` |
| `src/lib/status.ts` | type `Status`; `getStatus` |
| `src/lib/boards.ts` | types `Board`, `BoardLive`, `Command`; `getBoards`, `pairBoard`, `removeBoard`, `sendCommand`, `sendMessage` |
| `src/lib/settings.ts` | types `Settings`, `Preset`, `City` and the others of the form; `getSettings`, `saveSettings`, `testConnection`, `listModels`, `searchCities` |
| `src/lib/history.ts` | types `Turn`, `History`, `Device`; `getDevices`, `getHistory` |
| `src/lib/usage.ts` | types `Usage`, `UsageRow`; `getUsage` |
| `src/lib/settings-form.ts` | rules of the settings form, with no calls: see task 2 |
| `src/lib/format.ts` | dates, numbers, cost, Wi-Fi, timer |
| `src/lib/*.test.ts` | tests of `settings-form.ts` and `format.ts` |
| `src/components/ui/` | generated by shadcn: `button`, `input`, `label`, `native-select`, `slider`, `field`, `separator`, `alert-dialog`, `dialog`, `popover`, `card`, `skeleton` |
| `src/components/` | `nav.tsx`, `message.tsx` (icon and text), `snackbar.tsx`, `confirm.tsx`, `info.tsx`, `turn.tsx` (used by Board and History), `skeletons.tsx` (first load of each page), `loading-button.tsx` |
| `src/pages/` | `login.tsx`, `status.tsx`, `board.tsx`, `history.tsx`, `usage.tsx` |
| `src/pages/settings/` | `index.tsx` (page, save, unsaved changes), `section.tsx` (title on the left, fields on the right), `provider.tsx` (provider, address, model, key, connection test), `city.tsx`, `boards.tsx` (pairing and removal) |

Only the files in `src/lib/` call the server: a page uses `getBoards()`, never `api.get('/boards')`. The client adds the `/api` prefix. When the API changes, there is one file to update. They are plain functions that return a promise. Loading and errors stay in the page.

Also: `server/Dockerfile`, `server/process-compose.yml`, `README.md`, `docs/voice-server.md`, `docs/roadmap.md`, the "Files" and framework lines of `docs/plans/step-2-web-page.md`, and "Not decided yet" and "Screens" in the `styles` skill for the new shades. In `server/app/`, only `http_error` in `main.py` changes, with a test in `server/tests/test_api.py`.

## How it works

```mermaid
flowchart TB
    A["App: asks for the status"] -->|401| L["Sign-in"]
    A -->|error| R["Message and Try again"]
    A -->|ok| N["Navigation"]
    L -->|password ok| A
    N -->|"address"| P["Open page, loads its data"]
    P -->|"401 from any call"| L
```

- **Address.** `App` is the parent route, and every page is a child of it. The links are `<NavLink>`, which sets `aria-current="page"` on the open one; Status needs `end`, or it is always active. An unknown address goes to `/` with `<Navigate replace />`. The sign-in page has no address of its own: it takes the place of the page, so after the sign-in the user is where they wanted to go.
- **Direct links.** In `http_error`, a 404 on a `GET` outside `/api`, with no dot in the path, returns `index.html` with status 200.
- **Leaving a page.** The page is removed, so its effects stop, and the Board page stops asking for data. Settings uses `useBlocker` with `isDirty`, and the shared confirm dialog.
- **Expired session.** The client calls one function set by `App` when a call other than sign-in gets a 401. `App` then shows the sign-in page with "Session expired. Sign in again.".
- **Late answers.** Each load ignores its answer if a newer one started, as `ticket()` does today. Board also stops when the browser tab is hidden.
- **Text fields.** React's `onChange` runs at every key, while today's `change` event runs when the field is left or Enter is pressed. The address and the API key load the models only on blur or Enter: otherwise half a key would be sent to the provider.
- **Untrusted data.** Everything from the server is shown as text. `dangerouslySetInnerHTML` is not used.

### Behavior to keep

Each line is a check to do in the browser, against today's page.

**Status**
1. A missing or unreadable key is explained in the "API key" box, with a button that opens Settings. The other pages show no warning about it.
2. After saving or removing a key, Status shows the new state when it is opened, without a reload.
3. Status shows database, key and latest answer, with "Unknown" when the database is down. Refresh loads them again.

**Board**
1. It asks for data every 2 seconds, only while the page is open and the browser tab is visible. The next request starts after the previous one ends.
2. A slider does not move by itself while it is dragged, nor for 4 seconds after. Moving it sends one command, when it is released. Keyboard changes send a command too.
3. The board select appears only with two boards or more. Changing board drops the slider hold.
4. An error of a command or a message is shown only if the same board is still selected.
5. Sending a message empties the field at once; if it fails, the text comes back unless something else was typed.
6. "Tools used" opens a dialog, which stays open with the same content when new data arrives. With no tools there is no button. A repeated message is not announced again by a screen reader.
7. With no board, the page shows "Pair a board in Settings". An error while asking for data disappears when the next request works.
8. Controls are off when the board is not connected, with a line that says why; Send is off while a message is being sent; "Wake up" is off when Tha is awake; "Stop ringing" is on only while it rings.

**Settings**
1. Leaving with unsaved changes asks first, also with the back button. "Stay" keeps what was typed. After a save, nothing is asked.
2. Choosing a provider fills the address and its first model, and loads the list of models. Typing an address changes the provider, or selects "Custom".
3. The chosen model is always in the list. "Other…" shows a field for the name.
4. A typed key is sent to `/api/models` only when the key field is left with a new value or "Refresh list" is pressed, never after a provider change.
5. A new address without a new key shows the warning and asks for confirmation, because the saved key is deleted.
6. The city field searches while the user types, 0.3 seconds after the last key, and shows the results in a list below it. The arrows and Enter, or a click, choose one. A city that was typed but not chosen stops the save, shows the results and moves the focus to the field. Typing drops the answer to a previous search. A search needs 2 to 100 characters, and "No city found." appears when there are no results.
7. Only changed values are sent. The save bar, with Discard and Save, appears at the bottom only when there are unsaved changes or a message. Discard goes back to the saved values.
8. A 422 marks the fields it names; editing a field clears its error.
9. The key field shows dots when a key is in use, and the key never reaches the page.
10. If the first load failed, the page shows the error and "Try again" instead of the form.
11. Plain facts, such as the number of models, are behind the info icon. It opens on hover like a tooltip, and with a tap or the keyboard. It is a popover, because Base UI turns tooltips off on touch screens.
12. While the models load, "Refresh list" shows only a spinner.
13. "Test connection" uses the values in the form, saved or not, and the typed key. A model that is not in the list is a warning, and "No key was sent." is added when it applies.
14. "Remove saved key" appears only if there is one, asks for confirmation, and says that unsaved changes will be lost.

**Boards, in Settings**
1. The code must be 6 digits, spaces ignored. A wrong or expired one has its own message, in place of the hint under the field.
2. After a removal, the focus goes to the "Boards" title. A board that was already removed is not an error.

**History and usage**
1. The device select appears only with two devices or more.
2. "Load older" adds 50 at a time. Changing device while a page loads drops the old answer.
3. Local answers and AI answers keep their label.
4. Days without requests are hidden; unknown prices show "unknown" or "+ unknown"; the remaining requests appear only if known.

**Sign-in and sign-out**
1. A wrong password, too many attempts and a disabled sign-in keep their messages, and the focus goes back to the field.
2. Sign out reloads the page, so no history stays in memory.

**Everywhere**
1. Everything works with the keyboard, with a visible focus. Dialogs give the focus back when closed.
2. `prefers-reduced-motion` turns off the animations.
3. A button is off while its request runs. The first load of a page shows its shape (skeleton), not a text.
4. Success messages appear at the top center for 5 seconds, with a button to close them.
5. Elements with `role="status"` or `role="alert"` are always in the page and only their text changes, or screen readers miss the message.
6. The usage tables scroll with the keyboard and have a name.
7. On a phone, the bottom bar covers neither the content nor the messages, and it respects `safe-area-inset-bottom` (`viewport-fit=cover`).

## Tasks

Work in one worktree, on `feat/react-web-page` from `main`. Each task ends with `npm test` and `npm run build` passing.

1. **Setup.** The old page is replaced here.
   1. Delete `app.ts` and `style.css`, and move `logo.svg` to `public/`.
   2. Write `package.json`, `index.html`, `vite.config.ts`, the three `tsconfig` files, `src/main.tsx` and a `src/index.css` with only `@import "tailwindcss";`. Install with `npm install --save-exact`. The `shadcn` command needs these files.
   3. Run `npx shadcn@4.24.1 init -b base -p nova -y`, then `npx shadcn@4.24.1 add -y` with the components listed above. Remove the `^` it adds to the versions.
   4. Remove Geist from `package.json` and `index.css`. Commit the generated files by themselves.
   5. Put the theme in `index.css` and apply the changes listed in "Look" to the components.
   6. In the `Dockerfile`, the Node stage runs `npm test && npm run build` and no longer copies files by hand. The rest of the image is the same.
   7. In `process-compose.yml`, the `web` process becomes `npm ci && npm run dev`; in local development the page is on port 5173.
   - Scripts: `dev`, `build` (`tsc -b && vite build`), `test` (`node --test "src/**/*.test.ts"`).
   - The proxy sends `/api` to `{ target: 'http://127.0.0.1:8000', changeOrigin: false }`. The short form changes the host, and the server refuses the request with `bad_origin`.
   - Done when: the Docker image builds and shows an empty page with the theme.
2. **Rules.** Move the types, the client, the calls and the rules of `app.ts` to the files of `src/lib/` listed above. The results stay the same, but today some of the rules read the page. In `settings-form.ts` they get their data as arguments:

   ```ts
   type Form = { language: string; speech_language: string; base_url: string; model: string; api_key: string; city: string };
   normalizeUrl(url: string): string
   providerFor(url: string, presets: Preset[]): string
   cityTyped(form: Form, saved: Settings, picked: WeatherCity | null): boolean
   isDirty(form: Form, saved: Settings, picked: WeatherCity | null): boolean
   deletesSavedKey(form: Form, saved: Settings): boolean
   buildUpdate(form: Form, saved: Settings, picked: WeatherCity | null): SettingsUpdate // from saveSettings()
   keyText(source: KeySource, last4: string | null): Message
   modelGroups(chosen: string, recommended: string[], listed: string[]): { extra: string | null; recommended: string[]; others: string[] } // from renderModels()
   ```

   The client keeps one private function with today's `api()`, and exports:

   ```ts
   export const api = {
     get: <T>(path: string) => request<T>('GET', path),
     post: <T = void>(path: string, body?: unknown) => request<T>('POST', path, body),
     put: <T = void>(path: string, body?: unknown) => request<T>('PUT', path, body),
     del: <T = void>(path: string) => request<T>('DELETE', path),
   };
   ```

   - Tests use `node:test`, with no new dependency. Files in `src/lib/` import each other with a relative path and the `.ts` extension, not `@`.
   - `ApiFailure` declares its fields in the class body: Node cannot run `readonly` parameters in the constructor.
   - Done when: every function above, `costText`, `timerText` and `wifiText` have a test.
3. **Frame.** Routes, `http_error` in `main.py` with its test, `App`, `nav`, `login`, `status`, snackbar, confirm dialog. The other pages are created empty, so tasks 4 to 6 do not edit `App`.
   - Done when: sign-in, sign-out, navigation, back button, expired session and an address opened directly work. The server test covers `/board` (the page), `/api/nope` and `/missing.js` (404).
   - **Stop here**: send the user screenshots on computer and phone, light and dark, and wait for approval of the look.
4. **Board.** First write the fake board described below, outside the repository. Done when: the "Board" list above passes with the fake board.
5. **Settings**, with the boards section. Done when: the "Settings" and "Boards" lists pass.
6. **History and Usage.** Done when: their list passes.
7. **Docs.** Update the documents listed in "Files".
8. **Full check**, then PR.

Tasks 4, 5 and 6 touch different files and can run in any order after the approval in task 3.

## Tests

1. `npm test` and `npm run build`.
2. The Docker image and the server tests, as in CI.
3. In the browser, from the Docker image and not from `npm run dev`, because only the server sends the Content Security Policy. Go through every list in "Behavior to keep", with no error and no `securitypolicyviolation` in the console.
4. 1280 px and 375 px, light and dark.
5. On the real board, after the wake word trial: state, sliders, buttons and a message.

### A stack that does not touch the live one

The live server uses ports 8000 and 8001 and the Compose project `server`. Running `docker compose` from another worktree without `-p` **replaces it**, because the folder has the same name. Always use this file, kept out of the repository, and `-p tha-react`:

```yaml
services:
  server:
    ports: !override
      - "127.0.0.1:8100:8000"
volumes:
  models:
    external: true
    name: server_models
```

```bash
docker compose -p tha-react -f docker-compose.yml -f <override file> up -d --build
```

- It needs its own `.env`, never copied from the live one: new test values for `POSTGRES_PASSWORD`, `ADMIN_PASSWORD` and `SECRET_KEY`, then `LLM_BASE_URL=http://127.0.0.1:9999/v1`, `LLM_API_KEY=fake`, `LLM_MODEL=fake-model`. The database is new and empty.
- The provider is `tests/fake_llm.py`, started in the container with `exec -d server python tests/fake_llm.py 9999`.
- The fake board is a small script run in the container, against port 8001. It pairs as `client/test_client.py --pair` does, with the code confirmed in the web page, then repeats `POST /xiaozhi/status` with its token, `device-id` and the body of `StatusIn` in `server/app/boards.py`. It applies the volume and brightness commands it receives and prints the others.
- Today's page, for the comparison: the same file with another `-p` name and port 8200, from a worktree on `main`.
- While writing the page, `process-compose up` is faster, but it takes the place of the live server: do not use it during the wake word trial.
- At the end: `docker compose -p tha-react ... down`, without `-v`. Then remove only the volumes of the test projects, such as `tha-react_pgdata`.

## Risks

| Risk | Answer |
|---|---|
| A small behavior is lost | The lists above, checked one by one against the page of today |
| A component adds a `<style>` tag and loses its look without a clear error | Test 3 listens to `securitypolicyviolation`; add only the components listed |
| `package-lock.json` made on macOS misses the Alpine packages of Vite or Tailwind | The Docker build is already in task 1 |
| More dependencies than today, when `typescript` is the only one | Exact versions; they are used only to build, and the server image gets only static files |
| Step 5 changes the README and the roadmap too | Merge `main` before the PR; the parts are different |
| Step 5 changes the wake word, and the Board page says `Waiting for "Jarvis"` | Keep the text that is in `main` when the PR is opened |

## Out of scope

- Charts in the Usage page. shadcn's `chart` component adds a `<style>` tag, so its colors must come from `index.css`.
- A collapsible sidebar, a theme switch and a new font.
- Changes to the API, HTTPS, users and the two AI levels.
