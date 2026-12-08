"""Configuration — built on pydantic-settings.

Public API stays importable from :mod:`spark.config`; implementation lives in
``spark.platform.config`` (schemas, loading and persistence).  The old
``config_models`` / ``config_loader`` / ``config_writer`` module paths remain
as thin compatibility re-exports for downstream imports.
"""

from __future__ import annotations

import logging
import os
import re
import sys
from pathlib import Path

from spark.capabilities import ModelCapabilities
from spark.errors import ConfigError
from spark.platform.config.loader import (
    _backup_broken_config,
    _is_repo_local,
    _load_scoped_permission_rules,
    _load_toml,
    _load_toml_soft,
    _merge_config,
    _parse_permission_rules,
    _recover_global_config,
    _sanitize_project_config,
    activate_model_profile,
    env_api_key,
    load_config,
    mask_secret,
    require_api_key,
    write_config_template,
)
from spark.platform.config.models import (
    APPROVAL_MODES,
    PROVIDER_NAMES,
    SANDBOX_MODES,
    AgentConfig,
    ApprovalMode,
    ApprovalProfile,
    ContextConfig,
    DisplayConfigKey,
    HookConfig,
    McpServerConfig,
    McpTransportConfig,
    MemoryConfig,
    ModelProfile,
    PermissionAction,
    PermissionRule,
    PluginsConfig,
    ProviderConfig,
    ProviderName,
    ReplayConfig,
    SandboxMode,
    SparkConfig,
    UpdaterConfig,
    default_config_path,
    default_home,
    ensure_home,
    validate_choice,
)
from spark.platform.config.writer import (
    _agent_table,
    _approval_profiles_aot,
    _context_table,
    _harden_permissions,
    _hooks_aot,
    _mcp_servers_table,
    _memory_table,
    _model_profiles_aot,
    _permission_rules_aot,
    _plugins_table,
    _provider_table,
    save_config,
)
from spark.platform_compat import CREATE_NO_WINDOW
from spark.proc import run_bounded

logger = logging.getLogger(__name__)

__all__ = [
    'APPROVAL_MODES',
    'AgentConfig',
    'ApprovalMode',
    'ApprovalProfile',
    'ContextConfig',
    'DisplayConfigKey',
    'HookConfig',
    'McpServerConfig',
    'McpTransportConfig',
    'MemoryConfig',
    'ModelCapabilities',
    'ModelProfile',
    'PROVIDER_NAMES',
    'PermissionAction',
    'PermissionRule',
    'PluginsConfig',
    'ProviderConfig',
    'ProviderName',
    'ReplayConfig',
    'SANDBOX_MODES',
    'SandboxMode',
    'SparkConfig',
    'UpdaterConfig',
    'default_config_path',
    'default_home',
    'ensure_home',
    'validate_choice',
    'os',
    '_backup_broken_config',
    '_is_repo_local',
    '_load_scoped_permission_rules',
    '_load_toml',
    '_load_toml_soft',
    '_merge_config',
    '_parse_permission_rules',
    '_recover_global_config',
    '_sanitize_project_config',
    'activate_model_profile',
    'env_api_key',
    'load_config',
    'mask_secret',
    'require_api_key',
    'write_config_template',
    'ConfigError',
    '_acl_wide_entries',
    '_agent_table',
    '_approval_profiles_aot',
    '_context_table',
    '_harden_permissions',
    '_hooks_aot',
    '_mcp_servers_table',
    '_memory_table',
    '_model_profiles_aot',
    '_permission_rules_aot',
    '_plugins_table',
    '_provider_table',
    '_win_user_sid',
    'save_config',
    'win_acl_restricted',
]


_WIN_SID: str | None = None


def _win_user_sid() -> str | None:
    """当前用户 SID（进程内缓存）；取不到返回 None（调用方回退 chmod）。"""
    global _WIN_SID
    if _WIN_SID is None:
        try:
            out = run_bounded(
                ["whoami", "/user", "/fo", "csv", "/nh"],
                timeout=30,
                creationflags=CREATE_NO_WINDOW,
            ).stdout
            m = re.search(r"S-1-\d[\d-]*\d", out)
            _WIN_SID = m.group(0) if m else ""
        except OSError:
            _WIN_SID = ""
    return _WIN_SID or None


def _acl_wide_entries(aces: list[str]) -> list[str]:
    """从 icacls 输出行筛出"宽泛可见"的 ACE（任一普通用户可读的组）。

    Windows 常驻的系统/管理员条目（``NT AUTHORITY\\SYSTEM``、``BUILTIN\\Administrators``、
    ``CREATOR OWNER``、``OWNER RIGHTS``）不属于宽泛可见——它们要么是内核组件，
    要么仅对管理员/所有者生效。真正要挡住的是普通用户组。
    """
    wide_markers = (
        "BUILTIN\\Users",
        "Everyone",
        "NT AUTHORITY\\Authenticated Users",
        "NT AUTHORITY\\INTERACTIVE",
    )
    return [ln for ln in aces if any(m in ln for m in wide_markers)]


def win_acl_restricted(f: Path) -> bool:
    """Windows：文件 ACL 是否已收紧到"宽泛用户组读不到"（供 doctor 展示）。

    判定标准是安全目标而非精确 ACE 计数：不同 Windows 环境（本机账户 /
    GitHub Actions runner / 域账户）在 ``icacls /inheritance:r /grant:r`` 之后
    残留的系统条目数量并不一致（实测本机 2 条、CI runner 4 条），
    但只要 Users / Everyone / Authenticated Users 均不在列表内，
    密钥对其他普通用户就是不可读的。
    """
    if sys.platform != "win32":
        return False
    try:
        completed = run_bounded(
            ["icacls", str(f)],
            timeout=30,
            encoding="mbcs",
            errors="replace",
            creationflags=CREATE_NO_WINDOW,
        )
        if completed.returncode != 0:
            return False
        out = completed.stdout or ""
    except OSError:
        return False

    aces = [ln for ln in out.splitlines() if ":(" in ln]
    if not aces:
        return False
    return not _acl_wide_entries(aces)
