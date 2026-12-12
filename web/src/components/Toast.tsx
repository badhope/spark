import { Toaster } from "sonner"
import { useUiStore } from "../store/uiStore"

/** 全局通知出口：队列、暂停、自动关闭和 aria-live 交给 sonner。 */
export default function Toast() {
  const theme = useUiStore((s) => s.theme)
  return (
    <Toaster
      theme={theme}
      position="top-right"
      closeButton
      richColors
      toastOptions={{ duration: 3600 }}
    />
  )
}
