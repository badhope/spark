import { EventSourceParserStream } from "eventsource-parser/stream"

export interface SseFrame {
  /** SSE `data:` field, with multiple data lines joined by `\n`. */
  data: string
  /** SSE `id:` field, when present. */
  id?: string
  /** SSE `event:` field, when present. */
  event?: string
}

/** Iterate SSE frames from a fetch response.
 *
 * Chat, session-tail and PTY used to carry three copies of blank-line framing,
 * CRLF handling and abort cleanup. `eventsource-parser` is the maintained
 * implementation used by the wider JS ecosystem; this wrapper keeps Spark's
 * async-iterator surface and one abort path for every caller.
 */
export async function* readSse(res: Response, signal?: AbortSignal): AsyncGenerator<SseFrame> {
  if (!res.body) throw new Error("SSE response has no body")
  if (signal?.aborted) throw new DOMException("Aborted", "AbortError")

  const events = res.body
    .pipeThrough(new TextDecoderStream())
    .pipeThrough(new EventSourceParserStream())
  const reader = events.getReader()
  const onAbort = () => {
    void reader.cancel().catch(() => undefined)
  }
  signal?.addEventListener("abort", onAbort, { once: true })
  try {
    for (;;) {
      const { done, value } = await reader.read()
      if (done) return
      if (value.data) yield { data: value.data, id: value.id, event: value.event }
    }
  } finally {
    signal?.removeEventListener("abort", onAbort)
    try {
      await reader.cancel()
    } catch {
      /* stream already closed */
    }
  }
}
