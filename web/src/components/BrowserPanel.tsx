import { useCallback, useEffect, useRef, useState, type MouseEvent as ReactMouseEvent } from "react"
import {
  browserAction,
  browserClose,
  browserNavigate,
  browserShot,
  browserState,
  browserViewport,
  type BrowserLiveState,
} from "../api"
import { IconChevronDown, IconChevronRight, IconExternal, IconGlobe, IconRefresh, IconSend, IconX } from "./icons"
import { Spinner } from "./ui"
import { t } from "../i18n"
import { useUiStore } from "../store/uiStore"

/**
 * Live Playwright viewport for the workbench. The agent and this panel share
 * the same page; the panel only forwards navigation, clicks, keys and text.
 * It never starts a second browser.
 */
export function BrowserPanel({
  active = true,
  onFoldChange,
  onCollapse,
}: {
  active?: boolean
  onFoldChange?: (folded: boolean) => void
  onCollapse?: () => void
}) {
  const lang = useUiStore((s) => s.lang)
  const [live, setLive] = useState<BrowserLiveState | null>(null)
  const [shot, setShot] = useState("")
  const [url, setUrl] = useState("")
  const [text, setText] = useState("")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  // 折叠后只留页面本身：地址栏、状态条和底部输入都收起，用右上角小胶囊展开。
  const [folded, setFolded] = useState(false)
  const shotRev = useRef(-1)
  const shotRef = useRef("")
  const homeStarted = useRef(false)
  const autoViewport = useRef(false)
  const compactScreen = useRef(
    typeof window !== "undefined" && window.matchMedia("(max-width: 640px)").matches,
  )
  const urlRef = useRef<HTMLInputElement>(null)

  const changeViewport = useCallback(
    async (width: number, height: number): Promise<void> => {
      setBusy(true)
      setError("")
      shotRev.current = -1
      try {
        const result = await browserViewport(width, height)
        if (!result.ok) throw new Error(result.error || t("browser.viewportFailed", lang))
        setLive((prev) => (prev ? { ...prev, viewport: { width, height } } : prev))
      } catch (e) {
        setError(e instanceof Error ? e.message : String(e))
      } finally {
        setBusy(false)
      }
    },
    [lang],
  )

  useEffect(() => {
    if (!live?.url || document.activeElement === urlRef.current) return
    setUrl(live.url)
  }, [live?.url])

  // 手机首次打开网页页签时收窄真实 Playwright 视口。只做一次：用户手动切回
  // 桌面视图后不再抢回去，避免和 agent 的页面操作互相打架。
  useEffect(() => {
    if (!active || autoViewport.current || !compactScreen.current) return
    const width = live?.viewport?.width
    if (!live?.active || !width || width <= 640) return
    autoViewport.current = true
    void changeViewport(390, 700)
  }, [active, live?.active, live?.viewport?.width, changeViewport])

  // 离开网页页签时恢复展开，避免下一次进入时页签头仍被折叠吞掉。
  useEffect(() => {
    if (active || !folded) return
    setFolded(false)
    onFoldChange?.(false)
  }, [active, folded, onFoldChange])

  useEffect(() => {
    if (!active) {
      homeStarted.current = false
      return
    }
    let cancelled = false
    async function tick(): Promise<void> {
      try {
        const next = await browserState()
        if (cancelled) return
        setLive(next)
        setError(next.error || "")
        if (!next.active && !next.error && !homeStarted.current) {
          homeStarted.current = true
          setBusy(true)
          try {
            const opened = await browserNavigate("")
            if (cancelled) return
            if (!opened.ok) setError(opened.error || t("browser.openFailed", lang))
            else if (opened.url) setUrl(opened.url)
          } finally {
            if (!cancelled) setBusy(false)
          }
        }
        const rev = typeof next.revision === "number" ? next.revision : 0
        if (next.active && !next.error && rev !== shotRev.current) {
          shotRev.current = rev
          const objectUrl = await browserShot()
          if (cancelled) {
            if (objectUrl) URL.revokeObjectURL(objectUrl)
            return
          }
          if (objectUrl) {
            setShot((previous) => {
              if (previous) URL.revokeObjectURL(previous)
              shotRef.current = objectUrl
              return objectUrl
            })
          }
        }
      } catch (e) {
        if (!cancelled) setError(e instanceof Error ? e.message : String(e))
      }
    }
    void tick()
    const timer = window.setInterval(() => void tick(), 1500)
    return () => {
      cancelled = true
      window.clearInterval(timer)
    }
  }, [active, lang])

  useEffect(
    () => () => {
      if (shotRef.current) URL.revokeObjectURL(shotRef.current)
    },
    [],
  )

  async function navigate(target = url): Promise<void> {
    setBusy(true)
    setError("")
    shotRev.current = -1
    homeStarted.current = true
    try {
      const result = await browserNavigate(target)
      if (!result.ok) throw new Error(result.error || t("browser.openFailed", lang))
      if (result.url) setUrl(result.url)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  async function retry(): Promise<void> {
    setBusy(true)
    setError("")
    setLive(null)
    shotRev.current = -1
    homeStarted.current = false
    try {
      await browserClose().catch(() => undefined)
      const result = await browserNavigate("")
      if (!result.ok) throw new Error(result.error || t("browser.openFailed", lang))
      if (result.url) setUrl(result.url)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  async function act(
    action: "back" | "forward" | "reload" | "click" | "type" | "key",
    payload: { x?: number; y?: number; text?: string; key?: string } = {},
  ): Promise<void> {
    setBusy(true)
    setError("")
    try {
      const result = await browserAction(action, payload)
      if (!result.ok) throw new Error(result.error || t("browser.actionFailed", lang))
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  function clickViewport(event: ReactMouseEvent<HTMLImageElement>): void {
    if (!live?.active || busy) return
    const box = event.currentTarget.getBoundingClientRect()
    if (!box.width || !box.height) return
    const x = Math.max(0, Math.min(1000, ((event.clientX - box.left) / box.width) * 1000))
    const y = Math.max(0, Math.min(1000, ((event.clientY - box.top) / box.height) * 1000))
    void act("click", { x, y })
  }

  function sendText(value = text): void {
    if (!value) return
    setText("")
    void act("type", { text: value })
  }

  const hasError = Boolean(error || live?.error)
  const title = live?.title || live?.url || t("browser.inactive", lang)
  const chromeHidden = folded && !hasError

  return (
    <div className="relative flex min-h-0 flex-1 flex-col bg-panel">
      {!chromeHidden && (
      <div className="flex items-center gap-1 border-b border-line p-2">
        <button
          type="button"
          title={t("browser.back", lang)}
          aria-label={t("browser.back", lang)}
          onClick={() => void act("back")}
          disabled={!live?.active || busy}
          className="flex h-8 w-7 shrink-0 items-center justify-center rounded-lg text-ink3 hover:bg-hover hover:text-ink disabled:opacity-30"
        >
          <IconChevronRight size={14} className="rotate-180" />
        </button>
        <button
          type="button"
          title={t("browser.forward", lang)}
          aria-label={t("browser.forward", lang)}
          onClick={() => void act("forward")}
          disabled={!live?.active || busy}
          className="flex h-8 w-7 shrink-0 items-center justify-center rounded-lg text-ink3 hover:bg-hover hover:text-ink disabled:opacity-30"
        >
          <IconChevronRight size={14} />
        </button>
        <button
          type="button"
          title={t("browser.refresh", lang)}
          aria-label={t("browser.refresh", lang)}
          onClick={() => void act("reload")}
          disabled={!live?.active || busy}
          className="flex h-8 w-7 shrink-0 items-center justify-center rounded-lg text-ink3 hover:bg-hover hover:text-ink disabled:opacity-30"
        >
          <IconRefresh size={14} />
        </button>
        <input
          ref={urlRef}
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault()
              void navigate(e.currentTarget.value)
            }
          }}
          placeholder={t("browser.urlPh", lang)}
          aria-label={t("browser.urlPh", lang)}
          spellCheck={false}
          className="h-8 min-w-0 flex-1 rounded-lg border border-line bg-panel2 px-2.5 font-mono text-[11.5px] text-ink outline-none placeholder:text-ink3 focus:border-accent"
        />
        <button
          type="button"
          onClick={() => void navigate()}
          disabled={busy}
          className="h-8 shrink-0 rounded-lg bg-accent px-2.5 text-[11.5px] font-medium text-white transition-colors hover:brightness-110 disabled:opacity-40"
        >
          {t("browser.open", lang)}
        </button>
      </div>
      )}

      {!chromeHidden && (
      <div className="flex items-center gap-2 border-b border-line px-3 py-1.5 text-[10px] text-ink3">
        <span className={clsDot(live?.active, hasError)} />
        <span className="min-w-0 flex-1 truncate">{title}</span>
        {live?.active && (
          <button
            type="button"
            data-testid="browser-viewport-toggle"
            title={
              (live.viewport?.width ?? 1280) <= 640
                ? t("browser.desktopView", lang)
                : t("browser.mobileView", lang)
            }
            aria-label={
              (live.viewport?.width ?? 1280) <= 640
                ? t("browser.desktopView", lang)
                : t("browser.mobileView", lang)
            }
            onClick={() =>
              void changeViewport(
                (live.viewport?.width ?? 1280) <= 640 ? 1280 : 390,
                (live.viewport?.width ?? 1280) <= 640 ? 800 : 700,
              )
            }
            disabled={busy}
            className="h-6 shrink-0 rounded-md border border-line px-1.5 text-[9.5px] text-ink3 hover:border-accent hover:text-accent disabled:opacity-40"
          >
            {(live.viewport?.width ?? 1280) <= 640
              ? t("browser.desktopView", lang)
              : t("browser.mobileView", lang)}
          </button>
        )}
        {live?.url && (
          <a
            href={live.url}
            target="_blank"
            rel="noopener noreferrer"
            title={t("browser.openOriginal", lang)}
            aria-label={t("browser.openOriginal", lang)}
            className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-ink3 hover:bg-hover hover:text-ink"
          >
            <IconExternal size={12} />
          </a>
        )}
      </div>
      )}

      <div className={chromeHidden ? "relative min-h-0 flex-1 overflow-auto bg-panel2" : "relative min-h-0 flex-1 overflow-auto bg-panel2 p-2"}>
        <div className="absolute top-2 right-2 z-20 flex items-center gap-1">
          <button
            type="button"
            data-testid="browser-fold"
            title={folded ? t("browser.expandChrome", lang) : t("browser.foldChrome", lang)}
            aria-label={folded ? t("browser.expandChrome", lang) : t("browser.foldChrome", lang)}
            onClick={() => {
              const next = !folded
              setFolded(next)
              onFoldChange?.(next)
            }}
            className="flex h-7 items-center gap-1 rounded-full border border-line bg-panel/95 px-2 text-[10px] text-ink2 shadow-sm backdrop-blur transition-colors hover:border-accent hover:text-accent"
          >
            <IconChevronDown size={12} className={folded ? "" : "rotate-180"} />
            {folded && <span>{t("browser.expandChrome", lang)}</span>}
          </button>
          {folded && onCollapse && (
            <button
              type="button"
              data-testid="browser-collapse-panel"
              title={t("rightPanel.close", lang)}
              aria-label={t("rightPanel.close", lang)}
              onClick={onCollapse}
              className="flex h-7 w-7 items-center justify-center rounded-full border border-line bg-panel/95 text-ink3 shadow-sm backdrop-blur transition-colors hover:border-err/50 hover:text-err"
            >
              <IconX size={12} />
            </button>
          )}
        </div>
        {hasError ? (
          <div className="flex h-full flex-col items-center justify-center gap-2 px-4 text-center">
            <IconGlobe size={26} className="text-err" />
            <p className="break-words text-[11px] text-err">{error || live?.error}</p>
            <p className="text-[10px] text-ink3">{t("browser.errorHint", lang)}</p>
            <p className="max-w-[320px] break-words rounded-md border border-line bg-panel px-2 py-1 font-mono text-[9.5px] text-ink3">
              {t("browser.install", lang)}
            </p>
            <button
              type="button"
              onClick={() => void retry()}
              disabled={busy}
              className="mt-1 rounded-md border border-line bg-panel px-2.5 py-1 text-[11px] text-ink2 hover:border-accent hover:text-accent disabled:opacity-40"
            >
              {t("browser.retry", lang)}
            </button>
          </div>
        ) : busy && !shot ? (
          <div className="flex h-full items-center justify-center gap-2 text-ink3">
            <Spinner size={14} className="text-accent" />
            <span className="text-[11px]">{t("browser.starting", lang)}</span>
          </div>
        ) : live?.active && shot ? (
          <div className="flex flex-col gap-2">
            <img
              src={shot}
              alt={live.title || live.url || "browser"}
              draggable={false}
              onClick={clickViewport}
              className="block w-full cursor-crosshair rounded-lg border border-line bg-white shadow-sm"
            />
            {!chromeHidden && <p className="text-center text-[10px] text-ink3">{t("browser.clickHint", lang)}</p>}
          </div>
        ) : live?.active ? (
          <div className="flex h-full items-center justify-center gap-2 text-ink3">
            <Spinner size={14} className="text-accent" />
            <span className="text-[11px]">{t("browser.waiting", lang)}</span>
          </div>
        ) : (
          <div className="flex h-full flex-col items-center justify-center gap-2 px-4 text-center text-ink3">
            <IconGlobe size={28} />
            <p className="text-[11px]">{t("browser.inactive", lang)}</p>
          </div>
        )}
      </div>

      {!chromeHidden && (
      <div className="flex items-center gap-1 border-t border-line p-2">
        <input
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault()
              sendText(e.currentTarget.value)
            }
          }}
          placeholder={t("browser.typePh", lang)}
          aria-label={t("browser.typePh", lang)}
          className="h-8 min-w-0 flex-1 rounded-lg border border-line bg-panel2 px-2.5 text-[11.5px] text-ink outline-none placeholder:text-ink3 focus:border-accent"
        />
        <button
          type="button"
          title={t("browser.enter", lang)}
          aria-label={t("browser.enter", lang)}
          onClick={() => void act("key", { key: "Enter" })}
          disabled={!live?.active || busy}
          className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-line text-ink3 hover:bg-hover hover:text-ink disabled:opacity-30"
        >
          <span className="font-mono text-[10px]">↵</span>
        </button>
        <button
          type="button"
          title={t("browser.send", lang)}
          aria-label={t("browser.send", lang)}
          onClick={() => sendText()}
          disabled={!live?.active || busy || !text}
          className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-accent text-white disabled:opacity-30"
        >
          <IconSend size={12} />
        </button>
      </div>
      )}
    </div>
  )
}

function clsDot(active?: boolean, hasError?: boolean): string {
  return `inline-block h-1.5 w-1.5 rounded-full ${hasError ? "bg-err" : active ? "bg-ok" : "bg-ink3"}`
}

export default BrowserPanel
