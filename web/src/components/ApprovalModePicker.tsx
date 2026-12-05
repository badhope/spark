import { memo, useEffect, useRef, useState } from "react"
import { useSessionStore } from "../store/sessionStore"
import { useUiStore } from "../store/uiStore"
import { useAuthStore } from "../store/authStore"
import { useChatStore } from "../store/chatStore"
import { cls } from "./ui"
import { IconCheck, IconChevronDown, IconShield } from "./icons"
import { t, type TranslationKey } from "../i18n"

type Mode = {
  id: string
  label: TranslationKey
  hint: TranslationKey
  dangerous?: boolean
}

const MODES: Mode[] = [
  { id: "suggest", label: "approval.mode.suggest", hint: "approval.mode.suggestHint" },
  { id: "auto-edit", label: "approval.mode.autoEdit", hint: "approval.mode.autoEditHint" },
  { id: "plan-only", label: "approval.mode.planOnly", hint: "approval.mode.planOnlyHint" },
  { id: "approve-plan", label: "approval.mode.approvePlan", hint: "approval.mode.approvePlanHint" },
  { id: "full-auto", label: "approval.mode.fullAuto", hint: "approval.mode.fullAutoHint", dangerous: true },
]

/** Compact per-session approval switch that sits next to the model in Composer. */
export const ApprovalModePicker = memo(function ApprovalModePicker() {
  const status = useSessionStore((s) => s.status)
  const setApprovalMode = useSessionStore((s) => s.setApprovalMode)
  const streaming = useChatStore((s) => s.streaming)
  const approval = useSessionStore((s) => s.approval)
  const question = useSessionStore((s) => s.question)
  const isMember = useAuthStore((s) => s.role) === "member"
  const lang = useUiStore((s) => s.lang)
  const requestConfirm = useUiStore((s) => s.requestConfirm)
  const [open, setOpen] = useState(false)
  const rootRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return undefined
    const close = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener("pointerdown", close)
    return () => document.removeEventListener("pointerdown", close)
  }, [open])

  if (isMember || !status?.session_id) return null

  const effective = status.approval || status.approval_base || "suggest"
  const current = MODES.find((mode) => mode.id === effective)
  const label = current ? t(current.label, lang) : effective
  const disabled = streaming || Boolean(approval) || Boolean(question)

  function choose(mode: Mode) {
    setOpen(false)
    if (mode.id === "full-auto") {
      requestConfirm({
        title: t("approval.mode.fullAutoConfirmTitle", lang),
        message: t("approval.mode.fullAutoConfirm", lang),
        confirmLabel: t("approval.mode.fullAutoConfirmLabel", lang),
        danger: true,
        onConfirm: () => void setApprovalMode(mode.id),
      })
      return
    }
    void setApprovalMode(mode.id)
  }

  return (
    <div ref={rootRef} className="relative shrink-0">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        disabled={disabled}
        aria-haspopup="listbox"
        aria-expanded={open}
        title={t("approval.mode.desc", lang)}
        className={cls(
          "flex h-7 shrink-0 items-center gap-1 whitespace-nowrap rounded-lg border px-2 text-[11px] transition-colors",
          effective === "full-auto"
            ? "border-err/25 bg-err/10 text-err hover:bg-err/15"
            : "border-line bg-panel2 text-ink2 hover:bg-hover hover:text-ink",
          disabled && "pointer-events-none opacity-45",
        )}
      >
        <IconShield size={12} />
        <span className="max-w-[8rem] truncate">{label}</span>
        <IconChevronDown size={11} className={cls("opacity-60 transition-transform", open && "rotate-180")} />
      </button>

      {open && (
        <div
          className="anim-fade absolute bottom-full left-0 z-40 mb-1.5 w-[min(19rem,calc(100vw-1.5rem))] overflow-hidden rounded-xl border border-line bg-panel shadow-[var(--shadow)]"
          role="listbox"
          aria-label={t("approval.mode.title", lang)}
        >
          <div className="border-b border-line px-3 py-2">
            <div className="flex items-center gap-2">
              <span className="flex h-5 w-5 items-center justify-center rounded-md bg-hover text-ink2">
                <IconShield size={12} />
              </span>
              <p className="text-[12px] font-semibold text-ink">{t("approval.mode.title", lang)}</p>
              <span className="ml-auto rounded bg-hover px-1.5 py-0.5 text-[9.5px] text-ink3">
                {t("approval.mode.perSession", lang)}
              </span>
            </div>
            <p className="mt-1 text-[10.5px] leading-snug text-ink3">{t("approval.mode.desc", lang)}</p>
          </div>

          <div className="max-h-[min(55dvh,22rem)] overflow-y-auto p-1">
            {MODES.map((mode) => {
              const selected = mode.id === effective
              return (
                <button
                  key={mode.id}
                  type="button"
                  role="option"
                  aria-selected={selected}
                  onClick={() => choose(mode)}
                  className={cls(
                    "flex w-full items-start gap-2 rounded-lg px-2.5 py-2 text-left transition-colors",
                    selected ? "bg-accent-soft/60" : "hover:bg-hover",
                  )}
                >
                  <span
                    className={cls(
                      "mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full border",
                      selected ? "border-accent bg-accent text-white" : "border-line text-transparent",
                    )}
                  >
                    {selected && <IconCheck size={10} />}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className={cls("block text-[12px] font-medium", mode.dangerous ? "text-err" : "text-ink")}>
                      {t(mode.label, lang)}
                    </span>
                    <span className="mt-0.5 block text-[10.5px] leading-snug text-ink3">{t(mode.hint, lang)}</span>
                  </span>
                </button>
              )
            })}
          </div>

          {(status.approval_mode || "") === "" && (
            <p className="border-t border-line px-3 py-1.5 text-[9.5px] text-ink3">
              {t("approval.mode.inherited", lang)}
            </p>
          )}
        </div>
      )}
    </div>
  )
})
