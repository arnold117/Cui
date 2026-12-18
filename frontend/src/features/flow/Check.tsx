import type { ReactNode } from "react"
import type { Check, Note } from "./api"

export type Span = Check["spans"][number]
export type Card = Span["papers"][number]
export const LATER = "还不能下结论"
export const isDone = (s: Span) => s.status === "done" || s.status === "done_opposite"
/** Not seen done by the quick check: worth coming back to. Never worded as "nobody did it". */
export const isRed = (s: Span) => s.status === "near" || s.status === "not_found_quick"
export const RED_SAID = "快速查过，没看到，还不能下结论"
export const redHalves = (c: Check | null | undefined) => (c && !c.skipped ? c.spans.filter(isRed).map((s) => s.text) : [])
/** ``text`` with its red halves underlined. */
export function marked(text: string, halves: string[]) {
  const out: ReactNode[] = []
  let rest = text
  for (const h of halves) {
    const i = rest.indexOf(h)
    if (i >= 0) { out.push(rest.slice(0, i), <span key={out.length} className="fl-open">{h}</span>); rest = rest.slice(i + h.length) }
  }
  return [...out, rest]
}

/** One line for the whole sentence. Never "nobody did it": this was only a quick look. */
export function verdict(c: Check): string {
  if (c.skipped) return "这句不像能查的判断，没去查"
  const others = c.spans.filter((s) => s.papers.some((p) => !p.this_paper && p.relation !== "near"))
  if (c.whole.length && c.whole.every((w) => w.this_paper)) return "你在读的这篇里就有"
  if (c.whole.length) return c.whole.every((w) => w.opposite) ? "整句有人做过，结果和你说的不一样" : "整句有人做过"
  if (c.all_spans_done) return "每一半都有人做过，但没看到一篇同时做的"
  if (c.spans.some((s) => s.status === "search_failed")) return `没查全，${LATER}`
  if (c.spans.some(isDone)) return others.length ? "有一部分有人做过" : "有一部分，你在读的这篇里就有"
  if (c.spans.some((s) => s.status === "near")) return `只看到相近的，${LATER}`
  return `快速查了一遍，没看到，${LATER}`
}

/** The check's pieces of the sentence; none if they are not exactly the sentence. */
export const parts = (note: Note) => { const s = note.check?.spans ?? []; return s.map((x) => x.text).join("") === note.text.trim() ? s : [] }

/** The user's sentence, cut where the check cut it: the pieces someone has done are underlined. */
export function Sentence({ note }: { note: Note }) {
  const spans = parts(note)
  return spans.length ? spans.map((s, i) => <span key={i} className={isDone(s) ? "fl-taken" : "fl-open"}>{s.text}</span>) : note.text
}

/** At most two quotes to ask about: one that agrees and one that does not when there are both. */
export function pair(papers: Card[]): Card[] {
  const against = papers.find((p) => p.relation === "done_opposite"), same = papers.find((p) => p.relation !== "done_opposite")
  const two = against && same ? [same, against] : papers
  return two.filter((p, i) => two.findIndex((q) => q.quote === p.quote) === i).slice(0, 2)
}
/** Cui's unanswered question about this wording of the note. */
export const pending = (note: Note) => note.paused ? undefined : note.probes.findLast((p) => !p.answer && p.text === note.text)

export const where = (p: { this_paper: boolean; identified: boolean; cite: string }) => (p.this_paper ? "你在读的这篇" : p.identified ? p.cite : "一篇没认出作者的论文")
export const label = (p: Card) => p.this_paper ? { done_same: "你在读的这篇里就有", done_opposite: "你在读的这篇，结果和你说的不一样", near: "你在读的这篇里有相近的" }[p.relation]
  : `${p.relation === "done_opposite" && p.diff ? "相近的有人做过，结果和你说的不一样" : LABEL[p.relation]}：${where(p)}`
const LABEL = { done_same: "有人做过", done_opposite: "有人做过，结果和你说的不一样", near: "相近的有人做过" }

function CardView({ p, open, onRead }: { p: Card; open: boolean; onRead: (id: string) => void }) {
  return <details open={open}>
    <summary>{label(p)}</summary>
    <blockquote lang={/[一-鿿]/.test(p.quote) ? undefined : "en"}>{p.quote}</blockquote>
    {p.relation !== "done_same" && p.diff && <p>差在：{p.diff}</p>}
    <p className="fl-src">{p.title}{p.seen === "abstract" ? "（只看了摘要）" : "（只看了一部分）"}</p>
    <div className="fl-meta"><a href={p.url} target="_blank" rel="noreferrer">打开原文</a>{p.doi && !p.this_paper && <button type="button" onClick={() => onRead(p.doi!)}>在这里读</button>}</div>
  </details>
}

/** Papers whose result is the opposite of the note. ``busy`` = running ("") or why it did not run. */
export function AgainstView({ note, busy, onAgain, onRead }: { note: Note; busy?: string; onAgain: () => void; onRead: (id: string) => void }) {
  const again = (label: string) => <button type="button" onClick={onAgain}>{label}</button>, a = note.against
  if (busy === "") return <div className="fl-check"><div className="fl-meta">正在找结果相反的论文…</div></div>
  if (busy) return <div className="fl-check"><div className="fl-meta"><span>没查成：{busy}</span>{again("再试一次")}</div></div>
  if (!a) return null
  return <section className="fl-check" aria-label="有人反对吗">
    {a.contrary && <p>拿相反的说法去查：「{a.contrary}」</p>}
    {a.papers.map((p, k) => <CardView key={k} p={p} open={k === 0} onRead={onRead} />)}
    <div className="fl-meta"><span>{a.failures.length ? (a.papers.length ? `有 ${a.failures.length} 次没查成，可能还有。` : `没查成（${[...new Set(a.failures.map((f) => f.reason))].join("、")}），不能当作没有。`)
      : a.papers.length ? "只是快速查了一遍" : `没找到反对的。这只是快速查了一遍，${LATER}。`}</span>{again("再查一次")}</div>
  </section>
}

/** Under a note: is anyone's work already there? ``busy`` = running ("") or why it did not run. */
export function CheckView({ check, busy, onAgain, onRead }: { check: Check | null; busy?: string; onAgain: () => void; onRead: (id: string) => void }) {
  const again = (label: string) => <button type="button" onClick={onAgain}>{label}</button>
  if (busy) return <div className="fl-check"><div className="fl-meta"><span>{busy}</span>{again("再查一次")}</div></div>
  if (!check || busy === "") return <div className="fl-check"><div className="fl-meta">正在查有没有人做过…</div></div>
  if (check.skipped) return <div className="fl-check"><div className="fl-meta"><span>{verdict(check)}</span>{again("查一下")}</div></div>
  const many = check.spans.length > 1
  const shown = new Set<string>() // one sentence often covers both halves: open it once
  const first = (p: Card, k: number) => k === 0 && p.relation !== "near" && !shown.has(p.quote) && !!shown.add(p.quote)
  return <section className="fl-check" aria-label="有没有人做过">
    <p>{verdict(check)}{check.whole.some((w) => !w.this_paper) && `：${check.whole.map(where).join("、")}`}</p>
    {check.spans.map((s, i) => <div key={i}>
      {many && <div className="fl-meta">「{s.text.replace(/[，。；、,.;\s]+$/, "")}」</div>}
      {!s.papers.length && many && <p>{s.status === "search_failed" ? `没查成，${LATER}` : `没看到，${LATER}`}</p>}
      {s.papers.map((p, k) => <CardView key={k} p={p} open={first(p, k)} onRead={onRead} />)}
    </div>)}
    {check.failures.length > 0 && <div className="fl-meta"><span>有 {check.failures.length} 次没查成（{[...new Set(check.failures.map((f) => f.reason))].join("、")}）</span></div>}
    <div className="fl-meta">只是快速查了一遍{again("再查一次")}</div>
  </section>
}
