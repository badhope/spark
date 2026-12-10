# 1.5.16 验收记录

日期：2026-12-10

## 变更范围

- VS Code 扩展骨架：`extensions/vscode/`（登录、内联改写、diff 预览、显式应用、手动 NES）。
- Phase 3 执行计划：`docs/PHASE-3-EXECUTION-PLAN.md`。
- Phase 2 最终裁决与配对成本基线：`docs/mvp/PHASE2-GATE-DECISION.md`、`docs/mvp/artifacts/local-baseline-3.json`。

## 验证

```bash
node --check extensions/vscode/extension.js
node --test extensions/vscode/test/*.test.js
PYTHONPATH=src python3 -m pytest tests/test_inline_edit.py tests/test_version_consistency.py -q
python3 -m ruff check src tests
```

- 扩展 URL 校验：3 项通过；`http` 仅允许 loopback，远程必须 `https`。
- 后端内联编辑接口未改行为；既有 `tests/test_inline_edit.py` 应全过。
- 版本一致性：VERSION、pyproject、README 徽标与验收链接均为 1.5.16。

## 未验证 / 边界

- 未在真实 VS Code 图形界面点完整链路；扩展的 diff/应用依赖 `POST /api/inline_edit` 返回真实模型结果，需在有可用模型的环境做首次人工验收。
- 未生成 `.vsix`；需要 `npx @vscode/vsce package`。
- Phase 3 接受率与 p95 门禁尚未开始测量。
