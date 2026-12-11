import { useCallback, useEffect, useState } from "react"
import {
  fetchAutopilotRun,
  fetchAutopilotRuns,
  type AutopilotRun,
  type AutopilotRunDetail,
} from "../autopilotApi"
import { t, type TranslationKey } from "../i18n"
import { useUiStore } from "../store/uiStore"
import { IconCheck, IconChevronRight, IconClock, IconRefresh, IconX } from "./icons"
import { Badge, Spinner, cls } from "./ui"

const STATUS_KEY: Record<string, TranslationKey> = {
  running: "autopilot.status.running",
  passed: "autopilot.status.passed",
  failed: "autopilot.status.failed",
  blocked: "autopilot.status.blocked",
}

const STATUS_TONE: Record<string, "neutral" | "ok" | "err" | "warn" | "accent"> = {
  running: "accent",
  passed: "ok",
  failed: "err",
  blocked: "warn",
}

function timeLabel(ts?: number): string {
  if (!ts) return ""
  return new Date(ts * 1000).toLocaleString(undefined, { hour12: false })
}

/** Autopilot 独立运行视图：阶段、轮次、测试门、成本与最近回执。 */
export default function AutopilotPanel({ active = true }: { active?: boolean }) {
  const lang = useUiStore((s) => s.lang)
  const [runs, setRuns] = useState<AutopilotRun[] | null>(null)
  const [selected, setSelected] = useState<AutopilotRunDetail | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState("")

  const load = useCallback(async () => {
    setBusy(true)
    setErr("")
    try {
      setRuns(await fetchAutopilotRuns())
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
      setRuns([])
    } finally {
      setBusy(false)
    }
  }, [])

  const open = useCallback(async (id: string) => {
    setErr("")
    try {
      setSelected(await fetchAutopilotRun(id))
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }, [])

  useEffect(() => {
    if (active) void load()
  }, [active, load])

  useEffect(() => {
    if (!active) return
    const timer = window.setInterval(() => void load(), 5000)
    return () => window.clearInterval(timer)
  }, [active, load])

  const running = (runs ?? []).filter((r) => r.status === "running").length

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex items-center gap-2 border-b border-line px-3 py-2">
        <div className="min-w-0 flex-1">
          <div className="text-[12px] font-medium text-ink">{t("autopilot.title", lang)}</div>
          <div className="truncate text-[10.5px] text-ink3">{t("autopilot.desc", lang)}</div>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          title={t("autopilot.refresh", lang)}
          className="flex h-7 w-7 items-center justify-center rounded-lg text-ink3 hover:bg-hover hover:text-ink"
        >
          {busy ? <Spinner size={13} /> : <IconRefresh size={13} />}
        </button>
      </div>

      {err && <div className="border-b border-line px-3 py-2 text-[11px] text-err">{err}</div>}

      <div className="flex items-center gap-2 border-b border-line px-3 py-1.5 text-[10.5px] text-ink3">
        <span>{t("autopilot.runs", lang).replace("{count}", String(runs?.length ?? 0))}</span>
        {running > 0 && <Badge tone="accent">{t("autopilot.runningCount", lang).replace("{count}", String(running))}</Badge>}
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto p-2">
        {runs === null ? (
          <div className="flex justify-center py-6"><Spinner size={16} /></div>
        ) : runs.length === 0 ? (
          <div className="px-2 py-8 text-center text-[11px] text-ink3">
            <div>{t("autopilot.empty", lang)}</div>
            <div className="mt-1">{t("autopilot.emptyHint", lang)}</div>
          </div>
        ) : (
          <div className="space-y-1.5">
            {runs.map((run) => (
              <button
                key={run.id}
                type="button"
                onClick={() => void open(run.id)}
                className={cls(
                  "w-full rounded-lg border px-2.5 py-2 text-left transition-colors",
                  selected?.id === run.id ? "border-accent bg-panel2" : "border-line hover:bg-hover",
                )}
              >
                <div className="flex items-center gap-1.5">
                  <Badge tone={STATUS_TONE[run.status] ?? "neutral"}>
                    {STATUS_KEY[run.status] ? t(STATUS_KEY[run.status], lang) : run.status}
                  </Badge>
                  <span className="min-w-0 flex-1 truncate font-mono text-[10.5px] text-ink2">{run.id}</span>
                  <IconChevronRight size={11} className="shrink-0 text-ink3" />
                </div>
                <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-[10.5px] text-ink3">
                  <span>{t("autopilot.phase", lang)} {run.phase || "-"}</span>
                  <span>{t("autopilot.turn", lang)} {run.turn}</span>
                  <span className={run.last_test_ok ? "text-ok" : "text-ink3"}>
                    {t("autopilot.test", lang)} {run.last_test_ok ? "OK" : "--"}
                  </span>
                  <span>${run.total_cost_usd.toFixed(4)}</span>
                  {run.live && <span className="text-accent">{t("autopilot.live", lang)}</span>}
                </div>
              </button>
            ))}
          </div>
        )}

        {selected && (
          <div className="mt-2 rounded-lg border border-line bg-panel2 p-2.5">
            <div className="flex items-center gap-1.5">
              <span className="min-w-0 flex-1 truncate font-mono text-[11px] text-ink">{selected.id}</span>
              <button
                type="button"
                onClick={() => setSelected(null)}
                title={t("common.close", lang)}
                className="flex h-5 w-5 items-center justify-center rounded text-ink3 hover:bg-hover hover:text-ink"
              >
                <IconX size={11} />
              </button>
            </div>
            <div className="mt-1.5 text-[11px] leading-relaxed text-ink2">
              {selected.requirement || t("autopilot.noRequirement", lang)}
            </div>
            <div className="mt-2 grid grid-cols-2 gap-1 text-[10.5px] text-ink3">
              <div>{t("autopilot.started", lang)} {timeLabel(selected.started_at)}</div>
              <div>{t("autopilot.updated", lang)} {timeLabel(selected.updated_at)}</div>
              <div>{t("autopilot.command", lang)} {selected.last_test_command || "-"}</div>
              <div>{t("autopilot.cost", lang)} ${selected.total_cost_usd.toFixed(6)}</div>
            </div>
            {selected.last_summary && (
              <div className="mt-2 rounded bg-panel px-2 py-1.5 text-[10.5px] text-ink2">
                {t("autopilot.lastSummary", lang)}：{selected.last_summary}
              </div>
            )}
            {selected.last_error && (
              <div className="mt-1.5 rounded bg-panel px-2 py-1.5 text-[10.5px] text-err">
                {selected.last_error}
              </div>
            )}
            {selected.last_test_output && (
              <pre className="mt-1.5 max-h-40 overflow-auto rounded bg-panel px-2 py-1.5 font-mono text-[10px] whitespace-pre-wrap text-ink3">
                {selected.last_test_output}
              </pre>
            )}
            {selected.history.length > 0 && (
              <div className="mt-2 space-y-1">
                <div className="text-[10.5px] font-medium text-ink2">{t("autopilot.history", lang)}</div>
                {selected.history.slice(-5).map((row, i) => (
                  <div key={i} className="flex items-center gap-1.5 text-[10px] text-ink3">
                    {Boolean(row.ok) ? <IconCheck size={10} className="text-ok" /> : <IconClock size={10} />}
                    <span>#{String(row.turn ?? "?")} {String(row.phase ?? "")}</span>
                    <span className="min-w-0 flex-1 truncate">{String(row.error || row.summary || "")}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
