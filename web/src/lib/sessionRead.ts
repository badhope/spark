/** 本机会话已读时间：只记录「看到过哪一版」，不参与后端状态。 */
const KEY = "spark-session-read-at-v1"

export type ReadMap = Record<string, number>

export function loadReadMap(): ReadMap {
  try {
    const raw = window.localStorage.getItem(KEY)
    const parsed = raw ? (JSON.parse(raw) as unknown) : null
    if (!parsed || typeof parsed !== "object") return {}
    const out: ReadMap = {}
    for (const [id, ts] of Object.entries(parsed as Record<string, unknown>)) {
      if (typeof ts === "number" && Number.isFinite(ts)) out[id] = ts
    }
    return out
  } catch {
    return {}
  }
}

function save(map: ReadMap): void {
  try {
    window.localStorage.setItem(KEY, JSON.stringify(map))
  } catch {
    /* storage full / private mode: unread badges simply stop updating */
  }
}

export function markSessionRead(id: string): void {
  if (!id) return
  const map = loadReadMap()
  map[id] = Math.floor(Date.now() / 1000)
  save(map)
}

/** First visit on this device: approximate the baseline, so history is not all "unread". */
export function ensureReadBaseline(ids: string[]): ReadMap {
  const map = loadReadMap()
  if (Object.keys(map).length > 0) return map
  const now = Math.floor(Date.now() / 1000)
  for (const id of ids) map[id] = now
  save(map)
  return map
}

export function isUnread(updatedAt: number | undefined, readAt: number | undefined): boolean {
  return Boolean(updatedAt && (!readAt || updatedAt > readAt))
}
