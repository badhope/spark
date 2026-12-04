> **English** | [中文](README_zh.md)

<p align="center">
  <a href="https://github.com/badhope/spark/releases/tag/v1.4.0"><img src="brand/hero-en.webp" alt="Spark — a local agent you can stop, roll back and let run" width="100%"></a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/version-1.4.0-ff7a1a?style=flat-square" alt="version">
  <img src="https://img.shields.io/badge/python-3.11.5%2B-3776ab?style=flat-square" alt="python">
  <img src="https://img.shields.io/badge/license-Noncommercial-17130f?style=flat-square" alt="license">
</p>

<p align="center"><strong>Conversation first. Global auto-approve by default, with the guardrails still on.</strong></p>

Spark 1.4 is a deliberately small, complete local agent MVP: talk to it, let it read and write code, let tool calls run without a prompt, inspect the diff, roll back a turn, connect MCP servers, and continue on phone or desktop. Everything runs against the workspace you choose; answers are honest about which model is answering.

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

The fourth workbench tab is a live Playwright viewport, not a static screenshot. Agent tools and the panel drive the same page: the omnibox opens a URL or turns a bare phrase into a search; back, forward, reload, click-by-screenshot-coordinate, typed text into the focused page and Enter all go through the backend. Frames are polled by revision, so an unchanged page is not downloaded twice.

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

## What 1.4 does

- **Conversation is the first interface.** Sessions are created, switched and restored after refresh.
- **Files, changes, a real terminal and a live browser share one workbench.** Browse the workspace, preview a file, read the diff, run a command in the PTY, or operate a Playwright page.
- **Global auto-approve is the default.** Writes and commands run immediately; deny rules, protected paths and the sandbox still apply. One switch in Settings brings per-action approval back.
- **Every turn can be rolled back.** Checkpoints restore files and conversation together.
- **Phone and desktop share one loop.** 390×844 and 1440×900 are both first-class layouts.
- **One model endpoint.** Provider preset, Base URL, model, API key or env var, reasoning effort, test connection.
- **Context is tunable.** Auto-compact threshold, context budget, kept messages, history and fragment limits.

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

## What 1.4 is not yet

1.0 removed the old 0.x surface instead of carrying it half-working. Execution graph, MCP marketplace, Skills, Prompts, plugins, memory, knowledge base, Wiki, automations, queue/cost panels, turn replay, multi-model profiles and remote pairing are **not in this release**. They will come back as complete slices in later minor versions, behind their own tests and acceptance.

Current gaps:

- The real provider path is verified against a public keyless OpenAI-compatible endpoint: streaming, tool call and final answer. A commercial account with quota, billing and regional network is still a separate acceptance run.
- The built-in terminal and browser are verified on desktop and a 390×844 viewport, not on physical phones. Terminal commands run without per-action approval by design; the shell cwd is still confined to the workspace.
- The browser panel is a single-page viewport only; tabs, download management, DevTools and record/replay are out of scope here.
- No server deployment in this release.

## Versioning

- `1.0.x` — patch: remove dead surfaces, tighten MVP, fix behavior.
- `1.2.0` — minor: the built-in terminal returns as a complete slice.
- `1.3.0` — minor: the built-in browser returns as a complete slice.
- `1.4.0` — minor: MCP server management and registry add return as a complete slice.
- `2.0.0` — major: replace a layer or a product surface.

See [`docs/rebuild/VERSIONING.md`](docs/rebuild/VERSIONING.md) and [`docs/mvp/SCOPE.md`](docs/mvp/SCOPE.md). Verification: [`docs/mvp/VERIFICATION-1.4.0.md`](docs/mvp/VERIFICATION-1.4.0.md).

## Safety and license

Writes are sandboxed, protected paths stay protected, a failed turn can be rolled back, and auto-approve still respects deny rules. Source-available under the **PolyForm Noncommercial License 1.0.0**; commercial use needs a separate license — see [`COMMERCIAL-LICENSE.md`](COMMERCIAL-LICENSE.md) and [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
