import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import type { AutoSelectResult, FullConfig, McpServer, ModelDiscoveryResult, ProbeResult, SettingsPayload, Status } from "../types"
import { autoSelectModels, discoverModels, fetchConfig, fetchModelScoreboard, fetchProviderPresets, saveSettings, testConnection, savePermissionRules, deletePermissionRule, setDemoMode, type McpRegistryItem } from "../api"
import type { ModelScoreboard } from "../types"
import ShortcutsSection from "./ShortcutsSection"
import ModelProfilesSection from "./ModelProfilesSection"
import ModelRuntimeCard from "./ModelRuntimeCard"
import { McpRegistryModal } from "./McpRegistryModal"
import { Modal } from "./Modal"
import KnowledgeSettings from "./KnowledgeSettings"
import MemorySettings from "./MemorySettings"
import HooksSettings from "./HooksSettings"
import HealthSection from "./HealthSection"
import AuditSection from "./AuditSection"
import CapabilitiesSection from "./CapabilitiesSection"
import { PALETTES, type Palette, type Theme } from "../theme"
import { Badge, Button, Field, IconButton, Select, Spinner, TextArea, TextInput, Toggle, cls } from "./ui"
import { BrandMark } from "./BrandMark"
import { IconBrain, IconCheck, IconChevronDown, IconCommand, IconFile, IconGlobe, IconKey, IconLayers, IconMoon, IconPlus, IconRefresh, IconSearch, IconSettings, IconStethoscope, IconSun, IconTerminal, IconTrash, IconWrench, IconX } from "./icons"
import { MVP_SETTINGS_TABS } from "../mvp"
import { PROVIDER_LABELS, providerLabel } from "../providerOptions"
import { useSessionStore } from "../store/sessionStore"
import { getCachedConfig, setCachedConfig } from "../store/settingsCache"
import { useUiStore, type SettingsTab } from "../store/uiStore"
import { t, type TranslationKey } from "../i18n"
import { notificationsEnabled, notificationPermission, requestNotificationPermission, setNotificationsEnabled } from "../notify"

/** 色块取样用静态色：CSS 变量要到 applyPalette 之后才变，静态表更直观 */
const PALETTE_SWATCH: Record<Palette, string> = {
  ember: "#ff7a2f",
  ocean: "#2f9dff",
  forest: "#35c98a",
  violet: "#a07dff",
  mono: "#b9b9c4",
}

type Tab = SettingsTab

const TAB_GROUPS: {
  key: string
  labelKey: TranslationKey
  icon: React.ReactNode
  tabs: { key: Tab; labelKey: TranslationKey; icon: React.ReactNode }[]
}[] = [
  {
    key: "model",
    labelKey: "settings.page.model",
    icon: <IconLayers size={15} />,
    tabs: [
      { key: "model", labelKey: "tab.model", icon: <IconLayers size={14} /> },
      { key: "agent", labelKey: "tab.agent", icon: <IconTerminal size={14} /> },
      { key: "memory", labelKey: "tab.memory", icon: <IconBrain size={14} /> },
      { key: "knowledge", labelKey: "tab.knowledge", icon: <IconFile size={14} /> },
    ],
  },
  {
    key: "appearance",
    labelKey: "settings.page.appearance",
    icon: <IconSun size={15} />,
    tabs: [
      { key: "display", labelKey: "tab.display", icon: <IconSun size={14} /> },
      { key: "shortcuts", labelKey: "tab.shortcuts", icon: <IconCommand size={14} /> },
    ],
  },
  {
    key: "system",
    labelKey: "settings.page.system",
    icon: <IconSettings size={15} />,
    tabs: [
      { key: "security", labelKey: "tab.security", icon: <IconKey size={14} /> },
      { key: "hooks", labelKey: "tab.hooks", icon: <IconWrench size={14} /> },
      { key: "mcp", labelKey: "tab.mcp", icon: <IconGlobe size={14} /> },
      { key: "advanced", labelKey: "tab.advanced", icon: <IconStethoscope size={14} /> },
    ],
  },
]

interface Props {
  onClose: () => void
  onSaved: (s: Status) => void
}

function preferredFreeModel(ids: string[]): string {
  return ids.find((id) => /free|免费/i.test(id)) ?? ids[0] ?? ""
}

function orderedFallbackModels(ids: string[], primary: string): string[] {
  const alternatives = ids.filter((id) => id !== primary)
  const free = alternatives.filter((id) => /free|免费/i.test(id))
  return [...free, ...alternatives.filter((id) => !free.includes(id))]
}

function pickSmallModel(ids: string[], primary: string): string {
  const candidates = ids.filter((id) => id !== primary)
  return candidates.find((id) => /flash|mini|small|haiku|lite|turbo/i.test(id)) ?? ""
}

function formatTokenCount(value: number | null | undefined): string {
  if (!value || value <= 0) return ""
  if (value >= 1_000_000) return `${Math.round(value / 1_000_000)}M`
  if (value >= 1_000) return `${Math.round(value / 1_000)}K`
  return String(value)
}

function normalizeBaseUrl(value: string): string {
  return value.trim().replace(/\/+$/, "")
}

const DEFAULT_MEMORY: NonNullable<FullConfig["memory"]> = {
  enabled: true,
  top_k: 6,
  capacity: 500,
  retention_days: 180,
  embedding_model: "text-embedding-3-small",
  auto_extract: true,
  procedure_enabled: true,
  embedding_enabled: false,
  embedding_base_url: "",
  rerank_model: "",
}

export default function SettingsDrawer({ onClose, onSaved }: Props) {
  const lang = useUiStore((s) => s.lang)
  const setLang = useUiStore((s) => s.setLang)
  const requestedTab = useUiStore((s) => s.settingsTab)
  const [tab, setTab] = useState<SettingsTab>(requestedTab || "model")
  const [settingsQuery, setSettingsQuery] = useState("")
  const activeGroup = TAB_GROUPS.find((group) => group.tabs.some((item) => item.key === tab)) ?? TAB_GROUPS[0]
  // MVP 1.0: hidden tabs must not remain reachable through deep links or stale localStorage.
  useEffect(() => {
    const visible = new Set<string>(MVP_SETTINGS_TABS)
    if (!visible.has(tab)) setTab("model")
  }, [tab, setTab])
  const settingsGroups = useMemo(() => {
    const q = settingsQuery.trim().toLowerCase()
    if (!q) return TAB_GROUPS
    return TAB_GROUPS.map((group) => {
      const labelMatch = t(group.labelKey, lang).toLowerCase().includes(q)
      return labelMatch ? group : { ...group, tabs: group.tabs.filter((item) => t(item.labelKey, lang).toLowerCase().includes(q)) }
    }).filter((group) => group.tabs.length > 0)
  }, [settingsQuery, lang])
  useEffect(() => {
    if (!settingsQuery.trim() || settingsGroups.length === 0) return
    if (!settingsGroups.some((group) => group.key === activeGroup.key)) {
      setTab(settingsGroups[0].tabs[0].key)
    }
  }, [settingsQuery, settingsGroups, activeGroup.key])
  const activeTabs = settingsGroups.find((group) => group.key === activeGroup.key)?.tabs ?? activeGroup.tabs
  const [cfg, setCfg] = useState<FullConfig | null>(() => getCachedConfig())
  // provider 的合法取值以后端 /api/providers/presets 为准；旧的前端清单只留文案映射。
  const [providerNames, setProviderNames] = useState<string[]>([])
  useEffect(() => {
    let alive = true
    void fetchProviderPresets()
      .then((data) => {
        if (alive && data.providers?.length) setProviderNames(data.providers)
      })
      .catch(() => undefined)
    return () => {
      alive = false
    }
  }, [])
  const [probe, setProbe] = useState<ProbeResult | null>(null)
  const [discovered, setDiscovered] = useState<ModelDiscoveryResult | null>(null)
  const [discoveryBusy, setDiscoveryBusy] = useState(false)
  const [autoBusy, setAutoBusy] = useState(false)
  const [autoResult, setAutoResult] = useState<AutoSelectResult | null>(null)
  const [scoreboard, setScoreboard] = useState<ModelScoreboard | null>(null)
  const [apiKeyInput, setApiKeyInput] = useState("")
  const [notice, setNotice] = useState("")
  const [busy, setBusy] = useState<"save" | "test" | null>(null)
  const [demoBusy, setDemoBusy] = useState(false)
  const [advancedOpen, setAdvancedOpen] = useState(false)
  const [protectedText, setProtectedText] = useState("")
  const [memoryApiKey, setMemoryApiKey] = useState("")
  const [mcpRows, setMcpRows] = useState<McpServer[]>([])
  const [mcpErrors, setMcpErrors] = useState<string[]>([])
  const [mcpStatus, setMcpStatus] = useState<NonNullable<FullConfig["mcp_status"]>>([])
  const [mcpBoot, setMcpBoot] = useState<FullConfig["mcp_boot"]>()
  const [mcpBusy, setMcpBusy] = useState(false)
  const [showRegistry, setShowRegistry] = useState(false)
  // Raw HTTP header text per MCP server (keyed by name), so a half-typed
  // "Authorization:" line is not parsed away mid-keystroke.
  const [headerText, setHeaderText] = useState<Record<string, string>>({})
  // 治理面：权限规则/审批档案走各自的即时端点（与模型档案同构），
  // 不塞进 /api/settings 的统一保存——它们是安全边界变更，需要独立反馈。
  const [ruleBusy, setRuleBusy] = useState(false)
  const [ruleDraft, setRuleDraft] = useState<{ action: "allow" | "prompt" | "deny"; resource: string; tool: string }>({ action: "deny", resource: "", tool: "" })
  // Single source of truth is the UI store: a local copy left the command
  // palette computing "next theme" from a stale value.
  const theme = useUiStore((s) => s.theme)
  const setTheme = useUiStore((s) => s.setTheme)
  const palette = useUiStore((s) => s.palette)
  const setPalette = useUiStore((s) => s.setPalette)
  const pushToast = useUiStore((s) => s.pushToast)
  const setWorkbenchTab = useUiStore((s) => s.setWorkbenchTab)
  const setRightPanelOpen = useUiStore((s) => s.setRightPanelOpen)
  const setSidebarOpen = useUiStore((s) => s.setSidebarOpen)
  const requestConfirm = useUiStore((s) => s.requestConfirm)
  // 注意：hook 必须全部在 `if (!cfg)` 早退之前，否则首次渲染（cfg 仍是 null）
  // 与数据到达后的渲染 hook 数量不一致，React 直接抛 #310 白屏。
  const [notifyOn, setNotifyOn] = useState(() => notificationsEnabled())
  const [notifyPerm, setNotifyPerm] = useState(() => notificationPermission())
  const dirtyRef = useRef({ cfg: false, mcp: false })
  // Loaded env-var name, so an untouched field is never re-submitted (a legacy
  // config value that fails today's validation must not break unrelated saves).
  const apiKeyEnvRef = useRef("")
  // Saved endpoint, used to decide whether the stored key may be reused while
  // the user is still editing the Base URL.
  const savedBaseUrlRef = useRef("")
  // Latest config without making discovery effects depend on every keystroke.
  const cfgRef = useRef<FullConfig | null>(null)
  cfgRef.current = cfg
  // Avoid re-listing the same endpoint after a save echoes the same config.
  const lastDiscoveryRef = useRef("")

  function patchAgent(patch: Partial<FullConfig["agent"]>) {
    dirtyRef.current.cfg = true
    setCfg((c) => (c ? { ...c, agent: { ...c.agent, ...patch } } : c))
  }

  function patchContext(patch: Partial<FullConfig["context"]>) {
    dirtyRef.current.cfg = true
    setCfg((c) => (c ? { ...c, context: { ...c.context, ...patch } } : c))
  }

  function patchMemory(patch: Partial<NonNullable<FullConfig["memory"]>>) {
    dirtyRef.current.cfg = true
    setCfg((c) => (c ? { ...c, memory: { ...(c.memory ?? DEFAULT_MEMORY), ...patch } } : c))
  }

  function headersToText(headers: Record<string, string> | undefined): string {
    return Object.entries(headers ?? {}).map(([k, v]) => `${k}: ${v}`).join("\n")
  }

  function textToHeaders(raw: string): Record<string, string> {
    const out: Record<string, string> = {}
    for (const line of raw.split("\n")) {
      const idx = line.indexOf(":")
      if (idx <= 0) continue
      const key = line.slice(0, idx).trim()
      if (key) out[key] = line.slice(idx + 1).trim()
    }
    return out
  }

  function patchMcp(i: number, patch: Partial<McpServer>) {
    dirtyRef.current.mcp = true
    setMcpRows((rows) => rows.map((r, idx) => (idx === i ? { ...r, ...patch } : r)))
  }

  async function refreshMcpStatus() {
    setMcpBusy(true)
    try {
      const data = await fetchConfig()
      setMcpErrors(data.mcp_errors ?? [])
      setMcpStatus(data.mcp_status ?? [])
      setMcpBoot(data.mcp_boot)
      if (!dirtyRef.current.mcp) {
        setMcpRows(data.mcp_servers.map((s) => ({
          ...s,
          args: [...s.args],
          readonly_tools: [...s.readonly_tools],
          allowed_tools: [...(s.allowed_tools ?? [])],
        })))
        setHeaderText(Object.fromEntries(data.mcp_servers.map((s) => [s.name, headersToText(s.http?.headers)])))
      }
      setNotice(t("mcp.healthOk", lang, { n: data.mcp_servers.length }))
    } catch (e) {
      setNotice(t("settings.loadFailed", lang, { msg: e instanceof Error ? e.message : String(e) }))
    } finally {
      setMcpBusy(false)
    }
  }

  function handleRegistryPick(item: McpRegistryItem) {
    if (busy === "save") return
    const remoteUrl = item.remote_url?.trim() || ""
    if (!item.suggested_command && !remoteUrl) return
    dirtyRef.current.mcp = true
    const base = (item.name || item.title || "mcp").replace(/[^a-zA-Z0-9_-]+/g, "-").replace(/^-+|-+$/g, "")
    const env: Record<string, string> = {}
    for (const field of item.required_env ?? []) {
      if (field.required) env[field.name] = ""
    }
    const isRemote = !item.suggested_command
    setMcpRows((rows) => {
      const taken = new Set(rows.map((r) => r.name))
      let name = base || "mcp"
      for (let n = 2; taken.has(name); n += 1) name = `${base}-${n}`
      return [
        ...rows,
        {
          name,
          command: isRemote ? "" : item.suggested_command!,
          args: isRemote ? [] : [...item.suggested_args],
          env,
          readonly_tools: [...(item.suggested_readonly_tools ?? [])],
          allowed_tools: [...(item.suggested_allowed_tools ?? [])],
          transport: isRemote ? "streamable_http" : "stdio",
          http: isRemote ? { url: remoteUrl, headers: {}, timeout_sec: 30 } : null,
        },
      ]
    })
    setShowRegistry(false)
  }

  useEffect(() => {
    fetchConfig()
      .then((data) => {
        if (!dirtyRef.current.cfg) {
          setCachedConfig(data)
          setCfg(data)
        }
        savedBaseUrlRef.current = data.provider.base_url
        if (!dirtyRef.current.mcp) {
          setMcpRows(data.mcp_servers.map((s) => ({
            ...s,
            args: [...s.args],
            readonly_tools: [...s.readonly_tools],
            allowed_tools: [...(s.allowed_tools ?? [])],
          })))
          setHeaderText(Object.fromEntries(data.mcp_servers.map((s) => [s.name, headersToText(s.http?.headers)])))
          setMcpErrors(data.mcp_errors ?? [])
          setMcpStatus(data.mcp_status ?? [])
          setMcpBoot(data.mcp_boot)
        }
        setProtectedText(data.agent.protected_paths?.join("\n") ?? "")
        apiKeyEnvRef.current = data.provider.api_key_env ?? ""
      })
      .catch((e) => setNotice(t("settings.loadFailed", lang, { msg: e instanceof Error ? e.message : String(e) })))
    // 挂载时初始化一次：open 时组件才挂载，语言切换不应重拉配置
    // （会覆盖用户尚未保存的编辑）。
    // 加入依赖会随重渲染反复触发网络请求。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [onClose])

  async function handleSave() {
    if (!cfg) return
    setBusy("save")
    setNotice("")
    try {
      const payload: SettingsPayload = {
        provider: {
          name: cfg.provider.name,
          base_url: cfg.provider.base_url,
          model: cfg.provider.model,
          // Empty means "keep the stored key": the backend falls back to
          // cfg.provider.api_key / the env var when this is blank.
          api_key: apiKeyInput.trim(),
          fallback_models: cfg.provider.fallback_models,
          small_model: cfg.provider.small_model,
          inline_model: cfg.provider.inline_model,
          // 环境变量名是可编辑字段；只有用户确实改过才提交，避免把历史配置
          // 里不合法的名字在无关保存时再次送上校验。
          ...(cfg.provider.api_key_env !== undefined && cfg.provider.api_key_env !== apiKeyEnvRef.current
            ? { api_key_env: cfg.provider.api_key_env }
            : {}),
        },
        agent: {
          approval: cfg.agent.approval,
          sandbox_mode: cfg.agent.sandbox_mode,
          protected_paths: protectedText.split("\n").map((s) => s.trim()).filter(Boolean),
          shell_timeout_sec: cfg.agent.shell_timeout_sec,
          max_tool_rounds: cfg.agent.max_tool_rounds,
          tool_preset: cfg.agent.tool_preset ?? "full",
          max_repeat_calls: cfg.agent.max_repeat_calls,
          max_turn_tokens: cfg.agent.max_turn_tokens,
          max_session_cost_usd: cfg.agent.max_session_cost_usd ?? 0,
          max_output_chars: cfg.agent.max_output_chars,
          show_thinking: cfg.agent.show_thinking,
          show_tools: cfg.agent.show_tools,
          show_plan: cfg.agent.show_plan,
          show_context: cfg.agent.show_context,
          show_keywords: cfg.agent.show_keywords,
          show_notices: cfg.agent.show_notices,
          effort: cfg.agent.effort,
          system_prompt: cfg.agent.system_prompt ?? "",
          // 只提交后端已回显的字段：老版本后端不认这些键时不要凭空造值。
          ...(cfg.agent.auto_review !== undefined ? { auto_review: cfg.agent.auto_review } : {}),
          ...(cfg.agent.network_access !== undefined ? { network_access: cfg.agent.network_access } : {}),
          ...(cfg.agent.format_on_write !== undefined ? { format_on_write: cfg.agent.format_on_write } : {}),
          ...(cfg.agent.browser_site_rules !== undefined ? { browser_site_rules: cfg.agent.browser_site_rules } : {}),
        },
        context: {
          compact_threshold: cfg.context.compact_threshold,
          max_context_tokens: cfg.context.max_context_tokens,
          keep_recent_messages: cfg.context.keep_recent_messages,
          history_budget_chars: cfg.context.history_budget_chars,
          max_fragment_chars: cfg.context.max_fragment_chars,
        },
        memory: {
          enabled: (cfg.memory ?? DEFAULT_MEMORY).enabled,
          top_k: (cfg.memory ?? DEFAULT_MEMORY).top_k,
          capacity: (cfg.memory ?? DEFAULT_MEMORY).capacity,
          retention_days: (cfg.memory ?? DEFAULT_MEMORY).retention_days ?? 180,
          embedding_model: (cfg.memory ?? DEFAULT_MEMORY).embedding_model,
          auto_extract: (cfg.memory ?? DEFAULT_MEMORY).auto_extract,
          procedure_enabled: (cfg.memory ?? DEFAULT_MEMORY).procedure_enabled ?? true,
          embedding_enabled: Boolean((cfg.memory ?? DEFAULT_MEMORY).embedding_enabled),
          embedding_base_url: (cfg.memory ?? DEFAULT_MEMORY).embedding_base_url ?? "",
          rerank_model: (cfg.memory ?? DEFAULT_MEMORY).rerank_model ?? "",
          ...(memoryApiKey.trim() ? { embedding_api_key: memoryApiKey.trim() } : {}),
        },
        mcp_servers: mcpRows.map((row) => ({
          ...row,
          env_replace: true,
          env: Object.fromEntries(
            Object.entries(row.env ?? {}).filter(([, value]) => String(value).trim() !== ""),
          ),
        })),
      }
      const data = await saveSettings(payload)
      // Re-base the form on what the backend actually stored, so masked echoes
      // and server-side normalisation are reflected without a reload.
      setCachedConfig(data.config)
      setCfg(data.config)
      setMemoryApiKey("")
      savedBaseUrlRef.current = data.config.provider.base_url
      setProtectedText(data.config.agent.protected_paths?.join("\n") ?? "")
      setMcpRows(data.config.mcp_servers.map((s) => ({
        ...s,
        args: [...s.args],
        readonly_tools: [...s.readonly_tools],
        allowed_tools: [...(s.allowed_tools ?? [])],
      })))
      setHeaderText(Object.fromEntries(data.config.mcp_servers.map((s) => [s.name, headersToText(s.http?.headers)])))
      setMcpErrors(data.mcp_errors ?? [])
      setMcpStatus(data.config.mcp_status ?? [])
      setMcpBoot(data.config.mcp_boot)
      apiKeyEnvRef.current = data.config.provider.api_key_env ?? ""
      if (data.mcp_errors && data.mcp_errors.length > 0) {
        setNotice(t("settings.savedWithMcpErrors", lang, { errors: data.mcp_errors.join("; ") }))
      } else if (data.status?.model && data.status.model !== data.config.provider.model) {
        // 当前会话被模型档案接管：配置已写入，但立即生效要激活档案，避免"改了没反应"的错觉
        setNotice(t("settings.savedProfileOverride", lang, { name: data.status.model }))
      } else {
        setNotice(t("settings.saved", lang))
      }
      dirtyRef.current.cfg = false
      dirtyRef.current.mcp = false
      onSaved(data.status)
      useSessionStore.getState().refreshSessions()
    } catch (e) {
      setNotice(t("settings.saveFailed", lang, { msg: e instanceof Error ? e.message : String(e) }))
    } finally {
      setBusy(null)
    }
  }

  function handleProfileActivated(status: Status, config: FullConfig) {
    setCfg(config)
    savedBaseUrlRef.current = config.provider.base_url
    apiKeyEnvRef.current = config.provider.api_key_env ?? ""
    lastDiscoveryRef.current = ""
    setApiKeyInput("")
    setDiscovered(null)
    setAutoResult(null)
    setProbe(null)
    dirtyRef.current.cfg = false
    onSaved(status)
  }

  const probeModel = useCallback(async (baseUrl: string, model: string, key: string, rounds = 1) => {
    if (!baseUrl.trim() || !model.trim()) return
    setBusy("test")
    setProbe(null)
    try {
      const res = await testConnection({ base_url: baseUrl, model, api_key: key, rounds })
      setProbe(res)
    } catch (e) {
      setNotice(t("settings.testFailed", lang, { msg: e instanceof Error ? e.message : String(e) }))
    } finally {
      setBusy(null)
    }
  }, [lang])

  const runDiscovery = useCallback(async (baseUrlArg: string, keyArg: string) => {
    const base = baseUrlArg.trim()
    if (!base) return
    setDiscoveryBusy(true)
    setDiscovered(null)
    setAutoResult(null)
    try {
      const result = await discoverModels({ base_url: base, api_key: keyArg.trim() })
      setDiscovered(result)
      if (!result.ok || result.models.length === 0) return
      const ids = result.models.map((m) => m.id)
      const currentModel = cfgRef.current?.provider.model.trim() ?? ""
      // Never overwrite a working model just because a gateway's list is
      // incomplete; only fill an empty field with the first advertised model.
      const primary = currentModel || preferredFreeModel(ids)
      setCfg((current) => {
        if (!current) return current
        const selected = result.models.find((m) => m.id === primary)
        const alternatives = orderedFallbackModels(ids, primary)
        const nextSmall = current.provider.small_model || pickSmallModel(ids, primary)
        const nextFallback = current.provider.fallback_models.length > 0
          ? current.provider.fallback_models
          : alternatives.slice(0, 2)
        const modelContext = selected?.context_length ?? null
        const nextContext = modelContext
          ? Math.min(current.context.max_context_tokens ?? modelContext, modelContext)
          : current.context.max_context_tokens
        const changed = primary !== current.provider.model
          || nextSmall !== current.provider.small_model
          || nextFallback.join("\u0000") !== current.provider.fallback_models.join("\u0000")
          || nextContext !== current.context.max_context_tokens
        if (changed) dirtyRef.current.cfg = true
        return {
          ...current,
          provider: {
            ...current.provider,
            model: primary,
            small_model: nextSmall,
            fallback_models: nextFallback,
          },
          context: { ...current.context, max_context_tokens: nextContext },
        }
      })
      // One cheap live round-trip tells the user whether the model actually
      // answers (several gateways list models they cannot serve).
      void probeModel(result.base_url || base, primary, keyArg, 1)
    } catch (e) {
      setDiscovered({
        ok: false,
        error: e instanceof Error ? e.message : String(e),
        base_url: base,
        models: [],
        latency_ms: 0,
      })
    } finally {
      setDiscoveryBusy(false)
    }
  }, [probeModel])

  async function handleDiscover() {
    if (!cfg) return
    if (cfg.provider.name === "mock" || cfg.provider.name === "llama_cpp") {
      setNotice(t("model.discoverLocal", lang))
      return
    }
    await runDiscovery(cfg.provider.base_url, apiKeyInput)
  }

  // Auto-discovery: once a valid Base URL + key (or the stored key for the
  // configured origin) is present, list models after a short typing pause.
  // It deliberately does not depend on the selected model, so auto-filling a
  // model cannot loop back into another network request.
  useEffect(() => {
    if (!cfg) return
    if (cfg.provider.name === "mock" || cfg.provider.name === "llama_cpp") return
    const base = cfg.provider.base_url.trim()
    if (!/^https?:\/\//i.test(base)) return
    const key = apiKeyInput.trim()
    const storedKeyForOrigin = cfg.provider.has_api_key
      && normalizeBaseUrl(base) === normalizeBaseUrl(savedBaseUrlRef.current)
    if (!key && !storedKeyForOrigin) return
    const signature = `${cfg.provider.name}|${normalizeBaseUrl(base)}|${key ? "explicit" : "stored"}`
    if (lastDiscoveryRef.current === signature) return
    const timer = window.setTimeout(() => {
      lastDiscoveryRef.current = signature
      void runDiscovery(base, key)
    }, 1000)
    return () => window.clearTimeout(timer)
    // Only endpoint/key changes should retrigger discovery; cfg itself changes
    // on every auto-fill and would create a loop.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cfg?.provider.name, cfg?.provider.base_url, cfg?.provider.has_api_key, apiKeyInput, runDiscovery])

  useEffect(() => {
    let alive = true
    void fetchModelScoreboard().then((data) => {
      if (alive) setScoreboard(data)
    })
    return () => { alive = false }
  }, [])

  async function handleAutoSelect(includeAll = false) {
    if (!cfg) return
    if (cfg.provider.name === "mock" || cfg.provider.name === "llama_cpp") {
      setNotice(t("model.discoverLocal", lang))
      return
    }
    const base = cfg.provider.base_url.trim()
    if (!base) {
      setNotice(t("model.autoFail", lang, { error: "Base URL is empty" }))
      return
    }
    setAutoBusy(true)
    setAutoResult(null)
    try {
      const result = await autoSelectModels({
        base_url: base,
        api_key: apiKeyInput.trim(),
        max_candidates: includeAll ? 24 : 4,
        include_all: includeAll,
        max_fallbacks: includeAll ? 8 : 2,
      })
      setAutoResult(result)
      if (!result.ok || !result.selected) {
        setNotice(t("model.autoNone", lang))
        return
      }
      setCfg((current) => {
        if (!current) return current
        dirtyRef.current.cfg = true
        return {
          ...current,
          provider: {
            ...current.provider,
            model: result.selected as string,
            fallback_models: result.fallback_models ?? [],
          },
        }
      })
      setNotice(t(includeAll ? "model.autoPoolFound" : "model.autoFound", lang, {
        model: result.selected,
        count: includeAll
          ? (result.fallback_models?.length ?? 0)
          : (result.candidates?.filter((c) => c.ok).length ?? 1),
      }))
      void probeModel(base, result.selected, apiKeyInput, 1)
    } catch (e) {
      const message = e instanceof Error ? e.message : String(e)
      setAutoResult({ ok: false, error: message, base_url: base, candidates: [] })
      setNotice(t("model.autoFail", lang, { error: message }))
    } finally {
      setAutoBusy(false)
    }
  }

  async function handleTest() {
    // Mock is a local, offline provider: there is no endpoint to probe. Keep
    // the button honest instead of reporting a misleading 502 from a URL the
    // user never intended to reach.
    if (cfg?.provider.name === "mock") {
      setProbe(null)
      setNotice(t("model.mockNotice", lang))
      return
    }
    if (cfg?.provider.name === "llama_cpp") {
      setProbe(null)
      setNotice(lang === "zh" ? "本地 GGUF 由应用内加载，直接发消息即可；首次加载会慢几秒。" : "Local GGUF is loaded in-process; send a message directly. The first load takes a few seconds.")
      return
    }
    if (!cfg) return
    await probeModel(cfg.provider.base_url, cfg.provider.model, apiKeyInput.trim(), 2)
  }

  async function refreshGovernance() {
    const data = await fetchConfig()
    setCfg((c) => (c ? { ...c, permission_rules: data.permission_rules } : c))
  }

  async function addRule() {
    const next = [...(cfg?.permission_rules ?? []), { action: ruleDraft.action, resource: ruleDraft.resource.trim(), tool: ruleDraft.tool.trim() }]
    setRuleBusy(true)
    try {
      await savePermissionRules(next)
      await refreshGovernance()
      setRuleDraft({ action: "deny", resource: "", tool: "" })
      setNotice(t("advanced.ruleSaved", lang))
    } catch (e) {
      setNotice(t("settings.saveFailed", lang, { msg: e instanceof Error ? e.message : String(e) }))
    } finally {
      setRuleBusy(false)
    }
  }

  function removeRule(index: number) {
    const rule = cfg?.permission_rules?.[index]
    requestConfirm({
      title: t("advanced.confirmDeleteRuleTitle", lang),
      message: t("advanced.confirmDeleteRuleMessage", lang, {
        tool: rule?.tool || "—",
        resource: rule?.resource || "—",
      }),
      confirmLabel: t("common.delete", lang),
      danger: true,
      onConfirm: () => void deleteRule(index),
    })
  }

  async function deleteRule(index: number) {
    setRuleBusy(true)
    try {
      await deletePermissionRule(index)
      await refreshGovernance()
    } catch (e) {
      setNotice(t("settings.saveFailed", lang, { msg: e instanceof Error ? e.message : String(e) }))
    } finally {
      setRuleBusy(false)
    }
  }

  if (!cfg) {
    return (
      <Modal
        open
        onClose={onClose}
        label={t("settings.title", lang)}
        panelClassName="settings-shell flex h-[min(92vh,680px)] w-[min(96vw,920px)] items-center justify-center rounded-2xl border border-line bg-canvas shadow-[var(--shadow)]"
      >
        <div className="flex max-w-[300px] flex-col items-center gap-3 px-6 text-center">
          {notice ? (
            <>
              <p className="break-words text-[12px] leading-relaxed text-err">{notice}</p>
              <Button size="sm" variant="outline" onClick={onClose}>{t("common.close", lang)}</Button>
            </>
          ) : (
            <>
              <Spinner size={20} className="text-accent" />
              <p className="text-[11.5px] text-ink3">{t("common.loading", lang)}</p>
            </>
          )}
        </div>
      </Modal>
    )
  }

  const selectedDiscoveredModel = discovered?.models.find((m) => m.id === cfg.provider.model)
  const selectedContext = formatTokenCount(selectedDiscoveredModel?.context_length)
  const selectedOutput = formatTokenCount(selectedDiscoveredModel?.max_output_tokens)

  const displayKeys: { key: keyof FullConfig["agent"] & `show_${string}`; label: string }[] = [
    { key: "show_thinking", label: t("display.thinking", lang) },
    { key: "show_tools", label: t("display.tools", lang) },
    { key: "show_plan", label: t("display.plan", lang) },
    { key: "show_context", label: t("display.context", lang) },
    { key: "show_keywords", label: t("display.keywords", lang) },
    { key: "show_notices", label: t("display.notices", lang) },
  ]

  return (
    <Modal
      open
      onClose={onClose}
      label={t("settings.title", lang)}
      panelClassName="settings-shell anim-fade flex h-[100dvh] w-full flex-col overflow-hidden border-0 bg-canvas sm:h-[min(92vh,680px)] sm:w-[min(96vw,920px)] sm:rounded-2xl sm:border sm:border-line sm:shadow-[var(--shadow)]"
    >
      <aside className="settings-shell flex h-full min-h-0 w-full flex-col overflow-hidden bg-canvas">
        <div className="flex h-full min-h-0">
          {/* 左导航（桌面） */}
          <nav className="settings-nav hidden w-[200px] shrink-0 flex-col border-r border-line bg-sidebar sm:flex">
            <div className="flex items-center gap-2 px-4 py-3.5">
              <IconSettings size={16} className="text-accent" />
              <span className="text-[14px] font-semibold text-ink">{t("settings.title", lang)}</span>
            </div>
            <div className="px-2 pb-1">
              <div className="relative">
                <IconSearch size={12} className="pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2 text-ink3" />
                <input
                  value={settingsQuery}
                  onChange={(e) => setSettingsQuery(e.target.value)}
                  placeholder={t("settings.searchPh", lang)}
                  aria-label={t("settings.searchPh", lang)}
                  className="w-full rounded-lg border border-line bg-panel2 py-1.5 pr-2 pl-7 text-[11px] text-ink outline-none placeholder:text-ink3 focus:border-accent"
                />
              </div>
            </div>
            <div className="flex flex-1 flex-col gap-1 overflow-y-auto px-2 py-1">
              {settingsGroups.map((group) => (
                <button
                  key={group.key}
                  type="button"
                  data-settings-page={group.key}
                  onClick={() => setTab(group.tabs[0].key)}
                  aria-current={activeGroup.key === group.key ? "page" : undefined}
                  className={cls(
                    "flex items-center gap-2.5 rounded-[9px] px-3 py-2 text-left text-[12.5px] font-semibold transition-colors duration-150",
                    activeGroup.key === group.key ? "bg-selected text-ink" : "text-ink2 hover:bg-hover hover:text-ink",
                  )}
                >
                  <span className={cls("shrink-0", activeGroup.key === group.key ? "text-accent" : "text-ink3")}>{group.icon}</span>
                  {t(group.labelKey, lang)}
                </button>
              ))}
              <div className="my-2 border-t border-line" />
              <p className="px-3 pb-1 text-[10px] font-bold tracking-wide text-ink3 uppercase">
                {t(activeGroup.labelKey, lang)}
              </p>
              {activeTabs.map((tb) => (
                <button
                  key={tb.key}
                  type="button"
                  data-settings-tab={tb.key}
                  onClick={() => setTab(tb.key)}
                  aria-current={tab === tb.key ? "page" : undefined}
                  className={cls(
                    "relative flex items-center gap-2.5 rounded-[9px] px-3 py-2 text-left text-[12.5px] font-medium transition-colors duration-150",
                    tab === tb.key ? "bg-selected text-ink" : "text-ink2 hover:bg-hover hover:text-ink",
                  )}
                >
                  {tab === tb.key && (
                    <span aria-hidden className="absolute top-1/2 left-0 h-4 w-[2px] -translate-y-1/2 rounded-r bg-accent" />
                  )}
                  <span className={cls("shrink-0", tab === tb.key ? "text-accent" : "text-ink3")}>{tb.icon}</span>
                  {t(tb.labelKey, lang)}
                </button>
              ))}
              {settingsGroups.length === 0 && (
                <p className="px-3 py-2 text-[11px] text-ink3">{t("settings.noMatches", lang)}</p>
              )}
            </div>
            <div className="px-3 pb-3 pt-1">
              <div className="rounded-lg border border-line bg-panel2 px-3 py-2">
                <div className="flex items-center gap-1.5">
                  <BrandMark size={15} />
                  <p className="text-[10px] font-bold tracking-wide text-ink3">SPARK</p>
                </div>
                <p className="mt-1 text-[11px] leading-snug text-ink2">{t("settings.brandDesc", lang)}</p>
              </div>
            </div>
          </nav>

          {/* 右栏 */}
          <div className="flex min-h-0 min-w-0 flex-1 flex-col">
            <div className="flex items-center gap-2 border-b border-line px-4 py-3">
              <span className="text-sm font-semibold text-ink">{t("settings.title", lang)}</span>
              <IconButton title={t("common.close", lang)} onClick={onClose} className="ml-auto">
                <IconX size={15} />
              </IconButton>
            </div>

            {/* 移动端：一级 5 页 + 当前页细分 tab。左导航在 <sm 时隐藏 */}
            <div className="flex flex-col gap-1 border-b border-line px-2 py-1.5 sm:hidden">
              <div className="relative px-1">
                <IconSearch size={12} className="pointer-events-none absolute top-1/2 left-3.5 -translate-y-1/2 text-ink3" />
                <input
                  value={settingsQuery}
                  onChange={(e) => setSettingsQuery(e.target.value)}
                  placeholder={t("settings.searchPh", lang)}
                  aria-label={t("settings.searchPh", lang)}
                  className="w-full rounded-lg border border-line bg-panel2 py-1.5 pr-2 pl-7 text-[11px] text-ink outline-none placeholder:text-ink3 focus:border-accent"
                />
              </div>
              <div className="flex flex-wrap gap-1">
                {settingsGroups.map((group) => (
                  <button
                    key={group.key}
                    type="button"
                    data-settings-page={group.key}
                    onClick={() => setTab(group.tabs[0].key)}
                    aria-current={activeGroup.key === group.key ? "page" : undefined}
                    className={cls(
                      "flex shrink-0 items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-[12px] font-semibold transition-colors",
                      activeGroup.key === group.key ? "bg-selected text-ink" : "text-ink2 hover:bg-hover",
                    )}
                  >
                    <span className={activeGroup.key === group.key ? "text-accent" : "text-ink3"}>{group.icon}</span>
                    {t(group.labelKey, lang)}
                  </button>
                ))}
              </div>
              <div className="flex flex-wrap gap-1">
                {activeTabs.map((tb) => (
                  <button
                    key={tb.key}
                    type="button"
                    data-settings-tab={tb.key}
                    onClick={() => setTab(tb.key)}
                    aria-current={tab === tb.key ? "page" : undefined}
                    className={cls(
                      "flex shrink-0 items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-[12px] font-medium transition-colors",
                      tab === tb.key ? "bg-selected text-ink" : "text-ink2 hover:bg-hover",
                    )}
                  >
                    <span className={tab === tb.key ? "text-accent" : "text-ink3"}>{tb.icon}</span>
                    {t(tb.labelKey, lang)}
                  </button>
                ))}
              </div>
            </div>

        {/* 内容 */}
        <div className="flex-1 overflow-y-auto p-4 pb-24 sm:pb-4">
          {notice && (
            <div className="mb-3 flex items-start justify-between gap-2 rounded-lg border border-line bg-panel2 px-3 py-2 text-xs text-ink2">
              <span className="break-words">{notice}</span>
              <button type="button" onClick={() => setNotice("")} className="shrink-0 text-ink3 hover:text-ink">
                <IconX size={12} />
              </button>
            </div>
          )}

          {tab === "model" && (
            <div className="flex flex-col gap-4">
              <section className="flex flex-col gap-1 rounded-xl border border-line bg-panel px-3 py-2.5" data-testid="demo-mode-switch">
                <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between sm:gap-3">
                  <div className="flex min-w-0 items-center gap-1.5">
                    <span className={cls("h-1.5 w-1.5 shrink-0 rounded-full", cfg?.provider.name === "mock" ? "bg-warn" : "bg-ok")} />
                    <span className="truncate text-[12.5px] font-semibold text-ink">
                      {cfg?.provider.name === "mock" ? (lang === "zh" ? "当前：Mock 展示模式" : "Current: Mock demo mode") : (lang === "zh" ? "当前：真实模型模式" : "Current: live model mode")}
                    </span>
                  </div>
                <Button
                  data-testid="demo-mode-toggle"
                  variant={cfg?.provider.name === "mock" ? "primary" : "ghost"}
                  disabled={demoBusy}
                  className="w-full shrink-0 whitespace-nowrap sm:w-auto"
                  onClick={() => {
                    const next = !(cfg?.provider.name === "mock")
                    setDemoBusy(true)
                    setNotice("")
                    void setDemoMode(next)
                      .then(async (data) => {
                        const fresh = await fetchConfig()
                        setCfg(fresh)
                        onSaved(data.status)
                        setNotice(next
                          ? (lang === "zh" ? "已进入 Mock 展示模式：脚本回复，不连接真实模型" : "Mock demo mode: scripted replies, no real model")
                          : (lang === "zh" ? "已退出演示，恢复真实模型配置" : "Demo exited; live model config restored"))
                      })
                      .catch((e) => setNotice(lang === "zh" ? `切换失败：${e instanceof Error ? e.message : String(e)}` : `Switch failed: ${e instanceof Error ? e.message : String(e)}`))
                      .finally(() => setDemoBusy(false))
                  }}
                >
                  {cfg?.provider.name === "mock"
                    ? (lang === "zh" ? "退出演示，恢复真实模型" : "Exit demo, restore live model")
                    : (lang === "zh" ? "进入 Mock 展示模式" : "Enter Mock demo mode")}
                  </Button>
                </div>
                <p className="text-[10.5px] leading-relaxed text-ink3" title={lang === "zh" ? "Mock 只用脚本演示界面，不会伪装成真实回答。进入/退出都不丢配置；缺 Key、模型未下载、连接失败会如实报错。" : "Mock only scripts the UI; it never pretends to be a real reply. Switching preserves config; missing keys, models and connections are reported honestly."}>
                  {cfg?.provider.name === "mock"
                    ? (lang === "zh" ? "脚本回复，退出恢复真实模型" : "Scripted replies; exit restores the live model")
                    : (lang === "zh" ? "Mock 仅演示界面，不改真实配置" : "Mock UI only; the live config stays untouched")}
                </p>
              </section>
              <section className="flex flex-col gap-2.5 rounded-xl border border-line bg-panel p-4">
                <div className="flex items-center justify-between gap-3">
                  <h3 className="text-sm font-semibold text-ink">{t("settings.currentModel", lang)}</h3>
                  <Button size="sm" variant="outline" onClick={handleTest} disabled={busy === "test"}>
                    {busy === "test" ? <Spinner size={11} /> : t("model.testConnection", lang)}
                  </Button>
                </div>
                {probe && (
                  <div className={cls("rounded-lg border px-3 py-2 text-xs", probe.ok ? "border-ok/40 bg-ok/8 text-ok" : "border-err/40 bg-err/8 text-err")}>
                    {probe.ok ? t("settings.testOk", lang, { latency: probe.latency_ms ?? 0, model: probe.model ?? "" }) : t("settings.testFail", lang, { error: probe.error ?? "" })}
                  </div>
                )}
                {cfg.provider.name === "mock" && (
                  <div className="rounded-lg border border-warn/40 bg-warn/10 px-3 py-2 text-xs leading-relaxed text-warn">
                    {t("model.mockNotice", lang)}
                  </div>
                )}
                <Field label={t("model.provider", lang)}>
                  <Select value={cfg.provider.name} onChange={(e) => {
                    dirtyRef.current.cfg = true
                    lastDiscoveryRef.current = ""
                    setDiscovered(null)
                    setProbe(null)
                    setCfg((c) => (c ? { ...c, provider: { ...c.provider, name: e.target.value } } : c))
                  }}>
                    {(providerNames.length > 0 ? providerNames : Object.keys(PROVIDER_LABELS)).map((value) => (
                      <option key={value} value={value}>{providerLabel(value, lang)}</option>
                    ))}
                  </Select>
                </Field>
                <Field label={t("model.baseUrl", lang)}>
                  <TextInput value={cfg.provider.base_url} onChange={(e) => {
                    dirtyRef.current.cfg = true
                    lastDiscoveryRef.current = ""
                    setDiscovered(null)
                    setProbe(null)
                    setCfg((c) => (c ? { ...c, provider: { ...c.provider, base_url: e.target.value } } : c))
                  }} placeholder={t("model.baseUrlPh", lang)} />
                </Field>
                <Field label={t("model.model", lang)} hint={t("model.discoverHint", lang)}>
                  <div className="flex items-center gap-2">
                    <div className="min-w-0 flex-1">
                      <TextInput
                        list="spark-discovered-models"
                        value={cfg.provider.model}
                        onChange={(e) => {
                          dirtyRef.current.cfg = true
                          setProbe(null)
                          setCfg((c) => (c ? { ...c, provider: { ...c.provider, model: e.target.value } } : c))
                        }}
                        placeholder={t("model.modelPh", lang)}
                        className="font-mono"
                      />
                    </div>
                    <Button size="sm" variant="outline" onClick={() => void handleDiscover()} disabled={discoveryBusy}>
                      {discoveryBusy ? <Spinner size={11} /> : t("model.discover", lang)}
                    </Button>
                  </div>
                  {discovered?.ok && discovered.models.length > 0 && (
                    <div className="mt-2 flex flex-col gap-1.5">
                      <span className="text-[11px] font-medium text-ink2">{t("model.pickDiscovered", lang)}</span>
                      <Select
                        data-testid="model-discovered-select"
                        aria-label={t("model.pickDiscovered", lang)}
                        value={discovered.models.some((m) => m.id === cfg.provider.model) ? cfg.provider.model : ""}
                        onChange={(e) => {
                          const model = e.target.value
                          if (!model) return
                          dirtyRef.current.cfg = true
                          setProbe(null)
                          setCfg((c) => (c ? { ...c, provider: { ...c.provider, model } } : c))
                        }}
                      >
                        <option value="">{t("model.pickDiscoveredPlaceholder", lang)}</option>
                        {discovered.models.map((m) => (
                          <option key={m.id} value={m.id}>
                            {m.id}{m.context_length ? ` · ${formatTokenCount(m.context_length)} ctx` : ""}
                          </option>
                        ))}
                      </Select>
                      <span className="text-[10px] leading-relaxed text-ink3">{t("model.pickDiscoveredHint", lang)}</span>
                    </div>
                  )}
                  <div className="mt-1.5 flex flex-wrap items-center gap-2">
                    <Button
                      size="sm"
                      variant="outline"
                      data-testid="model-auto-select"
                      onClick={() => void handleAutoSelect()}
                      disabled={autoBusy || discoveryBusy || !cfg.provider.base_url.trim()}
                    >
                      {autoBusy ? (<><Spinner size={11} /> {t("model.autoSelecting", lang)}</>) : t("model.autoSelect", lang)}
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      data-testid="model-auto-pool"
                      onClick={() => void handleAutoSelect(true)}
                      disabled={autoBusy || discoveryBusy || !cfg.provider.base_url.trim()}
                      title={t("model.autoPoolHint", lang)}
                    >
                      {autoBusy ? (<><Spinner size={11} /> {t("model.autoPooling", lang)}</>) : t("model.autoPool", lang)}
                    </Button>
                    {autoResult?.ok && autoResult.selected && (
                      <span className="text-[10.5px] text-ok">
                        {t("model.autoFound", lang, { model: autoResult.selected, count: autoResult.candidates?.filter((c) => c.ok).length ?? 1 })}
                      </span>
                    )}
                    {autoResult && !autoResult.ok && (
                      <span className="text-[10.5px] text-err">
                        {t("model.autoFail", lang, { error: autoResult.error ?? t("model.autoNone", lang) })}
                      </span>
                    )}
                  </div>

                  {scoreboard && scoreboard.models.length > 0 && (
                    <div className="mt-2 rounded-lg border border-line bg-panel2/30 px-3 py-2" data-testid="model-scoreboard">
                      <div className="mb-1 flex items-center justify-between text-[11px] font-medium text-ink2">
                        <span>{t("model.scoreboard", lang)}</span>
                        <span className="text-ink3">{t("model.scoreboardWindow", lang, { n: scoreboard.window_per_model })}</span>
                      </div>
                      <div className="space-y-1">
                        {scoreboard.models.slice(0, 4).map((row) => (
                          <div key={`${row.provider}:${row.model}`} className="flex items-center justify-between gap-2 text-[10.5px] text-ink3">
                            <span className="min-w-0 truncate font-mono" title={row.model}>{row.model}</span>
                            <span className="shrink-0 tabular-nums">
                              {row.ttft_p50_ms == null ? t("model.scoreboardNoData", lang) : `TTFT p50 ${Math.round(row.ttft_p50_ms)}ms · p95 ${Math.round(row.ttft_p95_ms ?? 0)}ms`}
                              {" · "}{row.samples}
                            </span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  <datalist id="spark-discovered-models">
                    {discovered?.models.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.id}{m.context_length ? ` · ${formatTokenCount(m.context_length)} ctx` : ""}
                      </option>
                    ))}
                  </datalist>
                  {(discoveryBusy || discovered) && (
                    <div className={cls(
                      "rounded-lg border px-3 py-2 text-[11px] leading-relaxed",
                      discoveryBusy
                        ? "border-line bg-panel2/40 text-ink3"
                        : discovered?.ok
                          ? "border-ok/40 bg-ok/8 text-ok"
                          : "border-err/40 bg-err/8 text-err",
                    )}>
                      {discoveryBusy
                        ? t("model.discovering", lang)
                        : discovered?.ok
                          ? (discovered.models.length > 0
                            ? t("model.discoverOk", lang, { count: discovered.models.length, latency: discovered.latency_ms ?? 0 })
                            : t("model.discoverEmpty", lang))
                          : t("model.discoverFail", lang, { error: discovered?.error ?? "" })}
                    </div>
                  )}
                  {selectedDiscoveredModel && (selectedContext || selectedOutput) && (
                    <p className="text-[10.5px] text-ink3">
                      {selectedContext ? t("model.contextWindow", lang, { value: selectedContext }) : ""}
                      {selectedContext && selectedOutput ? " · " : ""}
                      {selectedOutput ? t("model.maxOutput", lang, { value: selectedOutput }) : ""}
                    </p>
                  )}
                  {discovered?.ok && discovered.models.length > 0 && (
                    <p className="text-[10.5px] leading-relaxed text-ink3">{t("model.discoverCaveat", lang)}</p>
                  )}
                </Field>
                <Field label={t("model.apiKey", lang)} hint={t("model.apiKeyHint", lang)}>
                  <TextInput
                    type="password"
                    autoComplete="off"
                    value={apiKeyInput}
                    onChange={(e) => {
                      lastDiscoveryRef.current = ""
                      setDiscovered(null)
                      setProbe(null)
                      setApiKeyInput(e.target.value)
                    }}
                    placeholder={cfg.provider.has_api_key ? t("model.apiKeyKeep", lang) : t("model.apiKeyPhNew", lang)}
                  />
                </Field>
                <div className="overflow-hidden rounded-xl border border-line bg-panel2/30">
                  <button
                    type="button"
                    data-testid="model-advanced-toggle"
                    aria-expanded={advancedOpen}
                    onClick={() => setAdvancedOpen((v) => !v)}
                    className="flex w-full items-center justify-between gap-2 px-3 py-2.5 text-left"
                  >
                    <span className="text-[12px] font-semibold text-ink">{t("model.advanced", lang)}</span>
                    <span className="flex items-center gap-1 text-[10.5px] text-ink3">
                      {t("model.advancedHint", lang)}
                      <IconChevronDown size={12} className={cls("transition-transform", advancedOpen && "rotate-180")} />
                    </span>
                  </button>
                  {advancedOpen && (
                    <div className="flex flex-col gap-2.5 border-t border-line px-3 pb-3 pt-3">
                      {cfg.provider.api_key_env !== undefined && (
                        <Field label={t("model.apiKeyEnv", lang)} hint={t("model.apiKeyEnvEditableHint", lang)}>
                          <TextInput
                            value={cfg.provider.api_key_env}
                            onChange={(e) => {
                              dirtyRef.current.cfg = true
                              setCfg((c) => (c ? { ...c, provider: { ...c.provider, api_key_env: e.target.value } } : c))
                            }}
                            placeholder={t("model.apiKeyEnvPh", lang)}
                            className="font-mono"
                          />
                        </Field>
                      )}
                      <Field label={t("model.fallbackModels", lang)} hint={t("model.fallbackHint", lang)}>
                        <TextInput
                          value={cfg.provider.fallback_models.join(", ")}
                          onChange={(e) => {
                            dirtyRef.current.cfg = true
                            const list = e.target.value.split(",").map((s) => s.trim()).filter(Boolean)
                            setCfg((c) => (c ? { ...c, provider: { ...c.provider, fallback_models: list } } : c))
                          }}
                          placeholder={t("model.fallbackPh", lang)}
                          className="font-mono"
                        />
                      </Field>
                      <Field label={t("model.smallModel", lang)} hint={t("model.smallHint", lang)}>
                        <TextInput
                          value={cfg.provider.small_model}
                          onChange={(e) => {
                            dirtyRef.current.cfg = true
                            setCfg((c) => (c ? { ...c, provider: { ...c.provider, small_model: e.target.value } } : c))
                          }}
                          placeholder={t("model.smallPh", lang)}
                          className="font-mono"
                        />
                      </Field>
                      <Field label={t("model.inlineModel", lang)} hint={t("model.inlineHint", lang)}>
                        <TextInput
                          value={cfg.provider.inline_model}
                          onChange={(e) => {
                            dirtyRef.current.cfg = true
                            setCfg((c) => (c ? { ...c, provider: { ...c.provider, inline_model: e.target.value } } : c))
                          }}
                          placeholder={t("model.inlinePh", lang)}
                          className="font-mono"
                        />
                      </Field>
                      <Field label={t("settings.effort", lang)} hint={t("settings.effortDesc", lang)}>
                        <Select value={cfg.agent.effort ?? "medium"} onChange={(e) => patchAgent({ effort: e.target.value as "low" | "medium" | "high" })}>
                          <option value="low">{t("settings.effortLow", lang)}</option>
                          <option value="medium">{t("settings.effortMedium", lang)}</option>
                          <option value="high">{t("settings.effortHigh", lang)}</option>
                        </Select>
                      </Field>
                    </div>
                  )}
                </div>
              </section>
              <ModelRuntimeCard lang={lang} />
              <ModelProfilesSection lang={lang} hasUnsavedChanges={dirtyRef.current.cfg} onActivated={handleProfileActivated} />

            </div>
          )}

          {tab === "agent" && (
            <div className="flex flex-col gap-4">
              <section className="flex flex-col gap-3 rounded-xl border border-line bg-panel p-4">
                <h3 className="text-sm font-semibold text-ink">{t("agent.approval", lang)}</h3>
                <label className="flex items-start justify-between gap-3 rounded-lg bg-panel2 px-3 py-2.5">
                  <span className="flex min-w-0 flex-col">
                    <span className="text-[13px] font-medium text-ink">{t("agent.globalAuto", lang)}</span>
                    <span className="text-[10.5px] leading-snug text-ink3">{t("agent.globalAutoHint", lang)}</span>
                  </span>
                  <Toggle
                    checked={cfg.agent.approval === "full-auto"}
                    onChange={(v) => patchAgent({ approval: v ? "full-auto" : "suggest" })}
                    label={t("agent.globalAuto", lang)}
                  />
                </label>
              </section>

              <section className="flex flex-col gap-3 rounded-xl border border-line bg-panel p-4">
                <h3 className="text-sm font-semibold text-ink">{t("agent.execParams", lang)}</h3>
                <Field label={t("agent.maxToolRounds", lang)}>
                  <TextInput type="number" value={cfg.agent.max_tool_rounds} onChange={(e) => patchAgent({ max_tool_rounds: Number(e.target.value) || 0 })} />
                </Field>
                <Field label={t("agent.toolPreset", lang)}>
                  <Select value={cfg.agent.tool_preset ?? "full"} onChange={(e) => patchAgent({ tool_preset: e.target.value as "full" | "coding" })}>
                    <option value="full">{t("agent.toolPresetFull", lang)}</option>
                    <option value="coding">{t("agent.toolPresetCoding", lang)}</option>
                  </Select>
                </Field>
                <Field label={t("agent.shellTimeout", lang)}>
                  <TextInput type="number" value={cfg.agent.shell_timeout_sec} onChange={(e) => patchAgent({ shell_timeout_sec: Number(e.target.value) || 0 })} />
                </Field>
                <Field label={t("agent.maxOutput", lang)}>
                  <TextInput type="number" value={cfg.agent.max_output_chars} onChange={(e) => patchAgent({ max_output_chars: Number(e.target.value) || 0 })} />
                </Field>
              </section>

              <section className="flex flex-col gap-3 rounded-xl border border-line bg-panel p-4">
                <h3 className="text-sm font-semibold text-ink">{t("agent.guardrails", lang)}</h3>
                <p className="text-xs leading-relaxed text-ink3">{t("agent.guardrailsHint", lang)}</p>
                <Field label={t("agent.repeatLimit", lang)}>
                  <TextInput type="number" value={cfg.agent.max_repeat_calls} onChange={(e) => patchAgent({ max_repeat_calls: Number(e.target.value) || 0 })} />
                </Field>
                <Field label={t("agent.tokenBudget", lang)}>
                  <TextInput type="number" value={cfg.agent.max_turn_tokens} onChange={(e) => patchAgent({ max_turn_tokens: Number(e.target.value) || 0 })} />
                </Field>
              </section>

              <section className="surface flex flex-col gap-3 p-4">
                <div>
                  <h3 className="text-[13px] font-semibold text-ink">{t("agent.safety", lang)}</h3>
                  <p className="mt-1 text-[11.5px] leading-relaxed text-ink3">{t("agent.safetyDesc", lang)}</p>
                </div>

                <label className="flex items-start justify-between gap-3">
                  <span className="flex min-w-0 flex-col">
                    <span className="text-[12.5px] text-ink">{t("agent.autoReview", lang)}</span>
                    <span className="text-[10.5px] leading-snug text-ink3">{t("agent.autoReviewHint", lang)}</span>
                  </span>
                  <Toggle checked={cfg.agent.auto_review ?? false} onChange={(v) => patchAgent({ auto_review: v })} label={t("agent.autoReview", lang)} />
                </label>

                <label className="flex items-start justify-between gap-3">
                  <span className="flex min-w-0 flex-col">
                    <span className="text-[12.5px] text-ink">{t("agent.networkAccess", lang)}</span>
                    <span className="text-[10.5px] leading-snug text-ink3">{t("agent.networkAccessHint", lang)}</span>
                  </span>
                  <Toggle checked={cfg.agent.network_access ?? true} onChange={(v) => patchAgent({ network_access: v })} label={t("agent.networkAccess", lang)} />
                </label>

                <label className="flex items-start justify-between gap-3">
                  <span className="flex min-w-0 flex-col">
                    <span className="text-[12.5px] text-ink">{t("agent.formatOnWrite", lang)}</span>
                    <span className="text-[10.5px] leading-snug text-ink3">{t("agent.formatOnWriteHint", lang)}</span>
                  </span>
                  <Toggle checked={cfg.agent.format_on_write ?? false} onChange={(v) => patchAgent({ format_on_write: v })} label={t("agent.formatOnWrite", lang)} />
                </label>
              </section>

              <section className="flex flex-col gap-2.5 rounded-xl border border-line bg-panel p-4">
                <h3 className="text-sm font-semibold text-ink">{t("agent.browserRules", lang)}</h3>
                <p className="text-xs leading-relaxed text-ink3">{t("agent.browserRulesHint", lang)}</p>
                <textarea
                  value={(cfg.agent.browser_site_rules ?? []).join("\n")}
                  onChange={(e) => patchAgent({ browser_site_rules: e.target.value.split("\n").map((v) => v.trim()).filter(Boolean) })}
                  placeholder={t("agent.browserRulesPh", lang)}
                  spellCheck={false}
                  rows={3}
                  className="w-full resize-y rounded-lg border border-line bg-panel2 px-3 py-2 font-mono text-[11.5px] text-ink outline-none placeholder:text-ink3 focus:border-accent"
                />
              </section>
            </div>
          )}

          {tab === "security" && (
            <div className="flex flex-col gap-4">
              <section className="flex flex-col gap-2.5 rounded-xl border border-line bg-panel p-4">
                <h3 className="text-sm font-semibold text-ink">{t("security.accessLevel", lang)}</h3>
                {([
                  ["sandbox-only", "security.sandboxOnly", "security.sandboxOnlyDesc"],
                  ["workspace", "security.workspace", "security.workspaceDesc"],
                  ["full-access", "security.fullAccess", "security.fullAccessDesc"],
                  ["unrestricted", "security.unrestrictedDanger", "security.unrestrictedDesc"],
                ] as const).map(([v, labelKey, descKey]) => (
                  <label key={v} className={cls("flex cursor-pointer items-start gap-2.5 rounded-lg border px-3 py-2.5 transition-colors", cfg.agent.sandbox_mode === v ? "border-accent/50 bg-accent-soft/40" : "border-line bg-panel2 hover:bg-hover")}>
                    <input type="radio" name="sandbox" className="mt-0.5 accent-accent" checked={cfg.agent.sandbox_mode === v} onChange={() => patchAgent({ sandbox_mode: v })} />
                    <span className="min-w-0">
                      <span className="block text-[13px] font-medium text-ink">{t(labelKey, lang)}</span>
                      <span className="block text-xs text-ink3">{t(descKey, lang)}</span>
                    </span>
                  </label>
                ))}
              </section>

              <section className="flex flex-col gap-2.5 rounded-xl border border-line bg-panel p-4">
                <h3 className="text-sm font-semibold text-ink">{t("security.protectedPaths", lang)}</h3>
                <p className="text-xs leading-relaxed text-ink3">{t("security.protectedPathsDesc", lang)}</p>
                <TextArea rows={4} value={protectedText} onChange={(e) => { dirtyRef.current.cfg = true; setProtectedText(e.target.value) }} placeholder={"/etc\n/root/.spark"} />
              </section>

              <section className="flex flex-col gap-2.5 rounded-xl border border-line bg-panel p-4">
                <h3 className="text-sm font-semibold text-ink">{t("security.hooks", lang)}</h3>
                <p className="text-xs leading-relaxed text-ink3">{t("security.hooksMoved", lang)}</p>
                <Button size="sm" variant="soft" onClick={() => setTab("hooks")} className="w-fit">
                  <IconWrench size={12} /> {t("security.openHooks", lang)}
                </Button>
              </section>

              <section className="flex flex-col gap-2.5 rounded-xl border border-line bg-panel p-4">
                <h3 className="text-sm font-semibold text-ink">{t("security.envProbe", lang)}</h3>
                <p className="text-xs leading-relaxed text-ink3">{t("security.envProbeDesc", lang)}</p>
                {!cfg.env_probe || cfg.env_probe.length === 0 ? (
                  <p className="text-xs text-ink3">{t("security.noProbeData", lang)}</p>
                ) : (
                  <div className="flex flex-col divide-y divide-line rounded-lg border border-line">
                    {cfg.env_probe.map((row) => (
                      <div key={row.name} className="flex items-center gap-3 px-3 py-2">
                        <span className="w-20 shrink-0 font-mono text-[12px] font-medium text-ink">{row.name}</span>
                        <span className="min-w-0 flex-1 truncate font-mono text-[11.5px] text-ink3" title={row.path}>{row.path || t("common.notFound", lang)}</span>
                        <span className={cls("shrink-0 rounded-md px-2 py-0.5 text-[11px] font-medium", row.version === "unavailable" ? "bg-err/10 text-err" : "bg-ok/10 text-ok")}>{row.version}</span>
                      </div>
                    ))}
                  </div>
                )}
              </section>
            </div>
          )}

          {tab === "display" && (
            <div className="flex flex-col gap-4">
              <section className="flex flex-col gap-2.5 rounded-xl border border-line bg-panel p-4">
                <h3 className="text-sm font-semibold text-ink">{t("display.theme", lang)}</h3>
                <div className="grid grid-cols-3 gap-2">
                  {(["light", "dark", "system"] as Theme[]).map((th) => (
                    <button
                      key={th}
                      type="button"
                      onClick={() => setTheme(th)}
                      className={cls("flex flex-col items-center gap-1.5 rounded-lg border px-2 py-3 transition-colors", theme === th ? "border-accent bg-accent-soft/40" : "border-line bg-panel2 hover:bg-hover")}
                    >
                      {th === "light" ? <IconSun size={16} /> : th === "dark" ? <IconMoon size={16} /> : <IconLayers size={16} />}
                      <span className="text-xs font-medium text-ink">{th === "light" ? t("display.light", lang) : th === "dark" ? t("display.dark", lang) : t("display.system", lang)}</span>
                      {theme === th && <IconCheck size={12} className="text-accent" />}
                    </button>
                  ))}
                </div>
              </section>

              <section className="surface flex flex-col gap-3 p-4">
                <div>
                  <h3 className="text-[13px] font-semibold text-ink">{t("display.palette", lang)}</h3>
                  <p className="mt-1 text-[11.5px] leading-relaxed text-ink3">{t("display.paletteDesc", lang)}</p>
                </div>
                <div className="grid grid-cols-5 gap-2">
                  {PALETTES.map((p) => (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() => setPalette(p.id)}
                      title={p.label}
                      className={cls(
                        "flex flex-col items-center gap-1.5 rounded-[10px] border px-1 py-2.5 transition-[border-color,background-color] duration-150",
                        palette === p.id ? "border-accent bg-accent-soft/40" : "border-line bg-panel2 hover:bg-hover",
                      )}
                    >
                      <span
                        className="h-4 w-4 rounded-full ring-1 ring-line"
                        style={{ background: PALETTE_SWATCH[p.id] }}
                      />
                      <span className="text-[10px] font-medium text-ink2">{p.label}</span>
                    </button>
                  ))}
                </div>
              </section>

              <section className="flex flex-col gap-3 rounded-xl border border-line bg-panel p-4">
                <h3 className="text-sm font-semibold text-ink">{t("display.language", lang)}</h3>
                <div className="flex gap-2">
                  {(["zh", "en"] as const).map((l) => (
                    <Button key={l} variant={lang === l ? "primary" : "outline"} size="sm" onClick={() => setLang(l)}>
                      {l === "zh" ? t("settings.langZh", lang) : t("settings.langEn", lang)}
                    </Button>
                  ))}
                </div>
              </section>

              <section className="flex flex-col gap-2 rounded-xl border border-line bg-panel p-4">
                <h3 className="text-sm font-semibold text-ink">{t("display.toggles", lang)}</h3>
                {displayKeys.map(({ key, label }) => (
                  <label key={key} className="flex items-center justify-between rounded-lg px-2 py-2">
                    <span className="text-[13px] text-ink2">{label}</span>
                    <Toggle checked={Boolean(cfg.agent[key])} onChange={(v) => patchAgent({ [key]: v })} label={label} />
                  </label>
                ))}
              </section>

              <section className="flex flex-col gap-2 rounded-xl border border-line bg-panel p-4">
                <div className="flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <h3 className="text-sm font-semibold text-ink">{t("display.notifications", lang)}</h3>
                    <p className="mt-0.5 text-[11.5px] leading-relaxed text-ink3">{t("display.notificationsHint", lang)}</p>
                  </div>
                  <Toggle
                    checked={notifyOn}
                    label={t("display.notifications", lang)}
                    onChange={async (v) => {
                      if (v && notificationPermission() === "default") {
                        const perm = await requestNotificationPermission()
                        setNotifyPerm(perm)
                        if (perm !== "granted") {
                          pushToast("toast.notifyBlocked", "error")
                          return
                        }
                      }
                      if (v && notificationPermission() === "denied") {
                        pushToast("toast.notifyBlocked", "error")
                        return
                      }
                      setNotifyOn(v)
                      setNotificationsEnabled(v)
                    }}
                  />
                </div>
                {notifyPerm === "denied" && (
                  <p className="text-[11px] text-warn">{t("display.notifyDenied", lang)}</p>
                )}
              </section>

              <section className="flex flex-col gap-2 rounded-xl border border-line bg-panel p-4">
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-semibold text-ink">{t("settings.systemPrompt", lang)}</h3>
                  <Button
                    size="sm"
                    variant="soft"
                    onClick={() => {
                      patchAgent({ system_prompt: "" })
                      setNotice(t("settings.systemPromptReset", lang))
                    }}
                  >
                    {t("settings.restoreDefault", lang)}
                  </Button>
                </div>
                <p className="text-xs leading-relaxed text-ink3">{t("settings.systemPromptDesc", lang)}</p>
                <TextArea
                  value={cfg.agent.system_prompt ?? ""}
                  onChange={(e) => patchAgent({ system_prompt: e.target.value })}
                  placeholder={t("settings.systemPromptPh", lang)}
                  rows={8}
                  className="font-mono text-xs"
                />
              </section>
            </div>
          )}

          {tab === "shortcuts" && <ShortcutsSection />}

          {tab === "mcp" && (
            <fieldset disabled={busy === "save"} className="flex flex-col gap-4">
              <section className="flex flex-col gap-3 rounded-xl border border-line bg-panel p-4">
                <div className="flex flex-wrap items-center gap-2">
                  <h3 className="text-sm font-semibold text-ink">{t("mcp.title", lang)}</h3>
                  {mcpErrors.length > 0 ? (
                    <Badge tone="err">{t("mcp.healthError", lang, { n: mcpErrors.length })}</Badge>
                  ) : mcpRows.length > 0 ? (
                    <Badge tone="ok">{t("mcp.healthOkShort", lang, { n: mcpRows.length })}</Badge>
                  ) : null}
                  <Button size="sm" variant="soft" className="ml-auto" onClick={() => void refreshMcpStatus()} disabled={mcpBusy}>
                    {mcpBusy ? <Spinner size={11} /> : <IconRefresh size={11} />} {t("mcp.refresh", lang)}
                  </Button>
                </div>
                <p className="text-xs leading-relaxed text-ink3">{t("mcp.desc", lang)}</p>
                {mcpBoot && mcpBoot.samples > 0 && (
                  <p className="text-[11px] leading-relaxed text-ink3">
                    {t("mcp.bootStats", lang, {
                      last: mcpBoot.last_ms ?? "-",
                      p50: mcpBoot.p50_ms ?? "-",
                      p95: mcpBoot.p95_ms ?? "-",
                      n: mcpBoot.samples,
                    })}
                  </p>
                )}
                {mcpErrors.length > 0 && (
                  <div className="flex flex-col gap-1 rounded-lg border border-err/30 bg-err/5 p-2.5 text-[11.5px] leading-relaxed text-err">
                    <span className="font-medium">{t("mcp.errorTitle", lang)}</span>
                    {mcpErrors.map((err, i) => <span key={i} className="break-all">{err}</span>)}
                  </div>
                )}
                <div className="flex flex-col gap-2">
                  {mcpRows.length === 0 && (
                    <p className="rounded-lg border border-dashed border-line bg-panel2/40 px-3 py-4 text-center text-[11.5px] text-ink3">{t("mcp.empty", lang)}</p>
                  )}
                  {mcpRows.map((s, i) => (
                    <div key={i} className="flex flex-col gap-2 rounded-lg border border-line bg-panel2 p-3">
                      <div className="flex items-center gap-2">
                        <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-hover text-ink2">
                          <IconGlobe size={13} />
                        </span>
                        <TextInput
                          value={s.name}
                          onChange={(e) => patchMcp(i, { name: e.target.value })}
                          placeholder={t("mcp.namePh", lang)}
                          className="h-7 min-w-0 flex-1 text-[12.5px] font-medium"
                          aria-label={t("mcp.name", lang)}
                        />
                        <Badge tone={(s.transport ?? "stdio") === "stdio" ? "neutral" : "accent"}>
                          {s.transport ?? "stdio"}
                        </Badge>
                        {(() => {
                          const st = mcpStatus.find((item) => item.name === s.name)
                          if (!st) return null
                          const rt = st.runtime
                          return (
                            <>
                              {st.connected ? (
                                <Badge tone="ok">{t("mcp.connected", lang, { n: st.tools })}</Badge>
                              ) : (
                                <Badge tone="warn">{t("mcp.disconnected", lang)}</Badge>
                              )}
                              {rt?.circuit_open ? (
                                <Badge tone="err">{t("mcp.circuitOpen", lang, { n: Math.ceil(rt.retry_after_sec ?? 0) })}</Badge>
                              ) : rt?.calls ? (
                                <span className="text-[10px] text-ink3">
                                  {t("mcp.runtimeCalls", lang, {
                                    calls: rt.calls ?? 0,
                                    denied: rt.denied ?? 0,
                                  })}
                                </span>
                              ) : null}
                            </>
                          )
                        })()}
                        <IconButton type="button" title={t("common.delete", lang)} onClick={() => { dirtyRef.current.mcp = true; setMcpRows((rows) => rows.filter((_, idx) => idx !== i)) }} className="h-7 w-7 text-ink3 hover:text-err">
                          <IconTrash size={12} />
                        </IconButton>
                      </div>
                      <Field label={t("mcp.transport", lang)}>
                        <Select
                          value={s.transport ?? "stdio"}
                          onChange={(e) => {
                            const transport = e.target.value as McpServer["transport"]
                            patchMcp(i, {
                              transport,
                              http: transport === "stdio" ? null : s.http ?? { url: "", headers: {}, timeout_sec: 30 },
                            })
                          }}
                        >
                          <option value="stdio">stdio</option>
                          <option value="sse">sse</option>
                          <option value="streamable_http">streamable_http</option>
                        </Select>
                      </Field>
                      {(s.transport ?? "stdio") === "stdio" ? (
                        <div className="grid grid-cols-1 gap-2">
                          <Field label={t("common.command", lang)}>
                            <TextInput value={s.command} onChange={(e) => patchMcp(i, { command: e.target.value })} placeholder={t("mcp.commandPh", lang)} />
                          </Field>
                          <Field label={t("common.args", lang)}>
                            <TextInput value={s.args.join(" ")} onChange={(e) => patchMcp(i, { args: e.target.value.split(/\s+/).filter(Boolean) })} placeholder={t("mcp.argsPh", lang)} />
                          </Field>
                        </div>
                      ) : (
                        <Field label={t("mcp.url", lang)}>
                          <TextInput
                            value={s.http?.url ?? ""}
                            onChange={(e) => patchMcp(i, {
                              http: { url: e.target.value, headers: s.http?.headers ?? {}, timeout_sec: s.http?.timeout_sec ?? 30 },
                            })}
                            placeholder="https://example.com/mcp"
                          />
                        </Field>
                      )}
                      <Field label={t("mcp.allowedTools", lang)} hint={t("mcp.allowedToolsHint", lang)}>
                        <TextInput
                          value={(s.allowed_tools ?? []).join(" ")}
                          onChange={(e) => patchMcp(i, { allowed_tools: e.target.value.split(/\s+/).filter(Boolean) })}
                          placeholder="read_* write_file"
                          className="font-mono"
                        />
                      </Field>
                      <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                        <Field label={t("mcp.quota", lang)} hint={t("mcp.quotaHint", lang)}>
                          <TextInput
                            type="number"
                            min={0}
                            value={s.max_calls_per_minute ?? 120}
                            onChange={(e) => patchMcp(i, { max_calls_per_minute: Math.max(0, Number(e.target.value) || 0) })}
                          />
                        </Field>
                        <Field label={t("mcp.failureThreshold", lang)} hint={t("mcp.failureThresholdHint", lang)}>
                          <TextInput
                            type="number"
                            min={1}
                            value={s.failure_threshold ?? 5}
                            onChange={(e) => patchMcp(i, { failure_threshold: Math.max(1, Number(e.target.value) || 1) })}
                          />
                        </Field>
                        <Field label={t("mcp.cooldown", lang)} hint={t("mcp.cooldownHint", lang)}>
                          <TextInput
                            type="number"
                            min={1}
                            value={s.cooldown_sec ?? 30}
                            onChange={(e) => patchMcp(i, { cooldown_sec: Math.max(1, Number(e.target.value) || 1) })}
                          />
                        </Field>
                      </div>
                      <Field label={t("mcp.readonly", lang)} hint={t("mcp.readonlyHint", lang)}>
                        <TextInput value={s.readonly_tools.join(" ")} onChange={(e) => patchMcp(i, { readonly_tools: e.target.value.split(/\s+/).filter(Boolean) })} placeholder={t("mcp.readonlyPh", lang)} />
                      </Field>
                      {(s.transport ?? "stdio") !== "stdio" && (
                        <div className="grid grid-cols-1 gap-2 sm:grid-cols-[1fr_110px]">
                          <Field label={t("mcp.headers", lang)} hint={t("mcp.headersHint", lang)}>
                            <TextArea
                              rows={2}
                              value={headerText[s.name] ?? headersToText(s.http?.headers)}
                              onChange={(e) => {
                                const raw = e.target.value
                                setHeaderText((m) => ({ ...m, [s.name]: raw }))
                                patchMcp(i, {
                                  http: {
                                    url: s.http?.url ?? "",
                                    headers: textToHeaders(raw),
                                    timeout_sec: s.http?.timeout_sec ?? 30,
                                  },
                                })
                              }}
                              placeholder={t("mcp.headersPh", lang)}
                              className="font-mono text-xs"
                            />
                          </Field>
                          <Field label={t("mcp.timeout", lang)}>
                            <TextInput
                              type="number"
                              min={1}
                              max={600}
                              value={s.http?.timeout_sec ?? 30}
                              onChange={(e) => {
                                const raw = e.target.value
                                if (raw === "") return
                                patchMcp(i, {
                                  http: {
                                    url: s.http?.url ?? "",
                                    headers: s.http?.headers ?? {},
                                    timeout_sec: Math.min(600, Math.max(1, Number(raw))),
                                  },
                                })
                              }}
                            />
                          </Field>
                        </div>
                      )}
                      {s.env && Object.keys(s.env).length > 0 && (
                        <div className="flex flex-col gap-2 rounded-lg border border-warn/30 bg-warn/5 p-2.5">
                          <p className="text-[11px] text-warn">{t("mcp.envHint", lang)}</p>
                          {Object.keys(s.env).map((key) => (
                            <Field key={key} label={key}>
                              <TextInput
                                type="password"
                                autoComplete="off"
                                value={s.env?.[key] ?? ""}
                                onChange={(e) => patchMcp(i, { env: { ...(s.env ?? {}), [key]: e.target.value } })}
                                placeholder={t("mcp.envPh", lang)}
                              />
                            </Field>
                          ))}
                        </div>
                      )}
                    </div>
                  ))}
                  <div className="mt-1 flex flex-wrap items-center gap-2">
                    <Button type="button" size="sm" variant="soft" onClick={() => {
                      dirtyRef.current.mcp = true
                      setMcpRows((rows) => [...rows, { name: `mcp-${rows.length + 1}`, command: "", args: [], env: {}, readonly_tools: [], allowed_tools: [], transport: "stdio", http: null }])
                    }}>
                      <IconPlus size={12} /> {t("mcp.add", lang)}
                    </Button>
                    <Button type="button" size="sm" variant="soft" onClick={() => setShowRegistry(true)}>
                      <IconGlobe size={12} /> {t("mcp.browseRegistry", lang)}
                    </Button>
                  </div>
                </div>
                <p className="text-[11px] leading-relaxed text-ink3">{t("mcp.saveHint", lang)}</p>
              </section>
            </fieldset>
          )}

          {tab === "memory" && (
            <MemorySettings
              memory={cfg.memory ?? DEFAULT_MEMORY}
              lang={lang}
              apiKey={memoryApiKey}
              onApiKeyChange={setMemoryApiKey}
              onChange={patchMemory}
            />
          )}

          {tab === "knowledge" && <KnowledgeSettings lang={lang} />}

          {tab === "hooks" && <HooksSettings lang={lang} />}

          {tab === "advanced" && (
            <div className="flex flex-col gap-4">
              <section className="flex flex-col gap-3 rounded-xl border border-line bg-panel p-4">
                <h3 className="text-sm font-semibold text-ink">{t("advanced.title", lang)}</h3>
                <p className="text-xs leading-relaxed text-ink3">{t("advanced.desc", lang)}</p>
              </section>

              <section className="flex flex-col gap-3 rounded-xl border border-line bg-panel p-4">
                <div>
                  <h3 className="text-sm font-semibold text-ink">{t("project.contextMgmt", lang)}</h3>
                  <p className="mt-1 text-[11.5px] leading-relaxed text-ink3">{t("project.contextDesc", lang)}</p>
                </div>
                <Field label={t("project.compactThreshold", lang)}>
                  <div className="flex items-center gap-2">
                    <TextInput
                      type="number"
                      min={10}
                      max={100}
                      value={Math.round((cfg.context.compact_threshold ?? 0.85) * 100)}
                      onChange={(e) => patchContext({ compact_threshold: Math.min(1, Math.max(0.1, (Number(e.target.value) || 85) / 100)) })}
                    />
                    <span className="text-xs text-ink3">%</span>
                  </div>
                </Field>
                <Field label={t("project.contextBudget", lang)}>
                  <TextInput
                    type="number"
                    min={1024}
                    value={cfg.context.max_context_tokens ?? 32768}
                    onChange={(e) => patchContext({ max_context_tokens: Math.max(1024, Number(e.target.value) || 32768) })}
                  />
                </Field>
                <Field label={t("project.keepRecent", lang)}>
                  <TextInput
                    type="number"
                    min={1}
                    max={64}
                    value={cfg.context.keep_recent_messages ?? 8}
                    onChange={(e) => patchContext({ keep_recent_messages: Math.max(1, Math.min(64, Number(e.target.value) || 8)) })}
                  />
                </Field>
                <Field label={t("project.historyBudget", lang)}>
                  <TextInput
                    type="number"
                    min={1000}
                    value={cfg.context.history_budget_chars}
                    onChange={(e) => patchContext({ history_budget_chars: Math.max(1000, Number(e.target.value) || 1000) })}
                  />
                </Field>
                <Field label={t("project.fragmentLimit", lang)}>
                  <TextInput
                    type="number"
                    min={500}
                    max={60000}
                    value={cfg.context.max_fragment_chars ?? 8000}
                    onChange={(e) => patchContext({ max_fragment_chars: Math.min(60000, Math.max(500, Number(e.target.value) || 8000)) })}
                  />
                </Field>
              </section>

              {cfg.permission_rules !== undefined && (
                <section className="flex flex-col gap-2.5 rounded-xl border border-line bg-panel p-4">
                  <h3 className="text-sm font-semibold text-ink">{t("advanced.permissionRules", lang)}</h3>
                  <p className="text-xs leading-relaxed text-ink3">{t("advanced.permissionRulesDesc", lang)}</p>
                  {cfg.permission_rules.length === 0 ? (
                    <p className="text-xs text-ink3">{t("advanced.permissionEmpty", lang)}</p>
                  ) : (
                    <div className="flex flex-col divide-y divide-line rounded-lg border border-line">
                      <div className="grid grid-cols-[80px_1fr_120px_28px] gap-2 bg-panel2 px-3 py-1.5 text-[10.5px] font-medium text-ink3">
                        <span>{t("advanced.ruleAction", lang)}</span>
                        <span>{t("advanced.ruleResource", lang)}</span>
                        <span>{t("advanced.ruleTool", lang)}</span>
                        <span />
                      </div>
                      {cfg.permission_rules.map((r, i) => (
                        <div key={`${r.resource}-${i}`} className="grid grid-cols-[80px_1fr_120px_28px] items-center gap-2 px-3 py-1.5">
                          <Badge tone={r.action === "allow" ? "ok" : r.action === "deny" ? "err" : "warn"}>{r.action}</Badge>
                          <span className="truncate font-mono text-[11.5px] text-ink2" title={r.resource}>{r.resource}</span>
                          <span className="truncate font-mono text-[11.5px] text-ink3" title={r.tool ?? ""}>{r.tool || "*"}</span>
                          <button
                            type="button"
                            title={t("common.remove", lang)}
                            className="text-ink3 transition-colors hover:text-err disabled:opacity-40"
                            disabled={ruleBusy}
                            onClick={() => void removeRule(i)}
                          >
                            <IconX size={12} />
                          </button>
                        </div>
                      ))}
                    </div>
                  )}
                  <div className="flex flex-col gap-2 rounded-lg border border-line bg-panel2 p-2.5">
                    <div className="grid grid-cols-[92px_1fr] gap-2">
                      <Select value={ruleDraft.action} onChange={(e) => setRuleDraft((d) => ({ ...d, action: e.target.value as "allow" | "prompt" | "deny" }))}>
                        <option value="deny">deny</option>
                        <option value="prompt">prompt</option>
                        <option value="allow">allow</option>
                      </Select>
                      <TextInput value={ruleDraft.resource} onChange={(e) => setRuleDraft((d) => ({ ...d, resource: e.target.value }))} placeholder={t("advanced.ruleResourcePh", lang)} className="font-mono" />
                    </div>
                    <div className="flex gap-2">
                      <TextInput value={ruleDraft.tool} onChange={(e) => setRuleDraft((d) => ({ ...d, tool: e.target.value }))} placeholder={t("advanced.ruleToolPh", lang)} className="font-mono" />
                      <Button size="sm" variant="soft" disabled={ruleBusy || !ruleDraft.resource.trim()} onClick={() => void addRule()}>
                        <IconPlus size={12} /> {t("advanced.ruleAdd", lang)}
                      </Button>
                    </div>
                  </div>
                </section>
              )}

              <CapabilitiesSection lang={lang} />

              <HealthSection lang={lang} />

              <AuditSection lang={lang} />
            </div>
          )}
        </div>

        {/* 快捷键页是即时生效，不需要统一的“保存设置”按钮。 */}
        {tab !== "shortcuts" && (
          <div className="flex items-center gap-2 border-t border-line bg-panel2 px-4 py-3">
            <Button
              variant="ghost"
              className="whitespace-nowrap"
              onClick={() =>
                requestConfirm({
                  title: t("settings.resetUiTitle", lang),
                  message: t("settings.resetUiHint", lang),
                  confirmLabel: t("settings.resetUi", lang),
                  danger: true,
                  onConfirm: () => {
                    setTheme("light")
                    setPalette("ember")
                    setLang("zh")
                    setNotificationsEnabled(false)
                    setNotifyOn(false)
                    setSidebarOpen(window.innerWidth >= 1024)
                    setRightPanelOpen(false)
                    setWorkbenchTab("files")
                    setTab("display")
                    pushToast("toast.uiResetDone", "success")
                  },
                })
              }
            >
              {t("settings.resetUi", lang)}
            </Button>
            <Button variant="primary" full onClick={handleSave} disabled={busy === "save"}>
              {busy === "save" ? (
                <span className="flex items-center gap-1.5"><Spinner size={12} /> {t("settings.saving", lang)}</span>
              ) : (
                t("settings.saveAll", lang)
              )}
            </Button>
          </div>
          )}
          </div>
        </div>
      </aside>
      {showRegistry && <McpRegistryModal onClose={() => setShowRegistry(false)} onPick={handleRegistryPick} />}
    </Modal>
  )
}
