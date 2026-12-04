import { useEffect, useState } from "react"
import type { ModelProfile, Status } from "../types"
import { activateModelProfile, fetchStatus, listModelProfiles } from "../api"
import { Badge, Button, Spinner, cls } from "./ui"
import { IconChevronDown, IconClock, IconKey, IconLayers } from "./icons"
import { t } from "../i18n"
import { useSessionStore } from "../store/sessionStore"

type Lang = "zh" | "en"
type Notice = { kind: "ok" | "err"; text: string }

function shortId(id: string): string {
  return id ? id.slice(0, 8) : ""
}

function fmtLatency(ms?: number): string {
  return ms && ms > 0 ? `${Math.round(ms)}ms` : "—"
}

export default function ModelRuntimeCard({ lang }: { lang: Lang }) {
  const status = useSessionStore((s) => s.status)
  const setStatus = useSessionStore((s) => s.setStatus)
  const [probed, setProbed] = useState<Status | null>(null)
  const [profiles, setProfiles] = useState<ModelProfile[]>([])
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState<Notice | null>(null)

  useEffect(() => {
    if (!status) {
      fetchStatus().then(setProbed).catch(() => undefined)
    }
  }, [status])

  useEffect(() => {
    listModelProfiles()
      .then((r) => setProfiles(r.profiles || []))
      .catch(() => undefined)
  }, [])

  const effective = status || probed
  const runtime = effective?.model_runtime
  if (!runtime) {
    return (
      <section className="flex items-center gap-2 rounded-xl border border-line bg-panel px-4 py-3 text-[11px] text-ink3">
        <Spinner size={12} /> {t("model.runtime", lang)}…
      </section>
    )
  }

  const receipt = runtime.last_call || runtime.last_call_persisted || {}
  const actual = receipt.actual_model || receipt.model || runtime.actual_model || runtime.configured_model
  const fallbackFrom = receipt.fallback_from || runtime.fallback_from || ""
  const latency = Number(receipt.latency_ms || 0)
  const receiptTokens = Number(receipt.total_tokens || 0)
  const receiptCost = typeof receipt.cost_usd === "number" ? receipt.cost_usd : null
  const profileName =
    runtime.profile_name ||
    profiles.find((p) => p.id === runtime.profile_id)?.name ||
    shortId(runtime.profile_id) ||
    "—"
  const sessionName =
    runtime.session_profile_name ||
    profiles.find((p) => p.id === runtime.session_profile_id)?.name ||
    shortId(runtime.session_profile_id) ||
    t("model.runtimeUnbound", lang)
  const byProfile = effective?.session_cost?.by_profile || []
  const nameFor = (id: string) => {
    if (!id || id === "unknown") return t("model.runtimeUnknown", lang)
    return profiles.find((p) => p.id === id)?.name || shortId(id)
  }
  const hasReceipt = Boolean(receipt.actual_model || receipt.model || receipt.total_tokens)

  async function restoreBinding() {
    if (!runtime?.session_profile_id) return
    setBusy(true)
    setNotice(null)
    try {
      const res = await activateModelProfile(runtime.session_profile_id)
      setProbed(res.status)
      setStatus(res.status)
      setNotice({ kind: "ok", text: t("model.runtimeApplyBinding", lang) })
    } catch (err) {
      setNotice({ kind: "err", text: (err as Error).message })
    } finally {
      setBusy(false)
    }
  }

  return (
    <section
      data-testid="model-runtime-card"
      className={cls(
        "overflow-hidden rounded-xl border bg-panel",
        fallbackFrom ? "border-warn/35" : "border-line",
      )}
    >
      <button
        type="button"
        data-testid="model-runtime-toggle"
        aria-expanded={open}
        title={t("model.runtimeHint", lang)}
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center gap-2 px-3 py-2.5 text-left"
      >
        <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-accent-soft text-accent">
          <IconClock size={13} />
        </span>
        <span className="min-w-0 flex-1">
          <span className="flex flex-wrap items-center gap-1.5">
            <span className="text-[12px] font-semibold text-ink">{t("model.runtime", lang)}</span>
            <Badge tone={fallbackFrom ? "warn" : "ok"}>
              {fallbackFrom
                ? t("model.receiptFallback", lang, { from: fallbackFrom })
                : t("model.receiptNoFallback", lang)}
            </Badge>
            <span className="max-w-[42%] truncate font-mono text-[10.5px] text-ink3">{actual}</span>
          </span>
          <span className="mt-0.5 block truncate text-[10.5px] text-ink3">
            {profileName} · {hasReceipt ? `${fmtLatency(latency)} · ${receiptTokens} ${t("model.runtimeTokens", lang)}` : t("model.runtimeNoCalls", lang)}
            {receiptCost != null ? ` · ${t("model.receiptCost", lang, { cost: receiptCost.toFixed(4) })}` : ""}
          </span>
        </span>
        <span className="flex shrink-0 items-center gap-1 text-[10px] text-ink3">
          {t("model.runtimeExpand", lang)}
          <IconChevronDown size={12} className={cls("transition-transform", open && "rotate-180")} />
        </span>
      </button>

      {open && (
        <div className="flex flex-col gap-3 border-t border-line px-3 pb-3 pt-3">
          {runtime.profile_drift && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-warn/35 bg-warn/8 px-2.5 py-2 text-[11px] text-warn">
              <span>{t("model.runtimeDrift", lang)}</span>
              <Button size="sm" variant="ghost" disabled={busy} onClick={() => void restoreBinding()}>
                {busy ? <Spinner size={11} /> : null}
                {t("model.runtimeApplyBinding", lang)}
              </Button>
            </div>
          )}
          {notice && (
            <p className={cls("text-[11px]", notice.kind === "ok" ? "text-ok" : "text-err")}>{notice.text}</p>
          )}

          <div className="grid grid-cols-2 gap-x-4 gap-y-2 text-[11px]">
            <div>
              <span className="block text-[10px] text-ink3">{t("model.runtimeConfigured", lang)}</span>
              <span className="block truncate font-mono text-ink2">{runtime.configured_model || "—"}</span>
            </div>
            <div>
              <span className="block text-[10px] text-ink3">{t("model.runtimeActual", lang)}</span>
              <span className={cls("block truncate font-mono", fallbackFrom ? "text-warn" : "text-ink2")}>{actual || "—"}</span>
            </div>
            <div>
              <span className="block text-[10px] text-ink3">{t("model.runtimeFallback", lang)}</span>
              <span className="block truncate text-ink2">{fallbackFrom || t("model.runtimeNoFallback", lang)}</span>
            </div>
            <div>
              <span className="block text-[10px] text-ink3">{t("model.runtimeSessionBinding", lang)}</span>
              <span className="block truncate text-ink2">{sessionName}</span>
            </div>
            <div>
              <span className="block text-[10px] text-ink3">{t("model.runtimeKeyPool", lang)}</span>
              <span className="flex items-center gap-1 text-ink2">
                <IconKey size={11} />
                {runtime.key_pool_size || 0}
                {runtime.last_key_slot > 0 ? ` · ${t("model.runtimeKeySlot", lang, { slot: String(runtime.last_key_slot) })}` : ""}
              </span>
            </div>
            <div>
              <span className="block text-[10px] text-ink3">{t("model.runtimeLastCall", lang)}</span>
              <span className="block truncate text-ink2">
                {hasReceipt ? `${fmtLatency(latency)} · ${receiptTokens} ${t("model.runtimeTokens", lang)}` : t("model.runtimeNoCalls", lang)}
                {receiptCost != null ? ` · ${t("model.receiptCost", lang, { cost: receiptCost.toFixed(4) })}` : ""}
              </span>
            </div>
          </div>

          <div className="rounded-lg border border-line bg-panel2/30">
            <div className="flex items-center gap-1.5 border-b border-line px-2.5 py-2 text-[11px] font-semibold text-ink">
              <IconLayers size={12} /> {t("model.runtimeUsage", lang)}
            </div>
            {byProfile.length === 0 ? (
              <p className="px-2.5 py-2 text-[10.5px] text-ink3">{t("model.runtimeNoCalls", lang)}</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[360px] text-[10.5px]">
                  <thead className="text-ink3">
                    <tr className="border-b border-line">
                      <th className="px-2.5 py-1.5 text-left font-medium">{t("model.runtimeProfile", lang)}</th>
                      <th className="px-2 py-1.5 text-right font-medium">{t("model.runtimeCalls", lang)}</th>
                      <th className="px-2 py-1.5 text-right font-medium">{t("model.runtimeTokens", lang)}</th>
                      <th className="px-2 py-1.5 text-right font-medium">{t("model.runtimeCost", lang)}</th>
                      <th className="px-2.5 py-1.5 text-right font-medium">{t("model.runtimeP95", lang)}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {byProfile.map((row) => (
                      <tr key={row.profile_id} className="border-b border-line/60 last:border-0">
                        <td className="max-w-[120px] truncate px-2.5 py-1.5 text-ink2">{nameFor(row.profile_id)}</td>
                        <td className="px-2 py-1.5 text-right tabular-nums text-ink2">{row.calls}</td>
                        <td className="px-2 py-1.5 text-right tabular-nums text-ink2">{row.total_tokens}</td>
                        <td className="px-2 py-1.5 text-right tabular-nums text-ink2">
                          {row.cost_usd != null
                            ? t("model.receiptCost", lang, { cost: row.cost_usd.toFixed(4) })
                            : "—"}
                        </td>
                        <td className="px-2.5 py-1.5 text-right tabular-nums text-ink2">{fmtLatency(row.p95_latency_ms)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  )
}
