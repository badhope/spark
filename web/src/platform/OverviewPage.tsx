// i18n-exempt: 平台新页面中文首发；F2 拆 i18n 命名空间时统一迁移
import { useMemo, type ReactNode } from "react"
import { useChatStore } from "../store/chatStore"
import { useSessionStore } from "../store/sessionStore"
import { useUiStore } from "../store/uiStore"
import { Button } from "../components/ui"
import { IconChevronRight, IconFolder, IconLayers, IconPlus, IconSpark } from "../components/icons"
import { Card, EmptyHint, PageHeader, SectionTitle, SessionRowItem, Stat, baseName, timeAgo } from "./shared"

export function OverviewPage({
  onOpenSession,
  onNewSession,
}: {
  onOpenSession: (id: string) => void
  onNewSession: () => void
}) {
  const status = useSessionStore((s) => s.status)
  const sessions = useSessionStore((s) => s.sessions)
  const setPage = useUiStore((s) => s.setPlatformPage)
  const openSettings = useUiStore((s) => s.openSettings)
  const streaming = useChatStore((s) => s.streaming)

  const sorted = useMemo(() => [...sessions].sort((a, b) => b.updated_at - a.updated_at), [sessions])
  const projects = useMemo(() => {
    const map = new Map<string, { path: string; count: number; updated: number }>()
    for (const s of sessions) {
      const path = s.workdir || ""
      const cur = map.get(path)
      if (cur) {
        cur.count += 1
        cur.updated = Math.max(cur.updated, s.updated_at)
      } else {
        map.set(path, { path, count: 1, updated: s.updated_at })
      }
    }
    return [...map.values()].sort((a, b) => b.updated - a.updated)
  }, [sessions])

  const current = sorted.find((s) => s.id === status?.session_id)
  const recent = sorted.filter((s) => s.id !== status?.session_id).slice(0, 5)
  const today = new Date().toLocaleDateString("zh-CN", { month: "long", day: "numeric", weekday: "short" })

  return (
    <div className="space-y-7">
      <PageHeader
        title="概览"
        desc={`${today} · ${baseName(status?.workdir || "")}`}
        actions={
          <Button variant="primary" onClick={onNewSession}>
            <IconPlus size={14} />
            新建会话
          </Button>
        }
      />

      <div className="grid grid-cols-2 gap-2.5 lg:grid-cols-4">
        <Stat label="运行状态" value={streaming ? "执行中" : "空闲"} hint={streaming ? "正在生成" : "等待任务"} tone={streaming ? "warn" : "ok"} />
        <Stat label="当前模型" value={status?.model || "未配置"} hint={status?.provider || ""} />
        <Stat label="项目" value={projects.length} hint="按工作目录归并" />
        <Stat label="会话" value={sessions.length} hint={`${recent.length + (current ? 1 : 0)} 个最近活跃`} />
      </div>

      {current ? (
        <Card className="overflow-hidden">
          <div className="flex items-center justify-between gap-3 px-4 py-3.5">
            <div className="min-w-0">
              <p className="text-[10.5px] uppercase tracking-[0.1em] text-ink3">继续上次会话</p>
              <p className="mt-1 truncate text-[15px] font-semibold text-ink">
                {current.title && current.title !== "untitled" ? current.title : "未命名会话"}
              </p>
              <p className="mt-1 flex min-w-0 items-center gap-1.5 truncate text-[11.5px] text-ink3">
                <IconFolder size={11} />
                {current.workdir}
                <span className="text-line2">·</span>
                {timeAgo(current.updated_at)}
              </p>
            </div>
            <Button variant="soft" className="shrink-0 self-start sm:self-auto" onClick={() => onOpenSession(current.id)}>
              继续对话
              <IconChevronRight size={13} />
            </Button>
          </div>
        </Card>
      ) : (
        <Card className="px-4 py-4">
          <div className="flex items-center gap-3">
            <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-accent-soft text-accent">
              <IconSpark size={18} />
            </span>
            <div className="min-w-0 flex-1">
              <p className="text-[13.5px] font-medium text-ink">还没有进行中的会话</p>
              <p className="mt-0.5 text-[11.5px] text-ink3">新建一个会话，描述你要完成的任务。</p>
            </div>
            <Button variant="primary" onClick={onNewSession}>
              开始
            </Button>
          </div>
        </Card>
      )}

      <div className="grid gap-6 lg:grid-cols-[1.15fr_1fr]">
        <section className="min-w-0">
          <SectionTitle
            action={
              <button type="button" className="text-[11.5px] text-ink3 hover:text-ink" onClick={() => setPage("sessions")}>
                全部会话
              </button>
            }
          >
            最近会话
          </SectionTitle>
          {recent.length === 0 ? (
            <EmptyHint title="暂无会话" desc="新建会话后，这里会按最近活动排序。" />
          ) : (
            <div className="overflow-hidden rounded-xl border border-line bg-panel px-1 py-1">
              {recent.map((row) => (
                <SessionRowItem key={row.id} row={row} onOpen={onOpenSession} dense />
              ))}
            </div>
          )}
        </section>

        <section className="min-w-0">
          <SectionTitle
            action={
              <button type="button" className="text-[11.5px] text-ink3 hover:text-ink" onClick={() => setPage("projects")}>
                全部项目
              </button>
            }
          >
            项目
          </SectionTitle>
          {projects.length === 0 ? (
            <EmptyHint title="暂无项目" desc="会话会按工作目录自动归入项目。" />
          ) : (
            <div className="space-y-2">
              {projects.slice(0, 4).map((p) => (
                <Card key={p.path} onClick={() => setPage("projects")} className="px-3.5 py-3">
                  <div className="flex items-center gap-2.5">
                    <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-panel2 text-ink3">
                      <IconFolder size={15} />
                    </span>
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-[13px] font-medium text-ink">{baseName(p.path)}</p>
                      <p className="truncate text-[11px] text-ink3">{p.path}</p>
                    </div>
                    <span className="shrink-0 text-[11px] text-ink3">{p.count} 个会话</span>
                  </div>
                </Card>
              ))}
            </div>
          )}
        </section>
      </div>

      <div className="grid gap-2.5 sm:grid-cols-3">
        <QuickAction icon={<IconPlus size={15} />} label="新建会话" desc="从任务描述开始" onClick={onNewSession} />
        <QuickAction icon={<IconFolder size={15} />} label="浏览项目" desc="按工作目录查看" onClick={() => setPage("projects")} />
        <QuickAction icon={<IconLayers size={15} />} label="平台能力" desc="智能体、技能、MCP" onClick={() => setPage("capabilities")} />
      </div>

      <button type="button" className="text-[11.5px] text-ink3 hover:text-ink" onClick={openSettings}>
        调整模型与工作区设置 →
      </button>
    </div>
  )
}

function QuickAction({ icon, label, desc, onClick }: { icon: ReactNode; label: string; desc: string; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="flex items-center gap-3 rounded-xl border border-line bg-panel px-3.5 py-3 text-left transition-colors hover:border-line2 hover:bg-panel2"
    >
      <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-panel2 text-ink3">{icon}</span>
      <span className="min-w-0">
        <span className="block text-[12.5px] font-medium text-ink">{label}</span>
        <span className="block text-[11px] text-ink3">{desc}</span>
      </span>
    </button>
  )
}
