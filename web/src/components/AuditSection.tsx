import { useCallback, useEffect, useState } from "react"
import { AUDIT_KIND_LABEL, fetchAudit, type AuditEntry, type AuditPage } from "../auditApi"
import { t } from "../i18n"
import { IconDownload, IconRefresh, IconShield } from "./icons"
import { Badge, Button, Spinner, cls } from "./ui"

function eventTone(kind: string): "neutral" | "err" | "accent" {
  if (kind.includes("denied") || kind.includes("blocked") || kind.includes("failed")) return "err"
  if (kind.includes("changed") || kind.includes("written") || kind.includes("activated")) return "accent"
  return "neutral"
}

function eventLabel(entry: AuditEntry, lang: "zh" | "en"): string {
  const key = AUDIT_KIND_LABEL[entry.kind] ?? "audit.kind.other"
  return t(key, lang)
}

function eventTime(entry: AuditEntry): string {
  if (!entry.ts) return ""
  const parsed = new Date(entry.ts)
  if (!Number.isNaN(parsed.getTime())) {
    return parsed.toLocaleString(undefined, { hour12: false })
  }
  return entry.ts.replace("T", " ").replace(/Z$/, "").slice(0, 19)
}

function eventSummary(entry: AuditEntry): string {
  const pairs = Object.entries(entry)
    .filter(([key]) => key !== "ts" && key !== "epoch" && key !== "kind")
    .map(([key, value]) => `${key}=${typeof value === "string" ? value : JSON.stringify(value)}`)
  return pairs.join(" · ").slice(0, 220)
}

/**
 * 最近的安全审计事件 + 客户端 JSONL 导出。
 *
 * 这里只读服务端已落盘、已脱敏的记录；不开审计时明确显示原因，不伪造空结果。
 */
export default function AuditSection({ lang }: { lang: "zh" | "en" }) {
  const [data, setData] = useState<AuditPage | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [notice, setNotice] = useState("")
  const [showAll, setShowAll] = useState(false)

  const load = useCallback(async () => {
    setBusy(true)
    setError("")
    setNotice("")
    try {
      setData(await fetchAudit(200))
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
      setData(null)
    } finally {
      setBusy(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  const items = data ? [...data.items].reverse() : []
  const visible = showAll ? items : items.slice(0, 6)

  function exportJsonl() {
    if (!data || data.items.length === 0) return
    const text = data.items.map((entry) => JSON.stringify(entry)).join("\n") + "\n"
    const blob = new Blob([text], { type: "application/x-ndjson;charset=utf-8" })
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement("a")
    anchor.href = url
    anchor.download = `spark-audit-${new Date().toISOString().slice(0, 10)}.jsonl`
    anchor.click()
    URL.revokeObjectURL(url)
    setNotice(t("audit.exported", lang, { count: data.items.length }))
  }

  return (
    <section className="flex flex-col gap-2.5 rounded-xl border border-line bg-panel p-4" data-testid="audit-section">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="flex items-center gap-1.5 text-sm font-semibold text-ink">
          <IconShield size={14} className="text-accent" />
          {t("audit.title", lang)}
          {data && (
            <Badge tone={data.enabled ? "ok" : "warn"}>{t(data.enabled ? "audit.enabled" : "audit.disabled", lang)}</Badge>
          )}
        </h3>
        <div className="flex items-center gap-1.5">
          <Button size="sm" variant="ghost" onClick={() => void load()} disabled={busy}>
            {busy ? <Spinner size={11} /> : <IconRefresh size={12} />} {t("audit.refresh", lang)}
          </Button>
          <Button size="sm" variant="soft" onClick={exportJsonl} disabled={!data || data.items.length === 0}>
            <IconDownload size={12} /> {t("audit.export", lang)}
          </Button>
        </div>
      </div>
      <p className="text-xs leading-relaxed text-ink3">{t("audit.desc", lang)}</p>

      {error && <p className="rounded-lg border border-err/30 bg-err/5 px-2.5 py-2 text-[11.5px] text-err">{t("audit.loadFailed", lang, { msg: error })}</p>}
      {notice && <p className="rounded-lg border border-ok/30 bg-ok/5 px-2.5 py-2 text-[11.5px] text-ok">{notice}</p>}

      {data && !data.enabled && (
        <div className="rounded-lg border border-warn/30 bg-warn/5 px-2.5 py-2 text-[11.5px] text-warn">
          <p className="font-medium">{t("audit.disabled", lang)}</p>
          <p className="mt-0.5 text-ink3">{t("audit.disabledHint", lang)}</p>
        </div>
      )}

      {data && data.enabled && items.length === 0 && (
        <div className="rounded-lg border border-line bg-panel2 px-2.5 py-2 text-[11.5px]">
          <p className="font-medium text-ink2">{t("audit.empty", lang)}</p>
          <p className="mt-0.5 text-ink3">{t("audit.emptyHint", lang)}</p>
        </div>
      )}

      {visible.length > 0 && (
        <ul className="flex flex-col gap-1.5">
          {visible.map((entry, index) => (
            <li key={`${entry.ts}-${entry.kind}-${index}`} className="rounded-lg border border-line bg-panel2 px-2.5 py-2">
              <div className="flex flex-wrap items-center justify-between gap-1.5">
                <Badge tone={eventTone(entry.kind)}>{eventLabel(entry, lang)}</Badge>
                <time className="font-mono text-[10px] text-ink3" dateTime={entry.ts}>{eventTime(entry)}</time>
              </div>
              <p className="mt-1 break-words font-mono text-[10.5px] leading-relaxed text-ink3">{eventSummary(entry) || "—"}</p>
            </li>
          ))}
        </ul>
      )}

      {items.length > 6 && (
        <button type="button" onClick={() => setShowAll((value) => !value)} className="self-start text-[11px] text-accent hover:underline">
          {t(showAll ? "audit.showLess" : "audit.showAll", lang)}
        </button>
      )}
      {data && data.enabled && items.length > 0 && (
        <p className={cls("text-[10.5px] text-ink3", error && "hidden")}>{t("audit.count", lang, { count: data.items.length })}</p>
      )}
    </section>
  )
}
