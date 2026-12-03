# CP-03 代码智能 v1 验收记录

日期：2026-12-03
分支：`mvp/1.0`
范围：Serena / Repomix / ast-grep 接入，LSP 兜底；验收 `CORE_CAPABILITY_GAPS.md` 的“3 个外部仓库定位→改→测闭环”。

## 已交付

### 1. `ast_grep` 原生工具

- `src/spark/tools/astgrep.py` 调用 PATH 上的 `ast-grep`，参数：`pattern` / `lang` / `path` / `max_results`。
- 只在 `sg --version` 包含 `ast-grep` 时才接受 `sg`，避免 Linux 上把 `setgroups` 当成 ast-grep。
- 找不到二进制返回 npm/cargo/brew 安装提示，不静默回退 `grep`。
- 已接入 `ToolRegistry` schema/dispatch、`CODING_TOOL_ALLOWLIST`、`policy.EXECUTE_TOOLS`；non-full-auto 下走审批。

### 2. Serena 精选

- `serena` 进入内置精选，`uvx --native-tls --from git+... serena start-mcp-server --context claude-code --agent-interface tools --project .`。
- 两个关键修正：
  - `--native-tls`：uvx 的 rustls 在部分企业/代理 CA 下报 `UnknownIssuer`，首次安装会直接失败。
  - `--agent-interface tools`：新版 Serena 默认 REPL 接口只暴露 `serena_repl`；不显式指定时，白名单里的 `find_symbol` 等全部落空。
- 真实握手暴露 21 个工具，包括 `find_symbol`、`find_referencing_symbols`、`find_declaration`、`find_implementations`、`get_symbols_overview`、`get_diagnostics_for_file`、`replace_symbol_body`、`rename_symbol`、`replace_content`。
- 只读白名单按真实暴露面重写；旧 `ide-assistant` 上下文的 `read_file` / `list_dir` / `search_for_pattern` 已被 Serena 排除，不再写进白名单。

### 3. Repomix

沿用已有 `repomix` 精选（`npx repomix --mcp`），未改协议。本轮补了真实 CLI 打包验证：

- `repomix 1.19.0` 打包示例仓库 → 1.8KB XML；
- 打包 Spark `src/spark` + `docs/rebuild`：223 个文件、3.9MB XML、3.6s；
- 又用精选原命令 `npx -y repomix --mcp --sandbox` 启动真实 MCP server，暴露 5 个工具；
- `pack_codebase`（compress）→ `read_repomix_output` 端到端通过，outputId 可读回打包内容。

### 4. 测试命令探测补 Go/Rust

`src/spark/tools/gitops.py` 的 `detect_test_command` 增加：

- `go.mod` → `go test ./...`
- `Cargo.toml` → `cargo test`

没有这两个信号时，autopilot 的独立验证会报 “no command”，外部 Go/Rust 仓库永远无法通过验收。

### 5. `spark code-intel` 体检

`src/spark/code_intel.py` + `spark code-intel` 命令把 CP-03 的外部依赖拆成可读检查项：

- `ast-grep` 是否在 PATH；只有 `sg` 时明确提示可能是 Linux `setgroups`，不直接使用；
- `uvx` / `git` 是否满足 Serena 首次安装；
- `repomix` 或 `npx` 是否可用；
- 按 `pyproject.toml` / `package.json` / `go.mod` / `Cargo.toml` / `CMakeLists.txt` 推断项目语言，并检查 `pyright-langserver` / `typescript-language-server` / `gopls` / `rust-analyzer` / `clangd`；
- 始终单独列出 Spark 原生 `find_symbol`（tree-sitter）可用，不把外部 LSP 缺失说成“代码智能完全不可用”。

`--json` 给脚本；`--strict` 在外部深度检索全部不可用时返回非 0。

## 3 个外部仓库闭环

用真实 `spark autopilot`（provider `openai_compat` / `glm-4.5-flash`，`--no-network`）在三个外部仓库各跑一个“新增文件 + 新增测试”任务；均未改既有源码/测试。

| 仓库 | 基线提交 | 任务 | 独立测试 | 轮次 | 结果 |
| --- | --- | --- | --- | --- | --- |
| `github.com/benbjohnson/clock` | `fa525c8` | 新增 `greeting.go` + `greeting_test.go` | `go test ./...` | 2 | passed |
| `github.com/pallets/itsdangerous` | `672971d` | 新增 `src/itsdangerous/greeting.py` + `test_greeting.py` | `python -m pytest -q` | 2 | passed（299 passed） |
| `github.com/sindresorhus/p-limit` | `a8a6fbe` | 新增 `greeting.js` + `greeting.test.js` | `npm run test` | 2 | passed（31 tests） |

三仓库产出均为新文件，基线源码与既有测试零改动；autopilot 记录成本均为 `$0.0000`（当前免费组端点）。

补充 `ast_grep` 真实冒烟（三语言、三仓库）：

```text
py-itsdangerous  python      def $F($$$ARGS)       count=3
ts-plimit        javascript  function $F($$$ARGS)  count=3
go-clock         go          func $F($$$ARGS)      count=3
```

## 跨文件影响面与重命名

在 `benbjohnson/clock`（基线 `fa525c8`）上补一次真实跨文件重构：

- `find_symbol("New", mode="impact", depth=2)` 读出 1 个定义、12 个调用点；
- `spark autopilot` 将 `New` 重命名为 `NewClock`，同步修改 `clock.go`、`clock_test.go`、`README.md` 三处；
- 2 轮通过，`go test ./...` PASS；diff 为 15 insertions / 15 deletions，没有重写无关代码；
- 模型端点过程中出现 429 重试，但最终完成，成本仍为 `$0.0000`。

这证明“跨文件影响面可读 + 工具改代码 + 独立测试回灌”能走通；仍不等于大型架构重构。

## 测试

| 范围 | 结果 |
| --- | --- |
| `test_ast_grep.py` + registry/精选 + tool preset + worktree + turn metrics | **43 passed**（16.17s） |
| `test_code_intel_doctor.py` | **4 passed**（14.05s） |
| `ruff check` 改动文件 | All checks passed |

## 边界（不冒充完成）

- 三个外部仓库的“新增独立文件”任务和一次 `New → NewClock` 跨文件重命名已通过；后者是真实跨文件改动，但仍不是大型架构重构。
- Serena 的 21 工具暴露面已在真实 stdio 握手中确认；但 `find_symbol` 依赖 Serena 自己的 LSP。本机 `pyright` 初始化失败、`gopls` 未安装，**符号查询未在本轮通过**，不把工具暴露当成 LSP 可用。
- Repomix 已验证 CLI 打包（223 文件/3.9MB/3.6s），并用精选原命令跑通 MCP `pack_codebase` → `read_repomix_output`；未做超大仓库/远程仓库的 token 上限压测。
- 本轮没有跑 3 个外部仓库的“修改既有函数 + 跨文件影响面”任务；这是 CP-03 v1.1 的下一层验收。
- 外部仓库克隆与 autopilot 状态在 `/tmp/cp03-repos/`，不属于仓库交付物。
