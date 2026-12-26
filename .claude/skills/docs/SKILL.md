---
name: docs
description: >-
  How to write ThAssistant documentation: the README, plans in docs/plans/, Mermaid
  diagrams, setup instructions and pull request descriptions. Use whenever you
  create or edit a Markdown file, open or update a PR, finish a roadmap step,
  or change something the docs describe (a command, port, environment variable,
  tool, protocol message or feature), even if the user does not mention docs.
---

# Documentation

Docs are in English, with short sentences and no filler. Quote text that Tha says or shows to the user as it is, in its own language.

## Say what is true today

The project is built in roadmap steps, so docs can easily promise things that do not exist yet.

- Describe unbuilt features as planned. Tick a roadmap step only when it is merged and was tested for real.
- Add a command only after running it. Copy ports, variables and paths from the code, not from the plan.
- When a change makes a doc wrong, fix the doc in the same PR.
- For facts that change (provider limits, prices, model names), link the official page instead of copying the number.

## Where things go

| Content | Place |
|---|---|
| What Tha is, features, setup, roadmap | `README.md` |
| The goal, every step with its result, status and open questions | `docs/roadmap.md` |
| Plan for a roadmap step | `docs/plans/step-<N>-<name>.md` |
| How a finished part works, for someone new to it | `docs/<part>.md`, for example `docs/voice-server.md` |
| Images used by the docs | `docs/assets/` |
| Every environment variable, without values that are secret | `.env.example`, next to the code that reads it |
| Rules for working on the project | `.claude/skills/` |

Keep each fact in one place and link to it from the others.

## README

Keep this order: centered header (logo, name, tagline, badges, links), status note, features, Tha's face, how it works, tech stack, hardware, setup, roadmap, credits.

- Features and face states are tables: emoji, bold name, one-line description.
- Badges only for the main technologies. Show a version only if the project requires it.
- Remove the "Early development" note when a user can install and run Tha by following the README.
- Colors and the logo: see the `styles` skill.

## Plans

A plan has: goal in one sentence, decisions with their reason, files, flow, errors, tasks, tests, out of scope. If a decision changes during the work, update the plan, so the next step does not start from an old one.

## Diagrams

Use Mermaid for flows and architecture, at most about 10 nodes, with no custom colors so it works in light and dark mode. Prefer `flowchart TB`: GitHub places its zoom controls over the right side of wide diagrams and hides the nodes there.

## Pull request descriptions

Use the `clear-description` skill: it has the template and the rules. After new commits, update the description if it is no longer accurate.

## Before you finish

1. Open the page on GitHub and check that images, tables, diagrams and anchor links work.
2. Check that external links respond.
3. If an image still looks old, open the README at the commit SHA: GitHub caches images on branch pages.
4. The repository is public. Leave out keys, tokens, home addresses, coordinates, local IPs and details of the home network.
