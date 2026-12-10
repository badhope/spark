# 1.5.23 验收记录

日期：2026-12-10

## 新增

- 设置页“扫描全部模型，建立轮换池”：并发探活端点模型，过滤 embedding、语音、图片等非对话项，跳过额度耗尽，选出主模型与最多 8 个后备。
- `POST /api/models/auto-select` 新增 `include_all` 与 `max_fallbacks`；全量模式最多 24 个候选、90 秒超时。
- 任意 429 立即切下一个模型，不再退避 1+2+4 秒；空回答回退继续沿后备链前进。

## 实测

生产端点 `https://xingji.badhope.top/v1` 当前声明 242 个模型。全量扫描前 24 个对话候选：

- 首个可用：`Agents-A1`（1.6s，工具调用通过）；但它会把推理旁白写进正文，生产主模型改用同批通过的 `glm-5.1`（1.7s，工具调用通过，内联输出干净）。
- 生产轮换池：`glm-5.1` + `glm-5.3-flash`、`deepseek-v4.1-flash`、`kimi-k3`、`Agents-A1`、`agnes-2.5-flash`、`bailu-2.8`、`claude-fable-5`、`Atria-Dawn`。
- 额度耗尽被跳过：`agnes-3.0-flash`、`bailu-2.7-free` 等。
- 显式工具调用探针通过：`Agents-A1`、`glm-5.1`、`glm-5.3-flash`、`deepseek-v4.1-flash`、`kimi-k3`。

## 验证

```bash
PYTHONPATH=src python3 -m pytest tests/test_model_auto_select.py tests/test_p1_provider_resilience.py -q
python3 -m ruff check src/spark tests
cd web && npm run check:i18n && npm run build
```

7 项选模测试、9 项 provider 韧性测试、10 项内联编辑测试通过；i18n 1011 键对齐；前端构建通过；生产连续两次内联实测 3.3s / 1.9s，输出均只剩正确代码。

## 边界

- 全量扫描只探活前 24 个非 embedding/语音/图片模型，不是把 242 个全部跑一遍；避免探测本身消耗过多额度与时间。
- 探活只验证“能回答、可调工具”，不做代码质量评分。
- 后备链是单个请求内的切换；8 个后备都不可用时仍会报错，需等额度重置或换端点。
