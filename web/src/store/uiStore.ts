import { create } from "zustand"
import { getDefaultLang, setDefaultLang, t, type Lang, type TranslationKey } from "../i18n"
import type { Palette, Theme } from "../theme"
import { applyPalette, applyTheme, getStoredPalette, getStoredTheme, initTheme } from "../theme"
import type { CheckpointRow } from "../api"
import type { MVP_SETTINGS_TABS, MVP_WORKBENCH_TABS } from "../mvp"

// The manifest is the single source; adding a tab there must not require a
// second hand-maintained union here.
export type WorkbenchTab = (typeof MVP_WORKBENCH_TABS)[number]

/** Conversation-first surfaces. There is no separate overview/projects/sessions page. */
export type PlatformPage = "chat" | "profile"

export type SettingsTab = (typeof MVP_SETTINGS_TABS)[number]

export interface ToastItem {
  id: number
  key: TranslationKey
  kind: "error" | "success" | "info"
  /** 原文消息（API 返回的具体错误）。有它时优先显示，避免只弹一个 "错误"。 */
  message?: string
}

/** 统一的非阻塞确认请求（替代原生 window.confirm，风格与全站一致）。 */
export interface ConfirmRequest {
  title: string
  message?: string
  confirmLabel?: string
  cancelLabel?: string
  danger?: boolean
  onConfirm: () => void
}

interface UiState {
  theme: Theme
  palette: Palette
  setPalette: (p: Palette) => void
  settingsOpen: boolean
  platformPage: PlatformPage
  sidebarOpen: boolean
  rightPanelOpen: boolean
  workbenchTab: WorkbenchTab
  paletteOpen: boolean
  checkpointsOpen: boolean
  helpOpen: boolean
  checkpoints: CheckpointRow[]
  cpsBusy: boolean
  toasts: ToastItem[]
  lang: Lang
  confirm: ConfirmRequest | null
  setTheme: (t: Theme) => void
  cycleTheme: () => void
  openSettings: () => void
  openSettingsAt: (tab: SettingsTab) => void
  closeSettings: () => void
  settingsTab: SettingsTab | null
  setSettingsTab: (tab: SettingsTab | null) => void
  setPlatformPage: (page: PlatformPage) => void
  toggleSidebar: () => void
  setSidebarOpen: (open: boolean) => void
  toggleRightPanel: () => void
  setRightPanelOpen: (open: boolean) => void
  setWorkbenchTab: (tab: WorkbenchTab) => void
  openWorkbench: (tab: WorkbenchTab) => void
  setPaletteOpen: (open: boolean) => void
  openCheckpoints: () => void
  closeCheckpoints: () => void
  openHelp: () => void
  closeHelp: () => void
  setCheckpoints: (rows: CheckpointRow[]) => void
  setCpsBusy: (busy: boolean) => void
  pushToast: (key: TranslationKey, kind?: ToastItem["kind"], message?: string) => void
  dismissToast: (id: number) => void
  setLang: (lang: Lang) => void
  requestConfirm: (req: ConfirmRequest) => void
  dismissConfirm: () => void
}

let toastCounter = 0

export const useUiStore = create<UiState>((set) => ({
  theme: initTheme(),
  palette: getStoredPalette(),
  settingsOpen: false,
  // 对话是唯一默认首页。旧版本把 "profile" 写进 localStorage，
  // 用户重开站点会直接落在“我的/设置”，误以为首页被换掉了。
  platformPage: (() => {
    try { localStorage.removeItem("spark-page") } catch { /* ignore */ }
    return "chat" as PlatformPage
  })(),
  sidebarOpen: window.innerWidth >= 1024,
  rightPanelOpen: false,
  workbenchTab: "files",
  paletteOpen: false,
  checkpointsOpen: false,
  helpOpen: false,
  checkpoints: [],
  cpsBusy: false,
  toasts: [],
  lang: getDefaultLang(),
  confirm: null,

  setTheme: (t) => {
    applyTheme(t)
    set({ theme: t })
  },
  setPalette: (p) => {
    applyPalette(p)
    set({ palette: p })
  },
  cycleTheme: () => {
    const order: Theme[] = ["light", "dark", "system"]
    const cur = getStoredTheme()
    const next = order[(order.indexOf(cur) + 1) % order.length]
    applyTheme(next)
    set({ theme: next })
  },

  openSettings: () => set({ settingsOpen: true, settingsTab: null, checkpointsOpen: false }),
  openSettingsAt: (tab) => set({ settingsOpen: true, settingsTab: tab, checkpointsOpen: false }),
  closeSettings: () => set({ settingsOpen: false }),
  settingsTab: null,
  setSettingsTab: (tab) => set({ settingsTab: tab }),
  setPlatformPage: (page) => {
    // 页面是临时导航，不持久化；刷新后永远回到对话。
    try { localStorage.removeItem("spark-page") } catch { /* ignore */ }
    set({ platformPage: page })
  },

  toggleSidebar: () => set((s) => ({ sidebarOpen: !s.sidebarOpen })),
  setSidebarOpen: (open) => set({ sidebarOpen: open }),
  toggleRightPanel: () => set((s) => ({ rightPanelOpen: !s.rightPanelOpen })),
  setRightPanelOpen: (open) => set({ rightPanelOpen: open }),
  setWorkbenchTab: (tab) => set({ workbenchTab: tab }),
  openWorkbench: (tab) => set({ rightPanelOpen: true, workbenchTab: tab, settingsOpen: false }),
  setPaletteOpen: (open) => set({ paletteOpen: open }),

  openCheckpoints: () => set({ settingsOpen: false, checkpointsOpen: true }),
  closeCheckpoints: () => set({ checkpointsOpen: false }),
  openHelp: () => set({ helpOpen: true }),
  closeHelp: () => set({ helpOpen: false }),
  setCheckpoints: (rows) => set({ checkpoints: rows }),
  setCpsBusy: (busy) => set({ cpsBusy: busy }),

  pushToast: (key, kind = "error", message) => {
    toastCounter += 1
    const id = toastCounter
    set((s) => ({ toasts: [...s.toasts.slice(-3), { id, key, kind, message }] }))
  },
  dismissToast: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),

  setLang: (lang) => {
    setDefaultLang(lang)
    // The static index.html ships zh-CN metadata; keep the document in sync so
    // screen readers, browser translation prompts and share previews agree with
    // the UI language the user actually picked.
    try {
      document.documentElement.setAttribute("lang", lang === "en" ? "en" : "zh-CN")
      document.title = t("app.title", lang)
    } catch {
      /* non-browser (tests) */
    }
    set({ lang })
  },

  requestConfirm: (req) => set({ confirm: req }),
  dismissConfirm: () => set({ confirm: null }),
}))
