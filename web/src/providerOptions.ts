import { t, type Lang, type TranslationKey } from "./i18n"

/**
 * Provider 文案映射。
 *
 * 这里的数组只承担“值 → i18n key”的查表职责，**不是合法 provider 清单**：
 * 权威清单在后端 `config.ProviderName` / `GET /api/providers/presets`。
 * 新增 provider 时只需改后端字面量，前端不再需要同步第二份名单；
 * 查不到的 provider 直接回退显示原始值，不会消失。
 */
export const PROVIDER_LABELS: Record<string, TranslationKey> = {
  openai_compat: "provider.openaiCompat",
  anthropic: "provider.anthropic",
  openai: "provider.openai",
  gemini: "provider.gemini",
  azure: "provider.azure",
  bedrock: "provider.bedrock",
  ollama: "provider.ollama",
  llama_cpp: "provider.llamaCpp",
  mock: "provider.mock",
}

/** 兼容旧调用点：返回 [value, key] 对，仅用于遍历文案，不应作为选项来源。 */
export const PROVIDER_OPTIONS: [string, TranslationKey][] = Object.entries(PROVIDER_LABELS)

export function providerLabel(provider: string, lang: Lang): string {
  const key = PROVIDER_LABELS[provider]
  return key ? t(key, lang) : provider
}
