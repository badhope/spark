"""Configuration — built on pydantic-settings.

* ``SparkConfig`` extends :class:`pydantic_settings.BaseSettings` so that every
  field can be overridden via ``SPARK_*`` environment variables out of the box
  (e.g. ``SPARK_AGENT__MAX_TOOL_ROUNDS=50``).
* TOML file loading is preserved via :func:`load_config` which feeds the parsed
  dict into ``SparkConfig.model_validate`` — env vars from pydantic-settings
  then override the TOML values automatically.
* Untrusted project-local ``.spark.toml`` files go through
  :func:`_sanitize_project_config` exactly like before.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import sys
import time
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, cast, get_args

import tomlkit
from pydantic import BaseModel, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from spark.errors import ConfigError
from spark.platform_compat import CREATE_NO_WINDOW
from spark.proc import run_bounded

logger = logging.getLogger(__name__)

ApprovalMode = Literal[
    "suggest",
    "auto-edit",
    "full-auto",
    "plan-only",
    "approve-plan",
    "manual",
]
"""六档审批模式（业界范式对齐）：

* ``full-auto``   — 全部自动执行（写/执行均 allow），仅 deny 规则可拦截
* ``auto-edit``   — 写工具自动、执行工具逐条确认（历史三档，保留兼容）
* ``suggest``     — 写/执行均提示确认（历史三档）
* ``plan-only``   — 只读允许、写/执行一律不执行（plan mode，仅输出计划）
* ``approve-plan``— 先出计划并等待批准，批准后按 auto-edit 语义自动执行
* ``manual``      — 写/执行逐条人工确认
"""
ProviderName = Literal[
    "openai_compat",
    "openai",
    "anthropic",
    "gemini",
    "azure",
    "bedrock",
    "ollama",
    "llama_cpp",
    "mock",
]
SandboxMode = Literal["sandbox-only", "workspace", "full-access", "unrestricted"]
# Single source of truth for CLI/config validation — derived from the Literals so
# a mode can never be added to the type without also being accepted at runtime.
APPROVAL_MODES: tuple[str, ...] = get_args(ApprovalMode)
PROVIDER_NAMES: tuple[str, ...] = get_args(ProviderName)
SANDBOX_MODES: tuple[str, ...] = get_args(SandboxMode)


def validate_choice(value: str | None, allowed: tuple[str, ...], label: str) -> str:
    """Validate a user-supplied enum-ish value against the canonical list.

    Unknown values must never reach the policy layer: ``decide()`` only treats
    ``"suggest"`` as the strict mode, so a typo would silently fail *open*.
    """
    if value is None:
        return ""
    if value not in allowed:
        raise ConfigError(f"unknown {label}: {value!r} (choose one of: {', '.join(allowed)})")
    return value


DisplayConfigKey = Literal[
    "show_thinking",
    "show_tools",
    "show_plan",
    "show_context",
    "show_keywords",
    "show_notices",
]

PermissionAction = Literal["allow", "prompt", "deny"]


@dataclass
class PermissionRule:
    """A single wildcard permission rule evaluated against tool resources.

    ``resource`` is a glob pattern (``src/foo/*``, ``**/*.py``, ...).
    ``action`` is one of ``allow``, ``prompt``, ``deny``.
    ``tool`` optionally restricts the rule to the named tool(s), also a glob
    (``run_shell``, ``mcp__github__*``).  An empty ``tool`` means "any tool",
    which is how pre-existing rules keep working.
    """

    action: PermissionAction
    resource: str
    tool: str = ""


class ProviderConfig(BaseModel):
    name: ProviderName = "openai_compat"
    base_url: str = "https://api.deepseek.com/v1"
    model: str = "deepseek-chat"
    api_key_env: str = "SPARK_API_KEY"
    api_key: str | None = None
    # P1：凭据池——与 api_key 并列的备选密钥，请求失败逐次轮换（单 key 行为不变）
    api_keys: list[str] = Field(default_factory=list)
    # P1：fallback 链——同端点备选模型，主模型重试耗尽后依次切换
    fallback_models: list[str] = Field(default_factory=list)
    # P1：小模型分工——压缩/摘要/记忆抽取等辅助调用使用（留空 = 主模型）
    small_model: str = ""
    #: 推理模型思考开关。``default`` 用端点默认值；``disabled`` 显式关闭，
    #: 适合批量长任务（某类端点的思考会吃光 token 预算，正文为空）。
    thinking: Literal["default", "disabled", "enabled"] = "default"


class AgentConfig(BaseModel):
    approval: ApprovalMode = "full-auto"
    sandbox_mode: SandboxMode = "workspace"
    #: Protect repo internals and credential files by default.  These are
    #: workdir-relative prefixes and are enforced by the workspace sandbox;
    #: the read-only tools also filter them out of listings/glob results.
    protected_paths: list[str] = Field(
        default_factory=lambda: [".git", ".spark", ".env"]
    )
    #: 额外可读写的目录（`--add-dir`，对应 codex/opencode 的同名能力）。
    #: 只放行这些目录内的文件读写；不放宽 shell 越界与保护路径。
    extra_dirs: list[str] = Field(default_factory=list)
    #: 写文件后自动格式化（对应 opencode 的 formatter）。默认关：隐式改写
    #: 用户文件必须由用户显式打开。只调用项目里已有的 ruff / prettier。
    format_on_write: bool = False
    #: 自动审查（对应 codex Guardian）：危险动作落地前用一次独立模型调用审它。
    #: 默认关——多一次调用就是多一次成本与延迟，该由用户按需打开。
    auto_review: bool = False
    #: shell 命令是否允许联网（对应 codex 的 network_access）。默认开——
    #: 关掉会让 pip/npm 在 workspace 模式下直接失败。仅在 bwrap 可用时
    #: 真正生效；其它平台如实降级为"策略层无法断网"。
    network_access: bool = True
    shell_timeout_sec: int = Field(default=60, ge=1, le=3600)
    max_tool_rounds: int = Field(default=30, ge=1, le=1000)
    #: 活跃 Goal 下，一次用户消息后自动续跑的额外回合数（0 = 关闭）。
    #: 只对普通聊天回合生效；/goal 设立目标的那一轮不会递归。
    #: 遇 turn_error 立即熔断，不做“失败了还继续烧 token”的无意义续跑。
    goal_auto_turns: int = Field(default=2, ge=0, le=20)
    #: 工具面。``full`` 暴露全部 75 个内置工具；``coding`` 只暴露读写、检索、
    #: shell、测试、git 与计划相关工具，砍掉浏览器/LSP/PR/工作流等大块
    #: schema。编程任务默认应使用 ``coding``，每轮可省约 3/4 的工具描述 token。
    tool_preset: Literal["full", "coding"] = "full"
    max_repeat_calls: int = Field(default=4, ge=0, le=10000)
    max_turn_tokens: int = Field(default=0, ge=0, le=100_000_000)
    #: 会话成本上限（USD，0 = 不限）。达到后下一轮直接拒绝，避免失控账单。
    max_session_cost_usd: float = Field(default=0.0, ge=0.0, le=1_000_000.0)
    #: 空闲队列每日完成上限（0 = 不限）。只统计当天已经结束（ok/failed/
    #: cancelled）的任务，防止无人值守队列无限消耗额度；不是计费，是节流。
    queue_daily_limit: int = Field(default=0, ge=0, le=100_000)
    #: 空闲队列每日成本上限（USD，0 = 不限）。与任务数配额叠加生效；
    #: 只统计当天已结束/已重试任务累计的真实或估算成本。
    queue_daily_cost_usd: float = Field(default=0.0, ge=0.0, le=1_000_000.0)
    #: 单个排队任务的墙钟上限（秒，0 = 不限）。超时由 AgentRuntime 的
    #: 总时长守卫触发，任务回到 queued 而不是假装完成。
    queue_task_timeout_sec: int = Field(default=0, ge=0, le=86_400)
    #: 空闲队列 worker 数（1-4，重启生效）。多 worker 只并行无人值守任务；
    #: 用户正在跑的回合仍优先，队列不会抢占可见会话。
    queue_workers: int = Field(default=1, ge=1, le=4)
    max_output_chars: int = Field(default=8000, ge=200, le=1_000_000)
    effort: Literal["low", "medium", "high"] = "medium"
    show_thinking: bool = True
    show_tools: bool = True
    show_plan: bool = True
    show_context: bool = True
    show_keywords: bool = True
    show_notices: bool = True
    #: Emit a local ``metrics`` TurnEvent at the end of each turn. Off by
    #: default so existing surfaces/tests keep their exact event sequence;
    #: eval runners and the workbench turn it on explicitly.
    show_metrics: bool = False
    # 自定义系统提示词：留空 = 使用内置 prompts/system.md；填写后覆盖默认
    system_prompt: str = ""
    #: Server-only chat surface: strip workdir, environment, repo map, project
    #: instructions and tool/skill discovery from the system prompt. Used for
    #: member accounts; not intended to be toggled by end users.
    chat_only: bool = False
    #: 浏览器能力层：引擎、持久化 Profile 与远程 CDP 接入。默认仍是
    #: Playwright 自带 Chromium；Chrome/Edge 走系统已安装浏览器，Firefox/
    #: WebKit 走 Playwright 对应引擎。配置变更会重建浏览器 worker。
    browser_engine: Literal[
        "chromium", "chrome", "msedge", "firefox", "webkit"
    ] = "chromium"
    #: 持久化 Profile 名（空 = 一次性上下文）。实际目录固定在
    #: ``<workdir>/.spark/browser/profiles/<name>``，避免任意路径写入。
    browser_profile: str = Field(default="", max_length=64)
    #: 远程 Chromium CDP 地址（如 ``http://127.0.0.1:9222``）。填写后不再
    #: 本地启动浏览器，直接接管已运行的会话；仅 Chromium 系引擎可用。
    browser_cdp_endpoint: str = Field(default="", max_length=2048)
    #: 本地启动时是否无头。远程 CDP 与已登录窗口不受此开关影响。
    browser_headless: bool = True
    #: 按域名授权：``host=allow|read|prompt|deny``，同域取最严规则。
    #: 空白/``#`` 开头的行忽略；规则只作用于 agent 的 browser_* 工具。
    browser_site_rules: list[str] = Field(default_factory=list)
    #: TUI 状态栏有序项：空 = 默认顺序（模型/接口/密钥/审批/访问/目录/会话）。
    #: 合法项：model, base_url, key, approval, sandbox, workdir, session；
    #: 未知项静默跳过，目录为空时自动省略——错配置不应撑破状态栏。
    status_items: list[str] = Field(default_factory=list)

    @field_validator("browser_site_rules")
    @classmethod
    def _validate_browser_site_rules(cls, value: list[str]) -> list[str]:
        from spark.browser_policy import validate_site_rules

        rules = [str(line).strip() for line in (value or []) if str(line).strip()]
        error = validate_site_rules(rules)
        if error:
            raise ValueError(error)
        return rules

    @field_validator("browser_profile")
    @classmethod
    def _validate_browser_profile(cls, value: str) -> str:
        name = (value or "").strip()
        if name and (
            name in {".", ".."} or not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", name)
        ):
            raise ValueError(
                "browser_profile may only contain letters, digits, dot, underscore or hyphen"
            )
        return name

    @field_validator("browser_cdp_endpoint")
    @classmethod
    def _validate_browser_cdp_endpoint(cls, value: str) -> str:
        endpoint = (value or "").strip()
        if endpoint and not endpoint.startswith(
            ("http://", "https://", "ws://", "wss://")
        ):
            raise ValueError(
                "browser_cdp_endpoint must start with http://, https://, ws:// or wss://"
            )
        return endpoint


class ContextConfig(BaseModel):
    agents_md: str = "AGENTS.md"
    max_fragment_chars: int = Field(default=8000, ge=200, le=1_000_000)
    history_budget_chars: int = Field(default=96000, ge=1000, le=100_000_000)
    max_context_tokens: int = Field(default=32768, ge=1024, le=10_000_000)
    compact_threshold: float = Field(default=0.85, ge=0.1, le=0.99)
    keep_recent_messages: int = Field(default=8, ge=2, le=200)
    # P0-10: tree-sitter repo-map 代码索引注入
    repo_map_enabled: bool = True
    repo_map_max_chars: int = Field(default=6000, ge=500, le=60_000)
    #: 项目知识库：每轮按用户输入检索，命中的片段以 untrusted 围栏注入。
    knowledge_enabled: bool = True
    knowledge_top_k: int = Field(default=6, ge=1, le=50)
    knowledge_max_chars: int = Field(default=6000, ge=500, le=60_000)
    #: Phase 2 local code index. Context injection only uses a pre-built
    #: index; the ``semantic_search`` tool can build one on demand.
    semantic_index_enabled: bool = True
    semantic_top_k: int = Field(default=6, ge=1, le=20)
    semantic_max_chars: int = Field(default=4200, ge=500, le=30_000)


class McpTransportConfig(BaseModel):
    """HTTP/SSE transport configuration (for opencode-style MCP servers)."""

    url: str
    headers: dict[str, str] = Field(default_factory=dict)
    timeout_sec: int = 30


class McpServerConfig(BaseModel):
    name: str
    command: str = ""  # for stdio transport
    args: list[str] = Field(default_factory=list)  # for stdio transport
    #: Extra environment variables for a stdio server, e.g. GITHUB_TOKEN. The
    #: registry lists required ones; without a place to put them a picked
    #: server could never start.
    env: dict[str, str] = Field(default_factory=dict)
    readonly_tools: list[str] = Field(default_factory=list)
    transport: Literal["stdio", "sse", "streamable_http"] = "stdio"
    http: McpTransportConfig | None = None  # for the sse / streamable_http transports
    # P1-9: 第三方 MCP server 最小权限白名单。
    # 空列表 = 向后兼容：该 server 公告的全部工具都暴露（历史行为）。
    # 非空 = 最小权限模式：只注册/调用名字命中任意 glob 的工具（"*" 表示全部），
    # 未声明的工具一律拒绝注册与调用（默认拒绝未声明项）。glob 语义同
    # policy._wildcard_match（'*' 单段、'**' 跨段、'?' 单字符）。
    allowed_tools: list[str] = Field(default_factory=list)


class MemoryConfig(BaseModel):
    enabled: bool = True
    top_k: int = Field(default=6, ge=1, le=50)
    capacity: int = Field(default=500, ge=1, le=100_000)
    embedding_model: str = "text-embedding-3-small"
    # P0 修复：向量检索改为显式 opt-in。默认关——chat 端点（如 DeepSeek）大多没有
    # /embeddings，默认开启只会每轮报错降级关键词。要开就配 embedding_* 三项。
    embedding_enabled: bool = False
    # 留空 = 复用 provider.base_url / provider.api_key（要求该端点支持 /embeddings）；
    # 指向独立 embedding 服务（硅基流动/OpenAI 兼容网关/本地 ollama）时单独填写。
    embedding_base_url: str = ""
    embedding_api_key: str = ""
    auto_extract: bool = True
    rerank_model: str = ""  # 留空 = 不启用重排；填 BAAI/bge-reranker-v2-m3 等本地模型


class ModelProfile(BaseModel):
    id: str = ""
    name: str = ""
    provider: ProviderName = "openai_compat"
    base_url: str = ""
    model: str = ""
    api_key: str = ""
    api_key_env: str = ""
    # 供应商韧性（激活时同步到 [provider]）：凭据池 / 回退链 / 小模型分工
    api_keys: list[str] = Field(default_factory=list)
    fallback_models: list[str] = Field(default_factory=list)
    small_model: str = ""


class PluginsConfig(BaseModel):
    """Explicit plugin opt-in. Installation alone never executes code."""

    enabled: list[str] = Field(default_factory=list)
    #: Phase 4: when true, only manifests with a trusted Ed25519 signature execute.
    require_signature: bool = False


class HookConfig(BaseModel):
    event: str = "pre_tool"
    command: str = ""
    args: list[str] = Field(default_factory=list)
    name: str = ""
    timeout_sec: int = 15
    on_deny: Literal["warn", "block"] = "block"


class UpdaterConfig(BaseModel):
    """自更新策略（对齐 opencode 的 auto/notify 三态，默认 notify）。

    * ``notify``：只在 doctor/--version 提示有新版本，绝不自作主张改盘
    * ``off``：完全不做版本检查（离线/内网/受控环境）
    显式 ``spark update`` 永远可用，不受本开关限制。
    """

    mode: Literal["notify", "off"] = "notify"
    channel: Literal["stable", "canary"] = "stable"


class ReplayConfig(BaseModel):
    """P2 上下文合同：turn 级重放记录（replay.jsonl）。

    逐会话追加写 ``$SPARK_HOME/replays/<session_id>.jsonl``，每 turn 一行，
    schema 见 :mod:`spark.core.replay`（``spark.replay/1``）。默认开启；
    与 OTel/Langfuse 观测双轨（OTel 面向指标，replay 面向可回放合同）。
    """

    enabled: bool = True


class ApprovalProfile(BaseModel):
    """H4：自定义审批/行为档案 = 审批模式 + 工具白名单 + system prompt 组合。

    * ``approval``：六档审批模式之一（激活时覆盖 ``agent.approval``）；
    * ``tools``：工具名 glob 白名单（空 = 全部工具；激活时收敛
      ``ToolRegistry.tool_allowlist``）；
    * ``system_prompt``：追加进 system 槽（空 = 不追加）；
    * ``model_profile_id``：``spark profile use`` 时联动切换的模型档案。
    """

    id: str = ""
    name: str = ""
    approval: ApprovalMode = "full-auto"
    tools: list[str] = Field(default_factory=list)
    system_prompt: str = ""
    model_profile_id: str = ""


class SparkConfig(BaseSettings):
    """Root configuration — native ``SPARK_*`` env-var support via pydantic-settings.

    ``env_nested_delimiter="__"`` means ``SPARK_AGENT__MAX_TOOL_ROUNDS=50`` maps
    to ``agent.max_tool_rounds = 50``.  Extra keys present in neither TOML nor
    env are ignored (``extra="ignore"``) for forward-compatibility.
    """

    model_config = SettingsConfigDict(
        env_prefix="SPARK_",
        env_nested_delimiter="__",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls,
        init_settings,
        env_settings,
        dotenv_settings,
        file_secret_settings,
    ):
        """Only ``$SPARK_HOME/.env`` may supply settings from a file.

        ``SettingsConfigDict(env_file=".env")`` resolves against the *current
        working directory*, which for Spark is the repository being worked on.
        A cloned repo could then ship a ``.env`` that sets
        ``SPARK_AGENT__APPROVAL=full-auto`` / ``SPARK_AGENT__SANDBOX_MODE=unrestricted``
        / ``SPARK_HOOKS`` and hand itself code execution plus a free pass on every
        tool call — the project-level TOML sanitizer would never see it, because
        this channel is not TOML.

        优先级：环境变量（os.environ 的 SPARK_* 与 $SPARK_HOME/.env）**高于**作为
        init 参数传入的 config.toml 值——与文档承诺一致（CLI > 环境变量 > 项目
        TOML > 全局 TOML）。此前顺序把 init 放在最前，导致 TOML 已有的键会静默
        压制 ``SPARK_PROVIDER__*`` / ``SPARK_AGENT__*`` 环境覆盖（.env.example
        宣传的写法在有 config.toml 时失效）。
        """
        from pydantic_settings import DotEnvSettingsSource

        user_env = default_home() / ".env"
        if not user_env.is_file():
            return (env_settings, init_settings, file_secret_settings)
        cfg = settings_cls.model_config or {}
        return (
            env_settings,
            DotEnvSettingsSource(
                settings_cls,
                env_file=str(user_env),
                env_file_encoding=cfg.get("env_file_encoding", "utf-8"),
                env_prefix=cfg.get("env_prefix", ""),
                env_nested_delimiter=cfg.get("env_nested_delimiter"),
                case_sensitive=cfg.get("case_sensitive", False),
            ),
            file_secret_settings,
        )

    active_profile_id: str = ""
    provider: ProviderConfig = Field(default_factory=ProviderConfig)
    agent: AgentConfig = Field(default_factory=AgentConfig)
    context: ContextConfig = Field(default_factory=ContextConfig)
    memory: MemoryConfig = Field(default_factory=MemoryConfig)
    mcp_servers: list[McpServerConfig] = Field(default_factory=list)
    model_profiles: list[ModelProfile] = Field(default_factory=list)
    hooks: list[HookConfig] = Field(default_factory=list)
    plugins: PluginsConfig = Field(default_factory=PluginsConfig)
    permission_rules: list[PermissionRule] = Field(default_factory=list)
    replay: ReplayConfig = Field(default_factory=ReplayConfig)
    updater: UpdaterConfig = Field(default_factory=UpdaterConfig)
    approval_profiles: list[ApprovalProfile] = Field(default_factory=list)
    active_approval_profile_id: str = ""
    # H3 三层权限作用域：{"user": [...], "project": [...], "local": [...]}。
    # 由 load_config 从 global config.toml / .spark/settings.toml（仅 deny）/
    # .spark/settings.local.toml（全量）装配；评估语义见 policy.decide
    # （deny 跨层优先——任何一层 deny 即拒绝，克隆仓库无法给自己授权）。
    permission_scopes: dict[str, list[PermissionRule]] = Field(default_factory=dict)
    #: Self-heal audit trail filled by :func:`load_config` (empty = nothing was
    #: repaired). Runtime-only: never serialised back to TOML.
    recovery_notes: list[str] = Field(default_factory=list)
    #: Last routing decision (CLI --tier / Web preview), runtime-only.
    routing_decision: dict[str, object] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# File-system helpers (unchanged)
# ---------------------------------------------------------------------------


def default_home() -> Path:
    # SPARK_HOME 在调用时动态生效（tests/conftest.py 依赖此契约隔离测试，
    # 避免写坏真实 ~/.spark）；勿在 import 时固化路径。
    env = os.environ.get("SPARK_HOME")
    if env and env.strip():
        return Path(env).expanduser()
    return Path.home() / ".spark"


def default_config_path() -> Path:
    return default_home() / "config.toml"


def ensure_home() -> Path:
    home = default_home()
    home.mkdir(parents=True, exist_ok=True)
    return home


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

    if approval:
        cfg.agent.approval = cast(
            ApprovalMode, validate_choice(approval, APPROVAL_MODES, "approval mode")
        )
    if sandbox_mode:
        cfg.agent.sandbox_mode = cast(
            SandboxMode, validate_choice(sandbox_mode, SANDBOX_MODES, "sandbox mode")
        )
    if model:
        cfg.provider.model = model
    elif os.environ.get("SPARK_MODEL"):
        cfg.provider.model = os.environ["SPARK_MODEL"]
    if provider:
        cfg.provider.name = cast(
            ProviderName, validate_choice(provider, PROVIDER_NAMES, "provider")
        )
    if os.environ.get("SPARK_BASE_URL"):
        cfg.provider.base_url = os.environ["SPARK_BASE_URL"]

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


# ---------------------------------------------------------------------------
# Config serialisation
# ---------------------------------------------------------------------------


def _provider_table(cfg: SparkConfig) -> tomlkit.items.Table:
    provider = tomlkit.table()
    provider.add("name", cfg.provider.name)
    provider.add("base_url", cfg.provider.base_url or "")
    provider.add("model", cfg.provider.model or "")
    provider.add("api_key_env", cfg.provider.api_key_env or "")
    if cfg.provider.api_key:
        provider.add("api_key", cfg.provider.api_key)
    # 供应商韧性：漏写这三项会让「设置」保存后在下次启动静默丢失
    # （凭据池 / 回退链 / 小模型分工）。
    if cfg.provider.api_keys:
        provider.add("api_keys", list(cfg.provider.api_keys))
    if cfg.provider.fallback_models:
        provider.add("fallback_models", list(cfg.provider.fallback_models))
    if cfg.provider.small_model:
        provider.add("small_model", cfg.provider.small_model)
    return provider


def _agent_table(cfg: SparkConfig) -> tomlkit.items.Table:
    agent = tomlkit.table()
    agent.add("approval", cfg.agent.approval)
    agent.add("sandbox_mode", cfg.agent.sandbox_mode)
    agent.add("protected_paths", list(cfg.agent.protected_paths))
    if cfg.agent.extra_dirs:
        agent.add("extra_dirs", list(cfg.agent.extra_dirs))
    if cfg.agent.format_on_write:
        agent.add("format_on_write", cfg.agent.format_on_write)
    if cfg.agent.auto_review:
        agent.add("auto_review", cfg.agent.auto_review)
    if not cfg.agent.network_access:
        # 只在关掉时写，避免给现有配置文件平白加一行默认值。
        agent.add("network_access", cfg.agent.network_access)
    agent.add("shell_timeout_sec", cfg.agent.shell_timeout_sec)
    agent.add("max_tool_rounds", cfg.agent.max_tool_rounds)
    agent.add("queue_daily_cost_usd", cfg.agent.queue_daily_cost_usd)
    agent.add("queue_workers", cfg.agent.queue_workers)
    agent.add("tool_preset", cfg.agent.tool_preset)
    agent.add("max_repeat_calls", cfg.agent.max_repeat_calls)
    agent.add("max_turn_tokens", cfg.agent.max_turn_tokens)
    # Always written: saving 0 must overwrite a previously configured cap,
    # otherwise a user cannot remove a budget from the UI.
    agent.add("max_session_cost_usd", cfg.agent.max_session_cost_usd)
    agent.add("max_output_chars", cfg.agent.max_output_chars)
    agent.add("show_thinking", cfg.agent.show_thinking)
    agent.add("show_tools", cfg.agent.show_tools)
    agent.add("show_plan", cfg.agent.show_plan)
    agent.add("show_context", cfg.agent.show_context)
    agent.add("show_keywords", cfg.agent.show_keywords)
    agent.add("show_notices", cfg.agent.show_notices)
    agent.add("effort", cfg.agent.effort)
    agent.add("system_prompt", cfg.agent.system_prompt or "")
    if cfg.agent.browser_engine != "chromium":
        agent.add("browser_engine", cfg.agent.browser_engine)
    if cfg.agent.browser_profile:
        agent.add("browser_profile", cfg.agent.browser_profile)
    if cfg.agent.browser_cdp_endpoint:
        agent.add("browser_cdp_endpoint", cfg.agent.browser_cdp_endpoint)
    if not cfg.agent.browser_headless:
        agent.add("browser_headless", cfg.agent.browser_headless)
    if cfg.agent.browser_site_rules:
        agent.add("browser_site_rules", list(cfg.agent.browser_site_rules))
    if cfg.agent.status_items:
        # 有序项列表只在用户真的定制过时写入，保持配置文件干净。
        agent.add("status_items", list(cfg.agent.status_items))
    return agent


def _context_table(cfg: SparkConfig) -> tomlkit.items.Table:
    context = tomlkit.table()
    context.add("agents_md", cfg.context.agents_md)
    context.add("max_fragment_chars", cfg.context.max_fragment_chars)
    context.add("history_budget_chars", cfg.context.history_budget_chars)
    context.add("max_context_tokens", cfg.context.max_context_tokens)
    context.add("compact_threshold", cfg.context.compact_threshold)
    context.add("keep_recent_messages", cfg.context.keep_recent_messages)
    context.add("repo_map_enabled", cfg.context.repo_map_enabled)
    context.add("repo_map_max_chars", cfg.context.repo_map_max_chars)
    # 项目知识库检索参数：Web「知识库」页可改，漏写则保存后重启回到默认值。
    context.add("knowledge_enabled", cfg.context.knowledge_enabled)
    context.add("semantic_index_enabled", cfg.context.semantic_index_enabled)
    context.add("knowledge_top_k", cfg.context.knowledge_top_k)
    context.add("knowledge_max_chars", cfg.context.knowledge_max_chars)
    context.add("semantic_top_k", cfg.context.semantic_top_k)
    context.add("semantic_max_chars", cfg.context.semantic_max_chars)
    return context


def _memory_table(cfg: SparkConfig) -> tomlkit.items.Table:
    memory = tomlkit.table()
    memory.add("enabled", cfg.memory.enabled)
    memory.add("top_k", cfg.memory.top_k)
    memory.add("capacity", cfg.memory.capacity)
    memory.add("embedding_model", cfg.memory.embedding_model or "")
    memory.add("auto_extract", cfg.memory.auto_extract)
    # 嵌入/重排：默认关闭，但一旦用户开启就必须持久化，否则每次重启退回
    # 「关键词检索 + 无重排」，且 embedding_api_key 会静默丢失。
    memory.add("embedding_enabled", cfg.memory.embedding_enabled)
    memory.add("embedding_base_url", cfg.memory.embedding_base_url or "")
    if cfg.memory.embedding_api_key:
        memory.add("embedding_api_key", cfg.memory.embedding_api_key)
    memory.add("rerank_model", cfg.memory.rerank_model or "")
    return memory


def _mcp_servers_table(cfg: SparkConfig) -> tomlkit.items.Table | None:
    if not cfg.mcp_servers:
        return None
    mcp_aot = tomlkit.aot()
    for server in cfg.mcp_servers:
        srv_table = tomlkit.table(is_super_table=True)
        srv_table.add("name", server.name)
        if server.transport in {"sse", "streamable_http"}:
            srv_table.add("transport", server.transport)
            srv_table.add("readonly_tools", list(server.readonly_tools))
            if server.allowed_tools:
                srv_table.add("allowed_tools", list(server.allowed_tools))
            if server.http:
                http = tomlkit.table()
                http.add("url", server.http.url)
                if server.http.headers:
                    http.add("headers", server.http.headers)
                http.add("timeout_sec", server.http.timeout_sec)
                srv_table.add("http", http)
        else:
            srv_table.add("command", server.command)
            srv_table.add("args", list(server.args))
            if server.env:
                srv_table.add("env", dict(server.env))
            srv_table.add("readonly_tools", list(server.readonly_tools))
            if server.allowed_tools:
                srv_table.add("allowed_tools", list(server.allowed_tools))
        mcp_aot.append(srv_table)
    return tomlkit.table().add("servers", mcp_aot)


def _model_profiles_aot(cfg: SparkConfig) -> tomlkit.items.AoT | None:
    if not cfg.model_profiles:
        return None
    prof_aot = tomlkit.aot()
    for prof in cfg.model_profiles:
        pt = tomlkit.table()
        pt.add("id", prof.id)
        pt.add("name", prof.name)
        pt.add("provider", prof.provider)
        pt.add("base_url", prof.base_url or "")
        pt.add("model", prof.model or "")
        pt.add("api_key", prof.api_key or "")
        if "api_key_env" in prof.model_fields_set:
            pt.add("api_key_env", prof.api_key_env)
        # 档案级韧性字段：``spark profile use`` 会把它们同步到 provider，
        # 不持久化等于切换档案后凭据池/回退链凭空消失。
        if prof.api_keys:
            pt.add("api_keys", list(prof.api_keys))
        if prof.fallback_models:
            pt.add("fallback_models", list(prof.fallback_models))
        if prof.small_model:
            pt.add("small_model", prof.small_model)
        prof_aot.append(pt)
    return prof_aot


def _plugins_table(cfg: SparkConfig) -> tomlkit.items.Table:
    table = tomlkit.table()
    table.add("enabled", list(cfg.plugins.enabled))
    table.add("require_signature", cfg.plugins.require_signature)
    return table


def _hooks_aot(cfg: SparkConfig) -> tomlkit.items.AoT | None:
    if not cfg.hooks:
        return None
    hook_aot = tomlkit.aot()
    for hook in cfg.hooks:
        ht = tomlkit.table()
        ht.add("event", hook.event)
        ht.add("command", hook.command)
        ht.add("args", list(hook.args))
        ht.add("name", hook.name or "")
        ht.add("timeout_sec", hook.timeout_sec)
        ht.add("on_deny", hook.on_deny or "")
        hook_aot.append(ht)
    return hook_aot


def _permission_rules_aot(cfg: SparkConfig) -> tomlkit.items.AoT | None:
    if not cfg.permission_rules:
        return None
    pr_aot = tomlkit.aot()
    for rule in cfg.permission_rules:
        rt = tomlkit.table()
        rt.add("action", rule.action)
        rt.add("resource", rule.resource)
        if rule.tool:
            rt.add("tool", rule.tool)
        pr_aot.append(rt)
    return pr_aot


def _approval_profiles_aot(cfg: SparkConfig) -> tomlkit.items.AoT | None:
    if not cfg.approval_profiles:
        return None
    ap_aot = tomlkit.aot()
    for profile in cfg.approval_profiles:
        pt = tomlkit.table()
        pt.add("id", profile.id)
        pt.add("name", profile.name)
        pt.add("approval", profile.approval)
        pt.add("tools", list(profile.tools))
        pt.add("system_prompt", profile.system_prompt or "")
        pt.add("model_profile_id", profile.model_profile_id or "")
        ap_aot.append(pt)
    return ap_aot


def save_config(cfg: SparkConfig, path: Path | None = None) -> Path:
    """Persist configuration as TOML using the official ``tomlkit`` library.

    ``tomlkit`` produces spec-compliant TOML with correct quoting, escaping of
    special characters, and proper handling of arrays and inline tables — none of
    which we had to invent.
    """
    path = path or default_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)

    doc = tomlkit.document()
    doc.add("active_profile_id", cfg.active_profile_id or "")
    doc.add(
        tomlkit.comment("Spark agent configuration — edit with: spark config set <key> <value>")
    )
    doc.add(tomlkit.nl())

    doc.add("provider", _provider_table(cfg))
    doc.add("agent", _agent_table(cfg))
    doc.add("context", _context_table(cfg))
    doc.add("memory", _memory_table(cfg))
    # [[mcp.servers]]
    mcp = _mcp_servers_table(cfg)
    if mcp is not None:
        doc.add("mcp", mcp)
    # [[model_profiles]]
    profiles = _model_profiles_aot(cfg)
    if profiles is not None:
        doc.add("model_profiles", profiles)
    # [[hooks]]
    hooks = _hooks_aot(cfg)
    if hooks is not None:
        doc.add("hooks", hooks)
    # [plugins]
    doc.add("plugins", _plugins_table(cfg))
    # [[permission_rules]]
    rules = _permission_rules_aot(cfg)
    if rules is not None:
        doc.add("permission_rules", rules)
    # [replay]
    doc.add("replay", tomlkit.table().add("enabled", bool(cfg.replay.enabled)))
    # [updater]
    updater_table = tomlkit.table().add("mode", cfg.updater.mode)
    updater_table.add("channel", cfg.updater.channel)
    doc.add("updater", updater_table)
    # [[approval_profiles]] + active id（H4 审批/行为档案）
    ap = _approval_profiles_aot(cfg)
    if ap is not None:
        doc.add("approval_profiles", ap)
    doc.add("active_approval_profile_id", cfg.active_approval_profile_id or "")

    output = tomlkit.dumps(doc)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(output, encoding="utf-8")  # noqa: E501
    os.replace(tmp, path)
    _harden_permissions(path)
    return path


def _harden_permissions(f: Path) -> None:
    """收紧配置文件权限（内含 API Key / 访问令牌）。

    POSIX：chmod 600。Windows：chmod 只拨只读位、不限制其他账户读取，
    必须用 icacls 移除继承并只保留当前用户 SID。全部失败安全。
    """
    if sys.platform == "win32":
        sid = _win_user_sid()
        if sid:
            try:
                completed = run_bounded(
                    ["icacls", str(f), "/inheritance:r", "/grant:r", f"*{sid}:F"],
                    timeout=30,
                    creationflags=CREATE_NO_WINDOW,
                )
                if completed.returncode == 0:
                    return
            except OSError:
                pass
    try:
        os.chmod(f, 0o600)
    except OSError:
        pass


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
