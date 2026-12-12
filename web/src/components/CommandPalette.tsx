import { memo, useEffect, useMemo, useRef, useState } from "react"
import { Command } from "cmdk"
import { downloadShareHtml, downloadTranscript } from "../sessionExport"
import { useUiStore } from "../store/uiStore"
import { useSessionStore } from "../store/sessionStore"
import { t } from "../i18n"
import { cls, Kbd } from "./ui"
import { Modal } from "./Modal"
import {
  IconCheck,
  IconCommand,
  IconDownload,
  IconFile,
  IconHistory,
  IconLayers,
  IconMonitor,
  IconMoon,
  IconPlus,
  IconSettings,
  IconSun,
  IconTerminal,
  IconGlobe,
} from "./icons"
import type { Theme } from "../theme"

interface Cmd {
  id: string
  group: string
  title: string
  hint?: string
  icon: React.ReactNode
  run: () => void
}

export const CommandPalette = memo(function CommandPalette() {
  const open = useUiStore((s) => s.paletteOpen)
  const setOpen = useUiStore((s) => s.setPaletteOpen)
  const lang = useUiStore((s) => s.lang)
  const setLang = useUiStore((s) => s.setLang)
  const theme = useUiStore((s) => s.theme)
  const setTheme = useUiStore((s) => s.setTheme)
  const openSettings = useUiStore((s) => s.openSettings)
  const openCheckpoints = useUiStore((s) => s.openCheckpoints)
  const openWorkbench = useUiStore((s) => s.openWorkbench)
  const handleNewSession = useSessionStore((s) => s.handleNewSession)
  const sessions = useSessionStore((s) => s.sessions)
  const handleSwitch = useSessionStore((s) => s.handleSwitch)
  const status = useSessionStore((s) => s.status)

  const [query, setQuery] = useState("")
  const inputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    if (open) setQuery("")
  }, [open])

  const commands = useMemo<Cmd[]>(() => {
    const themeOrder: Theme[] = ["light", "dark", "system"]
    const nextTheme = themeOrder[(themeOrder.indexOf(theme) + 1) % themeOrder.length]
    const themeLabel = (x: Theme) => t(x === "light" ? "display.light" : x === "dark" ? "display.dark" : "display.system", lang)
    const base: Cmd[] = [
      {
        id: "new",
        group: t("palette.groupSessions", lang),
        title: t("common.newSession", lang),
        hint: "Ctrl+N",
        icon: <IconPlus size={15} />,
        run: () => {
          handleNewSession()
          setOpen(false)
        },
      },
      {
        id: "settings",
        group: t("palette.groupGeneral", lang),
        title: t("palette.openSettings", lang),
        hint: "",
        icon: <IconSettings size={15} />,
        run: () => {
          openSettings()
          setOpen(false)
        },
      },
      {
        id: "checkpoints",
        group: t("palette.groupGeneral", lang),
        title: t("sidebar.checkpoint", lang),
        hint: "",
        icon: <IconHistory size={15} />,
        run: () => {
          openCheckpoints()
          setOpen(false)
        },
      },
      {
        id: "export",
        group: t("palette.groupGeneral", lang),
        title: t("palette.exportChat", lang),
        hint: "md",
        icon: <IconDownload size={15} />,
        run: () => {
          setOpen(false)
          void downloadTranscript()
        },
      },
      {
        id: "share-html",
        group: t("palette.groupGeneral", lang),
        title: t("palette.shareChat", lang),
        hint: "html",
        icon: <IconDownload size={15} />,
        run: () => {
          setOpen(false)
          void downloadShareHtml()
        },
      },
      {
        id: "files",
        group: t("palette.groupGeneral", lang),
        title: t("files.title", lang),
        hint: "",
        icon: <IconFile size={15} />,
        run: () => {
          openWorkbench("files")
          setOpen(false)
        },
      },
      {
        id: "code",
        group: t("palette.groupGeneral", lang),
        title: t("workbench.code", lang),
        hint: "",
        icon: <IconFile size={15} />,
        run: () => {
          openWorkbench("code")
          setOpen(false)
        },
      },
      {
        id: "run",
        group: t("palette.groupGeneral", lang),
        title: t("workbench.run", lang),
        hint: "",
        icon: <IconCommand size={15} />,
        run: () => {
          openWorkbench("run")
          setOpen(false)
        },
      },
      {
        id: "browser",
        group: t("palette.groupGeneral", lang),
        title: t("workbench.browser", lang),
        hint: "",
        icon: <IconGlobe size={15} />,
        run: () => {
          openWorkbench("browser")
          setOpen(false)
        },
      },
      {
        id: "terminal",
        group: t("palette.groupGeneral", lang),
        title: t("workbench.terminal", lang),
        hint: "",
        icon: <IconTerminal size={15} />,
        run: () => {
          openWorkbench("terminal")
          setOpen(false)
        },
      },
      {
        id: "theme",
        group: t("palette.groupGeneral", lang),
        title: t("palette.themeSwitch", lang, { theme: themeLabel(nextTheme) }),
        hint: t("palette.themeCurrent", lang, { theme: themeLabel(theme) }),
        icon: theme === "light" ? <IconSun size={15} /> : theme === "dark" ? <IconMoon size={15} /> : <IconMonitor size={15} />,
        run: () => setTheme(nextTheme),
      },
      {
        id: "lang",
        group: t("palette.groupGeneral", lang),
        title: t("palette.switchLang", lang),
        hint: t("palette.switchLangHint", lang, {
          lang: lang === "zh" ? t("settings.langEn", lang) : t("settings.langZh", lang),
        }),
        icon: <IconLayers size={15} />,
        run: () => setLang(lang === "zh" ? "en" : "zh"),
      },
    ]
    const sessionCmds: Cmd[] = sessions.slice(0, 8).map((s) => ({
      id: `session-${s.id}`,
      group: t("palette.groupSwitch", lang),
      title: s.title && s.title !== "untitled" ? s.title : t("common.newChat", lang),
      hint: s.model,
      icon: <IconCommand size={15} />,
      run: () => {
        if (s.id !== status?.session_id) handleSwitch(s.id)
        setOpen(false)
      },
    }))
    return [...base, ...sessionCmds]
  }, [theme, lang, sessions, status, handleNewSession, handleSwitch, setOpen, openSettings, openCheckpoints, openWorkbench, setTheme, setLang])


  const groups = useMemo(() => {
    const map = new Map<string, Cmd[]>()
    for (const command of commands) {
      const rows = map.get(command.group) ?? []
      rows.push(command)
      map.set(command.group, rows)
    }
    return [...map.entries()]
  }, [commands])

  return (
    <Modal
      open={open}
      onClose={() => setOpen(false)}
      label={t("palette.title", lang)}
      placement="top"
      initialFocusRef={inputRef}
      panelClassName="w-[min(92vw,560px)] overflow-hidden rounded-2xl border border-line bg-panel shadow-[var(--shadow)]"
    >
      <Command label={t("palette.title", lang)} shouldFilter loop className="flex max-h-[min(70vh,560px)] flex-col">
        <div className="flex items-center gap-2 border-b border-line px-4">
          <IconCommand size={15} className="text-ink3" />
          <Command.Input
            ref={inputRef}
            value={query}
            onValueChange={setQuery}
            placeholder={t("palette.searchPh", lang)}
            className="h-12 w-full bg-transparent text-[14px] text-ink outline-none placeholder:text-ink3"
          />
          <Kbd>esc</Kbd>
        </div>
        <Command.List className="min-h-0 flex-1 overflow-y-auto py-2">
          <Command.Empty className="px-4 py-8 text-center text-sm text-ink3">{t("palette.noMatch", lang)}</Command.Empty>
          {groups.map(([group, rows]) => (
            <Command.Group key={group} heading={group} className="[&_[cmdk-group-heading]]:px-4 [&_[cmdk-group-heading]]:pt-2 [&_[cmdk-group-heading]]:pb-1 [&_[cmdk-group-heading]]:text-[10.5px] [&_[cmdk-group-heading]]:font-semibold [&_[cmdk-group-heading]]:tracking-wider [&_[cmdk-group-heading]]:text-ink3 [&_[cmdk-group-heading]]:uppercase">
              {rows.map((command) => (
                <Command.Item
                  key={command.id}
                  value={`${command.title} ${command.group} ${command.hint ?? ""}`}
                  onSelect={command.run}
                  className={cls(
                    "group flex cursor-pointer items-center gap-3 px-4 py-2.5 text-left text-ink2 transition-colors",
                    "data-[selected=true]:bg-hover data-[selected=true]:text-ink",
                  )}
                >
                  <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-hover text-ink3 group-data-[selected=true]:bg-accent-soft group-data-[selected=true]:text-accent">
                    {command.icon}
                  </span>
                  <span className="min-w-0 flex-1 truncate text-[13px]">{command.title}</span>
                  {command.hint && <span className="shrink-0 font-mono text-[10.5px] text-ink3">{command.hint}</span>}
                  <IconCheck size={13} className="shrink-0 text-accent opacity-0 group-data-[selected=true]:opacity-100" />
                </Command.Item>
              ))}
            </Command.Group>
          ))}
        </Command.List>
      </Command>
    </Modal>
  )
})
