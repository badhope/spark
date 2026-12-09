import { fetchWithTimeout, readJson } from "./api"
import type { CapabilityRegistry } from "./capabilityTypes"

/** 只读能力注册表：工具、技能、MCP 的统一索引；不在前端重建列表。 */
export async function fetchCapabilities(): Promise<CapabilityRegistry> {
  return readJson(await fetchWithTimeout("/api/capabilities"))
}
