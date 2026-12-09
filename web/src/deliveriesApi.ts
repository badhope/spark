import { fetchWithTimeout } from "./api"

export type DeliveryStatus = "review" | "accepted" | "rejected" | "rolled_back"

export interface DeliveryFile {
  code?: string
  path?: string
}

export interface DeliveryTest {
  command?: string
  name?: string
  ok?: boolean
  returncode?: number
  output?: string
}

export interface DeliveryApproval {
  action?: string
  tool?: string
}

export interface DeliveryRow {
  id: string
  session_id: string
  task_id?: string
  title: string
  status: DeliveryStatus | string
  summary?: string
  workdir?: string
  files?: DeliveryFile[]
  tests?: DeliveryTest[]
  approvals?: DeliveryApproval[]
  cost?: Record<string, unknown>
  diff_summary?: {
    repo?: boolean
    branch?: string
    status_count?: number
    truncated?: boolean
    diff?: string
    attribution?: string
  }
  checkpoint_id?: string | number | null
  metrics?: Record<string, unknown>
  privacy?: { mode?: string; provider?: string; model?: string; tokens_sent?: number; tokens_received?: number; files_read?: string[]; network_tools?: string[] }
  created_at?: number
  updated_at?: number
}

async function readDeliveryResponse<T>(res: Response): Promise<T> {
  const text = await res.text()
  let data: unknown = null
  try {
    data = text ? JSON.parse(text) : null
  } catch {
    data = null
  }
  if (!res.ok) {
    const nested = (data as { error?: { message?: string } } | null)?.error?.message
    const plain = (data as { error?: string } | null)?.error
    throw new Error(nested || plain || `HTTP ${res.status} ${text.slice(0, 120)}`.trim())
  }
  return data as T
}

export async function fetchDeliveries(): Promise<DeliveryRow[]> {
  const data = await readDeliveryResponse<{ deliveries?: DeliveryRow[] }>(await fetchWithTimeout("/api/deliveries"))
  return data.deliveries ?? []
}

export async function fetchDeliveryMarkdown(id: string): Promise<string> {
  const qs = new URLSearchParams({ id })
  const data = await readDeliveryResponse<{ markdown?: string }>(await fetchWithTimeout(`/api/deliveries/export?${qs.toString()}`))
  if (!data.markdown) throw new Error("delivery markdown is empty")
  return data.markdown
}

export async function updateDeliveryStatus(id: string, status: DeliveryStatus): Promise<void> {
  await readDeliveryResponse<{ ok: boolean }>(
    await fetchWithTimeout("/api/deliveries/update", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id, status }),
    }),
  )
}
