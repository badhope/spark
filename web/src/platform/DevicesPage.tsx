// i18n-exempt: 平台设备页中文首发；F2 拆 i18n 命名空间时统一迁移
import { useEffect, useState } from "react"
import { createPairCode, fetchPairDevices, revokePairDevice, type RemoteDevice } from "../api"
import { Button, Spinner } from "../components/ui"
import { IconChevronRight, IconCopy, IconRefresh, IconSmartphone, IconTrash } from "../components/icons"
import { Card, EmptyHint, PageHeader, SectionTitle, timeAgo } from "./shared"

export function DevicesPage({ onBack, embedded = false }: { onBack: () => void; embedded?: boolean }) {
  const [devices, setDevices] = useState<RemoteDevice[] | null>(null)
  const [err, setErr] = useState("")
  const [busy, setBusy] = useState(false)
  const [pair, setPair] = useState<{ code: string; expires_at: number } | null>(null)
  const [left, setLeft] = useState(0)
  const [copied, setCopied] = useState(false)
  const [confirmId, setConfirmId] = useState<string | null>(null)
  const [limited, setLimited] = useState(false)

  async function load() {
    setErr("")
    try {
      const res = await fetchPairDevices()
      setDevices(res.devices)
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e)
      setErr(msg)
      if (msg.includes("remote devices")) setLimited(true)
    }
  }

  useEffect(() => {
    void load()
  }, [])

  useEffect(() => {
    if (!pair) return
    const tick = () => setLeft(Math.max(0, Math.floor(pair.expires_at - Date.now() / 1000)))
    tick()
    const id = window.setInterval(tick, 1000)
    return () => window.clearInterval(id)
  }, [pair])

  async function generate() {
    setBusy(true)
    setErr("")
    setCopied(false)
    try {
      const res = await createPairCode()
      setPair({ code: res.code, expires_at: res.expires_at })
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e)
      setErr(msg)
      if (msg.includes("remote devices")) setLimited(true)
    } finally {
      setBusy(false)
    }
  }

  async function revoke(id: string) {
    setBusy(true)
    setErr("")
    try {
      const res = await revokePairDevice(id)
      setDevices(res.devices)
      setConfirmId(null)
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  function copy(value: string, done: () => void) {
    try {
      void navigator.clipboard.writeText(value).then(done)
    } catch {
      /* clipboard unavailable: the code stays visible */
    }
  }

  const link = pair ? `${window.location.origin}${window.location.pathname}#pair=${pair.code}` : ""
  const online = devices?.filter((d) => d.online) || []

  return (
    <div className="space-y-6">
      {!embedded && (
        <div>
          <button
            type="button"
            onClick={onBack}
            className="mb-3 flex items-center gap-1 text-[11.5px] text-ink3 hover:text-ink"
          >
            ← 返回我的
          </button>
          <PageHeader
            title="设备与访问"
            desc="用一次性配对码把手机或另一台电脑接入同一个工作区；每个设备都有独立令牌，可随时吊销。"
          />
        </div>
      )}

      <div className="grid gap-3 lg:grid-cols-[1.1fr_1fr]">
        <Card className="p-4">
          <SectionTitle>新增设备</SectionTitle>
          {pair ? (
            <div className="space-y-3">
              <div className="rounded-xl border border-dashed border-line2 bg-panel2 px-4 py-5 text-center">
                <p className="text-[10.5px] uppercase tracking-[0.12em] text-ink3">配对码</p>
                <p className="mt-2 font-mono text-[30px] font-semibold tracking-[0.28em] text-ink">{pair.code}</p>
                <p className="mt-2 text-[11px] text-ink3">
                  {left > 0 ? `${Math.floor(left / 60)} 分 ${left % 60} 秒后失效` : "已失效，请重新生成"}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <Button variant="soft" onClick={() => copy(pair.code, () => setCopied(true))}>
                  <IconCopy size={13} />
                  {copied ? "已复制" : "复制配对码"}
                </Button>
                <Button variant="outline" onClick={() => copy(link, () => setCopied(true))}>
                  <IconChevronRight size={13} />
                  复制直达链接
                </Button>
                <Button variant="ghost" onClick={() => void generate()} disabled={busy}>
                  <IconRefresh size={13} />
                  重新生成
                </Button>
              </div>
              <p className="text-[11px] leading-relaxed text-ink3">
                在手机浏览器打开直达链接即可自动配对；也可以手动输入六位配对码。配对码只可使用一次。
              </p>
            </div>
          ) : limited ? (
            <div className="space-y-2.5">
              <p className="text-[12px] leading-relaxed text-ink3">
                配对码属于服务器本机权限，公网页面不能生成。请在服务器上执行：
              </p>
              <div className="rounded-lg border border-line bg-panel2 px-3 py-2 font-mono text-[12.5px] text-ink">spark pair</div>
              <p className="text-[11px] leading-relaxed text-ink3">
                复制输出的六位码，在手机登录页输入即可。配对码 5 分钟内有效、仅可使用一次。
              </p>
            </div>
          ) : (
            <div className="space-y-3">
              <p className="text-[12px] leading-relaxed text-ink3">
                生成一个六位配对码，在手机或另一台电脑上打开 Spark 并输入。配对成功后，该设备获得一枚可吊销的独立令牌。
              </p>
              <Button variant="primary" onClick={() => void generate()} disabled={busy}>
                {busy ? <Spinner size={12} /> : <IconSmartphone size={14} />}
                生成配对码
              </Button>
            </div>
          )}
        </Card>

        <Card className="p-4">
          <SectionTitle>访问状态</SectionTitle>
          <div className="space-y-2 text-[12px]">
            <InfoRow label="在线设备" value={limited ? "—" : `${online.length} 台`} />
            <InfoRow label="已授权设备" value={limited ? "—" : `${devices?.length ?? 0} 台`} />
            <InfoRow label="鉴权方式" value="设备令牌（7 天有效）" />
          </div>
          <p className="mt-3 border-t border-line pt-3 text-[11px] leading-relaxed text-ink3">
            令牌只保存在本机浏览器，不写入 URL、不发送给第三方。吊销后该设备立即失去访问权。
          </p>
        </Card>
      </div>

      {err && !limited && <p className="rounded-lg border border-err/30 bg-err/5 px-3 py-2 text-[11.5px] text-err">{err}</p>}

      <section>
        <SectionTitle
          action={
            <button type="button" onClick={() => void load()} className="flex items-center gap-1 text-[11.5px] text-ink3 hover:text-ink">
              <IconRefresh size={12} />
              刷新
            </button>
          }
        >
          已授权设备
        </SectionTitle>
        {limited ? (
          <Card className="px-4 py-4">
            <p className="text-[12px] text-ink2">公网页面无法读取或吊销设备。</p>
            <p className="mt-1 text-[11px] leading-relaxed text-ink3">
              在服务器执行 <span className="font-mono text-ink">spark devices</span> 查看已授权设备；
              吊销请使用设置里的本机入口或直接编辑设备存储。
            </p>
          </Card>
        ) : devices === null ? (
          <div className="flex items-center gap-2 rounded-xl border border-line bg-panel px-4 py-5 text-[12px] text-ink3">
            <Spinner size={13} />
            正在读取设备列表…
          </div>
        ) : devices.length === 0 ? (
          <EmptyHint icon={<IconSmartphone size={24} />} title="还没有其他设备" desc="生成配对码后，在手机上接入。" />
        ) : (
          <Card className="divide-y divide-line">
            {devices.map((d) => (
              <div key={d.id} className="flex items-center gap-3 px-4 py-3">
                <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-panel2 text-ink3">
                  <IconSmartphone size={16} />
                </span>
                <div className="min-w-0 flex-1">
                  <p className="flex items-center gap-2 text-[13px] font-medium text-ink">
                    <span className="truncate">{d.name}</span>
                    {d.online && <span className="shrink-0 rounded-full bg-ok/10 px-1.5 py-0.5 text-[9.5px] text-ok">在线</span>}
                    {d.scope === "device_admin" && <span className="shrink-0 rounded-full bg-warn/10 px-1.5 py-0.5 text-[9.5px] text-warn">管理员</span>}
                  </p>
                  <p className="mt-0.5 truncate text-[10.5px] text-ink3">
                    最近活跃 {timeAgo(d.last_seen_at)} · 授权于 {timeAgo(d.created_at)}
                    {d.last_path ? ` · ${d.last_path}` : ""}
                  </p>
                </div>
                {confirmId === d.id ? (
                  <div className="flex shrink-0 items-center gap-1">
                    <Button variant="danger" size="sm" onClick={() => void revoke(d.id)} disabled={busy}>
                      确认吊销
                    </Button>
                    <Button variant="ghost" size="sm" onClick={() => setConfirmId(null)}>
                      取消
                    </Button>
                  </div>
                ) : (
                  <button
                    type="button"
                    onClick={() => setConfirmId(d.id)}
                    className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-ink3 hover:bg-err/10 hover:text-err"
                    title="吊销该设备"
                  >
                    <IconTrash size={15} />
                  </button>
                )}
              </div>
            ))}
          </Card>
        )}
      </section>
    </div>
  )
}

function InfoRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between gap-3">
      <span className="text-[11.5px] text-ink3">{label}</span>
      <span className="text-[12px] text-ink2">{value}</span>
    </div>
  )
}
