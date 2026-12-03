# Spark 1.2.0 验收记录：内置终端

日期：2026-12-03
分支：`mvp/1.0`
版本：`1.2.0`

## 1. 范围

1.2.0 只接回一个完整切片：**内置终端（真实 PTY）**。目标不是把 0.x 的终端工作台原样搬回来，而是让“打开终端 → 真实 shell → 输入命令 → 看到回显 → 关闭回收”这条路径在桌面和手机都可用，并有明确的失败态。

不做：浏览器自动化、执行图、多终端标签、命令历史搜索、持久化终端会话。这些留给后续 minor。

## 2. 实现

### 后端

- 复用已有 `src/spark/pty` 与 `src/spark/web/pty_api.py`：
  - `POST /api/pty/open`：按 `session_id + tab_id` 获取或创建 shell，cwd 经 `sandbox.resolve` 限制在工作区内。
  - `POST /api/pty/write`：转发按键。
  - `POST /api/pty/resize`：同步行列。
  - `POST /api/pty/close`：结束 shell。
  - `GET /api/pty/stream`：SSE 推送 `pty_open` / `pty_data` / `pty_exit`。
- `pyproject.toml` 核心依赖新增 `ptyprocess>=0.7; sys_platform != 'win32'` 与 `pywinpty>=3.1; sys_platform == 'win32'`。此前只在可选 `[pty]` extra 中，默认 `uv sync` 后打开终端会得到 501；1.2.0 起默认安装即可用。

### 前端

- 新增 `web/src/components/TerminalPanel.tsx`：xterm.js + FitAddon，SSE 消费 `pty_data` / `pty_exit`；输入走 `ptyWrite`，尺寸变化走 `ptyResize`；卸载时 `ptyClose`。
- 失败态：PTY 缺失时显示安装提示与「重开终端」；shell 退出显示 `Shell 已退出`；断线显示 `终端连接失败`。
- 入口：
  - 桌面：工作台第三个页签、头部工具菜单、命令面板、Ctrl + 反引号 快捷键。
  - 手机：头部终端按钮，打开全屏终端 sheet，关闭按钮结束 shell。
- 切换行为：切到文件/变更页签时终端组件保持挂载但隐藏，shell 不因切 tab 立即关闭；关闭终端页签或手机 sheet 才回收。
- 终端页签把右栏加宽到 500px，文件/变更仍为 340px。

## 3. 自动化验证

| 项 | 命令 | 结果 |
|---|---|---|
| PTY 后端 | `.venv/bin/python -m pytest -q tests/test_pty.py tests/test_pty_http.py tests/test_p1_05_pty.py` | **10 passed**（38.03s） |
| 核心回归 | `.venv/bin/python -m pytest -q tests/test_version_consistency.py tests/test_config_provenance.py tests/test_product_positioning.py tests/test_frontend_invariants.py tests/test_p0_fixes.py tests/test_mock_demo.py tests/test_approval_and_ssrf.py` | **65 passed** |
| 全量 | `.venv/bin/python -m pytest -q -n 4 --dist loadfile` | **1,955 passed、19 skipped、0 failed**（280.17s） |
| 真实 Provider | `SPARK_REAL_BASE=http://127.0.0.1:8126 .venv/bin/python -m pytest -q tests/test_real_provider_smoke.py` | **2 passed**（72.71s；外部端点首次 503，重试后通过） |
| 前端 | `cd web && npm run check:i18n && npm run build` | i18n 464 keys / 414 `t()`；387 modules；主包 278.80KB（gzip 84.01KB）；`TerminalPanel` chunk 334.86KB（gzip 85.27KB） |

## 4. 浏览器手工验收

环境：

- `SPARK_HOME=/tmp/spark-home-111`
- `SPARK_BASE_URL=https://api.apiaifree.com/v1`
- `SPARK_MODEL=free-ai`
- `--provider openai_compat --model free-ai --port 8126`
- 工作区 `/home/user/SparkProjects`；`demo_mode=false`

### 桌面 1440×900

1. 打开 `http://127.0.0.1:8126`，展开工作台，点「终端」。
2. 终端顶部显示 cwd `/home/user/SparkProjects` 与「已连接」。
3. 输入 `pwd && echo SPARK_TERMINAL_OK`：
   - 输出 `/home/user/SparkProjects`
   - 输出 `SPARK_TERMINAL_OK`
4. 输入 `exit`：状态变为 `Shell 已退出`，底部出现「重开终端」；点按钮后重新显示「已连接」和新提示符。
5. 截图：`docs/mvp/screenshots/desktop-terminal-1.2.0.png`。

### 手机 390×844

1. 同一 Web 实例切到手机视口，点头部「终端」。
2. 全屏终端显示 cwd 与「已连接」。
3. 输入 `echo MOBILE_TERM_OK`，回显 `MOBILE_TERM_OK`。
4. 点左上关闭，终端 sheet 关闭，`Terminal input` 消失，shell 随组件卸载回收。
5. 截图：`docs/mvp/screenshots/mobile-terminal-1.2.0.png`。

## 5. 已知边界

- 终端命令按产品设计不走逐项审批；无论全局自动通过开关如何，shell 内命令直接执行。cwd 限制在工作区，但这不是完整 OS 沙箱：shell 内的绝对路径写入仍取决于宿主进程权限。
- 一个会话只开一个终端页签；重新打开会新起 shell，旧 shell 已结束。多标签与持久化会话不在 1.2.0。
- 手机端为全屏 sheet，未做横屏专门布局；390×844 竖屏验证通过。
- 真实 Provider 的 503 是外部匿名端点瞬时故障，不是 Spark 逻辑；重试后 2 项通过。
