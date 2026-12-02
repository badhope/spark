/**
 * 审批风险分级：纯前端启发式，只用于把「这条命令大概会做什么」摆在用户眼前。
 * 不替代后端权限判断，也不改变审批结果，只影响展示。
 */
export type RiskLevel = "low" | "medium" | "high"

export type ImpactTag =
  | "command"
  | "read"
  | "write"
  | "delete"
  | "network"
  | "service"
  | "subagent"
  | "system"

export interface ApprovalRisk {
  level: RiskLevel
  tags: ImpactTag[]
  command: string
  paths: string[]
}

const HIGH_RISK: RegExp[] = [
  /\brm\s+(-[a-z]*r[a-z]*f|-[a-z]*f[a-z]*r)/i,
  /\bmkfs\b/i,
  /\bdd\s+if=/i,
  /\b(shutdown|reboot|poweroff|halt)\b/i,
  /\bsystemctl\s+(stop|disable|mask|kill)\b/i,
  /\bkill(all)?\b/i,
  /\bchmod\s+-R/i,
  /\bchown\s+-R/i,
  /\bgit\s+(reset\s+--hard|clean\s+-[a-z]*f)/i,
  /\b(curl|wget)\b[^|;]*\|\s*(sh|bash|zsh)/i,
  /(^|\s)>\s*\/dev\//i,
  /\btruncate\b/i,
  /\bsudo\b/i,
  /\bdocker\s+(rm|rmi|system\s+prune)/i,
  /\b(drop\s+database|truncate\s+table)\b/i,
]

const MUTATING: RegExp[] = [
  /(\s>\s|\s>>\s)/,
  /\btee\s/i,
  /\bsed\s+-i/i,
  /\bmv\s/i,
  /\bcp\s/i,
  /\brm\s/i,
  /\bmkdir\s/i,
  /\btouch\s/i,
  /\b(npm|pnpm|yarn)\s+(install|i|add|remove)\b/i,
  /\bpip\s+install\b/i,
  /\bapt(-get)?\s/i,
  /\bgit\s+(push|checkout|merge|rebase|commit|apply)\b/i,
  /\bdocker\s/i,
  /\b(scp|rsync|ssh)\s/i,
  /\bsystemctl\s+(start|restart|reload)\b/i,
  /\bchmod\s/i,
  /\bchown\s/i,
  /\bln\s/i,
]

const SYSTEM_PATH = /^(?:\/etc|\/usr|\/bin|\/sbin|\/boot|\/dev|\/var|\/lib|\/opt)\b/

const SHELL_TOOL = /(^|_)(shell|terminal|run_tests|command)(_|$)/i
const READ_TOOL = /(^|_)(read|list|glob|grep|view|stat|tree|find)(_|$)/i
const WRITE_TOOL = /(^|_)(write|patch|edit|apply|create|save)(_|$)/i
const DELETE_TOOL = /(^|_)(delete|remove|rm)(_|$)/i
const WEB_TOOL = /(^|_)(web|browse|fetch|search)(_|$)/i
const AGENT_TOOL = /(^|_)(task|agent|subagent|delegate)(_|$)/i

function commandOf(args: Record<string, unknown> | undefined): string {
  if (!args) return ""
  const raw = args.command ?? args.cmd ?? args.script ?? args.input
  return typeof raw === "string" ? raw.trim() : ""
}

function pathOf(args: Record<string, unknown> | undefined): string[] {
  if (!args) return []
  const out: string[] = []
  for (const key of ["path", "file", "filename", "target"]) {
    const v = args[key]
    if (typeof v === "string" && v.trim()) out.push(v.trim())
  }
  const files = args.files ?? args.paths
  if (Array.isArray(files)) {
    for (const v of files) {
      if (typeof v === "string" && v.trim()) out.push(v.trim())
      else if (v && typeof v === "object" && typeof (v as Record<string, unknown>).path === "string") {
        out.push((v as Record<string, unknown>).path as string)
      }
    }
  }
  return out
}

function diffPaths(diff: string | null | undefined): string[] {
  if (!diff) return []
  const out: string[] = []
  for (const line of diff.split("\n")) {
    const m = line.match(/^\+\+\+\s+b\/(.+)$/) ?? line.match(/^diff --git a\/(.+?) b\//)
    if (m) out.push(m[1].trim())
  }
  return out
}

function dedupe(list: string[], max = 6): string[] {
  return [...new Set(list.filter(Boolean))].slice(0, max)
}

export function assessApproval(input: {
  tool?: string
  args?: Record<string, unknown>
  diff?: string | null
}): ApprovalRisk {
  const name = input.tool ?? ""
  const args = input.args
  const command = commandOf(args)
  const diff = input.diff
  const paths = dedupe([...pathOf(args), ...diffPaths(diff)])
  const systemPath = paths.some((p) => SYSTEM_PATH.test(p))

  let level: RiskLevel = "medium"
  const tags = new Set<ImpactTag>()

  if (SHELL_TOOL.test(name)) {
    tags.add("command")
    if (HIGH_RISK.some((r) => r.test(command))) level = "high"
    else if (MUTATING.some((r) => r.test(command))) level = "medium"
    else level = "low"
    if (/\b(rm|rmdir|unlink)\b/i.test(command)) tags.add("delete")
    if (/\bsystemctl\b/i.test(command)) tags.add("service")
  } else if (DELETE_TOOL.test(name)) {
    level = "high"
    tags.add("delete")
  } else if (WRITE_TOOL.test(name)) {
    level = "medium"
    tags.add("write")
  } else if (WEB_TOOL.test(name)) {
    level = "medium"
    tags.add("network")
  } else if (AGENT_TOOL.test(name)) {
    level = "medium"
    tags.add("subagent")
  } else if (READ_TOOL.test(name)) {
    level = "low"
    tags.add("read")
  } else {
    level = "medium"
  }

  if (diff && diff.trim()) {
    if (level === "low") level = "medium"
    tags.add("write")
  }
  if (systemPath) {
    level = "high"
    tags.add("system")
  }
  if (paths.length > 0 && level !== "low") tags.add("write")

  return {
    level,
    tags: [...tags],
    command,
    paths,
  }
}
