# Spark 1.5.46 验收记录：记忆条目归档 / 恢复

日期：2026-12-12
版本：`1.5.46`
上一版：`1.5.45`（空态真实快捷入口）

## 1. 这版解决什么

1.5.45 把「长程记忆」入口恢复到首屏后，记忆面板里仍然只有“添加”和“删除”：删除是硬删除，点错就没了；已归档的保留期记忆也没有恢复入口。模块审计里“记忆层缺人工回滚”这一项一直空着。

1.5.46 把记忆治理补成可逆闭环：

- 启用中的记忆可以「归档」：内容保留，只是不再参与检索。
- 归档后自动展开「已归档」区域，显示归档徽章，可直接「恢复」。
- 已归档条目可以「彻底删除」；启用中的条目不直接暴露硬删除。
- `archive` / `restore` 都做版本校验，返回真实 `changed`；重复操作明确提示“已是归档/启用状态”，不把点过当改成功。

## 2. 实现落点

- `src/spark/memory/store.py`：抽出 `_transition_status()`；新增 `restore()`；`archive()` / `restore()` 都校验当前状态与版本。
- `src/spark/memory/service.py`：新增线程安全的 `archive()` / `restore()`，`delete()` 返回真实布尔值。
- `src/spark/web/_handlers_knowledge.py`：`/api/memory` 支持 `archive` / `restore`，返回 `changed` 与最新 `stats`。
- `web/src/memoryApi.ts`：新增 `archiveMemory()` / `restoreMemory()`。
- `web/src/components/MemorySettings.tsx`：归档/恢复按钮、已归档过滤、已归档徽章、彻底删除。
- `web/src/i18nMemory.ts`：补齐中英文归档/恢复文案。

## 3. 接口契约

```text
POST /api/memory {"action":"archive","id":123}
→ 200 {"ok":true,"changed":true,"stats":{...}}

POST /api/memory {"action":"restore","id":123}
→ 200 {"ok":true,"changed":true,"stats":{...}}

POST /api/memory {"action":"delete","id":123}
→ 200 {"ok":true,"changed":true,"stats":{...}}
```

`changed=false` 表示当前状态已经满足目标状态（重复归档/重复恢复），不是 500。

## 4. 自动化

定向：

```text
PYTHONPATH=src python -m pytest \
  tests/test_memory.py \
  tests/test_memory_store_boundary.py \
  tests/test_routes_sweep.py::test_post_memory_add_search_delete \
  tests/test_settings_shelf_actions.py::test_memory_add_then_search \
  tests/test_ui_browser.py::test_memory_archive_and_restore_round_trip -q
```

结果：**53 passed**。

新增浏览器回归：390px 下真实点选「记忆 → 添加 → 归档 → 恢复」，归档徽章出现后消失，原文仍在。

前端构建产物：`dist/assets/index-D_P5xQ2T.js`（451.70 kB，gzip 130.85 kB）、`dist/assets/index-Brcxvu1P.css`（97.70 kB，gzip 17.68 kB）。

## 5. 生产部署

- Ops 作业：`1797048451291`
- 时间戳：`20261212-120730`
- 生产 `/api/status`：`version=1.5.46`、`model=glm-5.3-flashx-DR`、`model_status.ready=true`
- 生产记忆截图：`docs/mvp/screenshots/mobile-memory-archived-prod-1.5.46.png`

生产 API 实测（测试条目用后即删，未触碰用户原有记忆）：

```text
add     → 200, id=1797048544192
archive → 200, changed=true, status=archived
restore → 200, changed=true, status=active
archive → 200, changed=true
delete  → 200, changed=true, leftover=false
```

生产 UI 实测（390×844，登录态）：

- 记忆页新增测试条目 → 点「归档」→ 条目保留并出现「已归档」徽章。
- 点「恢复」→ 徽章消失、条目回到启用状态。
- 再归档 → 点「彻底删除」→ 条目消失。
- 无 `pageerror`。

## 6. 全量测试

```text
PYTHONPATH=src python -m pytest -q
```

结果：**2341 passed, 17 skipped, 3 warnings，1093.47s（18:13）**。

新增回归：`tests/test_memory.py` 归档/恢复版本递增、`tests/test_routes_sweep.py` HTTP 状态流转、`tests/test_ui_browser.py::test_memory_archive_and_restore_round_trip` 浏览器回环。
