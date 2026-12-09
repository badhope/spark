import { useCallback, useEffect, useState } from "react"
import { fetchDiagnostics, runSelfHeal, type HealthRow } from "../api"
import { t } from "../i18n"
import { useUiStore } from "../store/uiStore"
import { IconCheck, IconRefresh, IconStethoscope, IconWrench } from "./icons"
import { Button, Spinner, cls } from "./ui"

/**
 * 环境体检 + 一键修复（Project 页底部）。
 *
 * 和 CLI 的 `spark doctor` 共用同一份后端报告（/api/diagnostics），
 * 所以界面不会再出现「CLI 说有问题、界面说一切正常」的分裂。
 */
export default function HealthSection({ lang }: { lang: "zh" | "en" }) {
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

