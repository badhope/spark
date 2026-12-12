import { useEffect, useRef, type ReactNode, type RefObject } from "react"
import { createPortal } from "react-dom"
import { cls } from "./ui"

export type ModalPlacement = "center" | "top" | "bottom" | "full"

interface Props {
  open: boolean
  onClose: () => void
  children: ReactNode
  label: string
  panelClassName?: string
  placement?: ModalPlacement
  initialFocusRef?: RefObject<HTMLElement | null>
  closeOnBackdrop?: boolean
  closeOnEscape?: boolean
  className?: string
}

const placementClass: Record<ModalPlacement, string> = {
  center: "items-center justify-center p-4",
  top: "items-start justify-center px-4 pt-[12vh] pb-4",
  bottom: "items-end justify-center p-0",
  full: "items-stretch justify-stretch p-0",
}

/**
 * 统一弹窗壳：原生 <dialog> 负责 top layer、焦点陷阱、Esc 关闭和关闭后的
 * 焦点恢复。页面只负责内容与关闭动作，不再各自监听 Escape / 手写遮罩。
 */
export function Modal({
  open,
  onClose,
  children,
  label,
  panelClassName,
  placement = "center",
  initialFocusRef,
  closeOnBackdrop = true,
  closeOnEscape = true,
  className,
}: Props) {
  const ref = useRef<HTMLDialogElement>(null)

  useEffect(() => {
    const dialog = ref.current
    if (!dialog) return
    if (open) {
      if (!dialog.open) {
        try {
          dialog.showModal()
        } catch {
          // 极端环境（老 WebView/测试 DOM）没有 showModal 时仍保持可见，
          // 不把整个弹窗吞掉。
          dialog.setAttribute("open", "")
        }
      }
      const timer = window.setTimeout(() => {
        initialFocusRef?.current?.focus({ preventScroll: true })
      }, 30)
      return () => window.clearTimeout(timer)
    }
    if (dialog.open) dialog.close()
  }, [open, initialFocusRef])

  useEffect(() => {
    if (!open) return
    const previous = document.body.style.overflow
    document.body.style.overflow = "hidden"
    return () => {
      document.body.style.overflow = previous
    }
  }, [open])

  // 调用方可能直接 return null 卸载弹窗；关闭一次才能让浏览器把焦点还给
  // 打开它的按钮。
  useEffect(() => {
    const dialog = ref.current
    return () => {
      if (dialog?.open) dialog.close()
    }
  }, [])

  return createPortal(
    <dialog
      ref={ref}
      className={cls("spark-modal z-50", placementClass[placement], className)}
      aria-label={label}
      onCancel={(event) => {
        event.preventDefault()
        event.stopPropagation()
        if (closeOnEscape) onClose()
      }}
      onClick={(event) => {
        if (closeOnBackdrop && event.target === event.currentTarget) onClose()
      }}
    >
      <div className={cls("spark-modal-panel", panelClassName)}>{children}</div>
    </dialog>,
    document.body,
  )
}
