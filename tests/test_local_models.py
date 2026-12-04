"""Local GGUF path and MiniCPM/Qwen tool-call adapters."""

from __future__ import annotations

import json
from pathlib import Path

from spark.config import SparkConfig
from spark.core.context import system_prompt
from spark.providers.llama_cpp import (
    _filter_tools,
    _localize_tool_results,
    _needs_tools,
    parse_tool_calls,
)


def test_parse_minicpm_function_block() -> None:
    lt, gt = chr(60), chr(62)
    text = (
        lt + 'function name="read_file"' + gt
        + lt + 'param name="path"' + gt + "README.md" + lt + "/param" + gt
        + lt + "/function" + gt
    )
    calls, cleaned = parse_tool_calls(text)
    assert [c.name for c in calls] == ["read_file"]
    assert calls[0].arguments == {"path": "README.md"}
    assert cleaned == ""


def test_parse_qwen_json_tool_block_and_keep_prose() -> None:
    lt, gt = chr(60), chr(62)
    text = "我先看一下。" + lt + "tool_call" + gt + '{"name":"shell","arguments":{"command":"pwd"}}' + lt + "/tool_call" + gt
    calls, cleaned = parse_tool_calls(text)
    assert [c.name for c in calls] == ["shell"]
    assert calls[0].arguments == {"command": "pwd"}
    assert "我先看一下" in cleaned


def test_preflight_blocks_missing_local_file(monkeypatch) -> None:
    from spark.providers.errors import provider_preflight

    cfg = SparkConfig()
    cfg.provider.name = "llama_cpp"
    cfg.provider.model = str(Path("/tmp") / "definitely-not-here.gguf")
    issue = provider_preflight(cfg, live_provider=object())
    assert issue is not None
    assert issue.code == "local_model_missing"
    assert "GGUF" in issue.hint


def test_parse_qwen35_function_equals_block() -> None:
    lt, gt = chr(60), chr(62)
    text = (
        lt + "function=read_file" + gt + "\n"
        + lt + "parameter=path" + gt + "\nREADME.md\n" + lt + "/parameter" + gt + "\n"
        + lt + "/function" + gt
    )
    calls, cleaned = parse_tool_calls(text)
    assert [c.name for c in calls] == ["read_file"]
    assert calls[0].arguments == {"path": "README.md"}
    assert cleaned.strip() == ""


def test_local_provider_uses_compact_prompt(tmp_path: Path) -> None:
    cfg = SparkConfig()
    cfg.provider.name = "llama_cpp"
    cfg.agent.sandbox_mode = "workspace"
    prompt = system_prompt(tmp_path, cfg)
    assert "工具结果" in prompt
    assert "## Tools" not in prompt
    # 1B 模型不该被技能目录/子代理清单/仓库地图淹没
    assert "## Skills" not in prompt
    assert len(prompt) < 3000


def test_local_tool_result_is_flattened_before_followup() -> None:
    payload = json.dumps(
        {"path": "/tmp/README.md", "content": "# Title\n\nbody", "total_lines": 3},
        ensure_ascii=False,
    )
    messages = [
        {"role": "system", "content": "s"},
        {"role": "tool", "content": payload, "tool_call_id": "call_1"},
    ]
    out = _localize_tool_results(messages)
    assert out[1]["content"] == "# Title\n\nbody"
    assert out[-1]["role"] == "user"
    assert "不要回复“收到”" in out[-1]["content"]


def test_local_tool_schema_is_limited_to_core_verbs() -> None:
    names = ["read_file", "list_dir", "run_tests", "lsp_rename", "browser_open", "task", "web_search"]
    tools = [{"type": "function", "function": {"name": name, "description": name}} for name in names]
    out = _filter_tools(tools)
    kept = {t["function"]["name"] for t in out}
    assert {"read_file", "list_dir", "run_tests", "web_search"} <= kept
    assert "lsp_rename" not in kept
    assert "browser_open" not in kept
    assert "task" not in kept


def test_only_action_prompts_expose_tools() -> None:
    from spark.models import ChatMessage, ToolCall

    tools = [{"type": "function", "function": {"name": "read_file", "description": "r"}}]
    math = _needs_tools([ChatMessage(role="user", content="计算 12345 * 6789，只给结果。")], tools)
    assert math == []
    chat = _needs_tools([ChatMessage(role="user", content="你好，介绍一下你自己。")], tools)
    assert chat == []
    read = _needs_tools([ChatMessage(role="user", content="请读取 README.md 并总结。")], tools)
    assert read == tools
    followup = _needs_tools(
        [
            ChatMessage(role="user", content="看下这个文件"),
            ChatMessage(role="assistant", content="", tool_calls=[ToolCall(id="c", name="read_file", arguments={})]),
        ],
        tools,
    )
    assert followup == tools


def test_hallucinated_tool_name_is_not_executed() -> None:
    import asyncio

    from spark.models import ChatMessage
    from spark.providers.llama_cpp import LlamaCppProvider

    provider = LlamaCppProvider("/tmp/fake.gguf")
    lt, gt = chr(60), chr(62)
    provider._generate = lambda messages, tools, effort: {  # type: ignore[method-assign]
        "choices": [
            {
                "message": {
                    "content": (
                        lt + 'function name="run_tests"' + gt
                        + lt + 'param name="cmd"' + gt + "pwd" + lt + "/param" + gt
                        + lt + "/function" + gt
                    )
                }
            }
        ]
    }
    msgs = [ChatMessage(role="user", content="计算 12345 * 6789")]
    out = asyncio.run(_collect(provider.stream(msgs, [{"type": "function", "function": {"name": "read_file"}}])))
    assert [d.type for d in out] == ["end"]


async def _collect(agen):
    return [item async for item in agen]
