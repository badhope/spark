import type { TranslationKey } from "./i18n"

/** Provider list shared by the active-model form and the model-profile editor. */
export const PROVIDER_OPTIONS: [string, TranslationKey][] = [
  ["openai_compat", "provider.openaiCompat"],
  ["anthropic", "provider.anthropic"],
  ["openai", "provider.openai"],
  ["gemini", "provider.gemini"],
  ["azure", "provider.azure"],
  ["bedrock", "provider.bedrock"],
  ["ollama", "provider.ollama"],
  ["llama_cpp", "provider.llamaCpp"],
  ["mock", "provider.mock"],
]
