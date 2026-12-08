"""M1 模型能力契约。

这不是新的横向层，而是 L0/L3/L6/L7 共享的一张能力表：
模型能做什么、做不到什么，由 ModelProfile 声明，Provider 执行时归一化，
上下文/工具/编排层只读这张表。审批（允不允许）与上下文（给它看什么）
不在这张表里，三者保持正交。
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ReasoningLevel = Literal["low", "medium", "high"]
StructuredOutput = Literal["json", "json_schema", "tool", "none"]

_REASONING_MODELS = re.compile(
    r"(?:^|[/_-])(?:o1|o3|o4|gpt-5|gpt-4\.1|deepseek-(?:reasoner|v3\.1)|"
    r"glm-[45](?:\.\d)?|qwen3|kimi-k2|claude-(?:opus|sonnet)-4|gemini-2\.5)",
    re.I,
)


class ModelCapabilities(BaseModel):
    """A small, serializable contract — not a model catalog.

    ``reasoning_levels=[]`` means "this endpoint accepts no effort parameter";
    Spark then sends no ``reasoning_effort`` at all instead of probing for a 400.
    """

    model_config = ConfigDict(extra="forbid")

    reasoning_levels: list[ReasoningLevel] = Field(
        default_factory=lambda: list[ReasoningLevel](("low", "medium", "high"))
    )
    default_reasoning: ReasoningLevel = "medium"
    native_tools: bool = True
    structured_output: StructuredOutput = "json"
    context_window: int | None = Field(default=None, ge=1024, le=10_000_000)

    @field_validator("reasoning_levels")
    @classmethod
    def _dedupe_levels(cls, value: list[str]) -> list[str]:
        return list(dict.fromkeys(value))

    @model_validator(mode="after")
    def _keep_default_supported(self) -> "ModelCapabilities":
        if self.reasoning_levels and self.default_reasoning not in self.reasoning_levels:
            self.default_reasoning = self.reasoning_levels[0]
        return self

    def resolve_reasoning(self, requested: str | None) -> str | None:
        """Clamp a user/task effort to what the model actually advertises.

        Order mirrors Codex/ZCode: exact request → model default → first
        supported level. Empty list means "no reasoning parameter".
        """
        if not self.reasoning_levels:
            return None
        if requested in self.reasoning_levels:
            return requested
        if self.default_reasoning in self.reasoning_levels:
            return self.default_reasoning
        return self.reasoning_levels[0]


def infer_capabilities(provider: str, model: str) -> ModelCapabilities:
    """Conservative defaults for new profiles.

    Unknown model names get no reasoning parameter: one less guaranteed 400.
    The profile editor can still opt in explicitly.
    """
    provider = (provider or "").strip().lower()
    if provider in {"mock", "unavailable"}:
        return ModelCapabilities(
            reasoning_levels=[], native_tools=provider == "mock", structured_output="json"
        )
    if provider == "llama_cpp":
        # Local GGUF uses prompt-injected tool schemas, not native tool calls.
        return ModelCapabilities(reasoning_levels=[], native_tools=False)
    levels: list[ReasoningLevel] = (
        ["low", "medium", "high"] if _REASONING_MODELS.search(model or "") else []
    )
    return ModelCapabilities(reasoning_levels=levels)


def effective_context_limit(cfg: Any) -> int:
    """Model-declared context window wins over the global default.

    Kept duck-typed so core tests can keep using lightweight config stubs.
    """
    provider = getattr(cfg, "provider", None)
    caps = getattr(provider, "capabilities", None)
    window = getattr(caps, "context_window", None)
    if isinstance(window, int) and window >= 1024:
        return window
    context = getattr(cfg, "context", None)
    return int(getattr(context, "max_context_tokens", 32768) or 32768)


__all__ = [
    "ModelCapabilities",
    "ReasoningLevel",
    "StructuredOutput",
    "effective_context_limit",
    "infer_capabilities",
]
