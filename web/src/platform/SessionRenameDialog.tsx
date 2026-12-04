// i18n-exempt: 会话优先壳层的中文首发；F2 迁移 i18n 命名空间
import { useEffect, useRef, useState } from "react"
import { Button } from "../components/ui"
import { IconX } from "../components/icons"
import type { SessionRow } from "../types"

export function SessionRenameDialog({
  session,
  onClose,
  onSave,
}: {
  session: SessionRow
  onClose: () => void
  onSave: (title: string) => Promise<void>
}) {
  const initial = session.title && session.title !== "untitled" ? session.title : ""
  const [title, setTitle] = useState(initial)
  const [busy, setBusy] = useState(false)
  const inputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    inputRef.current?.focus()
    inputRef.current?.select()
  }, [])

  async function save() {
    const next = title.trim()
    if (!next || busy) return
    setBusy(true)
    try {
      await onSave(next)
      onClose()
    } finally {
      setBusy(false)
    }
  }

  return (
    <div
      className="fixed inset-0 z-[60] flex items-center justify-center bg-black/45 p-4 backdrop-blur-[2px] anim-fade"
      role="dialog"
      aria-modal="true"
      aria-label="重命名会话"
      onClick={onClose}
    >
      <div
        className="anim-fade-up w-full max-w-sm overflow-hidden rounded-2xl border border-line bg-panel shadow-[var(--shadow)]"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between px-5 pt-4 pb-2">
          <h2 className="text-[15px] font-semibold text-ink">重命名会话</h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="关闭"
            className="flex h-7 w-7 items-center justify-center rounded-md text-ink3 hover:bg-hover hover:text-ink"
          >
            <IconX size={14} />
          </button>
        </div>
        <div className="px-5 pb-3">
          <input
            ref={inputRef}
            value={title}
            maxLength={200}
            onChange={(e) => setTitle(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") void save()
              if (e.key === "Escape") onClose()
            }}
            placeholder="给这个会话起个名字"
            className="h-9 w-full rounded-lg border border-line bg-panel2 px-3 text-[13px] text-ink outline-none placeholder:text-ink3 focus:border-accent"
          />
          <p className="mt-1.5 text-[11px] text-ink3">标题只影响会话列表和页面顶部，不会改动消息内容。</p>
        </div>
        <div className="flex justify-end gap-2 border-t border-line bg-panel2/60 px-5 py-3">
          <Button size="sm" onClick={onClose} disabled={busy}>取消</Button>
          <Button size="sm" variant="primary" onClick={() => void save()} disabled={!title.trim() || busy}>
            {busy ? "保存中…" : "保存"}
          </Button>
        </div>
      </div>
    </div>
  )
}
