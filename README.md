> **English** | [中文](README_zh.md)

<p align="center">
  <a href="https://github.com/badhope/spark/releases/tag/v1.0.6"><img src="brand/hero-en.webp" alt="Spark — a local agent you can approve, stop and roll back" width="100%"></a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/version-1.0.6-ff7a1a?style=flat-square" alt="version">
  <img src="https://img.shields.io/badge/python-3.11.5%2B-3776ab?style=flat-square" alt="python">
  <img src="https://img.shields.io/badge/license-Noncommercial-17130f?style=flat-square" alt="license">
</p>

<p align="center"><strong>Conversation first. Files, changes and approvals where they matter. One local agent loop.</strong></p>

Spark 1.0 is a deliberately small, complete local agent MVP: talk to it, let it read and write code, approve risky writes, inspect the diff, roll back a turn, and continue on phone or desktop. Everything runs against the workspace you choose; answers are honest about which model is answering.

## Quickstart

```bash
uv sync --python 3.12
uv run spark init          # one OpenAI-compatible endpoint + model
uv run spark web           # local UI on 127.0.0.1
```

No key yet? Use the explicit Mock demo, which never pretends to be a real model:

```bash
uv run spark web --provider mock --model mock --workdir .
# type: create file report.md
# an approval card appears; allow it and the file is written
```

## What 1.0 does

- **Conversation is the first interface.** Sessions are created, switched and restored after refresh.
- **Files / changes are the only workbench.** Browse the workspace, preview a file, read the diff.
- **Writes go through approval.** Risky calls show a card with target, impact and diff; allow once, allow always, or deny.
- **Every turn can be rolled back.** Checkpoints restore files and conversation together.
- **Phone and desktop share one loop.** 390×844 and 1440×900 are both first-class layouts.
- **One model endpoint.** Provider preset, Base URL, model, API key or env var, reasoning effort, test connection.
- **Context is tunable.** Auto-compact threshold, context budget, kept messages, history and fragment limits.

<p align="center">
  <img src="docs/mvp/screenshots/desktop-chat.png" alt="Desktop conversation and workbench" width="76%">
</p>

<p align="center"><sub>Desktop: session sidebar, one timeline, files/changes workbench.</sub></p>

## Approval is the product boundary

<p align="center">
  <img src="docs/mvp/screenshots/desktop-approval-1.0.5.png" alt="Write-file approval card with risk, path and diff" width="76%">
</p>

A write does not happen because the model said so. It happens because the card showed the target and diff, and a human allowed it. On phone the same card becomes a bottom sheet.

<p align="center">
  <img src="docs/mvp/screenshots/mobile-approval-1.0.5.png" alt="Mobile approval bottom sheet" width="32%">
</p>

## What 1.0 is not yet

1.0 removed the old 0.x surface instead of carrying it half-working. Browser automation, terminal, execution graph, MCP marketplace, Skills, Prompts, plugins, memory, knowledge base, Wiki, automations, queue/cost panels, turn replay, multi-model profiles and remote pairing are **not in this release**. They will come back as complete slices in later minor versions, behind their own tests and acceptance.

Current gaps:

- Real provider connection is not verified in this repo; the shipped demo uses Mock.
- The browser approval flow is verified on desktop and 390×844 viewport, not on physical phones.
- No server deployment in this release.

## Versioning

- `1.0.x` — patch: remove dead surfaces, tighten MVP, fix behavior.
- `1.1.0` — minor: one complete capability slice returns (real provider E2E + write/approval first).
- `2.0.0` — major: replace a layer or a product surface.

See [`docs/rebuild/VERSIONING.md`](docs/rebuild/VERSIONING.md) and [`docs/mvp/SCOPE.md`](docs/mvp/SCOPE.md). Verification: [`docs/mvp/VERIFICATION-1.0.5.md`](docs/mvp/VERIFICATION-1.0.5.md).

## Safety and license

Writes are sandboxed, risky calls need approval, protected paths stay protected, and a failed turn can be rolled back. Source-available under the **PolyForm Noncommercial License 1.0.0**; commercial use needs a separate license — see [`COMMERCIAL-LICENSE.md`](COMMERCIAL-LICENSE.md) and [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
