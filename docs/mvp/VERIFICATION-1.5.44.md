# 1.5.44 验收记录

主题：修复重开站点落到「我的/设置」而不是对话，并修正手机设置入口与主题文案。版本 `1.5.44`，基线 `1.5.43`。

## 1. 问题与根因

用户反馈：打开 `https://spark.badhope.top/` 首先看到设置/我的页面，且设置界面难用、像坏了。

自动化复现：在浏览器写入 `localStorage["spark-page"]="profile"` 后刷新，页面直接渲染「我的」页。根因是 `uiStore` 在初始化时读取并持久化 `platformPage`；用户此前进过一次「我的」，之后每次打开都被带回该页。不是部署缺文件，也不是登录态错误。

## 2. 修复

| 问题 | 修复 | 落点 |
| --- | --- | --- |
| 重开站点落到「我的/设置」 | `platformPage` 固定从 `chat` 初始化，不再读取 `localStorage["spark-page"]`；导航时清掉旧 key | `web/src/store/uiStore.ts` |
| 手机「我的」页只有箭头，难看出怎么回对话 | 返回按钮显示「← 对话」 | `web/src/platform/PlatformShell.tsx` |
| 「全部设置」直接落到高级诊断 | 改为 `openSettings()`，默认进入常规「模型」页 | `web/src/platform/ProfilePage.tsx` |
| 设置里叫「亮色/暗色」，「我的」里叫「浅色/深色」 | 统一为「浅色/深色」 | `web/src/i18n.ts` |

## 3. 自动化复验

- 旧 localStorage 残留：写入 `spark-page=profile` → 刷新 → 对话输入框可见，「我的」页不出现。
- 手机 390×844：点标题下模型 → 设置弹窗 → 外观 → 深色 → `data-theme=dark`；再点浅色 → `data-theme=light`；关闭按钮可关闭。
- 设置弹窗无横向溢出，`settings-shell` 在 390px 与 320px 视口均无横向溢出。
- `npm run build`：i18n **1133 keys / 1065 `t()`**，入口 `assets/index-CcgLxRc1.js`（449.11 kB，gzip 130.20 kB）。
- 定向：`tests/test_frontend_invariants.py` **18 passed**；上述 2 个浏览器回归通过。
- 全量 pytest：**2339 passed, 17 skipped, 3 warnings**（996s）。

## 4. 生产

- Ops 作业 `1797041465133`，时间戳 `20261212-101103`。
- `/api/status` 返回 `version=1.5.44`、`model=glm-5.3-flashx-DR`、`model_status.ready=true`。
- 生产自动化复验：写入旧 `spark-page=profile` 后刷新，旧 key 被清空，对话输入框可见，没有再进「我的」；「我的」页返回按钮显示「← 对话」并可返回；「全部设置」默认打开「模型」页；设置「外观→深色/浅色」实际切换 `data-theme`；「测试连接」返回「连接成功 · 延迟 12435ms · glm-5.3-flashx-DR」；320 / 360 / 390px 手机视口与 1440px 桌面均无横向溢出，控制台无 pageerror。
- 截图：`docs/mvp/screenshots/mobile-home-prod-1.5.44.png`、`mobile-profile-prod-1.5.44.png`、`mobile-settings-prod-1.5.44.png`。

## 5. 边界

- 本轮只修默认页与设置入口/文案，不改模型配置与后端设置保存协议。
- 1.5.43 的移动顶栏、工作台面板、直连回执隐藏继续保留。
