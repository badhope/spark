# Spark 1.1.1 验收记录

日期：2026-12-03
分支：`mvp/1.0`
范围：修正 `spark web` / `spark desktop` 的默认工作区，避免 Agent 把自己的源码当项目；用独立项目重跑真实 Provider E2E。

## 1. 问题与修正

1.1.0 的验收从 Spark 源码仓库根目录启动 `spark web`，`--workdir` 默认 `.`，因此 `list_dir` 列出的是 `src/`、`web/`、`tests/` 等 Spark 自己的代码。这不符合“Agent 在用户项目里工作”的产品语义。

1.1.1 修正：

- `spark web` / `spark desktop` 省略 `--workdir` 时，先识别当前目录是否为 Spark 源码仓库（`pyproject.toml` 的 `project.name == "spark-agent"` 且存在 `src/spark`）。
- 是源码仓库则切到 `~/SparkProjects`，并打印原因；普通用户项目目录仍用当前目录。
- 显式 `--workdir` 与 `SPARK_WORKDIR` 优先级最高，开发 Spark 本身时可显式 `--workdir .`。
- 同一逻辑接入 `spark desktop` 与 `spark-desktop` 入口。
- 顺带修后台任务持久化竞态：极快的命令可能在任务行 `INSERT` 之前完成并 `UPDATE`，导致重启后看到空输出；先插入再启动读取线程。

## 2. 独立验收工作区

```text
/home/user/SparkProjects/
├── README.md
└── notes-app/
    ├── README.md
    ├── pyproject.toml
    ├── src/notes_cli/{__init__,cli,store}.py
    └── tests/test_store.py
```

从源码目录启动、不传 `--workdir` 时，启动日志输出：

```text
✦ 当前目录是 Spark 源码；为避免 Agent 修改自己的代码，工作区已切到 /home/user/SparkProjects。要修改 Spark 本身，请显式传 --workdir .
✦ Spark Web  →  http://127.0.0.1:8126
```

`/api/status` 返回 `workdir=/home/user/SparkProjects`，不再是 Spark 仓库根目录。

## 3. 真实 Provider 回合

- 端点：外部公网 OpenAI 兼容端点（匿名免密，仅验收）。
- 模型：`free-ai`。
- 回合：`list_dir notes-app` → 工具完成 → 最终回答。
- 浏览器记录：**13.8s**，最终回答为“这是一个 Python 笔记 CLI 应用，提供增、删、列笔记的本地存储功能。”
- 截图：
  - `docs/mvp/screenshots/desktop-real-external-1.1.1.png`（1440×900）
  - `docs/mvp/screenshots/mobile-real-external-1.1.1.png`（390×844）

## 4. 自动化

工作区默认逻辑：

```bash
.venv/bin/python -m pytest -q tests/test_workdir_defaults.py
# 4 passed
```

真实 Provider Web E2E（8126 使用独立工作区）：

```bash
SPARK_REAL_BASE=http://127.0.0.1:8126 \
  .venv/bin/python -m pytest -q tests/test_real_provider_smoke.py
# 2 passed
```

核心回归：

```bash
.venv/bin/python -m pytest -q \
  tests/test_version_consistency.py tests/test_config_provenance.py \
  tests/test_product_positioning.py tests/test_frontend_invariants.py \
  tests/test_p0_fixes.py tests/test_mock_demo.py tests/test_approval_and_ssrf.py
# 65 passed
```

全量：

```bash
.venv/bin/python -m pytest -q -n 4 --dist loadfile
# 1,945 passed, 22 skipped, 0 failed
```

前端：

```bash
cd web && npm run check:i18n && npm run build
```

## 5. 版本与产物

- `pyproject.toml`、`web/package.json`、`web/package-lock.json` 与可编辑安装元数据均为 **1.1.1**。
- README 中英文与 CHANGELOG 已同步到 1.1.1，`docs/rebuild/STATUS.md` 顶部为 1.1.1。
- 1.1.0 的历史验收记录保留，并在顶部标注工作区问题与 1.1.1 链接。

## 6. 边界

- 本次真实验收仍是公开匿名端点，不代表商业账号的配额、计费与区域网络。
- `~/SparkProjects` 只是“从源码目录启动时的默认工作区”，不是新的沙箱边界；显式 `--workdir` 仍决定实际可访问范围。
- 原生协议预设（Anthropic/OpenAI/Gemini/Azure/Bedrock）未接真实 Key 做 E2E。
