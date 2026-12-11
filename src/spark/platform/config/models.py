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
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, get_args

from pydantic import BaseModel, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from spark.capabilities import ModelCapabilities, effective_context_limit, infer_capabilities
from spark.errors import ConfigError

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
    # 内联编辑专用模型——留空 = 主模型。主 Agent 可换快模型，内联仍用代码质量更稳的模型。
    inline_model: str = ""
    #: 流式调用的停顿保护：超过这个秒数没有任何 chunk，就切下一个模型。
    #: 这是兜底，不是正常延迟目标；推理模型需要更长首 token 时可调大。
    stream_stall_timeout_sec: int = Field(default=30, ge=5, le=300)
    #: 推理模型思考开关。``default`` 用端点默认值；``disabled`` 显式关闭，
    #: 适合批量长任务（某类端点的思考会吃光 token 预算，正文为空）。
    thinking: Literal["default", "disabled", "enabled"] = "default"
    #: M1 能力表：推理档 / 原生工具 / 结构化通道 / 上下文窗口。
    #: 未显式配置时按 provider+model 保守推断；显式配置永远优先。
    capabilities: ModelCapabilities = Field(default_factory=ModelCapabilities)

    @model_validator(mode="after")
    def _infer_model_capabilities(self) -> "ProviderConfig":
        if "capabilities" not in self.model_fields_set:
            self.capabilities = infer_capabilities(self.name, self.model)
        return self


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
    # P1-9 运行时治理：配额与熔断。0 = 不限额；阈值/冷却只对连续失败生效。
    max_calls_per_minute: int = Field(default=120, ge=0, le=100_000)
    failure_threshold: int = Field(default=5, ge=1, le=100)
    cooldown_sec: int = Field(default=30, ge=1, le=3600)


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
    #: 从“显式验证通过”的成功回合提炼流程卡；卡片按工作区隔离，可单独删除。
    procedure_enabled: bool = True
    rerank_model: str = ""  # 留空 = 不启用重排；填 BAAI/bge-reranker-v2-m3 等本地模型
    #: 低重要度记忆的保留天数；0 = 不按时间淘汰。容量淘汰仍单独生效。
    retention_days: int = Field(default=180, ge=0, le=3650)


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
    #: 档案级能力声明；激活时原样同步到 ProviderConfig。
    capabilities: ModelCapabilities = Field(default_factory=ModelCapabilities)

    @model_validator(mode="after")
    def _infer_model_capabilities(self) -> "ModelProfile":
        if "capabilities" not in self.model_fields_set:
            self.capabilities = infer_capabilities(self.provider, self.model)
        return self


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
    exec_backend: Literal["python", "rust"] = "python"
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

    @property
    def effective_context_tokens(self) -> int:
        """模型声明的 context_window 优先，否则回落到全局预算。"""
        return effective_context_limit(self)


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
