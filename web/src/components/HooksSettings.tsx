import { useCallback, useEffect, useState } from "react"
import { t, type Lang } from "../i18n"
import { createHook, deleteHook, fetchHooks, testHook, updateHook } from "../hooksApi"
import type { HookDraft, HookItem, HookListData, HookOnDeny, HookTestData } from "../hooksApi"
import { useUiStore } from "../store/uiStore"
import { Badge, Button, Field, IconButton, Section, Select, Spinner, TextArea, TextInput, cls } from "./ui"
import { IconPencil, IconPlus, IconRefresh, IconTrash, IconX } from "./icons"

function defaultDraft(event = "pre_tool"): HookDraft {
  return { event, command: "", args: [], name: "", timeout_sec: 15, on_deny: "block" }
}

function argsText(args: string[]): string {
  return args.join("\n")
}

/** 设置页的钩子面板：列表、创建/编辑、删除与静态干跑。保存走独立 /api/hooks。 */
export default function HooksSettings({ lang }: { lang: Lang }) {
  const requestConfirm = useUiStore((s) => s.requestConfirm)
  const [data, setData] = useState<HookListData | null>(null)
  const [form, setForm] = useState<HookDraft>(() => defaultDraft())
  const [rawArgs, setRawArgs] = useState("")
  const [editingId, setEditingId] = useState<string | null>(null)
  const [testResult, setTestResult] = useState<HookTestData | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState<string | null>(null)
  const [notice, setNotice] = useState("")
  const [error, setError] = useState("")

  const load = useCallback(async () => {
    setLoading(true)
    setError("")
    try {
      const next = await fetchHooks()
      setData(next)
      setForm((current) => {
        const event = next.events.includes(current.event) ? current.event : defaultDraft(next.events[0]).event
        return { ...current, event }
      })
    } catch (e) {
      setError(t("hooks.loadFailed", lang, { msg: e instanceof Error ? e.message : String(e) }))
    } finally {
      setLoading(false)
    }
  }, [lang])

  useEffect(() => {
    void load()
  }, [load])

  function patchForm(patch: Partial<HookDraft>) {
    setForm((current) => ({ ...current, ...patch }))
  }

  function updateArgs(raw: string) {
    setRawArgs(raw)
    patchForm({ args: raw.split("\n").filter((line) => line.length > 0) })
  }

  function startEdit(item: HookItem) {
    setEditingId(item.id)
    setForm({
      event: item.event,
      command: item.command,
      args: [...item.args],
      name: item.name,
      timeout_sec: item.timeout_sec,
      on_deny: item.on_deny,
    })
    setRawArgs(argsText(item.args))
    setTestResult(null)
    setError("")
    setNotice("")
  }

  function resetForm(events = data?.events ?? []) {
    setEditingId(null)
    setForm(defaultDraft(events.includes("pre_tool") ? "pre_tool" : events[0]))
    setRawArgs("")
    setTestResult(null)
  }

  async function save() {
    if (!form.command.trim()) {
      setError(t("hooks.required", lang))
      return
    }
    setBusy("save")
    setError("")
    setNotice("")
    try {
      const payload: HookDraft = {
        ...form,
        command: form.command.trim(),
        name: form.name.trim(),
        args: form.args,
      }
      const result = editingId ? await updateHook(editingId, payload) : await createHook(payload)
      setData(result.data)
      setNotice(t("hooks.saved", lang))
      resetForm(result.data.events)
    } catch (e) {
      setError(t("hooks.saveFailed", lang, { msg: e instanceof Error ? e.message : String(e) }))
    } finally {
      setBusy(null)
    }
  }

  async function runDraftTest() {
    if (!form.command.trim()) {
      setError(t("hooks.required", lang))
      return
    }
    setBusy("test")
    setError("")
    try {
      const result = await testHook({
        hook: { ...form, command: form.command.trim(), name: form.name.trim() },
      })
      setTestResult(result.data)
    } catch (e) {
      setError(t("hooks.testFailed", lang, { msg: e instanceof Error ? e.message : String(e) }))
    } finally {
      setBusy(null)
    }
  }

  async function runItemTest(item: HookItem) {
    setBusy(`test:${item.id}`)
    setError("")
    try {
      const result = await testHook({ id: item.id })
      setTestResult(result.data)
    } catch (e) {
      setError(t("hooks.testFailed", lang, { msg: e instanceof Error ? e.message : String(e) }))
    } finally {
      setBusy(null)
    }
  }

  function askDelete(item: HookItem) {
    requestConfirm({
      title: t("hooks.deleteTitle", lang),
      message: t("hooks.deleteMessage", lang, { name: item.name || item.command }),
      confirmLabel: t("common.delete", lang),
      danger: true,
      onConfirm: () => void remove(item),
    })
  }

  async function remove(item: HookItem) {
    setBusy(`delete:${item.id}`)
    setError("")
    setNotice("")
    try {
      const result = await deleteHook(item.id)
      setData(result.data)
      if (editingId === item.id) resetForm(result.data.events)
      setNotice(t("hooks.deleted", lang))
      if (testResult?.id === item.id) setTestResult(null)
    } catch (e) {
      setError(t("hooks.deleteFailed", lang, { msg: e instanceof Error ? e.message : String(e) }))
    } finally {
      setBusy(null)
    }
  }

  const events = data?.events ?? ["pre_tool", "post_tool", "turn_start", "turn_end"]
  const items = data?.items ?? []
  const editing = editingId !== null

  return (
    <div className="flex flex-col gap-4" data-testid="hooks-settings">
      {(notice || error) && (
        <div
          className={cls(
            "flex items-start justify-between gap-2 rounded-lg border px-3 py-2 text-xs",
            error ? "border-err/30 bg-err/10 text-err" : "border-ok/30 bg-ok/10 text-ok",
          )}
        >
          <span className="break-words">{error || notice}</span>
          <button
            type="button"
            onClick={() => {
              setError("")
              setNotice("")
            }}
            className="shrink-0 text-ink3 hover:text-ink"
            aria-label={t("common.close", lang)}
          >
            <IconX size={12} />
          </button>
        </div>
      )}

      <Section
        title={editing ? t("hooks.edit", lang) : t("hooks.create", lang)}
        desc={editing ? t("hooks.editing", lang, { id: editingId ?? "" }) : t("hooks.desc", lang)}
        action={
          <IconButton title={t("hooks.refresh", lang)} onClick={() => void load()} disabled={loading || busy !== null}>
            {loading ? <Spinner size={13} /> : <IconRefresh size={14} />}
          </IconButton>
        }
      >
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label={t("hooks.event", lang)} htmlFor="hook-event">
            <Select
              id="hook-event"
              value={form.event}
              onChange={(e) => patchForm({ event: e.target.value })}
              disabled={busy !== null}
            >
              {events.map((event) => (
                <option key={event} value={event}>{event}</option>
              ))}
            </Select>
          </Field>
          <Field label={t("hooks.name", lang)} hint={t("hooks.nameHint", lang)} htmlFor="hook-name">
            <TextInput
              id="hook-name"
              value={form.name}
              onChange={(e) => patchForm({ name: e.target.value })}
              placeholder={t("hooks.namePlaceholder", lang)}
              disabled={busy !== null}
            />
          </Field>
        </div>

        <Field label={t("hooks.command", lang)} hint={t("hooks.commandHint", lang)} htmlFor="hook-command">
          <TextInput
            id="hook-command"
            value={form.command}
            onChange={(e) => patchForm({ command: e.target.value })}
            placeholder={t("hooks.commandPlaceholder", lang)}
            className="font-mono"
            spellCheck={false}
            disabled={busy !== null}
          />
        </Field>

        <Field label={t("hooks.args", lang)} hint={t("hooks.argsHint", lang)} htmlFor="hook-args">
          <TextArea
            id="hook-args"
            value={rawArgs}
            onChange={(e) => updateArgs(e.target.value)}
            placeholder={t("hooks.argsPlaceholder", lang)}
            rows={3}
            className="font-mono"
            spellCheck={false}
            disabled={busy !== null}
          />
        </Field>

        <div className="grid gap-3 sm:grid-cols-2">
          <Field label={t("hooks.timeout", lang)} htmlFor="hook-timeout">
            <TextInput
              id="hook-timeout"
              type="number"
              min={1}
              max={3600}
              value={form.timeout_sec}
              onChange={(e) => {
                const raw = e.target.value
                if (raw === "") return
                patchForm({ timeout_sec: Math.min(3600, Math.max(1, Number(raw) || 1)) })
              }}
              disabled={busy !== null}
            />
          </Field>
          <Field label={t("hooks.onDeny", lang)} htmlFor="hook-on-deny">
            <Select
              id="hook-on-deny"
              value={form.on_deny}
              onChange={(e) => patchForm({ on_deny: e.target.value as HookOnDeny })}
              disabled={busy !== null}
            >
              <option value="warn">{t("hooks.warn", lang)}</option>
              <option value="block">{t("hooks.block", lang)}</option>
            </Select>
          </Field>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button variant="primary" onClick={() => void save()} disabled={busy !== null}>
            {busy === "save" ? <Spinner size={13} /> : <IconPlus size={13} />}
            {t("hooks.save", lang)}
          </Button>
          <Button variant="soft" onClick={() => void runDraftTest()} disabled={busy !== null}>
            {busy === "test" ? <Spinner size={13} /> : null}
            {t("hooks.testDraft", lang)}
          </Button>
          {editing && (
            <Button variant="ghost" onClick={() => resetForm()} disabled={busy !== null}>
              <IconX size={13} />
              {t("hooks.cancelEdit", lang)}
            </Button>
          )}
        </div>

        {testResult && (
          <div className="rounded-lg border border-line bg-panel2/70 px-3 py-2.5 text-[11.5px]">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium text-ink">{t("hooks.testTitle", lang)}</span>
              <Badge tone={testResult.valid ? "ok" : "err"}>
                {testResult.valid ? t("hooks.valid", lang) : t("hooks.invalid", lang)}
              </Badge>
              {testResult.notify_only && <Badge tone="warn">{t("hooks.notifyOnly", lang)}</Badge>}
              <span className="font-mono text-[10.5px] text-ink3">{testResult.id}</span>
            </div>
            <p className="mt-1 break-all font-mono text-[11px] text-ink2">{testResult.argv.join(" ")}</p>
            {testResult.issues.length > 0 && (
              <ul className="mt-1.5 list-disc space-y-0.5 pl-4 text-err">
                {testResult.issues.map((issue) => <li key={issue}>{issue}</li>)}
              </ul>
            )}
            <p className="mt-1.5 text-[10.5px] text-ink3">{t("hooks.executedNever", lang)}</p>
          </div>
        )}
      </Section>

      <Section title={`${t("hooks.list", lang)} (${items.length})`} desc={t("hooks.listHint", lang)}>
        {items.length === 0 ? (
          <div className="rounded-lg border border-dashed border-line px-3 py-5 text-center">
            <p className="text-[12px] text-ink2">{t("hooks.empty", lang)}</p>
            <p className="mt-0.5 text-[11px] text-ink3">{t("hooks.emptyHint", lang)}</p>
          </div>
        ) : (
          <div className="flex flex-col gap-2">
            {items.map((item) => (
              <div key={item.id} className="rounded-lg border border-line bg-panel2/50 px-3 py-2.5">
                <div className="flex flex-wrap items-start gap-2">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="truncate text-[12.5px] font-medium text-ink">{item.name || item.command}</span>
                      <Badge tone="accent">{item.event}</Badge>
                      {item.notify_only && <Badge tone="warn">{t("hooks.notifyOnly", lang)}</Badge>}
                      {!item.runnable && <Badge tone="err">{t("hooks.notRunnable", lang)}</Badge>}
                    </div>
                    <p className="mt-1 break-all font-mono text-[11px] text-ink3">
                      {[item.command, ...item.args].join(" ")}
                    </p>
                    {item.issues.length > 0 && (
                      <p className="mt-1 text-[10.5px] text-err">{item.issues.join("; ")}</p>
                    )}
                  </div>
                  <div className="flex shrink-0 flex-wrap items-center gap-1">
                    <Button
                      size="sm"
                      variant="soft"
                      onClick={() => void runItemTest(item)}
                      disabled={busy !== null}
                    >
                      {busy === `test:${item.id}` ? <Spinner size={12} /> : null}
                      {t("hooks.test", lang)}
                    </Button>
                    <IconButton
                      title={t("hooks.edit", lang)}
                      onClick={() => startEdit(item)}
                      disabled={busy !== null}
                    >
                      <IconPencil size={13} />
                    </IconButton>
                    <IconButton
                      title={t("common.delete", lang)}
                      onClick={() => askDelete(item)}
                      disabled={busy !== null}
                      className="text-ink3 hover:text-err"
                    >
                      {busy === `delete:${item.id}` ? <Spinner size={12} /> : <IconTrash size={13} />}
                    </IconButton>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </Section>
    </div>
  )
}
