import { memo } from "react"
import type { SessionRow } from "../types"
import { useSessionStore } from "../store/sessionStore"
import { useUiStore } from "../store/uiStore"
import { useAuthStore } from "../store/authStore"
import { ContextMeter } from "./ContextMeter"
import { HeaderToolsMenu } from "./HeaderToolsMenu"
import { IconButton, cls } from "./ui"
import { IconCommand, IconHelp, IconMenu, IconShield } from "./icons"
import { t, type Lang, type TranslationKey } from "../i18n"

const APPROVAL_LABELS: Record<string, TranslationKey> = {
  suggest: "approval.mode.suggest",
  "auto-edit": "approval.mode.autoEdit",
  "plan-only": "approval.mode.planOnly",
  "approve-plan": "approval.mode.approvePlan",
  "full-auto": "approval.mode.fullAuto",
}

export const Header = memo(function Header() {
  const status = useSessionStore((s) => s.status)
  const handleCancel = useSessionStore((s) => s.handleCancel)
  const streaming = useChatStoreStreaming()
  const lang = useUiStore((s) => s.lang)
  const setPaletteOpen = useUiStore((s) => s.setPaletteOpen)
  const openHelp = useUiStore((s) => s.openHelp)
  const sidebarOpen = useUiStore((s) => s.sidebarOpen)
  const toggleSidebar = useUiStore((s) => s.toggleSidebar)
  const toggleRightPanel = useUiStore((s) => s.toggleRightPanel)
  const openSettingsAt = useUiStore((s) => s.openSettingsAt)
  const isMember = useAuthStore((s) => s.role) === "member"

  const sessions = useSessionStore((s) => s.sessions)
  const title = (status && status.session_id && sessionTitle(lang, sessions, status.session_id)) || t("common.newChat", lang)
  const approvalKey = status?.approval ? APPROVAL_LABELS[status.approval] : undefined
  const approvalLabel = approvalKey ? t(approvalKey, lang) : status?.approval

  return (
    <header className="app-header glass flex h-12 shrink-0 items-center gap-1 border-b border-line px-2 sm:px-3">
      {!sidebarOpen && (
        <IconButton title={t("header.toggleSidebar", lang)} onClick={toggleSidebar} className="mr-1">
          <IconMenu size={17} />
        </IconButton>
      )}
      <div className="min-w-0 flex-1">
        <div className="flex min-w-0 items-center gap-2">
          <p className="truncate text-[13px] font-semibold tracking-[-0.01em] text-ink">{title}</p>
          {status?.demo_mode && (
            <span
              title={status.demo_reason}
              className="hidden shrink-0 items-center gap-1 rounded-full border border-warn/40 bg-warn/10 px-1.5 py-0.5 text-[10px] font-medium text-warn sm:inline-flex"
            >
              <span className="h-1.5 w-1.5 rounded-full bg-warn breathe" />
              {t("header.demo", lang)}
            </span>
          )}
          {!isMember && approvalLabel && (
            <button
              type="button"
              onClick={() => openSettingsAt("security")}
              title={t("header.permission", lang, { mode: approvalLabel })}
              className="hidden shrink-0 items-center gap-1 rounded-full border border-line bg-panel2 px-1.5 py-0.5 text-[10px] text-ink3 transition-colors hover:border-line2 hover:text-ink sm:inline-flex"
            >
              <IconShield size={11} className="text-accent" />
              {approvalLabel}
            </button>
          )}
        </div>
        {!isMember && status?.workdir && (
          <p className="hidden truncate text-[10px] text-ink3 sm:block" title={status.workdir}>
            {status.workdir}
          </p>
        )}
      </div>

      {streaming && (
        <button
          type="button"
          onClick={handleCancel}
          className="mr-1 flex items-center gap-1.5 rounded-full border border-err/30 bg-err/10 px-2.5 py-1 text-[11px] font-medium text-err transition-colors hover:bg-err/20"
        >
          <span className="h-1.5 w-1.5 rounded-full bg-err breathe" />
          <span className="hidden sm:inline">{t("common.stop", lang)}</span>
        </button>
      )}

      {!isMember && status?.session_cost?.spent_usd != null && (
        <button
          type="button"
          onClick={() => openSettingsAt("model")}
          title={t("header.sessionCostTitle", lang, {
            calls: status.session_tokens?.calls ?? 0,
            rate: ((status.session_tokens?.cache_hit_rate ?? 0) * 100).toFixed(1),
          })}
          className={cls(
            "mr-1 hidden rounded-full border px-2 py-1 font-mono text-[11px] tabular-nums transition-colors sm:inline-flex",
            status.session_cost.budget_usd && status.session_cost.spent_usd >= status.session_cost.budget_usd
              ? "border-err/40 bg-err/10 text-err"
              : "border-line bg-panel2 text-ink2 hover:bg-hover",
          )}
        >
          ${status.session_cost.spent_usd.toFixed(4)}
        </button>
      )}

      <ContextMeter />
      {/* 响应式隐藏必须放在外层 span 上：IconButton 自带 inline-flex，
          与传入的 hidden 同属 display 工具类，胜负取决于 CSS 生成顺序，
          实测 390px 下 9 个按钮全显示、标题被压成 0 宽、演示徽标与计量重叠。
          低频工具收进下拉：九个同级图标让用户无从判断主次。 */}
      {!isMember && <HeaderToolsMenu />}
      {!isMember && (
        <IconButton title={`${t("palette.title", lang)} (Ctrl+K)`} onClick={() => setPaletteOpen(true)}>
          <IconCommand size={16} />
        </IconButton>
      )}
      {/* 工作台：文件/代码/变更/终端/网页/运行/交付，与左侧边栏对称，默认折叠 */}
      {!isMember && (
        <span className="hidden md:inline-flex">
          <IconButton title={t("rightPanel.title", lang)} onClick={toggleRightPanel}>
            <IconMenu size={16} />
          </IconButton>
        </span>
      )}
      {/* 审查报告第五节体验差距：帮助此前只能靠 `?` 键，无可见入口。 */}
      <IconButton title={`${t("help.title", lang)} (?)`} onClick={openHelp}>
        <IconHelp size={16} />
      </IconButton>
    </header>
  )
})

import { useChatStore } from "../store/chatStore"
function useChatStoreStreaming() {
  return useChatStore((s) => s.streaming)
}

/** 会话标题：取当前会话标题（sessionStore.sessions 中匹配） */
/** 会话标题：必须由组件订阅 sessions 后传入，否则侧栏改名后标题不刷新。 */
function sessionTitle(lang: Lang, sessions: SessionRow[], currentId: string): string {
  const row = sessions.find((r) => r.id === currentId)
  return row && row.title && row.title !== "untitled" ? row.title : t("common.newChat", lang)
}
