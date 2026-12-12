// i18n-exempt: 平台新页面中文首发；F2 拆 i18n 命名空间时统一迁移
import { useSessionStore } from "../store/sessionStore"
import { useUiStore } from "../store/uiStore"
import { useAuthStore } from "../store/authStore"
import { changePassword, logout } from "../api"
import { IconGlobe, IconMonitor, IconMoon, IconSun } from "../components/icons"
import { Button } from "../components/ui"
import { Card, PageHeader, SectionTitle } from "./shared"
import { UserAdminPanel } from "./UserAdminPanel"
import type { Theme } from "../theme"
import { useState } from "react"

export function ProfilePage({ embedded = false }: { embedded?: boolean }) {
  const status = useSessionStore((s) => s.status)
  const theme = useUiStore((s) => s.theme)
  const setTheme = useUiStore((s) => s.setTheme)
  const lang = useUiStore((s) => s.lang)
  const setLang = useUiStore((s) => s.setLang)
  const openSettings = useUiStore((s) => s.openSettings)
  const user = useAuthStore((s) => s.user)
  const role = useAuthStore((s) => s.role)
  const authEnabled = useAuthStore((s) => s.authEnabled)
  const isMember = role === "member"

  const [oldPassword, setOldPassword] = useState("")
  const [newPassword, setNewPassword] = useState("")
  const [pwBusy, setPwBusy] = useState(false)
  const [pwMessage, setPwMessage] = useState("")

  async function updatePassword(e: React.FormEvent) {
    e.preventDefault()
    if (pwBusy) return
    setPwBusy(true)
    setPwMessage("")
    try {
      await changePassword(oldPassword, newPassword)
      setOldPassword("")
      setNewPassword("")
      setPwMessage("密码已更新")
    } catch (err) {
      setPwMessage(err instanceof Error ? err.message : "修改失败")
    } finally {
      setPwBusy(false)
    }
  }

  async function signOut() {
    try {
      await logout()
    } finally {
      window.location.reload()
    }
  }

  return (
    <div className="space-y-6">
      {!embedded && <PageHeader title="我的" desc={isMember ? "账号与外观。" : "部署、账号与外观。"} />}

      <Card className="flex items-center gap-4 p-4">
        <span className="flex h-12 w-12 items-center justify-center rounded-xl bg-accent-soft text-[18px] font-semibold text-accent">
          {(user?.username || "S").slice(0, 1).toUpperCase()}
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-[15px] font-semibold text-ink">{user?.username || "本机用户"}</p>
          <p className="mt-0.5 truncate text-[11.5px] text-ink3">
            {isMember ? "普通账号 · 仅对话" : "管理员 · 完整工作台"}
          </p>
          {!isMember && <p className="mt-0.5 truncate font-mono text-[11px] text-ink3">{status?.workdir || "未设置工作目录"}</p>}
        </div>
        <span className={`rounded-full px-2 py-1 text-[10.5px] font-medium ${isMember ? "bg-panel2 text-ink3" : "bg-ok/10 text-ok"}`}>
          {isMember ? "对话模式" : "管理员"}
        </span>
      </Card>

      {isMember && (
        <p className="rounded-xl border border-line bg-panel2 px-3 py-2.5 text-[11.5px] leading-5 text-ink2">
          当前账号只能进行对话。文件、终端、浏览器、模型设置和服务器后台能力不对普通账号开放。
        </p>
      )}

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

      {!isMember && (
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
      )}

      {authEnabled && (
      <section>
        <SectionTitle>修改密码</SectionTitle>
        <Card className="p-3">
          <form className="grid gap-2 sm:grid-cols-[1fr_1fr_auto]" onSubmit={updatePassword}>
            <input
              type="password"
              value={oldPassword}
              onChange={(e) => setOldPassword(e.target.value)}
              placeholder="当前密码"
              className="h-9 rounded-lg border border-line bg-panel2 px-2.5 text-[12px] text-ink outline-none ring-focus"
            />
            <input
              type="password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              placeholder="新密码（至少 10 位）"
              className="h-9 rounded-lg border border-line bg-panel2 px-2.5 text-[12px] text-ink outline-none ring-focus"
            />
            <Button type="submit" variant="outline" size="sm" disabled={pwBusy || !oldPassword || newPassword.length < 10}>
              {pwBusy ? "保存中…" : "更新密码"}
            </Button>
          </form>
          {pwMessage && <p className="mt-2 text-[11px] text-ink3">{pwMessage}</p>}
        </Card>
      </section>
      )}

      {!isMember && authEnabled && (
        <section>
          <SectionTitle>账号管理</SectionTitle>
          <UserAdminPanel />
        </section>
      )}

      <div className="flex flex-wrap items-center gap-2">
        {!isMember && (
          <Button variant="outline" size="sm" onClick={() => openSettings()}>
            全部设置 →
          </Button>
        )}
        {authEnabled ? (
          <Button variant="ghost" size="sm" onClick={() => void signOut()}>
            退出登录
          </Button>
        ) : (
          <span className="px-1 text-[11px] text-ink3">单用户模式，当前无需登录</span>
        )}
      </div>
    </div>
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
