import { fetchWithTimeout } from "./api"

/** One persisted team ledger, as projected by GET /api/teams. */
export interface TeamUsage {
  input_tokens?: number
  output_tokens?: number
  reasoning_tokens?: number
  cost_usd?: number
  [key: string]: number | undefined
}

export interface TeamToolTrace {
  name: string
  ok?: boolean
}

export interface TeamMember {
  index?: number
  agent?: string
  brief?: string
  ok?: boolean
  summary?: string
  error?: string
  usage?: TeamUsage
  tools?: TeamToolTrace[]
}

export interface TeamLedgerSummary {
  team_id: string
  goal: string
  mode: string
  started_at: string
  finished_at: string
  member_count: number
  ok_count: number
  status: "ok" | "partial" | "failed" | "unknown"
  error_count: number
  tool_count?: number
  failed_tool_count?: number
  usage: TeamUsage
}

export interface TeamLedgerDetail extends TeamLedgerSummary {
  members: TeamMember[]
  errors?: string[]
  shared_context?: string
  [key: string]: unknown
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

export async function fetchTeams(): Promise<TeamLedgerSummary[]> {
  const data = await read<{ teams?: TeamLedgerSummary[] }>(await fetchWithTimeout("/api/teams"))
  return data.teams ?? []
}

export async function fetchTeam(teamId: string): Promise<TeamLedgerDetail> {
  const qs = new URLSearchParams({ id: teamId })
  const data = await read<{ team?: TeamLedgerDetail; summary?: TeamLedgerSummary }>(
    await fetchWithTimeout(`/api/teams?${qs.toString()}`),
  )
  if (!data.team) throw new Error("team ledger is empty")
  const team = data.team
  const summary = data.summary
  return {
    ...team,
    status: summary?.status ?? "unknown",
    member_count: summary?.member_count ?? team.members?.length ?? 0,
    ok_count:
      summary?.ok_count ??
      (team.members ?? []).filter((member) => member.ok === true).length,
    error_count: summary?.error_count ?? team.errors?.length ?? 0,
    tool_count:
      summary?.tool_count ??
      (team.members ?? []).reduce((total, member) => total + (member.tools?.length ?? 0), 0),
    failed_tool_count:
      summary?.failed_tool_count ??
      (team.members ?? []).reduce(
        (total, member) => total + (member.tools ?? []).filter((tool) => tool.ok === false).length,
        0,
      ),
    usage: summary?.usage ?? {},
  }
}
