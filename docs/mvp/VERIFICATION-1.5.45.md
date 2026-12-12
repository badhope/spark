# Spark 1.5.45 验收记录：空态真实快捷入口

日期：2026-12-12
版本：`1.5.45`
上一版：`1.5.44`（打开即设置、设置错乱修复）

## 1. 这版解决什么

1.5.43 为了不再出现“看着能点、实际没动作”的装饰胶囊，把手机空态的四枚能力入口整个删掉了。入口消失后，用户看不到记忆、沙箱、检查点这些核心能力，只能去「我的 → 全部设置」里翻，功能像“没了”。

1.5.45 不恢复装饰，而是把四个入口接上真实动作：

| 入口 | 动作 |
| --- | --- |
| 代码生成与重构 | 把代码提示词填进输入框，可直接编辑或发送 |
| 长程记忆 | 打开「设置 → 长期记忆」 |
| 沙箱安全执行 | 打开「设置 → 权限」，含沙箱模式 |
| 检查点回滚 | 打开检查点弹窗，可查看快照与对话回滚 |

手机端按 2×2 排列，按钮最小高度 36px；桌面端收成一行居中，避免重新把首屏塞满。

## 2. 实现落点

- `web/src/components/EmptyState.tsx`：新增四枚真实 `button`，分别调用 `onPick`、`openSettingsAt("memory")`、`openSettingsAt("security")`、`openCheckpoints`。
- `web/src/i18n.ts`：新增 `empty.actions`、`empty.action.code`、`empty.action.memory`、`empty.action.sandbox`、`empty.action.checkpoints` 的中英文案。
- `tests/test_frontend_invariants.py`：保留“无 `empty.feature` 装饰胶囊”，新增四个真实动作 key 的静态检查。
- `tests/test_ui_browser.py`：新增真实浏览器回归，依次点开四个入口，并验证代码入口写入输入框。

## 3. 浏览器验收

本地 mock 服务，`/?onboarding=skip`，新建会话后：

- 390px：四枚按钮可见，2×2 排列，无横向溢出；点击「长程记忆」打开设置记忆页；点击「沙箱安全执行」打开设置权限页并出现“沙箱”；点击「检查点回滚」打开检查点弹窗；点击「代码生成与重构」输入框出现提示词。
- 320px / 360px：四枚按钮不溢出，标签完整。
- 1440px：四枚按钮一行居中，不遮挡建议卡。
- 页面无 `pageerror`。

截图：

- `docs/mvp/screenshots/mobile-empty-actions-1.5.45.png`
- `docs/mvp/screenshots/mobile-empty-actions-320-1.5.45.png`
- `docs/mvp/screenshots/desktop-empty-actions-1.5.45.png`

## 4. 自动化

定向：

```text
PYTHONPATH=src python -m pytest \
  tests/test_version_consistency.py \
  tests/test_frontend_invariants.py \
  tests/test_ui_browser.py -q
```

结果：`47 items` 全通过，版本、静态不变量与真实浏览器门禁均通过；全量结果见下方“全量测试”。

前端构建：

```text
cd web && npm run build
```

产物：`dist/assets/index-BTPq133b.js`（450.41 kB，gzip 130.52 kB）、`dist/assets/index-CzULRJvx.css`（97.43 kB，gzip 17.64 kB）。

## 5. 生产部署

- Ops 作业：`1797046733575`
- 时间戳：`20261212-113852`
- 生产 `/api/status`：`version=1.5.45`、`model=glm-5.3-flashx-DR`、`model_status.ready=true`
- 生产手机截图：`docs/mvp/screenshots/mobile-empty-actions-prod-1.5.45.png`

生产登录态（`badhope`，390×844）实测：

- 打开站点落在「新对话」，不是设置页。
- 四枚快捷入口可见，2×2 排列，无横向溢出（`scrollWidth > innerWidth` 为 false）。
- 「长程记忆」打开设置记忆页，「沙箱安全执行」打开权限/沙箱，「检查点回滚」打开检查点弹窗，「代码生成与重构」把提示词写入输入框。
- 无 `pageerror`。

## 6. 全量测试

```text
PYTHONPATH=src python -m pytest -q
```

结果：**2340 passed, 17 skipped, 3 warnings，1064.91s（17:44）**。

新增回归：`tests/test_ui_browser.py::test_empty_state_shortcuts_are_real_actions`；静态不变量检查四个动作 key。
