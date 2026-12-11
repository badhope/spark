import { fetchWithTimeout } from "./api"

export interface EvalTask {
  id: string
  kind: string
  passed: boolean
  status: string
  turns: number
  tool_calls: number
  changed_files: number
  seconds: number
  input_tokens: number
  output_tokens: number
  total_tokens: number
  cost_usd: number | null
  failure_class: string
  tests_changed: string[]
}

export interface EvalRecovery {
  task: string
  passed: boolean
  recovered_interruptions: number
  tool_calls: number
  changed_files: number
  seconds: number
  input_tokens: number
  output_tokens: number
}

export interface EvalScorecardSummary {
  id: string
  label: string
  mode: string
  model: string
  generated_at: string
  pass_at_1: number | null
  passed: number
  total: number
  interventions: number
  total_tokens: number
  cost_usd: number | null
  recovery_ok: boolean
}

export interface EvalScorecardDetail extends EvalScorecardSummary {
  version?: number
  source?: string
  intervention_source?: string
  tasks: EvalTask[]
  total_input_tokens?: number
  total_output_tokens?: number
  recovery?: EvalRecovery | null
  failure_clusters?: Array<{ class: string; tasks: string[] }>
  known_issues?: string[]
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

export async function fetchEvals(): Promise<EvalScorecardSummary[]> {
  const data = await read<{ scorecards?: EvalScorecardSummary[] }>(await fetchWithTimeout("/api/evals"))
  return data.scorecards ?? []
}

export async function fetchEvalScorecard(id: string): Promise<EvalScorecardDetail> {
  const qs = new URLSearchParams({ id })
  const data = await read<{ scorecard?: EvalScorecardDetail; summary?: EvalScorecardSummary }>(
    await fetchWithTimeout(`/api/evals?${qs.toString()}`),
  )
  if (!data.scorecard) throw new Error("eval scorecard is empty")
  const card = data.scorecard
  const summary = data.summary
  return {
    ...card,
    total_tokens:
      summary?.total_tokens ??
      (card.tasks ?? []).reduce((sum, task) => sum + Number(task.total_tokens ?? 0), 0),
    recovery_ok: summary?.recovery_ok ?? Boolean(card.recovery?.passed),
  }
}
