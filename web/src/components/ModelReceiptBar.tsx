import { memo } from "react"
import { useSessionStore } from "../store/sessionStore"
import { useUiStore } from "../store/uiStore"
import { t } from "../i18n"
import { effortReasonKey } from "../effortReason"
import { IconClock } from "./icons"

/**
 * A one-line receipt for the latest model call: actual model (after fallback),
 * latency, tokens and cost. It intentionally reads from status instead of each
 * chat bubble so a reload can still show the last durable call.
 */
export const ModelReceiptBar = memo(function ModelReceiptBar({ compact = false }: { compact?: boolean }) {
  const status = useSessionStore((s) => s.status)
  const lang = useUiStore((s) => s.lang)
  const runtime = status?.model_runtime
  const receipt = runtime?.last_call || runtime?.last_call_persisted
  if (!runtime || !receipt) return null
  const actual = receipt.actual_model || receipt.model || runtime.actual_model
  if (!actual) return null
  const fallbackFrom = receipt.fallback_from || runtime.fallback_from || ""
  // 手机端模型名已在标题下方；直连回执只是开发信息，降级时才提示。
  if (compact && !fallbackFrom) return null
  const latency = Number(receipt.latency_ms || 0)
  const tokens = Number(receipt.total_tokens || 0)
  const cost = typeof receipt.cost_usd === "number" ? receipt.cost_usd : null
  const reason = effortReasonKey(receipt.effort_reason)
  return (
    <div
      data-testid="model-receipt"
      className="flex flex-wrap items-center gap-x-2 gap-y-1 border-b border-line/70 bg-panel/60 px-3 py-1.5 text-[11px] text-ink3"
    >
      <span className="inline-flex items-center gap-1 font-medium text-ink2">
        <IconClock size={11} /> {t("model.receipt", lang)}
      </span>
      <span className="max-w-[46%] truncate font-mono text-ink2">{actual}</span>
      <span className={fallbackFrom ? "text-warn" : "text-ok"}>
        {fallbackFrom
          ? t("model.receiptFallback", lang, { from: fallbackFrom })
          : t("model.receiptNoFallback", lang)}
      </span>
      {receipt.effort && (
        <span className="hidden sm:inline">
        <span>
          {t("model.receiptEffort", lang, { level: receipt.effort })}
          {reason ? ` · ${t(reason, lang)}` : ""}
        </span>
        </span>
      )}
      {latency > 0 && <span className="hidden sm:inline">{latency}ms</span>}
      {tokens > 0 && <span className="hidden sm:inline">{t("model.receiptTokens", lang, { count: tokens })}</span>}
      {cost != null && <span className="hidden sm:inline">${cost.toFixed(4)}</span>}
    </div>
  )
})
