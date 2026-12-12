// i18n-exempt: 平台壳层中文首发；F2 拆 i18n 命名空间时统一迁移
import { lazy, memo, Suspense, useEffect, useRef, useState } from "react"
import { useChatStore } from "../store/chatStore"
import { useSessionStore } from "../store/sessionStore"
import { useAuthStore } from "../store/authStore"
import { markSessionRead } from "../lib/sessionRead"
import { useUiStore } from "../store/uiStore"
import { ChatView } from "../components/ChatView"
import { Composer } from "../components/Composer"
import { ApprovalCard } from "../components/ApprovalModal"
import { Header } from "../components/Header"
import { ContextMeter } from "../components/ContextMeter"
import { ModelStatusBanner } from "../components/ModelStatusBanner"
import { ModelReceiptBar } from "../components/ModelReceiptBar"
import { RightPanel } from "../components/RightPanel"
import DeliveryPanel from "../components/DeliveryPanel"
import { Spinner } from "../components/ui"
import { IconArchive, IconChevronDown, IconChevronRight, IconGlobe, IconMenu, IconMore, IconPlus, IconStop, IconTerminal, IconX } from "../components/icons"
import { ProfilePage } from "./ProfilePage"
import { ConversationSidebar } from "./ConversationSidebar"

const TerminalPanel = lazy(() => import("../components/TerminalPanel"))
const BrowserPanel = lazy(() => import("../components/BrowserPanel"))

/**
 * 对话优先的壳层：对话永远是主界面。
 * 会话、项目、置顶、未读收进同一个侧栏（桌面常驻 / 手机抽屉），
 * 能力入口合并进设置，概览/项目/会话不再各自占一个一级页面。
 */
export const PlatformShell = memo(function PlatformShell({ mobile, recovering = false }: { mobile: boolean; recovering?: boolean }) {
  const page = useUiStore((s) => s.platformPage)
  const setPage = useUiStore((s) => s.setPlatformPage)
  const openSettingsAt = useUiStore((s) => s.openSettingsAt)
  const openSettings = useUiStore((s) => s.openSettings)
  const sidebarOpen = useUiStore((s) => s.sidebarOpen)
  const status = useSessionStore((s) => s.status)
  const approval = useSessionStore((s) => s.approval)
  const sessions = useSessionStore((s) => s.sessions)
  const isMember = useAuthStore((s) => s.role) === "member"
  const handleSwitch = useSessionStore((s) => s.handleSwitch)
  const handleNewSession = useSessionStore((s) => s.handleNewSession)
  const handleCancel = useSessionStore((s) => s.handleCancel)
  const streaming = useChatStore((s) => s.streaming)
  const pushToast = useUiStore((s) => s.pushToast)
  const setRightPanelOpen = useUiStore((s) => s.setRightPanelOpen)
  const rightPanelStored = useUiStore((s) => s.rightPanelOpen)
  const rightPanelOpen = !isMember && rightPanelStored
  const workbenchTab = useUiStore((s) => s.workbenchTab)
  const openWorkbench = useUiStore((s) => s.openWorkbench)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [toolsOpen, setToolsOpen] = useState(false)
  const drawerRef = useRef<HTMLDialogElement>(null)

  const configPage = page === "profile"
  const currentTitle = (() => {
    const id = status?.session_id
    if (!id) return "新对话"
    const row = sessions.find((s) => s.id === id)
    return row?.title && row.title !== "untitled" ? row.title : "新对话"
  })()

  useEffect(() => {
    if (!configPage) setRightPanelOpen(false)
  }, [configPage, setRightPanelOpen])

  useEffect(() => {
    if (!configPage && status?.session_id && !streaming) markSessionRead(status.session_id)
  }, [configPage, status?.session_id, streaming])

  useEffect(() => {
    const node = drawerRef.current
    if (!node) return
    if (drawerOpen && !node.open) node.showModal()
    else if (!drawerOpen && node.open) node.close()
  }, [drawerOpen])

  async function openSession(id: string) {
    setDrawerOpen(false)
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

  function openProfile() {
    setDrawerOpen(false)
    setPage("profile")
  }

  function openConfigSettings() {
    setDrawerOpen(false)
    openSettings()
  }

  const configNode = <ProfilePage embedded={mobile} />

  if (mobile) {
    return (
      <div className="flex h-full min-h-0 flex-col bg-canvas">
        {configPage ? (
          <>
            <header className="flex h-12 shrink-0 items-center gap-1 border-b border-line bg-panel px-2">
              <button
                type="button"
                onClick={() => setPage("chat")}
                className="flex h-9 items-center gap-1 rounded-lg px-2 text-[13px] text-ink2 active:bg-selected"
                aria-label="返回对话"
              >
                <span className="text-[17px] leading-none">←</span>
                <span>对话</span>
              </button>
              <p className="min-w-0 flex-1 truncate text-[13px] font-semibold text-ink">
                我的
              </p>
            </header>
            <div className="min-h-0 flex-1 overflow-y-auto px-4 py-4">{configNode}</div>
          </>
        ) : (
          <>
            <header className="flex h-12 shrink-0 items-center gap-0.5 border-b border-line bg-panel px-1.5">
              <button
                type="button"
                onClick={() => setDrawerOpen(true)}
                className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg text-ink2 active:bg-selected"
                aria-label="打开会话列表"
              >
                <IconMenu size={18} />
              </button>
              <div className="min-w-0 flex-1 px-0.5 text-center">
                <p className="truncate text-[14px] font-semibold tracking-[-0.01em] text-ink">{currentTitle}</p>
                <button
                  type="button"
                  onClick={() => openSettingsAt("model")}
                  title="切换模型"
                  aria-label="切换模型"
                  className="mx-auto flex min-h-[24px] max-w-full items-center justify-center gap-1 truncate rounded px-1 text-[10.5px] text-ink3 active:bg-selected"
                >
                  <span className="truncate">{status?.model || "连接中…"}</span>
                  <IconChevronDown size={10} className="shrink-0 opacity-70" />
                </button>
              </div>
              <ContextMeter compact />
              {streaming ? (
                <button
                  type="button"
                  onClick={() => void handleCancel()}
                  className="flex h-9 shrink-0 items-center gap-1 rounded-full border border-err/30 bg-err/10 px-2 text-[11px] font-medium text-err"
                >
                  <IconStop size={11} />
                  停止
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() => void newSession()}
                  className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg text-ink3 active:bg-selected"
                  aria-label="新建会话"
                >
                  <IconPlus size={17} />
                </button>
              )}
              {!isMember && (
                <button
                  type="button"
                  onClick={() => setToolsOpen(true)}
                  className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg text-ink2 active:bg-selected"
                  aria-label="更多工具"
                  aria-haspopup="dialog"
                  aria-expanded={toolsOpen}
                >
                  <IconMore size={18} />
                </button>
              )}
            </header>
            <ModelStatusBanner />
            <ModelReceiptBar compact />
            {recovering && (
              <div className="flex shrink-0 items-center gap-2 border-b border-line bg-panel2 px-3 py-1.5 text-[11px] text-ink2">
                <Spinner size={12} />
                正在恢复会话
              </div>
            )}
            <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
              <ChatView />
              <div className="relative z-20 shrink-0">
                {approval ? <ApprovalCard /> : <Composer compact />}
              </div>
            </div>
          </>
        )}

        <MobileToolsSheet
          open={toolsOpen}
          onClose={() => setToolsOpen(false)}
          onOpen={(tab) => {
            setToolsOpen(false)
            openWorkbench(tab)
          }}
        />

        <dialog
          ref={drawerRef}
          className="mobile-nav-dialog"
          onClose={() => setDrawerOpen(false)}
          onClick={(e) => {
            if (e.target === e.currentTarget) setDrawerOpen(false)
          }}
          aria-label="会话列表"
        >
          <div
            className="h-full w-full overflow-hidden rounded-r-2xl border-r border-line bg-panel shadow-2xl"
            style={{ paddingTop: "env(safe-area-inset-top)", paddingBottom: "env(safe-area-inset-bottom)" }}
          >
            <ConversationSidebar
              variant="drawer"
              onOpenSession={openSession}
              onNewSession={() => {
                setDrawerOpen(false)
                void newSession()
              }}
              onOpenSettings={isMember ? undefined : openConfigSettings}
              onOpenProfile={openProfile}
              onClose={() => setDrawerOpen(false)}
            />
          </div>
        </dialog>

        {!isMember && rightPanelOpen && workbenchTab === "browser" && (
          <div className="fixed inset-0 z-50 flex flex-col bg-panel">
            <header className="flex h-12 shrink-0 items-center gap-1 border-b border-line px-2">
              <button
                type="button"
                onClick={() => setRightPanelOpen(false)}
                className="flex h-9 w-9 items-center justify-center rounded-lg text-ink2"
                aria-label="关闭网页"
              >
                <IconX size={17} />
              </button>
              <p className="min-w-0 flex-1 truncate text-[13px] font-semibold text-ink">网页</p>
            </header>
            <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
              <Suspense fallback={<div className="p-4 text-[11px] text-ink3">加载网页…</div>}>
                <BrowserPanel />
              </Suspense>
            </div>
          </div>
        )}

        {!isMember && rightPanelOpen && workbenchTab === "terminal" && (
          <div className="fixed inset-0 z-50 flex flex-col bg-panel">
            <header className="flex h-12 shrink-0 items-center gap-1 border-b border-line px-2">
              <button
                type="button"
                onClick={() => setRightPanelOpen(false)}
                className="flex h-9 w-9 items-center justify-center rounded-lg text-ink2"
                aria-label="关闭终端"
              >
                <IconX size={17} />
              </button>
              <p className="min-w-0 flex-1 truncate text-[13px] font-semibold text-ink">终端</p>
            </header>
            <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
              <Suspense fallback={<div className="p-4 text-[11px] text-ink3">加载终端…</div>}>
                <TerminalPanel sessionId={status?.session_id || "current"} />
              </Suspense>
            </div>
          </div>
        )}

        {!isMember && rightPanelOpen && workbenchTab === "delivery" && (
          <div className="fixed inset-0 z-50 flex flex-col bg-panel">
            <header className="flex h-12 shrink-0 items-center gap-1 border-b border-line px-2">
              <button
                type="button"
                onClick={() => setRightPanelOpen(false)}
                className="flex h-9 w-9 items-center justify-center rounded-lg text-ink2"
                aria-label="关闭交付账本"
              >
                <IconX size={17} />
              </button>
              <p className="min-w-0 flex-1 truncate text-[13px] font-semibold text-ink">交付账本</p>
            </header>
            <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
              <DeliveryPanel active compact />
            </div>
          </div>
        )}
      </div>
    )
  }

  return (
    <div className="flex h-full min-h-0 w-full flex-1 overflow-hidden bg-canvas text-ink">
      {sidebarOpen && (
        <aside className="flex w-[300px] shrink-0 flex-col border-r border-line bg-panel">
          <ConversationSidebar
            onOpenSession={openSession}
            onNewSession={() => void newSession()}
            onOpenSettings={isMember ? undefined : openConfigSettings}
            onOpenProfile={openProfile}
          />
        </aside>
      )}

      {configPage ? (
        <main className="min-h-0 flex-1 overflow-y-auto">
          <div className="mx-auto w-full max-w-[1040px] px-6 py-6 lg:px-8 lg:py-8">
            <button
              type="button"
              onClick={() => setPage("chat")}
              className="mb-3 flex items-center gap-1 text-[11.5px] text-ink3 hover:text-ink"
            >
              ← 返回对话
            </button>
            {configNode}
          </div>
        </main>
      ) : (
        <>
          <div className="flex min-w-0 flex-1 flex-col">
            <Header />
            <ModelStatusBanner />
            <ModelReceiptBar />
            {recovering && (
              <div className="flex items-center justify-center gap-2 border-b border-line bg-accent-soft/40 px-3 py-1.5 text-[11.5px] text-ink2">
                <Spinner size={12} className="text-accent" />
                正在恢复会话
              </div>
            )}
            <ChatView />
            <div className="relative z-20 shrink-0">
              {approval ? <ApprovalCard /> : <Composer />}
            </div>
          </div>
          {!isMember && <RightPanel />}
        </>
      )}
    </div>
  )
})

type MobileWorkbenchTab = "browser" | "terminal" | "delivery"

function MobileToolsSheet({
  open,
  onClose,
  onOpen,
}: {
  open: boolean
  onClose: () => void
  onOpen: (tab: MobileWorkbenchTab) => void
}) {
  useEffect(() => {
    if (!open) return
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose()
    }
    document.addEventListener("keydown", onKey)
    return () => document.removeEventListener("keydown", onKey)
  }, [open, onClose])

  if (!open) return null
  const items: Array<{ tab: MobileWorkbenchTab; label: string; hint: string; icon: React.ReactNode }> = [
    { tab: "browser", label: "网页", hint: "内置浏览器，打开网页和截图", icon: <IconGlobe size={18} /> },
    { tab: "terminal", label: "终端", hint: "在沙箱里执行命令", icon: <IconTerminal size={18} /> },
    { tab: "delivery", label: "交付账本", hint: "查看任务产物与验收", icon: <IconArchive size={18} /> },
  ]
  return (
    <div
      className="fixed inset-0 z-[70] flex items-end bg-black/40 backdrop-blur-[2px]"
      role="presentation"
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="工作台"
        className="anim-fade-up w-full rounded-t-[22px] border-t border-line bg-panel px-3 pb-[calc(1rem+env(safe-area-inset-bottom))] pt-2 shadow-[0_-20px_60px_rgba(0,0,0,.18)]"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="mx-auto mb-2 h-1 w-10 rounded-full bg-line2" />
        <div className="flex items-center justify-between px-1 pb-2">
          <p className="text-[14px] font-semibold text-ink">工作台</p>
          <button
            type="button"
            onClick={onClose}
            className="flex h-9 w-9 items-center justify-center rounded-lg text-ink3 active:bg-selected"
            aria-label="关闭工作台"
          >
            <IconX size={16} />
          </button>
        </div>
        <div className="flex flex-col gap-1">
          {items.map((item) => (
            <button
              key={item.tab}
              type="button"
              onClick={() => onOpen(item.tab)}
              className="flex min-h-[3.4rem] items-center gap-3 rounded-xl px-3 py-2.5 text-left transition-colors active:bg-selected"
            >
              <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-[10px] bg-accent-soft text-accent">
                {item.icon}
              </span>
              <span className="min-w-0 flex-1">
                <span className="block text-[13px] font-medium text-ink">{item.label}</span>
                <span className="mt-0.5 block text-[10.5px] text-ink3">{item.hint}</span>
              </span>
              <IconChevronRight size={14} className="shrink-0 text-ink3" />
            </button>
          ))}
        </div>
        <p className="px-2 pt-2 text-[10px] leading-relaxed text-ink3">全屏打开，可随时返回</p>
      </div>
    </div>
  )
}
