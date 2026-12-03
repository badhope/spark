import { useEffect, useRef, useState } from "react"
import { Terminal } from "@xterm/xterm"
import { FitAddon } from "@xterm/addon-fit"
import "@xterm/xterm/css/xterm.css"
import { openPtyStream, ptyClose, ptyOpen, ptyResize, ptyWrite } from "../api"
import { IconTerminal } from "./icons"
import { t } from "../i18n"
import { useUiStore } from "../store/uiStore"

type PtyStatus = "connecting" | "ready" | "exited" | "error"

/**
 * Real PTY, rendered in the browser. The backend owns the shell and its cwd;
 * this component only streams bytes and forwards keystrokes/resizes.
 */
export function TerminalPanel({
  sessionId,
  active = true,
}: {
  sessionId: string
  active?: boolean
}) {
  const lang = useUiStore((s) => s.lang)
  const hostRef = useRef<HTMLDivElement>(null)
  const activeRef = useRef(active)
  const [status, setStatus] = useState<PtyStatus>("connecting")
  const [cwd, setCwd] = useState("")
  const [error, setError] = useState("")
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    activeRef.current = active
    if (!active) return
    const frame = window.requestAnimationFrame(() => {
      // The panel may have been hidden while the shell was alive; refit now.
      const host = hostRef.current
      if (host && host.clientWidth > 0) {
        const fit = (host as HTMLDivElement & { __sparkFit?: () => void }).__sparkFit
        fit?.()
      }
    })
    return () => window.cancelAnimationFrame(frame)
  }, [active])

  useEffect(() => {
    const host = hostRef.current
    if (!host) return
    let disposed = false
    let controller: AbortController | null = null
    let opened = false
    const tabId = `ui-${Math.random().toString(36).slice(2, 10)}`
    const term = new Terminal({
      convertEol: false,
      cursorBlink: true,
      fontFamily: "JetBrains Mono, SFMono-Regular, Menlo, Consolas, monospace",
      fontSize: 12,
      lineHeight: 1.25,
      scrollback: 3000,
      theme: {
        background: "#17130f",
        foreground: "#efe8dc",
        cursor: "#ff7a1a",
        selectionBackground: "#3a2a1d",
        black: "#17130f",
        brightBlack: "#6f665a",
        red: "#ff6b6b",
        brightRed: "#ff9a8a",
        green: "#7ecf9b",
        brightGreen: "#a5e6bb",
        yellow: "#e8c07a",
        brightYellow: "#ffe1a3",
        blue: "#8fb8ff",
        brightBlue: "#b7d2ff",
        magenta: "#d6a7ff",
        brightMagenta: "#e8c7ff",
        cyan: "#83d6d0",
        brightCyan: "#b0fffa",
        white: "#efe8dc",
        brightWhite: "#fffaf0",
      },
    })
    const fit = new FitAddon()
    term.loadAddon(fit)
    term.open(host)
    ;(host as HTMLDivElement & { __sparkFit?: () => void }).__sparkFit = () => {
      try {
        fit.fit()
      } catch {
        /* hidden / zero-size container */
      }
    }
    try {
      fit.fit()
    } catch {
      /* first paint can be zero-size on mobile */
    }

    const write = (data: string) => {
      if (!disposed) term.write(data)
    }
    const dataDisposable = term.onData((data) => {
      if (!disposed && opened) void ptyWrite(tabId, data).catch(() => undefined)
    })
    const resizeDisposable = term.onResize(({ rows, cols }) => {
      if (!disposed && opened) void ptyResize(tabId, rows, cols).catch(() => undefined)
    })

    async function consumeStream(res: Response): Promise<"exit" | "error" | "closed"> {
      if (!res.body) throw new Error("PTY stream has no body")
      const reader = res.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ""
      while (!disposed) {
        const { value, done } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n")
        const frames = buffer.split("\n\n")
        buffer = frames.pop() ?? ""
        for (const frame of frames) {
          const line = frame.split("\n").find((part) => part.startsWith("data: "))
          if (!line) continue
          let event: { type?: string; data?: string; error?: string }
          try {
            event = JSON.parse(line.slice(6))
          } catch {
            continue
          }
          if (event.type === "pty_data" && event.data) write(event.data)
          else if (event.type === "pty_exit") {
            setStatus("exited")
            return "exit"
          } else if (event.type === "error") {
            setError(event.error || "PTY stream error")
            setStatus("error")
            return "error"
          }
        }
      }
      return "closed"
    }

    async function start(): Promise<void> {
      const rows = Math.max(8, term.rows)
      const cols = Math.max(20, term.cols)
      setStatus("connecting")
      const info = await ptyOpen(tabId, "", rows, cols)
      if (disposed) {
        void ptyClose(tabId).catch(() => undefined)
        return
      }
      opened = true
      setCwd(info.cwd)
      setStatus("ready")
      try {
        fit.fit()
      } catch {
        /* ignore */
      }
      controller = new AbortController()
      const res = await openPtyStream(tabId, controller.signal)
      const end = await consumeStream(res)
      if (!disposed && end === "closed") {
        setError("PTY stream closed")
        setStatus("error")
      }
    }

    void start().catch((err: unknown) => {
      if (disposed || controller?.signal.aborted) return
      setError(err instanceof Error ? err.message : String(err))
      setStatus("error")
    })

    const onResize = () => {
      if (activeRef.current) {
        try {
          fit.fit()
        } catch {
          /* ignore */
        }
      }
    }
    window.addEventListener("resize", onResize)
    const observer = new ResizeObserver(onResize)
    observer.observe(host)

    return () => {
      disposed = true
      controller?.abort()
      dataDisposable.dispose()
      resizeDisposable.dispose()
      observer.disconnect()
      window.removeEventListener("resize", onResize)
      term.dispose()
      if (opened) void ptyClose(tabId).catch(() => undefined)
    }
  }, [sessionId, attempt])

  const statusLabel =
    status === "connecting"
      ? t("terminal.connecting", lang)
      : status === "ready"
        ? t("terminal.ready", lang)
        : status === "exited"
          ? t("terminal.exited", lang)
          : t("terminal.error", lang)

  return (
    <div className="relative flex min-h-0 flex-1 flex-col bg-[#17130f]">
      <div className="flex h-7 shrink-0 items-center gap-1.5 border-b border-white/10 px-2 text-[10px] text-[#a99c8b]">
        <IconTerminal size={11} className="shrink-0 text-[#ff9a57]" />
        <span className="min-w-0 flex-1 truncate font-mono" title={cwd}>
          {cwd || t("terminal.title", lang)}
        </span>
        <span className="shrink-0">{statusLabel}</span>
      </div>
      <div ref={hostRef} className="min-h-0 flex-1 overflow-hidden px-1.5 py-1" />
      {(status === "error" || status === "exited") && (
        <div className="absolute inset-x-0 bottom-0 border-t border-white/10 bg-[#211a14]/95 p-3 text-[11.5px] leading-relaxed text-[#f0d8c4]">
          <p className="font-medium">{status === "error" ? t("terminal.error", lang) : t("terminal.exited", lang)}</p>
          {status === "error" && (
            <p className="mt-1 break-words font-mono text-[10.5px] text-[#d9b99f]">{error}</p>
          )}
          {status === "error" && (error.includes("ptyprocess") || error.includes("pywinpty") || error.includes("501")) && (
            <p className="mt-1 text-[10.5px] text-[#a99c8b]">{t("terminal.install", lang)}</p>
          )}
          {status === "exited" && (
            <p className="mt-1 text-[10.5px] text-[#a99c8b]">{t("terminal.restartHint", lang)}</p>
          )}
          <button
            type="button"
            onClick={() => setAttempt((n) => n + 1)}
            className="mt-2 rounded-md border border-white/15 px-2 py-1 text-[11px] text-[#f0d8c4] hover:bg-white/10"
          >
            {t("terminal.restart", lang)}
          </button>
        </div>
      )}
    </div>
  )
}

export default TerminalPanel
