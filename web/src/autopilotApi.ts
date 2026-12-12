import { fetchWithTimeout, readJson } from "./api"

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

export async function fetchAutopilotRuns(): Promise<AutopilotRun[]> {
  const data = await readJson<{ runs?: AutopilotRun[] }>(await fetchWithTimeout("/api/autopilot"))
  return data.runs ?? []
}

export async function fetchAutopilotRun(id: string): Promise<AutopilotRunDetail> {
  const qs = new URLSearchParams({ id })
  const data = await readJson<{ run?: AutopilotRunDetail }>(
    await fetchWithTimeout(`/api/autopilot?${qs.toString()}`),
  )
  if (!data.run) throw new Error("autopilot run is empty")
  return data.run
}
