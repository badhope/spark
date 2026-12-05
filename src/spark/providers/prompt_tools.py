"""提示词工具协议：给没有原生 tools 字段的模型用。

OpenAI-compatible 端点只有 ``native_tools=false`` 时才走这里：
schema 进 system prompt，模型用 ``<tool_call>{"name":...,"arguments":...}</tool_call>``
回答；解析回 :class:`ToolCall`。与 llama.cpp 的 XML 解析共用同一套实现，
避免两套协议漂移。
"""

from __future__ import annotations

import html
import json
import re
from typing import Any

from spark.models import ChatMessage, ToolCall

LT = chr(60)
GT = chr(62)
TOOL_OPEN = LT + "tool_call" + GT
TOOL_CLOSE = LT + "/tool_call" + GT

_FUNC_RE = re.compile(LT + r'function\s+name="([^"^>]+)"\s*' + GT + r"(.*?)" + LT + r"/function" + GT, re.S)
_PARAM_RE = re.compile(LT + r'param\s+name="([^"^>]+)"\s*' + GT + r"(.*?)" + LT + r"/param" + GT, re.S)
_JSON_BLOCK_RE = re.compile(TOOL_OPEN + r"\s*(\{.*?\})\s*" + TOOL_CLOSE, re.S)
_FUNC_EQ_RE = re.compile(LT + r"function=([^\s>]+)\s*" + GT + r"(.*?)" + LT + r"/function" + GT, re.S)
_PARAM_EQ_RE = re.compile(LT + r"parameter=([^\s>]+)\s*" + GT + r"(.*?)" + LT + r"/parameter" + GT, re.S)


def _coerce(raw: str) -> Any:
    text = raw.strip()
    if text.startswith("<![CDATA[") and text.endswith("]]>"):
        text = text[9:-3].strip()
    text = html.unescape(text)
    try:
        return json.loads(text)
    except ValueError:
        return text


def render(tools: list[dict]) -> str:
    """System-prompt block: schemas first, then exactly one output contract."""
    if not tools:
        return ""
    lines = [
        "# Tools",
        "You may call one or more functions to assist with the user query.",
        "Available functions are inside the tools block:",
        LT + "tools" + GT,
    ]
    for tool in tools:
        fn = tool.get("function") if isinstance(tool, dict) else None
        if isinstance(fn, dict):
            lines.append(json.dumps({"type": "function", "function": fn}, ensure_ascii=False))
    lines.extend([
        LT + "/tools" + GT,
        "When you need to act, output one or more call blocks and no prose around them:",
        TOOL_OPEN + '{"name":"tool_name","arguments":{"argument":"value"}}' + TOOL_CLOSE,
        "Arguments must be a JSON object matching the schema. Never invent a tool name.",
    ])
    return "\n".join(lines)


def format_call(call: ToolCall) -> str:
    """Render a past assistant call back into prompt form (multi-turn replay)."""
    payload = json.dumps(
        {"name": call.name, "arguments": call.arguments or {}},
        ensure_ascii=False,
        default=str,
    )
    return TOOL_OPEN + payload + TOOL_CLOSE


def to_messages(messages: list[ChatMessage], tools: list[dict]) -> list[ChatMessage]:
    """Convert native tool history into text-only history + schema block.

    The remote endpoint may reject ``tool_calls``/``role=tool``. Tool results
    become user ``<tool_response>`` blocks, so assistant/tool pairing stays
    readable without relying on native fields.
    """
    block = render(tools)
    out: list[ChatMessage] = []
    injected = False
    for msg in messages:
        content = msg.content or ""
        if msg.role == "system" and block and not injected:
            content = (content + "\n\n" + block).strip()
            injected = True
        if msg.role == "summary":
            out.append(ChatMessage(role="user", content="<conversation_summary>" + content + "</conversation_summary>"))
        elif msg.role == "assistant" and msg.tool_calls:
            parts = [p for p in [content, *[format_call(c) for c in msg.tool_calls]] if p]
            out.append(ChatMessage(role="assistant", content="\n".join(parts)))
        elif msg.role == "tool":
            out.append(ChatMessage(role="user", content=LT + "tool_response" + GT + content + LT + "/tool_response" + GT))
        else:
            if msg.images:
                content = (content + "\n[image omitted: text-only tool protocol]").strip()
            out.append(ChatMessage(role=msg.role, content=content))
    if block and not injected:
        out.insert(0, ChatMessage(role="system", content=block))
    return out


def parse(text: str) -> tuple[list[ToolCall], str]:
    """Parse all call formats, strip them from prose, return ``(calls, clean)``."""
    calls: list[ToolCall] = []
    for m in _FUNC_RE.finditer(text):
        args = {pm.group(1).strip(): _coerce(pm.group(2)) for pm in _PARAM_RE.finditer(m.group(2))}
        if m.group(1).strip():
            calls.append(ToolCall(id=f"call_prompt_{len(calls)}", name=m.group(1).strip(), arguments=args))
    for m in _FUNC_EQ_RE.finditer(text):
        args = {pm.group(1).strip(): _coerce(pm.group(2)) for pm in _PARAM_EQ_RE.finditer(m.group(2))}
        if m.group(1).strip():
            calls.append(ToolCall(id=f"call_prompt_{len(calls)}", name=m.group(1).strip(), arguments=args))
    for m in _JSON_BLOCK_RE.finditer(text):
        try:
            obj = json.loads(m.group(1))
        except ValueError:
            continue
        if not isinstance(obj, dict):
            continue
        name = str(obj.get("name") or "").strip()
        args = obj.get("arguments") or obj.get("parameters") or {}
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                args = {"value": args}
        if name:
            calls.append(
                ToolCall(
                    id=f"call_prompt_{len(calls)}",
                    name=name,
                    arguments=args if isinstance(args, dict) else {},
                )
            )
    cleaned = _FUNC_RE.sub("", text)
    cleaned = _FUNC_EQ_RE.sub("", cleaned)
    cleaned = _JSON_BLOCK_RE.sub("", cleaned)
    cleaned = cleaned.replace(TOOL_OPEN, "").replace(TOOL_CLOSE, "").strip()
    return calls, cleaned


def allowed(calls: list[ToolCall], tools: list[dict]) -> list[ToolCall]:
    """Never execute a hallucinated name outside the supplied schemas."""
    names = {
        str((tool.get("function") or {}).get("name") or "")
        for tool in tools
        if isinstance(tool, dict) and isinstance(tool.get("function"), dict)
    }
    return [call for call in calls if call.name in names]


__all__ = [
    "TOOL_OPEN",
    "TOOL_CLOSE",
    "allowed",
    "format_call",
    "parse",
    "render",
    "to_messages",
]
