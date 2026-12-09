/** One row from the idle task queue. The queue is the upstream of a delivery. */
export interface QueueTask {
  id: string
  title?: string
  prompt?: string
  status: string
  priority?: number
  attempts?: number
  session_id?: string
  error?: string
  result?: string
  cost_usd?: number
  workdir?: string
  kind?: string
  created_at?: number
  started_at?: number
  finished_at?: number
}

export interface QueueSnapshot {
  tasks: QueueTask[]
  paused?: boolean
  counts?: Record<string, number>
}

async function request<T>(path: string): Promise<T> {
  const res = await fetch(path, { credentials: "same-origin" })
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`)
  return (await res.json()) as T
}

/** The queue's own status endpoint; cheap enough to refresh with the ledger. */
export function fetchQueueSnapshot(): Promise<QueueSnapshot> {
  return request<QueueSnapshot>("/api/queue")
}
