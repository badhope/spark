import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from "react"
import { fetchFsTree, type FsEntry } from "../api"
import { ChangesPanel } from "./ChangesPanel"
import { IconArchive, IconChevronRight, IconCommand, IconFile, IconFileDiff, IconFolder, IconGlobe, IconHistory, IconLayers, IconRefresh, IconSearch, IconTerminal, IconX } from "./icons"
import { cls } from "./ui"
import { t } from "../i18n"
import CodePanel from "./CodePanel"
import RunPanel from "./RunPanel"
import DeliveryPanel from "./DeliveryPanel"
import AutopilotPanel from "./AutopilotPanel"
import TeamsPanel from "./TeamsPanel"
import EvidencePanel from "./EvidencePanel"
import { useSessionStore } from "../store/sessionStore"
import { useUiStore } from "../store/uiStore"
import { MVP_WORKBENCH_TABS } from "../mvp"

const TerminalPanel = lazy(() => import("./TerminalPanel"))
const BrowserPanel = lazy(() => import("./BrowserPanel"))


/** 右侧工作台：文件、代码、变更、终端、实时浏览器、本地运行记录、交付账本、Autopilot 与团队账本。 */
export const RightPanel = () => {
  const open = useUiStore((s) => s.rightPanelOpen)
  const setOpen = useUiStore((s) => s.setRightPanelOpen)
  const lang = useUiStore((s) => s.lang)
  const tab = useUiStore((s) => s.workbenchTab)
  const setTab = useUiStore((s) => s.setWorkbenchTab)
  const workdir = useSessionStore((s) => s.status?.workdir ?? "")
  const sessionId = useSessionStore((s) => s.status?.session_id ?? "")

  const [codePath, setCodePath] = useState("")
  const [terminalSeen, setTerminalSeen] = useState(false)
  const [browserSeen, setBrowserSeen] = useState(false)
  // 浏览器工具栏折叠时，工作台的页签头也让位给页面；右上角胶囊可重新展开。
  const [browserChromeFolded, setBrowserChromeFolded] = useState(false)
  const [stack, setStack] = useState<string[]>([])
  const [entries, setEntries] = useState<FsEntry[] | null>(null)
  const [fileQuery, setFileQuery] = useState("")
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState("")
  const visibleEntries = useMemo(() => {
    const q = fileQuery.trim().toLowerCase()
    if (!q) return entries ?? []
    return (entries ?? []).filter((e) => e.name.toLowerCase().includes(q))
  }, [entries, fileQuery])

  const loadDir = useCallback(async (dir: string) => {
    setBusy(true)
    setErr("")
    try {
      const data = await fetchFsTree(dir)
      if (data.error) setErr(data.error)
      else setEntries(data.entries ?? [])
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
      setEntries(null)
    } finally {
      setBusy(false)
    }
  }, [])

  useEffect(() => {
    if (open) void loadDir("")
  }, [open, loadDir])

  useEffect(() => {
    if (!open) {
      // Closing the workbench must also drop the hidden terminal. Otherwise
      // reopening on the files tab would start a shell nobody can see.
      setTerminalSeen(false)
      setBrowserSeen(false)
      setBrowserChromeFolded(false)
      return
    }
    if (!(MVP_WORKBENCH_TABS as readonly string[]).includes(tab)) setTab("files")
    if (tab === "terminal") setTerminalSeen(true)
    if (tab === "browser") setBrowserSeen(true)
  }, [open, tab, setTab])

  const hideWorkbenchHeader = tab === "browser" && browserChromeFolded

  if (!open) {
    return (
      <aside className="flex w-8 shrink-0 flex-col items-center border-l border-line bg-panel py-2">
        <button
          type="button"
          title={t("rightPanel.expand", lang)}
          onClick={() => setOpen(true)}
          className="flex h-8 w-7 items-center justify-center rounded-lg text-ink3 transition-colors hover:bg-hover hover:text-ink"
        >
          <IconChevronRight size={14} className="rotate-180" />
        </button>
      </aside>
    )
  }

  function openFile(name: string) {
    const path = stack.length ? [...stack, name].join("/") : name
    setCodePath(path)
    setTab("code")
  }

  function enterDir(name: string) {
    setStack((s) => [...s, name])
    void loadDir([...stack, name].join("/"))
  }

  function goUp() {
    const next = stack.slice(0, -1)
    setStack(next)
    void loadDir(next.join("/"))
  }

  // 工作台宽度有限，标题只显示 `~` 相对路径；完整路径放在 title 里。
  // 之前这里固定渲染 workdir，进入 src/ 后看起来仍像仓库根目录，容易误判。
  const displayPath = `~${stack.length ? `/${stack.join("/")}` : ""}`
  const fullPath = stack.length ? `${workdir}/${stack.join("/")}` : workdir

  return (
    <>
      {/* 窄屏工作台必须以抽屉覆盖，否则 340–540px 的侧栏会把聊天区挤到不可用。 */}
      <div
        className="fixed inset-0 z-30 bg-black/50 backdrop-blur-[1px] lg:hidden"
        onClick={() => setOpen(false)}
        aria-hidden="true"
      />
      <aside
        data-testid="workbench"
        aria-label={t("rightPanel.title", lang)}
        className={cls(
          "fixed inset-y-0 right-0 z-40 flex w-[min(92vw,380px)] shrink-0 flex-col border-l border-line bg-panel shadow-2xl lg:static lg:z-auto",
          tab === "terminal" || tab === "code" || tab === "run" || tab === "delivery" || tab === "autopilot" || tab === "teams" ? "lg:w-[500px]" : tab === "evidence" ? "lg:w-[600px]" : tab === "browser" ? "lg:w-[560px]" : "lg:w-[340px]",
          "lg:shadow-none",
        )}
      >
      {/* 面板头：tab 切换 + 关闭；浏览器折叠时整行让位给页面 */}
      {!hideWorkbenchHeader && (
      <div className="flex items-center gap-1 border-b border-line px-2 py-2">
        <div className="grid min-w-0 flex-1 grid-cols-5 gap-1" role="tablist" aria-label={t("rightPanel.title", lang)}>
          {(
            [
              ["files", "workbench.files", <IconFolder key="f" size={13} />],
              ["code", "workbench.code", <IconFile key="o" size={13} />],
              ["changes", "workbench.changes", <IconFileDiff key="c" size={13} />],
              ["terminal", "workbench.terminal", <IconTerminal key="t" size={13} />],
              ["browser", "workbench.browser", <IconGlobe key="b" size={13} />],
              ["run", "workbench.run", <IconCommand key="r" size={13} />],
              ["delivery", "workbench.delivery", <IconArchive key="d" size={13} />],
              ["autopilot", "workbench.autopilot", <IconRefresh key="a" size={13} />],
              ["teams", "workbench.teams", <IconLayers key="m" size={13} />],
              ["evidence", "workbench.evidence", <IconHistory key="e" size={13} />],
            ] as const
          ).map(([key, label, icon]) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={tab === key}
              onClick={() => setTab(key)}
              className={cls(
                "flex w-full min-w-0 items-center justify-center gap-1 rounded-[7px] px-1.5 py-1.5 text-[11.5px] font-medium whitespace-nowrap transition-colors duration-150",
                tab === key ? "bg-accent-soft text-accent" : "text-ink3 hover:bg-hover hover:text-ink2",
              )}
              title={t(label, lang)}
            >
              {icon}
              <span className="hidden sm:inline">{t(label, lang)}</span>
            </button>
          ))}
        </div>
        <button
          type="button"
          title={t("rightPanel.close", lang)}
          onClick={() => setOpen(false)}
          className="flex h-7 w-7 items-center justify-center rounded-lg text-ink3 transition-colors hover:bg-hover hover:text-ink"
        >
          <IconX size={14} />
        </button>
      </div>
      )}

      {/* 文件树 tab */}
      {tab === "files" && (
        <div className="flex min-h-0 flex-1 flex-col">
          <div className="flex items-center gap-2 border-b border-line px-3 py-2">
            <IconFolder size={11} className="shrink-0 text-ink3" />
            <span className="min-w-0 flex-1 truncate font-mono text-[10.5px] text-ink3" title={fullPath}>
              {displayPath}
            </span>
            {entries !== null && (
              <span className="shrink-0 text-[10px] text-ink3">{entries.length}</span>
            )}
          </div>
          <div className="border-b border-line px-2 py-1.5">
            <div className="relative">
              <IconSearch size={11} className="pointer-events-none absolute top-2 left-2 text-ink3" />
              <input
                value={fileQuery}
                onChange={(e) => setFileQuery(e.target.value)}
                placeholder={t("rightPanel.searchPh", lang)}
                aria-label={t("rightPanel.searchPh", lang)}
                className="h-7 w-full rounded-md border border-line bg-panel2 pr-7 pl-6 text-[11px] text-ink outline-none placeholder:text-ink3 focus:border-accent"
              />
              {fileQuery && (
                <button
                  type="button"
                  onClick={() => setFileQuery("")}
                  title={t("common.clear", lang)}
                  className="absolute top-1 right-1 flex h-5 w-5 items-center justify-center rounded text-ink3 hover:bg-hover hover:text-ink"
                >
                  <IconX size={11} />
                </button>
              )}
            </div>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto p-2">
            {stack.length > 0 && (
              <button
                type="button"
                onClick={goUp}
                className="mb-1 flex w-full items-center gap-1.5 rounded-lg px-2 py-1.5 text-[12px] text-ink2 transition-colors hover:bg-hover"
              >
                <IconChevronRight size={12} className="-rotate-90" />
                ..
              </button>
            )}
            {busy && entries === null ? (
              <div className="flex flex-col gap-1.5 px-2 py-2">
                {[0, 1, 2, 3].map((i) => (
                  <div key={i} className="skeleton h-6 w-full" style={{ opacity: 1 - i * 0.18 }} />
                ))}
              </div>
            ) : err ? (
              <p className="px-2 py-1 text-[11px] text-err">{err}</p>
            ) : (entries ?? []).length === 0 ? (
              <div className="flex flex-col items-center gap-1.5 px-2 py-10 text-center">
                <IconFolder size={20} className="text-ink3 opacity-60" />
                <p className="text-[12px] font-medium text-ink2">{t("rightPanel.emptyDir", lang)}</p>
                <p className="mt-1 max-w-[240px] text-center text-[11px] leading-relaxed text-ink3">{t("rightPanel.emptyDirHint", lang)}</p>
              </div>
            ) : visibleEntries.length === 0 ? (
              <div className="flex flex-col items-center gap-1.5 px-2 py-10 text-center">
                <IconSearch size={20} className="text-ink3 opacity-60" />
                <p className="text-[11px] text-ink3">{t("rightPanel.noMatches", lang)}</p>
              </div>
            ) : (
              visibleEntries.map((e) =>
                e.type === "dir" ? (
                  <button
                    key={e.name}
                    type="button"
                    onClick={() => enterDir(e.name)}
                    className="flex w-full items-center gap-1.5 rounded-lg px-2 py-1.5 text-left text-[12px] text-ink2 transition-colors hover:bg-hover"
                  >
                    <IconFolder size={13} className="shrink-0 text-accent" />
                    <span className="min-w-0 flex-1 truncate">{e.name}</span>
                    <IconChevronRight size={11} className="shrink-0 text-ink3" />
                  </button>
                ) : (
                  <button
                    key={e.name}
                    type="button"
                    onClick={() => openFile(e.name)}
                    className="flex w-full items-center gap-1.5 rounded-lg px-2 py-1.5 text-left text-[12px] text-ink2 transition-colors hover:bg-hover"
                  >
                    <IconFile size={13} className="shrink-0 text-ink3" />
                    <span className="min-w-0 flex-1 truncate">{e.name}</span>
                    {typeof e.size === "number" && (
                      <span className="shrink-0 font-mono text-[10px] text-ink3">{e.size >= 1024 ? `${(e.size / 1024).toFixed(1)}k` : `${e.size}B`}</span>
                    )}
                  </button>
                ),
              )
            )}
          </div>
        </div>
      )}

      {tab === "code" && <CodePanel initialPath={codePath} onPathChange={setCodePath} />}

      {tab === "run" && <RunPanel />}

      {tab === "delivery" && <DeliveryPanel active />}

      {tab === "autopilot" && <AutopilotPanel active />}

      {tab === "teams" && <TeamsPanel active />}

      {tab === "evidence" && <EvidencePanel active />}

      {tab === "changes" && <ChangesPanel active />}

      {terminalSeen && (
        <div className={cls("min-h-0 flex-1 flex-col", tab === "terminal" ? "flex" : "hidden")}>
          <Suspense
            fallback={
              <p className="px-3 py-2 text-[11px] text-ink3">{t("common.loading", lang)}</p>
            }
          >
            <TerminalPanel sessionId={sessionId || "current"} active={tab === "terminal"} />
          </Suspense>
        </div>
      )}

      {browserSeen && (
        <div className={cls("min-h-0 flex-1 flex-col", tab === "browser" ? "flex" : "hidden")}>
          <Suspense
            fallback={
              <p className="px-3 py-2 text-[11px] text-ink3">{t("common.loading", lang)}</p>
            }
          >
            <BrowserPanel
              active={tab === "browser"}
              onFoldChange={setBrowserChromeFolded}
              onCollapse={() => setOpen(false)}
            />
          </Suspense>
        </div>
      )}

      </aside>
    </>
  )
}
