from __future__ import annotations

import logging

from spark.config import PROVIDER_NAMES, SparkConfig, require_api_key
from spark.errors import ConfigError
from spark.providers.base import Provider
from spark.providers.llama_cpp import LlamaCppProvider
from spark.providers.mock import MockProvider, UnavailableProvider
from spark.providers.openai_compat import OllamaProvider, OpenAICompatProvider

logger = logging.getLogger(__name__)


def create_provider(cfg: SparkConfig, mock: MockProvider | None = None) -> Provider:
    # 单一事实来源：provider 名称来自 config 的 ProviderName 字面量，
    # 这里不再手抄一份，避免新增后端时两处清单漂移。
    valid = PROVIDER_NAMES
    if cfg.provider.name not in valid:
        raise ValueError(
            f"Unknown provider '{cfg.provider.name}'. "
            f"Valid options: {', '.join(valid)}"
        )
    if cfg.provider.name == "mock":
        return mock or MockProvider(capabilities=cfg.provider.capabilities)
    if cfg.provider.name == "llama_cpp":
        provider = LlamaCppProvider(
            cfg.provider.model, capabilities=cfg.provider.capabilities
        )
        cfg.provider.capabilities = provider.capabilities
        return provider
    try:
        key = require_api_key(cfg)
    except ConfigError as exc:
        logger.error(
            "配置不可用（provider=%s）：%s；不会回退到 Mock 演示模型。",
            cfg.provider.name,
            exc,
        )
        return UnavailableProvider(str(exc), capabilities=cfg.provider.capabilities)
    if cfg.provider.name == "ollama":
        base = cfg.provider.base_url
        if not base or base == "https://api.deepseek.com/v1":
            base = "http://127.0.0.1:11434/v1"
        return OllamaProvider(
            base, cfg.provider.model, key, capabilities=cfg.provider.capabilities
        )
    native = str(cfg.provider.name) if cfg.provider.name != "openai_compat" else ""
    return OpenAICompatProvider(
        cfg.provider.base_url,
        cfg.provider.model,
        key or "",
        fallback_models=getattr(cfg.provider, "fallback_models", None),
        api_keys=getattr(cfg.provider, "api_keys", None),
        stream_stall_timeout=float(
            getattr(cfg.provider, "stream_stall_timeout_sec", 30) or 30
        ),
        thinking=getattr(cfg.provider, "thinking", "default"),
        native=native,
        prompt_cache=native == "anthropic",
        responses_api=native == "openai",
        capabilities=cfg.provider.capabilities,
    )
