// i18n-exempt: 平台新页面中文首发；F2 拆 i18n 命名空间时统一迁移
import { memo, useEffect } from "react"
import { useChatStore } from "../store/chatStore"
import { useSessionStore } from "../store/sessionStore"
import { markSessionRead } from "../lib/sessionRead"
import { useUiStore } from "../store/uiStore"
import type { PlatformPage } from "../store/uiStore"
import { ChatView } from "../components/ChatView"
import { Composer } from "../components/Composer"
import { Header } from "../components/Header"
import { ModelStatusBanner } from "../components/ModelStatusBanner"
import { RightPanel } from "../components/RightPanel"
import { Spinner, cls } from "../components/ui"
import {
  IconChat,
  IconChevronDown,
  IconFolder,
  IconHome,
  IconLayers,
  IconPlus,
  IconSettings,
  IconSmartphone,
  IconStop,
} from "../components/icons"
import { CapabilitiesPage } from "./CapabilitiesPage"
import { DevicesPage } from "./DevicesPage"
import { OverviewPage } from "./OverviewPage"
import { ProfilePage } from "./ProfilePage"
import { ProjectsPage } from "./ProjectsPage"
import { SessionsPage } from "./SessionsPage"

const NAV: Array<{ key: PlatformPage; label: string; icon: typeof IconHome }> = [
  { key: "overview", label: "概览", icon: IconHome },
  { key: "projects", label: "项目", icon: IconFolder },
  { key: "sessions", label: "会话", icon: IconChat },
  { key: "capabilities", label: "能力", icon: IconLayers },
]

export const PlatformShell = memo(function PlatformShell({ mobile, recovering = false }: { mobile: boolean; recovering?: boolean }) {
  const page = useUiStore((s) => s.platformPage)
  const setPage = useUiStore((s) => s.setPlatformPage)
  const openSettings = useUiStore((s) => s.openSettings)
  const status = useSessionStore((s) => s.status)
  const sessions = useSessionStore((s) => s.sessions)
  const handleSwitch = useSessionStore((s) => s.handleSwitch)
  const handleNewSession = useSessionStore((s) => s.handleNewSession)
  const handleCancel = useSessionStore((s) => s.handleCancel)
  const streaming = useChatStore((s) => s.streaming)
  const pushToast = useUiStore((s) => s.pushToast)
  const setRightPanelOpen = useUiStore((s) => s.setRightPanelOpen)

  const currentTitle = (() => {
    const id = status?.session_id
    if (!id) return "新会话"
    const row = sessions.find((s) => s.id === id)
    return row?.title && row.title !== "untitled" ? row.title : "新会话"
  })()

  // A conversation opens focused: the workbench only appears when the user
  // explicitly asks for files/changes/terminal.
  useEffect(() => {
    if (page === "chat") setRightPanelOpen(false)
  }, [page, setRightPanelOpen])

  useEffect(() => {
    if (page === "chat" && status?.session_id && !streaming) markSessionRead(status.session_id)
  }, [page, status?.session_id, streaming])

  async function openSession(id: string) {
    markSessionRead(id)
    if (id === status?.session_id) {
      setPage("chat")
      return
    }
    try {
      await handleSwitch(id)
      setPage("chat")
    } catch {
      pushToast("toast.sessionLoadFailed", "error")
    }
  }

  async function newSession() {
    if (streaming) {
      pushToast("mobile.home.newWhileBusy", "info")
      return
    }
    try {
      await handleNewSession()
      setPage("chat")
    } catch {
      pushToast("toast.newSessionFailed", "error")
    }
  }

  // A phone opening the app should land on the dashboard, not a blank chat.
  useEffect(() => {
    if (mobile && page === "chat" && !status?.session_id) setPage("overview")
  }, [mobile, page, status?.session_id, setPage])

  const pageNode =
    page === "projects" ? (
      <ProjectsPage onOpenSession={openSession} onNewSession={newSession} />
    ) : page === "sessions" ? (
      <SessionsPage onOpenSession={openSession} onNewSession={newSession} />
    ) : page === "capabilities" ? (
      <CapabilitiesPage />
    ) : page === "devices" ? (
      <DevicesPage onBack={() => setPage("profile")} />
    ) : page === "profile" ? (
      <ProfilePage />
    ) : (
      <OverviewPage onOpenSession={openSession} onNewSession={newSession} />
    )

  if (mobile) {
    return (
      <div className="flex h-full min-h-0 flex-col bg-canvas">
        {page === "chat" ? (
          <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
            <header className="flex h-12 shrink-0 items-center gap-1 border-b border-line bg-panel px-2">
              <button
                type="button"
                onClick={() => setPage("overview")}
                className="flex h-9 w-9 items-center justify-center rounded-lg text-[17px] text-ink2"
                aria-label="返回概览"
              >
                ←
              </button>
              <div className="min-w-0 flex-1">
                <p className="truncate text-[13px] font-semibold text-ink">{currentTitle}</p>
                <p className="truncate text-[10px] text-ink3">{status?.model || "连接中…"}</p>
              </div>
              {streaming ? (
                <button
                  type="button"
                  onClick={() => void handleCancel()}
                  className="flex h-9 items-center gap-1.5 rounded-full border border-err/30 bg-err/10 px-2.5 text-[11px] font-medium text-err"
                >
                  <IconStop size={11} />
                  停止
                </button>
              ) : (
                <button type="button" onClick={() => void newSession()} className="flex h-9 w-9 items-center justify-center rounded-lg text-ink3" aria-label="新建会话">
                  <IconPlus size={17} />
                </button>
              )}
              <button type="button" onClick={openSettings} className="flex h-9 w-9 items-center justify-center rounded-lg text-ink3" aria-label="设置">
                <IconSettings size={17} />
              </button>
            </header>
            <ModelStatusBanner />
            {recovering && (
              <div className="flex shrink-0 items-center gap-2 border-b border-line bg-panel2 px-3 py-1.5 text-[11px] text-ink2">
                <Spinner size={12} />
                正在恢复会话
              </div>
            )}
            <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
              <ChatView />
              <Composer />
            </div>
          </div>
        ) : (
          <>
            <header className="flex h-12 shrink-0 items-center gap-2 border-b border-line bg-panel px-4">
              <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-accent text-[13px] font-bold text-on-accent">S</span>
              <span className="text-[14px] font-semibold tracking-[-0.01em] text-ink">Spark</span>
              <button
                type="button"
                onClick={() => setPage("projects")}
                className="ml-1 flex min-w-0 items-center gap-1 rounded-md bg-panel2 px-2 py-1 text-[11px] text-ink3"
              >
                <IconFolder size={12} />
                <span className="truncate">{baseNameOf(status?.workdir)}</span>
                <IconChevronDown size={11} />
              </button>
              <div className="ml-auto flex items-center gap-1.5">
                <span className={cls("h-1.5 w-1.5 rounded-full", streaming ? "bg-warn breathe" : "bg-ok")} />
                <span className="max-w-[92px] truncate text-[10.5px] text-ink3">{status?.model || "连接中"}</span>
                <button type="button" onClick={openSettings} className="flex h-8 w-8 items-center justify-center rounded-lg text-ink3" aria-label="设置">
                  <IconSettings size={16} />
                </button>
              </div>
            </header>
            <div className="min-h-0 flex-1 overflow-y-auto overflow-x-hidden px-4 py-4">{pageNode}</div>
          </>
        )}

        {page !== "chat" && (
          <MobilePlatformBar page={page} onPage={setPage} onNew={() => void newSession()} hasApproval={Boolean(useSessionStore.getState().approval)} />
        )}
      </div>
    )
  }

  return (
    <div className="flex h-full min-h-0 w-full flex-1 overflow-hidden bg-canvas text-ink">
      <aside className="flex w-[232px] shrink-0 flex-col border-r border-line bg-panel">
        <div className="px-4 pb-3 pt-4">
          <div className="flex items-center gap-2">
            <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-accent text-[13px] font-bold text-on-accent">S</span>
            <div className="min-w-0">
              <p className="text-[14px] font-semibold leading-tight tracking-[-0.01em] text-ink">Spark</p>
              <p className="text-[9.5px] uppercase tracking-[0.14em] text-ink3">AI Workbench</p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setPage("projects")}
            className="mt-3 flex w-full items-center gap-1.5 rounded-lg border border-line bg-panel2 px-2.5 py-1.5 text-left text-[11px] text-ink2 hover:bg-hover"
          >
            <IconFolder size={13} className="shrink-0 text-ink3" />
            <span className="truncate">{baseNameOf(status?.workdir)}</span>
            <IconChevronDown size={12} className="ml-auto shrink-0 text-ink3" />
          </button>
        </div>

        <nav className="space-y-0.5 px-2">
          {NAV.map((item) => {
            const active = page === item.key
            const Icon = item.icon
            return (
              <button
                key={item.key}
                type="button"
                onClick={() => setPage(item.key)}
                className={cls(
                  "relative flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-[12.5px] transition-colors",
                  active ? "bg-selected font-medium text-ink" : "text-ink2 hover:bg-hover hover:text-ink",
                )}
              >
                {active && <span className="absolute left-0 top-1.5 h-[calc(100%-12px)] w-[2px] rounded-full bg-accent" />}
                <Icon size={16} className={active ? "text-accent" : "text-ink3"} />
                {item.label}
              </button>
            )
          })}
        </nav>

        <div className="mx-3 mt-3 rounded-lg border border-line bg-panel2 px-3 py-2.5">
          <p className="flex items-center gap-1.5 text-[10.5px] text-ink3">
            <span className={cls("h-1.5 w-1.5 rounded-full", streaming ? "bg-warn breathe" : "bg-ok")} />
            {streaming ? "正在执行任务" : "运行正常"}
          </p>
          <p className="mt-1 truncate text-[11.5px] font-medium text-ink">{status?.model || "未配置模型"}</p>
          <p className="truncate text-[10.5px] text-ink3">{status?.provider || ""}</p>
        </div>

        <div className="mt-auto border-t border-line p-2">
          <button
            type="button"
            onClick={() => setPage("profile")}
            className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-[12px] text-ink2 hover:bg-hover"
          >
            <IconSmartphone size={15} className="text-ink3" />
            我的与设备
          </button>
          <button
            type="button"
            onClick={openSettings}
            className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-[12px] text-ink2 hover:bg-hover"
          >
            <IconSettings size={15} className="text-ink3" />
            设置
          </button>
        </div>
      </aside>

      {page === "chat" ? (
        <>
          <div className="flex min-w-0 flex-1 flex-col">
            <Header />
            <ModelStatusBanner />
            {recovering && (
              <div className="flex items-center justify-center gap-2 border-b border-line bg-accent-soft/40 px-3 py-1.5 text-[11.5px] text-ink2">
                <Spinner size={12} className="text-accent" />
                正在恢复会话
              </div>
            )}
            <ChatView />
            <Composer />
          </div>
          <RightPanel />
        </>
      ) : (
        <main className="min-h-0 flex-1 overflow-y-auto">
          <div className="mx-auto w-full max-w-[1040px] px-6 py-6 lg:px-8 lg:py-8">{pageNode}</div>
        </main>
      )}
    </div>
  )
})

function MobilePlatformBar({
  page,
  onPage,
  onNew,
  hasApproval,
}: {
  page: PlatformPage
  onPage: (p: PlatformPage) => void
  onNew: () => void
  hasApproval: boolean
}) {
  const tabs: Array<{ key: PlatformPage; label: string; icon: typeof IconHome }> = [
    { key: "overview", label: "概览", icon: IconHome },
    { key: "projects", label: "项目", icon: IconFolder },
    { key: "sessions", label: "会话", icon: IconChat },
    { key: "profile", label: "我的", icon: IconSmartphone },
  ]
  return (
    <nav className="fixed inset-x-0 bottom-0 z-40 border-t border-line bg-panel/95 backdrop-blur-md" style={{ paddingBottom: "env(safe-area-inset-bottom)" }}>
      <div className="mx-auto grid h-16 max-w-[520px] grid-cols-5 items-center">
        <button
          type="button"
          onClick={onNew}
          className="relative flex h-16 flex-col items-center justify-center gap-0.5 text-[10.5px] font-medium text-ink3"
        >
          <span className="flex h-7 w-7 items-center justify-center rounded-full bg-accent text-on-accent">
            <IconPlus size={16} />
          </span>
          新建
          {hasApproval && <span className="absolute right-6 top-3 h-2 w-2 rounded-full bg-warn" />}
        </button>
        {tabs.map((tab) => {
          const active = page === tab.key || (tab.key === "projects" && page === "capabilities")
          const Icon = tab.icon
          return (
            <button
              key={tab.key}
              type="button"
              onClick={() => onPage(tab.key)}
              className={cls("flex h-16 flex-col items-center justify-center gap-1 text-[10.5px] font-medium", active ? "text-accent" : "text-ink3")}
            >
              <Icon size={19} />
              {tab.label}
            </button>
          )
        })}
      </div>
    </nav>
  )
}

function baseNameOf(path?: string): string {
  if (!path) return "未设置工作区"
  const clean = path.replace(/\/+$/, "")
  return clean.split("/").pop() || clean
}
