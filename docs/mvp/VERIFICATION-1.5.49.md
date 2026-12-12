# Spark 1.5.49 验收记录：界面深链、工作台可读性与空态修复

日期：2026-12-12  
版本：`1.5.49`  
上一版：`1.5.48`（模型设置真实可切换）  
状态：**已做完并上线**（生产 `1.5.49`，2026-12-12 23:38 UTC+8 部署）

## 1. 这轮修了什么

这一轮不是再堆新功能，而是把真实浏览器审计发现、用户实际会碰到的界面缺陷收口。

### 1.1 `?panel=files` 等工作台深链打不开

用户从工具菜单、命令面板或带参数的链接进入工作台时，`App` 已经设置了 `rightPanelOpen=true`，但 `PlatformShell` 挂载时无条件执行：

```ts
if (!configPage) setRightPanelOpen(false)
```

结果深链刚打开就被壳层关掉，看起来像“工作台按钮没反应”。

现在只在进入设置页时收起右侧面板；普通对话和深链保留面板状态。

### 1.2 工作台 10 个 tab 被压成竖排单字

500px 宽的工作台把 10 个 tab 放进一行，中文标签被压成“文/件”“代/码”，既难读也难点。

现在改成 5 列 × 2 行网格，所有 tab 保留图标和文字；补 `role="tab"`、`aria-selected`，激活态使用 accent 色，和 hover 明确区分。

### 1.3 单用户模式“我的”页露出原始错误

单用户模式没有账号系统，但“我的”页仍显示：

- `accounts are not enabled` 原始错误；
- 修改密码、账号管理、退出登录；
- 这些按钮点了也不会成功。

现在根据 `authEnabled` 隐藏这些不可用操作，显示“单用户模式，当前无需登录”，不再把内部错误直接甩给用户。

### 1.4 设置配置加载失败永久转圈

之前 `SettingsModal` 在 `!cfg` 时只显示 spinner，请求失败后会永远转圈。

现在区分两种状态：

- 加载中：`加载中…`；
- 失败：`配置加载失败：<原因>` + 关闭按钮，用户可以退出重试。

### 1.5 命令面板首次打开闪 Loading 卡片

认证完成后预取 `CommandPalette` 和 `CheckpointModal` 的异步 chunk；`SurfaceLoading` 文案改走 `common.loading` 本地化。实测预取后命令面板 `cmdk` 13 项、`加载中…` 0 项。

## 2. 真实浏览器覆盖

相关测试文件：

- `tests/test_ui_button_inventory.py`：首页 + 设置全部 tab + 工作台全部 tab 的 300+ 可见控件清单，检查可访问名称、实际尺寸、挂载期 console/page error。
- `tests/test_ui_surface_matrix.py`：首次引导、登录错误态、我的页、快捷键、命令面板、工具菜单 8 个工作台入口、Markdown/HTML 下载、移动端 3 个入口、会话行菜单/重命名、检查点深链、`?panel=files/settings/palette` 深链、工作台 tab 可读性、单用户个人页、设置加载失败态。
- `tests/test_ui_browser.py`：设置全 tab、MCP 表单/Registry、设置控件逐项点击、文件树、终端、工作台 10 tab、交付账本、移动端设置全屏、空态快捷入口、记忆归档恢复。
- `tests/test_ui_full_interaction.py`、`tests/test_ui_model_settings.py`、`tests/test_ui_a11y.py`、`tests/test_ui_model_errors.py`、`tests/test_ui_i18n.py`：交互、模型、无障碍、错误态和中英文覆盖。

### 关键命令

```bash
# 51 项 UI 组合
PYTHONPATH=src python -m pytest -q \
  tests/test_ui_browser.py tests/test_ui_full_interaction.py \
  tests/test_ui_model_settings.py tests/test_ui_a11y.py \
  tests/test_ui_model_errors.py tests/test_ui_i18n.py \
  tests/test_ui_surface_matrix.py tests/test_ui_button_inventory.py
```

### 结果

- 51 项 UI 组合：**51 passed in 498.48s**（1.5.49 构建）。
- 最终构建清理未使用 CSS 后，工作台/深链/单用户/加载失败/清单定向复验：**11 passed in 99.47s**。
- 两个固定 700ms 等待用例改为等待真实内容（最多 5s）后单独复跑：**2 passed in 15.64s**。这不是放宽产品要求，而是避免浏览器分片满载时把正常配置加载误判为界面坏掉。

## 3. 证据截图

- `docs/mvp/screenshots/workbench-tab-grid-1.5.49.png`：工作台 5×2 tab 网格。
- `docs/mvp/screenshots/profile-single-user-1.5.49.png`：单用户“我的”页。
- `docs/mvp/screenshots/settings-desktop-1.5.49.png`：桌面设置模型页。
- `docs/mvp/screenshots/settings-mobile-1.5.49.png`：移动端设置。
- `docs/mvp/screenshots/palette-preloaded-1.5.49.png`：预取后的命令面板。

## 4. 生产复验

部署后用真实 Chromium 打开生产站并登录管理员（只读检查，不保存配置）：

- `GET /api/status`：`version = 1.5.49`，模型仍为 `glm-5.3-flashx-DR`，未因部署改模型。
- `?panel=files`：工作台可见，`role=tab` 数量为 **10**；前 5 个标签读出「文件 / 代码 / 变更 / 终端 / 网页」。
- `?panel=settings&tab=model`：设置弹窗可见，显示「当前：真实模型模式」和真实模型档案；没有触发保存。
- 首页、工作台、设置、命令面板四个入口各等待 1.6s，控制台 **0 个 error/warning**。

生产截图：

- `docs/mvp/screenshots/prod-home-1.5.49.png`
- `docs/mvp/screenshots/prod-workbench-1.5.49.png`
- `docs/mvp/screenshots/prod-settings-1.5.49.png`

## 5. 没有冒充的部分

以下动作仍未逐项执行，不能写成“全按钮通过”：

- 删除会话、归档会话、退出登录、停用账号、重置密码；
- 检查点回滚/撤销；
- 工具菜单“从此会话分叉”；
- 命令面板每条命令逐个执行；
- 附件/图片历史的所有分支；
- 外部网页、第三方 OAuth、支付、下载的所有组合。

这些属于破坏性或外部依赖动作，已在 `docs/mvp/UI-BUTTON-MATRIX-1.5.49.md` 列为未验。

## 6. 发布

- 前端按 `1.5.49` 重新构建，`src/spark/web/dist` 与版本号一致。
- 提交后通过 `scripts/deploy-ops.sh` 部署；生产 `/api/status` 的 `version` 必须为 `1.5.49`。
