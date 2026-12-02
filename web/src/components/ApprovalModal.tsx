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

/** 工具审批卡片：先看风险与命令，再看摘要与完整参数 */
export const ApprovalModal = memo(function ApprovalModal() {
  const approval = useSessionStore((s) => s.approval)
  const busy = useSessionStore((s) => s.approvalBusy)
  const handleApproval = useSessionStore((s) => s.handleApproval)
  const lang = useUiStore((s) => s.lang)
  const [showArgs, setShowArgs] = useState(false)
  const [copiedCmd, setCopiedCmd] = useState(false)
  const denyRef = useRef<HTMLButtonElement>(null)
  const wasOpen = useRef(false)

  // Move focus into the sheet when it appears so a keyboard/screen-reader user
  // lands on the decision instead of continuing to tab through the chat behind.
  // Focus is restored on close. The sheet is intentionally *not* fully modal
  // (the stream keeps rendering behind it), so it is an alertdialog, not a
  // dialog with aria-modal — claiming modality without inert-ing the rest was
  // a false affordance.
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

  // A new approval must not inherit the previous one's expanded state.
  useEffect(() => {
    setShowArgs(false)
    setCopiedCmd(false)
  }, [approval?.info?.id, approval?.tool?.id])

  if (!approval) return null
  const { info, tool } = approval
  const hasDiff = Boolean(info.diff && info.diff.trim())
  const diff = info.diff ? info.diff.replace(/^"|"$/g, "") : ""
  const args = info.arguments ?? (tool?.arguments as Record<string, unknown> | undefined)
  const hasArgs = Boolean(args && Object.keys(args).length > 0)
  const argText = hasArgs ? JSON.stringify(args, null, 2) : ""
  const risk = assessApproval({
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

  return (
    <div
      // Centred dialog, not a bottom sheet: the composer is also pinned to the
      // bottom of the viewport, so anchoring the card there put its action row
      // underneath the input box (buttons half-covered, ugly and easy to miss).
      className="fixed inset-0 z-50 flex items-end justify-center bg-black/35 p-0 backdrop-blur-[2px] sm:items-center sm:p-6"
      role="alertdialog"
      aria-live="assertive"
      aria-label={t("approval.title", lang)}
    >
      <div className="anim-fade-up flex max-h-[92dvh] w-full max-w-2xl flex-col overflow-hidden rounded-t-2xl border border-line bg-panel pb-[env(safe-area-inset-bottom)] shadow-[var(--shadow)] sm:max-h-[86vh] sm:rounded-2xl sm:pb-0">
        <div className="mx-auto mt-1.5 h-1 w-9 shrink-0 rounded-full bg-line sm:hidden" />
        <div className="flex items-center gap-2 border-b border-line px-3 py-2.5 sm:px-4">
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
          <span className="truncate text-sm font-semibold text-ink">{t("approval.title", lang)}</span>
          <span className={cls("shrink-0 rounded-md px-2 py-0.5 text-[11px] font-semibold", style.badge)}>
            {t(`approval.risk.${risk.level}`, lang)}
          </span>
          <span className="ml-auto shrink-0 rounded-md bg-hover px-2 py-0.5 font-mono text-[11px] text-ink2">
            {tool?.name ?? info.tool ?? ""}
          </span>
        </div>

        <div className="max-h-[56dvh] overflow-y-auto overscroll-contain px-4 py-3 sm:max-h-[52vh] sm:px-4">
          <div className={cls("flex items-start gap-2 rounded-lg border px-3 py-2 text-[12.5px] leading-snug", style.banner)}>
            <span className={cls("mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full", style.dot)} />
            <span>{t(`approval.note.${risk.level}`, lang)}</span>
          </div>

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
              <pre className="max-h-40 overflow-auto p-3 font-mono text-[11.5px] leading-relaxed whitespace-pre-wrap break-all text-ink">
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

          <p className="mt-2.5 whitespace-pre-wrap break-words text-[13px] leading-relaxed text-ink2">{info.summary}</p>

          {hasDiff && (
            <div className="mt-2">
              <DiffView diff={diff} />
            </div>
          )}
          {hasArgs && (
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
                <pre className="mt-1.5 max-h-56 overflow-auto rounded-lg bg-panel2 px-3 py-2 font-mono text-[11.5px] leading-relaxed text-ink2">
                  <code>{argText}</code>
                </pre>
              )}
            </div>
          )}
        </div>

        {/* Buttons share the row instead of each claiming w-full: with three
            full-width buttons in a flex row the last one was pushed outside the
            card and its text wrapped to one character per line. */}
        <div className="flex shrink-0 flex-col gap-2 border-t border-line bg-panel2 px-4 py-3 sm:flex-row sm:items-center sm:justify-end sm:px-4">
          <button
            ref={denyRef}
            type="button"
            onClick={() => handleApproval("deny")}
            disabled={busy}
            className="inline-flex h-11 w-full shrink-0 sm:h-8.5 items-center justify-center whitespace-nowrap rounded-lg px-3.5 text-sm font-medium text-ink2 transition-colors hover:bg-hover hover:text-ink disabled:pointer-events-none disabled:opacity-45 sm:w-auto"
          >
            {t("approval.deny", lang)}
          </button>
          <Button
            variant={risk.level === "high" ? "primary" : "outline"}
            className="min-h-11 w-full shrink-0 whitespace-nowrap sm:min-h-0 sm:w-auto"
            onClick={() => handleApproval("allow")}
            disabled={busy}
          >
            {t("approval.allowOnce", lang)}
          </Button>
          <Button
            variant={risk.level === "high" ? "outline" : "primary"}
            className="min-h-11 w-full shrink-0 whitespace-nowrap sm:min-h-0 sm:w-auto"
            onClick={() => handleApproval("allow_always")}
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
        </div>
      </div>
    </div>
  )
})
