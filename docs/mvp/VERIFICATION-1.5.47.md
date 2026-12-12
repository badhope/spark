# Spark 1.5.47 验收记录：前端生态替换与 A2A SDK 收口

日期：2026-12-12  
版本：`1.5.47`  
上一版：`1.5.46`（记忆条目归档/恢复）  
状态：**已做完并上线**

## 1. 这版解决什么

1.5.47 继续做“对齐大厂模块”的前端层，不新增业务模块，而是把已经手写、且已经有真实缺陷或重复维护的部分换成成熟实现：

- **弹窗**：`focusTrap.ts` 的全局 MutationObserver + Tab 循环删除，统一到原生 `<dialog>`。嵌套弹窗（设置里打开 MCP 注册表）不再按一次 Esc 连关两层。
- **diff**：`DiffView` 的手写 unified diff parser 改 `parse-diff`；rename/binary/`\ No newline` 等边界交给库，渲染与审批语义仍由 Spark 掌握。
- **命令面板**：手写过滤/键盘/选中态改 `cmdk`；命令注册表仍是 Spark 的。
- **通知**：`Toast.tsx` 的定时器/堆叠改 `sonner`；`pushToast` 仍接收原有 i18n key，业务调用点不用改。
- **图标**：`icons.tsx` 的 48 个手绘通用图标改 `lucide-react` 包装；品牌 `IconSpark` 保留自有渐变绘制。
- **设置页重开**：增加按登录用户隔离的配置缓存，第二次打开先渲染真实面板，再后台刷新，不再每次只剩 spinner。
- **A2A**：上一提交已把 A2A server 切到官方 `a2a-sdk 1.4.1`；本次随 1.5.47 一起上线。

## 2. 实现落点

- `web/src/components/Modal.tsx`（新增）：原生 `<dialog>` + `createPortal`，统一 top layer、焦点陷阱、Esc、遮罩关闭、滚动锁、关闭后焦点恢复。
- `web/src/index.css`：新增 `.spark-modal` / `::backdrop`。
- `web/src/focusTrap.ts`：删除；`App.tsx` 移除 `useGlobalFocusTrap`。
- 迁移弹层：`ConfirmDialog`、`ShortcutsHelp`、`Onboarding`、`QuestionCard`、`ContextMeter`、`CheckpointModal`、`McpRegistryModal`、`SettingsModal`、`SessionRenameDialog`、`CommandPalette`、`PlatformShell` 的 `MobileToolsSheet`。
- `web/src/components/DiffView.tsx`：改用 `parse-diff@^0.14.0`。
- `web/src/components/CommandPalette.tsx`：改用 `cmdk@^1.1.1`。
- `web/src/components/Toast.tsx` + `store/uiStore.ts`：改用 `sonner@^2.0.8`；删除 `toasts`/`dismissToast` 状态。
- `web/src/components/icons.tsx`：`lucide-react@^0.545.0` 包装层，保留 `IconSpark`。
- `web/src/store/settingsCache.ts`：配置缓存按 `useAuthStore` 用户 id 隔离；App 启动后预取 `/api/config`，首次打开设置也先渲染真实面板。
- A2A：`src/spark/a2a_server.py` 官方 SDK 适配层；`pyproject.toml` 增加 `a2a` optional extra。
- 文档：`docs/roadmap/FRAMEWORK-REUSE-AUDIT-2026-12-12.md`、`docs/architecture/LAYERS.md`、`docs/architecture/MODULE_MAP.md`、`docs/architecture/LANGUAGE_MATRIX.md`、`docs/FEATURES.md` 同步；新增 `docs/roadmap/HARD-TODO/09-web-framework-and-openapi.md`。

## 3. 验证

### 前端

```text
npm run build
→ i18n gate: 1150 keys aligned, 1076 t() calls resolved
→ built in 17.02s

npm run lint
→ 0 error / 0 warning
```

真实浏览器：

```text
PYTHONPATH=src python -m pytest -q tests/test_ui_browser.py
→ 24 passed

PYTHONPATH=src python -m pytest -q tests/test_ui_a11y.py
→ 9 passed
```

`sonner` 真实触发：设置 → 恢复默认界面 → 确认，`[data-sonner-toaster]` 出现，文案“界面已恢复默认”。Toast 宿主使用 manual popover，已验证全屏设置 dialog 打开时仍显示在 top layer。

包体：

- 主包 `dist/assets/index-CzqeA2_e.js`：492.58 kB / **gzip 143.61 kB**（迁移前约 132.70 kB gzip）。
- `CommandPalette` 懒加载 chunk：58.02 kB / **gzip 19.95 kB**。
- 增加主要是 `sonner` + `cmdk` 的运行时；命令面板只在打开时加载。

### A2A

```text
PYTHONPATH=src python -m pytest -q tests/test_a2a_server.py
→ 12 passed
```

A2A 全量 pytest（本轮前端改动前）：**2344 passed, 17 skipped**。本轮只改前端/版本/文档，未改 Python 运行时；前端改动后未重跑 18 分钟全量，已在 CHANGELOG 如实标注。

## 4. 生产部署

- Ops 作业：`1797073192336`
- 时间戳：`20261212-185950`
- 生产 `/api/status`：`version=1.5.47`、`model=glm-5.3-flashx-DR`、`model_status.ready=true`、`sandbox_mode=workspace`
- 手机生产页（390×844）：
  - 首页无横向溢出，四个空态快捷入口可点；
  - 点“切换模型”打开设置，dialog 可见，模型服务/外观/系统/Agent/记忆/知识库导航正常；
  - 点输入区“联网搜索”开关，右侧出现 sonner 通知“联网搜索已关闭（本轮不提供联网工具）”，再点一次恢复开启；
  - `pageerror` 为空。

截图：

- `docs/mvp/screenshots/mobile-home-1.5.47.png`
- `docs/mvp/screenshots/mobile-settings-1.5.47.png`
- `docs/mvp/screenshots/mobile-toast-1.5.47.png`（本地真实触发 sonner）
- `docs/mvp/screenshots/mobile-toast-prod-1.5.47.png`（生产联网开关真实触发 sonner）

## 5. 仍未做（不冒充完成）

- `src/spark/web/routes.py` + `sse.py` → Starlette/FastAPI + `sse-starlette`。
- `web/src/api.ts` → 全量 OpenAPI 合同生成的客户端。
- 两项的前置、验收、回退写在 `docs/roadmap/HARD-TODO/09-web-framework-and-openapi.md`；本次没有为了“全部换新”而把没有合同的部分硬改。

## 6. 已做完

- [x] 13 个弹层迁移到统一 `Modal`，删除 `focusTrap.ts`
- [x] diff parser 换 `parse-diff`
- [x] 命令面板换 `cmdk`
- [x] Toast 换 `sonner`
- [x] 通用图标换 `lucide-react`
- [x] 设置页重开不再空白
- [x] 1.5.47 构建、lint、UI 24 项、a11y 9 项通过
- [x] 生产 1.5.47 已上线并完成手机设置页验证
