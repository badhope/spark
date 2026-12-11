import { fetchWithTimeout, type ReplayTurnSummary } from "./api"

export interface ReplayToolCall {
  id?: string
  name?: string
  arguments?: unknown
  ok?: boolean | null
  result?: unknown
  approval?: unknown
}

export interface ReplayTurnDetail {
  schema?: string
  recorded_at?: number
  session_id?: string
  workdir?: string
  model?: string
  turn: {
    index?: number
    prompt?: string
    resumed?: boolean
    started_at?: number
    duration_ms?: number
    status?: string
    error?: string | null
    usage?: ReplayTurnSummary["usage"]
    text?: string
    reasoning?: string
    tool_calls?: ReplayToolCall[]
    approvals?: Array<Record<string, unknown>>
    plan?: Array<Record<string, unknown>> | null
    checkpoint_id?: number | null
  }
}

export async function fetchReplayTurn(index: number): Promise<ReplayTurnDetail> {
  const qs = new URLSearchParams({ index: String(index) })
  const res = await fetchWithTimeout(`/api/replays/turn?${qs.toString()}`)
  const text = await res.text()
  if (!res.ok) throw new Error(`HTTP ${res.status} ${text.slice(0, 120)}`)
  return JSON.parse(text) as ReplayTurnDetail
}
