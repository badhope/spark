import { useCallback, useEffect, useState } from "react"
import {
  fetchTeam,
  fetchTeams,
  type TeamLedgerDetail,
  type TeamLedgerSummary,
  type TeamToolTrace,
  type TeamUsage,
} from "../teamApi"
import { t, type TranslationKey } from "../i18n"
import { useUiStore } from "../store/uiStore"
import { Badge, Spinner, cls } from "./ui"
import { IconCheck, IconChevronRight, IconRefresh, IconX } from "./icons"

const STATUS_KEY: Record<string, TranslationKey> = {
  ok: "teams.status.ok",
  partial: "teams.status.partial",
  failed: "teams.status.failed",
  unknown: "teams.status.unknown",
}

const STATUS_TONE: Record<string, "neutral" | "ok" | "err" | "warn"> = {
  ok: "ok",
  partial: "warn",
  failed: "err",
  unknown: "neutral",
}

function timeLabel(value: string): string {
  if (!value) return "-"
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString(undefined, { hour12: false })
}

function ToolChips({ tools, empty }: { tools?: TeamToolTrace[]; empty: string }) {
  if (!tools?.length) {
    return <div className="mt-1 text-[9.5px] text-ink3">{empty}</div>
  }
  return (
    <div className="mt-1 flex flex-wrap gap-1">
      {tools.map((tool, index) => (
        <span
          key={`${tool.name}-${index}`}
          className={cls(
            "rounded px-1 py-0.5 font-mono text-[9px]",
            tool.ok === false ? "bg-err/10 text-err" : "bg-panel text-ink3",
          )}
        >
          {tool.ok === false ? "✕" : "✓"} {tool.name}
        </span>
      ))}
    </div>
  )
}

function usageText(usage?: TeamUsage): string {
  if (!usage) return "-"
  const input = Number(usage.input_tokens ?? 0)
  const output = Number(usage.output_tokens ?? 0)
  const cost = Number(usage.cost_usd ?? 0)
  return `${input.toLocaleString()} in / ${output.toLocaleString()} out · $${cost.toFixed(4)}`
}

/** Agent Teams 账本：只读查看团队目标、成员摘要与用量。 */
export default function TeamsPanel({ active = true }: { active?: boolean }) {
  const lang = useUiStore((s) => s.lang)
  const [teams, setTeams] = useState<TeamLedgerSummary[] | null>(null)
  const [selected, setSelected] = useState<TeamLedgerDetail | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState("")

  const load = useCallback(async () => {
    setBusy(true)
    setErr("")
    try {
      setTeams(await fetchTeams())
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
      setTeams([])
    } finally {
      setBusy(false)
    }
  }, [])

  const open = useCallback(async (teamId: string) => {
    setErr("")
    try {
      setSelected(await fetchTeam(teamId))
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }, [])

  useEffect(() => {
    if (active) void load()
  }, [active, load])

  useEffect(() => {
    if (!active) return
    const timer = window.setInterval(() => void load(), 10000)
    return () => window.clearInterval(timer)
  }, [active, load])

  const partial = (teams ?? []).filter((team) => team.status !== "ok").length

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex items-center gap-2 border-b border-line px-3 py-2">
        <div className="min-w-0 flex-1">
          <div className="text-[12px] font-medium text-ink">{t("teams.title", lang)}</div>
          <div className="truncate text-[10.5px] text-ink3">{t("teams.desc", lang)}</div>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          title={t("teams.refresh", lang)}
          className="flex h-7 w-7 items-center justify-center rounded-lg text-ink3 hover:bg-hover hover:text-ink"
        >
          {busy ? <Spinner size={13} /> : <IconRefresh size={13} />}
        </button>
      </div>

      {err && <div className="border-b border-line px-3 py-2 text-[11px] text-err">{err}</div>}

      <div className="flex items-center gap-2 border-b border-line px-3 py-1.5 text-[10.5px] text-ink3">
        <span>{t("teams.count", lang).replace("{count}", String(teams?.length ?? 0))}</span>
        {partial > 0 && <Badge tone="warn">{t("teams.unhealthy", lang).replace("{count}", String(partial))}</Badge>}
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto p-2">
        {teams === null ? (
          <div className="flex justify-center py-6"><Spinner size={16} /></div>
        ) : teams.length === 0 ? (
          <div className="px-2 py-8 text-center text-[11px] text-ink3">
            <div>{t("teams.empty", lang)}</div>
            <div className="mt-1">{t("teams.emptyHint", lang)}</div>
          </div>
        ) : (
          <div className="space-y-1.5">
            {teams.map((team) => (
              <button
                key={team.team_id}
                type="button"
                onClick={() => void open(team.team_id)}
                className={cls(
                  "w-full rounded-lg border px-2.5 py-2 text-left transition-colors",
                  selected?.team_id === team.team_id ? "border-accent bg-panel2" : "border-line hover:bg-hover",
                )}
              >
                <div className="flex items-center gap-1.5">
                  <Badge tone={STATUS_TONE[team.status] ?? "neutral"}>
                    {STATUS_KEY[team.status] ? t(STATUS_KEY[team.status], lang) : team.status}
                  </Badge>
                  <span className="min-w-0 flex-1 truncate text-[11px] text-ink2">{team.goal || "—"}</span>
                  <IconChevronRight size={11} className="shrink-0 text-ink3" />
                </div>
                <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-[10.5px] text-ink3">
                  <span>{team.mode || "-"}</span>
                  <span>{t("teams.members", lang).replace("{count}", String(team.member_count))}</span>
                  <span className={team.ok_count === team.member_count ? "text-ok" : "text-warn"}>
                    {t("teams.membersOk", lang)
                      .replace("{ok}", String(team.ok_count))
                      .replace("{count}", String(team.member_count))}
                  </span>
                  <span className="font-mono">{team.team_id}</span>
                </div>
              </button>
            ))}
          </div>
        )}

        {selected && (
          <div className="mt-2 rounded-lg border border-line bg-panel2 p-2.5">
            <div className="flex items-center gap-1.5">
              <Badge tone={STATUS_TONE[selected.status] ?? "neutral"}>
                {STATUS_KEY[selected.status] ? t(STATUS_KEY[selected.status], lang) : selected.status}
              </Badge>
              <span className="min-w-0 flex-1 truncate font-mono text-[10.5px] text-ink3">{selected.team_id}</span>
              <button
                type="button"
                onClick={() => setSelected(null)}
                title={t("common.close", lang)}
                className="flex h-5 w-5 items-center justify-center rounded text-ink3 hover:bg-hover hover:text-ink"
              >
                <IconX size={11} />
              </button>
            </div>

            <div className="mt-2 text-[11px] leading-relaxed text-ink2">{selected.goal || "—"}</div>
            <div className="mt-2 grid grid-cols-2 gap-1 text-[10.5px] text-ink3">
              <div>{t("teams.mode", lang)} {selected.mode || "-"}</div>
              <div>{t("teams.started", lang)} {timeLabel(selected.started_at)}</div>
              <div>{t("teams.finished", lang)} {timeLabel(selected.finished_at)}</div>
              <div>{t("teams.usage", lang)} {usageText(selected.usage)}</div>
            </div>

            <div className="mt-2 rounded-lg border border-line bg-panel px-2.5 py-2">
              <div className="flex items-center gap-1.5">
                <span className="text-[10.5px] font-medium text-ink2">{t("teams.graph", lang)}</span>
                <Badge tone="neutral">{t("teams.readOnly", lang)}</Badge>
                <span className="ml-auto font-mono text-[9.5px] text-ink3">
                  {selected.tool_count ?? 0} {t("teams.tools", lang)}
                </span>
              </div>
              <p className="mt-0.5 text-[9.5px] leading-relaxed text-ink3">{t("teams.graphHint", lang)}</p>
              <div className="mt-2 rounded-md border border-accent/40 bg-accent/5 px-2 py-1.5">
                <div className="truncate text-[10.5px] font-medium text-ink2">
                  {t("teams.lead", lang)} · {selected.goal || "—"}
                </div>
              </div>
              <div className="ml-2 border-l border-line pl-2.5">
                {(selected.members ?? []).map((member, i) => (
                  <div key={`graph-${member.agent ?? "member"}-${i}`} className="relative pb-1.5 last:pb-0">
                    <span className="absolute -left-[13px] top-2 text-[10px] text-ink3">└</span>
                    <div
                      className={cls(
                        "rounded border px-2 py-1.5",
                        member.ok === false ? "border-err/40 bg-err/5" : "border-line bg-panel2",
                      )}
                    >
                      <div className="flex items-center gap-1.5">
                        {member.ok === false ? (
                          <IconX size={10} className="text-err" />
                        ) : (
                          <IconCheck size={10} className="text-ok" />
                        )}
                        <span className="text-[10.5px] font-medium text-ink2">
                          {member.agent || `#${i + 1}`}
                        </span>
                        <span className="ml-auto font-mono text-[9.5px] text-ink3">
                          {member.tools?.length ?? 0} {t("teams.tools", lang)}
                        </span>
                      </div>
                      <ToolChips tools={member.tools} empty={t("teams.noTools", lang)} />
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="mt-2 space-y-1.5">
              {(selected.members ?? []).map((member, i) => (
                <div key={`${member.agent ?? "member"}-${i}`} className="rounded bg-panel px-2 py-1.5">
                  <div className="flex items-center gap-1.5">
                    {member.ok ? <IconCheck size={10} className="text-ok" /> : <IconX size={10} className="text-err" />}
                    <span className="text-[10.5px] font-medium text-ink2">{member.agent || `#${i + 1}`}</span>
                    <span className="ml-auto font-mono text-[9.5px] text-ink3">#{member.index ?? i}</span>
                  </div>
                  {member.brief && <div className="mt-0.5 text-[10px] text-ink3">{member.brief}</div>}
                  {member.error ? (
                    <div className="mt-0.5 text-[10px] text-err">{member.error}</div>
                  ) : (
                    <div className="mt-0.5 whitespace-pre-wrap text-[10px] text-ink2">
                      {member.summary || t("teams.noSummary", lang)}
                    </div>
                  )}
                  <div className="mt-0.5 font-mono text-[9.5px] text-ink3">{usageText(member.usage)}</div>
                </div>
              ))}
            </div>

            {(selected.errors ?? []).length > 0 && (
              <div className="mt-2 rounded bg-panel px-2 py-1.5 text-[10px] text-err">
                <div className="font-medium">{t("teams.errors", lang)}</div>
                {(selected.errors ?? []).map((error, i) => <div key={i}>{error}</div>)}
              </div>
            )}

            {selected.shared_context && (
              <details className="mt-2 rounded bg-panel px-2 py-1.5 text-[10px] text-ink3">
                <summary className="cursor-pointer">{t("teams.sharedContext", lang)}</summary>
                <pre className="mt-1 max-h-32 overflow-auto whitespace-pre-wrap font-mono text-[9.5px]">{selected.shared_context}</pre>
              </details>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
