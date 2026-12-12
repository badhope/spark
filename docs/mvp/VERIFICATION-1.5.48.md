# Spark 1.5.48 验收记录：模型设置真实可切换

日期：2026-12-12  
版本：`1.5.48`  
上一版：`1.5.47`（前端生态替换与 A2A SDK 收口）  
状态：**已做完并上线**

## 1. 用户看到的问题

模型设置里能扫描出一长串模型，但选了模型后保存，当前会话仍然继续用旧模型。生产复现：

- 当前会话绑定档案「星极免费组」，模型为 `glm-5.3-flashx-DR`；
- 直接表单把模型改成 `glm-5.1-DR` 并保存；
- `/api/settings` 返回 200，但 `/api/status` 仍是 `glm-5.3-flashx-DR`，`model_runtime.session_profile_name` 仍是「星极免费组」。

根因不是模型端点，而是保存链路只清了全局 `cfg.active_profile_id`，没有清当前会话的 `model_profile_id`。`_loop_cfg_for_runtime` 看到旧绑定后，仍然按档案生成私有配置，把刚保存的直连模型覆盖掉。

## 2. 修复

### 后端

- `/api/settings` 检测 provider / base_url / model 目标变化；
- 目标变化时调用 `_clear_current_model_profile_binding`：
  - 清当前会话行 `model_profile_id`；
  - 把会话行 `model` 更新为新模型；
  - 清当前 runtime 的 `model_profile_id`；
- 只影响当前会话，其他会话的显式档案绑定保留；
- 保存失败时 `_rollback_settings` 恢复会话行与 runtime 绑定，避免半改状态。

### 前端

- 新增 `data-testid="model-discovered-select"`：扫描成功且模型数 > 0 时显示真实下拉，移动端可直接选择，选项带上下文长度；选中后写入模型字段，按底部「保存设置」生效。
- 原生 `<datalist>` 保留，作为手动输入的辅助，不再作为唯一入口。
- 档案「应用到当前会话」遇到未保存的直连编辑时，改为确认「丢弃并切换」，不再只显示一条无法继续操作的提示。

## 3. 验证

```text
python -m pytest -q tests/test_settings_backend_fixes.py::test_settings_direct_model_save_unbinds_current_session_profile
→ 1 passed

python -m pytest -q tests/test_ui_model_settings.py::test_scanned_models_are_visible_and_selectable_on_mobile
→ 1 passed

python -m pytest -q tests/test_settings_backend_fixes.py tests/test_settings_api.py tests/test_model_runtime_receipts.py tests/test_web_security_hardening.py
→ 107 passed

python -m pytest -q tests/test_ui_model_settings.py
→ 3 passed
```

最终全量：

```text
PYTHONPATH=src python -m pytest -q tests
→ 2334 passed, 18 skipped, 3 warnings in 924.89s (0:15:24)
```

前端：

```text
npm run lint
→ 0 error / 0 warning

npm run build
→ i18n gate: 1154 keys aligned, 1081 t() calls resolved
→ built in 17.32s
```

## 4. 生产复验

- Ops 作业：`1797075130083`（最终 UI 位置调整）
- 时间戳：`20261212-193208`
- 生产 `/api/status`：`version=1.5.48`，恢复后 `model=glm-5.3-flashx-DR`、`model_runtime.session_profile_name=星极免费组`
- 生产手机端真实流程（390×844）：
  1. 打开设置 → 模型 → 刷新模型，扫描出 150 个模型；
  2. 「从扫描结果选择」下拉可见，选择 `glm-5.1-DR`；
  3. 点「保存设置」，页面提示已保存并生效；
  4. `/api/status` 变为 `model=glm-5.1-DR`，`session_profile_name` 为空，证明直连保存已解除旧档案覆盖；
  5. 用档案「星极免费组」恢复，status 回到 `glm-5.3-flashx-DR`；
  6. `pageerror` 为空。
- 截图：
  - `docs/mvp/screenshots/mobile-model-switch-1.5.48.png`
  - `docs/mvp/screenshots/mobile-model-saved-1.5.48.png`

## 5. 产物

- `src/spark/web/_handlers_settings.py`：直连保存解除当前会话档案绑定 + 事务回滚；
- `web/src/components/SettingsModal.tsx`：扫描结果下拉；
- `web/src/components/ModelProfilesSection.tsx`：档案切换确认；
- `web/src/i18n.ts`：新增中英文案；
- `tests/test_settings_backend_fixes.py`、`tests/test_ui_model_settings.py`：回归测试；
- 版本：`src/spark/VERSION`、`pyproject.toml`、`web/package.json`、`web/package-lock.json`。

## 6. 边界

本轮只修「直连模型保存被旧会话档案覆盖」与「扫描结果不可选」；模型档案的多会话绑定语义保持不变。Web 框架/OpenAPI 仍是 `docs/roadmap/HARD-TODO/09-web-framework-and-openapi.md` 的硬边界，不在本轮冒充完成。
