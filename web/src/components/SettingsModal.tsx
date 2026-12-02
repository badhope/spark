import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import type { CostReport, FullConfig, HookEntry, ModelProfile, ProbeResult, ProviderPreset, SettingsPayload, Status } from "../types"
import { fetchConfig, fetchCostReport, fetchProviderPresets, saveSettings, testConnection, listModelProfiles, saveModelProfile, deleteModelProfile, activateModelProfile, fetchDiagnostics, runSelfHeal, savePermissionRules, deletePermissionRule, saveApprovalProfile, deleteApprovalProfile, activateApprovalProfile, setDemoMode, type HealthRow } from "../api"
import ShortcutsSection from "./ShortcutsSection"
import LocalModelsSection from "./LocalModelsSection"
import { PALETTES, type Palette, type Theme } from "../theme"
import { Badge, Button, Field, IconButton, Select, Spinner, TextArea, TextInput, Toggle, cls } from "./ui"
import { BrandMark } from "./BrandMark"
import { RingGauge, StatCard } from "./Visuals"
import { IconCheck, IconCommand, IconKey, IconLayers, IconMoon, IconPlus, IconRefresh, IconSearch, IconSettings, IconStethoscope, IconSun, IconTerminal, IconTrash, IconWrench, IconX } from "./icons"
import { MVP_SETTINGS_TABS } from "../mvp"
import { useSessionStore } from "../store/sessionStore"
import { useUiStore } from "../store/uiStore"
import { t, type TranslationKey } from "../i18n"
import { notificationsEnabled, notificationPermission, requestNotificationPermission, setNotificationsEnabled } from "../notify"

// Mirrors spark.hooks.HookRegistry.EVENTS (backend validates against it).
/** Split a hook argument line, honouring "double" and 'single' quotes. */
function splitArgs(raw: string): string[] {
  const out: string[] = []
  const re = /"([^"]*)"|'([^']*)'|(\S+)/g
  let m: RegExpExecArray | null
  while ((m = re.exec(raw)) !== null) out.push(m[1] ?? m[2] ?? m[3])
  return out
}

/** 色块取样用静态色：CSS 变量要到 applyPalette 之后才变，静态表更直观 */
const PALETTE_SWATCH: Record<Palette, string> = {
  ember: "#ff7a2f",
  ocean: "#2f9dff",
  forest: "#35c98a",
  violet: "#a07dff",
  mono: "#b9b9c4",
}

const HOOK_EVENTS = [
  "turn_start", "pre_tool", "post_tool", "turn_end",
  "app_start", "app_stop", "session_create", "session_load", "session_switch",
  "compaction", "memory_extract", "context_threshold",
  "approval_needed", "tool_error", "plan_update",
  "turn_error", "provider_error",
]

type Tab =
  | "model"
  | "agent"
  | "security"
  | "display"
  | "shortcuts"
  | "advanced"

// Server presets are authoritative; this fallback only keeps the select usable
// if /api/provider-presets is unreachable during startup.
const DEFAULT_PRESETS: ProviderPreset[] = [
  { id: "deepseek", label: "DeepSeek", provider: "openai_compat", base_url: "https://api.deepseek.com/v1", model: "deepseek-chat", api_key_env: "DEEPSEEK_API_KEY", native: false, prompt_cache: false, tier: "cost", note: "" },
  { id: "qwen", label: "Qwen / 百炼", label_en: "Qwen / Bailian", provider: "openai_compat", base_url: "https://dashscope.aliyuncs.com/compatible-mode/v1", model: "qwen3-coder-plus", api_key_env: "DASHSCOPE_API_KEY", native: false, prompt_cache: false, tier: "capability", note: "" },
  { id: "kimi", label: "Kimi / Moonshot", provider: "openai_compat", base_url: "https://api.moonshot.cn/v1", model: "kimi-k2-0905-preview", api_key_env: "MOONSHOT_API_KEY", native: false, prompt_cache: false, tier: "capability", note: "" },
  { id: "glm", label: "GLM / 智谱", label_en: "GLM / Zhipu", provider: "openai_compat", base_url: "https://open.bigmodel.cn/api/paas/v4", model: "glm-4.5", api_key_env: "ZHIPUAI_API_KEY", native: false, prompt_cache: false, tier: "capability", note: "" },
  { id: "doubao", label: "豆包 / 方舟", label_en: "Doubao / Ark", provider: "openai_compat", base_url: "https://ark.cn-beijing.volces.com/api/v3", model: "doubao-seed-code-preview", api_key_env: "ARK_API_KEY", native: false, prompt_cache: false, tier: "cost", note: "" },
  { id: "anthropic", label: "Anthropic Claude", provider: "anthropic", base_url: "", model: "claude-sonnet-4-5", api_key_env: "ANTHROPIC_API_KEY", native: true, prompt_cache: true, tier: "capability", note: "" },
  { id: "openai", label: "OpenAI", provider: "openai", base_url: "", model: "gpt-5", api_key_env: "OPENAI_API_KEY", native: true, prompt_cache: false, tier: "capability", note: "" },
  { id: "gemini", label: "Google Gemini", provider: "gemini", base_url: "", model: "gemini-2.5-pro", api_key_env: "GEMINI_API_KEY", native: true, prompt_cache: false, tier: "capability", note: "" },
  { id: "azure", label: "Azure OpenAI", provider: "azure", base_url: "https://YOUR-RESOURCE.openai.azure.com", model: "gpt-4.1", api_key_env: "AZURE_OPENAI_API_KEY", native: true, prompt_cache: false, tier: "capability", note: "" },
  { id: "bedrock", label: "AWS Bedrock", provider: "bedrock", base_url: "", model: "anthropic.claude-3-5-sonnet-20240620-v1:0", api_key_env: "AWS_ACCESS_KEY_ID", native: true, prompt_cache: false, tier: "capability", note: "" },
  { id: "ollama", label: "Ollama 本地", label_en: "Ollama (local)", provider: "ollama", base_url: "http://127.0.0.1:11434/v1", model: "qwen3-coder:latest", api_key_env: "", native: false, prompt_cache: false, tier: "offline", note: "" },
  { id: "mock", label: "Mock 演示", label_en: "Mock demo", provider: "mock", base_url: "http://localhost", model: "mock-model", api_key_env: "", native: false, prompt_cache: false, tier: "offline", note: "" },
]

function presetLabel(preset: ProviderPreset, lang: "zh" | "en"): string {
  return lang === "zh" ? preset.label : (preset.label_en || preset.label)
}

const PROVIDER_OPTIONS: [string, TranslationKey][] = [
  ["openai_compat", "provider.openaiCompat"],
  ["anthropic", "provider.anthropic"],
  ["openai", "provider.openai"],
  ["gemini", "provider.gemini"],
  ["azure", "provider.azure"],
  ["bedrock", "provider.bedrock"],
  ["ollama", "provider.ollama"],
  ["llama_cpp", "provider.llamaCpp"],
  ["mock", "provider.mock"],
]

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
      { key: "advanced", labelKey: "tab.advanced", icon: <IconStethoscope size={14} /> },
    ],
  },
]

interface Props {
  onClose: () => void
  onSaved: (s: Status) => void
}

/**
 * 环境体检 + 一键修复（Project 页底部）。
 *
 * 和 CLI 的 `spark doctor` 共用同一份后端报告（/api/diagnostics），
 * 所以界面不会再出现「CLI 说有问题、界面说一切正常」的分裂。
 */
function HealthSection({ lang }: { lang: "zh" | "en" }) {
  const [rows, setRows] = useState<HealthRow[] | null>(null)
  const [busy, setBusy] = useState(false)
  const [expanded, setExpanded] = useState(false)
  const pushToast = useUiStore((s) => s.pushToast)

  const load = useCallback(async () => {
    try {
      const data = await fetchDiagnostics()
      setRows(data.rows)
    } catch {
      setRows([])
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  const blockers = rows?.filter((r) => r.level === "bad") ?? []
  const warnings = rows?.filter((r) => r.level === "warn") ?? []
  const autoFixable = [...blockers, ...warnings].filter((r) => r.auto_fixable)
  const visible = expanded ? (rows ?? []) : [...blockers, ...warnings].slice(0, 4)

  async function repair() {
    setBusy(true)
    try {
      const report = await runSelfHeal()
      setRows(report.rows)
      pushToast("toast.selfhealDone", "success")
      if (report.remaining.length > 0) setExpanded(true)
    } catch {
      pushToast("toast.selfhealFailed", "error")
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="flex flex-col gap-2.5 rounded-xl border border-line bg-panel p-4">
      <div className="flex items-center justify-between gap-2">
        <h3 className="flex items-center gap-1.5 text-sm font-semibold text-ink">
          <IconStethoscope size={14} className="text-accent" />
          {t("health.title", lang)}
        </h3>
        <div className="flex items-center gap-1.5">
          <Button size="sm" variant="ghost" onClick={() => void load()} disabled={busy}>
            <IconRefresh size={12} /> {t("health.refresh", lang)}
          </Button>
          {autoFixable.length > 0 && (
            <Button size="sm" variant="primary" onClick={() => void repair()} disabled={busy}>
              {busy ? <Spinner size={11} /> : <IconWrench size={12} />} {t("health.fix", lang, { n: autoFixable.length })}
            </Button>
          )}
        </div>
      </div>
      <p className="text-xs leading-relaxed text-ink3">{t("health.desc", lang)}</p>
      {rows === null && <p className="py-2 text-xs text-ink3">{t("common.loading", lang)}</p>}
      {rows !== null && blockers.length === 0 && warnings.length === 0 && (
        <p className="flex items-center gap-1.5 py-1 text-xs text-ok">
          <IconCheck size={12} /> {t("health.allGood", lang)}
        </p>
      )}
      <ul className="flex flex-col gap-1">
        {visible.map((row, i) => (
          <li
            key={`${row.kind}-${i}`}
            className={cls(
              "rounded-lg border px-2.5 py-1.5 text-[11.5px]",
              row.level === "bad"
                ? "border-err/30 bg-err/5 text-err"
                : row.level === "warn"
                  ? "border-warn/30 bg-warn/5 text-warn"
                  : "border-line bg-panel2 text-ink2",
            )}
          >
            <div className="flex items-start gap-1.5">
              <span className="mt-0.5 shrink-0">{row.level === "bad" ? "!" : row.level === "warn" ? "?" : "✓"}</span>
              <div className="min-w-0">
                <p className="break-words">{row.message}</p>
                {row.fix && <p className="mt-0.5 break-words text-ink3">{row.fix}</p>}
              </div>
            </div>
          </li>
        ))}
      </ul>
      {(rows?.length ?? 0) > visible.length && (
        <button
          type="button"
          onClick={() => setExpanded(true)}
          className="self-start text-[11px] text-accent hover:underline"
        >
          {t("health.showAll", lang)}
        </button>
      )}
    </section>
  )
}
export default function SettingsDrawer({ onClose, onSaved }: Props) {
  const lang = useUiStore((s) => s.lang)
  const setLang = useUiStore((s) => s.setLang)
  const requestedTab = useUiStore((s) => s.settingsTab)
  const [tab, setTab] = useState<Tab>((requestedTab as Tab) || "model")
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
  const [cfg, setCfg] = useState<FullConfig | null>(null)
  const [probe, setProbe] = useState<ProbeResult | null>(null)
  const [apiKeyInput, setApiKeyInput] = useState("")
  const [notice, setNotice] = useState("")
  const [busy, setBusy] = useState<"save" | "test" | "profile" | null>(null)
  const [profiles, setProfiles] = useState<ModelProfile[]>([])
  const [presets, setPresets] = useState<ProviderPreset[]>(DEFAULT_PRESETS)
  const [costReport, setCostReport] = useState<CostReport | null>(null)
  const [showProfileForm, setShowProfileForm] = useState(false)
  const [demoBusy, setDemoBusy] = useState(false)
  const [profileForm, setProfileForm] = useState({ id: "", name: "", provider: "openai_compat", base_url: "", model: "", api_key: "", api_key_env: "", api_keysText: "", fallbackModelsText: "", small_model: "" })
  const [protectedText, setProtectedText] = useState("")
  const [providerApiKeysText, setProviderApiKeysText] = useState("")
  const [providerFallbackText, setProviderFallbackText] = useState("")
  const [providerSmallModel, setProviderSmallModel] = useState("")
  const resilienceDirty = useRef({ api_keys: false, fallback_models: false, small_model: false })
  const [hookRows, setHookRows] = useState<HookEntry[]>([])
  // Raw argument text per row, so quotes survive typing; rows are re-split on
  // every change but the input keeps what the user actually typed.
  const [argsText, setArgsText] = useState<Record<number, string>>({})
  // 治理面：权限规则/审批档案走各自的即时端点（与模型档案同构），
  // 不塞进 /api/settings 的统一保存——它们是安全边界变更，需要独立反馈。
  const [ruleBusy, setRuleBusy] = useState(false)
  const [ruleDraft, setRuleDraft] = useState<{ action: "allow" | "prompt" | "deny"; resource: string; tool: string }>({ action: "deny", resource: "", tool: "" })
  const [profileDraft, setProfileDraft] = useState({ name: "", approval: "suggest", tools: "" })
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
  const dirtyRef = useRef({ cfg: false, advanced: false })
  // Loaded env-var name, so an untouched field is never re-submitted (a legacy
  // config value that fails today's validation must not break unrelated saves).
  const apiKeyEnvRef = useRef("")

  function patchAgent(patch: Partial<FullConfig["agent"]>) {
    dirtyRef.current.cfg = true
    setCfg((c) => (c ? { ...c, agent: { ...c.agent, ...patch } } : c))
  }

  function patchReplay(patch: Partial<NonNullable<FullConfig["replay"]>>) {
    dirtyRef.current.advanced = true
    setCfg((c) => (c ? { ...c, replay: { ...(c.replay ?? { enabled: true }), ...patch } } : c))
  }

  function patchUpdater(patch: Partial<NonNullable<FullConfig["updater"]>>) {
    dirtyRef.current.advanced = true
    setCfg((c) => (c ? { ...c, updater: { ...(c.updater ?? { mode: "notify" }), ...patch } } : c))
  }

  function patchHook(i: number, patch: Partial<HookEntry>) {
    dirtyRef.current.cfg = true
    setHookRows((rows) => rows.map((r, idx) => (idx === i ? { ...r, ...patch } : r)))
  }

  async function refreshCost() {
    try {
      setCostReport(await fetchCostReport())
    } catch {
      // Cost is informational; a failed read must not block settings edits.
    }
  }

  async function refreshProfiles() {
    try {
      const data = await listModelProfiles()
      setProfiles(data.profiles)
    } catch (e) {
      setNotice(t("model.loadFailed", lang, { msg: e instanceof Error ? e.message : String(e) }))
    }
  }

  useEffect(() => {
    refreshProfiles()
    fetchProviderPresets()
      .then((d) => { if (d.presets?.length) setPresets(d.presets) })
      .catch(() => undefined)
    fetchCostReport().then(setCostReport).catch(() => undefined)
    fetchConfig()
      .then((data) => {
        if (!dirtyRef.current.cfg) setCfg(data)
        setProtectedText(data.agent.protected_paths?.join("\n") ?? "")
        setHookRows((data.hooks || []).map((h) => ({ ...h, args: [...(h.args || [])] })))
        apiKeyEnvRef.current = data.provider.api_key_env ?? ""
      })
      .catch((e) => setNotice(t("settings.loadFailed", lang, { msg: e instanceof Error ? e.message : String(e) })))
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose()
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
    // 挂载时初始化一次：open 时组件才挂载，语言切换不应重拉配置
    // （会覆盖用户尚未保存的编辑）。refreshProfiles 是组件内 useCallback，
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
          ...(resilienceDirty.current.api_keys ? { api_keys: providerApiKeysText.split("\n").map((s) => s.trim()).filter(Boolean) } : {}),
          ...(resilienceDirty.current.fallback_models ? { fallback_models: providerFallbackText.split("\n").map((s) => s.trim()).filter(Boolean) } : {}),
          ...(resilienceDirty.current.small_model ? { small_model: providerSmallModel.trim() } : {}),
          // 环境变量名是可编辑字段；只有用户确实改过才提交，避免把历史配置
          // 里不合法的名字在无关保存时再次送上校验。
          ...(cfg.provider.api_key_env !== undefined && cfg.provider.api_key_env !== apiKeyEnvRef.current
            ? { api_key_env: cfg.provider.api_key_env }
            : {}),
        },
        agent: {
          approval: cfg.agent.approval,
          workdir_only: cfg.agent.workdir_only,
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
        },
        ...(dirtyRef.current.advanced && cfg.replay ? { replay: { enabled: cfg.replay.enabled } } : {}),
        ...(dirtyRef.current.advanced && cfg.updater ? { updater: { mode: cfg.updater.mode } } : {}),
        hooks: hookRows,
      }
      const data = await saveSettings(payload)
      // Re-base the form on what the backend actually stored, so masked echoes
      // and server-side normalisation are reflected without a reload.
      setCfg(data.config)
      fetchCostReport().then(setCostReport).catch(() => undefined)
      setProtectedText(data.config.agent.protected_paths?.join("\n") ?? "")
      setHookRows((data.config.hooks || []).map((h) => ({ ...h, args: [...(h.args || [])] })))
      // Saved settings are authoritative: drop per-row raw buffers so a
      // re-saved row cannot resurrect stale text.
      setArgsText({})
      resilienceDirty.current = { api_keys: false, fallback_models: false, small_model: false }
      setProviderApiKeysText("")
      setProviderFallbackText("")
      setProviderSmallModel("")
      apiKeyEnvRef.current = data.config.provider.api_key_env ?? ""
      setNotice(t("settings.saved", lang))
      dirtyRef.current.cfg = false
      dirtyRef.current.advanced = false
      onSaved(data.status)
      useSessionStore.getState().refreshSessions()
    } catch (e) {
      setNotice(t("settings.saveFailed", lang, { msg: e instanceof Error ? e.message : String(e) }))
    } finally {
      setBusy(null)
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
    setBusy("test")
    setProbe(null)
    setNotice("")
    try {
      const res = await testConnection({
        base_url: cfg!.provider.base_url,
        model: cfg!.provider.model,
        api_key: apiKeyInput.trim(),
      })
      setProbe(res)
    } catch (e) {
      setNotice(t("settings.testFailed", lang, { msg: e instanceof Error ? e.message : String(e) }))
    } finally {
      setBusy(null)
    }
  }

  async function handleSaveProfile() {
    setBusy("profile")
    setNotice("")
    try {
      const res = await saveModelProfile({
        id: profileForm.id || undefined,
        name: profileForm.name,
        provider: profileForm.provider,
        base_url: profileForm.base_url,
        model: profileForm.model,
        api_key: profileForm.api_key || undefined,
        api_key_env: profileForm.api_key_env.trim(),
        // 留空 = 保持该档案已有韧性（掩码回显不参与保存）
        ...(profileForm.api_keysText.trim() ? { api_keys: profileForm.api_keysText.split("\n").map((s) => s.trim()).filter(Boolean) } : {}),
        ...(profileForm.fallbackModelsText.trim() ? { fallback_models: profileForm.fallbackModelsText.split("\n").map((s) => s.trim()).filter(Boolean) } : {}),
        ...(profileForm.small_model.trim() ? { small_model: profileForm.small_model.trim() } : {}),
      })
      await refreshProfiles()
      const act = await activateModelProfile(res.id)
      onSaved(act.status)
      setShowProfileForm(false)
      setProfileForm({ id: "", name: "", provider: "openai_compat", base_url: "", model: "", api_key: "", api_key_env: "", api_keysText: "", fallbackModelsText: "", small_model: "" })
      setNotice(t("model.saved", lang))
    } catch (e) {
      setNotice(t("settings.saveFailed", lang, { msg: e instanceof Error ? e.message : String(e) }))
    } finally {
      setBusy(null)
    }
  }

  async function handleActivate(p: ModelProfile) {
    setBusy("profile")
    try {
      const act = await activateModelProfile(p.id)
      onSaved(act.status)
      await refreshProfiles()
      setNotice(t("model.switched", lang, { name: p.name }))
    } catch (e) {
      setNotice(t("settings.switchFailed", lang, { msg: e instanceof Error ? e.message : String(e) }))
    } finally {
      setBusy(null)
    }
  }

  async function refreshGovernance() {
    const data = await fetchConfig()
    setCfg((c) => (c ? { ...c, permission_rules: data.permission_rules, approval_profiles: data.approval_profiles, active_approval_profile_id: data.active_approval_profile_id } : c))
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

  async function addProfile() {
    setRuleBusy(true)
    try {
      await saveApprovalProfile({
        name: profileDraft.name.trim(),
        approval: profileDraft.approval,
        tools: profileDraft.tools.split(/\s+/).filter(Boolean),
      })
      await refreshGovernance()
      setProfileDraft({ name: "", approval: "suggest", tools: "" })
      setNotice(t("advanced.profileSaved", lang))
    } catch (e) {
      setNotice(t("settings.saveFailed", lang, { msg: e instanceof Error ? e.message : String(e) }))
    } finally {
      setRuleBusy(false)
    }
  }

  function removeProfile(id: string) {
    requestConfirm({
      title: t("advanced.confirmDeleteProfileTitle", lang),
      message: t("advanced.confirmDeleteProfileMessage", lang),
      confirmLabel: t("common.delete", lang),
      danger: true,
      onConfirm: () => void deleteApprovalProfileNow(id),
    })
  }

  async function deleteApprovalProfileNow(id: string) {
    setRuleBusy(true)
    try {
      await deleteApprovalProfile(id)
      await refreshGovernance()
    } catch (e) {
      setNotice(t("settings.saveFailed", lang, { msg: e instanceof Error ? e.message : String(e) }))
    } finally {
      setRuleBusy(false)
    }
  }

  async function activateProfile(id: string) {
    setRuleBusy(true)
    try {
      const act = await activateApprovalProfile(id)
      onSaved(act.status)
      await refreshGovernance()
      setNotice(t("advanced.profileActivated", lang))
    } catch (e) {
      setNotice(t("settings.switchFailed", lang, { msg: e instanceof Error ? e.message : String(e) }))
    } finally {
      setRuleBusy(false)
    }
  }

  function handleDeleteProfile(profile: ModelProfile) {
    requestConfirm({
      title: t("settings.confirmDeleteProfileTitle", lang),
      message: t("settings.confirmDeleteProfileMessage", lang, { name: profile.name || profile.id }),
      confirmLabel: t("common.delete", lang),
      danger: true,
      onConfirm: () => void deleteProfileNow(profile.id),
    })
  }

  async function deleteProfileNow(id: string) {
    setBusy("profile")
    try {
      await deleteModelProfile(id)
      await refreshProfiles()
    } catch (e) {
      setNotice(t("settings.deleteFailed", lang, { msg: e instanceof Error ? e.message : String(e) }))
    } finally {
      setBusy(null)
    }
  }

  if (!cfg) {
    return (
      <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4 backdrop-blur-[2px]" onClick={onClose}>
        <div className="settings-shell flex h-[min(92vh,680px)] w-[min(96vw,920px)] items-center justify-center rounded-2xl border border-line bg-canvas shadow-[var(--shadow)]">
          <Spinner size={20} className="text-accent" />
        </div>
      </div>
    )
  }

  const displayKeys: { key: keyof FullConfig["agent"] & `show_${string}`; label: string }[] = [
    { key: "show_thinking", label: t("display.thinking", lang) },
    { key: "show_tools", label: t("display.tools", lang) },
    { key: "show_plan", label: t("display.plan", lang) },
    { key: "show_context", label: t("display.context", lang) },
    { key: "show_keywords", label: t("display.keywords", lang) },
    { key: "show_notices", label: t("display.notices", lang) },
  ]

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4 backdrop-blur-[2px]" onClick={onClose}>
      <aside
        className="settings-shell anim-fade flex h-[min(92vh,680px)] w-[min(96vw,920px)] flex-col overflow-hidden rounded-2xl border border-line bg-canvas shadow-[var(--shadow)]"
        onClick={(e) => e.stopPropagation()}
        role="dialog"
        aria-modal="true"
        aria-label={t("settings.title", lang)}
      >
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
        <div className="flex-1 overflow-y-auto p-4">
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
              <section className="rounded-lg border border-line bg-panel p-3" data-testid="demo-mode-switch">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <div className="text-[12px] font-semibold text-ink">
                      {cfg?.provider.name === "mock" ? (lang === "zh" ? "当前：Mock 展示模式" : "Current: Mock demo mode") : (lang === "zh" ? "当前：真实模型模式" : "Current: live model mode")}
                    </div>
                    <div className="mt-1 text-[11px] text-ink2">
                      {lang === "zh"
                        ? "Mock 只用脚本演示界面，不会伪装成真实回答。进入/退出都不丢配置；缺 Key、模型未下载、连接失败会如实报错。"
                        : "Mock only scripts the UI; it never pretends to be a real reply. Switching preserves config; missing keys, models and connections are reported honestly."}
                    </div>
                  </div>
                  <Button
                    data-testid="demo-mode-toggle"
                    variant={cfg?.provider.name === "mock" ? "primary" : "ghost"}
                    disabled={demoBusy}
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
              </section>
              <LocalModelsSection
                lang={lang}
                onActivated={(name, config, status) => {
                  dirtyRef.current.cfg = false
                  setCfg(config)
                  setNotice(lang === "zh" ? `已启用本地模型 ${name}，无需 API Key` : `Local model ${name} is active`)
                  onSaved(status)
                }}
              />
              <section className="flex flex-col gap-2.5 rounded-xl border border-line bg-panel p-4">
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-semibold text-ink">{t("settings.currentModel", lang)}</h3>
                  <Button size="sm" variant="outline" onClick={handleTest} disabled={busy === "test"}>
                    {busy === "test" ? <Spinner size={11} /> : t("model.testConnection", lang)}
                  </Button>
                </div>
                {cfg.provider.name === "mock" && (
                  <div className="rounded-lg border border-warn/40 bg-warn/10 px-3 py-2 text-xs leading-relaxed text-warn">
                    {t("model.mockNotice", lang)}
                  </div>
                )}
                <Field label={t("model.provider", lang)}>
                  <Select value={cfg.provider.name} onChange={(e) => { dirtyRef.current.cfg = true; setCfg((c) => (c ? { ...c, provider: { ...c.provider, name: e.target.value } } : c)) }}>
                    {PROVIDER_OPTIONS.map(([value, label]) => (
                      <option key={value} value={value}>{t(label, lang)}</option>
                    ))}
                  </Select>
                </Field>
                <Field label={t("settings.presets", lang)}>
                  <Select
                    value=""
                    onChange={(e) => {
                      const p = presets.find((x) => x.id === e.target.value)
                      if (!p) return
                      dirtyRef.current.cfg = true
                      setCfg((c) => (c ? { ...c, provider: { ...c.provider, name: p.provider, base_url: p.base_url, model: p.model, api_key_env: p.api_key_env || c.provider.api_key_env } } : c))
                      setNotice(lang === "zh"
                        ? `已填入 ${presetLabel(p, lang)}${p.native ? t("settings.nativeSuffix", lang) : ""}，只需补 API Key`
                        : `Filled ${presetLabel(p, lang)}${p.native ? t("settings.nativeSuffix", lang) : ""}; add the API key`)
                    }}
                  >
                    <option value="">{t("settings.selectPreset", lang)}</option>
                    {presets.map((p) => (
                      <option key={p.id} value={p.id}>{presetLabel(p, lang)}{p.native ? " · native" : ""}</option>
                    ))}
                  </Select>
                </Field>
                <Field label={t("model.baseUrl", lang)}>
                  <TextInput value={cfg.provider.base_url} onChange={(e) => { dirtyRef.current.cfg = true; setCfg((c) => (c ? { ...c, provider: { ...c.provider, base_url: e.target.value } } : c)) }} placeholder={t("model.baseUrlPh", lang)} />
                </Field>
                <Field label={t("model.model", lang)}>
                  <TextInput value={cfg.provider.model} onChange={(e) => { dirtyRef.current.cfg = true; setCfg((c) => (c ? { ...c, provider: { ...c.provider, model: e.target.value } } : c)) }} placeholder={t("model.modelPh", lang)} />
                </Field>
                <Field label={t("model.apiKey", lang)} hint={t("model.apiKeyHint", lang)}>
                  <TextInput
                    type="password"
                    autoComplete="off"
                    value={apiKeyInput}
                    onChange={(e) => setApiKeyInput(e.target.value)}
                    placeholder={cfg.provider.has_api_key ? t("model.apiKeyKeep", lang, { masked: cfg.provider.api_key_masked }) : t("model.apiKeyPhNew", lang)}
                  />
                </Field>
                {cfg.provider.api_key_env !== undefined && (
                  <Field label={t("model.apiKeyEnv", lang)} hint={t("model.apiKeyEnvEditableHint", lang)}>
                    <TextInput
                      value={cfg.provider.api_key_env}
                      onChange={(e) => {
                        dirtyRef.current.cfg = true
                        setCfg((c) => (c ? { ...c, provider: { ...c.provider, api_key_env: e.target.value } } : c))
                      }}
                      placeholder="SPARK_API_KEY"
                      className="font-mono"
                    />
                  </Field>
                )}
                <Field label={t("settings.effort", lang)} hint={t("settings.effortDesc", lang)}>
                  <Select value={cfg.agent.effort ?? "medium"} onChange={(e) => patchAgent({ effort: e.target.value as "low" | "medium" | "high" })}>
                    <option value="low">{t("settings.effortLow", lang)}</option>
                    <option value="medium">{t("settings.effortMedium", lang)}</option>
                    <option value="high">{t("settings.effortHigh", lang)}</option>
                  </Select>
                </Field>
                {probe && (
                  <div className={cls("rounded-lg border px-3 py-2 text-xs", probe.ok ? "border-ok/40 bg-ok/8 text-ok" : "border-err/40 bg-err/8 text-err")}>
                    {probe.ok ? t("settings.testOk", lang, { latency: probe.latency_ms ?? 0, model: probe.model ?? "" }) : t("settings.testFail", lang, { error: probe.error ?? "" })}
                  </div>
                )}
              </section>

              <section className="flex flex-col gap-2.5 rounded-xl border border-line bg-panel p-4">
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-semibold text-ink">{lang === "zh" ? "成本与缓存" : "Cost & cache"}</h3>
                  <Button size="sm" variant="outline" onClick={() => void refreshCost()}>
                    {lang === "zh" ? "刷新" : "Refresh"}
                  </Button>
                </div>
                {costReport?.session ? (
                  <>
                    <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                      <StatCard
                        label={lang === "zh" ? "总 token" : "Total tokens"}
                        value={costReport.session.total_tokens.toLocaleString()}
                        hint={`${costReport.session.calls} ${lang === "zh" ? "次调用" : "calls"}`}
                        tone="accent"
                      />
                      <div className="stat-card">
                        <div className="stat-label">{lang === "zh" ? "缓存命中" : "Cache hit"}</div>
                        <div className="mt-1 flex items-center justify-between gap-2">
                          <div>
                            <div className="stat-value text-ok">{((costReport.session.cache_hit_rate ?? 0) * 100).toFixed(1)}%</div>
                            <div className="stat-hint mt-1.5">{costReport.session.cache_read_tokens ?? 0} cached</div>
                          </div>
                          <RingGauge value={(costReport.session.cache_hit_rate ?? 0) * 100} size={42} tone="ok" />
                        </div>
                        <div className="meter-track mt-2">
                          <div className="meter-fill ok" style={{ width: `${Math.min(100, (costReport.session.cache_hit_rate ?? 0) * 100)}%` }} />
                        </div>
                      </div>
                      <StatCard
                        label={lang === "zh" ? "调用次数" : "Calls"}
                        value={costReport.session.calls}
                        hint={lang === "zh" ? "本会话" : "this session"}
                      />
                      <StatCard
                        label={lang === "zh" ? "本会话成本" : "Session cost"}
                        value={costReport.session.cost_usd == null ? "—" : `$${costReport.session.cost_usd.toFixed(4)}`}
                        hint={costReport.budget_usd ? `${lang === "zh" ? "预算" : "Budget"} $${costReport.budget_usd.toFixed(2)}` : undefined}
                        tone={costReport.budget_usd && (costReport.session.cost_usd ?? 0) >= costReport.budget_usd ? "err" : "neutral"}
                        progress={costReport.budget_usd ? ((costReport.session.cost_usd ?? 0) / costReport.budget_usd) * 100 : undefined}
                      />
                    </div>
                    <Field label={lang === "zh" ? "会话成本上限（USD，0 = 不限）" : "Session cost cap (USD, 0 = off)"}>
                      <TextInput
                        type="number"
                        min={0}
                        step="0.01"
                        value={cfg.agent.max_session_cost_usd ?? 0}
                        onChange={(e) => patchAgent({ max_session_cost_usd: Math.max(0, Number(e.target.value) || 0) })}
                      />
                    </Field>
                    {costReport.by_model.length > 0 && (
                      <div className="overflow-x-auto">
                        <table className="w-full text-[11px]">
                          <thead>
                            <tr className="border-b border-line text-left text-ink3">
                              <th className="py-1 pr-2 font-medium">Model</th>
                              <th className="py-1 pr-2 font-medium">Calls</th>
                              <th className="py-1 pr-2 font-medium">Tokens</th>
                              <th className="py-1 font-medium">Cost</th>
                            </tr>
                          </thead>
                          <tbody>
                            {costReport.by_model.map((row) => (
                              <tr key={`${row.provider}:${row.model}`} className="border-b border-line/60 last:border-0">
                                <td className="py-1 pr-2 font-mono text-ink">{row.model}</td>
                                <td className="py-1 pr-2 text-ink2">{row.calls}</td>
                                <td className="py-1 pr-2 font-mono text-ink2">{row.total_tokens.toLocaleString()}</td>
                                <td className="py-1 font-mono text-ink2">
                                  {row.cost_usd == null ? "—" : `$${row.cost_usd.toFixed(4)}`}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                    <p className="text-[11px] leading-relaxed text-ink3">
                      {lang === "zh"
                        ? "缓存命中按 provider 返回的 cache read / cached tokens 统计；未知价格显示 —，不会伪造成 0。"
                        : "Cache hit uses provider-reported cache read / cached tokens; unknown prices show —, never a fake zero."}
                    </p>
                  </>
                ) : (
                  <p className="text-xs text-ink3">{lang === "zh" ? "暂无调用记录。" : "No calls yet."}</p>
                )}
              </section>

              <section className="flex flex-col gap-2.5 rounded-xl border border-line bg-panel p-4">
                <h3 className="text-sm font-semibold text-ink">{t("model.resilience", lang)}</h3>
                <p className="text-xs leading-relaxed text-ink3">{t("model.resilienceDesc", lang)}</p>
                <Field label={t("model.apiKeys", lang)} hint={cfg.provider.api_keys_count > 0 ? t("model.apiKeysHint", lang, { n: cfg.provider.api_keys_count }) : undefined}>
                  <TextArea value={providerApiKeysText} onChange={(e) => { dirtyRef.current.cfg = true; resilienceDirty.current.api_keys = true; setProviderApiKeysText(e.target.value) }} placeholder={t("model.apiKeysPh", lang)} rows={2} />
                  <Button size="sm" variant="ghost" onClick={() => { dirtyRef.current.cfg = true; resilienceDirty.current.api_keys = true; setProviderApiKeysText("") }}>{t("model.clearValue", lang)}</Button>
                </Field>
                <Field label={t("model.fallbackModels", lang)}>
                  <TextArea value={providerFallbackText} onChange={(e) => { dirtyRef.current.cfg = true; resilienceDirty.current.fallback_models = true; setProviderFallbackText(e.target.value) }} placeholder={t("model.fallbackModelsPh", lang)} rows={2} />
                  <Button size="sm" variant="ghost" onClick={() => { dirtyRef.current.cfg = true; resilienceDirty.current.fallback_models = true; setProviderFallbackText("") }}>{t("model.clearValue", lang)}</Button>
                </Field>
                <Field label={t("model.smallModel", lang)}>
                  <TextInput value={providerSmallModel} onChange={(e) => { dirtyRef.current.cfg = true; resilienceDirty.current.small_model = true; setProviderSmallModel(e.target.value) }} placeholder={t("model.smallModelPh", lang)} />
                  <Button size="sm" variant="ghost" onClick={() => { dirtyRef.current.cfg = true; resilienceDirty.current.small_model = true; setProviderSmallModel("") }}>{t("model.clearValue", lang)}</Button>
                </Field>
              </section>

              <section className="flex flex-col gap-3 rounded-xl border border-line bg-panel p-4">
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-semibold text-ink">{t("model.profiles", lang)}</h3>
                  <Button size="sm" variant="soft" onClick={() => setShowProfileForm((v) => !v)}>
                    <IconPlus size={12} /> {t("common.add", lang)}
                  </Button>
                </div>

                {showProfileForm && (
                  <div className="flex flex-col gap-2.5 rounded-lg border border-line bg-panel2 p-3">
                    <Field label={t("model.displayName", lang)}>
                      <TextInput value={profileForm.name} onChange={(e) => setProfileForm((p) => ({ ...p, name: e.target.value }))} placeholder={t("model.displayNamePh", lang)} />
                    </Field>
                    <Field label={t("model.provider", lang)}>
                      <Select value={profileForm.provider} onChange={(e) => setProfileForm((p) => ({ ...p, provider: e.target.value }))}>
                        {PROVIDER_OPTIONS.map(([value, label]) => (
                          <option key={value} value={value}>{t(label, lang)}</option>
                        ))}
                      </Select>
                    </Field>
                    <Field label={t("model.baseUrl", lang)}>
                      <TextInput value={profileForm.base_url} onChange={(e) => setProfileForm((p) => ({ ...p, base_url: e.target.value }))} placeholder={t("model.baseUrlPh", lang)} />
                    </Field>
                    <Field label={t("model.model", lang)}>
                      <TextInput value={profileForm.model} onChange={(e) => setProfileForm((p) => ({ ...p, model: e.target.value }))} placeholder={t("model.modelPh", lang)} />
                    </Field>
                    <Field label={t("model.apiKey", lang)}>
                      <TextInput value={profileForm.api_key} onChange={(e) => setProfileForm((p) => ({ ...p, api_key: e.target.value }))} placeholder={t("model.apiKeyPhNew", lang)} type="password" />
                    </Field>
                    <Field label={t("model.profileEnv", lang)} hint={t("model.profileEnvHint", lang)}>
                      <TextInput value={profileForm.api_key_env} onChange={(e) => setProfileForm((p) => ({ ...p, api_key_env: e.target.value }))} placeholder="SPARK_API_KEY" />
                    </Field>
                    <Field label={t("model.apiKeys", lang)} hint={t("model.apiKeysProfileHint", lang)}>
                      <TextArea value={profileForm.api_keysText} onChange={(e) => setProfileForm((p) => ({ ...p, api_keysText: e.target.value }))} placeholder={t("model.apiKeysPh", lang)} rows={2} />
                    </Field>
                    <Field label={t("model.fallbackModels", lang)}>
                      <TextArea value={profileForm.fallbackModelsText} onChange={(e) => setProfileForm((p) => ({ ...p, fallbackModelsText: e.target.value }))} placeholder={t("model.fallbackModelsPh", lang)} rows={2} />
                    </Field>
                    <Field label={t("model.smallModel", lang)}>
                      <TextInput value={profileForm.small_model} onChange={(e) => setProfileForm((p) => ({ ...p, small_model: e.target.value }))} placeholder={t("model.smallModelPh", lang)} />
                    </Field>
                    <div className="flex gap-2">
                      <Button variant="primary" full onClick={handleSaveProfile} disabled={busy === "profile" || !profileForm.name || !profileForm.model || (!profileForm.base_url && !["anthropic", "openai", "gemini", "bedrock"].includes(profileForm.provider))}>
                        {busy === "profile" ? <Spinner size={12} /> : t("settings.saveAndActivate", lang)}
                      </Button>
                      <Button variant="ghost" onClick={() => setShowProfileForm(false)}>{t("common.cancel", lang)}</Button>
                    </div>
                  </div>
                )}

                <div className="flex max-h-64 flex-col gap-1.5 overflow-y-auto">
                  {profiles.length === 0 && <p className="py-2 text-xs text-ink3">{t("model.noProfiles", lang)}</p>}
                  {profiles.map((p) => (
                    <div key={p.id} className={cls("flex items-center gap-2.5 rounded-lg border px-3 py-2", p.active ? "border-accent/50 bg-accent-soft/50" : "border-line bg-panel2")}>
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-[13px] font-medium text-ink">
                          {p.name}
                          {p.active && <Badge tone="accent" className="ml-1.5">{t("model.active", lang)}</Badge>}
                        </p>
                        <p className="truncate font-mono text-[10.5px] text-ink3">{p.model} · {p.base_url}</p>
                      </div>
                      {!p.active && (
                        <Button size="sm" variant="soft" onClick={() => handleActivate(p)} disabled={busy === "profile"}>
                          {t("model.use", lang)}
                        </Button>
                      )}
                      <IconButton title={t("settings.deleteProfile", lang)} onClick={() => handleDeleteProfile(p)} className="h-7 w-7 text-ink3 hover:text-err">
                        <IconTrash size={12} />
                      </IconButton>
                    </div>
                  ))}
                </div>
              </section>
            </div>
          )}

          {tab === "agent" && (
            <div className="flex flex-col gap-4">
              <section className="flex flex-col gap-3 rounded-xl border border-line bg-panel p-4">
                <h3 className="text-sm font-semibold text-ink">{t("agent.approval", lang)}</h3>
                {(["full-auto", "approve-plan", "auto-edit", "suggest", "plan-only", "manual"] as const).map((m) => (
                  <label key={m} className="flex cursor-pointer items-center gap-2.5">
                    <input type="radio" name="approval" className="accent-accent" checked={cfg.agent.approval === m} onChange={() => patchAgent({ approval: m })} />
                    <span className="text-[13px] text-ink2">
                      {m === "full-auto" ? t("agent.fullAuto", lang) :
                       m === "approve-plan" ? t("agent.approvePlan", lang) :
                       m === "auto-edit" ? t("agent.autoEdit", lang) :
                       m === "suggest" ? t("agent.suggest", lang) :
                       m === "plan-only" ? t("agent.planOnly", lang) :
                       t("agent.manual", lang)}
                    </span>
                  </label>
                ))}
                <label className="flex items-center justify-between gap-2 rounded-lg bg-panel2 px-3 py-2.5">
                  <span className="flex flex-col">
                    <span className="text-[13px] text-ink2">{t("agent.workdirOnly", lang)}</span>
                    <span className="text-[10.5px] text-ink3">{t("agent.workdirOnlyHint", lang)}</span>
                  </span>
                  {/* The legacy workdir_only flag was never read by the sandbox,
                      so this switch wrote a value nothing obeyed. It now drives
                      sandbox_mode directly — the one field enforcement reads. */}
                  <Toggle
                    checked={cfg.agent.sandbox_mode === "workspace" || cfg.agent.sandbox_mode === "sandbox-only"}
                    onChange={(v) =>
                      patchAgent({
                        workdir_only: v,
                        sandbox_mode: v ? "workspace" : "full-access",
                        ...(v ? {} : { approval: cfg.agent.approval === "full-auto" ? "full-auto" : cfg.agent.approval }),
                      })
                    }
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
                  <Toggle checked={cfg.agent.auto_review ?? false} onChange={(v) => patchAgent({ auto_review: v })} />
                </label>

                <label className="flex items-start justify-between gap-3">
                  <span className="flex min-w-0 flex-col">
                    <span className="text-[12.5px] text-ink">{t("agent.networkAccess", lang)}</span>
                    <span className="text-[10.5px] leading-snug text-ink3">{t("agent.networkAccessHint", lang)}</span>
                  </span>
                  <Toggle checked={cfg.agent.network_access ?? true} onChange={(v) => patchAgent({ network_access: v })} />
                </label>

                <label className="flex items-start justify-between gap-3">
                  <span className="flex min-w-0 flex-col">
                    <span className="text-[12.5px] text-ink">{t("agent.formatOnWrite", lang)}</span>
                    <span className="text-[10.5px] leading-snug text-ink3">{t("agent.formatOnWriteHint", lang)}</span>
                  </span>
                  <Toggle checked={cfg.agent.format_on_write ?? false} onChange={(v) => patchAgent({ format_on_write: v })} />
                </label>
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

              <section className="flex flex-col gap-3 rounded-xl border border-line bg-panel p-4">
                <h3 className="text-sm font-semibold text-ink">{t("security.hooks", lang)}</h3>
                <p className="text-xs leading-relaxed text-ink3">{t("security.hooksDesc", lang)}</p>
                <div className="flex flex-col gap-3">
                  {hookRows.length === 0 && (
                    <p className="text-xs text-ink3">{t("security.noHooks", lang)}</p>
                  )}
                  {hookRows.map((h, i) => (
                    <div key={i} className="flex flex-col gap-2 rounded-lg border border-line bg-panel2 px-3 py-2.5">
                      <div className="flex items-center gap-2">
                        <Select
                          value={h.event}
                          onChange={(e) => { dirtyRef.current.cfg = true; setHookRows((rows) => rows.map((r, idx) => idx === i ? { ...r, event: e.target.value } : r)) }}
                          aria-label={t("security.hookEvent", lang)}
                        >
                          {HOOK_EVENTS.map((ev) => <option key={ev} value={ev}>{ev}</option>)}
                        </Select>
                        <IconButton title={t("security.deleteHook", lang)} onClick={() => { dirtyRef.current.cfg = true; setHookRows((rows) => rows.filter((_, idx) => idx !== i)) }} className="h-7 w-7 shrink-0 text-ink3 hover:text-err">
                          <IconTrash size={12} />
                        </IconButton>
                      </div>
                      <TextInput
                        value={h.command}
                        onChange={(e) => { dirtyRef.current.cfg = true; setHookRows((rows) => rows.map((r, idx) => idx === i ? { ...r, command: e.target.value } : r)) }}
                        placeholder={t("security.hookCommandPh", lang)}
                        className="font-mono"
                      />
                      <TextInput
                        value={argsText[i] ?? h.args.join(" ")}
                        onChange={(e) => {
                          const raw = e.target.value
                          // Keep the raw text while typing so grouped quotes stay
                          // intact; split only on save (splitting per keystroke
                          // made "hello world" impossible to enter).
                          dirtyRef.current.cfg = true
                          setArgsText((m) => ({ ...m, [i]: raw }))
                          setHookRows((rows) => rows.map((r, idx) => (idx === i ? { ...r, args: splitArgs(raw) } : r)))
                        }}
                        placeholder={t("security.hookArgsPh", lang)}
                        className="font-mono"
                      />
                      <div className="grid grid-cols-2 gap-2">
                        <Field label={t("security.hookName", lang)}>
                          <TextInput
                            value={h.name}
                            onChange={(e) => patchHook(i, { name: e.target.value })}
                            placeholder={t("security.hookNamePh", lang)}
                          />
                        </Field>
                        <Field label={t("security.hookTimeout", lang)}>
                          <TextInput
                            type="number"
                            min={1}
                            max={3600}
                            value={h.timeout_sec}
                            onChange={(e) => {
                              const raw = e.target.value
                              if (raw === "") return
                              patchHook(i, { timeout_sec: Math.min(3600, Math.max(1, Number(raw))) })
                            }}
                          />
                        </Field>
                      </div>
                      {/* Optional on newer backends: rows loaded without it keep
                          the key undefined and it is omitted from the payload,
                          so an older API never receives a field it drops. */}
                      <Field label={t("security.hookOnDeny", lang)}>
                        <Select
                          value={h.on_deny ?? "block"}
                          onChange={(e) => patchHook(i, { on_deny: e.target.value as "warn" | "block" })}
                        >
                          <option value="warn">{t("security.hookOnDenyWarn", lang)}</option>
                          <option value="block">{t("security.hookOnDenyBlock", lang)}</option>
                        </Select>
                      </Field>
                    </div>
                  ))}
                  <Button size="sm" variant="soft" onClick={() => { dirtyRef.current.cfg = true; setHookRows((rows) => [...rows, { event: "pre_tool", command: "", args: [], name: "", timeout_sec: 10, on_deny: "block" }]) }}>
                    <IconPlus size={12} /> {t("security.addHook", lang)}
                  </Button>
                </div>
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
                      {l === "zh" ? t("settings.langZh", lang) : "English"}
                    </Button>
                  ))}
                </div>
              </section>

              <section className="flex flex-col gap-2 rounded-xl border border-line bg-panel p-4">
                <h3 className="text-sm font-semibold text-ink">{t("display.toggles", lang)}</h3>
                {displayKeys.map(({ key, label }) => (
                  <label key={key} className="flex items-center justify-between rounded-lg px-2 py-2">
                    <span className="text-[13px] text-ink2">{label}</span>
                    <Toggle checked={Boolean(cfg.agent[key])} onChange={(v) => patchAgent({ [key]: v })} />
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

          {tab === "advanced" && (
            <div className="flex flex-col gap-4">
              <section className="flex flex-col gap-3 rounded-xl border border-line bg-panel p-4">
                <h3 className="text-sm font-semibold text-ink">{t("advanced.title", lang)}</h3>
                <p className="text-xs leading-relaxed text-ink3">{t("advanced.desc", lang)}</p>
              </section>

              {(cfg.replay !== undefined || cfg.updater !== undefined) && (
                <section className="flex flex-col gap-2.5 rounded-xl border border-line bg-panel p-4">
                  <h3 className="text-sm font-semibold text-ink">{t("advanced.runtime", lang)}</h3>
                  {cfg.replay && (
                    <label className="flex items-start justify-between gap-3">
                      <span className="flex min-w-0 flex-col">
                        <span className="text-[12.5px] text-ink">{t("advanced.replayEnabled", lang)}</span>
                        <span className="text-[10.5px] leading-snug text-ink3">{t("advanced.replayHint", lang)}</span>
                      </span>
                      <Toggle checked={cfg.replay.enabled} onChange={(v) => patchReplay({ enabled: v })} />
                    </label>
                  )}
                  {cfg.updater && (
                    <Field label={t("advanced.updaterMode", lang)} hint={<span className="text-[10px] text-ink3">{t("advanced.updaterHint", lang)}</span>}>
                      <Select
                        value={cfg.updater.mode}
                        onChange={(e) => patchUpdater({ mode: e.target.value as "notify" | "off" })}
                      >
                        <option value="notify">{t("advanced.updaterNotify", lang)}</option>
                        <option value="off">{t("advanced.updaterOff", lang)}</option>
                      </Select>
                    </Field>
                  )}
                </section>
              )}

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

              {cfg.approval_profiles !== undefined && (
                <section className="flex flex-col gap-2.5 rounded-xl border border-line bg-panel p-4">
                  <h3 className="text-sm font-semibold text-ink">{t("advanced.approvalProfiles", lang)}</h3>
                  <p className="text-xs leading-relaxed text-ink3">{t("advanced.approvalProfilesDesc", lang)}</p>
                  {cfg.approval_profiles.length === 0 ? (
                    <p className="text-xs text-ink3">{t("advanced.approvalEmpty", lang)}</p>
                  ) : (
                    <div className="flex flex-col gap-1.5">
                      {cfg.approval_profiles.map((p) => (
                        <div key={p.id} className="flex flex-col gap-1 rounded-lg border border-line bg-panel2 px-3 py-2">
                          <div className="flex items-center gap-2">
                            <span className="min-w-0 flex-1 truncate text-[12.5px] font-medium text-ink">{p.name || p.id}</span>
                            {cfg.active_approval_profile_id === p.id && <Badge tone="ok">{t("advanced.profileActive", lang)}</Badge>}
                            <Badge tone="accent">{p.approval}</Badge>
                          </div>
                          <p className="truncate font-mono text-[10.5px] text-ink3">
                            {t("advanced.profileTools", lang)}: {p.tools && p.tools.length > 0 ? p.tools.join(" ") : "*"}
                            {p.model_profile_id ? ` · ${t("advanced.profileModel", lang)}: ${p.model_profile_id}` : ""}
                          </p>
                          <div className="flex gap-2 pt-0.5">
                            <Button size="sm" variant="ghost" disabled={ruleBusy || cfg.active_approval_profile_id === p.id} onClick={() => void activateProfile(p.id)}>
                              {t("advanced.profileActivate", lang)}
                            </Button>
                            <Button size="sm" variant="ghost" disabled={ruleBusy} onClick={() => void removeProfile(p.id)}>
                              {t("common.remove", lang)}
                            </Button>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                  <div className="flex flex-col gap-2 rounded-lg border border-line bg-panel2 p-2.5">
                    <div className="grid grid-cols-2 gap-2">
                      <TextInput value={profileDraft.name} onChange={(e) => setProfileDraft((d) => ({ ...d, name: e.target.value }))} placeholder={t("advanced.profileNewNamePh", lang)} />
                      <Select value={profileDraft.approval} onChange={(e) => setProfileDraft((d) => ({ ...d, approval: e.target.value }))}>
                        <option value="suggest">suggest</option>
                        <option value="auto-edit">auto-edit</option>
                        <option value="full-auto">full-auto</option>
                        <option value="plan-only">plan-only</option>
                        <option value="approve-plan">approve-plan</option>
                        <option value="manual">manual</option>
                      </Select>
                    </div>
                    <TextInput value={profileDraft.tools} onChange={(e) => setProfileDraft((d) => ({ ...d, tools: e.target.value }))} placeholder={t("advanced.profileToolsPh", lang)} className="font-mono" />
                    <Button size="sm" variant="soft" disabled={ruleBusy || !profileDraft.name.trim()} onClick={() => void addProfile()}>
                      <IconPlus size={12} /> {t("advanced.profileCreate", lang)}
                    </Button>
                  </div>
                </section>
              )}
              <HealthSection lang={lang} />
            </div>
          )}
        </div>

        {/* 快捷键页是即时生效，不需要统一的“保存设置”按钮。 */}
        {tab !== "shortcuts" && (
          <div className="flex items-center gap-2 border-t border-line bg-panel2 px-4 py-3">
            <Button
              variant="ghost"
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
    </div>
  )
}
