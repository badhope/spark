import { useCallback, useEffect, useState } from "react"
import type { FullConfig, MemoryEntry } from "../types"
import { t, type Lang } from "../i18n"
import { addMemory, archiveMemory, deleteMemory, fetchMemories, restoreMemory } from "../memoryApi"
import { IconArchive, IconHistory, IconPlus, IconRefresh, IconTrash } from "./icons"
import { Badge, Button, Field, IconButton, Section, Spinner, TextArea, TextInput, Toggle, cls } from "./ui"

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
  const [items, setItems] = useState<MemoryEntry[]>([])
  const [currentScope, setCurrentScope] = useState("")
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState<"add" | "archive" | "restore" | "delete" | "refresh" | null>(null)
  const [showArchived, setShowArchived] = useState(false)
  const [content, setContent] = useState("")
  const [mtype, setMtype] = useState("general")
  const [importance, setImportance] = useState(8)
  const [scope, setScope] = useState<"current" | "global">("current")
  const [notice, setNotice] = useState("")
  const [error, setError] = useState("")

  const load = useCallback(async () => {
    setLoading(true)
    setError("")
    try {
      const data = await fetchMemories("current+global")
      setItems(data.items || [])
      setCurrentScope(String(data.current_scope || ""))
    } catch (e) {
      setError(t("memory.loadFailed", lang, { msg: e instanceof Error ? e.message : String(e) }))
    } finally {
      setLoading(false)
    }
  }, [lang])

  useEffect(() => {
    void load()
  }, [load])

  async function submit() {
    const text = content.trim()
    if (!text) return
    setBusy("add")
    setError("")
    setNotice("")
    try {
      await addMemory({ content: text, type: mtype, importance, scope })
      setContent("")
      setNotice(t("memory.added", lang))
      await load()
    } catch (e) {
      setError(t("memory.addFailed", lang, { msg: e instanceof Error ? e.message : String(e) }))
    } finally {
      setBusy(null)
    }
  }

  async function archive(id: number) {
    setBusy("archive")
    setError("")
    setNotice("")
    try {
      const result = await archiveMemory(id)
      setShowArchived(true)
      setNotice(t(result.changed === false ? "memory.archiveAlready" : "memory.archivedNotice", lang))
      await load()
    } catch (e) {
      setError(t("memory.archiveFailed", lang, { msg: e instanceof Error ? e.message : String(e) }))
    } finally {
      setBusy(null)
    }
  }

  async function restore(id: number) {
    setBusy("restore")
    setError("")
    setNotice("")
    try {
      const result = await restoreMemory(id)
      setNotice(t(result.changed === false ? "memory.restoreAlready" : "memory.restored", lang))
      await load()
    } catch (e) {
      setError(t("memory.restoreFailed", lang, { msg: e instanceof Error ? e.message : String(e) }))
    } finally {
      setBusy(null)
    }
  }

  async function remove(id: number) {
    setBusy("delete")
    setError("")
    setNotice("")
    try {
      await deleteMemory(id)
      setNotice(t("memory.deleted", lang))
      await load()
    } catch (e) {
      setError(t("memory.deleteFailed", lang, { msg: e instanceof Error ? e.message : String(e) }))
    } finally {
      setBusy(null)
    }
  }

  const scopeLabel = (value?: string) =>
    value === "global" ? t("memory.scopeGlobal", lang) : t("memory.scopeWorkspace", lang)
  const archivedCount = items.filter((item) => item.status === "archived").length
  const visibleItems = showArchived ? items : items.filter((item) => item.status !== "archived")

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

        <div className="flex items-center justify-between gap-3 rounded-lg border border-line bg-panel2/60 px-3 py-2.5">
          <div className="min-w-0">
            <span className="text-[12.5px] font-medium text-ink">{t("memory.procedure", lang)}</span>
            <p className="mt-0.5 text-[11px] leading-relaxed text-ink3">{t("memory.procedureHint", lang)}</p>
          </div>
          <Toggle
            checked={memory.procedure_enabled ?? true}
            onChange={(procedure_enabled) => onChange({ procedure_enabled })}
            label={t("memory.procedure", lang)}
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
          <Field label={t("memory.retention", lang)} hint={t("memory.retentionHint", lang)} htmlFor="memory-retention">
            <TextInput
              id="memory-retention"
              type="number"
              min={0}
              max={3650}
              value={memory.retention_days ?? 180}
              onChange={(e) =>
                onChange({ retention_days: Math.max(0, Math.min(3650, Number(e.target.value) || 0)) })
              }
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

      <Section
        title={t("memory.entries", lang)}
        desc={t("memory.entriesHint", lang)}
        action={
          <IconButton
            title={t("memory.refresh", lang)}
            onClick={() => void load()}
            disabled={loading || busy !== null}
          >
            {loading || busy === "refresh" ? <Spinner size={13} /> : <IconRefresh size={14} />}
          </IconButton>
        }
      >
        {(notice || error) && (
          <div
            className={
              "rounded-lg border px-3 py-2 text-[11.5px] " +
              (error ? "border-err/30 bg-err/10 text-err" : "border-ok/30 bg-ok/10 text-ok")
            }
          >
            {error || notice}
          </div>
        )}

        <div className="grid gap-2 sm:grid-cols-[1fr_auto_auto]">
          <TextArea
            value={content}
            onChange={(e) => setContent(e.target.value)}
            placeholder={t("memory.addPlaceholder", lang)}
            rows={2}
            aria-label={t("memory.add", lang)}
          />
          <select
            value={mtype}
            onChange={(e) => setMtype(e.target.value)}
            aria-label={t("memory.type", lang)}
            className="h-9 rounded-lg border border-line bg-panel2 px-2 text-[11.5px] text-ink outline-none focus:border-accent"
          >
            <option value="general">{t("memory.typeGeneral", lang)}</option>
            <option value="preference">{t("memory.typePreference", lang)}</option>
            <option value="project">{t("memory.typeProject", lang)}</option>
            <option value="lesson">{t("memory.typeLesson", lang)}</option>
            <option value="procedure">{t("memory.typeProcedure", lang)}</option>
          </select>
          <select
            value={scope}
            onChange={(e) => setScope(e.target.value as "current" | "global")}
            aria-label={t("memory.scope", lang)}
            className="h-9 rounded-lg border border-line bg-panel2 px-2 text-[11.5px] text-ink outline-none focus:border-accent"
          >
            <option value="current">{t("memory.scopeWorkspace", lang)}</option>
            <option value="global">{t("memory.scopeGlobal", lang)}</option>
          </select>
          <div className="flex items-center gap-2 sm:col-span-3">
            <label className="flex items-center gap-1 text-[10.5px] text-ink3">
              {t("memory.importance", lang)}
              <input
                type="number"
                min={0}
                max={10}
                value={importance}
                onChange={(e) => setImportance(Math.max(0, Math.min(10, Number(e.target.value) || 0)))}
                className="h-7 w-16 rounded-md border border-line bg-panel2 px-1.5 text-[11px] text-ink outline-none focus:border-accent"
              />
            </label>
            <Button
              variant="soft"
              onClick={() => void submit()}
              disabled={busy !== null || !content.trim()}
              className="ml-auto shrink-0"
            >
              {busy === "add" ? <Spinner size={13} /> : <IconPlus size={13} />}
              {t("memory.add", lang)}
            </Button>
          </div>
        </div>

        <div className="flex items-center justify-between gap-2">
          {currentScope && (
            <p className="min-w-0 truncate font-mono text-[10px] text-ink3">
              {t("memory.currentScope", lang)}: {currentScope}
            </p>
          )}
          {archivedCount > 0 && (
            <button
              type="button"
              onClick={() => setShowArchived((value) => !value)}
              className="ring-focus ml-auto inline-flex shrink-0 items-center gap-1 rounded-md px-1.5 py-1 text-[10.5px] text-ink3 transition-colors hover:bg-hover hover:text-ink2"
            >
              <IconHistory size={11} />
              {showArchived
                ? t("memory.hideArchived", lang)
                : t("memory.showArchived", lang, { n: archivedCount })}
            </button>
          )}
        </div>

        {visibleItems.length === 0 ? (
          <div className="rounded-lg border border-dashed border-line px-3 py-4 text-center text-[11.5px] text-ink3">
            {archivedCount > 0 && !showArchived
              ? t("memory.emptyArchivedOnly", lang, { n: archivedCount })
              : t("memory.empty", lang)}
          </div>
        ) : (
          <div className="flex max-h-72 flex-col gap-1.5 overflow-y-auto">
            {visibleItems.map((item) => {
              const archived = item.status === "archived"
              return (
                <div
                  key={item.id}
                  className={cls(
                    "flex items-start gap-2 rounded-lg border border-line px-2.5 py-2",
                    archived ? "bg-panel2/25" : "bg-panel2/50",
                  )}
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <Badge tone={item.scope === "global" ? "accent" : "neutral"}>
                        {scopeLabel(item.scope)}
                      </Badge>
                      {archived && <Badge tone="warn">{t("memory.archived", lang)}</Badge>}
                      <span className="text-[10px] text-ink3">{item.type || "general"}</span>
                      <span className="text-[10px] text-ink3">#{item.id}</span>
                    </div>
                    <p className={cls("mt-1 whitespace-pre-wrap break-words text-[11.5px] leading-relaxed", archived ? "text-ink3" : "text-ink2")}>
                      {item.content}
                    </p>
                  </div>
                  {archived ? (
                    <div className="flex shrink-0 items-center gap-0.5">
                      <IconButton
                        title={t("memory.restore", lang)}
                        onClick={() => void restore(item.id)}
                        disabled={busy !== null}
                        className="text-ink3 hover:text-ok"
                      >
                        {busy === "restore" ? <Spinner size={12} /> : <IconRefresh size={13} />}
                      </IconButton>
                      <IconButton
                        title={t("memory.deleteForever", lang)}
                        onClick={() => void remove(item.id)}
                        disabled={busy !== null}
                        className="text-ink3 hover:text-err"
                      >
                        {busy === "delete" ? <Spinner size={12} /> : <IconTrash size={13} />}
                      </IconButton>
                    </div>
                  ) : (
                    <IconButton
                      title={t("memory.archive", lang)}
                      onClick={() => void archive(item.id)}
                      disabled={busy !== null}
                      className="shrink-0 text-ink3 hover:text-warn"
                    >
                      {busy === "archive" ? <Spinner size={12} /> : <IconArchive size={13} />}
                    </IconButton>
                  )}
                </div>
              )
            })}
          </div>
        )}
      </Section>

      <p className="text-[11px] leading-relaxed text-ink3">{t("memory.saveHint", lang)}</p>
    </div>
  )
}
