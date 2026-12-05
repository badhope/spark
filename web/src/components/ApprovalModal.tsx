import { memo, useEffect, useRef, useState } from "react"
import { useSessionStore } from "../store/sessionStore"
import { Button, cls, Spinner } from "./ui"
import { DiffView } from "./DiffView"
import { IconCheck, IconCopy, IconFileDiff, IconTerminal } from "./icons"
import { useUiStore } from "../store/uiStore"
import { t } from "../i18n"
import { assessApproval, type RiskLevel } from "../lib/approvalRisk"

const RISK_STYLE: Record<
  RiskLevel,
  { badge: string; icon: string; banner: string; dot: string }
> = {
  high: {
    badge: "bg-err/15 text-err",
    icon: "bg-err/15 text-err",
    banner: "border-err/30 bg-err/10 text-err",
    dot: "bg-err",
  },
  medium: {
    badge: "bg-warn/20 text-warn",
    icon: "bg-warn/15 text-warn",
    banner: "border-warn/30 bg-warn/10 text-warn",
    dot: "bg-warn",
  },
  low: {
    badge: "bg-ok/15 text-ok",
    icon: "bg-ok/15 text-ok",
    banner: "border-ok/30 bg-ok/10 text-ok",
    dot: "bg-ok",
  },
}

const TAG_LABEL = {
  command: "approval.tag.command",
  read: "approval.tag.read",
  write: "approval.tag.write",
  delete: "approval.tag.delete",
  network: "approval.tag.network",
  service: "approval.tag.service",
  subagent: "approval.tag.subagent",
  system: "approval.tag.system",
} as const

/**
 * Inline approval card above the composer.
 *
 * The chat stays visible while a tool waits, but the composer is withheld by
 * the shell, so the next action is unambiguous. Mobile keeps the same card at
 * the bottom with a taller scroll area; no backdrop and no viewport-wide modal.
 */
export const ApprovalCard = memo(function ApprovalCard() {
  const approval = useSessionStore((s) => s.approval)
  const busy = useSessionStore((s) => s.approvalBusy)
  const handleApproval = useSessionStore((s) => s.handleApproval)
  const plan = useSessionStore((s) => s.plan)
  const lang = useUiStore((s) => s.lang)
  const [showArgs, setShowArgs] = useState(false)
  const [copiedCmd, setCopiedCmd] = useState(false)
  const [denyMode, setDenyMode] = useState(false)
  const [denyNote, setDenyNote] = useState("")
  const denyRef = useRef<HTMLButtonElement>(null)
  const wasOpen = useRef(false)

  // Landing focus on the safe action makes keyboard/screen-reader use
  // deterministic without hiding the conversation behind a fake modal.
  useEffect(() => {
    if (approval && !wasOpen.current) {
      wasOpen.current = true
      const previous = document.activeElement as HTMLElement | null
      denyRef.current?.focus()
      return () => {
        wasOpen.current = false
        previous?.focus?.()
      }
    }
    if (!approval) wasOpen.current = false
    return undefined
  }, [approval])

  // A new approval must not inherit the previous one's expanded/deny state.
  useEffect(() => {
    setShowArgs(false)
    setCopiedCmd(false)
    setDenyMode(false)
    setDenyNote("")
  }, [approval?.info?.id, approval?.tool?.id])

  if (!approval) return null
  const { info, tool } = approval
  const isPlan = info.summary === "plan" && (!tool?.name || tool.name === "update_plan" || tool.name === "plan")
  const hasDiff = Boolean(info.diff && info.diff.trim())
  const diff = info.diff ? info.diff.replace(/^"|"$/g, "") : ""
  const args = info.arguments ?? (tool?.arguments as Record<string, unknown> | undefined)
  const hasArgs = Boolean(args && Object.keys(args).length > 0)
  const argText = hasArgs ? JSON.stringify(args, null, 2) : ""
  const risk = isPlan
    ? { level: "low" as RiskLevel, command: "", paths: [], tags: [] }
    : assessApproval({
        tool: tool?.name ?? info.tool,
        args,
        diff,
      })
  const style = RISK_STYLE[risk.level]
  const tags = risk.tags.filter((tag) => tag !== "system" || risk.level === "high")

  function copyCommand() {
    if (!risk.command) return
    navigator.clipboard?.writeText(risk.command).catch(() => {})
    setCopiedCmd(true)
    window.setTimeout(() => setCopiedCmd(false), 1400)
  }

  function submitDeny() {
    void handleApproval("deny", denyMode ? denyNote : "")
  }

  const primaryLabel = isPlan ? t("approval.approvePlan", lang) : t("approval.allowOnce", lang)

  return (
    <div className="shrink-0 border-t border-line bg-canvas/95 px-2.5 pb-[max(0.5rem,env(safe-area-inset-bottom))] pt-2 backdrop-blur sm:px-4">
      <div
        className="anim-fade-up mx-auto flex max-h-[62dvh] w-full max-w-3xl flex-col overflow-hidden rounded-xl border border-line bg-panel shadow-[var(--shadow)] sm:max-h-[56vh]"
        role="alert"
        aria-live="assertive"
        aria-label={t(isPlan ? "approval.planTitle" : "approval.title", lang)}
      >
        <div className="flex items-center gap-2 border-b border-line px-3 py-2 sm:px-3.5">
          <span className={cls("flex h-6 w-6 shrink-0 items-center justify-center rounded-md", style.icon)}>
            {risk.command ? (
              <IconTerminal size={14} />
            ) : hasDiff ? (
              <IconFileDiff size={14} />
            ) : (
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
                <path d="M12 9v4M12 17h.01" />
                <path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z" />
              </svg>
            )}
          </span>
          <span className="truncate text-sm font-semibold text-ink">
            {t(isPlan ? "approval.planTitle" : "approval.title", lang)}
          </span>
          {!isPlan && (
            <span className={cls("shrink-0 rounded-md px-2 py-0.5 text-[11px] font-semibold", style.badge)}>
              {t(`approval.risk.${risk.level}`, lang)}
            </span>
          )}
          <span className="ml-auto max-w-[42%] truncate rounded-md bg-hover px-2 py-0.5 font-mono text-[11px] text-ink2">
            {tool?.name ?? info.tool ?? ""}
          </span>
        </div>

        <div className="max-h-[44dvh] overflow-y-auto overscroll-contain px-3 py-2.5 sm:max-h-[40vh] sm:px-3.5">
          <div className={cls("flex items-start gap-2 rounded-lg border px-3 py-2 text-[12.5px] leading-snug", style.banner)}>
            <span className={cls("mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full", style.dot)} />
            <span>
              {isPlan ? t("approval.planNote", lang) : t(`approval.note.${risk.level}`, lang)}
            </span>
          </div>

          {isPlan && plan.length > 0 && (
            <ol className="mt-2 flex list-none flex-col gap-1.5">
              {plan.map((step, index) => (
                <li key={`${step.title}-${index}`} className="flex items-start gap-2 rounded-md bg-panel2 px-2.5 py-1.5 text-[12.5px] leading-snug text-ink2">
                  <span className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-hover font-mono text-[9.5px] text-ink3">
                    {index + 1}
                  </span>
                  <span className="min-w-0 break-words">{step.title}</span>
                </li>
              ))}
            </ol>
          )}

          {risk.command && (
            <div className="mt-2 overflow-hidden rounded-lg border border-line bg-code">
              <div className="flex items-center gap-2 border-b border-line bg-panel px-3 py-1.5">
                <span className="font-mono text-[10px] tracking-wider text-ink3 uppercase">
                  {t("approval.command", lang)}
                </span>
                <button
                  type="button"
                  onClick={copyCommand}
                  className="ml-auto flex h-5 items-center gap-1 rounded px-1.5 text-[10px] text-ink3 transition-colors hover:bg-hover hover:text-ink"
                  title={copiedCmd ? t("common.copied", lang) : t("common.copy", lang)}
                >
                  {copiedCmd ? <IconCheck size={11} /> : <IconCopy size={11} />}
                  <span>{copiedCmd ? t("common.copied", lang) : t("common.copy", lang)}</span>
                </button>
              </div>
              <pre className="max-h-32 overflow-auto p-3 font-mono text-[11.5px] leading-relaxed whitespace-pre-wrap break-all text-ink">
                <span className="select-none text-ink3">$ </span>
                {risk.command}
              </pre>
            </div>
          )}

          {tags.length > 0 && (
            <div className="mt-2 flex flex-wrap items-center gap-1.5">
              <span className="text-[10px] font-semibold tracking-wider text-ink3 uppercase">
                {t("approval.impact", lang)}
              </span>
              {tags.map((tag) => (
                <span
                  key={tag}
                  className={cls(
                    "rounded-md px-1.5 py-0.5 text-[10.5px]",
                    tag === "delete" || tag === "system"
                      ? "bg-err/10 text-err"
                      : tag === "service" || tag === "write"
                        ? "bg-warn/15 text-warn"
                        : "bg-hover text-ink2",
                  )}
                >
                  {t(TAG_LABEL[tag], lang)}
                </span>
              ))}
            </div>
          )}

          {risk.paths.length > 0 && (
            <div className="mt-2 flex flex-wrap items-center gap-1.5">
              <span className="text-[10px] font-semibold tracking-wider text-ink3 uppercase">
                {t("approval.paths", lang)}
              </span>
              {risk.paths.map((path) => (
                <span
                  key={path}
                  title={path}
                  className="max-w-full truncate rounded-md bg-panel2 px-1.5 py-0.5 font-mono text-[10.5px] text-ink2"
                >
                  {path}
                </span>
              ))}
            </div>
          )}

          {!isPlan && (
            <p className="mt-2.5 whitespace-pre-wrap break-words text-[13px] leading-relaxed text-ink2">{info.summary}</p>
          )}

          {hasDiff && (
            <div className="mt-2">
              <DiffView diff={diff} />
            </div>
          )}
          {hasArgs && !isPlan && (
            <div className="mt-2">
              <button
                type="button"
                className="text-[12px] font-medium text-ink3 underline-offset-2 hover:text-ink hover:underline"
                onClick={() => setShowArgs((v) => !v)}
                aria-expanded={showArgs}
              >
                {showArgs ? t("approval.hideArgs", lang) : t("approval.showArgs", lang)}
              </button>
              {showArgs && (
                <pre className="mt-1.5 max-h-48 overflow-auto rounded-lg bg-panel2 px-3 py-2 font-mono text-[11.5px] leading-relaxed text-ink2">
                  <code>{argText}</code>
                </pre>
              )}
            </div>
          )}

          {denyMode && (
            <div className="mt-2.5">
              <label className="mb-1 block text-[11px] font-medium text-ink3" htmlFor="approval-deny-note">
                {t("approval.denyNote", lang)}
              </label>
              <textarea
                id="approval-deny-note"
                value={denyNote}
                onChange={(event) => setDenyNote(event.target.value)}
                placeholder={t("approval.denyNotePlaceholder", lang)}
                maxLength={500}
                rows={2}
                className="w-full resize-none rounded-lg border border-line bg-panel2 px-2.5 py-2 text-[12.5px] leading-relaxed text-ink outline-none placeholder:text-ink3 focus:border-accent/50"
              />
            </div>
          )}
        </div>

        <div className="flex shrink-0 flex-col gap-1.5 border-t border-line bg-panel2 px-3 py-2 sm:flex-row sm:items-center sm:justify-end sm:gap-2 sm:px-3.5">
          {!denyMode ? (
            <button
              ref={denyRef}
              type="button"
              onClick={submitDeny}
              disabled={busy}
              className="inline-flex h-10 w-full shrink-0 items-center justify-center whitespace-nowrap rounded-lg px-3 text-sm font-medium text-ink2 transition-colors hover:bg-hover hover:text-ink disabled:pointer-events-none disabled:opacity-45 sm:h-8 sm:w-auto"
            >
              {t("approval.deny", lang)}
            </button>
          ) : (
            <>
              <button
                type="button"
                onClick={() => setDenyMode(false)}
                disabled={busy}
                className="inline-flex h-10 w-full shrink-0 items-center justify-center whitespace-nowrap rounded-lg px-3 text-sm font-medium text-ink2 transition-colors hover:bg-hover hover:text-ink disabled:pointer-events-none disabled:opacity-45 sm:h-8 sm:w-auto"
              >
                {t("approval.back", lang)}
              </button>
              <button
                type="button"
                onClick={submitDeny}
                disabled={busy}
                className="inline-flex h-10 w-full shrink-0 items-center justify-center whitespace-nowrap rounded-lg bg-err px-3 text-sm font-medium text-white transition-opacity hover:opacity-90 disabled:pointer-events-none disabled:opacity-45 sm:h-8 sm:w-auto"
              >
                {busy ? <Spinner size={12} /> : t("approval.confirmDeny", lang)}
              </button>
            </>
          )}

          {!denyMode && (
            <>
              {!isPlan && (
                <button
                  type="button"
                  onClick={() => setDenyMode(true)}
                  disabled={busy}
                  className="inline-flex h-9 w-full shrink-0 items-center justify-center whitespace-nowrap rounded-lg px-3 text-[12px] font-medium text-ink3 underline-offset-2 transition-colors hover:bg-hover hover:text-ink hover:underline disabled:pointer-events-none disabled:opacity-45 sm:h-8 sm:w-auto"
                >
                  {t("approval.denyWithNote", lang)}
                </button>
              )}
              <Button
                variant={isPlan || risk.level !== "high" ? "primary" : "outline"}
                className="min-h-10 w-full shrink-0 whitespace-nowrap sm:min-h-0 sm:w-auto"
                onClick={() => void handleApproval("allow")}
                disabled={busy}
              >
                {primaryLabel}
              </Button>
              {!isPlan && (
                <Button
                  variant={risk.level === "high" ? "outline" : "primary"}
                  className="min-h-10 w-full shrink-0 whitespace-nowrap sm:min-h-0 sm:w-auto"
                  onClick={() => void handleApproval("allow_always")}
                  disabled={busy}
                >
                  {busy ? (
                    <span className="flex items-center gap-1.5">
                      <Spinner size={12} /> {t("approval.busy", lang)}
                    </span>
                  ) : (
                    t("approval.allowAlways", lang)
                  )}
                </Button>
              )}
            </>
          )}
        </div>
        {!isPlan && !denyMode && (
          <p className="border-t border-line bg-panel2 px-3 pb-2 text-center text-[9.5px] leading-relaxed text-ink3 sm:text-left sm:px-3.5">
            {t("approval.alwaysHint", lang)}
          </p>
        )}
      </div>
    </div>
  )
})

// Backwards-compatible alias for callers/tests that still mount it as a modal.
export const ApprovalModal = ApprovalCard
