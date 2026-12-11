import { useCallback, useEffect, useState } from "react"
import { fetchEvalScorecard, fetchEvals, type EvalScorecardDetail, type EvalScorecardSummary, type EvalTask } from "../evalApi"
import { fetchReplays, type ReplayTurnSummary } from "../api"
import { fetchReplayTurn, type ReplayToolCall, type ReplayTurnDetail } from "../replayApi"
import { t } from "../i18n"
import { useUiStore } from "../store/uiStore"
import { Badge, Spinner, cls } from "./ui"
import { IconCheck, IconChevronRight, IconHistory, IconRefresh, IconX } from "./icons"

type Tab = "evals" | "replay"

function fmtPct(value: number | null): string {
  return value == null ? "-" : `${Math.round(value * 100)}%`
}

function fmtTok(value: number): string {
  return value >= 1000 ? `${(value / 1000).toFixed(value >= 10000 ? 0 : 1)}k` : String(value)
}

function fmtSec(value: number): string {
  return value >= 60 ? `${(value / 60).toFixed(1)}m` : `${value.toFixed(1)}s`
}

function fmtTime(value?: string): string {
  if (!value) return "-"
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString(undefined, { hour12: false })
}

function statusTone(passed: boolean): "ok" | "err" {
  return passed ? "ok" : "err"
}

function EvalList({ active }: { active: boolean }) {
  const lang = useUiStore((s) => s.lang)
  const [cards, setCards] = useState<EvalScorecardSummary[] | null>(null)
  const [selected, setSelected] = useState<EvalScorecardDetail | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState("")

  const load = useCallback(async () => {
    setBusy(true)
    setErr("")
    try {
      setCards(await fetchEvals())
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
      setCards([])
    } finally {
      setBusy(false)
    }
  }, [])

  const open = useCallback(async (id: string) => {
    setErr("")
    try {
      setSelected(await fetchEvalScorecard(id))
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }, [])

  useEffect(() => {
    if (active) void load()
  }, [active, load])

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex items-center gap-2 border-b border-line px-3 py-2">
        <div className="min-w-0 flex-1">
          <div className="text-[12px] font-medium text-ink">{t("evidence.evals.title", lang)}</div>
          <div className="truncate text-[10.5px] text-ink3">{t("evidence.evals.desc", lang)}</div>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          title={t("common.refresh", lang)}
          className="flex h-7 w-7 items-center justify-center rounded-lg text-ink3 hover:bg-hover hover:text-ink"
        >
          {busy ? <Spinner size={13} /> : <IconRefresh size={13} />}
        </button>
      </div>
      {err && <div className="border-b border-line px-3 py-2 text-[11px] text-err">{err}</div>}
      <div className="min-h-0 flex-1 overflow-y-auto p-2">
        {cards === null ? (
          <div className="flex justify-center py-8"><Spinner size={16} /></div>
        ) : cards.length === 0 ? (
          <div className="px-2 py-8 text-center text-[11px] text-ink3">
            <div>{t("evidence.evals.empty", lang)}</div>
            <div className="mt-1">{t("evidence.evals.emptyHint", lang)}</div>
          </div>
        ) : (
          <div className="space-y-1.5">
            {cards.map((card) => (
              <button
                key={card.id}
                type="button"
                onClick={() => void open(card.id)}
                className={cls(
                  "w-full rounded-lg border px-2.5 py-2 text-left transition-colors",
                  selected?.id === card.id ? "border-accent bg-panel2" : "border-line hover:bg-hover",
                )}
              >
                <div className="flex items-center gap-1.5">
                  <Badge tone={statusTone(card.passed === card.total && card.total > 0)}>
                    {fmtPct(card.pass_at_1)}
                  </Badge>
                  <span className="min-w-0 flex-1 truncate text-[11px] text-ink2">{card.label || card.id}</span>
                  <IconChevronRight size={11} className="shrink-0 text-ink3" />
                </div>
                <div className="mt-1 flex flex-wrap gap-x-2 gap-y-0.5 text-[10.5px] text-ink3">
                  <span>{card.model || "-"}</span>
                  <span>{t("evidence.evals.passed", lang).replace("{passed}", String(card.passed)).replace("{total}", String(card.total))}</span>
                  <span>{t("evidence.evals.interventions", lang).replace("{count}", String(card.interventions))}</span>
                  <span>{fmtTok(card.total_tokens)} tok</span>
                  {card.recovery_ok && <span className="text-ok">{t("evidence.evals.recovered", lang)}</span>}
                </div>
              </button>
            ))}
          </div>
        )}

        {selected && <EvalDetail card={selected} onClose={() => setSelected(null)} />}
      </div>
    </div>
  )
}

function EvalDetail({ card, onClose }: { card: EvalScorecardDetail; onClose: () => void }) {
  const lang = useUiStore((s) => s.lang)
  const tasks = card.tasks ?? []
  return (
    <div className="mt-2 rounded-lg border border-line bg-panel2 p-2.5">
      <div className="flex items-center gap-1.5">
        <Badge tone={statusTone(card.passed === card.total && card.total > 0)}>{fmtPct(card.pass_at_1)}</Badge>
        <span className="min-w-0 flex-1 truncate text-[11px] text-ink2">{card.label}</span>
        <button
          type="button"
          onClick={onClose}
          title={t("common.close", lang)}
          className="flex h-5 w-5 items-center justify-center rounded text-ink3 hover:bg-hover hover:text-ink"
        >
          <IconX size={11} />
        </button>
      </div>
      <div className="mt-2 grid grid-cols-2 gap-1 text-[10.5px] text-ink3">
        <div>{t("evidence.evals.model", lang)} {card.model || "-"}</div>
        <div>{t("evidence.evals.mode", lang)} {card.mode || "-"}</div>
        <div>{t("evidence.evals.passed", lang).replace("{passed}", String(card.passed)).replace("{total}", String(card.total))}</div>
        <div>{t("evidence.evals.interventions", lang).replace("{count}", String(card.interventions))}</div>
        <div>{fmtTok(card.total_tokens)} tok</div>
        <div>{fmtTime(card.generated_at)}</div>
      </div>

      <div className="mt-2 overflow-hidden rounded border border-line">
        <div className="grid grid-cols-[1.5fr_repeat(4,0.7fr)] gap-1 bg-panel px-2 py-1 text-[9.5px] uppercase tracking-wide text-ink3">
          <span>{t("evidence.evals.task", lang)}</span>
          <span>{t("evidence.evals.tools", lang)}</span>
          <span>{t("evidence.evals.files", lang)}</span>
          <span>{t("evidence.evals.seconds", lang)}</span>
          <span>{t("evidence.evals.tokens", lang)}</span>
        </div>
        {tasks.map((task: EvalTask) => (
          <div key={task.id} className="grid grid-cols-[1.5fr_repeat(4,0.7fr)] gap-1 border-t border-line px-2 py-1 text-[10px]">
            <span className={task.passed ? "text-ink2" : "text-err"}>{task.id}</span>
            <span className="text-ink3">{task.tool_calls}</span>
            <span className="text-ink3">{task.changed_files}</span>
            <span className="text-ink3">{fmtSec(task.seconds)}</span>
            <span className="text-ink3">{fmtTok(task.total_tokens)}</span>
          </div>
        ))}
      </div>

      {card.recovery && (
        <div className="mt-2 rounded bg-panel px-2 py-1.5 text-[10px] text-ink3">
          <div className="flex items-center gap-1 text-ink2">
            {card.recovery.passed ? <IconCheck size={10} className="text-ok" /> : <IconX size={10} className="text-err" />}
            {t("evidence.evals.recovery", lang)}
          </div>
          <div className="mt-0.5">
            {t("evidence.evals.recoveryDetail", lang)
              .replace("{count}", String(card.recovery.recovered_interruptions))
              .replace("{tools}", String(card.recovery.tool_calls))
              .replace("{seconds}", fmtSec(card.recovery.seconds))}
          </div>
        </div>
      )}

      {(card.known_issues ?? []).length > 0 && (
        <div className="mt-2 rounded bg-panel px-2 py-1.5 text-[10px] leading-relaxed text-ink3">
          <div className="font-medium text-ink2">{t("evidence.evals.knownIssues", lang)}</div>
          {(card.known_issues ?? []).map((issue, i) => <div key={i}>· {issue}</div>)}
        </div>
      )}

      {card.source && <div className="mt-1.5 truncate font-mono text-[9.5px] text-ink3">{card.source}</div>}
    </div>
  )
}

function ReplayList({ active }: { active: boolean }) {
  const lang = useUiStore((s) => s.lang)
  const [turns, setTurns] = useState<ReplayTurnSummary[] | null>(null)
  const [detail, setDetail] = useState<ReplayTurnDetail | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState("")

  const load = useCallback(async () => {
    setBusy(true)
    setErr("")
    try {
      setTurns((await fetchReplays()).turns)
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
      setTurns([])
    } finally {
      setBusy(false)
    }
  }, [])

  const open = useCallback(async (index: number) => {
    setErr("")
    try {
      setDetail(await fetchReplayTurn(index))
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }, [])

  useEffect(() => {
    if (active) void load()
  }, [active, load])

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex items-center gap-2 border-b border-line px-3 py-2">
        <div className="min-w-0 flex-1">
          <div className="text-[12px] font-medium text-ink">{t("evidence.replay.title", lang)}</div>
          <div className="truncate text-[10.5px] text-ink3">{t("evidence.replay.desc", lang)}</div>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          title={t("common.refresh", lang)}
          className="flex h-7 w-7 items-center justify-center rounded-lg text-ink3 hover:bg-hover hover:text-ink"
        >
          {busy ? <Spinner size={13} /> : <IconRefresh size={13} />}
        </button>
      </div>
      {err && <div className="border-b border-line px-3 py-2 text-[11px] text-err">{err}</div>}
      <div className="min-h-0 flex-1 overflow-y-auto p-2">
        {turns === null ? (
          <div className="flex justify-center py-8"><Spinner size={16} /></div>
        ) : turns.length === 0 ? (
          <div className="px-2 py-8 text-center text-[11px] text-ink3">
            <div>{t("evidence.replay.empty", lang)}</div>
            <div className="mt-1">{t("evidence.replay.emptyHint", lang)}</div>
          </div>
        ) : (
          <div className="space-y-1.5">
            {turns.map((turn) => (
              <button
                key={turn.index}
                type="button"
                onClick={() => void open(turn.index)}
                className={cls(
                  "w-full rounded-lg border px-2.5 py-2 text-left transition-colors",
                  detail?.turn?.index === turn.index ? "border-accent bg-panel2" : "border-line hover:bg-hover",
                )}
              >
                <div className="flex items-center gap-1.5">
                  <Badge tone={turn.status === "ok" ? "ok" : turn.status === "cancelled" ? "warn" : "err"}>
                    {turn.status || "-"}
                  </Badge>
                  <span className="min-w-0 flex-1 truncate text-[11px] text-ink2">{turn.prompt || "—"}</span>
                  <IconChevronRight size={11} className="shrink-0 text-ink3" />
                </div>
                <div className="mt-1 flex flex-wrap gap-x-2 gap-y-0.5 text-[10.5px] text-ink3">
                  <span>#{turn.index}</span>
                  <span>{turn.model || "-"}</span>
                  <span>{turn.duration_ms != null ? `${(turn.duration_ms / 1000).toFixed(1)}s` : "-"}</span>
                  <span>{turn.tools} tools</span>
                  {turn.resumed && <span className="text-warn">{t("evidence.replay.resumed", lang)}</span>}
                </div>
              </button>
            ))}
          </div>
        )}

        {detail && <ReplayDetail detail={detail} onClose={() => setDetail(null)} />}
      </div>
    </div>
  )
}

function shortJson(value: unknown, limit = 600): string {
  try {
    const text = typeof value === "string" ? value : JSON.stringify(value)
    return text.length > limit ? `${text.slice(0, limit)}…` : text
  } catch {
    return String(value)
  }
}

function ReplayDetail({ detail, onClose }: { detail: ReplayTurnDetail; onClose: () => void }) {
  const lang = useUiStore((s) => s.lang)
  const turn = detail.turn
  const tools = turn.tool_calls ?? []
  return (
    <div className="mt-2 rounded-lg border border-line bg-panel2 p-2.5">
      <div className="flex items-center gap-1.5">
        <Badge tone={turn.status === "ok" ? "ok" : turn.status === "cancelled" ? "warn" : "err"}>{turn.status || "-"}</Badge>
        <span className="min-w-0 flex-1 truncate text-[11px] text-ink2">#{turn.index ?? "?"} · {detail.model || "-"}</span>
        <button
          type="button"
          onClick={onClose}
          title={t("common.close", lang)}
          className="flex h-5 w-5 items-center justify-center rounded text-ink3 hover:bg-hover hover:text-ink"
        >
          <IconX size={11} />
        </button>
      </div>
      <div className="mt-1.5 whitespace-pre-wrap text-[11px] leading-relaxed text-ink2">{turn.prompt || "—"}</div>
      <div className="mt-1 grid grid-cols-2 gap-1 text-[10px] text-ink3">
        <span>{t("evidence.replay.duration", lang)} {turn.duration_ms != null ? `${(turn.duration_ms / 1000).toFixed(1)}s` : "-"}</span>
        <span>{t("evidence.replay.tools", lang)} {tools.length}</span>
        <span>{t("evidence.replay.usage", lang)} {fmtTok(Number(turn.usage?.input_tokens ?? 0))} in / {fmtTok(Number(turn.usage?.output_tokens ?? 0))} out</span>
        <span>{turn.checkpoint_id != null ? `checkpoint #${turn.checkpoint_id}` : ""}</span>
      </div>

      {turn.text && (
        <div className="mt-2">
          <div className="text-[10px] font-medium text-ink2">{t("evidence.replay.text", lang)}</div>
          <div className="mt-0.5 max-h-32 overflow-y-auto whitespace-pre-wrap rounded bg-panel px-2 py-1.5 text-[10px] text-ink2">{turn.text}</div>
        </div>
      )}

      <div className="mt-2">
        <div className="mb-1 text-[10px] font-medium text-ink2">{t("evidence.replay.toolCalls", lang)}</div>
        {tools.length === 0 ? (
          <div className="text-[10px] text-ink3">{t("evidence.replay.noTools", lang)}</div>
        ) : (
          <div className="space-y-1">
            {tools.map((tool: ReplayToolCall, i: number) => (
              <details key={`${tool.id ?? "tool"}-${i}`} className="rounded bg-panel px-2 py-1.5 text-[10px]">
                <summary className="cursor-pointer text-ink2">
                  {tool.ok === false ? "✗" : "✓"} {tool.name || "tool"} <span className="text-ink3">#{i + 1}</span>
                </summary>
                <div className="mt-1 font-mono text-[9.5px] text-ink3">
                  <div>args: {shortJson(tool.arguments)}</div>
                  <div>result: {shortJson(tool.result)}</div>
                </div>
              </details>
            ))}
          </div>
        )}
      </div>

      {turn.error && <div className="mt-2 rounded bg-panel px-2 py-1.5 text-[10px] text-err">{turn.error}</div>}
    </div>
  )
}

/** 证据中心：评测分数卡 + 当前会话轨迹回放。 */
export default function EvidencePanel({ active = true }: { active?: boolean }) {
  const lang = useUiStore((s) => s.lang)
  const [tab, setTab] = useState<Tab>("evals")
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex items-center gap-2 border-b border-line px-3 py-2">
        <IconHistory size={14} className="text-ink2" />
        <div className="min-w-0 flex-1">
          <div className="text-[12px] font-medium text-ink">{t("evidence.title", lang)}</div>
          <div className="truncate text-[10.5px] text-ink3">{t("evidence.desc", lang)}</div>
        </div>
        <div className="flex rounded-lg border border-line p-0.5">
          {(["evals", "replay"] as Tab[]).map((item) => (
            <button
              key={item}
              type="button"
              onClick={() => setTab(item)}
              className={cls(
                "rounded-md px-2 py-0.5 text-[10.5px]",
                tab === item ? "bg-accent text-white" : "text-ink3 hover:bg-hover hover:text-ink",
              )}
            >
              {t(item === "evals" ? "evidence.tab.evals" : "evidence.tab.replay", lang)}
            </button>
          ))}
        </div>
      </div>
      {tab === "evals" ? <EvalList active={active && tab === "evals"} /> : <ReplayList active={active && tab === "replay"} />}
    </div>
  )
}
