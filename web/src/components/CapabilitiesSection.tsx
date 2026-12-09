import { useCallback, useEffect, useMemo, useState } from "react"
import { fetchCapabilities } from "../capabilityApi"
import type { CapabilityItem, CapabilityRegistry } from "../capabilityTypes"
import { t, type Lang, type TranslationKey } from "../i18n"
import { IconLayers, IconRefresh, IconSearch } from "./icons"
import { Badge, Button, Section, Spinner, cls } from "./ui"

const FILTERS = ["all", "tool", "skill", "mcp"] as const
type Filter = (typeof FILTERS)[number]

const FILTER_LABEL: Record<Filter, TranslationKey> = {
  all: "capabilities.all",
  tool: "capabilities.tool",
  skill: "capabilities.skill",
  mcp: "capabilities.mcp",
}

const STATUS_LABEL: Record<string, TranslationKey> = {
  ready: "capabilities.statusReady",
  connecting: "capabilities.statusConnecting",
  error: "capabilities.statusError",
  disabled: "capabilities.statusDisabled",
}

function statusTone(status: string): "ok" | "warn" | "err" | "neutral" {
  if (status === "ready") return "ok"
  if (status === "connecting") return "warn"
  if (status === "error") return "err"
  return "neutral"
}

function itemDetail(item: CapabilityItem, lang: Lang): string {
  if (item.kind === "tool") {
    return t("capabilities.parameters", lang, { n: item.config?.parameter_count ?? 0 })
  }
  if (item.kind === "mcp") {
    return t("capabilities.transportTools", lang, {
      transport: item.config?.transport ?? "stdio",
      n: item.config?.tool_count ?? 0,
    })
  }
  return t("capabilities.origin", lang, { scope: item.scope, source: item.source })
}

/** Advanced 页的只读能力视图；数据只来自 /api/capabilities，不在前端重建列表。 */
export default function CapabilitiesSection({ lang }: { lang: Lang }) {
  const [data, setData] = useState<CapabilityRegistry | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [query, setQuery] = useState("")
  const [filter, setFilter] = useState<Filter>("all")
  const [expanded, setExpanded] = useState(false)

  const load = useCallback(async () => {
    setBusy(true)
    setError("")
    try {
      setData(await fetchCapabilities())
    } catch (e) {
      setError(t("capabilities.loadFailed", lang, { msg: e instanceof Error ? e.message : String(e) }))
    } finally {
      setBusy(false)
    }
  }, [lang])

  useEffect(() => {
    void load()
  }, [load])

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase()
    return (data?.items ?? []).filter((item) => {
      if (filter !== "all" && item.kind !== filter) return false
      if (!q) return true
      return [item.name, item.summary, item.source, item.scope].some((text) => text.toLowerCase().includes(q))
    })
  }, [data, filter, query])

  const shown = expanded ? visible : visible.slice(0, 12)

  function filterCount(kind: Filter): number {
    if (!data) return 0
    return kind === "all" ? data.items.length : data.items.filter((item) => item.kind === kind).length
  }

  return (
    <div data-testid="capabilities-section">
      <Section
      title={t("capabilities.title", lang)}
      desc={t("capabilities.desc", lang)}
      action={
        <Button size="sm" variant="ghost" onClick={() => void load()} disabled={busy}>
          {busy ? <Spinner size={11} /> : <IconRefresh size={12} />}
          {t("capabilities.refresh", lang)}
        </Button>
      }
    >
      <div className="flex flex-wrap items-center gap-1.5">
        {data && (
          <span className="mr-auto text-[11px] text-ink3">
            {t("capabilities.counts", lang, {
              tools: data.counts.tool ?? 0,
              skills: data.counts.skill ?? 0,
              mcp: data.counts.mcp ?? 0,
            })}
          </span>
        )}
        {FILTERS.map((kind) => (
          <button
            key={kind}
            type="button"
            onClick={() => setFilter(kind)}
            className={cls(
              "rounded-md border px-2 py-1 text-[10.5px] font-medium transition-colors",
              filter === kind
                ? "border-accent/40 bg-accent-soft text-accent"
                : "border-line bg-panel2 text-ink3 hover:text-ink2",
            )}
          >
            {t(FILTER_LABEL[kind], lang)} {filterCount(kind)}
          </button>
        ))}
      </div>

      <label className="relative block">
        <IconSearch size={11} className="pointer-events-none absolute top-2.5 left-2.5 text-ink3" />
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder={t("capabilities.searchPh", lang)}
          aria-label={t("capabilities.searchPh", lang)}
          className="h-8 w-full rounded-lg border border-line bg-panel2 pr-2 pl-7 text-[11px] text-ink outline-none placeholder:text-ink3 focus:border-accent"
        />
      </label>

      {error && <p className="rounded-lg border border-err/30 bg-err/10 px-2.5 py-2 text-[11px] text-err">{error}</p>}
      {busy && !data && <p className="py-2 text-[11px] text-ink3">{t("common.loading", lang)}</p>}
      {!busy && data && visible.length === 0 && <p className="py-2 text-[11px] text-ink3">{t("capabilities.empty", lang)}</p>}

      <div className="flex max-h-80 flex-col gap-1 overflow-y-auto">
        {shown.map((item) => {
          const statusKey = STATUS_LABEL[item.status] ?? "capabilities.statusUnknown"
          return (
            <div key={item.id} className="rounded-lg border border-line bg-panel2/50 px-2.5 py-2">
              <div className="flex min-w-0 items-center gap-1.5">
                <IconLayers size={11} className="shrink-0 text-ink3" />
                <span className="truncate font-mono text-[11px] font-medium text-ink" title={item.name}>
                  {item.name}
                </span>
                <Badge tone={statusTone(item.status)} className="shrink-0">
                  {t(statusKey, lang)}
                </Badge>
                <span className="ml-auto shrink-0 text-[10px] text-ink3">{t(FILTER_LABEL[item.kind], lang)}</span>
              </div>
              <p className="mt-0.5 line-clamp-2 break-words text-[10.5px] leading-relaxed text-ink3">{item.summary}</p>
              <div className="mt-1 flex flex-wrap gap-x-2 gap-y-0.5 text-[10px] text-ink3">
                <span>{itemDetail(item, lang)}</span>
                {item.error && <span className="text-err">{item.error.message}</span>}
              </div>
            </div>
          )
        })}
      </div>
      {visible.length > 12 && (
        <Button size="sm" variant="ghost" onClick={() => setExpanded((value) => !value)}>
          {expanded
            ? t("capabilities.showLess", lang)
            : t("capabilities.showAll", lang, { n: visible.length })}
        </Button>
      )}
      {data && (
        <p className="text-[10px] text-ink3">
          {t("capabilities.generatedAt", lang, { time: data.generated_at })}
        </p>
      )}
      </Section>
    </div>
  )
}
