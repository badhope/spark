import { useCallback, useState } from "react"

/** Copy text to the clipboard and surface a short-lived "copied" state.
 *
 * Message bubbles, tool cards and markdown code blocks all need the same
 * timer/reset behaviour; keeping it here avoids three slightly different
 * copies drifting apart.
 */
export function useCopy(text: string): { copied: boolean; copy: () => void } {
  const [copied, setCopied] = useState(false)
  const copy = useCallback(() => {
    navigator.clipboard?.writeText(text).catch(() => {})
    setCopied(true)
    window.setTimeout(() => setCopied(false), 1400)
  }, [text])
  return { copied, copy }
}
