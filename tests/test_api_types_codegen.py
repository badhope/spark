"""P0-1 门禁：前端类型必须由 OpenAPI 合同生成，不允许再手抄。

CI 里 `scripts/gen_api_types.py --check` 是同一件事的 shell 版本；这里
把它搬进 pytest，本地跑测试就能发现「改了 api_spec 忘了重生成」。
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "gen_api_types.py"
TARGET = ROOT / "web" / "src" / "api-types.ts"


def _load_generator():
    spec = importlib.util.spec_from_file_location("gen_api_types", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_api_types_file_is_generated_from_contract() -> None:
    generator = _load_generator()
    generated = generator.build()
    assert TARGET.exists(), "缺少 web/src/api-types.ts，请运行 python3 scripts/gen_api_types.py"
    assert TARGET.read_text(encoding="utf-8") == generated, (
        "api-types.ts 与 OpenAPI 合同不同步，请运行 python3 scripts/gen_api_types.py"
    )


def test_api_types_covers_core_models_and_routes() -> None:
    generator = _load_generator()
    generated = generator.build()
    # 合同里至少要有这几个核心响应模型，否则说明 schema 退化到空壳。
    for name in ("ModelProfile", "StatusInfo", "SessionRow", "CheckpointsResponse"):
        assert f"export interface {name}" in generated or f"export type {name} =" in generated
    assert "API_ROUTES" in generated
    assert "headers[" not in generated
