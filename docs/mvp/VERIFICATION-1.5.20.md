# 1.5.20 验收记录

日期：2026-12-10

## 修复

免费额度 429 同时识别 `free_quota_exhausted` 与中文“额度已用完”，命中即切 fallback，不再等待 1/2/4 秒退避。回归测试改用中文文案，确保覆盖生产网关实际返回。

## 验证

```bash
PYTHONPATH=src python3 -m pytest tests/test_p1_provider_resilience.py -q
```

8 项通过。待部署后复测 `/api/inline_edit` 耗时。
