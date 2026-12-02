---
name: 前端改动验证
description: 验证 web/ 的前端改动：构建、i18n 对齐、产物路径、移动端布局回归。用于改 React/TS/CSS 的任务。
---

# 前端改动验证

## 命令

```bash
cd /root/spark-dev/web
npm run build          # 必跑；包含 i18n key 对齐检查
npm run check:i18n     # 单独跑 i18n（若 build 已包含可跳过）
```

构建产物在 `../src/spark/web/dist`（相对 `web/`），仓库里已跟踪，构建后 `git status` 应只显示预期变化。

## 规则

- 不新增 UI 依赖（组件库、图标库）除非 ADR 批准；优先复用现有组件与主题变量。
- 文案必须同时补 `zh` 与 `en`，key 对齐由 `check:i18n` 卡住。
- 窄屏（390×844）不得出现横向滚动；改动布局后跑一次 UI 相关测试。
- 不把业务逻辑写进组件；数据请求走现有 API 层。

## 失败处理

1. `check:i18n` 报缺 key：补 en 文案，不要删 key。
2. 构建报类型错误：先修类型，不要 `any` 绕过。
3. 构建成功但页面白屏：检查 `dist` 是否被正确引用、路由前缀是否匹配。

## 验收

- `npm run build` 通过。
- `git status` 里的 `dist` 变化与源码改动对应。
- 相关 UI 测试通过（`tests/test_ui_*.py`）。
