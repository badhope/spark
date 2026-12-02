// i18n-exempt: 平台新页面中文首发；F2 拆 i18n 命名空间时统一迁移
import type { ReactNode } from "react"
import { useSessionStore } from "../store/sessionStore"
import { useUiStore } from "../store/uiStore"
import { IconGlobe, IconKey, IconLayers, IconMonitor, IconMoon, IconSmartphone, IconSun } from "../components/icons"
import { Card, PageHeader, SectionTitle } from "./shared"
import type { Theme } from "../theme"

export function ProfilePage({ embedded = false }: { embedded?: boolean }) {
  const status = useSessionStore((s) => s.status)
  const theme = useUiStore((s) => s.theme)
  const setTheme = useUiStore((s) => s.setTheme)
  const lang = useUiStore((s) => s.lang)
  const setLang = useUiStore((s) => s.setLang)
  const openSettingsAt = useUiStore((s) => s.openSettingsAt)
  const setPage = useUiStore((s) => s.setPlatformPage)

  return (
    <div className="space-y-6">
      {!embedded && <PageHeader title="我的" desc="本机部署、外观与访问方式。" />}

      <Card className="flex items-center gap-4 p-4">
        <span className="flex h-12 w-12 items-center justify-center rounded-xl bg-accent-soft text-[18px] font-semibold text-accent">S</span>
        <div className="min-w-0 flex-1">
          <p className="text-[15px] font-semibold text-ink">本机工作区</p>
          <p className="mt-0.5 truncate font-mono text-[11.5px] text-ink3">{status?.workdir || "未设置工作目录"}</p>
        </div>
        <span className="rounded-full bg-ok/10 px-2 py-1 text-[10.5px] font-medium text-ok">在线</span>
      </Card>

      <section>
        <SectionTitle>外观</SectionTitle>
        <Card className="p-2">
          <div className="grid grid-cols-3 gap-1">
            {([
              { key: "light" as Theme, label: "浅色", icon: <IconSun size={15} /> },
              { key: "dark" as Theme, label: "深色", icon: <IconMoon size={15} /> },
              { key: "system" as Theme, label: "跟随系统", icon: <IconMonitor size={15} /> },
            ]).map((item) => (
              <button
                key={item.key}
                type="button"
                onClick={() => setTheme(item.key)}
                className={`flex flex-col items-center gap-1.5 rounded-lg py-2.5 text-[11.5px] transition-colors ${
                  theme === item.key ? "bg-selected text-ink" : "text-ink3 hover:bg-hover"
                }`}
              >
                {item.icon}
                {item.label}
              </button>
            ))}
          </div>
        </Card>
      </section>

      <section>
        <SectionTitle>语言</SectionTitle>
        <Card className="flex items-center justify-between p-2">
          <div className="flex items-center gap-2 px-2 text-[12.5px] text-ink2">
            <IconGlobe size={15} />
            界面语言
          </div>
          <div className="flex gap-1">
            {(["zh", "en"] as const).map((l) => (
              <button
                key={l}
                type="button"
                onClick={() => setLang(l)}
                className={`h-7 rounded-md px-3 text-[11.5px] ${lang === l ? "bg-selected text-ink" : "text-ink3 hover:text-ink"}`}
              >
                {l === "zh" ? "中文" : "English"}
              </button>
            ))}
          </div>
        </Card>
      </section>

      <section>
        <SectionTitle>访问与安全</SectionTitle>
        <div className="space-y-2">
          <Row
            icon={<IconSmartphone size={16} />}
            title="手机访问"
            desc="生成一次性配对码，在手机上打开同一个工作区。"
            action="管理设备"
            onClick={() => setPage("devices")}
          />
          <Row
            icon={<IconKey size={16} />}
            title="设备与令牌"
            desc="当前浏览器通过设备令牌鉴权，可随时吊销。"
            action="查看设备"
            onClick={() => setPage("devices")}
          />
        </div>
      </section>

      <section>
        <SectionTitle>平台能力</SectionTitle>
        <Row
          icon={<IconLayers size={16} />}
          title="智能体、技能与 MCP"
          desc="查看平台当前可调用的能力。"
          action="查看"
          onClick={() => setPage("capabilities")}
        />
      </section>

      <section>
        <SectionTitle>运行信息</SectionTitle>
        <Card className="divide-y divide-line">
          <Info label="模型" value={status?.model || "未配置"} />
          <Info label="供应商" value={status?.provider || "未配置"} />
          <Info label="审批模式" value={status?.approval || "默认"} />
          <Info label="沙箱" value={status?.sandbox_mode || "默认"} />
          <Info label="会话" value={status?.session_id ? "进行中" : "无"} />
        </Card>
      </section>

      <button type="button" className="text-[11.5px] text-ink3 hover:text-ink" onClick={() => openSettingsAt("advanced")}>
        全部设置 →
      </button>
    </div>
  )
}

function Row({ icon, title, desc, action, onClick }: { icon: ReactNode; title: string; desc: string; action: string; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="flex w-full items-center gap-3 rounded-xl border border-line bg-panel px-4 py-3 text-left transition-colors hover:bg-panel2"
    >
      <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-panel2 text-ink3">{icon}</span>
      <span className="min-w-0 flex-1">
        <span className="block text-[13px] font-medium text-ink">{title}</span>
        <span className="block truncate text-[11px] text-ink3">{desc}</span>
      </span>
      <span className="shrink-0 text-[11.5px] text-accent">{action}</span>
    </button>
  )
}

function Info({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between gap-4 px-4 py-2.5">
      <span className="text-[11.5px] text-ink3">{label}</span>
      <span className="truncate text-[12px] text-ink2">{value}</span>
    </div>
  )
}
