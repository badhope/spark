import { useCallback, useEffect, useRef, useState } from "react"
import { fetchFsRead, fsRawUrl } from "../api"
import { t, type Lang } from "../i18n"
import { useUiStore } from "../store/uiStore"
import { IconCheck, IconCopy, IconDownload, IconFile, IconSearch } from "./icons"
import { Button, Spinner, TextInput, cls } from "./ui"
import { CodePreview } from "./CodePreview"

const IMAGE_EXT = new Set(["png", "jpg", "jpeg", "gif", "webp", "bmp", "ico", "avif"])

function isImageName(name: string): boolean {
  const ext = name.includes(".") ? name.split(".").pop()!.toLowerCase() : ""
  return IMAGE_EXT.has(ext)
}

function formatBytes(size?: number): string {
  if (!size || size < 0) return ""
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / 1024 / 1024).toFixed(1)} MB`
}

function downloadFile(name: string, content: string) {
  const url = URL.createObjectURL(new Blob([content], { type: "text/plain;charset=utf-8" }))
  const a = document.createElement("a")
  a.href = url
  a.download = name
  a.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

interface LoadedFile {
  name: string
  path: string
  rel: string
  content: string
  truncated?: boolean
  hasMore?: boolean
  offset?: number
  binary?: boolean
  size?: number
}

interface Props {
  initialPath: string
  onPathChange: (path: string) => void
}

/** 工作台「代码」页：独立于文件树的代码/图片查看器，也可直接输入工作区路径。 */
export default function CodePanel({ initialPath, onPathChange }: Props) {
  const lang = useUiStore((s) => s.lang) as Lang
  const [path, setPath] = useState(initialPath)
  const [data, setData] = useState<LoadedFile | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState("")
  const [copied, setCopied] = useState("")
  const request = useRef(0)

  const load = useCallback(async (raw: string, offset = 0, append = false) => {
    const rel = raw.trim()
    if (!rel) {
      setData(null)
      setError("")
      return
    }
    const seq = ++request.current
    setLoading(true)
    setError("")
    try {
      const res = await fetchFsRead(rel, offset)
      if (seq !== request.current) return
      if (res.error) {
        setData(null)
        setError(res.error)
        return
      }
      const next: LoadedFile = {
        name: res.name ?? rel.split("/").pop() ?? rel,
        path: res.path ?? rel,
        rel,
        content: res.content ?? "",
        truncated: res.has_more ?? res.truncated,
        hasMore: res.has_more ?? res.truncated,
        offset: res.next_offset ?? (res.content ?? "").length,
        binary: res.binary,
        size: res.size,
      }
      setData((current) => {
        if (!append || !current) return next
        return {
          ...current,
          content: current.content + next.content,
          offset: next.offset,
          hasMore: next.hasMore,
          truncated: next.truncated,
        }
      })
    } catch (e) {
      if (seq !== request.current) return
      setData(null)
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      if (seq === request.current) setLoading(false)
    }
  }, [])

  useEffect(() => {
    setPath(initialPath)
    if (initialPath.trim()) void load(initialPath)
  }, [initialPath, load])

  function openPath() {
    const rel = path.trim()
    if (!rel) return
    onPathChange(rel)
    void load(rel)
  }

  async function copyText(text: string, kind: string) {
    try {
      await navigator.clipboard.writeText(text)
      setCopied(kind)
      window.setTimeout(() => setCopied((v) => (v === kind ? "" : v)), 1400)
    } catch {
      /* ignore clipboard denial */
    }
  }

  async function loadMore() {
    if (!data || data.binary || !data.hasMore || loading) return
    await load(data.rel, data.offset ?? data.content.length, true)
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col" data-testid="code-panel">
      <div className="flex flex-col gap-2 border-b border-line px-3 py-2">
        <form
          className="flex items-center gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            openPath()
          }}
        >
          <TextInput
            value={path}
            onChange={(e) => setPath(e.target.value)}
            placeholder={t("code.pathPlaceholder", lang)}
            aria-label={t("workbench.code", lang)}
            className="min-w-0 flex-1 font-mono text-[11px]"
            autoComplete="off"
          />
          <Button variant="soft" type="submit" disabled={!path.trim() || loading} className="shrink-0">
            {loading ? <Spinner size={12} /> : <IconSearch size={12} />}
            {t("code.open", lang)}
          </Button>
        </form>

        {data && (
          <div className="flex items-center gap-2">
            <IconFile size={13} className="shrink-0 text-ink3" />
            <span className="min-w-0 flex-1 truncate text-[12px] font-medium text-ink" title={data.rel}>
              {data.name}
            </span>
            {data.size ? <span className="shrink-0 font-mono text-[10px] text-ink3">{formatBytes(data.size)}</span> : null}
            {data.truncated && <span className="shrink-0 text-[10px] text-warn">{t("rightPanel.truncated", lang)}</span>}
            {data.binary && !isImageName(data.name) && <span className="shrink-0 text-[10px] text-warn">{t("rightPanel.binary", lang)}</span>}
            {data.binary && isImageName(data.name) && (
              <a
                href={fsRawUrl(data.path)}
                target="_blank"
                rel="noopener noreferrer"
                className="shrink-0 rounded-md px-1.5 py-0.5 text-[10.5px] text-ink3 hover:bg-hover hover:text-ink"
              >
                {t("rightPanel.openInNewTab", lang)}
              </a>
            )}
            {!data.binary && (
              <>
                <button
                  type="button"
                  title={t("files.copyPath", lang)}
                  aria-label={t("files.copyPath", lang)}
                  onClick={() => void copyText(data.rel, "path")}
                  className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-ink3 hover:bg-hover hover:text-ink"
                >
                  {copied === "path" ? <IconCheck size={12} className="text-ok" /> : <IconCopy size={12} />}
                </button>
                <button
                  type="button"
                  title={t("rightPanel.copyContent", lang)}
                  aria-label={t("rightPanel.copyContent", lang)}
                  onClick={() => void copyText(data.content, "content")}
                  className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-ink3 hover:bg-hover hover:text-ink"
                >
                  {copied === "content" ? <IconCheck size={12} className="text-ok" /> : <IconCopy size={12} />}
                </button>
                <button
                  type="button"
                  title={t("rightPanel.download", lang)}
                  aria-label={t("rightPanel.download", lang)}
                  onClick={() => downloadFile(data.name, data.content)}
                  className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-ink3 hover:bg-hover hover:text-ink"
                >
                  <IconDownload size={12} />
                </button>
              </>
            )}
          </div>
        )}
      </div>

      <div className="min-h-0 flex-1 overflow-auto p-2">
        {loading && !data ? (
          <p className="px-2 py-1 text-[11px] text-ink3">{t("common.loading", lang)}</p>
        ) : error ? (
          <p className="whitespace-pre-wrap break-words px-2 py-1 text-[11px] text-err">{error}</p>
        ) : data?.binary && isImageName(data.name) ? (
          <div className="flex flex-col items-center gap-2 p-2">
            <img
              src={fsRawUrl(data.path)}
              alt={data.name}
              loading="lazy"
              className="max-h-[70vh] max-w-full rounded-lg border border-line bg-panel object-contain"
            />
            <span className="text-[10.5px] text-ink3">
              {data.name}
              {data.size ? ` · ${formatBytes(data.size)}` : ""}
            </span>
          </div>
        ) : data?.binary ? (
          <p className="px-2 py-1 text-[11px] text-ink3">{t("rightPanel.binaryHint", lang)}</p>
        ) : data ? (
          <div className="flex min-h-0 flex-1 flex-col">
            <CodePreview code={data.content} name={data.name} compact />
            {data.hasMore && (
              <div className="sticky bottom-0 flex items-center justify-center gap-2 border-t border-line bg-panel/95 px-2 py-2">
                <button
                  type="button"
                  disabled={loading}
                  onClick={() => void loadMore()}
                  className={cls("rounded-md border border-line px-2.5 py-1 text-[11px] text-ink hover:bg-hover disabled:opacity-50")}
                >
                  {loading ? t("rightPanel.loading", lang) : t("rightPanel.loadMore", lang)}
                </button>
                <span className="text-[10px] text-ink3">{t("rightPanel.loadMoreHint", lang).replace("{n}", String(data.content.length))}</span>
              </div>
            )}
          </div>
        ) : (
          <div className="flex flex-col items-center gap-1.5 px-2 py-10 text-center">
            <IconFile size={20} className="text-ink3 opacity-60" />
            <p className="text-[12px] font-medium text-ink2">{t("code.empty", lang)}</p>
            <p className="max-w-[240px] text-center text-[11px] leading-relaxed text-ink3">{t("code.emptyHint", lang)}</p>
          </div>
        )}
      </div>
    </div>
  )
}
