import { useCallback, useEffect, useState } from "react"
import {
  addKnowledge,
  deleteKnowledge,
  fetchKnowledge,
  saveKnowledgeSettings,
  searchKnowledge,
} from "../knowledgeApi"
import type { Lang } from "../i18n"
import { t } from "../i18n"
import type { KnowledgeDoc, KnowledgeHit } from "../types"
import { useUiStore } from "../store/uiStore"
import { IconFile, IconPlus, IconRefresh, IconSearch, IconTrash } from "./icons"
import { Badge, Button, Field, IconButton, Section, Spinner, TextInput, Toggle, cls } from "./ui"

function formatBytes(size: number): string {
  if (!Number.isFinite(size) || size <= 0) return "0 B"
  if (size >= 1024 * 1024) return `${(size / (1024 * 1024)).toFixed(1)} MB`
  if (size >= 1024) return `${Math.round(size / 1024)} KB`
  return `${size} B`
}

function splitPaths(raw: string): string[] {
  return raw
    .split(/[\n,]+/)
    .map((item) => item.trim())
    .filter(Boolean)
}

/** 设置页的知识库面板：导入项目文档、查看索引、试检索、控制是否注入对话。 */
export default function KnowledgeSettings({ lang }: { lang: Lang }) {
  const requestConfirm = useUiStore((s) => s.requestConfirm)
  const [items, setItems] = useState<KnowledgeDoc[]>([])
  const [enabled, setEnabled] = useState(true)
  const [topK, setTopK] = useState(6)
  const [savedTopK, setSavedTopK] = useState(6)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState<"add" | "delete" | "settings" | "search" | null>(null)
  const [pathText, setPathText] = useState("")
  const [query, setQuery] = useState("")
  const [hits, setHits] = useState<KnowledgeHit[] | null>(null)
  const [notice, setNotice] = useState("")
  const [error, setError] = useState("")

  const load = useCallback(async () => {
    setLoading(true)
    setError("")
    try {
      const data = await fetchKnowledge()
      setItems(data.items || [])
      setEnabled(Boolean(data.enabled))
      const nextTopK = Number(data.top_k) || 6
      setTopK(nextTopK)
      setSavedTopK(nextTopK)
    } catch (e) {
      setError(t("knowledge.loadFailed", lang, { msg: e instanceof Error ? e.message : String(e) }))
    } finally {
      setLoading(false)
    }
  }, [lang])

  useEffect(() => {
    void load()
  }, [load])

  async function persistSettings(nextEnabled: boolean, nextTopK: number): Promise<boolean> {
    setBusy("settings")
    setError("")
    try {
      const data = await saveKnowledgeSettings({ enabled: nextEnabled, top_k: nextTopK })
      setEnabled(Boolean(data.enabled))
      const saved = Number(data.top_k) || 6
      setTopK(saved)
      setSavedTopK(saved)
      setNotice(t("knowledge.saved", lang))
      return true
    } catch (e) {
      setError(t("knowledge.saveFailed", lang, { msg: e instanceof Error ? e.message : String(e) }))
      return false
    } finally {
      setBusy(null)
    }
  }

  function toggleEnabled(next: boolean) {
    const previous = enabled
    setEnabled(next)
    void persistSettings(next, topK).then((ok) => {
      if (!ok) setEnabled(previous)
    })
  }

  function commitTopK() {
    const next = Math.max(1, Math.min(50, Math.round(Number(topK) || 6)))
    setTopK(next)
    if (next !== savedTopK) void persistSettings(enabled, next)
  }

  async function addPaths() {
    const paths = splitPaths(pathText)
    if (paths.length === 0) {
      setError(t("knowledge.pathRequired", lang))
      return
    }
    setBusy("add")
    setError("")
    setNotice("")
    try {
      const data = await addKnowledge(paths)
      setItems(data.items || [])
      if (data.errors?.length) {
        setError(data.errors.join("；"))
      } else {
        setPathText("")
        setNotice(t("knowledge.added", lang, { count: data.added?.length ?? paths.length }))
      }
    } catch (e) {
      setError(t("knowledge.addFailed", lang, { msg: e instanceof Error ? e.message : String(e) }))
    } finally {
      setBusy(null)
    }
  }

  function askDelete(doc: KnowledgeDoc) {
    requestConfirm({
      title: t("knowledge.deleteTitle", lang),
      message: t("knowledge.deleteMessage", lang, { name: doc.name }),
      confirmLabel: t("common.delete", lang),
      danger: true,
      onConfirm: () => void removeDoc(doc.id),
    })
  }

  async function removeDoc(id: string) {
    setBusy("delete")
    setError("")
    setNotice("")
    try {
      const data = await deleteKnowledge(id)
      setItems(data.items || [])
      setNotice(t("knowledge.deleted", lang))
    } catch (e) {
      setError(t("knowledge.deleteFailed", lang, { msg: e instanceof Error ? e.message : String(e) }))
    } finally {
      setBusy(null)
    }
  }

  async function runSearch() {
    const q = query.trim()
    if (!q) {
      setError(t("knowledge.queryRequired", lang))
      return
    }
    setBusy("search")
    setError("")
    setHits(null)
    try {
      const data = await searchKnowledge(q)
      setHits(data.hits || [])
    } catch (e) {
      setError(t("knowledge.searchFailed", lang, { msg: e instanceof Error ? e.message : String(e) }))
    } finally {
      setBusy(null)
    }
  }

  const enabledLabel = enabled ? t("knowledge.on", lang) : t("knowledge.off", lang)

  return (
    <div className="flex flex-col gap-4" data-testid="knowledge-settings">
      {(notice || error) && (
        <div
          className={cls(
            "flex items-start justify-between gap-2 rounded-lg border px-3 py-2 text-xs",
            error ? "border-err/30 bg-err/10 text-err" : "border-ok/30 bg-ok/10 text-ok",
          )}
        >
          <span className="break-words">{error || notice}</span>
          <button
            type="button"
            onClick={() => {
              setError("")
              setNotice("")
            }}
            className="shrink-0 text-ink3 hover:text-ink"
            aria-label={t("common.close", lang)}
          >
            ×
          </button>
        </div>
      )}

      <Section
        title={t("knowledge.title", lang)}
        desc={t("knowledge.desc", lang)}
        action={
          <IconButton title={t("knowledge.refresh", lang)} onClick={() => void load()} disabled={loading || busy !== null}>
            {loading ? <Spinner size={13} /> : <IconRefresh size={14} />}
          </IconButton>
        }
      >
        <div className="flex items-center justify-between gap-3 rounded-lg border border-line bg-panel2/60 px-3 py-2.5">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <span className="text-[12.5px] font-medium text-ink">{t("knowledge.enabled", lang)}</span>
              <Badge tone={enabled ? "ok" : "neutral"}>{enabledLabel}</Badge>
            </div>
            <p className="mt-0.5 text-[11px] leading-relaxed text-ink3">{t("knowledge.enabledHint", lang)}</p>
          </div>
          <Toggle
            checked={enabled}
            disabled={busy === "settings"}
            onChange={toggleEnabled}
            label={t("knowledge.enabled", lang)}
          />
        </div>

        <Field
          label={t("knowledge.topK", lang)}
          hint={t("knowledge.topKHint", lang)}
          htmlFor="knowledge-top-k"
        >
          <div className="flex items-center gap-2">
            <TextInput
              id="knowledge-top-k"
              type="number"
              min={1}
              max={50}
              value={topK}
              disabled={busy === "settings"}
              onChange={(e) => setTopK(Math.max(1, Math.min(50, Number(e.target.value) || 1)))}
              onBlur={commitTopK}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.currentTarget.blur()
                }
              }}
              className="w-24"
            />
            {busy === "settings" && <Spinner size={13} className="text-accent" />}
          </div>
        </Field>

        <Field label={t("knowledge.add", lang)} hint={t("knowledge.addHint", lang)} htmlFor="knowledge-path">
          <div className="flex flex-col gap-2 sm:flex-row">
            <TextInput
              id="knowledge-path"
              value={pathText}
              onChange={(e) => setPathText(e.target.value)}
              placeholder={t("knowledge.addPlaceholder", lang)}
              onKeyDown={(e) => {
                if (e.key === "Enter") void addPaths()
              }}
            />
            <Button
              variant="soft"
              onClick={() => void addPaths()}
              disabled={busy !== null || !pathText.trim()}
              className="shrink-0"
            >
              {busy === "add" ? <Spinner size={13} /> : <IconPlus size={13} />}
              {t("knowledge.addButton", lang)}
            </Button>
          </div>
        </Field>

        <div className="flex flex-col gap-1.5">
          {items.length === 0 ? (
            <div className="rounded-lg border border-dashed border-line px-3 py-5 text-center">
              <IconFile size={20} className="mx-auto text-ink3" />
              <p className="mt-2 text-[12px] text-ink2">{t("knowledge.empty", lang)}</p>
              <p className="mt-0.5 text-[11px] text-ink3">{t("knowledge.emptyHint", lang)}</p>
            </div>
          ) : (
            items.map((doc) => (
              <div
                key={doc.id}
                className="flex items-start gap-2.5 rounded-lg border border-line bg-panel2/50 px-3 py-2.5"
              >
                <IconFile size={15} className="mt-0.5 shrink-0 text-ink3" />
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="truncate text-[12.5px] font-medium text-ink">{doc.name}</span>
                    <Badge>{t("knowledge.chunks", lang, { count: doc.chunks })}</Badge>
                    <span className="font-mono text-[10.5px] text-ink3">{formatBytes(doc.size)}</span>
                  </div>
                  <p className="mt-0.5 truncate font-mono text-[10.5px] text-ink3" title={doc.path}>
                    {doc.path}
                  </p>
                </div>
                <IconButton
                  title={t("knowledge.delete", lang)}
                  onClick={() => askDelete(doc)}
                  disabled={busy !== null}
                  className="shrink-0 text-ink3 hover:text-err"
                >
                  <IconTrash size={13} />
                </IconButton>
              </div>
            ))
          )}
        </div>
      </Section>

      <Section title={t("knowledge.search", lang)} desc={t("knowledge.searchHint", lang)}>
        <div className="flex flex-col gap-2 sm:flex-row">
          <TextInput
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t("knowledge.searchPlaceholder", lang)}
            aria-label={t("knowledge.search", lang)}
            onKeyDown={(e) => {
              if (e.key === "Enter") void runSearch()
            }}
          />
          <Button
            variant="soft"
            onClick={() => void runSearch()}
            disabled={busy !== null || !query.trim()}
            className="shrink-0"
          >
            {busy === "search" ? <Spinner size={13} /> : <IconSearch size={13} />}
            {t("knowledge.searchButton", lang)}
          </Button>
        </div>
        {hits !== null && (
          <div className="flex flex-col gap-2">
            {hits.length === 0 ? (
              <p className="rounded-lg border border-line bg-panel2/50 px-3 py-3 text-[12px] text-ink3">
                {t("knowledge.noHits", lang)}
              </p>
            ) : (
              hits.map((hit) => (
                <div key={`${hit.doc_name}-${hit.index}`} className="rounded-lg border border-line bg-panel2/50 px-3 py-2.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="truncate text-[12px] font-medium text-ink">{hit.doc_name}</span>
                    <Badge tone="accent">#{hit.index}</Badge>
                    <span className="ml-auto font-mono text-[10.5px] text-ink3">{hit.score.toFixed(3)}</span>
                  </div>
                  <p className="mt-1 line-clamp-3 whitespace-pre-wrap break-words text-[11.5px] leading-relaxed text-ink2">
                    {hit.text}
                  </p>
                </div>
              ))
            )}
          </div>
        )}
      </Section>
    </div>
  )
}
