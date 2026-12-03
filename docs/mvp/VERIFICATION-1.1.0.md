# Spark 1.1.0 验收记录

> 历史记录：本轮的 `spark web` 从 Spark 源码仓库根目录启动，工作区因此指向了 Spark 自己的代码。该验收环境问题已在 1.1.1 修正，当前验收见 [`VERIFICATION-1.1.1.md`](VERIFICATION-1.1.1.md)。

日期：2026-12-03
分支：`mvp/1.0`
范围：真实外部 Provider 的 Web 端到端验收、真实工具调用与截图。用户主流程与安全边界不变。

## 1. 本次推进

- 真实 Provider 回到主路径：使用外部公网 OpenAI 兼容端点启动 Spark Web，`provider=openai_compat`、`demo_mode=false`、`model=free-ai`。
- 完整回合跑通：模型流式输出 → 调用 `list_dir` → 工具结果回填 → 模型给出最终回答。整个过程走真实网络与真实模型，不使用本地 stub。
- `tests/test_real_provider_smoke.py` 增加 Web Agent 用例：新建会话、读取 `/api/chat/stream` SSE、断言恰好一次 `tool_start`、`text_delta` 与 `done`。设置 `SPARK_REAL_BASE` 后执行。

## 2. 自动化

真实 Provider：

```bash
SPARK_REAL_BASE=http://127.0.0.1:8126 \
  .venv/bin/python -m pytest -q tests/test_real_provider_smoke.py
```

结果：**2 passed**（约 45.23s）。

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

结果：**65 passed**。

全量：收集阶段 **0 collection error**；执行结果 **1,941 passed、22 skipped、0 failed**（约 244.94s）。跳过项为需要真实外部条件或可选运行时的用例。

前端：

```bash
cd web && npm run check:i18n && npm run build
```

结果：i18n 闸门通过（455 keys aligned、400 个 `t()` 调用解析）；383 modules，主包 274.93KB（gzip 83.04KB），SettingsModal 44.36KB。

## 3. 外部真实端点

验收端点：`https://api.apiaifree.com/v1`，模型 `free-ai`，匿名免密，仅用于验收，不作为产品默认服务。

`GET /api/status`：

- `provider = openai_compat`
- `demo_mode = false`
- `has_api_key = true`
- `model = free-ai`
- `base_url = https://api.apiaifree.com/v1`

一次真实回合的事件序列：`tool_start` → `tool_end` → 14 个 `text_delta` → `turn_end` → `done`；工具名为 `list_dir`，结果回填后模型给出项目结构总结。浏览器记录耗时 18.3s，输入约 17.1k tokens、输出 77 tokens，上下文占用约 60%。

截图：

- 桌面 1440×900：`docs/mvp/screenshots/desktop-real-external-1.1.0.png`
- 手机 390×844：`docs/mvp/screenshots/mobile-real-external-1.1.0.png`

## 4. 边界

- 公开匿名端点只证明真实网络、流式与工具调用链路，不代表商业账号的配额、计费、区域网络和 SLA。
- 原生协议预设（Anthropic/OpenAI/Gemini/Azure/Bedrock）仍走 LiteLLM 适配，未在本版本接真实 Key 做 E2E。
- 默认 `full-auto`、deny 规则、保护路径、沙箱与检查点回滚未改。
- 服务器保持下线，本次不部署。
