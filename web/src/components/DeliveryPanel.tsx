import { useCallback, useEffect, useState } from "react"
import {
  fetchDeliveries,
  fetchDeliveryMarkdown,
  updateDeliveryStatus,
  type DeliveryRow,
  type DeliveryStatus,
} from "../deliveriesApi"
import { fetchQueueSnapshot, type QueueTask } from "../queueApi"
import { t, type TranslationKey } from "../i18n"
import { useUiStore } from "../store/uiStore"
import { IconArchive, IconCheck, IconChevronRight, IconClock, IconDownload, IconRefresh, IconX } from "./icons"
import { Badge, Button, Spinner, cls } from "./ui"

const STATUS_KEY: Record<string, TranslationKey> = {
  review: "delivery.status.review",
  accepted: "delivery.status.accepted",
  rejected: "delivery.status.rejected",
  rolled_back: "delivery.status.rolledBack",
}

const STATUS_TONE: Record<string, "neutral" | "ok" | "err" | "warn"> = {
  review: "warn",
  accepted: "ok",
  rejected: "err",
  rolled_back: "neutral",
}

const TASK_STATUS_KEY: Record<string, TranslationKey> = {
  queued: "delivery.task.queued",
  running: "delivery.task.running",
  ok: "delivery.task.ok",
  failed: "delivery.task.failed",
  cancelled: "delivery.task.cancelled",
}

const TASK_STATUS_TONE: Record<string, "neutral" | "ok" | "err" | "warn" | "accent"> = {
  queued: "neutral",
  running: "accent",
  ok: "ok",
  failed: "err",
  cancelled: "neutral",
}

function formatTime(ts?: number): string {
  if (!ts) return ""
  return new Date(ts * 1000).toLocaleString(undefined, { hour12: false })
}

function safeFileName(row: DeliveryRow): string {
  const title = (row.title || "delivery").replace(/[\\/:*?"<>|]/g, "-").slice(0, 60)
  return `delivery-${title}-${row.id.slice(0, 6) || "note"}.md`
}

/** 交付账本：本工作区最近 50 条任务回执，只读展示并提供 Markdown 导出。 */
export default function DeliveryPanel({ active = true, compact = false }: { active?: boolean; compact?: boolean }) {
  const lang = useUiStore((s) => s.lang)
  const requestConfirm = useUiStore((s) => s.requestConfirm)
  const [rows, setRows] = useState<DeliveryRow[] | null>(null)
  const [tasks, setTasks] = useState<QueueTask[] | null>(null)
  const [queuePaused, setQueuePaused] = useState(false)
  const [queueCounts, setQueueCounts] = useState<Record<string, number>>({})
  const [queueError, setQueueError] = useState("")
  const [busy, setBusy] = useState(false)
  const [expanded, setExpanded] = useState<string | null>(null)
  const [expandedTask, setExpandedTask] = useState<string | null>(null)
  const [exporting, setExporting] = useState<string | null>(null)
  const [updating, setUpdating] = useState<string | null>(null)
  const [error, setError] = useState("")
  const [notice, setNotice] = useState("")

  const load = useCallback(async () => {
    setBusy(true)
    setError("")
    setNotice("")
    setQueueError("")
    try {
      const snapshotPromise = fetchQueueSnapshot().catch((e) => {
        setQueueError(e instanceof Error ? e.message : String(e))
        return null
      })
      const [deliveryRows, snapshot] = await Promise.all([fetchDeliveries(), snapshotPromise])
      setRows(deliveryRows)
      if (snapshot) {
        setTasks(snapshot.tasks ?? [])
        setQueuePaused(Boolean(snapshot.paused))
        setQueueCounts(snapshot.counts ?? {})
      } else {
        setTasks(null)
        setQueuePaused(false)
        setQueueCounts({})
      }
    } catch (e) {
      setError(t("delivery.loadFailed", lang, { msg: e instanceof Error ? e.message : String(e) }))
      setRows(null)
    } finally {
      setBusy(false)
    }
  }, [lang])

  useEffect(() => {
    if (active) void load()
  }, [active, load])

  async function exportOne(row: DeliveryRow) {
    setExporting(row.id)
    setError("")
    setNotice("")
    try {
      const markdown = await fetchDeliveryMarkdown(row.id)
      const blob = new Blob([markdown], { type: "text/markdown;charset=utf-8" })
      const url = URL.createObjectURL(blob)
      const anchor = document.createElement("a")
      anchor.href = url
      anchor.download = safeFileName(row)
      anchor.click()
      URL.revokeObjectURL(url)
      setNotice(t("delivery.exported", lang))
    } catch (e) {
      setError(t("delivery.exportFailed", lang, { msg: e instanceof Error ? e.message : String(e) }))
    } finally {
      setExporting(null)
    }
  }

  async function applyStatus(row: DeliveryRow, status: DeliveryStatus) {
    setUpdating(row.id)
    setError("")
    setNotice("")
    try {
      await updateDeliveryStatus(row.id, status)
      setRows((prev) => prev?.map((item) => (item.id === row.id ? { ...item, status } : item)) ?? prev)
    } catch (e) {
      setError(t("delivery.updateFailed", lang, { msg: e instanceof Error ? e.message : String(e) }))
    } finally {
      setUpdating(null)
    }
  }

  function askStatus(row: DeliveryRow, status: DeliveryStatus) {
    const accepted = status === "accepted"
    requestConfirm({
      title: t(accepted ? "delivery.acceptTitle" : "delivery.rejectTitle", lang),
      message: t(accepted ? "delivery.acceptMessage" : "delivery.rejectMessage", lang),
      confirmLabel: t(accepted ? "delivery.accept" : "delivery.reject", lang),
      danger: !accepted,
      onConfirm: () => void applyStatus(row, status),
    })
  }

  function openLinkedDelivery(id: string) {
    setExpanded(id)
    requestAnimationFrame(() => {
      document.getElementById(`delivery-${id}`)?.scrollIntoView({ block: "nearest", behavior: "smooth" })
    })
  }

  const reviewCount = (rows ?? []).filter((row) => row.status === "review").length
  const deliveryBySession = new Map<string, DeliveryRow>()
  for (const row of rows ?? []) {
    if (row.session_id && !deliveryBySession.has(row.session_id)) deliveryBySession.set(row.session_id, row)
  }
  const countOf = (status: string) =>
    queueCounts[status] ?? (tasks ?? []).filter((task) => task.status === status).length
  const queuedCount = countOf("queued")
  const runningCount = countOf("running")
  const doneCount = countOf("ok")
  const failedCount = countOf("failed")
  const taskRows = (tasks ?? []).slice(0, 5)

  const taskTitleText = compact ? "text-[12px]" : "text-[11px]"
  const taskMetaText = compact ? "text-[10.5px]" : "text-[9.5px]"
  const taskBodyText = compact ? "text-[12px]" : "text-[10.5px]"

  return (
    <div className="flex min-h-0 flex-1 flex-col" data-testid="delivery-panel">
      <div className="flex items-center gap-2 border-b border-line px-3 py-2">
        <IconArchive size={13} className="text-accent" />
        {compact ? (
          <p className="min-w-0 flex-1 truncate text-[10px] text-ink3">{t("delivery.desc", lang)}</p>
        ) : (
          <div className="min-w-0 flex-1">
            <p className="truncate text-[12.5px] font-semibold text-ink">{t("delivery.title", lang)}</p>
            <p className="truncate text-[10px] text-ink3">{t("delivery.desc", lang)}</p>
          </div>
        )}
        {rows !== null && (
          <span className="shrink-0 text-[10px] text-ink3">
            {t("delivery.reviewSummary", lang, { n: reviewCount, total: rows.length })}
          </span>
        )}
        <button
          type="button"
          onClick={() => void load()}
          disabled={busy}
          title={t("delivery.refresh", lang)}
          aria-label={t("delivery.refresh", lang)}
          className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-ink3 transition-colors hover:bg-hover hover:text-ink disabled:opacity-40"
        >
          {busy ? <Spinner size={11} /> : <IconRefresh size={12} />}
        </button>
      </div>

      {error && <p className="border-b border-err/20 bg-err/5 px-3 py-2 text-[11px] text-err">{error}</p>}
      {notice && <p className="border-b border-ok/20 bg-ok/5 px-3 py-2 text-[11px] text-ok">{notice}</p>}

      <div className="border-b border-line px-3 py-2" data-testid="delivery-task-queue">
        <div className={cls("flex min-w-0 items-center gap-1.5", compact && "flex-wrap")}>
          <IconClock size={11} className="shrink-0 text-ink3" />
          <p className="shrink-0 text-[10.5px] font-semibold text-ink2">{t("delivery.queue", lang)}</p>
          {queuePaused && <Badge tone="warn">{t("delivery.queuePaused", lang)}</Badge>}
          <span className={cls("font-mono text-ink3", compact ? "w-full pl-[17px] text-right text-[10px]" : "ml-auto truncate text-[9.5px]")}>
            {t("delivery.queueCounts", lang, {
              queued: queuedCount,
              running: runningCount,
              ok: doneCount,
              failed: failedCount,
            })}
          </span>
        </div>
        {tasks === null ? (
          <p className={cls("mt-1 text-[10.5px]", queueError ? "text-warn" : "text-ink3")} title={queueError}>
            {queueError ? t("delivery.queueUnavailable", lang) : t("delivery.queueLoading", lang)}
          </p>
        ) : tasks.length === 0 ? (
          <div className="mt-1">
            <p className="text-[10.5px] text-ink3">{t("delivery.queueEmpty", lang)}</p>
            <p className="mt-0.5 text-[10px] leading-relaxed text-ink3">{t("delivery.queueHint", lang)}</p>
          </div>
        ) : (
          <ul className="mt-1.5 flex flex-col gap-1">
            {taskRows.map((task) => {
              const title = task.title || (task.prompt ?? "").slice(0, 80) || task.id
              const linkedDelivery = task.session_id ? deliveryBySession.get(task.session_id) : undefined
              const openTask = expandedTask === task.id
              const taskCost = typeof task.cost_usd === "number" && task.cost_usd > 0 ? task.cost_usd.toFixed(4) : ""
              return (
                <li
                  key={task.id}
                  data-testid="delivery-task-row"
                  className="overflow-hidden rounded-md bg-panel3/50"
                >
                  <button
                    type="button"
                    data-testid="delivery-task-summary"
                    onClick={() => setExpandedTask(openTask ? null : task.id)}
                    aria-expanded={openTask}
                    className="flex w-full min-w-0 items-center gap-1.5 px-2 py-1.5 text-left transition-colors hover:bg-hover"
                  >
                    <span className={cls("shrink-0 text-ink3 transition-transform", openTask && "rotate-90")}>
                      <IconChevronRight size={10} />
                    </span>
                    <Badge tone={TASK_STATUS_TONE[task.status] ?? "neutral"}>
                      {t(TASK_STATUS_KEY[task.status] ?? "delivery.task.unknown", lang)}
                    </Badge>
                    <span className={cls("min-w-0 flex-1 truncate text-ink2", taskTitleText)} title={title}>
                      {title}
                    </span>
                    {(task.attempts ?? 0) > 1 && (
                      <span className={cls("shrink-0 text-warn", taskMetaText)}>
                        {t("delivery.taskAttempts", lang, { n: task.attempts ?? 1 })}
                      </span>
                    )}
                    {linkedDelivery && (
                      <span className={cls("shrink-0 text-accent", taskMetaText)} title={linkedDelivery.title}>
                        {t("workbench.delivery", lang)}
                      </span>
                    )}
                    <span className={cls("shrink-0 font-mono text-ink3", taskMetaText)}>{formatTime(task.created_at)}</span>
                  </button>
                  {openTask && (
                    <div data-testid="delivery-task-detail" className="anim-fade border-t border-line px-2.5 py-2">
                      {task.prompt && (
                        <div>
                          <p className={cls("font-semibold uppercase tracking-wide text-ink3", taskMetaText)}>
                            {t("delivery.taskPrompt", lang)}
                          </p>
                          <p className={cls("mt-0.5 whitespace-pre-wrap break-words leading-relaxed text-ink2", taskBodyText)}>
                            {task.prompt}
                          </p>
                        </div>
                      )}
                      {task.error && (
                        <div className="mt-2">
                          <p className={cls("font-semibold uppercase tracking-wide text-err", taskMetaText)}>
                            {t("delivery.taskError", lang)}
                          </p>
                          <p className={cls("mt-0.5 whitespace-pre-wrap break-words leading-relaxed text-err/90", taskBodyText)}>
                            {task.error}
                          </p>
                        </div>
                      )}
                      {task.result && (
                        <div className="mt-2">
                          <p className={cls("font-semibold uppercase tracking-wide text-ink3", taskMetaText)}>
                            {t("delivery.taskResult", lang)}
                          </p>
                          <p className={cls("mt-0.5 whitespace-pre-wrap break-words leading-relaxed text-ink2", taskBodyText)}>
                            {task.result}
                          </p>
                        </div>
                      )}
                      <div className={cls("mt-2 flex flex-col gap-0.5 text-ink3", taskMetaText)}>
                        {task.workdir && (
                          <p className="min-w-0 truncate" title={task.workdir}>
                            <span className="text-ink3">{t("delivery.taskWorkdir", lang)} </span>
                            <span className="font-mono text-ink2">{task.workdir}</span>
                          </p>
                        )}
                        {task.session_id && (
                          <p className="font-mono" title={task.session_id}>
                            <span className="font-sans text-ink3">{t("delivery.taskSession", lang)} </span>
                            {task.session_id.slice(0, 12)}
                          </p>
                        )}
                        {(taskCost || task.finished_at) && (
                          <p>
                            {taskCost && <span>{t("delivery.taskCost", lang, { cost: `$${taskCost}` })}</span>}
                            {taskCost && task.finished_at && <span className="mx-1.5 text-ink3">·</span>}
                            {task.finished_at && <span className="font-mono">{formatTime(task.finished_at)}</span>}
                          </p>
                        )}
                      </div>
                      {linkedDelivery && (
                        <button
                          type="button"
                          onClick={() => openLinkedDelivery(linkedDelivery.id)}
                          className="mt-2 flex items-center gap-1 rounded-md px-1.5 py-1 text-[10px] text-accent transition-colors hover:bg-accent-soft"
                        >
                          {t("delivery.taskOpenDelivery", lang)}
                          <IconChevronRight size={10} />
                        </button>
                      )}
                    </div>
                  )}
                </li>
              )
            })}
          </ul>
        )}
      </div>

      <div className="min-h-0 flex-1 overflow-auto p-2">
        {rows === null && busy ? (
          <p className="px-2 py-2 text-[11px] text-ink3">{t("common.loading", lang)}</p>
        ) : rows !== null && rows.length === 0 ? (
          <div className="flex flex-col items-center gap-1.5 px-2 py-10 text-center">
            <IconArchive size={22} className="text-ink3 opacity-60" />
            <p className="text-[12px] font-medium text-ink2">{t("delivery.empty", lang)}</p>
            <p className="max-w-[250px] text-[11px] leading-relaxed text-ink3">{t("delivery.emptyHint", lang)}</p>
          </div>
        ) : (
          <div className="flex flex-col gap-2">
            {(rows ?? []).map((row) => {
              const files = row.files ?? []
              const tests = row.tests ?? []
              const passed = tests.filter((test) => test.ok).length
              const open = expanded === row.id
              const statusKey = STATUS_KEY[row.status] ?? "delivery.status.unknown"
              const cost = row.cost ?? {}
              const calls = typeof cost.calls === "number" ? cost.calls : 0
              const costUsd = typeof cost.cost_usd === "number" ? cost.cost_usd.toFixed(4) : "—"
              return (
                <div
                  key={row.id}
                  id={`delivery-${row.id}`}
                  data-testid="delivery-row"
                  className="overflow-hidden rounded-lg border border-line bg-panel2/40"
                >
                  <button
                    type="button"
                    onClick={() => setExpanded(open ? null : row.id)}
                    aria-expanded={open}
                    className="flex w-full items-start gap-2 px-2.5 py-2 text-left transition-colors hover:bg-hover"
                  >
                    <span className={cls("mt-0.5 shrink-0 text-ink3 transition-transform", open && "rotate-90")}>
                      <IconChevronRight size={12} />
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="flex min-w-0 items-center gap-1.5">
                        <span className="min-w-0 flex-1 truncate text-[12px] font-medium text-ink">{row.title}</span>
                        <Badge tone={STATUS_TONE[row.status] ?? "neutral"}>{t(statusKey, lang)}</Badge>
                      </span>
                      <span className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[10px] text-ink3">
                        <span>{t("delivery.files", lang, { n: files.length })}</span>
                        <span>{tests.length ? t("delivery.tests", lang, { passed, total: tests.length }) : t("delivery.noTests", lang)}</span>
                        {row.privacy?.mode && (
                          <span className="text-accent">{t(row.privacy.mode === "local" ? "delivery.privacyLocal" : "delivery.privacyRemote", lang)}</span>
                        )}
                        <span className="ml-auto font-mono">{formatTime(row.created_at)}</span>
                      </span>
                    </span>
                  </button>

                  {open && (
                    <div className="anim-fade border-t border-line px-3 py-2.5">
                      {row.summary && (
                        <div className="mb-2">
                          <p className="text-[10px] font-semibold uppercase tracking-wide text-ink3">{t("delivery.summary", lang)}</p>
                          <p className="mt-0.5 whitespace-pre-wrap break-words text-[11.5px] leading-relaxed text-ink2">{row.summary}</p>
                        </div>
                      )}

                      <div className="grid grid-cols-1 gap-2">
                        <div>
                          <p className="text-[10px] font-semibold uppercase tracking-wide text-ink3">{t("delivery.filesTitle", lang)}</p>
                          {files.length ? (
                            <ul className="mt-0.5 flex flex-col gap-0.5">
                              {files.slice(0, 8).map((file, index) => (
                                <li key={`${file.code}-${file.path}-${index}`} className="truncate font-mono text-[10.5px] text-ink2" title={file.path}>
                                  <span className="text-accent">{file.code || "M"}</span> {file.path || "—"}
                                </li>
                              ))}
                              {files.length > 8 && <li className="text-[10px] text-ink3">+{files.length - 8}</li>}
                            </ul>
                          ) : (
                            <p className="mt-0.5 text-[10.5px] text-ink3">{t("delivery.noFiles", lang)}</p>
                          )}
                        </div>
                        <div>
                          <p className="text-[10px] font-semibold uppercase tracking-wide text-ink3">{t("delivery.testsTitle", lang)}</p>
                          {tests.length ? (
                            <ul className="mt-0.5 flex flex-col gap-0.5">
                              {tests.slice(0, 5).map((test, index) => (
                                <li key={`${test.command}-${index}`} className="flex min-w-0 items-center gap-1 text-[10.5px] text-ink2">
                                  {test.ok ? <IconCheck size={10} className="shrink-0 text-ok" /> : <IconX size={10} className="shrink-0 text-err" />}
                                  <span className="truncate font-mono" title={test.command || test.name}>{test.command || test.name || "—"}</span>
                                </li>
                              ))}
                              {tests.length > 5 && <li className="text-[10px] text-ink3">+{tests.length - 5}</li>}
                            </ul>
                          ) : (
                            <p className="mt-0.5 text-[10.5px] text-ink3">{t("delivery.noEvidence", lang)}</p>
                          )}
                        </div>
                      </div>

                      <div className={cls("mt-2 border-t border-line pt-2", compact ? "flex flex-col gap-2" : "flex flex-wrap items-center gap-2")}>
                        <div className={cls("flex flex-wrap items-center gap-x-2 gap-y-0.5 text-ink3", compact ? "text-[10.5px]" : "text-[10px]")}>
                          <span>{t("delivery.approvalCount", lang, { n: (row.approvals ?? []).length })}</span>
                          <span>{t("delivery.costLine", lang, { calls, cost: costUsd })}</span>
                          {row.checkpoint_id != null && <span className="font-mono">#{String(row.checkpoint_id).slice(0, 8)}</span>}
                        </div>
                        <div className={cls("flex items-center gap-2", compact ? "w-full" : "ml-auto")}>
                          <button
                            type="button"
                            onClick={() => void exportOne(row)}
                            disabled={exporting === row.id}
                            className={cls("flex items-center gap-1 rounded-md px-1.5 py-1 text-[10.5px] text-accent transition-colors hover:bg-accent-soft disabled:opacity-40", compact && "mr-auto")}
                          >
                            {exporting === row.id ? <Spinner size={10} /> : <IconDownload size={11} />}
                            {t(exporting === row.id ? "delivery.exporting" : "delivery.export", lang)}
                          </button>
                          <div className="flex items-center gap-2">
                            {row.status === "review" && (
                              <>
                                <Button size="sm" variant="soft" onClick={() => askStatus(row, "accepted")} disabled={updating === row.id}>
                                  {t("delivery.accept", lang)}
                                </Button>
                                <Button size="sm" variant="danger" onClick={() => askStatus(row, "rejected")} disabled={updating === row.id}>
                                  {t("delivery.reject", lang)}
                                </Button>
                              </>
                            )}
                          </div>
                        </div>
                      </div>
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        )}
      </div>
    </div>
  )
}
