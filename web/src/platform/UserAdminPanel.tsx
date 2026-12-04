// i18n-exempt: 账号登录/管理页中文首发；F2 拆 i18n 命名空间时统一迁移
import { useEffect, useState } from "react"
import { adminUserAction, fetchAdminUsers, type AdminUser } from "../api"
import { Button, Spinner } from "../components/ui"

/** Administrator-only account console. Backend enforces the same role; this
 *  panel is convenience, not a security boundary. */
export function UserAdminPanel() {
  const [users, setUsers] = useState<AdminUser[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState("")
  const [busy, setBusy] = useState("")
  const [username, setUsername] = useState("")
  const [password, setPassword] = useState("")
  const [role, setRole] = useState<"member" | "admin">("member")
  const [resetFor, setResetFor] = useState<number | null>(null)
  const [resetValue, setResetValue] = useState("")

  async function reload() {
    setLoading(true)
    setError("")
    try {
      const data = await fetchAdminUsers()
      setUsers(data.users || [])
    } catch (e) {
      setError(e instanceof Error ? e.message : "加载失败")
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void reload()
  }, [])

  async function run(key: string, payload: Record<string, unknown>) {
    setBusy(key)
    setError("")
    try {
      await adminUserAction(payload)
      await reload()
    } catch (e) {
      setError(e instanceof Error ? e.message : "操作失败")
    } finally {
      setBusy("")
    }
  }

  async function create(e: React.FormEvent) {
    e.preventDefault()
    if (!username.trim() || password.length < 10) {
      setError("用户名不能为空，密码至少 10 位")
      return
    }
    await run("create", { action: "create", username: username.trim(), password, role })
    setUsername("")
    setPassword("")
  }

  return (
    <div className="space-y-3">
      {error && (
        <p className="rounded-lg border border-err/25 bg-err/10 px-3 py-2 text-[11.5px] text-err" role="alert">
          {error}
        </p>
      )}

      <form className="rounded-xl border border-line bg-panel2 p-3" onSubmit={create}>
        <p className="mb-2 text-[11.5px] font-semibold text-ink">创建账号</p>
        <div className="grid gap-2 sm:grid-cols-[1fr_1fr_auto_auto]">
          <input
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            placeholder="用户名"
            autoCapitalize="none"
            className="h-9 rounded-lg border border-line bg-panel px-2.5 text-[12px] text-ink outline-none ring-focus"
          />
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="密码（至少 10 位）"
            className="h-9 rounded-lg border border-line bg-panel px-2.5 text-[12px] text-ink outline-none ring-focus"
          />
          <select
            value={role}
            onChange={(e) => setRole(e.target.value as "member" | "admin")}
            className="h-9 rounded-lg border border-line bg-panel px-2 text-[12px] text-ink2 outline-none"
          >
            <option value="member">普通</option>
            <option value="admin">管理员</option>
          </select>
          <Button type="submit" variant="primary" size="sm" disabled={busy === "create"}>
            {busy === "create" ? <Spinner size={12} /> : null}
            创建
          </Button>
        </div>
        <p className="mt-2 text-[10.5px] leading-4 text-ink3">
          普通账号只能对话；管理员账号拥有编程、终端、浏览器与后台设置权限。系统不开放自助注册。
        </p>
      </form>

      <div className="overflow-hidden rounded-xl border border-line">
        {loading ? (
          <div className="flex items-center gap-2 px-3 py-4 text-[11.5px] text-ink3">
            <Spinner size={12} /> 加载账号…
          </div>
        ) : users.length === 0 ? (
          <p className="px-3 py-4 text-[11.5px] text-ink3">还没有账号。</p>
        ) : (
          users.map((user) => (
            <div key={user.id} className="border-b border-line last:border-0">
              <div className="flex flex-wrap items-center gap-2 px-3 py-2.5">
                <span className="min-w-0 flex-1 truncate text-[12.5px] font-medium text-ink">
                  {user.username}
                  <span className={`ml-2 inline-flex rounded-full px-1.5 py-0.5 text-[9.5px] ${
                    user.role === "admin" ? "bg-accent-soft text-accent" : "bg-panel2 text-ink3"
                  }`}>
                    {user.role === "admin" ? "管理员" : "普通"}
                  </span>
                  {user.disabled && <span className="ml-1 text-[10px] text-err">已停用</span>}
                </span>
                <button
                  type="button"
                  onClick={() => { setResetFor(user.id); setResetValue("") }}
                  className="h-7 rounded-md px-2 text-[11px] text-ink2 hover:bg-hover"
                >
                  重置密码
                </button>
                <Button
                  variant={user.disabled ? "soft" : "danger"}
                  size="sm"
                  disabled={busy === `disable-${user.id}`}
                  onClick={() => void run(`disable-${user.id}`, { action: "disable", user_id: user.id, disabled: !user.disabled })}
                >
                  {user.disabled ? "启用" : "停用"}
                </Button>
              </div>
              {resetFor === user.id && (
                <div className="flex items-center gap-2 border-t border-line bg-panel2 px-3 py-2">
                  <input
                    type="password"
                    value={resetValue}
                    onChange={(e) => setResetValue(e.target.value)}
                    placeholder="新密码（至少 10 位）"
                    className="h-8 min-w-0 flex-1 rounded-md border border-line bg-panel px-2 text-[11.5px] text-ink outline-none ring-focus"
                  />
                  <Button
                    size="sm"
                    variant="primary"
                    disabled={busy === `reset-${user.id}` || resetValue.length < 10}
                    onClick={async () => {
                      await run(`reset-${user.id}`, { action: "reset_password", user_id: user.id, password: resetValue })
                      setResetFor(null)
                    }}
                  >
                    保存
                  </Button>
                  <Button size="sm" onClick={() => setResetFor(null)}>取消</Button>
                </div>
              )}
            </div>
          ))
        )}
      </div>
    </div>
  )
}
