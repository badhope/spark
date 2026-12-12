import { memo, useEffect, useState } from "react"
import { Badge, Button, IconButton, cls } from "./ui"
import { IconSettings, IconX } from "./icons"
import { useSessionStore } from "../store/sessionStore"
import { useUiStore } from "../store/uiStore"
import { t } from "../i18n"

const KIND_KEYS = {
  system: "context.kind.system",
  project: "context.kind.project",
  memory: "context.kind.memory",
  summary: "context.kind.summary",
  rehydrate: "context.kind.rehydrate",
  history: "context.kind.history",
  current: "context.kind.current",
  tools: "context.kind.tools",
  runtime: "context.kind.runtime",
} as const

function kindLabel(kind: string, lang: "zh" | "en"): string {
  const key = KIND_KEYS[kind as keyof typeof KIND_KEYS]
  return key ? t(key, lang) : kind
}

function fmtTokens(n: number): string {
  if (!Number.isFinite(n)) return "0"
  if (Math.abs(n) >= 1000) return `${(n / 1000).toFixed(n >= 10000 ? 0 : 1)}k`
  return `${Math.round(n)}`
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-[8px] border border-line bg-panel2/60 px-2.5 py-2">
      <div className="text-[10.5px] text-ink3">{label}</div>
      <div className="mt-0.5 font-mono text-[12px] tabular-nums text-ink">{value}</div>
    </div>
  )
}

/** 上下文用量环（顶部）；点击打开本轮请求的预算与分段明细。 */
export const ContextMeter = memo(function ContextMeter({ compact = false }: { compact?: boolean }) {
  const context = useSessionStore((s) => s.status?.context)
  const show = useSessionStore((s) => s.status?.display?.show_context ?? true)
  const lang = useUiStore((s) => s.lang)
  const openSettingsAt = useUiStore((s) => s.openSettingsAt)
  const [open, setOpen] = useState(false)

  useEffect(() => {
    if (!open) return
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false)
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [open])

  if (!show || !context) return null

  const { used, limit, percent } = context
  const pct = Math.min(100, Math.max(0, Math.round(percent ?? (limit ? (used / limit) * 100 : 0))))
  const danger = pct >= 85
  const warn = pct >= 60 && pct < 85
  const total = Math.max(1, used)
  const segments = context.segments ?? []
  const toolCount = context.tool_count
  const toolTotal = context.tool_total
  const toolsBudgeted =
    typeof toolCount === "number" && typeof toolTotal === "number" && toolCount < toolTotal
  const toolsValue =
    typeof toolCount === "number" && typeof toolTotal === "number"
      ? `${toolCount}/${toolTotal} · ${fmtTokens(context.tool_tokens ?? 0)}`
      : fmtTokens(context.tool_tokens ?? 0)
  const budgetRows = [
    [t("context.window", lang), fmtTokens(context.window ?? limit)],
    [t("context.usable", lang), fmtTokens(context.usable ?? limit)],
    [t("context.reserve", lang), fmtTokens(context.output_reserve ?? 0)],
    [t("context.toolSchema", lang), toolsValue],
    [t("context.compactAt", lang), fmtTokens(context.compact_at ?? limit)],
  ] as const

  const R = 8.5
  const C = 2 * Math.PI * R
  const title = t("context.meterTitle", lang, {
    used: Math.round(used / 1000),
    limit: Math.round(limit / 1000),
    percent: pct,
  })

  return (
    <>
      <button
        type="button"
        data-testid="context-meter"
        onClick={() => setOpen(true)}
        title={title}
        aria-label={title}
        aria-haspopup="dialog"
        aria-expanded={open}
        className={cls(
          "group flex items-center gap-1.5 rounded-full py-1 transition-colors hover:bg-hover",
          compact ? "px-0.5" : "px-1.5",
        )}
      >
        <span className="relative flex h-5.5 w-5.5 items-center justify-center">
          <svg width="22" height="22" viewBox="0 0 24 24" className="-rotate-90">
            <circle cx="12" cy="12" r={R} fill="none" stroke="var(--line2)" strokeWidth="2.5" />
            <circle
              cx="12"
              cy="12"
              r={R}
              fill="none"
              stroke={danger ? "var(--err)" : warn ? "var(--warn)" : "var(--accent)"}
              strokeWidth="2.5"
              strokeLinecap="round"
              strokeDasharray={C}
              strokeDashoffset={C * (1 - pct / 100)}
              className="transition-[stroke-dashoffset] duration-500"
            />
          </svg>
        </span>
        <span className={cls("font-mono tabular-nums", compact ? "text-[10px]" : "text-[11px]", danger ? "text-err" : warn ? "text-warn" : "text-ink2")}>
          {pct}%
        </span>
      </button>

      {open && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4 backdrop-blur-[2px]"
          onClick={() => setOpen(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label={t("context.detailTitle", lang)}
            data-testid="context-detail"
            className="surface anim-fade-up max-h-[86vh] w-full max-w-md overflow-y-auto p-4"
            onClick={(event) => event.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <h3 className="text-[14px] font-semibold text-ink">{t("context.detailTitle", lang)}</h3>
                  {context.overflow && <Badge tone="err">{t("context.overflow", lang)}</Badge>}
                </div>
                <p className="mt-1 text-[11.5px] leading-relaxed text-ink3">{t("context.detailDesc", lang)}</p>
              </div>
              <IconButton onClick={() => setOpen(false)} aria-label={t("common.close", lang)}>
                <IconX size={15} />
              </IconButton>
            </div>

            <div className="mt-3 flex items-baseline justify-between gap-2">
              <span className="font-mono text-[18px] font-semibold tabular-nums text-ink">{pct}%</span>
              <span className="text-[11px] text-ink3">
                {t("context.usedOf", lang, { used: fmtTokens(used), limit: fmtTokens(limit), percent: pct })}
              </span>
            </div>
            <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-panel2">
              <div
                className={cls("h-full rounded-full transition-[width] duration-500", danger ? "bg-err" : warn ? "bg-warn" : "bg-accent")}
                style={{ width: `${pct}%` }}
              />
            </div>

            <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-3">
              {budgetRows.map(([label, value]) => (
                <Stat key={label} label={label} value={value} />
              ))}
            </div>
            {toolsBudgeted && (
              <p className="mt-2 text-[10.5px] leading-relaxed text-ink3">
                {t("context.toolBudgeted", lang, { exposed: toolCount, total: toolTotal })}
              </p>
            )}

            <div className="mt-4">
              <h4 className="mb-1.5 text-[12px] font-medium text-ink2">{t("context.segments", lang)}</h4>
              {segments.length === 0 ? (
                <p className="text-[11.5px] text-ink3">{t("context.empty", lang)}</p>
              ) : (
                <div className="flex flex-col gap-1.5">
                  {segments.map((segment) => {
                    const share = Math.min(100, Math.max(0, (segment.tokens / total) * 100))
                    return (
                      <div key={segment.kind} className="grid grid-cols-[72px_1fr_auto] items-center gap-2">
                        <span className="truncate text-[11.5px] text-ink2">{kindLabel(segment.kind, lang)}</span>
                        <div className="h-1 overflow-hidden rounded-full bg-panel2">
                          <div className="h-full rounded-full bg-accent/70" style={{ width: `${share}%` }} />
                        </div>
                        <span className="font-mono text-[10.5px] tabular-nums text-ink3">{fmtTokens(segment.tokens)}</span>
                      </div>
                    )
                  })}
                </div>
              )}
            </div>

            {context.dropped && context.dropped.length > 0 && (
              <div className="mt-4">
                <h4 className="mb-1.5 text-[12px] font-medium text-ink2">{t("context.dropped", lang)}</h4>
                <div className="flex flex-wrap gap-1.5">
                  {context.dropped.map((item) => (
                    <span key={item} className="rounded-[6px] bg-panel2 px-1.5 py-1 text-[10.5px] text-ink3">
                      {item}
                    </span>
                  ))}
                </div>
              </div>
            )}

            <div className="mt-4 flex justify-end">
              <Button
                variant="soft"
                size="sm"
                onClick={() => {
                  setOpen(false)
                  openSettingsAt("advanced")
                }}
              >
                <IconSettings size={13} />
                {t("context.settings", lang)}
              </Button>
            </div>
          </div>
        </div>
      )}
    </>
  )
})
