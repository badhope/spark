import { lazy, Suspense, useCallback, useEffect, useState } from "react"
import { ShortcutsHelp } from "./components/ShortcutsHelp"
import { QuestionCard } from "./components/QuestionCard"
import { Onboarding } from "./components/Onboarding"
import Toast from "./components/Toast"
import { ConfirmDialog } from "./components/ConfirmDialog"
import { GoalBanner } from "./components/GoalBanner"
import { LoginPage } from "./components/LoginPage"
import { RemoteUnlock, hasPairFromHash } from "./components/RemoteUnlock"
import { t } from "./i18n"
import { fetchAuthMe, fetchStatus, getRemoteToken, heartbeatPresence, isAuthError, setRemoteToken } from "./api"
import type { Status } from "./types"
import { useChatStore } from "./store/chatStore"
import { useSessionStore } from "./store/sessionStore"
import { useUiStore } from "./store/uiStore"
import { loadBindings, matchesBinding } from "./shortcuts"
import { installNotificationWatcher } from "./notify"
import { activateModelProfile, listModelProfiles } from "./api"
import { useIsMobile } from "./useIsMobile"
import { PlatformShell } from "./platform/PlatformShell"
import { useAuthStore } from "./store/authStore"
import { prefetchSettingsConfig } from "./store/settingsCache"

// Heavy, rarely-first-action surfaces are split out of the initial bundle:
// Settings, palette and checkpoint/diff UIs stay out of the first-message path.
const SettingsModal = lazy(() => import("./components/SettingsModal"))
const CommandPalette = lazy(() => import("./components/CommandPalette").then((m) => ({ default: m.CommandPalette })))
const CheckpointModal = lazy(() => import("./components/CheckpointModal").then((m) => ({ default: m.CheckpointModal })))

export default function App() {
  // Selector subscriptions only: subscribing to whole stores re-rendered this
  // root on every streamed token (rAF-batched), which defeated the memoised
  // virtual list underneath.
  const setStatus = useSessionStore((s) => s.setStatus)
  const refreshSessions = useSessionStore((s) => s.refreshSessions)
  const loadInitialHistory = useChatStore((s) => s.loadInitialHistory)
  const closeSettings = useUiStore((s) => s.closeSettings)
  const [pairing] = useState(() => hasPairFromHash())
  const [loginRequired, setLoginRequired] = useState(() => {
    try {
      return new URLSearchParams(window.location.search).get("login") === "1"
    } catch {
      return false
    }
  })
  const [authChecked, setAuthChecked] = useState(false)
  const role = useAuthStore((s) => s.role)
  const lang = useUiStore((s) => s.lang)
  const setAuth = useAuthStore((s) => s.setAuth)
  const isMember = role === "member"

  useEffect(() => {
    if (pairing) return
    // Account probe must precede every business read: a public visitor should
    // see the login screen, not a 401 toast from /api/status.
    fetchAuthMe()
      .then((me) => {
        if (!me.authenticated) {
          setLoginRequired(true)
          return
        }
        setAuth(me.user ?? null, (me.role as "admin" | "member") || "admin", me.auth_enabled)
        setAuthChecked(true)
        setLoginRequired(false)
      })
      .catch(() => {
        setLoginRequired(true)
      })
  }, [pairing, setAuth])

  useEffect(() => {
    if (!authChecked || pairing || loginRequired || isMember) return
    prefetchSettingsConfig()
  }, [authChecked, pairing, loginRequired, isMember])

  useEffect(() => {
    if (!authChecked || pairing || loginRequired || isMember) return
    // Palette/checkpoints are opened from the keyboard and should not show a
    // one-off "Loading…" card on first use. Warm their small chunks after the
    // first paint; settings stays on-demand because it is much heavier.
    const timer = window.setTimeout(() => {
      void import("./components/CommandPalette")
      void import("./components/CheckpointModal")
    }, 1200)
    return () => window.clearTimeout(timer)
  }, [authChecked, pairing, loginRequired, isMember])

  useEffect(() => {
    // A token in the URL is a one-shot legacy device handoff. Account login
    // remains the normal path; a paired token can still be used when present.
    try {
      const params = new URLSearchParams(window.location.search)
      const urlToken = params.get("token")
      if (urlToken) {
        setRemoteToken(urlToken)
        params.delete("token")
        const clean = params.toString()
        window.history.replaceState(null, "", `${window.location.pathname}${clean ? `?${clean}` : ""}${window.location.hash}`)
      }
    } catch {
      /* malformed URL: ignore */
    }
  }, [])

  useEffect(() => {
    if (!authChecked || pairing) return
    fetchStatus()
      .then((s) => {
        setStatus(s)
        useSessionStore.getState().setPlan(s.plan || [])
        refreshSessions()
        loadInitialHistory()
        // A reload while a tool waits for approval must not lose the decision:
        // the phone home reads this before deciding whether to show its priority card.
        useSessionStore.getState().restorePending()
      })
      .catch((e) => {
        if (isAuthError(e)) setLoginRequired(true)
        else useUiStore.getState().pushToast("toast.backendError", "error")
      })
  }, [authChecked, pairing, setStatus, refreshSessions, loadInitialHistory])

  // 回合结束 / 等待审批时的桌面通知（设置 → 展示页可开；默认关）
  useEffect(() => installNotificationWatcher(), [])

  // PWA installability / offline shell. Push already registers the same SW on
  // demand; this covers ordinary visits so “Add to Home Screen” has a worker.
  useEffect(() => {
    if (!("serviceWorker" in navigator)) return
    const register = () => {
      navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => undefined)
    }
    if (document.readyState === "complete") {
      register()
      return
    }
    window.addEventListener("load", register, { once: true })
    return () => window.removeEventListener("load", register)
  }, [])

  // Paired phones report presence while the tab is open; the desktop device
  // list uses this to distinguish an idle-but-open page from a dead token.
  useEffect(() => {
    const ping = () => {
      if (getRemoteToken()) void heartbeatPresence().catch(() => undefined)
    }
    ping()
    const timer = window.setInterval(ping, 60_000)
    return () => window.clearInterval(timer)
  }, [])

  // 深链：`?panel=settings&tab=wiki` / `?panel=palette` / `?panel=files`。
  //
  // 两个用途：截图自动化能直接进到某个面板（不用模拟点击），
  // 用户也能把"这个设置页在哪"直接发给同事。参数非法时静默忽略——
  // 链接写错不该让应用弹错。
  useEffect(() => {
    try {
      if (useAuthStore.getState().role === "member") return
      const params = new URLSearchParams(window.location.search)
      const panel = params.get("panel")
      if (!panel) return
      const ui = useUiStore.getState()
      if (panel === "settings") {
        const tab = params.get("tab")
        ui.openSettingsAt((tab || "model") as Parameters<typeof ui.openSettingsAt>[0])
      } else if (panel === "palette") {
        ui.setPaletteOpen(true)
      } else if (panel === "files") {
        ui.openWorkbench("files")
      } else if (panel === "checkpoints") {
        ui.openCheckpoints()
      }
    } catch {
      /* malformed URL: ignore */
    }
  }, [])

  // 全局快捷键（可在设置 → 快捷键里改，绑定存 localStorage）
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const b = loadBindings()
      if (matchesBinding(e, b.newSession)) {
        e.preventDefault()
        if (!useChatStore.getState().streaming) void useSessionStore.getState().handleNewSession()
      }
      // Ctrl+K must live here, not in CommandPalette: that component is only
      // mounted while the palette is open, so a shortcut defined inside it can
      // never open it.
      if (matchesBinding(e, b.palette) && useAuthStore.getState().role !== "member") {
        e.preventDefault()
        const ui = useUiStore.getState()
        ui.setPaletteOpen(!ui.paletteOpen)
      }
      if (matchesBinding(e, b.toggleSidebar)) {
        e.preventDefault()
        useUiStore.getState().toggleSidebar()
      }
      if (matchesBinding(e, b.terminal) && useAuthStore.getState().role !== "member") {
        e.preventDefault()
        useUiStore.getState().openWorkbench("terminal")
      }
      // 循环最近模型（opencode F2 / Shift+F2 的 Web 等价物）
      if (e.ctrlKey && e.altKey && e.key.toLowerCase() === "m") {
        e.preventDefault()
        void cycleModel()
      }
      // `?` 打开快捷键帮助（Claude Code 习惯）；输入框内不抢键。
      if (matchesBinding(e, b.help)) {
        e.preventDefault()
        useUiStore.getState().openHelp()
      }
      // Esc 停止生成。跳过输入框（用户在用 Esc 取消输入）与任何弹层
      // （它们自己处理 Esc），也跳过待审批状态（Esc 应留给审批动作）。
      if (e.key === "Escape" && !e.defaultPrevented) {
        const target = e.target as HTMLElement | null
        const tag = target?.tagName?.toLowerCase()
        if (tag === "input" || tag === "textarea" || target?.isContentEditable) return
        const ui = useUiStore.getState()
        const overlayOpen =
          ui.paletteOpen || ui.settingsOpen || ui.checkpointsOpen ||
          ui.helpOpen
        if (overlayOpen) return
        if (useSessionStore.getState().approval) return
        if (useChatStore.getState().streaming) {
          e.preventDefault()
          void useSessionStore.getState().handleCancel()
        }
      }
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [])

  const handleSaved = useCallback((s: Status) => {
    setStatus(s)
    useSessionStore.getState().setPlan(s.plan || [])
  }, [setStatus])

  const recovering = useChatStore((s) => s.recovering)
  const settingsOpen = useUiStore((s) => s.settingsOpen)
  const paletteOpen = useUiStore((s) => s.paletteOpen)
  const checkpointsOpen = useUiStore((s) => s.checkpointsOpen)
  const seen = useSeenSurfaces({
    palette: paletteOpen,
    checkpoints: checkpointsOpen,
  })

  const mobile = useIsMobile()

  const overlays = (
    <>
      <Toast />
      <ConfirmDialog />
      <QuestionCard />
      <ShortcutsHelp />
      <Onboarding />
      <Suspense fallback={<SurfaceLoading />}>
        {seen.palette && <CommandPalette />}
        {seen.checkpoints && <CheckpointModal />}
      </Suspense>
      {settingsOpen && !isMember && (
        <Suspense fallback={null}>
          <SettingsModal onClose={closeSettings} onSaved={handleSaved} />
        </Suspense>
      )}
    </>
  )

  if (pairing) return <RemoteUnlock />
  if (loginRequired) return <LoginPage />
  if (!authChecked) {
    return (
      <div className="flex min-h-[100dvh] items-center justify-center gap-2 bg-canvas text-[12px] text-ink3">
        <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-current border-t-transparent" />
        {t("app.checkingAuth", lang)}
      </div>
    )
  }

  if (mobile) {
    return (
      <div
        className="app-frame w-full overflow-hidden text-ink"
        style={{
          height: "100dvh",
          paddingTop: "env(safe-area-inset-top)",
          paddingBottom: "env(safe-area-inset-bottom)",
        }}
      >
        {overlays}
        <GoalBanner />
        <div className="h-full min-h-0 overflow-hidden">
          <PlatformShell mobile recovering={recovering} />
        </div>
      </div>
    )
  }

  return (
    <div className="app-frame flex h-full overflow-hidden text-ink">
      {overlays}
      <GoalBanner />
      <PlatformShell mobile={false} recovering={recovering} />
    </div>
  )
}


/** 在当前模型的最近档案间循环切换（写入后端 active_profile_id）。 */
async function cycleModel(): Promise<void> {
  try {
    const { profiles } = await listModelProfiles()
    const active = profiles.findIndex((p) => p.active)
    if (profiles.length === 0) return
    const next = profiles[(active + 1) % profiles.length]
    if (!next || next.active) return
    const res = await activateModelProfile(next.id)
    useSessionStore.getState().setStatus(res.status)
    useUiStore.getState().pushToast("toast.modelSwitched", "info")
  } catch {
    useUiStore.getState().pushToast("toast.modelSwitchFailed", "error")
  }
}

/** Latch each surface on its first open so local UI state survives a close. */
function useSeenSurfaces(open: Record<string, boolean>): Record<string, boolean> {
  const [seen, setSeen] = useState<Record<string, boolean>>({})
  useEffect(() => {
    const next = Object.keys(open).filter((k) => open[k] && !seen[k])
    // Only re-render when a new surface was opened for the first time.
    if (next.length > 0) {
      setSeen((prev) => {
        const merged = { ...prev }
        for (const key of next) merged[key] = true
        return merged
      })
    }
  }, [open, seen])
  return seen
}

/** Minimal placeholder while a lazily-loaded surface chunk arrives. */
function SurfaceLoading() {
  const lang = useUiStore((s) => s.lang)
  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center bg-black/20 backdrop-blur-[1px]" role="status" aria-live="polite">
      <div className="flex items-center gap-2 rounded-lg border border-line bg-panel px-3 py-2 text-xs text-ink2">
        <span className="h-3 w-3 animate-spin rounded-full border-2 border-current border-t-transparent" />
        <span>{t("common.loading", lang)}</span>
      </div>
    </div>
  )
}
