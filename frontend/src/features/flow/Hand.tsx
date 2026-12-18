import { useCallback, useEffect, useRef, useState } from "react"
import { useNavigation } from "../../router"
import { flowApi, type InHand, type Note, type Red } from "./api"
import type { Message } from "./Bar"
import { verdict } from "./Check"
import { lastRef, pathTo } from "./local"

export const why = (e: unknown) => (e instanceof Error ? e.message : String(e))
export const clip = (s: string, n: number) => (s.length > n ? `${s.slice(0, n)}…` : s)
export function daysAgo(at: string) {
  const days = Math.round((new Date().setHours(0, 0, 0, 0) - new Date(at).setHours(0, 0, 0, 0)) / 864e5)
  return days <= 0 ? "今天" : days === 1 ? "昨天" : days < 7 ? `${days} 天前` : days < 14 ? "上周" : `${Math.floor(days / 7)} 周前`
}

/** The paper the user was last reading there; none = they were looking at the list. */
export const reading = (t: InHand) => t.papers.find((p) => p.ref === lastRef(t))

/** One line about where a thing stands, from what is stored and what is running. */
export function progress(t: InHand): string {
  const now = reading(t)
  const papers = now ? `在读 ${now.cite}` : t.running === "find" ? "正在找论文" : t.offered ? `在挑论文，摆出来 ${t.offered} 篇` : t.failed ? "论文没找成，点开再试一次" : "还没找到论文"
  const check = t.running === "check" ? "正在查有没有人做过" : t.check && !t.check.skipped ? `查完了：${verdict(t.check)}` : ""
  return [papers, check].filter(Boolean).join("。")
}

/** Something finished somewhere the user is not looking. Said once, at a pause, by the bar. */
export interface News { text: string; workspace: string; ref: string }

/** What outlives one paper: the things in hand, the line above the box, and what finished elsewhere.
 *  ponytail: news lives in this page only; after a reload the roll still shows every result. */
export function useHand(workspace: string | undefined, ref: string | undefined) {
  const [things, setThings] = useState<InHand[]>()
  const [red, setRed] = useState<Red[]>([])
  const [failure, setFailure] = useState("")
  const [open, setOpen] = useState(false)
  const [news, setNews] = useState<News[]>([])
  const [message, setMessage] = useState<Message>({ text: "" })
  const carry = useRef<string | null>(null) // the screen the message goes along to
  const here = useRef({ workspace, ref })
  here.current = { workspace, ref }
  const seen = (n: News) => n.workspace === here.current.workspace && n.ref === (here.current.ref ?? n.ref)

  const refresh = useCallback(() => { flowApi.home().then((h) => { setThings(h.things); setRed(h.red ?? []); setFailure("") }, (e) => setFailure(why(e))) }, [])
  useEffect(() => { setOpen(false); setNews((all) => all.filter((n) => !seen(n))); refresh() }, [workspace, ref, refresh]) // eslint-disable-line react-hooks/exhaustive-deps -- seen only reads a ref
  const busy = open && things?.some((t) => t.running)
  useEffect(() => { if (open) refresh() }, [open, refresh])
  useEffect(() => { if (!busy) return; const t = setInterval(refresh, 3000); return () => clearInterval(t) }, [busy, refresh])

  const tell = useCallback((n: News) => { if (!seen(n)) setNews((all) => (all.some((x) => x.text === n.text) ? all : [...all, n])) }, [])
  const heard = useCallback(() => setNews((all) => all.slice(1)), [])
  const checked = useCallback((workspace: string, ref: string, note: Note | undefined) => {
    if (!note?.anchor && workspace === here.current.workspace) return // on screen there, whichever paper is in front
    if (note?.check && !note.check.skipped) tell({ workspace, ref, text: `「${clip(note.text.trim(), 20)}」查完了：${verdict(note.check)}。` })
  }, [tell])
  /** A line put into another thing is looked up like any other. A failure shows there, when the user goes back to it. */
  const follow = useCallback((workspace: string, noteId: string) => {
    flowApi.check(workspace, noteId, false, "").then((r) => checked(workspace, "", r.thread.notes.find((n) => n.id === noteId)), () => {})
  }, [checked])
  return { things, red, failure, refresh, open, setOpen, news: news[0], heard, tell, checked, follow, message, setMessage, carry }
}
export type Hand = ReturnType<typeof useHand>

/** 手上的事: one sentence and one line of progress for each. */
export function Roll({ hand, here }: { hand: Hand; here?: string }) {
  const { navigate } = useNavigation()
  const self = useRef<HTMLElement>(null)
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null
    self.current?.focus({ preventScroll: true })
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape" && !e.isComposing) { e.stopImmediatePropagation(); hand.setOpen(false) } }
    window.addEventListener("keydown", esc, true)
    return () => { window.removeEventListener("keydown", esc, true); if (!document.activeElement || document.activeElement === document.body) before?.focus?.({ preventScroll: true }) }
  }, [hand.setOpen]) // eslint-disable-line react-hooks/exhaustive-deps -- a state setter: once
  const close = () => hand.setOpen(false)
  return <div className="fl-roll">
    <button type="button" className="fl-shade" aria-label="收起手上的事" onClick={close} />
    <nav aria-label="手上的事" ref={self} tabIndex={-1}>
      {hand.failure && <p role="alert">{hand.failure} <button type="button" onClick={hand.refresh}>再试一次</button></p>}
      {hand.things?.map((t) => <button type="button" key={t.workspace_id} aria-current={t.workspace_id === here ? "true" : undefined} onClick={() => { close(); if (t.workspace_id !== here) navigate(pathTo(t.workspace_id, lastRef(t))) }}>
        <small>{t.workspace_id === here ? "眼前这件" : daysAgo(t.at)}{t.note && t.topic && ` · ${clip(t.topic, 30)}`}</small>
        {t.note || t.topic ? <span className="fl-mine">{clip((t.note?.text ?? t.topic)!.trim(), 90)}</span> : <span className="fl-name" lang={/[一-鿿]/.test(t.paper?.title ?? "") ? undefined : "en"}>{t.paper?.title}</span>}
        <span className="fl-state-line">{progress(t)}</span>
      </button>)}
      <p>想开新的一件，在下面写「新开一件：」加上主题。</p>
    </nav>
  </div>
}

export const goTo = (n: News) => pathTo(n.workspace, n.ref)
