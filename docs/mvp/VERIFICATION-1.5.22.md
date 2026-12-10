# 1.5.22 验收记录

日期：2026-12-10

## 新增

- `/api/inline_edit/warmup`：mock/provider 真实调用一次 NES 形状的请求，返回 `latency_ms`；不写文件。单测断言临时目录仍为空。
- 扩展连接后预热（10 分钟节流），减少首次编辑 8.6s 冷启动；连接失败时静默，不影响编辑。
- `Spark: NES 使用统计`：展示/接受/忽略计数与接受率，存在 `globalState`，不涉及文件内容。
- `.vsix` 离线打包脚本；当前产物 `extensions/vscode/dist/spark-inline-0.1.0.vsix`。
- 真人接受率评审页 `evals/inline/review.html`，本地打开、载入基准 JSON。

## 验证

```bash
PYTHONPATH=src python3 -m pytest tests/test_inline_edit.py tests/test_routes_sweep.py -q
node --check extensions/vscode/extension.js
node --test extensions/vscode/test/*.test.js
python3 -m ruff check src tests
```

68 项 Python 测试通过，9 项 Node 测试通过，ruff 通过。

## 边界

- 预热只在进程/模型热起来后有效；免费额度耗尽时预热也只会返回 `ok:false`，不能变出额度。
- 真人接受率尚未评审；`review.html` 是采集工具，不是结果。
- `.vsix` 未在真实 VS Code 安装验证。
