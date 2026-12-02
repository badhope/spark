# 第三方依赖许可证核查

> 核查日期：2026-12-03。范围：`pyproject.toml`、`web/package.json`、`services/gateway` 的直接依赖。
> 结论按“默认运行路径 / 可选路径 / 构建工具”区分，不能把可选依赖的许可证混进核心发行物。

## 判定口径

| 标记 | 含义 | 商用结论 |
|---|---|---|
| OK | MIT / Apache-2.0 / BSD / ISC / Unlicense 等宽松许可 | 可直接商用，保留版权与许可证声明 |
| 条件 | MPL-2.0 / LGPL-3.0 等弱 copyleft | 可商用，但修改该库或分发方式会触发义务，发布前法务复核 |
| 构建工具 | 只用于构建，不进入运行时 | 可商用，但发行物不得夹带其运行时 |
| 移除 | GPL / AGPL / 许可证不明 | 不进入默认安装或商业发行物 |

本项目自身不是 MIT：项目代码采用 **PolyForm Noncommercial 1.0.0**，商用需单独授权。第三方依赖仍遵循其上游许可证，不会因为本项目许可证而变成非商业许可。

## Python 直接依赖

| 依赖 | 版本约束 | 许可证 | 商用判定 | 用途 / 备注 |
|---|---|---|---|---|
| agent-client-protocol | >=1.0,<1.1 | Apache-2.0 | OK | ACP 协议 |
| chromadb | >=1.0 | Apache-2.0 | OK | 向量库 |
| instructor | >=1.4,<2.0 | MIT | OK | 结构化输出 |
| litellm | >=1.110.1,<2.0 | MIT | OK | 模型路由 |
| llama-index-core | >=0.14.26,<1.0 | MIT | OK | RAG/索引 |
| llama-index-llms-openai-like | >=0.9,<1.0 | MIT | OK | 兼容端点 |
| httpx | >=0.27,<1.0 | BSD-3-Clause | OK | HTTP 客户端 |
| langgraph | >=1.2.22,<2.0 | MIT | OK | Agent 图 |
| langgraph-checkpoint-sqlite | >=3.1.1,<4.0 | MIT | OK | 检查点 |
| aiosqlite | >=0.20,<0.23 | MIT | OK | 异步 SQLite |
| croniter | >=7.0,<8.0 | MIT | OK | cron 计算 |
| mcp | >=1.0,<2.0 | MIT | OK | MCP SDK |
| nbformat | >=5.10,<6.0 | BSD-3-Clause | OK | Notebook |
| pydantic | >=2.14.3,<3.0 | MIT | OK | 数据模型 |
| pydantic-settings | >=2.16.3,<3.0 | MIT | OK | 配置 |
| packaging | >=23,<27 | Apache-2.0 OR BSD-2-Clause | OK | 版本解析 |
| qrcode | >=8.0,<9.0 | BSD | OK | 配对二维码 |
| pywebpush | >=2.5,<3.0 | MPL-2.0 | 条件 | Web Push；未修改该库则文件级 copyleft 不扩散 |
| filelock | >=4.2.1,<5 | MIT | OK | 文件锁 |
| textual | >=0.80,<1.0 | MIT | OK | TUI |
| tomlkit | >=0.13,<1.0 | MIT | OK | TOML |
| tree-sitter | >=0.26.1,<0.27 | MIT | OK | 语法树 |
| tree-sitter-javascript | >=0.23,<0.26 | MIT | OK | JS 语法 |
| tree-sitter-python | >=0.23,<0.26 | MIT | OK | Python 语法 |
| tree-sitter-typescript | >=0.23,<0.24 | MIT | OK | TS 语法 |
| typer | >=0.29.1,<1.0 | MIT | OK | CLI |
| tree-sitter-go | >=0.23,<0.26 | MIT | OK | Go 语法 |
| tree-sitter-rust | >=0.23,<0.26 | MIT | OK | Rust 语法 |
| playwright | >=1.65.2 | Apache-2.0 | OK | 浏览器自动化（可选） |
| llama-cpp-python | >=0.3.37,<0.4 | MIT | OK | 本地模型（可选） |
| pytest | >=8.0 | MIT | OK | 测试 |
| pytest-asyncio | >=1.5.0 | Apache-2.0 | OK | 测试 |
| pytest-cov | >=4.1 | MIT | OK | 测试 |
| ruff | >=0.17.5 | MIT | OK | 静态检查 |
| import-linter | >=2.16 | BSD-2-Clause | OK | 分层检查 |
| mypy | >=1.11 | MIT | OK | 类型检查 |
| bandit | >=1.7 | Apache-2.0 | OK | 安全扫描 |
| pre-commit | >=3.6 | MIT | OK | Git hooks |
| fastapi | >=0.163.1 | MIT | OK | 控制面 / OpenAPI |
| uvicorn | >=0.54 | BSD-3-Clause | OK | 控制面 ASGI |
| sse-starlette | >=3.7.0 | BSD-3-Clause | OK | SSE（目前本地 Web 未使用） |
| tiktoken | >=0.14 | MIT | OK | Token 计数 |
| tenacity | >=9.2 | Apache-2.0 | OK | 重试 |
| SQLAlchemy | >=2.1 | MIT | OK | 控制面 ORM |
| pathspec | >=1.1 | MPL-2.0 | 条件 | gitignore 匹配；文件级 copyleft |
| wcmatch | >=12.0.3 | MIT | OK | 通配匹配 |
| psutil | >=7.2 | BSD-3-Clause | OK | 进程/系统指标 |
| alembic | >=1.14 | MIT | OK | 迁移 |
| authlib | >=1.9.8 | BSD-3-Clause | OK | OAuth/OIDC |
| casbin | >=1.43 | Apache-2.0 | OK | 授权 |
| pyjwt | >=2.10 | MIT | OK | JWT |
| python-multipart | >=0.0.34 | Apache-2.0 | OK | 表单上传 |
| asyncpg | >=0.30 | Apache-2.0 | OK | PostgreSQL 异步驱动 |
| psycopg[binary] | >=3.3.9 | LGPL-3.0-only | 条件 | PostgreSQL 同步驱动；动态链接可商用，修改库需开源 |
| python-docx | >=1.1 | MIT | OK | Word |
| openpyxl | >=3.1 | MIT | OK | Excel |
| python-pptx | >=1.0 | MIT | OK | PowerPoint |
| pypdf | >=7.1.0 | BSD-3-Clause | OK | PDF |
| pypdfium2 | >=4.0 | BSD-3-Clause / Apache-2.0 | OK | PDF 渲染，含 PDFium |
| rapidocr-onnxruntime | >=1.4 | Apache-2.0 | OK | OCR |
| reportlab | >=4.0 | BSD-3-Clause | OK | PDF 生成 |
| faster-whisper | >=1.2 | MIT | OK | 语音转写（可选） |
| av | >=15,<19 | BSD-3-Clause | OK | 音视频容器（可选） |
| nbclient | >=0.11,<1.0 | BSD-3-Clause | OK | Notebook 执行 |
| ddgs | >=9.16 | MIT | OK | 搜索（可选） |
| trafilatura | >=2.3 | Apache-2.0 | OK | 正文抽取（可选） |
| opentelemetry-* | >=1.28 | Apache-2.0 | OK | 可观测性（可选） |
| ptyprocess | >=0.7 | ISC | OK | PTY（非 Windows） |
| pywinpty | >=3.1 | MIT | OK | PTY（Windows） |
| pywebview | >=5.0 | BSD-3-Clause | OK | 原生桌面壳（可选，不属于平台默认路径） |
| pywebview[qt] | >=5.0 | BSD-3-Clause + PyQt6 GPL-3.0 | 条件 / 不默认 | Qt 后端会拉入 PyQt6；商业分发前必须替换或取得 Qt 商业授权 |
| pyinstaller | 构建时安装 | GPL-2.0+ with exception | 构建工具 | 只允许构建非自由程序，不进入运行时；本项目不再默认发布原生包 |

### 已移除

| 依赖 | 许可证 | 处理 |
|---|---|---|
| extract-msg | GPL（上游仓库为 GPL 文本） | 已从 `office` extra 和代码路径移除，`.msg` 不再解析；避免 GPL 进入默认商务发行物 |

## 前端直接依赖

| 依赖 | 许可证 | 商用判定 | 用途 |
|---|---|---|---|
| react / react-dom | MIT | OK | UI |
| zustand | MIT | OK | 状态 |
| @tanstack/react-virtual | MIT | OK | 虚拟列表 |
| @xterm/xterm / @xterm/addon-fit | MIT | OK | 终端 |
| @xyflow/react | MIT | OK | 执行图 |
| react-markdown | MIT | OK | Markdown |
| remark-gfm | MIT | OK | GFM |
| highlight.js | BSD-3-Clause | OK | 代码高亮 |
| vite | MIT | OK | 构建 |
| typescript | Apache-2.0 | OK | 类型 |
| tailwindcss / @tailwindcss/vite | MIT | OK | 样式 |
| eslint / @eslint/js | MIT | OK | 静态检查 |
| eslint-plugin-react-hooks | MIT | OK | Hooks 规则 |
| typescript-eslint | MIT | OK | TS 规则 |
| @vitejs/plugin-react | MIT | OK | React 插件 |
| @types/react / @types/react-dom | MIT | OK | 类型声明 |
| axe-core | MPL-2.0 | 条件 | 可访问性测试；仅测试依赖，文件级 copyleft |

## Go / Rust

| 组件 | 许可证 | 商用判定 | 说明 |
|---|---|---|---|
| Go 标准库 | BSD-3-Clause | OK | `services/gateway` 当前只用标准库，无第三方模块 |
| Rust 计划依赖 | MIT / Apache-2.0 | OK | 目前 Rust 代码为 0 行；后续只选 MIT/Apache-2.0 生态 |

## 结论与待办

1. 默认 Python 运行路径已没有 GPL/AGPL 依赖；`extract-msg` 已移除。
2. `pywebview[qt]` 是唯一会拉入 GPL 组件（PyQt6）的可选路径，不属于平台默认路径；原生桌面包不再作为商业发行物默认构建。
3. `pywebpush`、`pathspec`、`psycopg`、`axe-core` 是弱 copyleft 或 LGPL，商用可行但有义务；商业发布前需复核实际安装闭包。
4. 本表覆盖直接依赖；传递依赖以 `uv.lock` 与最终 SBOM 为准。发布前必须重新生成 SBOM，不能只看 `pyproject.toml`。
