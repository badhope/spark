// i18n-exempt: 会话优先壳层的中文首发；F2 迁移 i18n 命名空间
import { useEffect, useMemo, useState } from "react"
import { useChatStore } from "../store/chatStore"
import { useSessionStore } from "../store/sessionStore"
import { useUiStore } from "../store/uiStore"
import { Button, cls } from "../components/ui"
import { IconChevronRight, IconFolder, IconPlus, IconSearch, IconSettings, IconX } from "../components/icons"
import { SessionRowItem, baseName, timeAgo } from "./shared"
import { searchSessions, type SessionSearchHit } from "../api"
import { SessionRenameDialog } from "./SessionRenameDialog"
import { ensureReadBaseline, isUnread, loadReadMap, markSessionRead, type ReadMap } from "../lib/sessionRead"
import type { SessionRow } from "../types"

type Props = {
  onOpenSession: (id: string) => void
  onNewSession: () => void
  onOpenSettings?: () => void
  onOpenProfile: () => void
  variant?: "desktop" | "drawer"
  onClose?: () => void
}


/** 命中片段：截取关键词前后窗口，关键词用 mark 强调（不引入第三方高亮）。 */
function highlightSnippet(text: string, needle: string) {
  const clean = text.replace(/\s+/g, " ").trim()
  if (!clean) return ""
  const idx = clean.toLowerCase().indexOf(needle.toLowerCase())
  if (idx < 0) return clean.slice(0, 140)
  const start = Math.max(0, idx - 28)
  const head = (start > 0 ? "…" : "") + clean.slice(start, idx)
  const match = clean.slice(idx, idx + needle.length)
  const tail = clean.slice(idx + needle.length, idx + needle.length + 90)
  return (
    <>
      {head}
      <mark className="rounded bg-accent-soft px-0.5 text-accent">{match}</mark>
      {tail}
    </>
  )
}

/**
 * 对话优先的会话侧栏：桌面常驻，手机放进抽屉。
 * 项目不再单独一页，改成工作区筛选；会话、置顶、未读、运行状态都复用同一行组件。
 */
export function ConversationSidebar({
  onOpenSession,
  onNewSession,
  onOpenSettings,
  onOpenProfile,
  variant = "desktop",
  onClose,
}: Props) {
  const sessions = useSessionStore((s) => s.sessions)
  const currentId = useSessionStore((s) => s.status?.session_id)
  const streaming = useChatStore((s) => s.streaming)
  const handlePin = useSessionStore((s) => s.handlePin)
  const handleArchive = useSessionStore((s) => s.handleArchive)
  const handleDelete = useSessionStore((s) => s.handleDelete)
  const handleRename = useSessionStore((s) => s.handleRename)
  const status = useSessionStore((s) => s.status)
  const [q, setQ] = useState("")
  const [workdir, setWorkdir] = useState("all")
  const [readMap, setReadMap] = useState<ReadMap>(() => loadReadMap())
  const [renameRow, setRenameRow] = useState<SessionRow | null>(null)
  const [hits, setHits] = useState<SessionSearchHit[]>([])
  const [hitsBusy, setHitsBusy] = useState(false)
  const [showAllHits, setShowAllHits] = useState(false)

  useEffect(() => {
    if (sessions.length > 0) setReadMap(ensureReadBaseline(sessions.map((s) => s.id)))
  }, [sessions])

  const workdirs = useMemo(() => {
    const map = new Map<string, number>()
    for (const s of sessions) map.set(s.workdir, (map.get(s.workdir) ?? 0) + 1)
    return [...map.entries()].sort((a, b) => b[1] - a[1])
  }, [sessions])

  // 消息正文检索：标题/keywords 在前端过滤，正文交给后端 FTS5（trigram 中文友好）。
  useEffect(() => {
    const needle = q.trim()
    if (needle.length < 2) {
      setHits([])
      setHitsBusy(false)
      return
    }
    let cancelled = false
    const timer = window.setTimeout(async () => {
      setHitsBusy(true)
      try {
        const res = await searchSessions(needle, 30)
        if (!cancelled) {
          setHits(res.hits ?? [])
          setShowAllHits(false)
        }
      } catch {
        if (!cancelled) setHits([])
      } finally {
        if (!cancelled) setHitsBusy(false)
      }
    }, 250)
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [q])

  const rows = useMemo(() => {
    const needle = q.trim().toLowerCase()
    return [...sessions]
      .sort((a, b) => (b.pinned_at ?? 0) - (a.pinned_at ?? 0) || b.updated_at - a.updated_at)
      .filter((s) => {
        if (workdir !== "all" && s.workdir !== workdir) return false
        if (!needle) return true
        return (
          (s.title || "").toLowerCase().includes(needle) ||
          (s.workdir || "").toLowerCase().includes(needle) ||
          (s.model || "").toLowerCase().includes(needle)
        )
      })
  }, [sessions, q, workdir])

  function open(id: string) {
    markSessionRead(id)
    setReadMap(loadReadMap())
    onOpenSession(id)
    onClose?.()
  }

  return (
    <div className="flex h-full min-h-0 flex-col bg-panel" data-variant={variant}>
      <div className="flex items-start gap-2 px-4 pt-4 pb-3">
        <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-accent text-[13px] font-bold text-on-accent">S</span>
        <div className="min-w-0">
          <p className="text-[14px] font-semibold leading-tight tracking-[-0.01em] text-ink">Spark</p>
          <p className="text-[9.5px] uppercase tracking-[0.14em] text-ink3">AI Workbench</p>
        </div>
        {onClose && (
          <button
            type="button"
            onClick={onClose}
            aria-label="关闭会话列表"
            className="ml-auto flex h-8 w-8 items-center justify-center rounded-lg text-ink3 hover:bg-hover hover:text-ink"
          >
            <IconX size={16} />
          </button>
        )}
      </div>

      <div className="px-3 pb-2">
        <Button variant="primary" full onClick={onNewSession} className="h-9 justify-center text-[12.5px]">
          <IconPlus size={14} />
          新建会话
        </Button>
      </div>

      <div className="flex flex-col gap-1.5 px-3 pb-2">
        <label className="flex h-8 items-center gap-2 rounded-lg border border-line bg-panel2 px-2.5">
          <IconSearch size={13} className="shrink-0 text-ink3" />
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="搜索会话、项目或模型"
            className="h-full w-full bg-transparent text-[11.5px] text-ink outline-none placeholder:text-ink3"
          />
        </label>
        {workdirs.length > 1 && (
          <label className="relative flex h-8 items-center gap-2 rounded-lg border border-line bg-panel2 px-2.5">
            <IconFolder size={13} className="shrink-0 text-ink3" />
            <select
              value={workdir}
              onChange={(e) => setWorkdir(e.target.value)}
              className="h-full w-full appearance-none bg-transparent pr-5 text-[11.5px] text-ink2 outline-none"
            >
              <option value="all">全部项目 · {sessions.length}</option>
              {workdirs.map(([path, count]) => (
                <option key={path} value={path}>
                  {baseName(path)} · {count}
                </option>
              ))}
            </select>
            <IconChevronRight size={12} className="pointer-events-none absolute right-2.5 rotate-90 text-ink3" />
          </label>
        )}
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto overflow-x-hidden px-2 pb-2">
        <div className="flex items-center gap-1.5 px-2 py-1.5">
          <p className="text-[10px] font-bold tracking-wider text-ink3 uppercase">会话</p>
          <span className="text-[10px] text-ink3">{rows.length}</span>
        </div>
        {(hits.length > 0 || hitsBusy) && q.trim().length >= 2 && (
          <div className="mt-1 border-t border-line/70 pt-1.5">
            <div className="flex items-center gap-1.5 px-2 py-1">
              <p className="text-[10px] font-bold tracking-wider text-ink3 uppercase">消息命中</p>
              <span className="text-[10px] text-ink3">{hitsBusy ? "检索中…" : hits.length}</span>
            </div>
            <div className="flex flex-col gap-0.5">
              {hits.slice(0, showAllHits ? hits.length : 12).map((hit) => (
                <button
                  key={`${hit.id}-${hit.match?.snippet?.slice(0, 12) ?? ""}`}
                  type="button"
                  onClick={() => {
                    onOpenSession(hit.id)
                    onClose?.()
                  }}
                  className="flex w-full flex-col gap-0.5 rounded-lg px-2 py-1.5 text-left transition-colors hover:bg-hover"
                >
                  <span className="flex min-w-0 items-center gap-1.5">
                    <span className="truncate text-[12px] font-medium text-ink">{hit.title || "未命名会话"}</span>
                    <span className="shrink-0 text-[10px] text-ink3">{timeAgo(hit.updated_at ?? 0)}</span>
                  </span>
                  <span className="line-clamp-2 text-[11px] leading-snug text-ink3">
                    {hit.match?.kind === "title" ? (
                      <span className="inline-flex items-center gap-1 text-[10.5px] text-ink3">
                        <span className="rounded border border-line px-1 text-[9.5px] leading-4">标题</span>
                        命中会话标题
                      </span>
                    ) : (
                      highlightSnippet(hit.match?.snippet ?? "", q.trim())
                    )}
                  </span>
                </button>
              ))}
            </div>
            {hits.length > 12 && (
              <button
                type="button"
                onClick={() => setShowAllHits((v) => !v)}
                className="mt-0.5 w-full rounded-lg px-2 py-1.5 text-[11px] text-ink3 hover:bg-hover hover:text-ink"
              >
                {showAllHits ? "收起" : `查看全部 ${hits.length} 条`}
              </button>
            )}
          </div>
        )}

        {rows.length === 0 ? (
          <p className="px-2 py-6 text-center text-[11.5px] text-ink3">
            {q ? "没有匹配的会话" : "还没有会话"}
          </p>
        ) : (
          <div className="flex flex-col gap-0.5">
            {rows.map((row) => (
              <SessionRowItem
                key={row.id}
                row={row}
                active={row.id === currentId}
                running={Boolean(row.busy) || (streaming && row.id === currentId)}
                unread={isUnread(row.updated_at, readMap[row.id])}
                dense
                showWorkdir={variant !== "desktop"}
                onOpen={open}
                onPin={(id, pinned) => void handlePin(id, pinned)}
                onRename={(id) => {
                  const row = sessions.find((s) => s.id === id) ?? null
                  setRenameRow(row)
                }}
                onArchive={(id, archived) => void handleArchive(id, archived)}
                onDelete={(id) => {
                  const row = sessions.find((s) => s.id === id)
                  useUiStore.getState().requestConfirm({
                    title: "删除会话？",
                    message: `「${row?.title && row.title !== "untitled" ? row.title : "未命名会话"}」的消息和检查点会一起删除，且不可恢复。`,
                    confirmLabel: "删除",
                    danger: true,
                    onConfirm: () => void handleDelete(id),
                  })
                }}
              />
            ))}
          </div>
        )}
      </div>

      <div className="border-t border-line p-2">
        <div className="mb-1 flex items-center gap-1.5 px-2 py-1 text-[10.5px] text-ink3">
          <span className={cls("h-1.5 w-1.5 shrink-0 rounded-full", streaming ? "bg-warn breathe" : "bg-ok")} />
          <span className="truncate">{streaming ? "正在执行任务" : "运行正常"}</span>
          <span className="text-line2">·</span>
          {onOpenSettings ? (
            <button
              type="button"
              onClick={onOpenSettings}
              title="切换模型"
              className="-ml-1 min-w-0 truncate rounded px-1 text-left text-ink3 hover:bg-hover hover:text-ink2"
            >
              {status?.model || "未配置模型"}
            </button>
          ) : (
            <span className="min-w-0 truncate">{status?.model || "未配置模型"}</span>
          )}
        </div>
        <button
          type="button"
          onClick={onOpenProfile}
          className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-[11.5px] text-ink2 hover:bg-hover"
        >
          <IconSettings size={14} className="text-ink3" />
          我的
        </button>
        {onOpenSettings && (
          <button
            type="button"
            onClick={onOpenSettings}
            className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-[11.5px] text-ink2 hover:bg-hover"
          >
            <IconSettings size={14} className="text-ink3" />
            设置
          </button>
        )}
      </div>

      {renameRow && (
        <SessionRenameDialog
          session={renameRow}
          onClose={() => setRenameRow(null)}
          onSave={(title) => handleRename(renameRow.id, title)}
        />
      )}
    </div>
  )
}
