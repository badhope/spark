// i18n-exempt: 平台新页面中文首发；F2 拆 i18n 命名空间时统一迁移
import { useMemo, useState } from "react"
import { useSessionStore } from "../store/sessionStore"
import { useUiStore } from "../store/uiStore"
import { Button } from "../components/ui"
import { IconChevronDown, IconFolder, IconPlus } from "../components/icons"
import { Card, EmptyHint, PageHeader, SessionRowItem, baseName, timeAgo } from "./shared"

export function ProjectsPage({ onOpenSession, onNewSession }: { onOpenSession: (id: string) => void; onNewSession: () => void }) {
  const sessions = useSessionStore((s) => s.sessions)
  const currentId = useSessionStore((s) => s.status?.session_id)
  const openSettingsAt = useUiStore((s) => s.openSettingsAt)
  const [open, setOpen] = useState<Record<string, boolean>>({})

  const projects = useMemo(() => {
    const map = new Map<string, { path: string; updated: number; rows: typeof sessions }>()
    for (const s of sessions) {
      const key = s.workdir || ""
      const cur = map.get(key)
      if (cur) {
        cur.rows.push(s)
        cur.updated = Math.max(cur.updated, s.updated_at)
      } else {
        map.set(key, { path: key, updated: s.updated_at, rows: [s] })
      }
    }
    for (const p of map.values()) p.rows.sort((a, b) => b.updated_at - a.updated_at)
    return [...map.values()].sort((a, b) => b.updated - a.updated)
  }, [sessions])

  const streaming = useSessionStore((s) => s.status?.session_id)

  return (
    <div className="space-y-6">
      <PageHeader
        title="项目"
        desc="按工作目录自动归并。每个项目下的会话共享同一份代码与配置。"
        actions={
          <>
            <Button variant="outline" onClick={() => openSettingsAt("project")}>
              工作区设置
            </Button>
            <Button variant="primary" onClick={onNewSession}>
              <IconPlus size={14} />
              新建会话
            </Button>
          </>
        }
      />

      {projects.length === 0 ? (
        <EmptyHint
          icon={<IconFolder size={26} />}
          title="还没有项目"
          desc="新建会话时会把当前工作目录登记为一个项目。"
          action={<Button variant="primary" onClick={onNewSession}>新建会话</Button>}
        />
      ) : (
        <div className="space-y-3">
          {projects.map((p) => {
            const expanded = open[p.path] ?? p === projects[0]
            const activeCount = p.rows.filter((r) => r.id === currentId).length
            return (
              <Card key={p.path} className="overflow-hidden">
                <div className="flex items-center gap-3 px-4 py-3.5">
                  <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-panel2 text-ink3">
                    <IconFolder size={16} />
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <p className="truncate text-[14px] font-semibold text-ink">{baseName(p.path)}</p>
                      {activeCount > 0 && <span className="h-1.5 w-1.5 rounded-full bg-ok" />}
                    </div>
                    <p className="mt-0.5 truncate font-mono text-[11px] text-ink3">{p.path}</p>
                  </div>
                  <div className="hidden shrink-0 text-right sm:block">
                    <p className="text-[11.5px] text-ink2">{p.rows.length} 个会话</p>
                    <p className="text-[10.5px] text-ink3">最近 {timeAgo(p.updated)}</p>
                  </div>
                  <button
                    type="button"
                    className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-ink3 hover:bg-hover hover:text-ink"
                    onClick={() => setOpen((prev) => ({ ...prev, [p.path]: !expanded }))}
                    aria-label={expanded ? "收起" : "展开"}
                  >
                    <IconChevronDown size={15} className={expanded ? "rotate-180 transition-transform" : "transition-transform"} />
                  </button>
                </div>
                {expanded && (
                  <div className="border-t border-line bg-panel2/40 px-1.5 py-1">
                    {p.rows.slice(0, 6).map((row) => (
                      <SessionRowItem
                        key={row.id}
                        row={row}
                        dense
                        active={row.id === currentId}
                        onOpen={onOpenSession}
                      />
                    ))}
                    {p.rows.length > 6 && (
                      <p className="px-2.5 py-2 text-[11px] text-ink3">还有 {p.rows.length - 6} 个会话，可在「会话」页筛选查看。</p>
                    )}
                  </div>
                )}
              </Card>
            )
          })}
        </div>
      )}
      {streaming ? <p className="text-[11px] text-ink3">提示：会话运行中时切换项目不会中断生成。</p> : null}
    </div>
  )
}
