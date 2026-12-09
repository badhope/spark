import type { FullConfig } from "../types"
import { t, type Lang } from "../i18n"
import { Badge, Field, Section, TextInput, Toggle } from "./ui"

type MemoryConfig = NonNullable<FullConfig["memory"]>

interface Props {
  memory: MemoryConfig
  lang: Lang
  apiKey: string
  onApiKeyChange: (value: string) => void
  onChange: (patch: Partial<MemoryConfig>) => void
}

/** 设置页的长期记忆面板：保留即时编辑，统一由底部“保存设置”提交。 */
export default function MemorySettings({ memory, lang, apiKey, onApiKeyChange, onChange }: Props) {
  return (
    <div className="flex flex-col gap-4" data-testid="memory-settings">
      <Section title={t("memory.title", lang)} desc={t("memory.desc", lang)}>
        <div className="flex items-center justify-between gap-3 rounded-lg border border-line bg-panel2/60 px-3 py-2.5">
          <div className="min-w-0">
            <span className="text-[12.5px] font-medium text-ink">{t("memory.enabled", lang)}</span>
            <p className="mt-0.5 text-[11px] leading-relaxed text-ink3">{t("memory.enabledHint", lang)}</p>
          </div>
          <Toggle
            checked={memory.enabled}
            onChange={(enabled) => onChange({ enabled })}
            label={t("memory.enabled", lang)}
          />
        </div>

        <div className="flex items-center justify-between gap-3 rounded-lg border border-line bg-panel2/60 px-3 py-2.5">
          <div className="min-w-0">
            <span className="text-[12.5px] font-medium text-ink">{t("memory.autoExtract", lang)}</span>
            <p className="mt-0.5 text-[11px] leading-relaxed text-ink3">{t("memory.autoExtractHint", lang)}</p>
          </div>
          <Toggle
            checked={memory.auto_extract}
            onChange={(auto_extract) => onChange({ auto_extract })}
            label={t("memory.autoExtract", lang)}
          />
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          <Field label={t("memory.topK", lang)} hint={t("memory.topKHint", lang)} htmlFor="memory-top-k">
            <TextInput
              id="memory-top-k"
              type="number"
              min={1}
              max={50}
              value={memory.top_k}
              onChange={(e) => onChange({ top_k: Math.max(1, Math.min(50, Number(e.target.value) || 1)) })}
            />
          </Field>
          <Field label={t("memory.capacity", lang)} hint={t("memory.capacityHint", lang)} htmlFor="memory-capacity">
            <TextInput
              id="memory-capacity"
              type="number"
              min={1}
              max={100000}
              value={memory.capacity}
              onChange={(e) => onChange({ capacity: Math.max(1, Math.min(100000, Number(e.target.value) || 1)) })}
            />
          </Field>
        </div>
      </Section>

      <Section title={t("memory.embedding", lang)} desc={t("memory.embeddingHint", lang)}>
        <div className="flex items-center justify-between gap-3 rounded-lg border border-line bg-panel2/60 px-3 py-2.5">
          <div className="min-w-0">
            <span className="text-[12.5px] font-medium text-ink">{t("memory.embedding", lang)}</span>
            <p className="mt-0.5 text-[11px] leading-relaxed text-ink3">{t("memory.embeddingHint", lang)}</p>
          </div>
          <Toggle
            checked={Boolean(memory.embedding_enabled)}
            onChange={(embedding_enabled) => onChange({ embedding_enabled })}
            label={t("memory.embedding", lang)}
          />
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          <Field
            label={t("memory.embeddingModel", lang)}
            hint={t("memory.embeddingModelHint", lang)}
            htmlFor="memory-embedding-model"
          >
            <TextInput
              id="memory-embedding-model"
              value={memory.embedding_model}
              onChange={(e) => onChange({ embedding_model: e.target.value })}
              placeholder="text-embedding-3-small"
            />
          </Field>
          <Field
            label={t("memory.rerank", lang)}
            hint={t("memory.rerankHint", lang)}
            htmlFor="memory-rerank-model"
          >
            <TextInput
              id="memory-rerank-model"
              value={memory.rerank_model ?? ""}
              onChange={(e) => onChange({ rerank_model: e.target.value })}
              placeholder="bge-reranker-v2-m3"
            />
          </Field>
        </div>

        <Field
          label={t("memory.embeddingBase", lang)}
          hint={t("memory.embeddingBaseHint", lang)}
          htmlFor="memory-embedding-base"
        >
          <TextInput
            id="memory-embedding-base"
            value={memory.embedding_base_url ?? ""}
            onChange={(e) => onChange({ embedding_base_url: e.target.value })}
            placeholder="https://api.example.com/v1"
            autoComplete="off"
          />
        </Field>

        <Field
          label={t("memory.embeddingKey", lang)}
          hint={
            <span className="inline-flex items-center gap-1.5">
              {memory.has_embedding_api_key && <Badge tone="ok">{t("memory.embeddingKeySaved", lang)}</Badge>}
              {t("memory.embeddingKeyHint", lang)}
            </span>
          }
          htmlFor="memory-embedding-key"
        >
          <TextInput
            id="memory-embedding-key"
            type="password"
            value={apiKey}
            onChange={(e) => onApiKeyChange(e.target.value)}
            placeholder={memory.has_embedding_api_key ? t("memory.embeddingKeyPlaceholder", lang) : "sk-..."}
            autoComplete="new-password"
          />
        </Field>
      </Section>

      <p className="text-[11px] leading-relaxed text-ink3">{t("memory.saveHint", lang)}</p>
    </div>
  )
}
