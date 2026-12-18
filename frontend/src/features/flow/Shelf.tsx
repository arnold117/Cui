import { NoteView, type PaperActions } from "./Paper"
import type { Found, Search, Thing } from "./api"

const FULL = { yes: "能读全文", no: "只有摘要", unknown: "不一定能读到全文" }
const reasons = (s: Search) => [...new Set(s.failures.map((f) => f.reason))].join("、")
const zh = (s: string) => (/[一-鿿]/.test(s) ? undefined : "en")

function Row({ at, title, byline, children, onOpen }: { at: number; title: string; byline: string; children: React.ReactNode; onOpen: () => void }) {
  return <li data-block={at} className="up">
    <div><h3 lang={zh(title)}><button type="button" onClick={onOpen}>{title}</button></h3><div className="fl-meta">{byline}</div></div>
    <div className="fl-why">{children}</div>
  </li>
}

function Offer({ p, at, actions }: { p: Found; at: number; actions: PaperActions }) {
  return <Row at={at} title={p.title} byline={p.byline} onOpen={() => (p.opened ? actions.go(p.opened) : actions.read(p.open_with))}>
    {p.did ? <p>{p.did}。{p.note_text && <>和你写的<span className="fl-mine">「{p.note_text.trim()}」</span>有关。</>}</p> : <p>{p.quote ? "我没写成一句靠得住的话，直接看原句。" : "我没能从摘要里找到一句说清它做了什么的话，点开自己看。"}</p>}
    {p.quote && <details open={!p.did}><summary>这句话的依据</summary><blockquote lang={zh(p.quote)}>{p.quote}</blockquote><p className="fl-src">{p.seen === "abstract" ? "摘要里的原句" : "只看了网页上的一部分正文"} · <a href={p.url} target="_blank" rel="noreferrer">打开原文</a></p></details>}
    {(p.opened || FULL[p.full]) && <p className="fl-src">{p.opened ? "在这里打开过" : FULL[p.full]}</p>}
  </Row>
}

/** How a search stands. Not done, failed, and nothing there are three different things. ``busy``: "" = running, else why it stopped. */
function State({ s, busy, onAgain }: { s: Search; busy?: string; onAgain: () => void }) {
  const again = <button type="button" onClick={onAgain}>再试一次</button>, n = s.papers.length
  const tried = s.queries.map((q) => `「${q}」`).join("")
  if (busy) return <p role="status">没找成：{busy} {again}</p>
  if (s.pending || busy === "") return <p role="status" className="fl-waiting">{n ? "正在再找几篇…" : "正在找，大约要十秒…"}</p>
  if (s.failures.length && s.short) return <p role="status">{n ? "没找全" : "没找成"}（{reasons(s)}），{n ? "可能还有" : "不能当作没有论文"}。{again}</p>
  if (!s.short) return null
  return <p role="status">{n ? "再没找到新的了。" : "没有找到讲这个、又能查清题目和作者的论文。"}搜的是{tried}。换个说法再让我找，也许还有。</p>
}

/** 找到的论文, three at a time, and the other papers of this thing. */
export function Shelf({ thing, checking, actions, onAgain }: { thing: Thing; checking: Record<string, string>; actions: PaperActions; onAgain: (searchId: string) => void }) {
  let at = 0
  const offered = new Set(thing.searches.flatMap((s) => s.papers.map((p) => p.opened)))
  const others = thing.papers.filter((p) => !offered.has(p.ref))
  return <div className="fl-shelf">
    {[...thing.searches].reverse().map((s, i) => <section key={s.id} aria-label={`找「${s.topic}」`}>
      <h2 className={i ? "fl-mine fl-earlier" : "fl-mine"}>{s.topic}</h2>
      <ol>{s.papers.map((p) => <Offer key={p.key} p={p} at={at++} actions={actions} />)}</ol>
      <State s={s} busy={checking[`find:${s.id}`]} onAgain={() => onAgain(s.id)} />
    </section>)}
    {others.length > 0 && <section aria-label="这件事里的论文">
      {thing.searches.length > 0 && <div className="fl-meta">另外打开过的</div>}
      <ol>{others.map((p) => <Row key={p.ref} at={at++} title={p.title} byline={p.byline} onOpen={() => actions.go(p.ref)}>{null}</Row>)}</ol>
    </section>}
    {thing.thread.notes.length > 0 && <section aria-label="随手记的话" className="fl-loose">
      {thing.thread.notes.map((n) => <NoteView key={n.id} note={n} moving={false} checking={checking} asking={null} actions={actions} />)}
    </section>}
  </div>
}
