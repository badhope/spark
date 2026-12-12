import { memo, useMemo } from "react"
import parseUnifiedDiff from "parse-diff"
import { cls } from "./ui"
import { useUiStore } from "../store/uiStore"
import { t } from "../i18n"

interface DiffLine {
  type: "file" | "header" | "hunk" | "context" | "add" | "remove"
  oldNo?: number
  newNo?: number
  text: string
}

/** 解析 unified diff 文本为渲染行；文件/块/行号交给 parse-diff。 */
function parseDiff(raw: string): DiffLine[] {
  const out: DiffLine[] = []
  for (const file of parseUnifiedDiff(raw)) {
    const path = (file.to || file.from || "").replace(/^[ab]\//, "")
    if (path && path !== "/dev/null") out.push({ type: "file", text: path })
    if (file.index?.length) out.push({ type: "header", text: `index ${file.index.join(" ")}` })
    for (const chunk of file.chunks) {
      out.push({ type: "hunk", text: chunk.content.trimEnd() })
      for (const change of chunk.changes) {
        if (change.type === "add") {
          out.push({ type: "add", newNo: change.ln, text: change.content.slice(1) })
        } else if (change.type === "del") {
          out.push({ type: "remove", oldNo: change.ln, text: change.content.slice(1) })
        } else {
          out.push({ type: "context", oldNo: change.ln1, newNo: change.ln2, text: change.content.slice(1) })
        }
      }
    }
  }
  return out
}

/** True when a fenced code block looks like a unified diff rather than source. */
export function looksLikeDiff(text: string): boolean {
  const lines = text.split("\n")
  return lines.some((l) => l.startsWith("@@")) && (lines.some((l) => l.startsWith("+")) || lines.some((l) => l.startsWith("-")))
}

/** 自绘 unified diff 视图（行号 + 增删高亮），用于工具结果与审批卡片。 */
export const DiffView = memo(function DiffView({ diff, maxLines = 400 }: { diff: string; maxLines?: number }) {
  const lang = useUiStore((s) => s.lang)
  const rows = useMemo(() => parseDiff(diff), [diff])
  const clipped = rows.length > maxLines
  const shown = clipped ? rows.slice(0, maxLines) : rows

  const stats = useMemo(() => {
    let add = 0
    let del = 0
    for (const r of rows) {
      if (r.type === "add") add += 1
      else if (r.type === "remove") del += 1
    }
    return { add, del }
  }, [rows])

  return (
    <div className="overflow-hidden rounded-lg border border-line bg-code">
      <div className="flex items-center gap-2 border-b border-line bg-panel px-3 py-1.5">
        <span className="font-mono text-[10.5px] text-ink2">
          {stats.add > 0 && <span className="mr-2 text-ok">+{stats.add}</span>}
          {stats.del > 0 && <span className="text-err">-{stats.del}</span>}
        </span>
        <span className="ml-auto text-[10px] text-ink3">{clipped ? t("diff.truncated", lang, { n: rows.length }) : t("common.lines", lang, { n: rows.length })}</span>
      </div>
      <div className="max-h-[320px] overflow-auto font-mono text-[11px] leading-[1.5]">
        <table className="w-full border-collapse">
          <tbody>
            {shown.map((r, i) => {
              if (r.type === "file")
                return (
                  <tr key={i} className="border-y border-line bg-panel">
                    <td className="w-10" />
                    <td colSpan={2} className="px-2 py-0.5 font-semibold text-ink3">
                      {r.text}
                    </td>
                  </tr>
                )
              if (r.type === "header")
                return (
                  <tr key={i}>
                    <td className="w-10" />
                    <td colSpan={2} className="px-2 py-0.5 font-mono text-[10px] text-ink3/70">
                      {r.text}
                    </td>
                  </tr>
                )
              if (r.type === "hunk")
                return (
                  <tr key={i}>
                    <td className="w-10 bg-selected/60 text-right" />
                    <td colSpan={2} className="bg-selected/60 px-2 py-0.5 text-ink2">
                      {r.text}
                    </td>
                  </tr>
                )
              return (
                <tr
                  key={i}
                  className={cls(
                    r.type === "add" && "bg-ok/10",
                    r.type === "remove" && "bg-err/10",
                  )}
                >
                  <td className="w-10 select-none text-right text-ink3/70">
                    {r.type === "remove" ? r.oldNo : r.type === "context" ? r.oldNo : ""}
                  </td>
                  <td className="w-10 select-none text-right text-ink3/70">
                    {r.type === "add" ? r.newNo : r.type === "context" ? r.newNo : ""}
                  </td>
                  <td className={cls("px-2", r.type === "add" ? "text-ok" : r.type === "remove" ? "text-err" : "text-ink2")}>
                    <span className="select-none opacity-60">{r.type === "add" ? "+" : r.type === "remove" ? "−" : " "}</span>
                    {r.text}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
        {clipped && <p className="px-3 py-2 text-[10px] text-ink3">{t("diff.truncatedNote", lang)}</p>}
      </div>
    </div>
  )
})

export default DiffView
