// i18n-exempt: 账号登录/管理页中文首发；F2 拆 i18n 命名空间时统一迁移
import { useState } from "react"
import { login } from "../api"
import { useAuthStore } from "../store/authStore"
import { BrandMark } from "./BrandMark"
import { Button, Spinner } from "./ui"

/** Public entry screen. Accounts are optional: when the server runs in legacy
 *  single-user mode, /api/auth/me returns authenticated:true and this page is
 *  never shown. */
export function LoginPage() {
  const [username, setUsername] = useState("")
  const [password, setPassword] = useState("")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const setAuth = useAuthStore((s) => s.setAuth)

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    if (busy) return
    setBusy(true)
    setError("")
    try {
      const me = await login(username.trim(), password)
      setAuth(me.user ?? null, (me.role as "admin" | "member") || "member", true)
      // A full reload guarantees the first status/session/history reads use
      // the new cookie and every store starts from the right current session.
      window.location.reload()
    } catch (err) {
      setError(err instanceof Error ? err.message : "登录失败")
      setBusy(false)
    }
  }

  return (
    <main className="flex min-h-[100dvh] items-center justify-center bg-canvas px-4 py-10 text-ink">
      <div className="w-full max-w-[400px]">
        <div className="mb-6 flex items-center gap-3">
          <BrandMark size={38} />
          <div>
            <p className="text-[18px] font-semibold tracking-[-0.02em]">Spark</p>
            <p className="text-[10.5px] uppercase tracking-[0.14em] text-ink3">AI Workbench</p>
          </div>
        </div>

        <div className="rounded-2xl border border-line bg-panel p-6 shadow-[0_20px_70px_-30px_rgba(0,0,0,.35)]">
          <h1 className="text-[17px] font-semibold">登录你的工作区</h1>
          <p className="mt-1 text-[12px] leading-5 text-ink2">
            普通账号仅可对话；管理员账号可使用编程、终端、浏览器与后台设置。
          </p>

          <form className="mt-5 space-y-3" onSubmit={submit}>
            <label className="block">
              <span className="mb-1 block text-[11.5px] font-medium text-ink2">账号</span>
              <input
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                autoComplete="username"
                autoCapitalize="none"
                autoFocus
                required
                className="h-10 w-full rounded-lg border border-line bg-panel2 px-3 text-[13px] text-ink outline-none ring-focus placeholder:text-ink3"
                placeholder="用户名"
              />
            </label>
            <label className="block">
              <span className="mb-1 block text-[11.5px] font-medium text-ink2">密码</span>
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="current-password"
                required
                className="h-10 w-full rounded-lg border border-line bg-panel2 px-3 text-[13px] text-ink outline-none ring-focus placeholder:text-ink3"
                placeholder="至少 10 位"
              />
            </label>

            {error && (
              <p className="rounded-lg border border-err/25 bg-err/10 px-3 py-2 text-[11.5px] leading-5 text-err" role="alert">
                {error}
              </p>
            )}

            <Button type="submit" variant="primary" size="md" full disabled={busy || !username || !password}>
              {busy ? <Spinner size={14} /> : null}
              {busy ? "登录中…" : "登录"}
            </Button>
          </form>

          <p className="mt-4 text-[10.5px] leading-4 text-ink3">
            登录状态保存在 HttpOnly Cookie 中，网页脚本无法读取；连续失败会触发短时锁定。
          </p>
        </div>

        <p className="mt-5 text-center text-[10.5px] text-ink3">
          Spark · 私有部署 · v{__APP_VERSION__} · 账号由管理员创建
        </p>
      </div>
    </main>
  )
}
