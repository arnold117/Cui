import { useEffect, useRef, useState } from "react"
import { use } from "./local"

/** The grey text. do = Enter runs it; ask = a question to the user; view = Cui's own opinion; plain = how to use the box. */
export interface Ghost { kind: "do" | "ask" | "view" | "plain"; text: string }
export interface Chip { label: string; run: () => void }
export interface Message { text: string; chips?: Chip[]; about?: "pick" | "note" }

/** How long without typing counts as a pause */
export const PAUSE_MS = 4000
export const NOT_YOURS = "这是我的观点，不是你的。你怎么看，自己写一句。"
export const NOTHING_YET = "这是我在问你，还没记下什么。想到了，自己写一句。"

/** The one input box. `onSend` gets the typed text, or the grey text only when that is an action. */
export function Bar({ draft, ghost, message, waiting = [], news, autoFocus, onDraft, onSend, onEmpty }: {
  draft: string; ghost: Ghost; message: Message; waiting?: string[]; news?: { text: string; go: () => void; drop: () => void }; autoFocus?: boolean
  onDraft: (text: string) => void; onSend: (text: string, typed: boolean) => void; onEmpty: (text: string) => void
}) {
  const box = useRef<HTMLTextAreaElement>(null)
  const enter = () => {
    if (ghost.kind === "do" && [ghost.text, ""].includes(draft.trim())) use(ghost.text) // offered three times and taken: the user knows it now
    if (draft.trim()) onSend(draft, true)
    else if (ghost.kind === "do") onSend(ghost.text, false)
    else if (ghost.kind === "view") onEmpty(NOT_YOURS)
    else if (ghost.kind === "ask") onEmpty(NOTHING_YET)
    else box.current?.focus()
  }
  const [told, setTold] = useState("") // what finished elsewhere waits for a pause, then stays until answered
  const fresh = news && told !== news.text
  useEffect(() => { if (!fresh) return; const t = setTimeout(() => setTold(news!.text), PAUSE_MS); return () => clearTimeout(t) }, [draft, fresh]) // eslint-disable-line react-hooks/exhaustive-deps -- every key starts the wait again
  const run = useRef(enter)
  run.current = enter
  useEffect(() => { if (autoFocus && window.matchMedia?.("(pointer: fine)").matches) box.current?.focus() }, [autoFocus])
  useEffect(() => { // typing anywhere on the page goes into the box
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented) return // the box has had this key, even if what it did moved the focus away
      if (document.activeElement?.closest("a,button,summary,input,textarea,[role=button]") || e.metaKey || e.ctrlKey || e.altKey) return
      if (e.key === "Enter") { e.preventDefault(); run.current() } else if (e.key === "Process" || (e.key.length === 1 && e.key !== " ")) box.current?.focus()
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [])
  return <footer className="fl-bar"><div>
    <div className="fl-says" aria-live="polite">
      {message.text && <span>{message.text}</span>}
      {message.chips?.map((c) => <button key={c.label} type="button" onClick={c.run}>{c.label}</button>)}
      {waiting.map((w, i) => <span key={i} className="fl-waiting">正在看原文：「{w}」…</span>)}
      {news && !fresh && <span className="fl-news">{news.text} <button type="button" onClick={news.go}>去看看</button><button type="button" onClick={news.drop}>知道了</button></span>}
      {ghost.kind === "view" && <span className="fl-hidden">{ghost.text}</span>}
    </div>
    <form className="fl-row-say" onSubmit={(e) => { e.preventDefault(); enter() }}>
      <label htmlFor="fl-say" className="fl-hidden">跟 Cui 说</label>
      <div className="fl-grow" data-text={draft || ghost.text}>
        <textarea id="fl-say" ref={box} rows={1} autoComplete="off" value={draft} placeholder={ghost.text} onChange={(e) => onDraft(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing && e.keyCode !== 229) { e.preventDefault(); enter() } }} />
      </div>
      <button type="submit">{!draft.trim() && ghost.kind === "do" ? "说这句 ↵" : "说"}</button>
    </form>
  </div></footer>
}
