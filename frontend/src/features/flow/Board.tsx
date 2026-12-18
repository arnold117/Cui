import { useCallback, useEffect, useRef, useState, type ReactNode } from "react"
import { flowApi, type Board, type Row, type Sentence, type Thread } from "./api"
import { isDone, RED_SAID, redHalves, Sentence as Said, verdict, type Card } from "./Check"
import { clip, why } from "./Hand"
import type { Screen } from "./local"
import { checkKey } from "./Paper"

export const ROWS: { row: Row; name: string; missing: string; ask: string }[] = [
  { row: "background", name: "背景", missing: "还空着：别人已经做出了什么，你还没写过。", ask: "别人已经做出了什么？" },
  { row: "question", name: "问题", missing: "还空着：你想弄清什么，还没写成一句。", ask: "你想弄清什么？" },
  { row: "open", name: "还没查清的", missing: "还空着：哪里还说不准，你还没写过。", ask: "哪里还说不准？" },
  { row: "plan", name: "我要做的", missing: "还空着，等你写：你打算怎么做。", ask: "你打算怎么做？" },
]
type Looking = Partial<Record<"pairs" | "rows", string>> // "" = running, else why it did not run

/** The user's sentences of one thing, kept fresh while the outline is up. */
export function useBoard(workspaceId: string, screen: Screen | null, thread: Thread | undefined) {
  const [board, setBoard] = useState<Board>()
  const [failure, setFailure] = useState("")
  const [looking, setLooking] = useState<Looking>({})
  const turn = useRef(0)
  const take = useCallback(async (work: Promise<Board>) => { // the last one asked for wins
    const mine = ++turn.current, b = await work
    if (mine === turn.current) { setBoard(b); setFailure("") }
    return b
  }, [])
  const load = useCallback(() => take(flowApi.board(workspaceId)).then(() => {}, (e) => setFailure(why(e))), [take, workspaceId])
  useEffect(() => { if (screen) void load() }, [screen, thread, load])

  const look = useCallback(async (what: "pairs" | "rows") => {
    setLooking((l) => ({ ...l, [what]: "" }))
    try { await flowApi.look(workspaceId, what); await load(); setLooking(({ [what]: _, ...rest }) => rest) } catch (e) { setLooking((l) => ({ ...l, [what]: why(e) })) }
  }, [workspaceId, load])
  useEffect(() => { // what changed since the last look: which two sentences may be one thing, and which row each goes in
    if (screen && board) for (const what of ["rows", "pairs"] as const) if (board[what === "rows" ? "sort_due" : "guess_due"] && looking[what] === undefined) void look(what)
  }, [screen, board, looking, look])

  const asked = useRef(new Set<string>())
  useEffect(() => { // sentences beside another paper, left unchecked when that page closed; the ones in `thread` are looked up by the page
    if (!screen) return
    const here = new Set(thread?.notes.map(checkKey))
    for (const s of board?.sentences ?? []) if (!s.check && !here.has(checkKey(s)) && !asked.current.has(checkKey(s))) {
      asked.current.add(checkKey(s)); flowApi.check(workspaceId, s.id, false, s.paper?.ref ?? "").then(load, () => {})
    }
  }, [screen, board, thread, workspaceId, load])
  return { board, failure, looking, look, load, take }
}

export interface BoardActions {
  pair: (a: string, b: string) => void
  drop: () => void
  dismiss: (a: string, b: string) => void
  look: (what: "pairs" | "rows") => void
  load: () => void
  go: (ref: string) => void
  place: (id: string, row: Row | null, before: string | null) => void
  write: (row: Row) => void
  copy: () => void
}

function Sheet({ name, label, failure, ready, onAgain, children }: { name: string; label: string; failure: string; ready: boolean; onAgain: () => void; children: ReactNode }) {
  const self = useRef<HTMLElement>(null)
  useEffect(() => { if (document.activeElement?.id !== "fl-say") self.current?.focus({ preventScroll: true }) }, [])
  return <section className={`fl-sheet ${name}`} ref={self} tabIndex={-1} aria-label={label}><div>
    {failure && <p role="alert">没打开：{failure} <button type="button" onClick={onAgain}>再试一次</button></p>}
    {!ready && !failure && <p role="status">正在打开…</p>}
    {children}
  </div></section>
}

// ---------- the outline ----------

const address = (p: Card) => (p.doi ? `https://doi.org/${p.doi.replace(/^https?:\/\/(dx\.)?doi\.org\//i, "")}` : p.url)
/** Papers a check or 「有人反对吗」 found for this wording: those that agree (the one it is written beside is named anyway) and those whose result differs. */
export function found(s: Sentence) {
  const all = [...(s.check?.spans.flatMap((x) => x.papers) ?? []), ...(s.against?.papers ?? [])]
  const pick = (relation: Card["relation"]) => [...new Map(all.filter((p) => p.relation === relation).map((p) => [address(p).toLowerCase(), p])).values()]
  return { same: pick("done_same").filter((p) => !p.this_paper), differs: pick("done_opposite") }
}
const tied = (board: Board, id: string) => board.links.filter((l) => l.a === id || l.b === id).map((l) => ({ words: l.text.trim(), other: board.sentences.find((s) => s.id === (l.a === id ? l.b : l.a))!.text.trim() }))
const told = (s: Sentence) => verdict(s.check!).replace("你在读的这篇", "这篇")
const NO_NAME = "一篇没认出作者的论文"

/** The outline as text that reads the same plain or as Markdown. Only what is in the data: the user's sentences and where they came from. */
export function outlineText(board: Board, topic: string | null): string {
  const paper = (p: Card) => (p.identified ? `${p.cite}，《${p.title}》，${address(p)}` : `${NO_NAME}：${address(p)}`) + (p.relation === "done_opposite" && p.diff ? `（只是相近，差在：${p.diff}）` : "")
  const entry = (id: string, i: number) => {
    const s = board.sentences.find((x) => x.id === id)!, { same, differs } = found(s)
    return [`${i + 1}. ${s.text.trim()}`,
      s.paper && `写在这篇旁边：${s.paper.cite}，《${s.paper.title}》${s.paper.url ? `，${s.paper.url}` : ""}`,
      s.anchor?.quote && `挂着的原文：“${s.anchor.quote}”`,
      s.check && !s.check.skipped && told(s),
      ...same.map((p) => `有人做过：${paper(p)}`),
      ...differs.map((p) => `结果不一样的：${paper(p)}`),
      ...tied(board, id).map((t) => `和「${t.other}」连着，线上写的是：${t.words}`),
    ].filter(Boolean).join("\n   - ")
  }
  return [`# 开题提纲${topic ? `：${topic}` : ""}`, "有没有人做过，都只是快速查了一遍。", ...ROWS.map(({ row, name }) => `## ${name}\n\n${board.rows[row].map(entry).join("\n") || "（还空着）"}`)].join("\n\n") + "\n"
}

function From({ s, board, actions }: { s: Sentence; board: Board; actions: BoardActions }) {
  const { same, differs } = found(s)
  const list = (papers: Card[]) => papers.map((p, i) => <span key={i}>{i > 0 && "、"}<a href={address(p)} target="_blank" rel="noreferrer" title={p.title}>{p.identified ? p.cite : NO_NAME}</a>{p.relation === "done_opposite" && p.diff && `（只是相近，差在：${p.diff}）`}</span>)
  return <div className="fl-from">
    <p>{s.paper ? <>写在 <button type="button" onClick={() => actions.go(s.paper!.ref)}>{s.paper.cite}</button> 旁边</> : "随手记的，没挂在哪篇论文上"}</p>
    {s.anchor?.quote && <blockquote lang={/[一-鿿]/.test(s.anchor.quote) ? undefined : "en"}>{clip(s.anchor.quote, 220)}</blockquote>}
    <p>{!s.check ? "还没查完有没有人做过" : `${told(s)}。`}</p>
    {same.length > 0 && <p>有人做过：{list(same)}</p>}
    {differs.length > 0 && <p><b>结果不一样的</b>：{list(differs)}</p>}
    {tied(board, s.id).map((t, i) => <p key={i}>和「{clip(t.other, 24)}」连着：<span className="fl-mine">{t.words}</span></p>)}
  </div>
}

/** Cui's one guess at a time: two sentences that may be one thing, with a dashed line between them for the user's words. */
function Guess({ board, chosen, actions }: { board: Board; chosen: string[]; actions: BoardActions }) {
  const g = board.guesses[0]
  if (!g) return null
  const on = chosen.includes(g.a) && chosen.includes(g.b), said = (id: string) => board.sentences.find((s) => s.id === id)!.text.trim()
  const button = (text: string, run: () => void) => <button type="button" onClick={run}>{text}</button>
  return <div className={on ? "fl-pair fl-on" : "fl-pair"} role="group" aria-label="我猜的一条线">
    <p className="fl-mine">{said(g.a)}</p>
    <div className="fl-tie"><p>{on ? "线上的字由你来写" : "这两句是一回事吗？"}</p><hr />
      <div>{on ? button("不连了", actions.drop) : button("写线上的字", () => actions.pair(g.a, g.b))}{button("不是一回事", () => actions.dismiss(g.a, g.b))}</div></div>
    <p className="fl-mine">{said(g.b)}</p>
  </div>
}

export function Outline({ board, failure, looking, target, copied, chosen, actions }: { board?: Board; failure: string; looking: Looking; target: Row | null; copied: string | null; chosen: string[]; actions: BoardActions }) {
  const [moving, setMoving] = useState<string | null>(null)
  const moved = useRef<string | null>(null), text = useRef<HTMLTextAreaElement>(null)
  useEffect(() => { if (moved.current) document.getElementById(`move-${moved.current}`)?.focus(); moved.current = null }, [board]) // it may now stand in another row
  useEffect(() => { if (copied) { text.current?.focus(); text.current?.select() } }, [copied])
  const sorting = looking.rows === ""
  const entry = (id: string, row: Row | null, ids: string[], i: number) => {
    const s = board!.sentences.find((x) => x.id === id)!
    const put = (label: string, to: Row | null, before: string | null, off = false) => <button type="button" disabled={off} onClick={() => { moved.current = id; if (to !== row) setMoving(null); actions.place(id, to, before) }}>{label}</button>
    return <li key={id}>
      <div><p className="fl-mine">{s.text.trim()}</p>
        <div className="fl-move"><button type="button" id={`move-${id}`} aria-expanded={moving === id} onClick={() => setMoving(moving === id ? null : id)}>挪动</button>
          {moving === id && <>{row && ids.length > 1 && <>{put("往上", row, ids[i - 1], i === 0)}{put("往下", row, ids[i + 2] ?? null, i === ids.length - 1)}</>}
            {ROWS.filter((r) => r.row !== row).map((r) => <span key={r.row}>{put(`放到「${r.name}」`, r.row, null)}</span>)}{row && put("先不放", null, null)}</>}</div></div>
      <From s={s} board={board!} actions={actions} />
    </li>
  }
  return <Sheet name="fl-outline" label="开题提纲" failure={failure} ready={!!board} onAgain={actions.load}>
    {board && <>
      <header><h1>开题提纲</h1>{ROWS.some((r) => board.rows[r.row].length) && <button type="button" onClick={actions.copy}>复制成文字</button>}</header>
      {copied && <label>浏览器不让我复制。文字在这里，已经选中，自己复制一下。<textarea ref={text} readOnly rows={10} value={copied} /></label>}
      <Guess board={board} chosen={chosen} actions={actions} />
      {looking.pairs && <p role="status">没看成哪两句可能有关：{looking.pairs}<button type="button" onClick={() => actions.look("pairs")}>再试一次</button></p>}
      {looking.rows !== undefined && <p role="status">{sorting ? "正在排…" : <>没排成：{looking.rows}。你的话都在下面，可以自己挪。<button type="button" onClick={() => actions.look("rows")}>再试一次</button></>}</p>}
      {ROWS.map(({ row, name, missing }) => <section key={row} aria-label={name}><h2>{name}</h2>
        {board.rows[row].length ? <ol>{board.rows[row].map((id, i, ids) => entry(id, row, ids, i))}</ol>
          : !sorting && <p>{missing}{target !== row && <button type="button" onClick={() => actions.write(row)}>写一句</button>}</p>}</section>)}
      {board.left.length > 0 && <section aria-label="还没放进去的" className="fl-left"><h2>还没放进去的</h2><ol>{board.left.map((id, i, ids) => entry(id, null, ids, i))}</ol></section>}
    </>}
  </Sheet>
}

// ---------- the end of a day ----------

/** 今天到这: what the user wrote in this thing today, from what is stored. */
export function today(board: Board, now = new Date()) {
  const mine = board.sentences.filter((s) => new Date(s.written).toDateString() === now.toDateString())
  const failed = (s: Sentence) => s.check?.spans.filter((x) => x.status === "search_failed").map((x) => x.text) ?? []
  return { mine, failed, done: mine.filter((s) => s.check?.spans.some(isDone)).length, red: mine.reduce((n, s) => n + redHalves(s.check).length, 0), open: mine.filter((s) => !s.check || failed(s).length).length }
}

/** Nothing is closed or deleted: this only says where things stand, and offers the way home. */
export function Ending({ board, failure, onAgain, onHome }: { board?: Board; failure: string; onAgain: () => void; onHome: () => void }) {
  const t = board && today(board), cites = (papers: Card[]) => papers.map((p) => (p.identified ? p.cite : NO_NAME)).join("、")
  return <Sheet name="fl-outline fl-end" label="今天到这" failure={failure} ready={!!board} onAgain={onAgain}>
    {t && <>
      <header><h1>今天到这</h1></header>
      <p>{t.mine.length ? `${[`今天在这件事里写了 ${t.mine.length} 句`, t.done && `${t.done} 句有人做过`, t.red && `${t.red} 处还红着，值得回来再看`, t.open && `${t.open} 句还没查完或没查成`].filter(Boolean).join("，")}。` : "今天在这件事里还没写过话。"}</p>
      {t.mine.length > 0 && <ol>{t.mine.map((s) => {
        const { same, differs } = found(s)
        return <li key={s.id}><div><p className="fl-mine"><Said note={s} /></p></div><div className="fl-from">
          {s.check?.spans.some(isDone) && <p>{same.length ? `有人做过：${cites(same)}` : "写在旁边的这篇里就有"}</p>}
          {differs.length > 0 && <p>结果不一样的：{cites(differs)}</p>}
          {redHalves(s.check).map((h) => <p key={h}>「{h.replace(/[，。；、,.;\s]+$/, "")}」{RED_SAID}</p>)}
          {!s.check ? <p>还没查完</p> : t.failed(s).map((h) => <p key={h}>「{h.replace(/[，。；、,.;\s]+$/, "")}」没查成</p>)}
        </div></li>
      })}</ol>}
      <p>什么都没删，下次从首页点回来，接着读。</p>
      <button type="button" className="fl-main" onClick={onHome}>回首页</button>
    </>}
  </Sheet>
}
