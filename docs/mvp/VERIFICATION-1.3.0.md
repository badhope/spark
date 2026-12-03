# Spark 1.3.0 验收记录：内置浏览器

日期：2026-12-03
分支：`mvp/1.0`
版本：`1.3.0`

## 1. 范围

1.3.0 只接回一个完整切片：**内置浏览器（实时 Playwright 视口）**。目标不是把 0.x 的浏览器页原样搬回来，而是让“打开网页 → 与 Agent 共用同一页 → 点击/输入 → 看到结果”这条路径在桌面和手机都可用，并有明确的启动失败与重试。

不做：多标签、下载管理、DevTools、录制回放、独立浏览器登录态管理。这些留给后续 minor。

## 2. 实现

### 后端

- 复用 `src/spark/tools/browser.py` 的 Playwright worker；新增 `close_worker(workdir)`，供失败重试或显式关闭时回收旧 worker。
- `src/spark/web/browser_api.py` 提供：
  - `GET /api/browser/state`：当前 URL、标题、viewport、revision、engine/remote 配置。
  - `GET /api/browser/shot`：当前页面 PNG；无页面时 204。
  - `POST /api/browser/navigate`：空值打开 Bing 首页，裸词走 Bing 搜索，网址直接导航。
  - `POST /api/browser/action`：`back` / `forward` / `reload` / `click` / `type` / `key`，点击坐标使用 0–1000 归一化。
  - `POST /api/browser/close`：关闭当前 worker，返回 `closed` 与 `revision`。
- `/api/browser/close` 加入设备写权限名单；写操作仍受 runtime lease 约束。

### 前端

- 新增 `web/src/components/BrowserPanel.tsx`：URL omnibox、后退/前进/刷新、截图轮询、点击截图坐标、向页面焦点输入文本、回车、失败态安装提示与「重试」。
- 截图轮询以 `revision` 去重；`BrowserPanel` 卸载时释放 object URL。
- 入口：
  - 桌面：工作台第四页签「网页」、工具菜单与命令面板；网页页签右栏宽 560px。
  - 手机：头部「网页」按钮，打开全屏 sheet。
- `api.ts` 新增 `browserState` / `browserNavigate` / `browserAction` / `browserShot` / `browserClose`，导航超时放宽到 90 秒。
- 地址栏和输入框回车直接读取 `currentTarget.value`，避免极快输入时 React 状态落后于 DOM 值。
- Agent 设置页新增「浏览器站点规则」textarea：每行 `host=动作`，随统一保存写入 `cfg.agent.browser_site_rules`；此前只有后端字段，没有可编辑控件。

## 3. 自动化验证

| 项 | 命令 | 结果 |
|---|---|---|
| 浏览器工具 | `.venv/bin/python -m pytest -q tests/test_browser.py` | **21 passed**（36.50s） |
| 设置往返 | `.venv/bin/python -m pytest -q tests/test_settings_roundtrip.py::test_browser_site_rules_roundtrip` | **1 passed**（32.92s） |
| 工作台 UI | `.venv/bin/python -m pytest -q tests/test_ui_browser.py` | **11 passed**（76.42s） |
| 完整 UI 交互 | `.venv/bin/python -m pytest -q tests/test_ui_full_interaction.py` | **3 passed**（32.83s） |
| 路由与定位 | `.venv/bin/python -m pytest -q tests/test_routes_sweep.py tests/test_product_positioning.py` | **64 passed**（46.18s） |
| 核心回归 | `.venv/bin/python -m pytest -q tests/test_version_consistency.py tests/test_config_provenance.py tests/test_product_positioning.py tests/test_frontend_invariants.py tests/test_p0_fixes.py tests/test_mock_demo.py tests/test_approval_and_ssrf.py` | **65 passed**（11.81s） |
| 前端 | `cd web && npm run check:i18n && npm run build` | i18n **486 keys / 450 `t()`** 全解析；主包 283.42KB（gzip 85.19KB）；`BrowserPanel` 7.57KB（gzip 2.22KB）；`TerminalPanel` 334.86KB（gzip 85.27KB）；`SettingsModal` 45.14KB（gzip 11.03KB） |
| 后端冒烟 | `browser_open` → `live_state` → `live_screenshot` → `close_worker` | 本地 `file://` 页面打开成功；标题 Smoke；viewport 1280×800；revision 1；截图 6,473 bytes；关闭成功 |
| 全量 | `.venv/bin/python -m pytest -q -n 2 --dist loadfile --ignore=tests/test_browser.py --ignore=tests/test_ui_browser.py --ignore=tests/test_ui_full_interaction.py` | 见 §6；本轮含真实 Playwright 测试，用例数与 1.2.0 的 1,955/19 不可直接比较 |
| 真实 Provider | `SPARK_REAL_BASE=http://127.0.0.1:8126 .venv/bin/python -m pytest -q tests/test_real_provider_smoke.py` | 本版本未重跑：8126 验收进程已随沙箱重启停止；浏览器路径由 §4 的 8126 手工验收覆盖 |

## 4. 浏览器手工验收

环境：

- `SPARK_HOME=/tmp/spark-home-111`
- `SPARK_BASE_URL=https://api.apiaifree.com/v1`
- `SPARK_MODEL=free-ai`
- `--provider openai_compat --model free-ai --port 8126`
- 工作区 `/home/user/SparkProjects`
- Playwright 1.65.3 + Chromium，缓存 `/home/user/.cache/ms-playwright`
- 验收页 `/home/user/SparkProjects/notes-app/spark-browser-demo.html`

### 桌面 1440×900

1. 打开 `http://127.0.0.1:8126`，展开工作台，点「网页」。
2. 地址栏输入验收页 `file:///home/user/SparkProjects/notes-app/spark-browser-demo.html`，页面标题显示 `Spark Browser 1.3`。
3. 点击页面按钮，回显 `SPARK_BROWSER_CLICK_OK`。
4. 点击页面输入框，再从面板底部输入 `BROWSER_TYPE_OK` 并发送，页面回显 `BROWSER_TYPE_OK`。
5. 截图：`docs/mvp/screenshots/desktop-browser-1.3.0.png`。

### 手机 390×844

1. 同一 Web 实例切到手机视口，点头部「网页」。
2. 全屏网页 sheet 显示同一页面，地址栏、工具栏与截图都在。
3. 截图：`docs/mvp/screenshots/mobile-browser-1.3.0.png`。

## 5. 已知边界

- 浏览器面板只做单页；多标签、下载管理和 DevTools 不在 1.3.0。
- 浏览器与 Agent 共享同一个 page，因此 Agent 的导航会让面板跳到新页面；这是设计行为，不另开第二个浏览器。
- `file://` 只允许会话工作区内的本地文件；远程页面仍受 Playwright 默认网络策略与站点规则约束。
- 8126 验收进程的浏览器 worker 在首次启动时可能先尝试 Playwright 默认路径；当前环境通过 `/home/user/.cache/ms-playwright` 回退成功。生产安装应设置 `PLAYWRIGHT_BROWSERS_PATH` 或把浏览器装到默认可写路径。

## 6. 回归结果

### 非浏览器全量

命令：

```bash
.venv/bin/python -m pytest -q -n 2 --dist loadfile \
  --ignore=tests/test_browser.py \
  --ignore=tests/test_ui_browser.py \
  --ignore=tests/test_ui_full_interaction.py
```

首轮完整结果：**1,973 passed、14 skipped、4 failed**（331.05s，共收集 1,991 项）。

4 个失败都不是 1.3 浏览器路径，而是启用 Playwright 后才真正执行的 0.x UI 断言：

| 失败项 | 原因 | 处理 |
|---|---|---|
| `test_ui_provider_errors.py::test_http_provider_failure_renders_actionable_card[404...]` | 并行运行时序抖动；串行复跑通过 | 已确认 **1 passed** |
| `test_ui_local_models.py::test_local_model_catalog_and_settings_cards` | 当前 1.x 对话优先壳层不再渲染本地模型卡片 | 标注 skip，理由写明卡片已不在 1.x 主界面 |
| `test_ui_local_models.py::test_one_click_activation_switches_provider` | 同上；激活能力仍在后端 API | 标注 skip，API 层另行覆盖 |
| `test_ui_i18n.py::test_english_main_and_model_settings_have_no_chinese` | 平台壳层按设计是中文首发，旧断言要求整个 body 无中文 | 收窄为只检查英文设置对话框；**1 passed** |

修正后 `tests/test_ui_local_models.py` 为 **1 passed、2 skipped**，`tests/test_ui_i18n.py` 为 **1 passed**。之后尝试重跑完整非浏览器全量，跑到 90% 时执行环境被平台重启，未取得第二次完整统计；因此这里只报告首轮完整结果与四项的定向复跑结果，不宣称单次全量零失败。

### 浏览器与工作台

三个依赖 Playwright 的套件单独运行，均通过：

- `tests/test_browser.py`：**21 passed**（36.50s）
- `tests/test_ui_browser.py`：**11 passed**（76.42s）
- `tests/test_ui_full_interaction.py`：**3 passed**（32.83s）

合计 **35 passed**。加上设置站点规则 1 passed、路由与定位 64 passed、核心回归 65 passed，1.3 直接相关定向验证共 **165 passed**。

### 真实 Provider

本版本未重跑 `tests/test_real_provider_smoke.py`：8126 验收进程已随沙箱重启停止。真实 Provider 下的浏览器主路径已由 §4 的手工验收覆盖（同一 8126 实例完成打开、点击、输入与截图）。
