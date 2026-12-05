import type { TranslationKey } from "./i18n"

const KEYS = {
  fixed: "effort.reason.fixed",
  continuation: "effort.reason.continuation",
  greeting: "effort.reason.greeting",
  simple: "effort.reason.simple",
  task: "effort.reason.task",
  complex: "effort.reason.complex",
  failure: "effort.reason.failure",
} satisfies Record<string, TranslationKey>

export function effortReasonKey(reason?: string): TranslationKey | null {
  return reason && reason in KEYS ? KEYS[reason as keyof typeof KEYS] : null
}
