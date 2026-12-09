import { t, type Lang } from "../i18n"
import { useChatStore } from "../store/chatStore"
import { useUiStore } from "../store/uiStore"
import { IconCommand } from "./icons"
import { Badge } from "./ui"

/** 工作台「运行」页：汇总本会话的 !命令 本地结果，不重跑、不注入模型上下文。 */
export default function RunPanel() {
  const lang = useUiStore((s) => s.lang) as Lang
  const items = useChatStore((s) => s.items)
  const shells = items.filter((item) => item.role === "shell" && item.meta?.shell).slice(-20).reverse()

  return (
    <div className="flex min-h-0 flex-1 flex-col" data-testid="run-panel">
      <div className="border-b border-line px-3 py-2">
        <p className="text-[12.5px] font-semibold text-ink">{t("run.title", lang)}</p>
        <p className="mt-0.5 text-[11px] leading-relaxed text-ink3">{t("run.desc", lang)}</p>
      </div>
      <div className="flex min-h-0 flex-1 flex-col gap-2 overflow-auto p-2">
        {shells.length === 0 ? (
          <div className="flex flex-col items-center gap-1.5 px-2 py-10 text-center">
            <IconCommand size={20} className="text-ink3 opacity-60" />
            <p className="text-[12px] font-medium text-ink2">{t("run.empty", lang)}</p>
            <p className="max-w-[240px] text-center text-[11px] leading-relaxed text-ink3">{t("run.emptyHint", lang)}</p>
          </div>
        ) : (
          shells.map((item) => {
            const shell = item.meta!.shell!
            const ok = shell.exitCode === 0
            return (
              <div key={item.id} className="overflow-hidden rounded-lg border border-line bg-panel2/50">
                <div className="flex items-center gap-2 border-b border-line px-2.5 py-1.5">
                  <span className="min-w-0 flex-1 truncate font-mono text-[11px] text-ink">{shell.command}</span>
                  <Badge tone={ok ? "ok" : "err"}>{t("run.exit", lang, { code: shell.exitCode })}</Badge>
                  {shell.truncated && <span className="shrink-0 text-[10px] text-warn">{t("run.truncated", lang)}</span>}
                </div>
                <div className="flex flex-col gap-1 p-2">
                  {shell.stdout && (
                    <div>
                      <span className="text-[10px] font-medium uppercase tracking-wide text-ink3">{t("run.stdout", lang)}</span>
                      <pre className="mt-0.5 max-h-56 overflow-auto whitespace-pre-wrap break-words rounded bg-code p-2 font-mono text-[10.5px] leading-relaxed text-ink2">{shell.stdout}</pre>
                    </div>
                  )}
                  {shell.stderr && (
                    <div>
                      <span className="text-[10px] font-medium uppercase tracking-wide text-err">{t("run.stderr", lang)}</span>
                      <pre className="mt-0.5 max-h-56 overflow-auto whitespace-pre-wrap break-words rounded bg-code p-2 font-mono text-[10.5px] leading-relaxed text-err">{shell.stderr}</pre>
                    </div>
                  )}
                  {!shell.stdout && !shell.stderr && <p className="text-[10.5px] text-ink3">{t("run.noOutput", lang)}</p>}
                </div>
              </div>
            )
          })
        )}
      </div>
    </div>
  )
}
