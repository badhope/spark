import { fetchWithTimeout, readJson, type ReplayTurnSummary } from "./api"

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
  return readJson<ReplayTurnDetail>(await fetchWithTimeout(`/api/replays/turn?${qs.toString()}`))
}
