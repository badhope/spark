import { useCallback, useEffect, useState } from "react"
import type { FullConfig, ModelCapabilities, ModelProfile, ReasoningLevel, Status } from "../types"
import {
  activateModelProfile,
  deleteModelProfile,
  fetchConfig,
  fetchProviderPresets,
  listModelProfiles,
  saveModelProfile,
  testModelProfile,
} from "../api"
import type { ProviderPreset } from "../api"
import { Badge, Button, Field, Select, Spinner, TextArea, TextInput, cls } from "./ui"
import { IconChevronDown, IconKey, IconLayers, IconPlus, IconStethoscope, IconTrash, IconX } from "./icons"
import { t } from "../i18n"
import { PROVIDER_LABELS, providerLabel } from "../providerOptions"
import { useUiStore } from "../store/uiStore"

type Lang = "zh" | "en"
type Notice = { kind: "ok" | "err" | "info"; text: string }
type ProbeState = { ok: boolean; latency_ms?: number; error?: string }

const DEFAULT_CAPS: ModelCapabilities = {
  reasoning_levels: ["low", "medium", "high"],
  default_reasoning: "medium",
  native_tools: true,
  structured_output: "json",
  context_window: null,
}
function defaultCapsFor(provider: string): ModelCapabilities {
  if (provider === "llama_cpp") {
    return { ...DEFAULT_CAPS, reasoning_levels: [], native_tools: false }
  }
  if (provider === "mock") {
    return { ...DEFAULT_CAPS, reasoning_levels: [] }
  }
  return DEFAULT_CAPS
}
const REASONING_LEVELS: ReasoningLevel[] = ["low", "medium", "high"]
const STRUCTURED_BADGE = {
  json: "model.profileStructured_json",
  json_schema: "model.profileStructured_json_schema",
  tool: "model.profileStructured_tool",
  none: "model.profileStructured_none",
} as const

interface ProfileDraft {
  id?: string
  name: string
  provider: string
  base_url: string
  model: string
  api_key: string
  api_key_env: string
  api_keys: string
  api_keys_count: number
  fallback_models: string
  small_model: string
  capabilities?: ModelCapabilities
  advanced: boolean
}

interface Props {
  lang: Lang
  /** Block profile activation while the current model form has unsaved edits. */
  hasUnsavedChanges: boolean
  /** Called after a profile is activated, with the fresh server config. */
  onActivated: (status: Status, config: FullConfig) => void
}

function emptyDraft(): ProfileDraft {
  return {
    name: "",
    provider: "openai_compat",
    base_url: "",
    model: "",
    api_key: "",
    api_key_env: "",
    api_keys: "",
    api_keys_count: 0,
    fallback_models: "",
    small_model: "",
    advanced: false,
  }
}

function draftFromProfile(profile: ModelProfile): ProfileDraft {
  return {
    id: profile.id,
    name: profile.name || profile.model,
    provider: profile.provider,
    base_url: profile.base_url,
    model: profile.model,
    api_key: "",
    api_key_env: profile.api_key_env || "",
    api_keys: "",
    api_keys_count: profile.api_keys_count || 0,
    fallback_models: (profile.fallback_models || []).join(", "),
    small_model: profile.small_model || "",
    capabilities: profile.capabilities,
    advanced: Boolean(profile.api_key_env || profile.api_keys_count || profile.fallback_models?.length || profile.small_model),
  }
}

function splitLines(raw: string): string[] {
  return raw.split(/\r?\n/).map((item) => item.trim()).filter(Boolean)
}

function splitCommas(raw: string): string[] {
  return raw.split(",").map((item) => item.trim()).filter(Boolean)
}

function ProfileEditor({
  draft,
  lang,
  saving,
  presets,
  providers,
  onChange,
  onCancel,
  onSave,
}: {
  draft: ProfileDraft
  lang: Lang
  saving: boolean
  presets: ProviderPreset[]
  providers: string[]
  onChange: (patch: Partial<ProfileDraft>) => void
  onCancel: () => void
  onSave: () => void
}) {
  const caps = draft.capabilities ?? defaultCapsFor(draft.provider)
  const updateCaps = (patch: Partial<ModelCapabilities>) =>
    onChange({ capabilities: { ...caps, ...patch } })
  const reasoningText = caps.reasoning_levels.join(", ")
  const setReasoningText = (raw: string) => {
    const levels = raw
      .split(",")
      .map((item) => item.trim())
      .filter((item): item is ReasoningLevel => REASONING_LEVELS.includes(item as ReasoningLevel))
    updateCaps({
      reasoning_levels: levels,
      default_reasoning: levels.includes(caps.default_reasoning)
        ? caps.default_reasoning
        : levels[0] ?? "medium",
    })
  }
  return (
    <div className="rounded-xl border border-accent/30 bg-panel p-3" data-testid="model-profile-editor">
      <div className="flex items-center justify-between gap-2">
        <p className="text-[12.5px] font-semibold text-ink">
          {draft.id ? t("model.profileEditTitle", lang) : t("model.profileNewTitle", lang)}
        </p>
        <Button size="sm" variant="ghost" onClick={onCancel} aria-label={t("common.cancel", lang)}>
          <IconX size={13} />
        </Button>
      </div>
      {presets.length > 0 && (
        <div className="mt-2.5">
          <p className="text-[10.5px] text-ink3">{t("model.presetHint", lang)}</p>
          <div className="mt-1.5 -mx-1 flex gap-1.5 overflow-x-auto px-1 pb-1" data-testid="model-preset-row">
            {presets.map((preset) => {
              const label = lang === "en" ? preset.label_en || preset.label : preset.label
              const active = draft.base_url.trim() === preset.base_url
              return (
                <button
                  key={preset.id}
                  type="button"
                  title={preset.note || preset.base_url}
                  data-testid={`model-preset-${preset.id}`}
                  onClick={() =>
                    onChange({
                      provider: preset.provider,
                      base_url: preset.base_url,
                      model: preset.model,
                      name: draft.name.trim() ? draft.name : label,
                      api_key_env: draft.api_key_env || preset.api_key_env,
                    })
                  }
                  className={cls(
                    "shrink-0 whitespace-nowrap rounded-full border px-2.5 py-1 text-[10.5px] transition-colors",
                    active
                      ? "border-accent/60 bg-accent/10 text-ink"
                      : "border-line bg-panel2/40 text-ink2 hover:border-accent/40 hover:text-ink",
                  )}
                >
                  {label}
                </button>
              )
            })}
          </div>
        </div>
      )}
      <div className="mt-2.5 grid gap-2.5 sm:grid-cols-2">
        <Field label={t("model.profileName", lang)}>
          <TextInput value={draft.name} onChange={(e) => onChange({ name: e.target.value })} placeholder={t("model.profileNamePh", lang)} />
        </Field>
        <Field label={t("model.provider", lang)}>
          <Select value={draft.provider} onChange={(e) => onChange({ provider: e.target.value })}>
            {providers.map((value) => (
              <option key={value} value={value}>{providerLabel(value, lang)}</option>
            ))}
          </Select>
        </Field>
        <Field label={t("model.baseUrl", lang)} hint={t("model.profileBaseHint", lang)}>
          <TextInput value={draft.base_url} onChange={(e) => onChange({ base_url: e.target.value })} placeholder={t("model.baseUrlPh", lang)} />
        </Field>
        <Field label={t("model.model", lang)}>
          <TextInput value={draft.model} onChange={(e) => onChange({ model: e.target.value })} placeholder={t("model.modelPh", lang)} className="font-mono" />
        </Field>
        <div className="sm:col-span-2">
          <Field label={t("model.apiKey", lang)} hint={t("model.profileApiKeyHint", lang)}>
            <TextInput
              type="password"
              autoComplete="off"
              value={draft.api_key}
              onChange={(e) => onChange({ api_key: e.target.value })}
              placeholder={t("model.profileApiKeyPh", lang)}
            />
          </Field>
        </div>
        <div className="sm:col-span-2">
          <button
            type="button"
            data-testid="model-profile-advanced-toggle"
            aria-expanded={draft.advanced}
            onClick={() => onChange({ advanced: !draft.advanced })}
            className="flex w-full items-center justify-between gap-2 rounded-lg border border-line bg-panel2/40 px-3 py-2 text-left"
          >
            <span className="text-[11.5px] font-medium text-ink2">{t("model.profileAdvanced", lang)}</span>
            <span className="flex items-center gap-1 text-[10.5px] text-ink3">
              {t("model.profileAdvancedHint", lang)}
              <IconChevronDown size={12} className={cls("transition-transform", draft.advanced && "rotate-180")} />
            </span>
          </button>
          {draft.advanced && (
            <div className="mt-2.5 grid gap-2.5 sm:grid-cols-2">
              <Field label={t("model.apiKeyEnv", lang)} hint={t("model.profileApiKeyEnvHint", lang)}>
                <TextInput value={draft.api_key_env} onChange={(e) => onChange({ api_key_env: e.target.value })} placeholder="SPARK_API_KEY" className="font-mono" />
              </Field>
              <Field label={t("model.smallModel", lang)} hint={t("model.profileSmallHint", lang)}>
                <TextInput value={draft.small_model} onChange={(e) => onChange({ small_model: e.target.value })} placeholder={t("model.smallPh", lang)} className="font-mono" />
              </Field>
              <div className="sm:col-span-2">
                <Field
                  label={t("model.profileApiKeys", lang)}
                  hint={draft.id ? t("model.profileApiKeysHint", lang, { count: draft.api_keys_count }) : t("model.profileApiKeysNewHint", lang)}
                >
                  <TextArea rows={3} value={draft.api_keys} onChange={(e) => onChange({ api_keys: e.target.value })} placeholder={t("model.profileApiKeysPh", lang)} className="font-mono" />
                </Field>
              </div>
              <div className="sm:col-span-2">
                <Field label={t("model.fallbackModels", lang)} hint={t("model.profileFallbackHint", lang)}>
                  <TextInput value={draft.fallback_models} onChange={(e) => onChange({ fallback_models: e.target.value })} placeholder={t("model.fallbackPh", lang)} className="font-mono" />
                </Field>
              </div>
              <Field label={t("model.profileReasoningLevels", lang)} hint={t("model.profileReasoningLevelsHint", lang)}>
                <TextInput value={reasoningText} onChange={(e) => setReasoningText(e.target.value)} placeholder="low, medium, high" className="font-mono" />
              </Field>
              <Field label={t("model.profileDefaultReasoning", lang)} hint={t("model.profileDefaultReasoningHint", lang)}>
                <Select value={caps.default_reasoning} disabled={caps.reasoning_levels.length === 0} onChange={(e) => updateCaps({ default_reasoning: e.target.value as ReasoningLevel })}>
                  {caps.reasoning_levels.length === 0 && <option value="medium">{t("model.profileReasoningOff", lang)}</option>}
                  {caps.reasoning_levels.map((level) => (
                    <option key={level} value={level}>{level}</option>
                  ))}
                </Select>
              </Field>
              <Field label={t("model.profileTools", lang)} hint={t("model.profileToolsHint", lang)}>
                <Select value={caps.native_tools ? "native" : "none"} onChange={(e) => updateCaps({ native_tools: e.target.value === "native" })}>
                  <option value="native">{t("model.profileToolsNative", lang)}</option>
                  <option value="none">{t("model.profileToolsNone", lang)}</option>
                </Select>
              </Field>
              <Field label={t("model.profileStructured", lang)} hint={t("model.profileStructuredHint", lang)}>
                <Select
                  value={caps.structured_output}
                  onChange={(e) => updateCaps({ structured_output: e.target.value as ModelCapabilities["structured_output"] })}
                >
                  <option value="json">{t("model.profileStructuredJson", lang)}</option>
                  <option value="json_schema">{t("model.profileStructuredJsonSchema", lang)}</option>
                  <option value="tool">{t("model.profileStructuredTool", lang)}</option>
                  <option value="none">{t("model.profileStructuredNone", lang)}</option>
                </Select>
              </Field>
              <Field label={t("model.profileContextWindow", lang)} hint={t("model.profileContextWindowHint", lang)}>
                <TextInput
                  type="number"
                  value={caps.context_window ?? ""}
                  onChange={(e) => updateCaps({ context_window: e.target.value ? Number(e.target.value) : null })}
                  placeholder="32768"
                  className="font-mono"
                />
              </Field>
            </div>
          )}
        </div>
      </div>
      <div className="mt-3 flex items-center justify-end gap-2">
        <Button size="sm" variant="ghost" onClick={onCancel}>{t("common.cancel", lang)}</Button>
        <Button size="sm" variant="primary" onClick={onSave} disabled={saving || !draft.name.trim() || !draft.model.trim()}>
          {saving ? <Spinner size={11} /> : null}
          {saving ? t("model.profileSaving", lang) : t("model.profileSave", lang)}
        </Button>
      </div>
    </div>
  )
}

export default function ModelProfilesSection({ lang, hasUnsavedChanges, onActivated }: Props) {
  const [profiles, setProfiles] = useState<ModelProfile[]>([])
  const [loading, setLoading] = useState(true)
  // 档案是切换模型的实际入口，默认展开，避免“改了没反应”的错觉
  const [open, setOpen] = useState(true)
  const [busy, setBusy] = useState("")
  const [notice, setNotice] = useState<Notice | null>(null)
  const [probes, setProbes] = useState<Record<string, ProbeState>>({})
  const [draft, setDraft] = useState<ProfileDraft | null>(null)
  const [presets, setPresets] = useState<ProviderPreset[]>([])
  const [providerNames, setProviderNames] = useState<string[]>(() => Object.keys(PROVIDER_LABELS))
  const requestConfirm = useUiStore((state) => state.requestConfirm)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const data = await listModelProfiles()
      setProfiles(data.profiles)
    } catch (error) {
      setNotice({ kind: "err", text: t("settings.loadFailed", lang, { msg: error instanceof Error ? error.message : String(error) }) })
    } finally {
      setLoading(false)
    }
  }, [lang])

  useEffect(() => {
    void load()
  }, [load])

  // 预设来自后端 /api/providers/presets；失败就安静降级为纯手填，不阻塞档案页。
  useEffect(() => {
    let alive = true
    void fetchProviderPresets()
      .then((data) => {
        if (!alive) return
        setPresets(data.presets || [])
        if (data.providers?.length) setProviderNames(data.providers)
      })
      .catch(() => undefined)
    return () => {
      alive = false
    }
  }, [])

  function openNew() {
    setDraft(emptyDraft())
    setOpen(true)
    setNotice(null)
  }

  function openEdit(profile: ModelProfile) {
    setDraft(draftFromProfile(profile))
    setOpen(true)
    setNotice(null)
  }

  function patchDraft(patch: Partial<ProfileDraft>) {
    setDraft((current) => (current ? { ...current, ...patch } : current))
  }

  async function handleSave() {
    if (!draft) return
    setBusy("save")
    setNotice(null)
    try {
      const apiKeys = splitLines(draft.api_keys)
      await saveModelProfile({
        ...(draft.id ? { id: draft.id } : {}),
        name: draft.name.trim(),
        provider: draft.provider,
        base_url: draft.base_url.trim(),
        model: draft.model.trim(),
        api_key: draft.api_key.trim(),
        api_key_env: draft.api_key_env.trim(),
        fallback_models: splitCommas(draft.fallback_models),
        small_model: draft.small_model.trim(),
        ...(draft.capabilities ? { capabilities: draft.capabilities } : {}),
        ...(apiKeys.length > 0 ? { api_keys: apiKeys } : {}),
      })
      setDraft(null)
      setNotice({ kind: "ok", text: t("model.profileSaved", lang) })
      await load()
    } catch (error) {
      setNotice({ kind: "err", text: error instanceof Error ? error.message : String(error) })
    } finally {
      setBusy("")
    }
  }

  async function activateProfile(profile: ModelProfile) {
    setBusy(`activate:${profile.id}`)
    setNotice(null)
    try {
      const { status } = await activateModelProfile(profile.id)
      const config = await fetchConfig()
      onActivated(status, config)
      setNotice({ kind: "ok", text: t("model.profileActivated", lang, { name: profile.name || profile.model }) })
      await load()
    } catch (error) {
      setNotice({ kind: "err", text: error instanceof Error ? error.message : String(error) })
    } finally {
      setBusy("")
    }
  }

  function handleActivate(profile: ModelProfile) {
    if (!hasUnsavedChanges) {
      void activateProfile(profile)
      return
    }
    // A profile card is an explicit switch target.  The old code only showed
    // "save or cancel first", but the direct model form has no cancel action,
    // which left the user unable to switch at all.  Confirm the discard
    // instead of dead-ending the click.
    requestConfirm({
      title: t("model.profileSwitchTitle", lang),
      message: t("model.profileSwitchMessage", lang, { name: profile.name || profile.model }),
      confirmLabel: t("model.profileActivate", lang),
      onConfirm: () => void activateProfile(profile),
    })
  }

  function handleDelete(profile: ModelProfile) {
    requestConfirm({
      title: t("model.profileDelete", lang),
      message: t("model.profileConfirmDelete", lang, { name: profile.name || profile.model }),
      confirmLabel: t("common.delete", lang),
      danger: true,
      onConfirm: () => {
        void (async () => {
          setBusy(`delete:${profile.id}`)
          setNotice(null)
          try {
            await deleteModelProfile(profile.id)
            if (draft?.id === profile.id) setDraft(null)
            setNotice({ kind: "ok", text: t("model.profileDeleted", lang) })
            await load()
          } catch (error) {
            setNotice({ kind: "err", text: error instanceof Error ? error.message : String(error) })
          } finally {
            setBusy("")
          }
        })()
      },
    })
  }

  async function handleTest(profile: ModelProfile) {
    setBusy(`test:${profile.id}`)
    setNotice(null)
    try {
      const result = await testModelProfile(profile.id, 1)
      setProbes((current) => ({ ...current, [profile.id]: result }))
    } catch (error) {
      setProbes((current) => ({
        ...current,
        [profile.id]: { ok: false, error: error instanceof Error ? error.message : String(error) },
      }))
    } finally {
      setBusy("")
    }
  }

  const active = profiles.find((profile) => profile.active)

  return (
    <section className="overflow-hidden rounded-xl border border-line bg-panel" data-testid="model-profiles">
      <button
        type="button"
        data-testid="model-profiles-toggle"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
        className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left"
      >
        <span className="flex min-w-0 items-center gap-2">
          <IconLayers size={15} className="text-accent" />
          <span className="text-sm font-semibold text-ink">{t("model.profiles", lang)}</span>
          <Badge tone="neutral">{profiles.length}</Badge>
          {active && <span className="truncate text-[10.5px] text-ink3">{active.name || active.model}</span>}
        </span>
        <span className="flex shrink-0 items-center gap-1 text-[10.5px] text-ink3">
          <span className="hidden sm:inline">{t("model.profilesHint", lang)}</span>
          <IconChevronDown size={12} className={cls("transition-transform", open && "rotate-180")} />
        </span>
      </button>
      {open && (
        <div className="border-t border-line px-3 pb-3 pt-3">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <p className="text-[10.5px] leading-relaxed text-ink3">{t("model.profilesDesc", lang)}</p>
            <Button size="sm" variant="soft" onClick={openNew} data-testid="model-profile-add">
              <IconPlus size={12} />
              {t("model.profileAdd", lang)}
            </Button>
          </div>
          {notice && (
            <div className={cls(
              "mt-2 rounded-lg border px-3 py-2 text-[11px] leading-relaxed",
              notice.kind === "ok" ? "border-ok/40 bg-ok/8 text-ok" : notice.kind === "err" ? "border-err/40 bg-err/8 text-err" : "border-line bg-panel2/40 text-ink3",
            )}>
              {notice.text}
            </div>
          )}
          {draft && (
            <div className="mt-2">
              <ProfileEditor
                draft={draft}
                lang={lang}
                saving={busy === "save"}
                presets={presets}
                providers={providerNames}
                onChange={patchDraft}
                onCancel={() => setDraft(null)}
                onSave={() => void handleSave()}
              />
            </div>
          )}
          {loading ? (
            <div className="mt-3 flex items-center gap-2 text-[11px] text-ink3"><Spinner size={12} />{t("model.profilesLoading", lang)}</div>
          ) : profiles.length === 0 ? (
            <div className="mt-3 rounded-lg border border-dashed border-line bg-panel2/30 px-3 py-4 text-center">
              <p className="text-[12px] font-medium text-ink2">{t("model.profileEmpty", lang)}</p>
              <p className="mt-1 text-[10.5px] text-ink3">{t("model.profileEmptyHint", lang)}</p>
            </div>
          ) : (
            <div className="mt-2 flex flex-col gap-2">
              {profiles.map((profile) => {
                const probe = probes[profile.id]
                const testing = busy === `test:${profile.id}`
                const activating = busy === `activate:${profile.id}`
                const deleting = busy === `delete:${profile.id}`
                return (
                  <div
                    key={profile.id}
                    data-testid={`model-profile-${profile.id}`}
                    className={cls(
                      "rounded-xl border p-3",
                      profile.active ? "border-ok/40 bg-ok/5" : "border-line bg-panel2/30",
                    )}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="truncate text-[13px] font-semibold text-ink">{profile.name || profile.model}</span>
                          {profile.active && <Badge tone="ok">{t("model.profileCurrent", lang)}</Badge>}
                          {!profile.testable && <Badge tone="warn">{t("model.profileUnsupported", lang)}</Badge>}
                        </div>
                        <p className="mt-0.5 truncate text-[10.5px] text-ink3">
                          {providerLabel(profile.provider, lang)} · <span className="font-mono">{profile.model}</span>
                        </p>
                      </div>
                      {!profile.active && (
                        <Button size="sm" variant="outline" className="shrink-0 whitespace-nowrap" onClick={() => void handleActivate(profile)} disabled={Boolean(busy)}>
                          {activating ? <Spinner size={11} /> : null}
                          {t("model.profileActivate", lang)}
                        </Button>
                      )}
                    </div>
                    <p className="mt-1 truncate font-mono text-[10px] text-ink3">{profile.base_url || "—"}</p>
                    <div className="mt-1.5 flex flex-wrap gap-1.5">
                      {profile.has_api_key ? (
                        <Badge tone="neutral"><IconKey size={10} />{t("model.profileKeySaved", lang)}</Badge>
                      ) : (
                        <Badge tone="warn">{t("model.profileNoKey", lang)}</Badge>
                      )}
                      {(profile.api_keys_count ?? 0) > 0 && <Badge tone="neutral">{t("model.profileKeyCount", lang, { count: profile.api_keys_count ?? 0 })}</Badge>}
                      {profile.api_key_env && <Badge tone="neutral">ENV {profile.api_key_env}</Badge>}
                      {(profile.fallback_models?.length ?? 0) > 0 && <Badge tone="neutral">{t("model.profileFallbackCount", lang, { count: profile.fallback_models?.length ?? 0 })}</Badge>}
                      {profile.capabilities && (
                        <>
                          <Badge tone={profile.capabilities.native_tools ? "neutral" : "warn"}>
                            {profile.capabilities.native_tools ? t("model.profileToolsNative", lang) : t("model.profileToolsNone", lang)}
                          </Badge>
                          <Badge tone={profile.capabilities.reasoning_levels.length > 0 ? "neutral" : "warn"}>
                            {profile.capabilities.reasoning_levels.length > 0
                              ? t("model.profileReasoningBadge", lang, { levels: profile.capabilities.reasoning_levels.join("/") })
                              : t("model.profileReasoningOff", lang)}
                          </Badge>
                          <Badge tone="neutral">
                            {t(STRUCTURED_BADGE[profile.capabilities.structured_output], lang)}
                          </Badge>
                          {profile.capabilities.context_window ? (
                            <Badge tone="neutral">{t("model.profileContextBadge", lang, { value: `${Math.round(profile.capabilities.context_window / 1024)}k` })}</Badge>
                          ) : null}
                        </>
                      )}
                    </div>
                    {probe && (
                      <div className={cls(
                        "mt-2 rounded-lg border px-2.5 py-1.5 text-[10.5px] leading-relaxed",
                        probe.ok ? "border-ok/40 bg-ok/8 text-ok" : "border-err/40 bg-err/8 text-err",
                      )}>
                        {probe.ok ? t("model.profileTestOk", lang, { latency: probe.latency_ms ?? 0 }) : t("model.profileTestFail", lang, { error: probe.error || "" })}
                      </div>
                    )}
                    <div className="mt-2 flex flex-wrap items-center gap-1">
                      {profile.testable && (
                        <Button size="sm" variant="ghost" onClick={() => void handleTest(profile)} disabled={Boolean(busy)}>
                          {testing ? <Spinner size={11} /> : <IconStethoscope size={12} />}
                          {testing ? t("model.profileTesting", lang) : t("model.profileTest", lang)}
                        </Button>
                      )}
                      <Button size="sm" variant="ghost" onClick={() => openEdit(profile)} disabled={Boolean(busy)}>
                        {t("model.profileEdit", lang)}
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => handleDelete(profile)} disabled={Boolean(busy)} className="text-err hover:bg-err/10">
                        {deleting ? <Spinner size={11} /> : <IconTrash size={12} />}
                        {t("model.profileDelete", lang)}
                      </Button>
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </div>
      )}
    </section>
  )
}
