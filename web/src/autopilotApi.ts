import { fetchWithTimeout } from "./api"

/** One persisted Autopilot run, as projected by GET /api/autopilot. */
export interface AutopilotRun {
  id: string
  run_id: string
  session_id: string
  status: string
  phase: string
  turn: number
  started_at?: number
  updated_at?: number
  last_test_ok: boolean
  last_test_command?: string
  last_summary?: string
  last_error?: string
  total_cost_usd: number
  live: boolean
}

export interface AutopilotRunDetail extends AutopilotRun {
  requirement: string
  last_test_output: string
  history: Array<Record<string, unknown>>
}

async function read<T>(res: Response): Promise<T> {
  const text = await res.text()
  let data: unknown = null
  try {
    data = text ? JSON.parse(text) : null
  } catch {
    data = null
  }
  if (!res.ok) {
    const message =
      (data as { error?: string } | null)?.error || `HTTP ${res.status} ${text.slice(0, 120)}`
    throw new Error(message)
  }
  return data as T
}

export async function fetchAutopilotRuns(): Promise<AutopilotRun[]> {
  const data = await read<{ runs?: AutopilotRun[] }>(await fetchWithTimeout("/api/autopilot"))
  return data.runs ?? []
}

export async function fetchAutopilotRun(id: string): Promise<AutopilotRunDetail> {
  const qs = new URLSearchParams({ id })
  const data = await read<{ run?: AutopilotRunDetail }>(
    await fetchWithTimeout(`/api/autopilot?${qs.toString()}`),
  )
  if (!data.run) throw new Error("autopilot run is empty")
  return data.run
}
