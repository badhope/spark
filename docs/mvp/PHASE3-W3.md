# Phase 3 W3 记录：冷启动、取消与可安装产物

日期：2026-12-10

## 已交付

- `POST /api/inline_edit/warmup`：用一次 NES 形状的极小请求把 provider/模型热起来，只返回 `latency_ms`，不产生建议、不写文件；mock provider 单测断言临时目录为空。
- 扩展连接后自动预热，10 分钟节流；预热失败静默，不阻塞编辑。
- `Spark: NES 使用统计`：记录展示/接受/忽略次数与接受率，存 `globalState`，不记录文件内容。
- `extensions/vscode/build_vsix.sh`：离线生成 `.vsix`，不依赖 `@vscode/vsce`；产物 `dist/spark-inline-0.1.0.vsix`。
- `evals/inline/review.html`：本地打开，载入基准 JSON，逐条接受/拒绝，导出真人接受率 JSON。

## 验证

- Python：`tests/test_inline_edit.py`、`tests/test_routes_sweep.py` 共 68 项通过；ruff 通过。
- Node：9 项通过；20 个 NES 反例全部被守卫拦截。
- `.vsix` 结构已用 `unzip -l` 检查，包含 manifest、package.json、extension.js 与 lib。

## 没做到 / 没证明

- 预热成功路径未在生产复测：Agnes 免费额度已耗尽，生产 `/api/inline_edit` 现在返回 429/502；预热也只能返回 `ok:false`。冷启动 8.6s 仍是 W2 的记录，不能说已经消除。
- 取消只做到客户端 `AbortController` 断请求 + 过期建议不展示；服务端不写文件，因此没有“取消后写一半”的副作用，但没有真实弱网下的自动化回放。
- 真人接受率没有结果；`review.html` 是采集工具，不是数字。Phase 3 的 ≥25% 门禁仍未判定。
- `.vsix` 未在真实 VS Code 安装；只在容器里检查了包结构。

## 下一步

W4：额度恢复后复测预热前后首条耗时、用 `review.html` 采 30 条真人判定、在真实 VS Code 安装 `.vsix` 走一遍 Tab/Esc；三项都过再谈 Phase 3 收口。
