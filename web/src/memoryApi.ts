import type { MemoryList } from "./types"
import { fetchWithTimeout, readJson } from "./api"

export async function fetchMemories(scope = "current+global"): Promise<MemoryList> {
  return readJson(
    await fetchWithTimeout(`/api/memory?scope=${encodeURIComponent(scope)}`),
  )
}

export async function addMemory(payload: {
  content: string
  type?: string
  importance?: number
  scope?: "current" | "global"
}): Promise<MemoryList & { id: number }> {
  return readJson(
    await fetchWithTimeout("/api/memory", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "add", ...payload }),
    }),
  )
}

export async function deleteMemory(id: number): Promise<MemoryList> {
  return readJson(
    await fetchWithTimeout("/api/memory", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "delete", id }),
    }),
  )
}

export async function archiveMemory(id: number): Promise<MemoryList & { changed?: boolean }> {
  return readJson(
    await fetchWithTimeout("/api/memory", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "archive", id }),
    }),
  )
}

export async function restoreMemory(id: number): Promise<MemoryList & { changed?: boolean }> {
  return readJson(
    await fetchWithTimeout("/api/memory", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "restore", id }),
    }),
  )
}
