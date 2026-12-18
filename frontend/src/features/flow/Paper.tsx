import { memo, type ReactNode } from "react"
import { AgainstView, CheckView, pair, pending, Sentence } from "./Check"
import { pdfUrl, type Answer, type Block, type Note, type Place, type Thing } from "./api"

export interface Mark extends Place { look: "note" | "term" | "here" }

/** `text` cut at every mark edge. Offsets are into the block's whole text. */
function Marked({ text, offset = 0, marks }: { text: string; offset?: number; marks: Mark[] }) {
  const near = marks.filter((m) => m.start < offset + text.length && m.end > offset)
  if (!near.length) return text
  const cuts = [...new Set([0, text.length, ...near.flatMap((m) => [m.start - offset, m.end - offset])])].filter((c) => c >= 0 && c <= text.length).sort((a, b) => a - b)
  return cuts.slice(1).map((end, i) => {
    const looks = [...new Set(near.filter((m) => m.start - offset <= cuts[i] && m.end - offset >= end).map((m) => `fl-m-${m.look}`))]
    const piece = text.slice(cuts[i], end)
    return looks.length ? <mark key={i} className={looks.join(" ")}>{piece}</mark> : piece
  })
}

function BlockView({ block, marks, url }: { block: Block; marks: Mark[]; url: string | null }) {
  if (block.kind === "gap") return <p className="fl-gap">这里是一条用图片排的公式，抽不出文字。{url && <a href={url} target="_blank" rel="noreferrer">去原文看</a>}</p>
  if (block.kind === "table") {
    let offset = 0
    const rows = block.text.split("\n").map((row) => row.split("\t").map((cell) => { const at = offset; offset += cell.length + 1; return { cell, at } }))
    return <div className="fl-table" tabIndex={0} role="region" aria-label="表格"><table><tbody>{rows.map((row, r) => <tr key={r}>{row.map(({ cell, at }) => {
      const Cell = r === 0 ? "th" : "td"
      return <Cell key={at} data-offset={at}><Marked text={cell} offset={at} marks={marks} /></Cell>
    })}</tr>)}</tbody></table></div>
  }
  const Tag = block.kind === "h" ? "h2" : "p"
  return <Tag className={`fl-${block.kind}`} data-offset={0}><Marked text={block.text} marks={marks} /></Tag>
}

export interface PaperActions {
  jump: (place: Place) => void
  toggle: (answerId: string) => void
  startMove: (noteId: string) => void
  putHere: (block: number) => void
  check: (note: Note) => void
  oppose: (note: Note) => void
  ask: (note: Note) => void
  answer: (note: Note) => void
  setAside: (note: Note) => void
  read: (id: string) => void
  go: (ref: string) => void
}
/** Cui's question being asked about one note: ``why`` "" = thinking, a reason = none came, null = it is there. */
export type Asking = { note: string; why: string | null } | null
/** The quotes a question may rest on. */
export const quotesOf = (note: Note) => pair([...(note.check?.spans.flatMap((s) => s.papers) ?? []), ...(note.against?.papers ?? [])]).map((p) => p.quote)

/** Cui's questions about one note and the user's answers; a new one only when asked for. */
function Asked({ note, asking, actions }: { note: Note; asking: Asking; actions: PaperActions }) {
  const answered = note.probes.filter((p) => p.answer), now = pending(note), mine = asking?.note === note.id
  const button = (text: string, run: () => void) => <button type="button" onClick={run}>{text}</button>
  return <div className="fl-asked" aria-live="polite">
    {answered.length > 1 && <details><summary>前面答过 {answered.length - 1} 个</summary>{answered.slice(0, -1).map((p) => <div key={p.id}><p>{p.question}</p><p className="fl-mine">{p.answer}</p></div>)}</details>}
    {answered.length > 0 && <div><p>{answered.at(-1)!.question}</p><p className="fl-mine">{answered.at(-1)!.answer}</p></div>}
    {now ? <p className="fl-now">{now.question}{mine ? button("先放着", () => actions.setAside(note)) : button("回答", () => actions.answer(note))}</p>
      : mine && asking.why === "" ? <p className="fl-waiting">我在想一个问题…</p> : mine && asking.why && <p>{asking.why}</p>}
    <div className="fl-meta">
      {note.check && !note.check.skipped && !note.against && button("有人反对吗", () => actions.oppose(note))}
      {!now && !(mine && asking.why === "") && quotesOf(note).length > 0 && button("问我一个问题", () => actions.ask(note))}
    </div>
  </div>
}

export function NoteView({ note, moving, checking, asking, actions }: { note: Note; moving: boolean; checking: Record<string, string>; asking: Asking; actions: PaperActions }) {
  const key = checkKey(note)
  return <div className="fl-note up" id={`item-${note.id}`}>
    <p className="fl-mine"><span className="fl-hidden">你写的：</span><Sentence note={note} /></p>
    {note.history.length > 0 && <details><summary>改过 {note.history.length} 次</summary>{note.history.map((old, i) => <p key={i} className="fl-mine fl-old">{old.text}</p>)}</details>}
    {!note.anchor && !moving && <div className="fl-meta"><span>随手记的一句，没挂在哪篇论文上</span></div>}
    {note.anchor && (note.guessed || note.lost) && !moving && <div className="fl-meta"><span>{note.lost ? "换成全文后，没找到原来那句" : note.anchor.quote ? "位置是我猜的" : "先放在这段旁边"}</span><button type="button" onClick={() => actions.startMove(note.id)}>挪到别处</button></div>}
    <CheckView check={note.check} busy={checking[key]} onAgain={() => actions.check(note)} onRead={actions.read} />
    <AgainstView note={note} busy={checking[`against:${key}`]} onAgain={() => actions.oppose(note)} onRead={actions.read} />
    {!moving && <Asked note={note} asking={asking} actions={actions} />}
  </div>
}

function AnswerView({ a, open, abstract, actions }: { a: Answer; open: boolean; abstract: boolean; actions: PaperActions }) {
  const note = a.quote ? null : a.about === "term" ? (a.quote_status === "absent" ? "原文没写，这是我的解释" : "没在原文里核对到定义，这是我的解释") : "没在原文里核对到依据，这是我的解释"
  return <section className="fl-answer up" id={`item-${a.id}`} aria-label={`Cui 的回答：${a.term || a.question}`}>
    <div className="fl-meta">{a.term || `你问：${a.question}`}</div>
    {open && <>
      {a.quote && <figure><figcaption>{a.about === "term" ? "原文是这样定义的" : "原文的依据"}</figcaption><blockquote>{a.quote.quote}</blockquote><button type="button" onClick={() => actions.jump(a.quote!)}>看原处</button></figure>}
      {note && <div className="fl-meta">{note}</div>}
      <p>{a.explanation}</p>
      {a.usage && <p>{a.usage}{a.usage_quote && <button type="button" onClick={() => actions.jump(a.usage_quote!)}>看依据</button>}</p>}
      {a.uses.length > 0 && <p>{abstract ? "摘要里" : "这里的原文"}用到 {a.uses.length} 处，都标成了蓝底。</p>}
      {a.partial && <p>论文太长，我只看了前面一部分。</p>}
    </>}
    <button type="button" aria-expanded={open} onClick={() => actions.toggle(a.id)}>{open ? "收起" : "展开"}</button>
  </section>
}

export const checkKey = (n: { id: string; text: string }) => `${n.id}:${n.text}`

/** The paper on the left, the user's words and Cui's answers beside the passage they belong to. */
export const Paper = memo(function Paper({ thing, collapsed, checking, asking, here, moving, actions, banner }: {
  thing: Thing; collapsed: string[]; checking: Record<string, string>; asking: Asking; here: Place | null; moving: string | null; actions: PaperActions; banner: ReactNode
}) {
  const { thread } = thing, paper = thing.paper!
  const loose = thread.notes.filter((n) => !n.anchor), others = thing.papers.filter((p) => p.ref !== paper.ref), found = thing.searches.reduce((n, s) => n + s.papers.length, 0)
  const marks: Mark[] = [
    ...thread.notes.flatMap((n) => (n.anchor ? [{ ...n.anchor, look: "note" as const }] : [])),
    ...thread.answers.filter((a) => !collapsed.includes(a.id)).flatMap((a) => a.uses.map(([block, start, end]) => ({ block, start, end, look: "term" as const }))),
    ...(here ? [{ ...here, look: "here" as const }] : []),
  ]
  return <article className={moving ? "fl-paper fl-moving" : "fl-paper"}>
    <header>
      {(others.length > 0 || thing.searches.length > 0) && <nav className="fl-meta fl-also" aria-label="这件事里的论文"><span>这件事里还有</span>
        {others.map((p) => <button key={p.ref} type="button" title={p.title} onClick={() => actions.go(p.ref)}>{p.cite}</button>)}
        {thing.searches.length > 0 && <button type="button" onClick={() => actions.go("")}>{found ? `找到的 ${found} 篇` : "找论文的那一页"}</button>}</nav>}
      <div className="fl-meta">{paper.byline}</div>
      <h1 lang={/[一-鿿]/.test(paper.title) ? undefined : "en"}>{paper.title}</h1>
      <div className="fl-meta">
        {paper.url && paper.scope === "full" && <a href={paper.url} target="_blank" rel="noreferrer">打开原文</a>}
        {paper.has_pdf && <a href={pdfUrl(paper.id)} target="_blank" rel="noreferrer">打开原 PDF</a>}
      </div>
      {banner}
    </header>
    {loose.length > 0 && <div className="fl-line"><aside>{loose.map((n) => <NoteView key={n.id} note={n} moving={moving === n.id} checking={checking} asking={asking} actions={actions} />)}</aside></div>}
    {paper.blocks.map((block, i) => {
      const notes = thread.notes.filter((n) => n.anchor?.block === i), answers = thread.answers.filter((a) => a.anchor.block === i)
      return <div key={i} className={`fl-line fl-line-${block.kind}`} data-block={i}>
        {(notes.length > 0 || answers.length > 0) && <aside>
          {notes.map((n) => <NoteView key={n.id} note={n} moving={moving === n.id} checking={checking} asking={asking} actions={actions} />)}
          {answers.map((a) => <AnswerView key={a.id} a={a} open={!collapsed.includes(a.id)} abstract={paper.scope === "abstract"} actions={actions} />)}
        </aside>}
        <div className="fl-text" lang={/[一-鿿]/.test(block.text) ? undefined : "en"}><BlockView block={block} marks={marks.filter((m) => m.block === i)} url={paper.url} /></div>
        {moving && block.kind !== "h" && block.kind !== "gap" && <button type="button" className="fl-put" onClick={() => actions.putHere(i)}>放到这段</button>}
      </div>
    })}
  </article>
})
