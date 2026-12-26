---
name: clear-description
description: >-
  Write clear, compact pull request descriptions with Mermaid diagrams, in a
  fixed set of sections: purpose, what it touches, idea and implementation,
  risks, things to check, screenshots. Keeps the "Things to check" list and
  screenshots up to date as checks are done. Use when opening a PR, rewriting
  a PR description, or after verifying a step of a PR ("update the PR
  description", "describe this PR").
---

# Clear PR description

Goal: a reviewer who does not know the code understands the PR in two minutes. English, short sentences, no filler. Diagrams over paragraphs.

## Template

Keep these sections, in this order. Drop a section only where noted.

````markdown
## Purpose
<One or two sentences: the problem and what this PR does about it. Link the plan, for example `docs/plans/step-1-voice-server.md`, and add "Merge #N first" if it is stacked.>

## What it touches
- `server/...`: <one line>
- `firmware/...`: <one line>
- `docs/...`: <only if any>
- Database: <new table or column, or none>
- Config: <new variables or settings, by name, or none>
- Dependencies: <new ones with a reason, or none>

## Idea and implementation
<The design in a few lines, then the diagrams.>

<Why this way, only if not obvious.>

## Risks
- <What could break, who is affected, and the mitigation or rollback in the same bullet. "None known" only if you checked.>

## Things to check
- [x] <verified item>: <result in a few words>
- [ ] <not verified yet, and how to check it>

## Screenshots
<Drop this section when the PR has no visible change.>
````

## Rules per section

- **Purpose:** the why, not the file list.
- **What it touches:** one bullet per area, path in backticks, a few words each.
- **Idea and implementation:**
  - One to three diagrams, each with at most about 10 nodes. A small documentation PR needs none.
  - Pick the one that fits: `flowchart TB` for flow or architecture, `sequenceDiagram` for messages between board, server and provider, `stateDiagram-v2` for Tha's states, `erDiagram` for tables.
  - Quote node text that has spaces or symbols: `A["WebSocket /xiaozhi/v1/"]`. No custom colors, so it works in light and dark mode.
  - Under each diagram at most 3 lines: the key decision and why.
  - Explain a term the first time if a reader may not know it, for example MCP or VAD.
- **Risks:** concrete, for example a key sent to the wrong provider, the board stuck in a state, slower answers, a reached request limit.
- **Things to check:** write what and how, so the reviewer can do it. Say plainly what was tried only with a fake model or without the board.

## Keep "Things to check" up to date

Whenever you verify an item (tests, build, test client, browser, board):

1. Read the current body, because the reviewer may have changed it: `gh pr view <n> --json body --jq .body > body.md`, in a temporary folder.
2. Edit the list:
   - passed: `- [x] <item>: <result in a few words>`
   - failed: keep `- [ ]` and add `FAILED: <first error line>`
   - new thing to check: add `- [ ] ...`
3. Publish: `gh pr edit <n> --body-file body.md`.

Do it right after each check, not once at the end.

## Screenshots

- Real screens, not mock-ups. Web page: desktop and phone width, light and dark theme. Board: a photo or a capture of the display.
- The repository is public: no keys, home data or private conversations in the picture.

## Before publishing

1. Every section present, in order.
2. The diagrams render: look at the PR page, not only at the source.
3. Every item in "Things to check" is `[x]` with its result or `[ ]` with how to check it.
4. No secrets, home address, coordinates or local IPs.
5. No "Generated with" text.
