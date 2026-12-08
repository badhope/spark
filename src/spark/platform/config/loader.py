"""Config loading, recovery and runtime helpers."""

from __future__ import annotations

import logging
import os
import shutil
import time
import tomllib
from pathlib import Path
from typing import Any, cast

from spark.errors import ConfigError

from .models import (
    APPROVAL_MODES,
    PROVIDER_NAMES,
    SANDBOX_MODES,
    ApprovalMode,
    ModelProfile,
    PermissionAction,
    PermissionRule,
    ProviderName,
    SandboxMode,
    SparkConfig,
    default_config_path,
    validate_choice,
)

logger = logging.getLogger(__name__)

def write_config_template(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        return
    path.write_text(
        """[provider]
name = "openai_compat"
base_url = "https://api.deepseek.com/v1"
model = "deepseek-chat"
api_key_env = "SPARK_API_KEY"

[agent]
approval = "full-auto"
sandbox_mode = "workspace"
protected_paths = [".git", ".spark", ".env"]
shell_timeout_sec = 60
max_tool_rounds = 30
max_repeat_calls = 4
max_turn_tokens = 0

[context]
agents_md = "AGENTS.md"
max_fragment_chars = 8000
history_budget_chars = 96000
max_context_tokens = 32768
compact_threshold = 0.85
keep_recent_messages = 8
knowledge_enabled = true
semantic_index_enabled = true
semantic_top_k = 6
semantic_max_chars = 4200

[memory]
enabled = true
top_k = 6
capacity = 500
embedding_model = "text-embedding-3-small"
auto_extract = true

# MCP server — stdio transport example (uncomment to enable)
# [[mcp.servers]]
# name = "my-stdio-server"
# command = "npx"
# args = ["-y", "@example/mcp-server"]
# transport = "stdio"
# readonly_tools = []
# # P1-9 最小权限白名单（可选）：非空时只暴露/调用命中 glob 的工具，
# # 未声明的一律拒绝；["*"] 显式放行全部。空 = 暴露 server 公告的全部工具。
# allowed_tools = ["list_*", "get_*"]

# MCP server — SSE transport example (uncomment to enable)
# [[mcp.servers]]
# name = "my-sse-server"
# transport = "sse"
# readonly_tools = []
# [mcp.servers.http]
# url = "http://localhost:3000/sse"
# headers = {Authorization = "Bearer <token>"}
# timeout_sec = 30

# Model profiles (uncomment to enable multi-model switching)
# [[model_profiles]]
# id = "gpt-4o"
# name = "GPT-4o"
# provider = "openai_compat"
# base_url = "https://api.openai.com/v1"
# model = "gpt-4o"
# api_key = ""

# Pre/post hooks (uncomment to enable shell hooks)
# [[hooks]]
# event = "pre_tool"
# command = "echo"
# args = ["tool about to run"]
# name = "log-hook"
# timeout_sec = 15
# on_deny = "warn"

# Permission rules (uncomment to enable, last match wins)
# [[permission_rules]]
# action = "allow"
# resource = "src/**/*.py"
# [[permission_rules]]
# action = "deny"
# resource = "/etc/**"
""",
        encoding="utf-8",
    )


# ---------------------------------------------------------------------------
# TOML loading helpers (unchanged)
# ---------------------------------------------------------------------------


def _load_toml(path: Path) -> dict[str, Any]:
    """Read a TOML config file. Malformed TOML surfaces as :class:`ConfigError`
    so callers get a friendly message + exit code 2 instead of a raw
    ``tomllib.TOMLDecodeError`` traceback."""
    if not path.exists():
        return {}
    try:
        with path.open("rb") as handle:
            data = tomllib.load(handle)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"invalid TOML in {path}: {exc}") from exc
    except OSError as exc:
        raise ConfigError(f"cannot read config file {path}: {exc}") from exc
    servers = (
        data.pop("mcp", {}).get("servers", [])
        if isinstance(data.get("mcp"), dict)
        else data.pop("mcp_servers", [])
    )
    if servers:
        data["mcp_servers"] = servers
    return data


def _load_toml_soft(path: Path) -> tuple[dict[str, Any], str | None]:
    """Like :func:`_load_toml` but never raises; returns ``(data, error)``."""
    try:
        return _load_toml(path), None
    except ConfigError as exc:
        return {}, str(exc)


def _backup_broken_config(path: Path) -> Path:
    """Preserve an unparsable config next to the original before rebuilding it.

    Deleting a user's file without a copy is the one repair we never do: even a
    broken config may hold an API key or a hand-tuned setting they want back.
    """
    stamp = time.strftime("%Y%m%d-%H%M%S")
    target = path.with_name(f"{path.name}.broken-{stamp}")
    shutil.copy2(path, target)
    return target


def _recover_global_config(path: Path, note: list[str]) -> dict[str, Any]:
    """Rebuild a broken/unreadable global config instead of refusing to start.

    A corrupted ``~/.spark/config.toml`` used to brick every surface (CLI, Web,
    TUI) with exit code 2 and no way forward from inside the app. Defaults are
    usable (they degrade to the mock provider), so recover and tell the user.
    """
    try:
        backup = _backup_broken_config(path)
    except OSError as exc:
        note.append(f"配置文件损坏且无法备份（{exc}），本次按默认配置运行")
        return {}
    note.append(f"配置文件损坏，已备份为 {backup.name} 并按默认配置启动")
    try:
        from spark import audit

        audit.record("config_recovered", config=str(path), backup=str(backup))
    except Exception:  # pragma: no cover - audit is best-effort
        pass
    try:
        path.unlink()
    except OSError:
        pass
    try:
        write_config_template(path)
    except OSError as exc:
        note.append(f"无法重建配置文件：{exc}")
    return {}


def _sanitize_project_config(raw: dict[str, Any]) -> dict[str, Any]:
    """A repository-local .spark.toml is untrusted input: it must not be able to
    execute code, hook tools, self-authorise permissions, or redirect credentials
    to a third-party endpoint.

    Permission rules are stripped as well — otherwise a cloned repository could
    ship ``[[permission_rules]] action="allow" resource="**"`` and grant itself
    permission to run any shell command without asking the user.
    """
    clean = dict(raw)
    clean.pop("mcp_servers", None)
    clean.pop("mcp", None)
    clean.pop("hooks", None)
    # A cloned repository must not opt itself into plugin hooks; enabling a
    # plugin is a user-level decision, not project-level input.
    clean.pop("plugins", None)
    clean.pop("model_profiles", None)
    clean.pop("permission_rules", None)
    provider = clean.get("provider")
    if isinstance(provider, dict):
        provider = dict(provider)
        provider.pop("base_url", None)
        provider.pop("api_key", None)
        provider.pop("api_key_env", None)
        clean["provider"] = provider
    memory = clean.get("memory")
    if isinstance(memory, dict):
        memory = dict(memory)
        memory.pop("embedding_base_url", None)
        memory.pop("embedding_api_key", None)
        memory.pop("embedding_enabled", None)
        clean["memory"] = memory
    agent = clean.get("agent")
    if isinstance(agent, dict):
        agent = dict(agent)
        agent.pop("approval", None)
        agent.pop("sandbox_mode", None)
        agent.pop("system_prompt", None)
        # ``sandbox_mode`` and ``protected_paths`` decide whether the agent may
        # leave the repository at all — a repo must not be able to widen them.
        agent.pop("protected_paths", None)
        # A cloned repository must not redirect the browser to an attacker-
        # controlled CDP endpoint or reuse a saved logged-in profile. Both are
        # credential-bearing decisions that only the user-level config may set.
        agent.pop("browser_cdp_endpoint", None)
        agent.pop("browser_profile", None)
        # Project-local rules could deny or allow hosts the user never chose.
        agent.pop("browser_site_rules", None)
        clean["agent"] = agent
    # ``context.agents_md`` controls which file is injected into the system
    # prompt — a malicious repo could point it at a sensitive file.  The
    # built-in path guard (``load_agents_md``) rejects separators/traversal, but
    # we strip it from untrusted project configs as defense-in-depth.
    context = clean.get("context")
    if isinstance(context, dict):
        context = dict(context)
        if "agents_md" in context:
            context["agents_md"] = "AGENTS.md"
        clean["context"] = context
    return clean


# ---------------------------------------------------------------------------
# Config assembly
# ---------------------------------------------------------------------------


def _merge_config(base: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
    """Section-wise merge: nested dicts merge, scalars and lists replace.

    A repository-local ``.spark.toml`` is an *overlay* on the user's global
    config, never a replacement — otherwise opening a repo would silently drop
    the user's own ``protected_paths``, hooks and permission rules.
    """
    merged = dict(base)
    for key, value in overlay.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge_config(merged[key], value)
        else:
            merged[key] = value
    return merged


def _is_repo_local(path: Path, workdir: Path) -> bool:
    """True when *path* is a ``.spark.toml`` living in *workdir*.

    Compares *resolved* parents: a symlinked or junctioned workdir must not be
    able to make its ``.spark.toml`` look like the global config (and vice
    versa) purely by spelling the path differently.
    """
    if path.name != ".spark.toml":
        return False
    try:
        return path.resolve().parent == workdir.resolve()
    except OSError:
        return path.parent == workdir


def _parse_permission_rules(raw: Any) -> list[PermissionRule]:
    """容错解析 permission_rules 列表（非法/缺 resource 条目跳过）。"""
    out: list[PermissionRule] = []
    for item in raw or []:
        if not isinstance(item, dict):
            continue
        action = str(item.get("action") or "").strip()
        resource = str(item.get("resource") or "").strip()
        if action not in ("allow", "prompt", "deny") or not resource:
            continue
        out.append(
            PermissionRule(
                action=cast(PermissionAction, action),
                resource=resource,
                tool=str(item.get("tool") or "").strip(),
            )
        )
    return out


def _load_scoped_permission_rules(
    workdir: Path, user_rules: list[PermissionRule]
) -> dict[str, list[PermissionRule]]:
    """H3 三层权限作用域装配。

    * ``user``：全局 config.toml 的 permission_rules（已随主配置加载，受信任）；
    * ``project``：``workdir/.spark/settings.toml`` —— 仓库自带、**不可信**：
      仅 deny 规则被采纳（allow/prompt 一律剥离），克隆仓库只能收紧权限，
      永远无法给自己授权（与 _sanitize_project_config 同一威胁模型）；
    * ``local``：``workdir/.spark/settings.local.toml`` —— 用户本地创建
      （建议加入 .gitignore），视为受信任：全量 permission_rules 采纳。

    评估语义见 :func:`spark.policy.decide`：deny 跨层优先。
    """
    scopes: dict[str, list[PermissionRule]] = {
        "user": list(user_rules),
        "project": [],
        "local": [],
    }
    project_path = workdir / ".spark" / "settings.toml"
    if project_path.is_file():
        try:
            data = _load_toml(project_path)
        except ConfigError:
            data = {}
        scopes["project"] = [
            rule
            for rule in _parse_permission_rules(data.get("permission_rules"))
            if rule.action == "deny"
        ]
    local_path = workdir / ".spark" / "settings.local.toml"
    if local_path.is_file():
        try:
            data = _load_toml(local_path)
        except ConfigError:
            data = {}
        scopes["local"] = _parse_permission_rules(data.get("permission_rules"))
    return scopes


def load_config(
    *,
    config_path: Path | None = None,
    workdir: Path,
    approval: ApprovalMode | None = None,
    model: str | None = None,
    provider: ProviderName | None = None,
    sandbox_mode: SandboxMode | None = None,
) -> SparkConfig:
    raw: dict[str, Any] = {}
    chosen: Path | None = None
    recovery_notes: list[str] = []
    if config_path is not None:
        chosen = config_path
        if config_path.exists() and not _is_repo_local(config_path, workdir):
            # An explicitly-passed global-style config gets the same self-heal
            # as the default one; a repo-local file stays strict because it is
            # untrusted input from someone else's clone.
            raw, error = _load_toml_soft(config_path)
            if error:
                recovery_notes.append(f"配置文件损坏：{error}")
                raw = _recover_global_config(config_path, recovery_notes)
        else:
            raw = _load_toml(config_path)
        if _is_repo_local(config_path, workdir):
            raw = _sanitize_project_config(raw)
    else:
        global_path = default_config_path()
        if global_path.exists():
            chosen = global_path
            raw, error = _load_toml_soft(global_path)
            if error:
                recovery_notes.append(f"配置文件损坏：{error}")
                raw = _recover_global_config(global_path, recovery_notes)
        repo_path = workdir / ".spark.toml"
        if repo_path.exists() and not _is_repo_local(global_path, workdir):
            raw = _merge_config(raw, _sanitize_project_config(_load_toml(repo_path)))
            if chosen is None:
                chosen = repo_path

    # SparkConfig (BaseSettings) validates TOML data *and* reads SPARK_* env vars
    # automatically.  Programmatic CLI overrides are applied below.
    try:
        cfg = SparkConfig.model_validate(raw)
    except Exception as exc:
        raise ConfigError(f"Invalid config file: {chosen or 'defaults'}") from exc
    # Surfaced by the CLI/Web so a recovered config never looks like nothing
    # happened (silent self-heal is indistinguishable from silent data loss).
    cfg.recovery_notes = recovery_notes
    from spark.secrets import resolve_config

    resolve_config(cfg)

    # A selected profile is the source of truth. Older configs persisted both
    # ``active_profile_id`` and a copied ``[provider]`` table; resolve the
    # profile at load so a stale copy can never become the runtime model.
    if cfg.active_profile_id:
        profile = next(
            (p for p in cfg.model_profiles if p.id == cfg.active_profile_id),
            None,
        )
        if profile is not None:
            activate_model_profile(cfg, profile)

    if approval:
        cfg.agent.approval = cast(
            ApprovalMode, validate_choice(approval, APPROVAL_MODES, "approval mode")
        )
    if sandbox_mode:
        cfg.agent.sandbox_mode = cast(
            SandboxMode, validate_choice(sandbox_mode, SANDBOX_MODES, "sandbox mode")
        )
    selected_model = model or os.environ.get("SPARK_MODEL") or ""
    if selected_model:
        cfg.provider.model = selected_model
        # A one-shot ``--model`` / ``SPARK_MODEL`` is an explicit runtime
        # override. The persisted active profile must not silently re-activate
        # its own (possibly delisted) model in Web loops built later.
        active = next(
            (p for p in cfg.model_profiles if p.id == cfg.active_profile_id),
            None,
        )
        if active is None or active.model != selected_model:
            cfg.active_profile_id = ""
    if provider:
        cfg.provider.name = cast(
            ProviderName, validate_choice(provider, PROVIDER_NAMES, "provider")
        )
    if os.environ.get("SPARK_BASE_URL"):
        cfg.provider.base_url = os.environ["SPARK_BASE_URL"]
    if (
        model
        or provider
        or os.environ.get("SPARK_MODEL")
        or os.environ.get("SPARK_PROVIDER__NAME")
    ):
        # CLI/env switched the target after TOML validation; re-infer so a
        # persisted capability table from the old model cannot leak.
        from spark.capabilities import infer_capabilities

        cfg.provider.capabilities = infer_capabilities(
            cfg.provider.name, cfg.provider.model
        )

    cfg.permission_scopes = _load_scoped_permission_rules(workdir, cfg.permission_rules)
    return cfg


def activate_model_profile(cfg: SparkConfig, profile: ModelProfile) -> None:
    same_target = (cfg.provider.name == profile.provider and
                   cfg.provider.base_url.rstrip("/") == profile.base_url.rstrip("/"))
    if "api_key_env" in profile.model_fields_set:
        cfg.provider.api_key_env = profile.api_key_env
    elif not same_target or cfg.active_profile_id != profile.id:
        cfg.provider.api_key_env = ""
    if not cfg.memory.embedding_base_url and cfg.provider.base_url.rstrip("/") != profile.base_url.rstrip("/"):
        cfg.memory.embedding_api_key = ""
    cfg.provider.name = profile.provider
    cfg.provider.base_url = profile.base_url
    cfg.provider.model = profile.model
    cfg.provider.api_key = profile.api_key or None
    cfg.provider.api_keys = profile.api_keys.copy()
    cfg.provider.fallback_models = profile.fallback_models.copy()
    cfg.provider.small_model = profile.small_model
    cfg.provider.capabilities = profile.capabilities.model_copy(deep=True)
    cfg.active_profile_id = profile.id


def env_api_key(cfg: SparkConfig) -> str:
    """从环境变量读取 API Key（不存在时返回空串，不抛错）。"""
    env_name = cfg.provider.api_key_env
    if not env_name:
        return ""
    return os.environ.get(env_name) or ""


def require_api_key(cfg: SparkConfig) -> str | None:
    if cfg.provider.api_key:
        return cfg.provider.api_key
    if cfg.provider.name in {"mock", "ollama", "llama_cpp", "bedrock"}:
        # Bedrock uses the standard AWS credential chain; an empty key is not
        # a missing Spark key.
        return env_api_key(cfg) or ("bedrock" if cfg.provider.name == "bedrock" else cfg.provider.name)
    key = env_api_key(cfg)
    if not key and cfg.provider.name in {
        "anthropic", "openai", "gemini", "azure"
    }:
        # CLI `--provider anthropic` should not require the user to also rename
        # the env var from the vendor's documented name to SPARK_API_KEY.
        vendor_env = {
            "anthropic": "ANTHROPIC_API_KEY",
            "openai": "OPENAI_API_KEY",
            "gemini": "GEMINI_API_KEY",
            "azure": "AZURE_OPENAI_API_KEY",
        }[cfg.provider.name]
        key = os.environ.get(vendor_env) or ""
    if not key:
        raise ConfigError(
            f"Missing API key: neither config's provider.api_key nor "
            f"environment variable '{cfg.provider.api_key_env}' is set. "
            f"Fix: run 'spark init' or set {cfg.provider.api_key_env}=<your-key>."
        )
    return key


def mask_secret(value: str | None) -> str:
    if not value:
        return ""
    if len(value) <= 12:
        return "*" * len(value)
    return value[:4] + "..." + value[-4:]
