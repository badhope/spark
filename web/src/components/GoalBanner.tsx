import { useCallback, useEffect, useState } from "react"
import { continueGoal, fetchGoals, type GoalSummary } from "../api"
import { t } from "../i18n"
import { useUiStore } from "../store/uiStore"

/**
 * “可续跑”横幅：只提示，不自动开跑。
 *
 * 用户点一次“继续”后，后端按 GoalRunner 的规则自动推进；横幅每 20 秒刷新
 * 一次状态，停止原因直接显示，避免看起来像一直在跑。
 */
export function GoalBanner() {
  const lang = useUiStore((s) => s.lang)
  const [goal, setGoal] = useState<GoalSummary | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")

  const load = useCallback(async () => {
    const data = await fetchGoals()
    setGoal(data.resumable[0] ?? null)
  }, [])

  useEffect(() => {
    void load()
    const timer = window.setInterval(() => void load(), 20_000)
    return () => window.clearInterval(timer)
  }, [load])

  if (!goal) return null
  const done = (goal.checklist ?? []).filter((item) => item.done).length
  const total = (goal.checklist ?? []).length

  const resume = async () => {
    setBusy(true)
    setError("")
    const result = await continueGoal(goal.session_id)
    if (!result.started) setError(result.error ?? t("goal.resumeFailed", lang))
    setBusy(false)
    void load()
  }

  return (
    <div
      data-testid="goal-banner"
      className="fixed inset-x-0 top-0 z-40 mx-auto flex max-w-3xl items-center gap-3 border border-line bg-panel/95 px-3 py-2 text-xs shadow-lg backdrop-blur"
    >
      <div className="min-w-0 flex-1">
        <div className="truncate font-medium text-ink">{goal.objective}</div>
        <div className="truncate text-[11px] text-ink3">
          {t("goal.resumable", lang)} · {done}/{total}
          {goal.stop_reason ? ` · ${goal.stop_reason}` : ""}
          {error ? ` · ${error}` : ""}
        </div>
      </div>
      <button
        type="button"
        data-testid="goal-resume"
        onClick={() => void resume()}
        disabled={busy}
        className="shrink-0 rounded-md border border-accent/40 bg-accent/10 px-2.5 py-1 text-[11px] font-medium text-accent disabled:opacity-60"
      >
        {busy ? t("goal.resuming", lang) : t("goal.resume", lang)}
      </button>
    </div>
  )
}
