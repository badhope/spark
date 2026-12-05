import { memo, useEffect, useRef, useState } from "react"
import { useSessionStore } from "../store/sessionStore"
import { useUiStore } from "../store/uiStore"
import { useAuthStore } from "../store/authStore"
import { useChatStore } from "../store/chatStore"
import { cls } from "./ui"
import { IconBrain, IconCheck, IconChevronDown } from "./icons"
import { t, type TranslationKey } from "../i18n"
import { effortReasonKey } from "../effortReason"

type Mode = {
  id: "" | "low" | "medium" | "high"
  label: TranslationKey
  hint: TranslationKey
}

const MODES: Mode[] = [
  { id: "", label: "effort.mode.auto", hint: "effort.mode.autoHint" },
  { id: "low", label: "effort.mode.low", hint: "effort.mode.lowHint" },
  { id: "medium", label: "effort.mode.medium", hint: "effort.mode.mediumHint" },
  { id: "high", label: "effort.mode.high", hint: "effort.mode.highHint" },
]

/** Per-session reasoning effort: auto by task, or a fixed low/medium/high. */
export const EffortPicker = memo(function EffortPicker() {
  const status = useSessionStore((s) => s.status)
  const setEffortMode = useSessionStore((s) => s.setEffortMode)
  const streaming = useChatStore((s) => s.streaming)
  const approval = useSessionStore((s) => s.approval)
  const question = useSessionStore((s) => s.question)
  const isMember = useAuthStore((s) => s.role) === "member"
  const lang = useUiStore((s) => s.lang)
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
  if (!status.capabilities?.reasoning_levels?.length) return null

  const levels = status.capabilities.reasoning_levels
  const modes = MODES.filter((mode) => !mode.id || levels.includes(mode.id))
  const current = modes.find((mode) => mode.id === (status.effort_mode || "")) ?? modes[0]
  const label = t(current.label, lang)
  const lastReason = effortReasonKey(status.last_effort_reason)
  const disabled = streaming || Boolean(approval) || Boolean(question)

  return (
    <div ref={rootRef} className="relative shrink-0">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        disabled={disabled}
        aria-haspopup="listbox"
        aria-expanded={open}
        title={t("effort.mode.desc", lang)}
        className={cls(
          "flex h-7 shrink-0 items-center gap-1 whitespace-nowrap rounded-lg border px-2 text-[11px] transition-colors",
          current.id
            ? "border-line bg-panel2 text-ink2 hover:bg-hover hover:text-ink"
            : "border-line bg-panel2 text-ink3 hover:bg-hover hover:text-ink",
          disabled && "pointer-events-none opacity-45",
        )}
      >
        <IconBrain size={12} />
        <span className="hidden max-w-[6rem] truncate sm:inline">{label}</span>
        <IconChevronDown size={11} className={cls("opacity-60 transition-transform", open && "rotate-180")} />
      </button>

      {open && (
        <div
          className="anim-fade absolute bottom-full left-0 z-40 mb-24 w-[min(18rem,calc(100vw-1.5rem))] sm:mb-4 overflow-hidden rounded-xl border border-line bg-panel shadow-[var(--shadow)]"
          role="listbox"
          aria-label={t("effort.mode.title", lang)}
        >
          <div className="border-b border-line px-3 py-2">
            <div className="flex items-center gap-2">
              <span className="flex h-5 w-5 items-center justify-center rounded-md bg-hover text-ink2">
                <IconBrain size={12} />
              </span>
              <p className="text-[12px] font-semibold text-ink">{t("effort.mode.title", lang)}</p>
              <span className="ml-auto rounded bg-hover px-1.5 py-0.5 text-[9.5px] text-ink3">
                {t("effort.mode.perSession", lang)}
              </span>
            </div>
            <p className="mt-1 text-[10.5px] leading-snug text-ink3">{t("effort.mode.desc", lang)}</p>
            <p className="mt-1 text-[9.5px] leading-snug text-ink3">
              {status.effort_base
                ? t("effort.mode.base", lang, { level: status.effort_base })
                : t("effort.mode.inherited", lang)}
              {status.last_effort
                ? ` · ${t("effort.mode.lastUsed", lang, { level: status.last_effort })}`
                : ""}
              {lastReason ? ` · ${t(lastReason, lang)}` : ""}
            </p>
          </div>

          <div className="p-1">
            {modes.map((mode) => {
              const selected = mode.id === current.id
              return (
                <button
                  key={mode.id || "auto"}
                  type="button"
                  role="option"
                  aria-selected={selected}
                  onClick={() => {
                    setOpen(false)
                    void setEffortMode(mode.id)
                  }}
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
                    <span className="block text-[12px] font-medium text-ink">{t(mode.label, lang)}</span>
                    <span className="mt-0.5 block text-[10.5px] leading-snug text-ink3">{t(mode.hint, lang)}</span>
                  </span>
                </button>
              )
            })}
          </div>
        </div>
      )}
    </div>
  )
})
