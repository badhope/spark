import { memo, useEffect, useState } from "react"
import type { SubtaskTrace, ToolCallState } from "../store/chatStore"
import { cls, formatElapsed, Spinner } from "./ui"
import { IconCheck, IconChevronRight, IconClock, IconCommand, IconCopy, IconFile, IconFolder, IconGlobe, IconSearch, IconTerminal, IconX } from "./icons"
import { DiffView } from "./DiffView"
import { useUiStore } from "../store/uiStore"
import { t } from "../i18n"

function useCopy(text: string) {
  const [copied, setCopied] = useState(false)
  function copy() {
    navigator.clipboard?.writeText(text).catch(() => {})
    setCopied(true)
    window.setTimeout(() => setCopied(false), 1400)
  }
  return { copied, copy }
}

/** 工具 → 卡片类型分发（IDE 工件语义） */
type CardKind = "diff" | "terminal" | "subagent" | "web" | "image" | "default"

const isSubagentTool = (name: string) => name === "task" || name === "team"

function toolKind(name: string, resultText: string): CardKind {
  const n = name.toLowerCase()
  if (n === "generate_image" || n === "edit_image") return "image"
  if (n === "git_diff" || n === "apply_patch" || n === "write_file") return "diff"
  if (n.includes("shell") || n.startsWith("bg_") || n === "run_tests") return "terminal"
  if (isSubagentTool(n)) return "subagent"
  if (n.includes("web") || n.includes("search") || n === "browse") return "web"
  if (looksLikeDiff(resultText)) return "diff"
  return "default"
}

function toolIcon(name: string) {
  const n = name.toLowerCase()
  if (n.includes("shell") || n.startsWith("bg_") || n === "run_tests") return <IconTerminal size={13} />
  if (n.includes("search") || n.includes("grep") || n.includes("glob")) return <IconSearch size={13} />
  if (n.includes("git") || n.includes("worktree")) return <IconFolder size={13} />
  if (n.includes("web") || n === "browse") return <IconGlobe size={13} />
  if (n === "task" || n === "team") return <IconCommand size={13} />
  return <IconFile size={13} />
}

/** 参数摘要：优先 path/command/file 等关键字段 */
function subtaskArgSummary(args: unknown, lang: "zh" | "en" = "zh"): string {
  if (typeof args !== "object" || args === null) return ""
  const a = args as Record<string, unknown>
  const tasks = a.tasks
  if (Array.isArray(tasks)) return t("tool.subtaskCount", lang, { n: tasks.length })
  const members = a.members
  if (Array.isArray(members)) return t("tool.teamMembers", lang, { n: members.length })
  if (typeof a.goal === "string") return a.goal.slice(0, 60)
  if (typeof a.prompt === "string") return a.prompt.slice(0, 60)
  return argSummary(args)
}

function argSummary(args: unknown): string {
  if (typeof args !== "object" || args === null) return ""
  const a = args as Record<string, unknown>
  const pick = a.path ?? a.file ?? a.command ?? a.pattern ?? a.query ?? a.url ?? a.name
  if (typeof pick === "string" && pick) return pick
  const json = JSON.stringify(a)
  return json.length > 80 ? json.slice(0, 80) + "…" : json
}

function looksLikeDiff(text: string): boolean {
  const lines = text.split("\n")
  return lines.some((l) => l.startsWith("@@")) && (lines.some((l) => l.startsWith("+")) || lines.some((l) => l.startsWith("-")))
}

function imageUrlsOf(tool: ToolCallState): string[] {
  let result = tool.result as unknown
  // History reloads persist tool output as JSON text, while a live SSE
  // frame carries the already-decoded payload. Parse the former so an
  // expanded image card still previews its result after a reload instead
  // of falling back to the raw JSON block.
  if (typeof result === "string") {
    try {
      result = JSON.parse(result)
    } catch {
      return []
    }
  }
  if (!result || typeof result !== "object") return []
  const payload = (result as { payload?: unknown }).payload ?? result
  const images = (payload as { images?: unknown }).images
  if (!Array.isArray(images)) return []
  return images
    .map((item) => (typeof item === "string" ? item : (item as { url?: string })?.url))
    .filter((url): url is string => typeof url === "string" && url.length > 0)
}

function resultTextOf(tool: ToolCallState): string {
  const { result } = tool
  if (result === undefined) return ""
  if (typeof result === "string") return result
  try {
    return JSON.stringify(result, null, 2)
  } catch {
    return String(result)
  }
}

/**
 * 子代理轨迹列表。
 *
 * 之前每行只有 "#1 thinking 1.2k chars" —— 看不出这个子任务**在做什么**，
 * 并行三个的时候完全无法对应。现在带上收到的任务描述（subtask_start 就有，
 * 只是一直没存），并把字符数换成更直观的进度与工具调用次数。
 */
function SubtaskTraceList({ traces }: { traces: SubtaskTrace[] }) {
  const lang = useUiStore((s) => s.lang)
  return (
    <div className="mb-2 flex flex-col gap-1.5">
      {traces.map((s) => {
        const running = s.phase !== "done"
        return (
          <div
            key={s.index}
            className={cls(
              "rounded-md border px-2.5 py-1.5 text-[11px] transition-colors duration-150",
              running ? "border-accent/35 bg-accent-soft/30" : "border-line bg-panel2",
            )}
          >
            <div className="flex items-center gap-2">
              <span className="flex h-4 w-4 shrink-0 items-center justify-center rounded-[4px] bg-hover font-mono text-[9px] font-semibold text-ink2">
                {s.index + 1}
              </span>
              {s.agent && (
                <span className="shrink-0 rounded-[4px] bg-accent-soft px-1 py-px font-mono text-[9.5px] text-accent">
                  {s.agent}
                </span>
              )}
              <span className={cls("shrink-0 font-medium", running ? "text-accent" : "text-ok")}>
                {s.phase === "done"
                  ? t("subtask.done", lang)
                  : t(s.phase === "thinking" ? "subtask.thinking" : "subtask.answering", lang)}
              </span>
              {s.retry && (
                <span
                  className="shrink-0 rounded-[4px] bg-warn/12 px-1 py-px text-[9px] font-medium text-warn"
                  title={s.retry.reason || `${s.retry.fromModel} → ${s.retry.toModel}`}
                >
                  {t("subtask.retry", lang, { n: s.retry.attempt })}
                </span>
              )}
              <span className="ml-auto flex shrink-0 gap-2.5 font-mono text-[9.5px] text-ink3">
                <span title={t("subtask.thinkingChars", lang, { n: s.thinkingChars })}>
                  {s.thinkingChars > 0 ? `${(s.thinkingChars / 1000).toFixed(1)}k` : "—"}
                </span>
                <span title={t("subtask.toolCount", lang, { n: s.tools })}>
                  {t("subtask.toolShort", lang, { n: s.tools })}
                </span>
                {s.durationMs !== undefined && (
                  <span className="text-ok" title={t("subtask.duration", lang)}>
                    {formatElapsed(s.durationMs)}
                  </span>
                )}
              </span>
            </div>
            {s.prompt && (
              <p className="mt-1 line-clamp-2 text-[10.5px] leading-snug text-ink3" title={s.prompt}>
                {s.prompt}
              </p>
            )}
            {running && (
              <div className="mt-1.5 h-0.5 overflow-hidden rounded-full bg-line">
                <div className="h-full w-1/3 rounded-full bg-accent" style={{ animation: "sweep 1.6s ease-in-out infinite" }} />
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}

function SubagentCard({ resultText }: { resultText: string }) {
  // task / team 工具返回子代理结构：team 带 members（每名成员的摘要），
  // task 带 summary/summaries。尽量展示语义化信息，解析失败再回退原文。
  const lang = useUiStore((s) => s.lang)
  let obj: Record<string, unknown> | null = null
  try {
    obj = JSON.parse(resultText)
  } catch {
    /* 非 JSON 直接文本展示 */
  }
  if (obj && Array.isArray(obj.members)) {
    const members = obj.members as Record<string, unknown>[]
    return (
      <div className="flex flex-col gap-1.5 rounded-md bg-code px-3 py-2.5 font-mono text-[11px] text-ink2">
        {members.map((member, index) => (
          <div key={index} className="flex flex-col gap-0.5">
            <span className="font-semibold text-ink">
              {String(member.agent ?? `member ${index + 1}`)}
              {member.ok === false ? ` · ${t("subtask.failed", lang)}` : ""}
            </span>
            <span className="whitespace-pre-wrap break-all">
              {String(member.summary ?? member.error ?? "")}
            </span>
          </div>
        ))}
      </div>
    )
  }
  const summary = obj ? (obj.summary ?? obj.result ?? obj.output ?? obj.summaries) : null
  return (
    <div className="rounded-md bg-code px-3 py-2.5 font-mono text-[11px] whitespace-pre-wrap break-all text-ink2">
      {typeof summary === "string"
        ? summary
        : Array.isArray(summary)
          ? summary.join("\n\n")
          : resultText.slice(0, 1200)}
    </div>
  )
}

export const ToolBlock = memo(function ToolBlock({ tool }: { tool: ToolCallState }) {
  const [open, setOpen] = useState(false)
  const lang = useUiStore((s) => s.lang)
  const { name, status, arguments: args, durationMs } = tool
  const running = status === "running"
  const waiting = status === "waiting"
  const failed = status === "error" || status === "denied" || status === "blocked"
  // 失败/拒绝/拦截时直接摊开参数与结果；用户手动收起后不会反复弹开。
  useEffect(() => {
    if (failed) setOpen(true)
  }, [failed, tool.id])
  const resultText = resultTextOf(tool)
  const kind = toolKind(name, resultText)
  const imageUrls = imageUrlsOf(tool)
  const { copied, copy } = useCopy(resultText)

  return (
    <div
      className={cls(
        "my-1.5 overflow-hidden rounded-lg border bg-panel transition-[border-color,box-shadow]",
        waiting
          ? "border-warn/45"
          : running
            ? "tool-running border-line2"
            : status === "ok"
              ? "border-line"
              : "border-err/40",
      )}
    >
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className={cls(
          "flex w-full items-center gap-2 px-3 py-2 text-left transition-colors",
          running ? "bg-panel" : "bg-panel hover:bg-hover",
        )}
        aria-expanded={open}
      >
        <span className={cls("shrink-0 text-ink3 transition-transform", open && "rotate-90")}>
          <IconChevronRight size={12} />
        </span>
        <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-hover text-ink2">{toolIcon(name)}</span>
        <span className="font-mono text-xs font-semibold text-ink">{name}</span>
        <span className="min-w-0 truncate font-mono text-[11px] text-ink3">
          {isSubagentTool(name) ? subtaskArgSummary(args, lang) : argSummary(args)}
        </span>
        <span className="ml-auto flex shrink-0 items-center gap-1.5">
          {waiting ? (
            <>
              <IconClock size={12} className="text-warn" />
              <span className="text-[11px] text-warn">{t("tool.status.waiting", lang)}</span>
            </>
          ) : running ? (
            <>
              <Spinner size={11} className="text-accent" />
              <span className="text-[11px] text-ink2">{t("common.running", lang)}</span>
            </>
          ) : status === "ok" ? (
            <>
              <IconCheck size={12} className="text-ok" />
              <span className="text-[11px] text-ok">{t("common.completed", lang)}</span>
            </>
          ) : (
            <>
              {status === "cancelled" ? (
                <IconX size={12} className="text-ink3" />
              ) : (
                <IconX size={12} className="text-err" />
              )}
              <span className={cls("text-[11px]", status === "cancelled" ? "text-ink3" : "text-err")}>
                {t(
                  status === "denied"
                    ? "tool.status.denied"
                    : status === "blocked"
                      ? "tool.status.blocked"
                      : status === "cancelled"
                        ? "tool.status.cancelled"
                        : "common.failed",
                  lang,
                )}
              </span>
            </>
          )}
          {!running && !waiting && durationMs !== undefined && <span className="font-mono text-[10px] text-ink3">{(durationMs / 1000).toFixed(1)}s</span>}
        </span>
      </button>

      {open && (
        <div className="anim-fade border-t border-line px-3 py-2.5">
          {tool.subtasks && tool.subtasks.length > 0 && <SubtaskTraceList traces={tool.subtasks} />}
          <div className="mb-1 text-[10px] font-semibold tracking-wider text-ink3 uppercase">{t("common.args", lang)}</div>
          <pre className="max-h-56 overflow-auto rounded-md bg-code p-2.5 font-mono text-[11px] leading-relaxed whitespace-pre-wrap break-all text-ink2">
            {JSON.stringify(args, null, 2)}
          </pre>

          {resultText && (
            <>
              <div className="mt-2 mb-1 flex items-center gap-2">
                <div className="flex-1 text-[10px] font-semibold tracking-wider text-ink3 uppercase">
                  {t("tool.result", lang)}{resultText.length > 6000 ? t("tool.truncated", lang, { n: resultText.length }) : ""}
                </div>
                <button
                  type="button"
                  onClick={copy}
                  title={copied ? t("common.copied", lang) : t("common.copy", lang)}
                  aria-label={copied ? t("common.copied", lang) : t("common.copy", lang)}
                  className="flex h-5 shrink-0 items-center gap-1 rounded px-1.5 text-[9.5px] text-ink3 transition-colors hover:bg-hover hover:text-ink"
                >
                  {copied ? <IconCheck size={11} /> : <IconCopy size={11} />}
                  <span>{copied ? t("common.copied", lang) : t("common.copy", lang)}</span>
                </button>
              </div>

              {kind === "image" && imageUrls.length > 0 ? (
                <div className="flex flex-wrap gap-2">
                  {imageUrls.map((url) => (
                    <a key={url} href={url} target="_blank" rel="noreferrer" className="block overflow-hidden rounded-lg border border-line">
                      <img src={url} alt="generated" loading="lazy" className="max-h-72 max-w-full object-contain" />
                    </a>
                  ))}
                </div>
              ) : kind === "diff" ? (
                <DiffView diff={resultText} />
              ) : kind === "terminal" ? (
                <div className="overflow-hidden rounded-lg border border-line bg-code">
                  <div className="flex items-center gap-1.5 border-b border-line bg-panel px-3 py-1.5">
                    <span className="h-2 w-2 rounded-full bg-err/70" />
                    <span className="h-2 w-2 rounded-full bg-warn/70" />
                    <span className="h-2 w-2 rounded-full bg-ok/70" />
                    <span className="ml-1 font-mono text-[10px] text-ink3">{name}</span>
                  </div>
                  <pre className="max-h-72 overflow-auto p-3 font-mono text-[11px] leading-relaxed whitespace-pre-wrap break-all text-ink2">
                    {resultText.slice(0, 6000)}
                  </pre>
                </div>
              ) : kind === "subagent" ? (
                <SubagentCard resultText={resultText} />
              ) : (
                <pre className="max-h-72 overflow-auto rounded-md bg-code p-2.5 font-mono text-[11px] leading-relaxed whitespace-pre-wrap break-all text-ink2">
                  {resultText.slice(0, 6000)}
                </pre>
              )}
            </>
          )}
        </div>
      )}
    </div>
  )
})

export default ToolBlock
