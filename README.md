> **English** | [中文](README_zh.md)

<p align="center">
  <a href="https://github.com/badhope/spark/releases"><img src="brand/hero-en.webp" alt="Spark — a browser-native, self-hostable AI coding application" width="100%"></a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/version-1.5.40-ff7a1a?style=flat-square" alt="version">
  <img src="https://img.shields.io/badge/python-3.11.5%2B-3776ab?style=flat-square" alt="python">
  <img src="https://img.shields.io/badge/license-Noncommercial-17130f?style=flat-square" alt="license">
</p>

<p align="center"><strong>Conversation first. Global auto-approve by default, with the guardrails still on.</strong></p>

Spark 1.5 is a browser-native, self-hostable AI coding application: the same agent runs in the Web workbench, CLI/TUI, desktop shell, IDE bridges and ACP/A2A endpoints. It can read and write code, run commands and tests, inspect diffs, roll a turn back, connect MCP servers, load Skills and prompts, use project memory and knowledge, generate or edit images, and continue from a phone through a paired device token.

Model access stays OpenAI-compatible: use a hosted endpoint, a domestic provider, a local model or the explicit Mock demo. Answers are honest about which model is answering.

Auto-approve is not a free pass: deny rules, protected paths and the sandbox still block dangerous actions. Turn the global switch off when you want per-action approval.

## Quickstart

```bash
uv sync --python 3.12
uv run spark init          # one OpenAI-compatible endpoint + model
uv run spark web           # local UI on 127.0.0.1
```

When you launch from Spark's own source checkout, the workspace automatically switches to `~/SparkProjects`; pass `--workdir .` only when you intend to develop Spark itself.

## Account mode for public deployments

Set `SPARK_AUTH_ENABLED=1` and bootstrap the first administrator with `SPARK_ADMIN_USER` + `SPARK_ADMIN_PASSWORD`. On first start Spark creates the account in `SPARK_HOME/auth.db`; later password changes in `.env` do not reset an existing account. There is no self-service registration: an administrator creates, disables and resets accounts in **Profile → Accounts**.

`admin` keeps the full workbench (files, shell, browser, settings, queue, MCP, Skills, accounts). `member` gets a chat-only surface: the backend denies every admin endpoint by default, exposes no tool schemas, strips the server workdir from status/history and never attaches project instructions, MCP servers or long-term memory. Sessions are owner-scoped; a member cannot list, open, stream, fork or delete an administrator's session.

See [docs/mvp/VERIFICATION-ACCOUNTS.md](docs/mvp/VERIFICATION-ACCOUNTS.md) for the role matrix, threat checks and deployment evidence.

## Remote access without sharing the admin password

From **Settings → System → Remote access**, generate a one-time link and QR code. Opening the link on a phone lands on `#pair=<6-digit code>`; the code is exchanged for a 7-day device token and removed from the URL. A device token can chat, approve, cancel, switch sessions and read files; settings, plugins, PTY and pairing management stay local by default. Revoke a device or stop all remote access at any time. See [docs/REMOTE.md](docs/REMOTE.md) for the lease, audit and `device_admin` boundaries.

Self-hosted deployment is supported; see [docs/DEPLOY_OPS.md](docs/DEPLOY_OPS.md). Account mode is optional: a loopback-only single-user setup does not require an account.

No key yet? Use the explicit Mock demo, which never pretends to be a real model:

```bash
uv run spark web --provider mock --model mock --workdir ~/SparkProjects
# type: create file report.md
# global auto-approve is on: the file is written without an approval card
# want the card? Settings -> Agent -> turn off “Global auto-approve”, then try again
```

## Development and tests

The full test suite needs the control-plane, office-export and platform extras, plus the built-in browser:

```bash
uv sync --python 3.12 --extra dev --extra enterprise --extra office --extra platform
uv run playwright install chromium
uv run pytest -q
```

`playwright` lives in the `browser` extra; a plain `uv sync` does not install it. When the browser is missing, the panel shows an install hint instead of pretending a page opened.

## Real provider, not a demo

The chat path is exercised end to end against an external OpenAI-compatible endpoint: the model streams text, calls `list_dir`, receives the tool result, and renders the final answer. Mock remains only the offline demo.

<p align="center">
  <img src="docs/mvp/screenshots/desktop-real-external-1.1.1.png" alt="Real provider: streamed text and a completed list_dir tool call" width="76%">
</p>

<p align="center">
  <img src="docs/mvp/screenshots/mobile-real-external-1.1.1.png" alt="Real provider on a 390x844 viewport" width="30%">
</p>

## Built-in terminal, real PTY

The workbench has a real shell tab, not a command log. The browser streams PTY bytes over SSE, forwards keystrokes and resizes, and the backend confines the shell to the session workspace. Closing the tab ends the shell; reopening starts a new one.

<p align="center">
  <img src="docs/mvp/screenshots/desktop-terminal-1.2.0.png" alt="Desktop: built-in terminal running a real command" width="76%">
</p>

<p align="center">
  <img src="docs/mvp/screenshots/mobile-terminal-1.2.0.png" alt="Mobile: full-screen terminal at 390x844" width="30%">
</p>

## Built-in browser, one page shared with the agent

One workbench tab is a live Playwright viewport, not a static screenshot. Agent tools and the panel drive the same page: the omnibox opens a URL or turns a bare phrase into a search; back, forward, reload, click-by-screenshot-coordinate, typed text into the focused page and Enter all go through the backend. Frames are polled by revision, so an unchanged page is not downloaded twice.

If the browser fails to start (Playwright missing or a bad CDP setting), the panel shows an install hint and Retry; `/api/browser/close` closes the old worker first, so a config fix does not require restarting Spark. Desktop, the mobile header, the tools menu and the command palette all open it.

<p align="center">
  <img src="docs/mvp/screenshots/desktop-browser-1.3.0.png" alt="Desktop: web tab with a real page, click and typing both echoed" width="76%">
</p>

<p align="center">
  <img src="docs/mvp/screenshots/mobile-browser-1.3.0.png" alt="Mobile: full-screen web viewport at 390x844" width="30%">
</p>

## MCP servers, back as a real settings slice

The Settings → System → MCP page lists configured servers, shows which ones actually started and how many tools each exposes, and keeps the startup error text when one fails. Add a server manually (stdio command/args, or a remote URL with headers/timeout), or browse the MCP Registry: official registry results, Glama score, China availability, and an offline fallback. One click pre-fills the form; saving restarts the existing `McpBridge`.

Tool allowlists use space-separated globs. Empty keeps the compatible "expose everything" behavior; readonly tools still skip write approval. Secrets in env vars and HTTP headers are shown as `[REDACTED]` and only restored when the command or URL is unchanged.

<p align="center">
  <img src="docs/mvp/screenshots/desktop-mcp-1.4.0.png" alt="Desktop: MCP servers page with connected status" width="76%">
</p>

<p align="center">
  <img src="docs/mvp/screenshots/mobile-mcp-1.4.0.png" alt="Mobile: MCP servers page at 390x844" width="30%">
</p>

## What 1.5 does

- **Browser-native workbench.** Sessions, files, diffs, a real terminal and a live browser share one interface; 390×844 and 1440×900 are both first-class layouts.
- **One agent, several entry points.** The same backend serves Web, CLI/TUI, desktop shell, IDE bridges and ACP/A2A; tools and approvals are not forked per frontend.
- **Global auto-approve by default.** Writes and commands run immediately; deny rules, protected paths and the sandbox still apply. One switch brings per-action approval back.
- **Every turn can be rolled back.** Checkpoints restore files and conversation together; interrupted turns can be recovered after a restart.
- **Accounts and devices.** `admin` keeps the full workbench; `member` gets a chat-only surface. Remote devices use one-time pairing codes and scoped device tokens instead of the admin password.
- **MCP + Skills + prompts + plugins.** Extend the agent without forking the core; MCP tools use `mcp__server__tool`, plugin tools use a validated manifest and subprocess boundary.
- **Project memory and knowledge.** Long-term memory, a per-project knowledge base, full-text session search and budgeted context compaction.
- **Images in the conversation.** `generate_image` and `edit_image` use the OpenAI-compatible image APIs; outputs land under `.spark/images` and render in the tool card.
- **Model choice is a configuration, not a code path.** 18 provider presets plus any OpenAI-compatible endpoint; model profiles, reasoning effort, fallback and a local model catalog share one loop.
- **Observable and bounded.** Approval/sandbox/checkpoint/OTel trace and metrics, cost ledger, queue, replay, turn budgets and loop guards are first-class parts of the runtime.

<p align="center">
  <img src="docs/mvp/screenshots/desktop-cleanup-1.0.8.png" alt="Global auto-approve: write_file completes without a prompt" width="76%">
</p>

<p align="center"><sub>Desktop: a write task runs immediately; the workbench still records the change.</sub></p>

## Auto by default, not unbounded

<p align="center">
  <img src="docs/mvp/screenshots/desktop-agent-1.0.8.png" alt="Global auto-approve switch in Agent settings" width="76%">
</p>

“Global auto-approve” is the only execution-permission switch on the Agent page. On, every tool call runs directly. Off, writes and commands go back to per-action approval. The approval card has not disappeared; it is just no longer on the default path.

The real boundaries remain: deny rules, protected paths, and the sandbox. Auto-approve does not bypass them.

<p align="center">
  <img src="docs/mvp/screenshots/mobile-cleanup-1.0.8.png" alt="Mobile session with an auto-executed tool result" width="30%">
</p>

## Current boundaries

Spark 1.5 is broader than the 1.4 MVP, but it does not claim every integration is finished:

- The real provider path is verified end to end against an OpenAI-compatible endpoint: streaming, tool call and final answer. Commercial accounts with quota, billing and regional networking still need a separate acceptance run.
- UI regression is currently Chromium/Edge first. Firefox/Safari gates and physical-phone testing remain open.
- The browser panel is a single-page viewport; multi-tab management, download management, DevTools and record/replay are not part of this release.
- Remote devices are scoped credentials, not full account SSO. `device_admin` is a time-boxed grant; shell, PTY and pairing management stay local.
- The project keeps a modular-monolith runtime (`core/graph` as the single control-flow source, `domain`/`ports` for boundaries). It does not carry a second, unwired application-service layer.
- Desktop/mobile native wrappers and multi-tenant cloud isolation are product tracks, not completed claims.

## Versioning

- `1.0.x` — patch: remove dead surfaces, tighten the MVP, fix behavior.
- `1.2.0` — minor: the built-in terminal returns as a complete slice.
- `1.3.0` — minor: the built-in browser returns as a complete slice.
- `1.4.0` — minor: MCP server management and registry add return as a complete slice.
- `1.5.x` — minor: accounts, remote pairing, image generation/editing, keyring-managed keys, model presets and the LangGraph control-flow consolidation.
- `2.0.0` — major: replace a layer or a product surface.

See [`docs/rebuild/VERSIONING.md`](docs/rebuild/VERSIONING.md) and [`docs/FEATURES.md`](docs/FEATURES.md). Verification: [`docs/mvp/VERIFICATION-1.5.40.md`](docs/mvp/VERIFICATION-1.5.40.md).

## Safety and license

Writes are sandboxed, protected paths stay protected, a failed turn can be rolled back, and auto-approve still respects deny rules. Source-available under the **PolyForm Noncommercial License 1.0.0**; commercial use needs a separate license — see [`COMMERCIAL-LICENSE.md`](COMMERCIAL-LICENSE.md) and [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
