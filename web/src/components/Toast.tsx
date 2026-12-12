import { useEffect, useRef } from "react"
import { Toaster } from "sonner"
import { useUiStore } from "../store/uiStore"

/**
 * 全局通知出口：队列、暂停、自动关闭和 aria-live 交给 sonner。
 *
 * 原生 <dialog> 在 top layer，普通 z-index 的 Toaster 会被全屏弹窗盖住。
 * 用一个 manual popover 作宿主：每次新通知重新 showPopover()，让它排在
 * 当前 dialog 之上；popover 本身 pointer-events:none，只有 toast 可点。
 */
export default function Toast() {
  const theme = useUiStore((s) => s.theme)
  const nonce = useUiStore((s) => s.toastNonce)
  const layerRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (nonce === 0) return
    const layer = layerRef.current
    if (!layer || typeof layer.showPopover !== "function") return
    try {
      if (layer.matches(":popover-open")) layer.hidePopover()
      layer.showPopover()
    } catch {
      // 老 WebView 没有 Popover API：退回普通 DOM，不阻断通知。
    }
  }, [nonce])

  return (
    <div ref={layerRef} popover="manual" className="spark-toast-layer">
      <Toaster
        theme={theme}
        position="top-right"
        offset={{ top: 12, right: 16 }}
        mobileOffset={{ top: 60, right: 10, left: 10 }}
        closeButton
        richColors
        toastOptions={{ duration: 3600 }}
      />
    </div>
  )
}
