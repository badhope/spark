# 1.5.19 验收记录

日期：2026-12-10

## 修复

`OpenAICompatProvider._request_with_retries` 遇到 `429 + free_quota_exhausted` 立即返回，交给目标链切 fallback，不再等 1+2+4 秒。普通 429/5xx 仍按原策略重试。

## 验证

```bash
PYTHONPATH=src python3 -m pytest tests/test_p1_provider_resilience.py -q
```

8 项通过；新增测试断言额度耗尽只调用主模型一次。

## 生产

部署后用 Agnes 复测 `/api/inline_edit`，记录实际耗时与输出。
