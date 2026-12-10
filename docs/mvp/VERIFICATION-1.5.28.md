# 1.5.28 验收：内联独立模型 + TTFT/token 复测

日期：2026-12-10

## 变更

- 新增 `provider.inline_model`，内联编辑和预热可走独立模型。
- 模型原样回显选区时返回 `ok=false` / `unchanged=true`，不再把“没改”当成功；围栏内旁白、以及“先回显旧代码再写解释再给新代码”的旁白都会剥离。
- 设置页“模型 → 高级”可填写内联编辑模型；留空复用主模型。
- `/api/inline_edit` 返回实际使用的 `model`。
- 内联单次调用硬超时 12s，避免网关挂起时客户端等 30s。
- 生产内联改用 `deepseek-v4.1-flash`；30 次 HTTP 实测 29/30 成功、p50 2.85s、p95 4.36s、未修改回显 0 次。

## 本地验证

- `tests/test_provider_config.py`、`tests/test_inline_edit.py`、`tests/test_p1_provider_resilience.py`：25 passed。
- `web npm run build`：通过。

## 线上验证

见 `docs/mvp/MODEL-TTFT-TOKEN-2026-12-10.md` 的 TTFT 与内联对比数据；部署后用生产接口复验内联返回 `glm-5.1`。

## 未完成

- 真人内联接受率仍未测，`matched` 不能替代。
- 全量 2285 项测试未跑完；本轮只跑改动相关回归。
- `Agents-A1` 作为主 Agent 的工具调用质量还需要一轮真实任务观察。
