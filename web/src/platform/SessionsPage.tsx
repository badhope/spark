// i18n-exempt: 平台新页面中文首发；F2 拆 i18n 命名空间时统一迁移
import { useEffect, useMemo, useState } from "react"
import { useChatStore } from "../store/chatStore"
import { useSessionStore } from "../store/sessionStore"
import { Button } from "../components/ui"
import { IconChat, IconPlus, IconSearch } from "../components/icons"
import { Card, EmptyHint, PageHeader, SessionRowItem } from "./shared"
import { ensureReadBaseline, isUnread, loadReadMap, markSessionRead, type ReadMap } from "../lib/sessionRead"

type Filter = "all" | "running" | "unread"

export function SessionsPage({ onOpenSession, onNewSession }: { onOpenSession: (id: string) => void; onNewSession: () => void }) {
  const sessions = useSessionStore((s) => s.sessions)
  const currentId = useSessionStore((s) => s.status?.session_id)
  const streaming = useChatStore((s) => s.streaming)
  const handlePin = useSessionStore((s) => s.handlePin)
  const [q, setQ] = useState("")
  const [filter, setFilter] = useState<Filter>("all")
  const [readMap, setReadMap] = useState<ReadMap>(() => loadReadMap())

  useEffect(() => {
    if (sessions.length > 0) setReadMap(ensureReadBaseline(sessions.map((s) => s.id)))
  }, [sessions])

  const rows = useMemo(() => {
    const sorted = [...sessions].sort(
      (a, b) => (b.pinned_at ?? 0) - (a.pinned_at ?? 0) || b.updated_at - a.updated_at,
    )
    const needle = q.trim().toLowerCase()
    return sorted.filter((s) => {
      const running = Boolean(s.busy) || (streaming && s.id === currentId)
      if (filter === "running" && !running) return false
      if (filter === "unread" && !isUnread(s.updated_at, readMap[s.id])) return false
      if (!needle) return true
      return (
        (s.title || "").toLowerCase().includes(needle) ||
        (s.workdir || "").toLowerCase().includes(needle) ||
        (s.model || "").toLowerCase().includes(needle)
      )
    })
  }, [sessions, q, filter, streaming, currentId, readMap])

  function openRow(id: string) {
    markSessionRead(id)
    setReadMap(loadReadMap())
    onOpenSession(id)
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="会话"
        desc={`共 ${sessions.length} 个会话，置顶优先，其余按最近活动排序。`}
        actions={
          <Button variant="primary" onClick={onNewSession}>
            <IconPlus size={14} />
            新建会话
          </Button>
        }
      />

      <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
        <label className="flex h-9 flex-1 items-center gap-2 rounded-lg border border-line bg-panel px-3">
          <IconSearch size={14} className="text-ink3" />
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="搜索标题、项目路径或模型"
            className="h-full w-full bg-transparent text-[12.5px] text-ink outline-none placeholder:text-ink3"
          />
        </label>
        <div className="flex items-center gap-1 rounded-lg border border-line bg-panel p-1">
          {(["all", "running", "unread"] as Filter[]).map((f) => (
            <button
              key={f}
              type="button"
              onClick={() => setFilter(f)}
              className={`h-7 rounded-md px-3 text-[11.5px] transition-colors ${
                filter === f ? "bg-selected text-ink" : "text-ink3 hover:text-ink"
              }`}
            >
              {f === "all" ? "全部" : f === "running" ? "运行中" : "未读"}
            </button>
          ))}
        </div>
      </div>

      {rows.length === 0 ? (
        <EmptyHint
          icon={<IconChat size={26} />}
          title={q ? "没有匹配的会话" : filter === "unread" ? "没有未读会话" : "还没有会话"}
          desc={q ? "换个关键词，或切到「全部」。" : filter === "unread" ? "所有会话都已读到最新。" : "新建一个会话开始工作。"}
          action={!q && filter !== "unread" ? <Button variant="primary" onClick={onNewSession}>新建会话</Button> : undefined}
        />
      ) : (
        <Card className="overflow-hidden">
          <div className="divide-y divide-line px-1.5 py-1">
            {rows.map((row) => (
              <div key={row.id}>
                <SessionRowItem
                  row={row}
                  active={row.id === currentId}
                  running={Boolean(row.busy) || (streaming && row.id === currentId)}
                  unread={isUnread(row.updated_at, readMap[row.id])}
                  onOpen={openRow}
                  onPin={(id, pinned) => void handlePin(id, pinned)}
                />
                <div className="pb-2 pl-11 pr-3 text-[10.5px] text-ink3">
                  <span className="block truncate font-mono">{row.workdir}</span>
                </div>
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  )
}
