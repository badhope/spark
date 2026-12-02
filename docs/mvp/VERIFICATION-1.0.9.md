# Spark 1.0.9 验收记录

日期：2026-12-03
分支：`mvp/1.0`
范围：Provider 适配器契约测试、首次引导文案修正、进程超时清理修复、全量测试基线补齐。用户主流程不变。

## 1. 本次推进

- 新增 `tests/test_provider_local_http.py`：用本地回环 HTTP 端点走真实 LiteLLM 路径，覆盖流式文本、usage 尾帧、工具调用参数聚合，以及 `/v1/chat/completions` 请求格式。
- 首次引导的“默认 suggest”旧说明改为默认 `full-auto`：写文件、跑命令直接执行，可在 Agent 页关闭后回到逐项审批。
- 全量测试补齐控制面与办公导出依赖，收集阶段不再出现 10 个 `ModuleNotFoundError`。
- 修复 `run_bounded` 的 POSIX 超时清理：子进程以独立会话启动，`killpg` 只作用于子进程树。此前缺少可选 `psutil` 时会误杀调用方进程组，导致 pytest 无输出终止；现在 `tests/test_proc.py` 9 项全部通过。
- 修正两处过期断言：本地 `.spark.toml` 不能覆盖用户 `full-auto`；`full-auto` 下无待审批的 `POST /api/approval` 返回 `200 {"handled": false, "note": "approval_disabled"}`。

## 2. 自动化

Provider 契约：

```bash
.venv/bin/python -m pytest tests/test_provider_local_http.py -q
```

结果：**2 passed**。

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

进程工具：

```bash
.venv/bin/python -m pytest tests/test_proc.py -q
```

结果：**9 passed**。

全量：收集 **1,954 tests，0 collection error**。按 11 个分片独立进程执行（半 A 使用 `-n 3 --dist loadfile`，其余按文件组串行），规避单命令 300s 上限：

| 分片 | 结果 |
| --- | --- |
| halfA | 982 passed, 12 skipped |
| B1_1 | 139 passed |
| B1_2 | 89 passed |
| B1_3 | 107 passed |
| B1_4 | 44 passed, 1 skipped |
| B1_5 | 99 passed |
| B2_1 | 79 passed |
| B2_2 | 91 passed |
| B2_3 | 141 passed |
| B2_4 | 91 passed |
| B2_5 | 79 passed |
| **合计** | **1,941 passed, 13 skipped, 0 failed** |

前端：

```bash
cd web && npm run check:i18n && npm run build
```

结果：i18n 闸门通过（455 keys aligned、400 个 `t()` 调用解析、无硬编码中文 UI）；构建 383 modules，主包 274.93KB（gzip 83.04KB），SettingsModal 44.36KB。

## 3. 真实 Provider 路径

用本地回环 OpenAI 兼容端点启动 Spark Web：

```bash
SPARK_BASE_URL=http://127.0.0.1:8767/v1 \
SPARK_MODEL=stub-model \
SPARK_API_KEY=sk-test \
.venv/bin/python -m spark web --provider openai_compat --model stub-model --port 8124
```

`GET /api/status` 返回：

- `provider = openai_compat`
- `demo_mode = false`
- `has_api_key = true`
- `model = stub-model`

桌面 1440×900 与手机 390×844 均收到流式回复，模型标签为 `stub-model`，不再显示 Mock。

- 桌面截图：`docs/mvp/screenshots/desktop-real-provider-1.0.9.png`
- 手机截图：`docs/mvp/screenshots/mobile-real-provider-1.0.9.png`

## 4. 边界

- 本地回环端点只验证 Provider 适配器与 Web 流式链路，不代表外部 Provider 的密钥、配额、网络与模型行为。
- 外部真实 Provider 仍未接 Key；`tests/test_real_provider_smoke.py` 仍按 `SPARK_REAL_BASE` 显式启用。
- 默认 `full-auto`、deny 规则、保护路径、沙箱与检查点回滚未改。
- 服务器保持下线，本次不部署。
