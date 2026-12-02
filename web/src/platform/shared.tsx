// i18n-exempt: 平台新页面中文首发；F2 拆 i18n 命名空间时统一迁移
import type { ReactNode } from "react"
import type { SessionRow } from "../types"
import { cls } from "../components/ui"
import { IconChevronRight, IconFolder, IconChat, IconPin } from "../components/icons"

export function baseName(path: string): string {
  const clean = (path || "").replace(/\/+$/, "")
  const name = clean.split("/").pop()
  return name || clean || "未命名项目"
}

export function timeAgo(seconds?: number): string {
  if (!seconds) return ""
  const diff = Math.max(0, Date.now() / 1000 - seconds)
  if (diff < 60) return "刚刚"
  if (diff < 3600) return `${Math.floor(diff / 60)} 分钟前`
  if (diff < 86400) return `${Math.floor(diff / 3600)} 小时前`
  if (diff < 86400 * 7) return `${Math.floor(diff / 86400)} 天前`
  return new Date(seconds * 1000).toLocaleDateString("zh-CN", { month: "2-digit", day: "2-digit" })
}

export function PageHeader({ title, desc, actions }: { title: string; desc?: string; actions?: ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-3">
      <div className="min-w-0">
        <h1 className="text-[24px] font-semibold leading-tight tracking-[-0.02em] text-ink">{title}</h1>
        {desc && <p className="mt-1.5 text-[12.5px] leading-relaxed text-ink3">{desc}</p>}
      </div>
      {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
    </div>
  )
}

export function Card({ children, className, onClick }: { children: ReactNode; className?: string; onClick?: () => void }) {
  const base = cls(
    "min-w-0 rounded-xl border border-line bg-panel",
    onClick && "cursor-pointer transition-colors hover:border-line2 hover:bg-panel2",
    className,
  )
  if (onClick) {
    return (
      <button type="button" onClick={onClick} className={cls(base, "block w-full text-left")}>
        {children}
      </button>
    )
  }
  return <div className={base}>{children}</div>
}

export function SectionTitle({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="mb-2.5 flex items-center justify-between">
      <h2 className="text-[11px] font-semibold uppercase tracking-[0.12em] text-ink3">{children}</h2>
      {action}
    </div>
  )
}

export function Stat({ label, value, hint, tone }: { label: string; value: ReactNode; hint?: string; tone?: "ok" | "warn" }) {
  return (
    <div className="rounded-xl border border-line bg-panel px-3.5 py-3">
      <p className="text-[10.5px] uppercase tracking-[0.1em] text-ink3">{label}</p>
      <p
        className={cls(
          "mt-1.5 truncate text-[15px] font-semibold tracking-[-0.01em]",
          tone === "ok" ? "text-ok" : tone === "warn" ? "text-warn" : "text-ink",
        )}
      >
        {value}
      </p>
      {hint && <p className="mt-0.5 truncate text-[11px] text-ink3">{hint}</p>}
    </div>
  )
}

export function EmptyHint({ icon, title, desc, action }: { icon?: ReactNode; title: string; desc?: string; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-line px-6 py-10 text-center">
      {icon && <div className="mb-3 text-ink3">{icon}</div>}
      <p className="text-[13.5px] font-medium text-ink">{title}</p>
      {desc && <p className="mt-1 max-w-[320px] text-[12px] leading-relaxed text-ink3">{desc}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  )
}

export function SessionRowItem({
  row,
  active,
  running,
  onOpen,
  onPin,
  dense,
  unread,
  showWorkdir = true,
}: {
  row: SessionRow
  active?: boolean
  running?: boolean
  onOpen: (id: string) => void
  onPin?: (id: string, pinned: boolean) => void
  dense?: boolean
  unread?: boolean
  showWorkdir?: boolean
}) {
  const pinned = Boolean(row.pinned_at)
  return (
    <div
      className={cls(
        "group flex w-full min-w-0 items-center gap-1 rounded-lg transition-colors hover:bg-hover",
        active && "bg-selected/60",
      )}
    >
      <button
        type="button"
        onClick={() => onOpen(row.id)}
        className={cls(
          "flex min-w-0 flex-1 items-center gap-3 overflow-hidden px-2.5 text-left",
          dense ? "py-2" : "py-2.5",
        )}
      >
        <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-panel2 text-ink3">
          <IconChat size={14} />
        </span>
        <span className="min-w-0 flex-1">
          <span className="flex min-w-0 items-center gap-1.5">
            <span className="min-w-0 flex-1 truncate text-[13px] font-medium text-ink">
              {row.title && row.title !== "untitled" ? row.title : "未命名会话"}
            </span>
            {unread && (
              <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-accent" title="未读" />
            )}
            {running && (
              <span className="flex shrink-0 items-center gap-1 text-[10px] font-medium text-ok">
                <span className="h-1.5 w-1.5 rounded-full bg-ok breathe" />
                运行中
              </span>
            )}
          </span>
          <span className="mt-0.5 flex items-center gap-1.5 truncate text-[11px] text-ink3">
            {showWorkdir && (
              <>
                <IconFolder size={11} className="shrink-0" />
                <span className="truncate">{baseName(row.workdir)}</span>
                <span className="text-line2">·</span>
              </>
            )}
            <span className="truncate">{row.model}</span>
            <span className="text-line2">·</span>
            <span className="shrink-0">{timeAgo(row.updated_at)}</span>
          </span>
        </span>
        <IconChevronRight size={14} className="shrink-0 text-ink3 opacity-0 transition-opacity group-hover:opacity-100" />
      </button>
      {onPin && (
        <button
          type="button"
          onClick={() => onPin(row.id, !pinned)}
          aria-label={pinned ? "取消置顶" : "置顶会话"}
          title={pinned ? "取消置顶" : "置顶会话"}
          className={cls(
            "mr-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-md transition-all",
            pinned ? "text-accent hover:bg-hover" : "text-ink3 hover:bg-hover hover:text-ink",
            pinned ? "opacity-100" : "opacity-100 sm:opacity-0 sm:group-hover:opacity-100",
          )}
        >
          <IconPin size={13} />
        </button>
      )}
    </div>
  )
}
