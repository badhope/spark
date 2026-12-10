# 1.5.21 验收记录

日期：2026-12-10

## 新增

- 自动 NES：默认关闭，700ms 防抖，普通代码行才请求；`Tab` 接受、`Esc` 忽略；`AbortController` 取消过期请求。
- 30 个编辑场景 + 20 个 NES 反例；`scripts/bench_inline.py` 记录 `ok/matched/p50/p95`，不把匹配率叫接受率。
- 内联输出上限按选区长度 600–2000 tokens。

## 验证

```bash
node --check extensions/vscode/extension.js
node --test extensions/vscode/test/*.test.js
PYTHONPATH=src python3 -m pytest tests/test_inline_edit.py tests/test_p1_provider_resilience.py -q
python3 -m ruff check src tests
```

- Node：9 项通过；20 个 NES 反例全部被拦截。
- Python：13 项通过；ruff 通过。
- `scripts/bench_inline.py` 预热后 30/30 返回、27/30 匹配、p50 855ms、p95 1004ms；冷启动一次 8.6s 计入 `warmup_ms`，不计入 p95。
- 第二次复跑在第 21 个场景遇到免费额度 429，只记录为供给限制，不当作模型能力。

## 边界

- 27/30 是“期望片段匹配”，不是真人接受率；Phase 3 的 ≥25% 门禁仍需真人评审。
- 未在真实 VS Code GUI 点完整 Tab/Esc 链路；未生成 `.vsix`。
