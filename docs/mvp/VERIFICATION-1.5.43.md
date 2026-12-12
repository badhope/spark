# 1.5.43 验收记录

主题：移动端首页对齐豆包式简洁结构，并清理不可点击的装饰控件。版本 `1.5.43`，基线 `1.5.42`。

## 1. 改动

| 区域 | 改动 | 落点 |
| --- | --- | --- |
| 移动顶栏 | 只保留会话列表、标题+模型、紧凑上下文、新建、更多；网页/终端/交付账本从顶栏移除 | `platform/PlatformShell.tsx` |
| 更多面板 | 底部「工作台」面板，三项入口都有真实动作：打开网页、终端、交付账本；支持点背景/Esc/关闭按钮退出 | `PlatformShell.tsx` |
| 移动输入区 | 短占位「发消息给 Spark…」；隐藏桌面专用 VIM 与推理强度；保留附件、语音、联网、审批、发送 | `Composer.tsx` |
| 空态 | 移除看起来可点、实际不可点的能力胶囊；建议卡仍可点击填入提示词 | `EmptyState.tsx` |
| 上下文 | 手机显示紧凑环 + 百分比，点击仍打开明细 | `ContextMeter.tsx` |

## 2. 移动端点测（390×844，本地真实 Chromium）

- 会话列表：抽屉打开，Esc 关闭。
- 模型：打开设置弹窗，加载出「设置 / 模型服务 / 模型」页。
- 上下文环：`data-testid=context-detail` 弹窗可见，Esc 关闭。
- 新建会话：成功切换，标题回到新对话。
- 更多 → 网页：出现「关闭网页」全屏层，关闭后回到首页。
- 更多 → 终端：出现「关闭终端」全屏层，关闭后回到首页。
- 更多 → 交付账本：出现「关闭交付账本」全屏层，关闭后回到首页。
- 空态建议卡可点击；VIM/推理强度/能力胶囊在手机不可见；直连回执条在手机隐藏，只有降级时才显示。

生产截图：`docs/mvp/screenshots/mobile-home-prod-1.5.43.png`、`docs/mvp/screenshots/mobile-more-prod-1.5.43.png`、`docs/mvp/screenshots/mobile-model-settings-prod-1.5.43.png`。

## 3. 自动化

- `tests/test_frontend_invariants.py` → **18 passed**，新增移动壳层/紧凑输入/无装饰按钮约束。
- `tests/test_ui_i18n.py` → passed。
- 前端 `npm run build`：i18n **1133 keys / 1065 `t()`**，入口 `assets/index-CCF_ec8S.js`（449.04 kB，gzip 130.20 kB）。
- 全量 pytest：**2337 passed, 17 skipped, 3 warnings**（1006s）。

## 4. 生产模型修复（配置，不是代码）

- 现象：生产模型档案仍指向 `Agents-A1`，`/api/models/test` 返回 `HTTP 404 model_not_found`，用户发送消息会收到「模型不存在或无权访问」。
- 处理：用生产配置中的凭据读取供应商当前 `/v1/models`，将「星极免费组」从 `Agents-A1` 切到当前存在的 `glm-5.3-flashx-DR`，fallback 更新为当前目录中的模型。
- 探活：`/api/models/test` 返回 `ok=true`、`latency_ms≈6827`，内容包含 `SPARK_OK`。
- 真实对话：新建会话发送「只回复：Spark 已上线」→ 14.6s 收到「Spark 已上线」，无模型错误；直连回执条不显示；测试会话 `4a3821b6a9be` 已删除。

## 5. 生产部署

- 最终 Ops 作业 `1797039976764`，时间戳 `20261212-094615`。
- `/api/status` 返回 `version=1.5.43`、`model=glm-5.3-flashx-DR`、`model_status.ready=true`。
- 手机端实测：会话抽屉、模型设置、上下文明细、新建、更多面板三项入口、真实对话均通过；无 pageerror。

## 6. 边界

- 本轮只优化移动端壳层和入口可达性；终端/浏览器/交付面板内部功能沿用 1.5.42。
- 未做节点重跑、预算停机等 HARD-TODO 能力，不按完整 Team Canvas 计。
