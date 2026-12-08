"""API Key 的落盘策略：优先系统钥匙串，失败回退 0600 配置文件。

配置文件里的值是 ``keyring://spark/<slot>`` 时表示"真实密钥在系统钥匙串里"。加载配置时
统一解析回明文再交给 provider；解析不到（换机器、容器没有 Secret Service）时返回空串并
留下一条 warning，让用户重新填一次，而不是拿标记字符串去请求模型。
"""

from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)

KEYRING_PREFIX = "keyring://spark/"
_SERVICE = "spark"
_ENV = "SPARK_SECRET_STORE"


def _mode() -> str:
    return os.environ.get(_ENV, "auto").strip().lower() or "auto"


def _keyring():  # noqa: ANN202 - 第三方对象形状不稳定
    """返回可用的 keyring 模块；不可用/被禁用时返回 None。"""
    mode = _mode()
    if mode == "file":
        return None
    try:
        import keyring
        from keyring.backends.fail import Keyring as _FailKeyring
    except Exception:  # pragma: no cover - 未安装 keyring
        if mode == "keyring":
            logger.warning("SPARK_SECRET_STORE=keyring 但未安装 keyring；密钥将写入配置文件")
        return None
    backend = keyring.get_keyring()
    # fail backend 的类名/模块名稳定；它表示"本机没有可用钥匙串"。
    if backend is None or isinstance(backend, _FailKeyring):
        if mode == "keyring":
            logger.warning("SPARK_SECRET_STORE=keyring 但本机没有可用钥匙串；密钥将写入配置文件")
        return None
    return keyring


def available() -> bool:
    return _keyring() is not None


def protect(value: str, slot: str) -> str:
    """把明文密钥放进钥匙串，返回可写进配置文件的引用；失败时原样返回。"""
    if not value or value.startswith(KEYRING_PREFIX):
        return value
    kr = _keyring()
    if kr is None:
        return value
    try:
        kr.set_password(_SERVICE, slot, value)
    except Exception:  # pragma: no cover - 后端运行时故障
        logger.warning("写入系统钥匙串失败，密钥保留在配置文件（权限 0600）", exc_info=True)
        return value
    return KEYRING_PREFIX + slot


def resolve(value: str) -> str:
    """把 ``keyring://`` 引用换回明文；解析失败返回空串。"""
    if not value or not value.startswith(KEYRING_PREFIX):
        return value
    slot = value[len(KEYRING_PREFIX):]
    kr = _keyring()
    if kr is None:
        logger.warning(
            "配置里的 API Key 存在系统钥匙串（slot=%s），但本机没有可用钥匙串；"
            "请在设置里重新填写或设置环境变量", slot,
        )
        return ""
    try:
        return kr.get_password(_SERVICE, slot) or ""
    except Exception:  # pragma: no cover - 后端运行时故障
        logger.warning("读取系统钥匙串失败（slot=%s）", slot, exc_info=True)
        return ""


# --- 配置级批量处理 ---------------------------------------------------------


def _resolve_list(keys: list[str]) -> list[str]:
    resolved: list[str] = []
    for key in keys:
        value = resolve(key)
        if value:
            resolved.append(value)
    return resolved


def resolve_config(cfg) -> None:
    """加载后调用：把钥匙串引用解析回明文。"""
    provider = getattr(cfg, "provider", None)
    if provider is not None:
        if provider.api_key:
            provider.api_key = resolve(provider.api_key) or None
        if provider.api_keys:
            provider.api_keys = _resolve_list(provider.api_keys)
    memory = getattr(cfg, "memory", None)
    if memory is not None and memory.embedding_api_key:
        memory.embedding_api_key = resolve(memory.embedding_api_key)
    for profile in getattr(cfg, "model_profiles", []) or []:
        if profile.api_key:
            profile.api_key = resolve(profile.api_key) or None
        if profile.api_keys:
            profile.api_keys = _resolve_list(profile.api_keys)
