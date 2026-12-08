import { useEffect, useRef, useState } from "react"
import { claimPairing, isAuthError, setRemoteToken } from "../api"
import { Button, Spinner } from "./ui"
import { IconCheck, IconKey, IconLayers, IconSmartphone, IconSpark } from "./icons"
import { useUiStore } from "../store/uiStore"
import { t } from "../i18n"

function readPairFromHash(): string {
  try {
    const params = new URLSearchParams(window.location.hash.replace(/^#/, ""))
    const value = (params.get("pair") || "").trim()
    return /^\d{6}$/.test(value) ? value : ""
  } catch {
    return ""
  }
}

/** Whether the current URL is a one-shot pairing link, read before auth probes. */
export function hasPairFromHash(): boolean {
  return Boolean(readPairFromHash())
}

function stripPairFromHash(): void {
  try {
    const params = new URLSearchParams(window.location.hash.replace(/^#/, ""))
    if (!params.has("pair")) return
    params.delete("pair")
    const rest = params.toString()
    window.history.replaceState(
      null,
      "",
      `${window.location.pathname}${window.location.search}${rest ? `#${rest}` : ""}`,
    )
  } catch {
    /* malformed hash: the token is already saved; reload will recover */
  }
}

function deviceName(lang: "zh" | "en"): string {
  return /iPhone|Android|Mobile/i.test(navigator.userAgent)
    ? t("remote.devicePhone", lang)
    : t("remote.deviceBrowser", lang)
}

/** Remote Web unlock: pair this phone/browser with a one-time code.
 *
 * The control token is a break-glass credential and not something users should
 * paste from a console. Pairing exchanges a 6-digit code for a 7-day device
 * token; the token then rides on every API request via `fetchWithTimeout`.
 *
 * A QR link carries the code in the URL fragment (`#pair=123456`), which is
 * never sent to the server or a referrer. This component consumes it once and
 * reloads into the normal UI.
 */
export function RemoteUnlock() {
  const lang = useUiStore((s) => s.lang)
  const [autoCode] = useState(readPairFromHash)
  const [code, setCode] = useState(autoCode)
  const [token, setToken] = useState("")
  const [busy, setBusy] = useState(Boolean(autoCode))
  const [err, setErr] = useState("")
  const [manual, setManual] = useState(false)

  // Language is display-only here: a live locale switch must not restart the
  // one-time pairing claim and burn the code twice.
  const langRef = useRef(lang)
  langRef.current = lang

  useEffect(() => {
    if (!autoCode) return
    let cancelled = false
    setBusy(true)
    setErr("")
    claimPairing(autoCode, deviceName(langRef.current))
      .then((result) => {
        if (cancelled) return
        setRemoteToken(result.token)
        stripPairFromHash()
        window.location.reload()
      })
      .catch((e) => {
        if (!cancelled) setErr(e instanceof Error ? e.message : String(e))
      })
      .finally(() => {
        if (!cancelled) setBusy(false)
      })
    return () => {
      cancelled = true
    }
  }, [autoCode])

  async function pair() {
    if (code.trim().length !== 6) return
    setBusy(true)
    setErr("")
    try {
      const result = await claimPairing(code.trim(), deviceName(lang))
      setRemoteToken(result.token)
      stripPairFromHash()
      window.location.reload()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  function saveManualToken() {
    const value = token.trim()
    if (!value) return
    setRemoteToken(value)
    window.location.reload()
  }

  return (
    <div className="grid min-h-[100dvh] bg-canvas lg:grid-cols-[1.05fr_1fr]">
      <aside className="relative hidden overflow-hidden bg-[#0c0e13] px-10 py-12 text-white lg:flex lg:flex-col lg:justify-between">
        <div className="pointer-events-none absolute -left-24 top-10 h-[360px] w-[360px] rounded-full bg-accent/25 blur-[90px]" />
        <div className="pointer-events-none absolute -right-16 bottom-0 h-[300px] w-[300px] rounded-full bg-[#3b5bff]/20 blur-[100px]" />

        <div className="relative flex items-center gap-2.5">
          <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-accent text-[14px] font-bold text-on-accent">S</span>
          <div>
            <p className="text-[15px] font-semibold leading-tight tracking-[-0.01em]">Spark</p>
            <p className="text-[9.5px] uppercase tracking-[0.18em] text-white/50">AI Workbench</p>
          </div>
        </div>

        <div className="relative max-w-[440px]">
          <p className="text-[10.5px] uppercase tracking-[0.18em] text-white/45">{t("remote.asideEyebrow", lang)}</p>
          <h1 className="mt-3 text-[30px] font-semibold leading-[1.25] tracking-[-0.025em]">
            {t("remote.asideTitle1", lang)}
            <br />
            {t("remote.asideTitle2", lang)}
          </h1>
          <p className="mt-4 text-[13px] leading-relaxed text-white/60">
            {t("remote.asideBody", lang)}
          </p>
          <ul className="mt-7 space-y-2.5 text-[12.5px] text-white/70">
            {[
              t("remote.asideBullet1", lang),
              t("remote.asideBullet2", lang),
              t("remote.asideBullet3", lang),
            ].map((item) => (
              <li key={item} className="flex items-center gap-2">
                <span className="flex h-4 w-4 items-center justify-center rounded-full bg-accent/15 text-accent">
                  <IconCheck size={10} />
                </span>
                {item}
              </li>
            ))}
          </ul>
        </div>

        <div className="relative flex items-center gap-4 text-[10.5px] text-white/35">
          <span className="flex items-center gap-1"><IconLayers size={12} /> {t("remote.asideFooterSelfHosted", lang)}</span>
          <span className="flex items-center gap-1"><IconKey size={12} /> {t("remote.asideFooterToken", lang)}</span>
          <span className="flex items-center gap-1"><IconSmartphone size={12} /> {t("remote.asideFooterPhone", lang)}</span>
        </div>
      </aside>

      <main className="flex items-start justify-center px-5 pb-8 pt-[14vh] sm:px-8 lg:items-center lg:pt-8">
        <div className="w-full max-w-[380px]">
          <div className="mb-6 flex items-center gap-2 lg:hidden">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-accent text-[14px] font-bold text-on-accent">S</span>
            <div>
              <p className="text-[15px] font-semibold leading-tight text-ink">Spark</p>
              <p className="text-[9px] uppercase tracking-[0.16em] text-ink3">AI Workbench</p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <IconSpark size={18} className="text-accent" />
            <h2 className="text-[19px] font-semibold tracking-[-0.02em] text-ink">{t("remote.title", lang)}</h2>
          </div>
          <p className="mt-1.5 text-[12px] leading-relaxed text-ink3">
            {t("remote.subtitle", lang)}
          </p>

          {autoCode && busy ? (
            <div className="mt-6 flex flex-col items-center gap-3 rounded-xl border border-line bg-panel px-5 py-8 text-center">
              <Spinner size={22} />
              <p className="text-[12.5px] font-medium text-ink2">{t("remote.pairing", lang)}</p>
              <p className="font-mono text-[12px] tracking-[0.22em] text-ink3">{autoCode}</p>
            </div>
          ) : (
            <>
              <div className="mt-6 grid grid-cols-2 rounded-lg border border-line bg-panel p-1">
                {[
                  { key: false, label: t("remote.tabCode", lang) },
                  { key: true, label: t("remote.tabToken", lang) },
                ].map((tab) => (
                  <button
                    key={tab.label}
                    type="button"
                    onClick={() => setManual(tab.key)}
                    className={`h-8 rounded-md text-[12px] font-medium transition-colors ${
                      manual === tab.key ? "bg-selected text-ink" : "text-ink3 hover:text-ink"
                    }`}
                  >
                    {tab.label}
                  </button>
                ))}
              </div>

              {!manual ? (
                <div className="mt-4">
                  <label className="block text-[11px] font-medium text-ink2">{t("remote.codeLabel", lang)}</label>
                  <input
                    value={code}
                    onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") void pair()
                    }}
                    inputMode="numeric"
                    autoComplete="one-time-code"
                    placeholder="000000"
                    className="mt-1.5 h-12 w-full rounded-xl border border-line bg-panel px-3 text-center font-mono text-[22px] tracking-[0.28em] text-ink outline-none placeholder:text-ink3/60 focus:border-accent"
                  />
                  <Button className="mt-3 w-full" variant="primary" onClick={() => void pair()} disabled={busy || code.length !== 6}>
                    {busy ? <Spinner size={12} /> : null}
                    {t("remote.pairButton", lang)}
                  </Button>
                  <p className="mt-2 text-center text-[10.5px] text-ink3">
                    {t("remote.codeHint", lang)}
                  </p>
                </div>
              ) : (
                <div className="mt-4">
                  <label className="block text-[11px] font-medium text-ink2">{t("remote.tokenLabel", lang)}</label>
                  <input
                    value={token}
                    onChange={(e) => setToken(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") saveManualToken()
                    }}
                    placeholder="spark_..."
                    className="mt-1.5 h-11 w-full rounded-xl border border-line bg-panel px-3 font-mono text-[12px] text-ink outline-none placeholder:text-ink3 focus:border-accent"
                  />
                  <Button className="mt-3 w-full" variant="primary" onClick={saveManualToken} disabled={!token.trim()}>
                    {t("remote.tokenButton", lang)}
                  </Button>
                  <p className="mt-2 text-center text-[10.5px] text-ink3">{t("remote.tokenHint", lang)}</p>
                </div>
              )}
            </>
          )}

          {err && (
            <div className="mt-4 rounded-lg border border-err/30 bg-err/5 px-3 py-2 text-[11px] text-err">
              <p className="break-words">{err}</p>
              {isAuthError(err) && <p className="mt-1 text-[10px] text-ink3">{t("remote.expired", lang)}</p>}
            </div>
          )}

          <p className="mt-6 border-t border-line pt-4 text-[10.5px] leading-relaxed text-ink3">
            {t("remote.privacy", lang)}
          </p>
        </div>
      </main>
    </div>
  )
}
