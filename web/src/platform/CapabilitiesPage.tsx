// i18n-exempt: 平台新页面中文首发；F2 拆 i18n 命名空间时统一迁移
import type { ReactNode } from "react"
import { useSessionStore } from "../store/sessionStore"
import { useUiStore } from "../store/uiStore"
import { IconBrain, IconCommand, IconLayers, IconStethoscope, IconTerminal, IconWrench } from "../components/icons"
import { Card, PageHeader, SectionTitle } from "./shared"

export function CapabilitiesPage() {
  const status = useSessionStore((s) => s.status)
  const openSettingsAt = useUiStore((s) => s.openSettingsAt)
  const mcp = status?.mcp_servers || []
  const mcpErrors = status?.mcp_errors || []

  return (
    <div className="space-y-6">
      <PageHeader title="能力" desc="这个平台能调用的智能体、技能、工具与外部服务。" />

      <div className="grid gap-3 sm:grid-cols-2">
        <CapabilityCard
          icon={<IconBrain size={18} />}
          title="智能体"
          desc="系统提示、AGENTS.md、审批模式与工作区约束共同决定智能体的行为。"
          meta={`审批：${approvalLabel(status?.approval)}`}
          action="配置智能体"
          onClick={() => openSettingsAt("agent")}
        />
        <CapabilityCard
          icon={<IconCommand size={18} />}
          title="技能与命令"
          desc="斜杠命令、可复用技能与提示词模板，在会话里直接调用。"
          meta="支持项目级与全局"
          action="管理技能"
          onClick={() => openSettingsAt("skills")}
        />
        <CapabilityCard
          icon={<IconWrench size={18} />}
          title="MCP 服务"
          desc="通过 Model Context Protocol 接入文件、浏览器、数据库等外部工具。"
          meta={mcp.length > 0 ? `已连接 ${mcp.length} 个：${mcp.join("、")}` : "尚未配置 MCP 服务"}
          action="管理 MCP"
          onClick={() => openSettingsAt("mcp")}
        />
        <CapabilityCard
          icon={<IconTerminal size={18} />}
          title="执行环境"
          desc="命令在受控沙箱中执行，可配置只读、审批或完全放行。"
          meta={`沙箱：${status?.sandbox_mode || "默认"} · 工作区：${status?.workdir || "未设置"}`}
          action="安全设置"
          onClick={() => openSettingsAt("security")}
        />
        <CapabilityCard
          icon={<IconLayers size={18} />}
          title="记忆与知识库"
          desc="跨会话记忆、项目知识与检索索引，让智能体记住上下文。"
          meta="按项目隔离"
          action="查看记忆"
          onClick={() => openSettingsAt("memory")}
        />
        <CapabilityCard
          icon={<IconStethoscope size={18} />}
          title="模型与路由"
          desc="配置供应商、模型档案与按任务类型的路由策略。"
          meta={`${status?.provider || "未配置"} · ${status?.model || "未选择模型"}`}
          action="模型设置"
          onClick={() => openSettingsAt("model")}
        />
      </div>

      {mcpErrors.length > 0 && (
        <div className="rounded-xl border border-err/30 bg-err/5 px-4 py-3">
          <SectionTitle>MCP 异常</SectionTitle>
          <p className="text-[12px] text-err">{mcpErrors.join("；")}</p>
        </div>
      )}
    </div>
  )
}

function approvalLabel(v?: string): string {
  if (v === "full-auto") return "全自动"
  if (v === "suggest") return "建议确认"
  if (v === "readonly") return "只读"
  return v || "默认"
}

function CapabilityCard({
  icon,
  title,
  desc,
  meta,
  action,
  onClick,
}: {
  icon: ReactNode
  title: string
  desc: string
  meta: string
  action: string
  onClick: () => void
}) {
  return (
    <Card className="flex flex-col p-4">
      <div className="flex items-start gap-3">
        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-panel2 text-ink3">{icon}</span>
        <div className="min-w-0 flex-1">
          <p className="text-[14px] font-semibold text-ink">{title}</p>
          <p className="mt-1 text-[12px] leading-relaxed text-ink3">{desc}</p>
        </div>
      </div>
      <p className="mt-3 truncate rounded-md bg-panel2 px-2 py-1.5 text-[11px] text-ink3">{meta}</p>
      <button
        type="button"
        onClick={onClick}
        className="mt-3 self-start text-[11.5px] font-medium text-accent hover:underline"
      >
        {action} →
      </button>
    </Card>
  )
}

