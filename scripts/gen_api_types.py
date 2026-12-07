#!/usr/bin/env python3
"""从 OpenAPI 合同生成前端 TypeScript 类型。

单一事实来源是 `spark.web.api_spec`：它用 pydantic 声明核心 JSON API 的
响应模型，`GET /api/openapi.json` 对外提供同一份 schema。本脚本把这批
components 转成 `web/src/api-types.ts`，让前端不再手抄第二套类型。

用法::

    python3 scripts/gen_api_types.py           # 写入文件
    python3 scripts/gen_api_types.py --check   # 只校验是否与合同同步（CI 用）

只依赖标准库 + 项目自身的 pydantic 模型，不需要 FastAPI 运行服务。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

OUT = ROOT / "web" / "src" / "api-types.ts"

HEADER = """// 本文件由 scripts/gen_api_types.py 生成，请勿手改。
// 事实来源：src/spark/web/api_spec.py → GET /api/openapi.json
/* eslint-disable */


"""


def _ts_type(schema: dict, *, indent: str = "") -> str:
    if not schema:
        return "unknown"
    if "$ref" in schema:
        return schema["$ref"].rsplit("/", 1)[-1]
    for key in ("anyOf", "oneOf"):
        if key in schema:
            variants = [_ts_type(item, indent=indent) for item in schema[key]]
            # `X | null` 比 `X | unknown` 更有用：pydantic 的可选字段常落成 anyOf。
            uniq = []
            for variant in variants:
                if variant not in uniq:
                    uniq.append(variant)
            return " | ".join(uniq) or "unknown"
    if "enum" in schema:
        return " | ".join(json.dumps(str(value), ensure_ascii=False) for value in schema["enum"]) or "string"
    if "const" in schema:
        return json.dumps(str(schema["const"]), ensure_ascii=False)
    kind = schema.get("type")
    if kind == "array":
        inner = _ts_type(schema.get("items") or {}, indent=indent)
        return f"{inner}[]" if " " not in inner else f"({inner})[]"
    if kind == "object" or "properties" in schema:
        props = schema.get("properties")
        if not props:
            extra = schema.get("additionalProperties")
            if isinstance(extra, dict):
                return f"Record<string, {_ts_type(extra, indent=indent)}>"
            return "Record<string, unknown>"
        required = set(schema.get("required") or [])
        lines = ["{"]
        for name, prop in props.items():
            optional = "" if name in required else "?"
            lines.append(f"{indent}  {json.dumps(name)}{optional}: {_ts_type(prop, indent=indent + '  ')}")
        extra = schema.get("additionalProperties")
        if isinstance(extra, dict):
            lines.append(f"{indent}  [key: string]: {_ts_type(extra, indent=indent + '  ')}")
        elif extra is True:
            lines.append(f"{indent}  [key: string]: unknown")
        lines.append(f"{indent}}}")
        return "\n".join(lines)
    if kind == "string":
        return "string"
    if kind in {"integer", "number"}:
        return "number"
    if kind == "boolean":
        return "boolean"
    if kind == "null":
        return "null"
    return "unknown"


def _emit_schema(name: str, schema: dict) -> str:
    if "enum" in schema:
        return f"export type {name} = {_ts_type(schema)}\n"
    if "$ref" in schema or "anyOf" in schema or "oneOf" in schema:
        return f"export type {name} = {_ts_type(schema)}\n"
    body = _ts_type(schema, indent="")
    if body.startswith("{"):
        return f"export interface {name} {body}\n"
    return f"export type {name} = {body}\n"


def build() -> str:
    from spark.web.api_spec import openapi_schema

    spec = openapi_schema()
    schemas: dict[str, dict] = (spec.get("components") or {}).get("schemas") or {}
    chunks = [HEADER]
    for name, schema in sorted(schemas.items()):
        chunks.append(_emit_schema(name, schema))
        chunks.append("\n")

    # 端点 → 成功响应类型，供前端手写 fetch 时查表，不用再猜返回结构。
    routes: dict[str, dict[str, str]] = {}
    for path, operations in sorted((spec.get("paths") or {}).items()):
        for method, operation in operations.items():
            responses = operation.get("responses") or {}
            ok = next((resp for code, resp in responses.items() if str(code).startswith("2")), None)
            if not ok:
                continue
            content = ((ok.get("content") or {}).get("application/json") or {})
            schema = content.get("schema") or {}
            op_id = operation.get("operationId") or f"{method}_{path}"
            routes.setdefault(op_id, {})["method"] = method.upper()
            routes[op_id]["path"] = path
            routes[op_id]["response"] = _ts_type(schema) if schema else "unknown"
    chunks.append("/** 端点 → 成功响应类型（operationId 来自 OpenAPI）。 */\n")
    chunks.append("export const API_ROUTES = {\n")
    for op_id, info in sorted(routes.items()):
        chunks.append(
            f'  {json.dumps(op_id)}: {{ method: {json.dumps(info["method"])}, path: {json.dumps(info["path"])}, response: null as unknown as {info["response"]} }},\n'
        )
    chunks.append("} as const\n")
    return "".join(chunks)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="只校验，不写文件")
    args = parser.parse_args()
    generated = build()
    if args.check:
        current = OUT.read_text(encoding="utf-8") if OUT.exists() else ""
        if current != generated:
            print(f"api-types.ts 与 OpenAPI 合同不同步，请运行 python3 scripts/gen_api_types.py\n输出：{OUT}")
            return 1
        print("api-types.ts 与 OpenAPI 合同同步")
        return 0
    OUT.write_text(generated, encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} ({len(generated)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
