import type { KnowledgeDoc, KnowledgeHit } from "./types"
import { fetchWithTimeout, readJson } from "./api"

/** 知识库 API 独立成模块，避免把通用 api.ts 继续撑大（文件体量门禁按单文件计）。 */
export interface KnowledgeList {
  items: KnowledgeDoc[]
  enabled: boolean
  top_k: number
}

/** 知识库列表 + 当前开关/召回条数（/api/knowledge action=list）。 */
export async function fetchKnowledge(): Promise<KnowledgeList> {
  return readJson(await fetchWithTimeout("/api/knowledge", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action: "list" }),
  }))
}

/** 把工作区相对路径加入知识库；后端逐条返回错误，不因单条失败中断。 */
export async function addKnowledge(paths: string[]): Promise<{
  added: KnowledgeDoc[]
  errors: string[]
  items: KnowledgeDoc[]
}> {
  return readJson(await fetchWithTimeout("/api/knowledge", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action: "add", paths }),
  }))
}

export async function deleteKnowledge(id: string): Promise<{ ok: boolean; items: KnowledgeDoc[] }> {
  return readJson(await fetchWithTimeout("/api/knowledge", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action: "delete", id }),
  }))
}

export async function searchKnowledge(query: string): Promise<{ hits: KnowledgeHit[] }> {
  return readJson(await fetchWithTimeout("/api/knowledge", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action: "search", query }),
  }, 45_000))
}

/** 知识库开关与召回条数；两个字段都可单独更新，保存后立即生效。 */
export async function saveKnowledgeSettings(patch: { enabled?: boolean; top_k?: number }): Promise<{
  ok: boolean
  enabled: boolean
  top_k: number
}> {
  return readJson(await fetchWithTimeout("/api/knowledge", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action: "settings", ...patch }),
  }))
}

