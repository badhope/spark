import type { FullConfig } from "../types"
import { fetchConfig } from "../api"
import { useAuthStore } from "./authStore"

type Entry = { owner: number; config: FullConfig }

let entry: Entry | null = null

function owner(): number {
  return useAuthStore.getState().user?.id ?? 0
}

/** 同一页面会话内复用上次配置；按登录用户隔离，避免切换账号串配置。 */
export function getCachedConfig(): FullConfig | null {
  return entry && entry.owner === owner() ? entry.config : null
}

export function setCachedConfig(config: FullConfig): void {
  entry = { owner: owner(), config }
}

/**
 * App 启动后预取一次设置配置。设置面板本身仍保留自己的刷新；
 * 这里只是让首次打开不必先看到一个只有 spinner 的空壳。
 */
export function prefetchSettingsConfig(): void {
  const current = owner()
  if (entry && entry.owner === current) return
  void fetchConfig()
    .then((data) => {
      if (owner() === current) entry = { owner: current, config: data }
    })
    .catch(() => undefined)
}
