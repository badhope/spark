# Spark 1.0.8 验收记录

日期：2026-12-03
分支：`mvp/1.0`
范围：前端死代码清理、i18n 收缩、`workdir_only` 合并到 `sandbox_mode`。用户行为保持不变；审批、回滚与会话恢复未改动。

## 1. 精简结果

| 项 | 1.0.7 | 1.0.8 |
|---|---|---|
| `web/src/api.ts` | 1,782 行 | 713 行 |
| `web/src/i18n.ts` | 2,320 行 / 1,124 键 | 956 行 / 455 键 |
| `web/src/types.ts` | 497 行 | 455 行 |
| 主包 | 344.48KB（gzip 107.12KB） | 274.89KB（gzip 83.06KB） |
| SettingsModal | 44.39KB | 44.36KB |
| 构建模块 | 383 | 383 |

删除内容：

- 60 个无外部引用的 API 函数、28 个孤立类型。
- 中英各 664 条未引用 i18n 词条；保留 `approval.risk.*`、`approval.note.*`、`shortcuts.action.*` 动态键。
- 无导入组件 `RemotePush.tsx`、`Visuals.tsx`、`remotePush.ts`，及其 push API 与文案。
- `workdir_only` 全链路：配置字段、模板、序列化、设置读写、前端 payload、示例配置与文档。

`i18n` 闸门新增“每个 key 必须被源码引用”的检查，避免再次堆积死词条。

## 2. 自动化

核心回归：

```bash
.venv/bin/python -m pytest \
  tests/test_version_consistency.py \
  tests/test_config_provenance.py \
  tests/test_product_positioning.py \
  tests/test_frontend_invariants.py \
  tests/test_p0_fixes.py \
  tests/test_mock_demo.py \
  tests/test_approval_and_ssrf.py -q
```

结果：**64 passed**。

设置与审批后端：

```bash
.venv/bin/python -m pytest \
  tests/test_settings_backend_fixes.py \
  tests/test_settings_roundtrip.py \
  tests/test_settings_api.py \
  tests/test_advanced_settings_regressions.py \
  tests/test_settings_shelf_actions.py \
  tests/test_mcp_expose.py \
  tests/test_config_acl.py -q
```

结果：**119 passed, 3 skipped**。

前端：

```bash
cd web
npm run check:i18n
npm run build
```

结果：`455 keys aligned, 400 t() calls resolved`；构建通过，383 modules，主包 274.89KB（gzip 83.06KB）。

## 3. 浏览器验收

Mock provider，桌面 1440×900：

1. 新建会话，输入 `create file cleanup-1.0.8.md`。
2. 默认全局自动通过生效，`write_file` 直接完成，没有审批卡。
3. 工具结果显示 `完成`，回复 `Done. Tool results applied.`。
4. 截图：`docs/mvp/screenshots/desktop-cleanup-1.0.8.png`。

手机 390×844：

1. 同一会话正常渲染，工具结果与完成状态可见。
2. 输入区、附件、语音与发送按钮均在安全区内。
3. 截图：`docs/mvp/screenshots/mobile-cleanup-1.0.8.png`。

设置页复查：模型页、Agent 页文案完整，没有裸露的 i18n key；`workdir_only` 已不在保存 payload 中。Agent 页截图：`docs/mvp/screenshots/desktop-agent-1.0.8.png`。

## 4. 行为边界

- `full-auto` 仍是默认审批；deny 规则、保护路径、沙箱继续拦截。
- 检查点回滚、会话刷新恢复未改代码路径。
- 真实 Provider 仍未接 Key；本次验收全部是显式 Mock。
