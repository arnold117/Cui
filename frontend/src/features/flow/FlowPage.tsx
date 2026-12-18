import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type DragEvent, type ReactNode } from "react"
import { useNavigation } from "../../router"
import { flowApi, newId, type Board, type Note, type Opened, type Place, type Red, type Row, type SayBody, type Search, type Thing } from "./api"
import { Bar, type Chip, type Ghost, type Message } from "./Bar"
import { Ending, Outline, outlineText, ROWS, useBoard, type BoardActions } from "./Board"
import { lastRef, pathTo, readLocal, saveLocal, spotKey, tired, use, type Screen } from "./local"
import { marked, pending, RED_SAID, redHalves, verdict } from "./Check"
import { clip, daysAgo, goTo as newsPath, reading, Roll, useHand, why, type Hand } from "./Hand"
import { checkKey, Paper, quotesOf, type Asking, type PaperActions } from "./Paper"
import { Shelf } from "./Shelf"
import "./flow.css"

/** 停下来多久没动，才把提问换成 Cui 的看法 */
export const IDLE_MS = 20_000
const WHOLE_ID = /^(https?:\/\/\S+|(doi:\s*)?10\.\d{4,9}\/\S+|PMC\d+|pmid[:：\s]*\d+|arxiv[:：]\S+)$/i
/** Taken literally, anywhere in /flow. */
const HAND = /^\s*手上(的事)?\s*[。.？?！!]*\s*$/, END = /^\s*今天(就)?到这(里|儿)?吧?\s*[。.！!]*\s*$/, NEW = /^\s*新开一件(事)?\s*[:：]\s*\S/
const MORE = /^\s*(再|多)来/, COPY = /^\s*复制(成文字|提纲)?[。.！!]*\s*$/, NOT_ONE = /^\s*不是(一回事)?[。.！!]*\s*$/, LATER = /^\s*(先放着|不连了)[。.！!]*\s*$/
const ONE = "这两句是一回事吗？线上的字由你来写。"
/** Words that may have been meant as a search */
const PICK = "点哪篇，就读哪篇。"
const MAYBE_FIND = /找|搜|论文|文献|文章/

/** Refused (422) = the reason is the whole story; anything else can be tried again. */
const failed = (e: unknown, what: string, again: () => void, more: Chip[] = []): Message =>
  (e as { status?: number }).status === 422 ? { text: why(e), chips: more } : { text: what + why(e), chips: [{ label: "再试一次", run: again }, ...more] }
const placeKey = (p: Place) => `${p.block}:${p.start}:${p.end}`
/** A grey command, unless the user has run it three times already. */
const cmd = (text: string): Ghost | null => (tired(text) ? null : { kind: "do", text })
const READ: Ghost = { kind: "ask", text: "哪句你信不过，或者看不懂？" }
/** Header, page body, drop target and the hidden file picker, shared by the home and the reading page. */
function Frame({ hand, here, place, top, right, children, bar, onFile, picker }: { hand: Hand; here?: string; place?: string; top?: ReactNode; right?: ReactNode; bar?: ReactNode; children: ReactNode; onFile: (f: File) => void; picker: React.RefObject<HTMLInputElement | null> }) {
  const { navigate } = useNavigation()
  const [over, setOver] = useState(false)
  const home = (e: React.MouseEvent) => { if (!e.metaKey && !e.ctrlKey) { e.preventDefault(); navigate("/flow") } }
  const drop = (e: DragEvent) => { e.preventDefault(); setOver(false); const f = e.dataTransfer.files[0]; if (f) onFile(f) }
  return <div className="fl" lang="zh-CN" onDragOver={(e) => { e.preventDefault(); setOver(true) }} onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setOver(false) }} onDrop={drop}>
    <header className="fl-top">
      <a href="/flow" aria-label="淬，回到首页" onClick={home}>淬</a>
      {here && <a href="/flow" className="fl-home-link" onClick={home}>回首页</a>}
      {!!hand.things?.length && <button type="button" className="fl-hand" aria-expanded={hand.open} onClick={() => hand.setOpen(!hand.open)}>手上 {hand.things.length} 件</button>}
      {top}<span>{place}</span>{right}
    </header>
    <div className="fl-body">
      {children}
      {hand.open && <Roll hand={hand} here={here} />}
    </div>
    {bar}
    <input ref={picker} type="file" accept="application/pdf,.pdf" hidden aria-label="选一个 PDF" onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) onFile(f) }} />
    {over && <div className="fl-drop">松开，我来打开这个 PDF</div>}
  </div>
}

/** False once another screen is up: a late reply must not speak or move things there. */
function useAlive() {
  const alive = useRef(true)
  useLayoutEffect(() => { alive.current = true; return () => { alive.current = false } }, [])
  return alive
}

/** Open a paper by identifier or PDF; failures come back as a message with a retry. */
function useOpen(hand: Hand, say: (m: Message) => void, opened: (r: Opened) => void, workspace?: string, front?: () => string) {
  const busy = useRef(false), alive = useAlive()
  const [opening, setOpening] = useState(false)
  const picker = useRef<HTMLInputElement>(null)
  const pick: Chip = { label: "选一个 PDF", run: () => picker.current?.click() }
  const go = async (wait: string, work: () => Promise<Opened>) => {
    if (busy.current) return
    busy.current = true; setOpening(true); say({ text: wait })
    try {
      const r = await work()
      if (alive.current) opened(r); else hand.tell({ workspace: r.workspace_id, ref: r.paper ?? "", text: r.paper ? "刚才要的那篇论文打开了。" : "刚才的主题开好了一件。" })
    } catch (e) {
      if (alive.current) say(failed(e, "", () => void go(wait, work), [pick])); else if (workspace) hand.tell({ workspace, ref: front?.() ?? "", text: `刚才要的那篇论文没打开：${why(e)}` })
    } finally { busy.current = false; setOpening(false) }
  }
  return {
    opening, picker, pick,
    /** A DOI or the like goes into this thing; a topic, or 「新开一件：」, begins another. */
    openText: (text: string, as?: "find") => go(/\d{4}/.test(text) ? "正在找这篇的全文…" : "", () => flowApi.open(text, NEW.test(text) ? undefined : workspace, as)),
    openFile: (file: File) => /\.pdf$/i.test(file.name) || file.type === "application/pdf" ? go(`正在读《${clip(file.name, 40)}》…`, () => flowApi.upload(file, workspace, front?.())) : say({ text: `「${clip(file.name, 40)}」不是 PDF，打不开。`, chips: [pick] }),
  }
}

function Home({ hand }: { hand: Hand }) {
  const { navigate } = useNavigation()
  const last = hand.things?.[0]
  const [draft, setDraft] = useState(() => readLocal("home").draft)
  const [message, setMessage] = useState<Message | null>(null)
  const write = (t: string) => { setDraft(t); saveLocal("home", { draft: t }) }
  const { openText, openFile, picker, pick, opening } = useOpen(hand, setMessage, (r) => {
    write("")
    if (r.other) put(r, draft); else navigate(pathTo(r.workspace_id, r.paper ?? ""))
  })
  /** The line named one of the things in hand, and was put there instead of being searched for. */
  const put = (r: Opened, line: string) => {
    const undo = (then: () => void) => async () => { try { await flowApi.undo(r.workspace_id, r.step_id!, true, ""); hand.refresh(); then() } catch (e) { setMessage(failed(e, "没撤成：", () => void undo(then)())) } }
    hand.refresh(); hand.follow(r.workspace_id, r.other!.note_id)
    setMessage({ text: `这句放到「${r.other!.name}」那件下面了。`, chips: [
      { label: "撤回", run: () => void undo(() => { write(line); setMessage({ text: "从那件里拿回来了，原话在下面。" }) })() },
      { label: "去看看", run: () => navigate(pathTo(r.workspace_id, "")) },
      { label: "我是要找论文", run: () => void undo(() => void openText(line, "find"))() }] })
  }
  const resume = () => last && navigate(pathTo(last.workspace_id, lastRef(last)))
  /** Back to the very place: the reading spot of that paper is set to the sentence's passage first. */
  const back = (r: Red) => { saveLocal(spotKey(r.workspace_id, r.ref), { block: r.block, delta: 0 }); navigate(pathTo(r.workspace_id, r.ref)) }
  const reds = hand.red.filter((r) => !(r.workspace_id === last?.workspace_id && r.text === last.note?.text)) // that one is the big sentence below
  const size = (last?.note?.text.length ?? 0) > 90 ? "fl-long" : (last?.note?.text.length ?? 0) > 36 ? "fl-mid" : ""
  const shown = hand.failure && !hand.things ? { text: hand.failure, chips: [{ label: "再试一次", run: hand.refresh }] } : message
  return <Frame hand={hand} onFile={openFile} picker={picker} bar={
    <Bar draft={draft} autoFocus ghost={(last && cmd(reading(last) ? "接着读" : "接着挑论文")) ?? { kind: "plain", text: "想读什么，直接说" }}
      message={shown ?? { text: "说一个主题，我去找论文。也可以贴 DOI，或者把 PDF 拖进来。", chips: [pick] }}
      news={hand.news && { text: hand.news.text, go: () => navigate(newsPath(hand.news!)), drop: hand.heard }}
      onDraft={write} onEmpty={(text) => setMessage({ text })}
      onSend={(text, typed) => {
        if (!typed || (last && /^接着(读|挑论文)$/.test(text.trim()))) resume()
        else if (HAND.test(text)) { write(""); hand.setOpen(true) }
        else if (!opening) void openText(text)
      }} />}>
    <main className="fl-stage fl-home">
      {reds.length > 0 && <section className="fl-red" aria-label="上次留红的"><div>上次留红的</div>
        <ul>{reds.map((r, i) => <li key={i}><button type="button" onClick={() => back(r)}><span className="fl-mine">{marked(r.text.trim(), r.halves)}</span>
          <small>{r.cite ? `写在 ${r.cite} 旁边` : "随手记的"}。画线的部分{RED_SAID}</small></button></li>)}</ul></section>}
      {last?.note && <>
        <div>你{daysAgo(last.note.at)}停在这句</div>
        <h1 className={`fl-mine ${size}`}>{marked(last.note.text, redHalves(last.check))}</h1>
        <p>{last.note.cite ? `读 ${last.note.cite} 时写的${last.note.quote && `，挂在原文 “${clip(last.note.quote, 90)}” 那句上`}` : "随手记的一句"}</p>
      </>}
      {last && !last.note && last.paper && <><div>你{daysAgo(last.at)}打开了这篇，还没写过话</div><h1 className="fl-title" lang={/[一-鿿]/.test(last.paper.title) ? undefined : "en"}>{last.paper.title}</h1></>}
      {last && !last.note && !last.paper && <><div>你{daysAgo(last.at)}想找这个主题的论文，还没打开过哪篇</div><h1 className="fl-mine fl-mid">{last.topic}</h1></>}
    </main>
  </Frame>
}

/** Where a DOM position is in the paper text; null outside it. */
function spot(node: Node, offset: number) {
  const el = (node instanceof Element ? node : node.parentElement)?.closest<HTMLElement>("[data-offset]")
  const block = el?.closest<HTMLElement>("[data-block]")
  if (!el || !block) return null
  const r = document.createRange()
  r.selectNodeContents(el); r.setEnd(node, offset)
  return { block: Number(block.dataset.block), at: Number(el.dataset.offset) + r.toString().length }
}

type Picked = Place & { text: string }
/** A few words = something to ask about; longer = a statement to have a view on. */
const asWord = (p: Picked | null) => (p && p.text.length <= 60 && p.text.split(/\s+/).length <= 6 && !/[.。!?！？;；]/.test(p.text) ? p.text : null)

/** One thing: the paper in front, or the list of its papers when `wanted` is "". */
function Reading({ workspaceId, wanted: asRef, hand }: { workspaceId: string; wanted: string | undefined; hand: Hand }) {
  const { navigate } = useNavigation()
  const spotAt = spotKey(workspaceId, asRef)
  const saved = useMemo(() => ({ ...readLocal(spotAt), draft: readLocal(workspaceId).draft }), [spotAt, workspaceId])
  const [thing, setThing] = useState<Thing>()
  const [failure, setFailure] = useState("")
  const [draft, setDraftState] = useState(saved.draft)
  const { message, setMessage: sayAnyway, carry, tell, checked, follow } = hand
  const alive = useAlive()
  const setMessage = useCallback<typeof sayAnyway>((m) => { if (alive.current) sayAnyway(m) }, [alive, sayAnyway])
  useLayoutEffect(() => { if (carry.current !== spotAt) setMessage({ text: "" }) }, [carry, setMessage, spotAt])
  const front = useRef(asRef)
  if (thing) front.current = thing.paper?.ref ?? ""
  const [waiting, setWaiting] = useState<{ id: string; text: string }[]>([])
  const [picked, setPicked] = useState<Picked | null>(null)
  const [focus, setFocus] = useState<{ place: Place; after: "answer" | "note" } | null>(null) // what was last talked about
  const [view, setView] = useState<{ key: string; text: string } | null>(null) // Cui's own view; key = a place in the paper or "probe:" + question
  const [moving, setMoving] = useState<string | null>(null)
  const [here, setHere] = useState<Place | null>(null)
  const [collapsed, setCollapsed] = useState(saved.collapsed)
  const [reveal, setReveal] = useState<string | null>(null)
  const [asking, setAsking] = useState<Asking>(null)
  const askedNote = asking && thing?.thread.notes.find((n) => n.id === asking.note)
  const question = askedNote ? pending(askedNote) : undefined // what is typed now answers it
  const [screen, setScreenState] = useState(saved.screen === "outline" ? saved.screen : null) // lies on top of the paper
  const setScreen = useCallback((s: Screen | null) => { setScreenState(s); saveLocal(spotAt, { screen: s }) }, [spotAt])
  const { board, failure: boardFailure, looking, look: lookAtBoard, load: loadBoard, take } = useBoard(workspaceId, screen, thing?.thread)
  const [end, setEnd] = useState<{ board?: Board; failure: string } | null>(null) // 今天到这, on top of everything
  const [chosen, setChosen] = useState<string[]>([]) // the two sentences of Cui's guess, while the user writes the line between them
  const [target, setTarget] = useState<Row | null>(null) // the row of the outline being written
  const [copied, setCopied] = useState<string | null>(null) // text the browser would not copy
  const stage = useRef<HTMLElement>(null)
  const draftNow = useRef(draft)
  const setDraft = useCallback((t: string) => { draftNow.current = t; setDraftState(t); saveLocal(workspaceId, { draft: t }) }, [workspaceId])

  const load = useCallback(() => { setFailure(""); flowApi.thing(workspaceId, front.current).then(setThing, (e) => setFailure(why(e))) }, [workspaceId])
  useEffect(load, [load])
  const showPaper = useCallback((ref: string) => { setMessage({ text: "" }); navigate(pathTo(workspaceId, ref)) }, [navigate, setMessage, workspaceId])
  const { openText, openFile, picker, pick, opening } = useOpen(hand, setMessage, (r) => {
    if (WHOLE_ID.test(draftNow.current.trim()) || NEW.test(draftNow.current)) setDraft("")
    hand.refresh()
    if (r.workspace_id === workspaceId && r.paper === front.current) { setMessage({ text: "打开了。" }); load() } else { setMessage({ text: "" }); navigate(pathTo(r.workspace_id, r.paper ?? "")) }
  }, workspaceId, () => front.current ?? "")

  // ---------- scroll place ----------
  const lines = () => [...(stage.current?.querySelectorAll<HTMLElement>("[data-block]") ?? [])]
  const topLine = () => {
    const top = stage.current!.getBoundingClientRect().top
    const el = lines().find((l) => l.getBoundingClientRect().bottom > top + 1)
    return el ? { block: Number(el.dataset.block), delta: Math.round(top - el.getBoundingClientRect().top) } : { block: 0, delta: 0 }
  }
  const goTo = (p: { block: number; delta: number }) => {
    const el = stage.current?.querySelector(`[data-block="${p.block}"]`)
    if (el) stage.current!.scrollTop += el.getBoundingClientRect().top - stage.current!.getBoundingClientRect().top + p.delta
  }
  const loaded = !!thing
  useLayoutEffect(() => {
    if (!loaded) return
    saveLocal(workspaceId, { at: front.current ?? "" }); carry.current = null
    const hello = (m: Message) => setMessage((now) => (now.text || now.chips ? now : m)) // what was carried here goes first
    if (screen) hello({ text: "停在上次的提纲。" })
    const offered = thing!.searches.at(-1)?.papers.length
    if (!thing!.paper) { if (saved.block > 0 || saved.delta > 0) goTo(saved); hello({ text: offered ? PICK : "" }) }
    else if (saved.block > 0 || saved.delta > 0) { goTo(saved); hello({ text: `停在上次读到的地方。${saved.draft ? "你没说完的半句也还在。" : ""}` }) }
    else hello({ text: "看不懂的词、你的看法，都直接说。" })
    if (saved.unsent && !draftNow.current && ![...thing!.thread.notes.map((n) => n.text), ...thing!.thread.answers.map((a) => a.question), ...thing!.thread.notes.flatMap((n) => n.probes.map((p) => p.answer))].includes(saved.unsent)) {
      setDraft(saved.unsent); setMessage({ text: "上次这句没来得及记下，还在这里。" })
    }
    saveLocal(spotAt, { unsent: "" })
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once per opened thing
  }, [loaded])
  useEffect(() => {
    const el = stage.current
    if (!el || !loaded) return
    let t = 0
    const save = () => { if (stage.current) saveLocal(spotAt, topLine()) }
    const onScroll = () => { t ||= window.setTimeout(() => { t = 0; save() }, 150) }
    el.addEventListener("scroll", onScroll, { passive: true }); window.addEventListener("pagehide", save)
    return () => { clearTimeout(t); el.removeEventListener("scroll", onScroll); window.removeEventListener("pagehide", save) }
  }, [loaded, spotAt])
  const visible = () => {
    const box = stage.current!.getBoundingClientRect(), mid = box.top + box.height / 2
    const on = lines().filter((l) => { const b = l.getBoundingClientRect(); return b.bottom > box.top && b.top < box.bottom })
    const nums = on.map((l) => Number(l.dataset.block))
    const text = on.filter((l) => l.classList.contains("fl-line-p"))
    const near = (text.length ? text : on).reduce<HTMLElement | null>((a, l) => { const d = (x: HTMLElement) => { const b = x.getBoundingClientRect(); return mid < b.top ? b.top - mid : mid > b.bottom ? mid - b.bottom : 0 }; return !a || d(l) < d(a) ? l : a }, null)
    return { first_visible: nums[0] ?? 0, last_visible: nums.at(-1) ?? 0, reading: Number(near?.dataset.block ?? 0) }
  }
  const smooth = (): ScrollBehavior => (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth")
  useEffect(() => { if (here) stage.current?.querySelector(".fl-m-here")?.scrollIntoView({ block: "center" }) }, [here])
  useEffect(() => { // a new note or answer below the fold comes into view, unless the user is already typing
    if (reveal && !draftNow.current) document.getElementById(`item-${reveal}`)?.scrollIntoView({ block: "nearest", behavior: smooth() })
  }, [reveal])

  // ---------- selecting text ----------
  const clearPick = useCallback(() => {
    setPicked(null); globalThis.CSS?.highlights?.delete("fl-picked")
    setMessage((m) => (m.about === "pick" ? { text: "" } : m))
  }, [])
  const moveTo = useCallback(async (noteId: string, place: Place) => {
    try {
      const r = await flowApi.move(workspaceId, noteId, place, front.current)
      setThing((t) => t && { ...t, thread: r.thread }); setMoving(null); clearPick(); setReveal(noteId)
      setMessage({ text: "挪过来了。", chips: undoChip(r.step_id!) })
    } catch (e) { setMessage(failed(e, "没挪成：", () => void moveTo(noteId, place))) }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- undoChip only closes over setters
  }, [workspaceId, clearPick])
  useEffect(() => {
    const blocks = thing?.paper?.blocks
    if (!blocks) return
    let down = false, t = 0
    const look = () => {
      const s = window.getSelection()
      if (down || !s?.rangeCount || !s.anchorNode || !stage.current?.contains(s.anchorNode)) return
      if (s.isCollapsed) return clearPick()
      const range = s.getRangeAt(0), a = spot(range.startContainer, range.startOffset), b = spot(range.endContainer, range.endOffset)
      if (!a) return
      const text = blocks[a.block].text, end = b?.block === a.block ? b.at : text.length
      const raw = text.slice(a.at, end), start = a.at + raw.length - raw.trimStart().length
      if (!raw.trim()) return
      const place = { block: a.block, start, end: start + raw.trim().length }
      if (moving) return void moveTo(moving, place)
      if (window.Highlight) CSS.highlights?.set("fl-picked", new Highlight(range.cloneRange()))
      const next = { ...place, text: raw.trim() }
      setPicked(next)
      setMessage({ about: "pick", text: `选中了“${clip(next.text, 60)}”`, chips: [...(asWord(next) ? [] : [{ label: "这句什么意思", run: () => sendNow.current("这句什么意思", false) }]), { label: "不选了", run: clearPick }] })
    }
    const later = () => { clearTimeout(t); t = window.setTimeout(look, 200) }
    const onDown = () => { down = true }, onUp = () => { down = false; later() }
    document.addEventListener("selectionchange", later); document.addEventListener("pointerdown", onDown); document.addEventListener("pointerup", onUp); document.addEventListener("pointercancel", onUp)
    return () => { clearTimeout(t); document.removeEventListener("selectionchange", later); document.removeEventListener("pointerdown", onDown); document.removeEventListener("pointerup", onUp); document.removeEventListener("pointercancel", onUp) }
  }, [thing, moving, moveTo, clearPick])
  useEffect(() => {
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape" && !e.isComposing) { clearPick(); setMoving(null); leave.current() } }
    window.addEventListener("keydown", esc)
    return () => window.removeEventListener("keydown", esc)
  }, [clearPick])

  // ---------- the grey text ----------
  const latest = thing?.searches.at(-1)
  const listGhost: Ghost = (latest && !latest.pending && latest.papers.length && !latest.short && cmd("再来几篇")) || { kind: "plain", text: "换个主题，就说「找几篇……」" }
  const word = asWord(picked)
  const wanted: Place | null = moving || word ? null : picked ?? (focus?.after === "answer" ? focus.place : null)
  const wantedView = screen ? null : question ? `probe:${question.id}` : wanted && placeKey(wanted) // where the user's own view is being asked for
  const shown = !screen && view && (question || picked ? view.key === wantedView : !view.key.startsWith("probe:")) ? view : null
  const lastNote = thing?.thread.notes.at(-1)
  const asksFor = screen && board ? target ?? (board.rows.plan.length ? null : "plan") : null
  const ghost: Ghost = end ? { kind: "plain", text: "点「回首页」，或者接着写" } : screen ? (chosen.length === 2 ? { kind: "ask", text: "这两句是什么关系？你来写" }
      : asksFor ? { kind: "ask", text: ROWS.find((r) => r.row === asksFor)!.ask } : cmd("复制成文字") ?? { kind: "plain", text: "想到什么，直接写" })
    : thing && !thing.paper ? listGhost
    : moving ? { kind: "plain", text: "选中你说的那句，或者点「放到这段」" }
    : shown ? { kind: "view", text: `我的看法：${shown.text}` }
    : question ? { kind: "ask", text: "你怎么想？" }
    : word ? cmd(`${word} 是什么`) ?? { kind: "plain", text: "想问什么，直接说" }
    : picked ? { kind: "ask", text: "这句你信吗？" }
    : focus?.after === "answer" ? { kind: "ask", text: "看完这段，你怎么想？" }
    : focus?.after === "note" ? (lastNote?.check && !lastNote.check.skipped && !lastNote.against && cmd("有人反对吗")) || ((thing?.thread.written ?? 0) > 1 && cmd("排成开题提纲")) || cmd("你怎么看") || READ
    : READ

  const giveView = useCallback(async (key: string, asked: boolean) => {
    if (asked) setMessage({ text: "我想一下…" })
    const late = () => !asked && !!draftNow.current // already typing: leave the question alone
    try {
      if (key.startsWith("probe:")) {
        const r = await flowApi.probeView(workspaceId, key.slice(6), front.current)
        if (late()) return
        setView({ key, text: r.view }); setMessage({ text: "" })
        return
      }
      const [block, start, end] = key.split(":").map(Number)
      const r = await flowApi.view(workspaceId, { block, start, end }, front.current)
      if (late()) return
      setView({ key, text: r.view })
      setMessage({ text: `我依据的是这句：“${clip(r.quote.quote, 140)}”`, chips: [{ label: "看原处", run: () => actions.current!.jump(r.quote) }] })
    } catch (e) { if (asked) setMessage(failed(e, "", () => void giveView(key, true))) }
  }, [workspaceId])
  const wantedKey = !shown && wantedView || ""
  const tried = useRef("")
  useEffect(() => {
    if (!wantedKey || draft) return
    let t = 0
    const arm = () => { clearTimeout(t); t = window.setTimeout(() => {
      if (document.hidden || tried.current === wantedKey) return
      tried.current = wantedKey // once per place: a paper is read slowly, one unasked opinion is enough
      void giveView(wantedKey, false)
    }, IDLE_MS) }
    arm()
    const on = ["keydown", "pointerdown", "scroll"]
    on.forEach((k) => window.addEventListener(k, arm, { capture: true, passive: true })) // capture: scrolling does not bubble
    return () => { clearTimeout(t); on.forEach((k) => window.removeEventListener(k, arm, { capture: true })) }
  }, [wantedKey, draft, giveView])

  // ---------- has anyone done it already ----------
  const [checking, setChecking] = useState<Record<string, string>>({}) // "" = running, else why it did not run
  const asked = useRef(new Set<string>())
  const look = useCallback(async (kind: "check" | "oppose", note: Note, again: boolean) => {
    const key = checkKey(note), mark = kind === "check" ? key : `against:${key}`
    asked.current.add(mark); setChecking((c) => ({ ...c, [mark]: "" }))
    try {
      const r = await flowApi[kind](workspaceId, note.id, again, front.current)
      if (!alive.current) return void (kind === "check" && checked(workspaceId, front.current ?? "", r.thread.notes.find((n) => checkKey(n) === key)))
      asked.current.delete(mark) // if an older reply overwrites this one, the effects below ask for it again
      setThing((t) => t && { ...t, thread: r.thread }); setChecking(({ [mark]: _, ...rest }) => rest)
      const done = r.thread.notes.find((n) => checkKey(n) === key)
      if (kind === "check" && done?.check && !done.check.skipped) setMessage((m) => (m.text && m.about !== "note" ? m : { about: "note", text: `「${clip(note.text.trim(), 16)}」查完了：${verdict(done.check!)}。`, chips: [{ label: "去看看", run: () => toNote(done.id) }] }))
    } catch (e) { setChecking((c) => ({ ...c, [mark]: why(e) })) }
  }, [workspaceId, checked, setMessage])
  const findNow = useCallback(async (s: Search, again: boolean) => {
    const mark = `find:${s.id}`
    asked.current.add(mark); setChecking((c) => ({ ...c, [mark]: "" }))
    try {
      const { searches } = await flowApi.find(workspaceId, s.id, again)
      asked.current.delete(mark); setThing((t) => t && { ...t, searches }); setChecking(({ [mark]: _, ...rest }) => rest)
      const now = searches.find((x) => x.id === s.id), got = (now?.papers.length ?? 0) - (again ? 0 : s.papers.length)
      if (!now) return
      if (alive.current && !front.current) setMessage((m) => ({ ...m, text: got > 0 ? PICK : "" }))
      else tell({ workspace: workspaceId, ref: "", text: got > 0 ? `「${clip(s.topic, 20)}」找到论文了。` : `「${clip(s.topic, 20)}」${now.failures.length ? "没找成" : "没找到合适的论文"}。` })
    } catch (e) { setChecking((c) => ({ ...c, [mark]: why(e) })) }
  }, [workspaceId, tell, setMessage])
  useEffect(() => { for (const s of thing?.searches ?? []) if (s.pending && !asked.current.has(`find:${s.id}`)) void findNow(s, false) }, [thing, findNow])
  useEffect(() => { // also picks up what was left unfinished last time
    for (const n of thing?.thread.notes ?? []) if (!n.check && !asked.current.has(checkKey(n))) void look("check", n, false)
  }, [thing, look])

  // ---------- one sentence: the papers against it, and Cui's questions ----------
  const leave = useRef(() => {})
  leave.current = () => {
    setAsking(null)
    if (!end && !screen) return
    if (end) setEnd(null); else { setScreen(null); setChosen([]); setTarget(null); setCopied(null) }
    setMessage({ text: "" })
    requestAnimationFrame(() => { if (document.activeElement === document.body) document.querySelector<HTMLElement>(end ? "[data-end]" : "[data-outline]")?.focus({ preventScroll: true }) })
  }
  const toNote = (id: string) => document.getElementById(`item-${id}`)?.scrollIntoView({ block: "nearest", behavior: smooth() })
  const toBox = () => { if (window.matchMedia?.("(pointer: fine)").matches) document.getElementById("fl-say")?.focus() }
  const ask = async (note: Note) => {
    const quotes = quotesOf(note)
    if (!quotes.length) return setMessage({ text: "这句下面还没有摆着的原文，问不出来。" })
    const mark = (why: string | null) => setAsking((a) => (a?.note === note.id ? { note: note.id, why } : a))
    setAsking({ note: note.id, why: "" })
    try {
      const r = await flowApi.probe(workspaceId, note.id, quotes, true, front.current)
      setThing((t) => t && { ...t, thread: r.thread }); mark(r.item_id ? null : "这里我没有想出值得问的。")
      if (r.item_id) toBox()
    } catch (e) { mark(`没想出问题：${why(e)}`) }
  }

  // ---------- the user's sentences together ----------
  const openEnd = () => {
    clearPick(); setMoving(null); setView(null); setAsking(null); setScreen(null); setChosen([]); setMessage({ text: "" }); setEnd({ failure: "" })
    flowApi.board(workspaceId).then((b) => setEnd((e) => e && { board: b, failure: "" }), (err) => setEnd((e) => e && { failure: why(err) }))
  }
  const openScreen = () => {
    setEnd(null)
    clearPick(); setMoving(null); setView(null); setAsking(null); setChosen([]); setTarget(null); setCopied(null); setScreen("outline")
    setMessage({ text: "每一句都是你写的，我只排顺序。" })
  }
  const change = async (work: () => Promise<Board>, done: (b: Board) => Message, what: string) => {
    try { const b = await take(work()); setMessage(done(b)); hand.refresh() } catch (e) { setMessage(failed(e, what, () => void change(work, done, what))) }
  }
  const onBoard: BoardActions = {
    pair: (a, b) => { setChosen([a, b]); setMessage({ text: ONE }); toBox() },
    drop: () => { setChosen([]); setMessage({ text: "" }) },
    dismiss: (a, b) => { setChosen([]); void change(() => flowApi.dismiss(workspaceId, a, b), (now) => ({ text: "好，这两句不再问你。", chips: undoChip(now.last_step!) }), "没记下：") },
    look: (what) => void lookAtBoard(what),
    load: () => void loadBoard(),
    go: (ref) => { if (ref === front.current) leave.current(); else showPaper(ref) },
    place: (id, row, before) => void change(() => flowApi.place(workspaceId, id, row, before), (now) => ({ text: row ? `放在「${ROWS.find((r) => r.row === row)!.name}」里了。` : "先不放。", chips: undoChip(now.last_step!) }), "没挪成："),
    write: (row) => { setTarget(row); setMessage({ text: `写下来，就放进「${ROWS.find((r) => r.row === row)!.name}」。` }); toBox() },
    copy: () => {
      if (!board) return
      const text = outlineText(board, thing?.topic ?? null), out = board.left.length ? `还没放进去的 ${board.left.length} 句没有复制。` : ""
      setCopied(null)
      void (async () => {
        try { await navigator.clipboard.writeText(text); setMessage({ text: `复制好了，带着出处。${out}` }) } catch { setCopied(text); setMessage({ text: `浏览器不让我复制，文字摆在上面了。${out}` }) }
      })()
    },
  }

  // ---------- saying something ----------
  const undoChip = (step: string): Chip[] => [{ label: "撤回", run: () => void undo(step, true) }]
  const takenBack = (back: string | null | undefined, redo: () => void, undone: boolean) => {
    setFocus(null); setView(null)
    if (back && !draftNow.current) setDraft(back)
    setMessage(undone ? { text: back ? "从那件里拿回来了，原话在下面。" : "撤回了。", chips: [{ label: "放回来", run: redo }] } : { text: "放回来了。" })
  }
  const undo = async (step: string, undone: boolean, again = "") => {
    try {
      const r = await flowApi.undo(workspaceId, step, undone, front.current)
      if (!undone && draftNow.current === again) setDraft("")
      setThing((t) => t && { ...t, thread: r.thread })
      takenBack(r.back, () => void undo(step, false, r.back ?? ""), undone)
    } catch (e) { setMessage(failed(e, "没撤成：", () => void undo(step, undone, again))) }
  }
  const post = async (body: SayBody, typed: boolean) => {
    setWaiting((w) => [...w, { id: body.command_id, text: clip(body.text, 24) }])
    const undoing = screen ? board?.last_step : thing!.thread.last_step
    try {
      const r = await flowApi.say(workspaceId, body, front.current)
      if (r.other) follow(r.other.workspace_id, r.other.note_id)
      if (!alive.current) { saveLocal(spotAt, { unsent: "" }); if (r.did === "answer") tell({ workspace: workspaceId, ref: front.current ?? "", text: `「${clip(body.text, 20)}」有回答了。` }); return }
      hand.refresh()
      setThing((t) => t && { ...t, thread: r.thread })
      if (draftNow.current === body.text) setDraft("")
      saveLocal(spotAt, { unsent: "" })
      const again = (as: "note" | "question" | "reply" | "find"): Chip => ({ label: as === "reply" ? "算我的回答" : as === "question" ? "问一下" : as === "find" ? "去找论文" : r.other ? "记在这里" : body.polishing ? "记成新的一句" : "记下来", run: () => void post({ ...body, command_id: newId(), as, instead_of: r.step_id }, false) })
      const note = r.thread.notes.find((n) => n.id === r.item_id), answer = r.thread.answers.find((a) => a.id === r.item_id)
      if (r.did === "read") return leave.current()
      if (r.did === "weave" || r.did === "outline") return openScreen()
      if (r.did === "link") {
        const anew = board?.links.some((l) => body.pair.includes(l.a) && body.pair.includes(l.b))
        setChosen([])
        return setMessage({ text: anew ? "线上换成这句了。" : "连上了，线上是你的原话。", chips: [...undoChip(r.step_id!), { label: "记成单独的一句", run: () => void post({ ...body, command_id: newId(), as: "note", instead_of: r.step_id }, false) }] })
      }
      if (body.screen && (r.did === "note" || r.did === "revise")) {
        setChosen([]); setTarget(null)
        const row = ROWS.find((x) => x.row === body.row)
        return setMessage({ about: "note", text: r.did === "revise" ? "换成这句了，旧的留着。" : body.row === "plan" ? "记下了，我去查有没有人做过。今天就这些。" : row ? `记在「${row.name}」里了，我去查有没有人做过。` : "记下了，我去查有没有人做过。", chips: undoChip(r.step_id!) })
      }
      if (r.other) return setMessage({ text: `这句放到「${r.other.name}」那件下面了，你接着读。`, chips: [...undoChip(r.step_id!), again("note")] })
      if (r.did === "find") { // the list comes up; the paper is one click away
        const from = front.current
        setScreen(null)
        const noteInstead = async () => {
          try {
            await flowApi.say(workspaceId, { ...body, command_id: newId(), as: "note", instead_of: r.step_id }, from)
            sayAnyway({ text: "记下来了，不找了。" }); hand.refresh()
            if (from) { carry.current = spotKey(workspaceId, from); navigate(pathTo(workspaceId, from)) } else load()
          } catch (e) { sayAnyway(failed(e, "没记成：", () => void noteInstead())) }
        }
        setMessage({ text: "", chips: [...(from ? [{ label: "回到刚才读的地方", run: () => showPaper(from) }] : []), ...(body.as || MORE.test(body.text) ? [] : [{ label: "这是我的话，记下来", run: () => void noteInstead() }])] })
        if (from) { carry.current = spotKey(workspaceId, ""); navigate(pathTo(workspaceId, "")) } else load()
        return
      }
      if (r.did === "ask_me") return void ask(note!)
      if (r.did === "polish" || r.did === "oppose") { // the papers are under the user's sentence already
        if (r.did === "oppose" && !note!.against) void look("oppose", note!, true)
        toNote(note!.id)
        return setMessage({ text: r.did === "oppose" ? "结果相反的论文，摆在你那句下面。" : note!.check ? `「${clip(note!.text.trim(), 16)}」${verdict(note!.check)}。原文摆在它下面。` : "还在查有没有人做过，查完摆在你那句下面。" })
      }
      if (r.did === "pause" || r.did === "reply") setAsking(null)
      if (r.did === "pause") return setMessage({ text: "好，先放着，我不再问。", chips: [{ label: "再问我一个", run: () => void ask(note!) }] })
      if (r.did === "reply") return setMessage({ text: "记在问题下面了。", chips: [...undoChip(r.step_id!), again("question"), again("note")] })
      if (r.did === "view" && body.probe_id) return void giveView(`probe:${body.probe_id}`, true)
      if (r.did === "view") {
        const place = body.selection ?? focus?.place ?? { block: body.reading ?? 0, start: 0, end: 0 }
        return void giveView(placeKey(place), true)
      }
      if (r.did === "not_built") return setMessage({ text: `「${clip(body.text, 24)}」这一步还没做好，我没有去查。`, chips: [again("note")] })
      if (r.did === "undo") return takenBack(r.back, () => undoing && void undo(undoing, false, r.back ?? ""), true)
      if (body.polishing) return setMessage({ about: "note",
        text: answer ? `${answer.term ? `${answer.term}：` : ""}${answer.explanation}` : r.did === "revise" ? "换成这句了，旧的留在下面。" : "记成新的一句，放在同一处原文旁边了。",
        chips: [...undoChip(r.step_id!), ...(answer ? [again(body.probe_id ? "reply" : "note")] : r.did === "note" ? [again("question")] : [])] })
      if (r.item_id) setReveal(r.item_id)
      const find = MAYBE_FIND.test(body.text) ? [again("find")] : []
      if (note && !note.anchor) setMessage({ about: "note", text: r.did === "revise" ? "换成这句了，旧的留在下面。" : "记下了，没挂在哪篇论文上。", chips: [...undoChip(r.step_id!), ...find] })
      else if (note?.anchor) {
        setFocus({ place: note.anchor, after: "note" })
        const where = !note.guessed ? "记在你选中的那句旁边了。" : note.anchor.quote ? `记在“${clip(note.anchor.quote, 40)}”旁边了，位置是我猜的。` : "记下了，先放在眼前这段旁边。"
        setMessage(r.did === "revise" ? { about: "note", text: "换成这句了，旧的留在下面。", chips: undoChip(r.step_id!) } : { about: "note", text: where, chips: [...undoChip(r.step_id!), again("question"), ...find] })
      } else if (answer) {
        setFocus({ place: answer.anchor, after: "answer" })
        setMessage({ text: "写在原文旁边了。", chips: [...undoChip(r.step_id!), again("note")] })
      }
    } catch (e) {
      if (!alive.current) return // the line is kept as unsent, and shows when this paper is opened again
      if (typed && !draftNow.current && !/^(撤回|退一步)/.test(body.text.trim())) setDraft(body.text)
      const other = (as: "note" | "find", label: string): Chip => ({ label, run: () => void post({ ...body, command_id: newId(), as }, typed) })
      setMessage(failed(e, `「${clip(body.text, 24)}」没成：`, () => void post(body, typed), front.current || body.as ? [] : [other("note", "记下来"), other("find", "去找论文")]))
    } finally { setWaiting((w) => w.filter((x) => x.id !== body.command_id)) }
  }
  const send = (text: string, typed: boolean) => {
    hand.setOpen(false)
    if (typed && HAND.test(text)) { setDraft(""); return hand.setOpen(true) }
    if (typed && END.test(text)) { setDraft(""); return openEnd() }
    if (typed && (WHOLE_ID.test(text.trim()) || NEW.test(text))) return void (opening || openText(text))
    const guessed = chosen.length === 2 && board?.guesses.some((g) => chosen.includes(g.a) && chosen.includes(g.b))
    if (screen && COPY.test(text)) { if (typed) setDraft(""); return onBoard.copy() }
    if (chosen.length && LATER.test(text)) { setDraft(""); return onBoard.drop() }
    if (guessed && NOT_ONE.test(text)) { setDraft(""); return onBoard.dismiss(chosen[0], chosen[1]) }
    const selection = picked && { block: picked.block, start: picked.start, end: picked.end }
    if (typed) { saveLocal(spotAt, { unsent: text }); setDraft("") }
    setView(null); clearPick(); setMoving(null)
    void post(screen
      ? { command_id: newId(), text, selection: null, screen, pair: chosen.length === 2 ? chosen : [], row: asksFor, polishing: null }
      : { command_id: newId(), text, selection, ...visible(), pair: [], polishing: question ? askedNote!.id : null, probe_id: question?.id ?? null, quotes: question ? [question.seen.quote] : [] }, typed)
  }

  const sendNow = useRef(send)
  sendNow.current = send

  // ---------- jumping ----------
  const actions = useRef<PaperActions>(null)
  actions.current = {
    jump: (place) => {
      const back = topLine()
      setHere({ ...place })
      setMessage({ text: "原文这一处标出来了。", chips: [{ label: "回到刚才读的地方", run: () => { setHere(null); goTo(back); setMessage({ text: "" }) } }] })
    },
    toggle: (id) => setCollapsed((c) => { const next = c.includes(id) ? c.filter((x) => x !== id) : [...c, id]; saveLocal(spotAt, { collapsed: next }); return next }),
    startMove: (id) => { clearPick(); setMoving(id); setMessage({ text: `「${clip(thing?.thread.notes.find((n) => n.id === id)?.text ?? "", 24)}」说的是哪里？选中原文里的那句，或者点「放到这段」。`, chips: [{ label: "不挪了", run: () => { setMoving(null); setMessage({ text: "" }) } }] }) },
    putHere: (block) => { if (moving) void moveTo(moving, { block, start: 0, end: 0 }) },
    check: (note) => void look("check", note, true),
    oppose: (note) => { use("有人反对吗"); void look("oppose", note, true) },
    ask: (note) => void ask(note),
    answer: (note) => { setAsking({ note: note.id, why: null }); setMessage({ text: "写下你的回答。" }); toBox() },
    setAside: () => send("先放着", false),
    read: (id) => void openText(id),
    go: (to) => showPaper(to),
  }
  const stable = useMemo(() => Object.fromEntries((["jump", "toggle", "startMove", "putHere", "check", "oppose", "ask", "answer", "setAside", "read", "go"] as const)
    .map((k) => [k, (x: never) => (actions.current![k] as (x: never) => void)(x)])) as unknown as PaperActions, [])
  const paper = thing?.paper
  const opener = useRef({ openText, pick }); opener.current = { openText, pick }
  const banner = useMemo(() => paper && paper.scope !== "full" ? <div className="fl-only"><b>{paper.scope === "part" ? "只拿到网页上的一部分" : "只有摘要"}</b>
    {paper.url && <a className="fl-main" href={paper.url} target="_blank" rel="noreferrer">在浏览器里打开原文</a>}
    <span>用学校账号下载 PDF 后拖进来，就换成全文，你写的话会跟过去。</span>
    <button type="button" onClick={() => opener.current.pick.run()}>选一个 PDF</button>{paper.url && <button type="button" onClick={() => void opener.current.openText(paper.url!)}>再找一次全文</button>}
    {paper.missing_reason && <details><summary>为什么没拿到全文</summary><p>{paper.missing_reason}</p></details>}</div> : null, [paper])

  const step = screen ? board?.last_step : thing?.thread.last_step
  return <Frame hand={hand} here={workspaceId} place={end ? "今天到这" : screen ? "开题提纲" : paper ? `在读：${paper.cite}` : thing && "找论文"} onFile={openFile} picker={picker}
    top={thing && <button type="button" className="fl-hand" data-outline aria-pressed={!!screen} onClick={() => (screen ? leave.current() : openScreen())}>提纲</button>}
    right={thing && <>
    {(screen || end) && <button type="button" className="fl-back" onClick={() => leave.current()}>{paper ? "回到原文" : "回到论文那一页"}</button>}
    <button type="button" disabled={!step} onClick={() => step && void undo(step, true)}>退一步</button>
    <button type="button" data-end aria-pressed={!!end} onClick={() => (end ? leave.current() : openEnd())}>今天到这</button></>}
    bar={thing && <Bar draft={draft} ghost={ghost} message={hand.open ? { text: "点一句，就回到原处。也可以直接说。" } : message} waiting={waiting.map((w) => w.text)}
      news={hand.news && { text: hand.news.text, go: () => { const n = hand.news!; hand.heard(); navigate(newsPath(n)) }, drop: hand.heard }}
      onDraft={setDraft} onSend={send} onEmpty={(text) => setMessage({ text })} />}>
    <main className="fl-stage" ref={stage} inert={!!screen || !!end || hand.open}>
      {thing?.paper && <Paper thing={thing} collapsed={collapsed} checking={checking} asking={asking} here={here} moving={moving} actions={stable} banner={banner} />}
      {thing && !thing.paper && <Shelf thing={thing} checking={checking} actions={stable} onAgain={(id) => { const s = thing.searches.find((x) => x.id === id); if (s) void findNow(s, true) }} />}
      {!thing && <div className="fl-state" role={failure ? "alert" : "status"}>{failure ? <>没打开：{failure} <button type="button" onClick={load}>再试一次</button> <a href="/flow">回首页</a></> : "正在打开…"}</div>}
    </main>
    {end && <Ending board={end.board} failure={end.failure} onAgain={openEnd} onHome={() => navigate("/flow")} />}
    {screen && <Outline board={board} failure={boardFailure} looking={looking} target={target} copied={copied} chosen={chosen} actions={onBoard} />}
  </Frame>
}

/** `/flow/<thing>` = where the user was in it, `?paper=` = that paper, `?list` = the list of papers. */
export default function FlowPage({ workspaceId }: { workspaceId?: string }) {
  const { location: { search } } = useNavigation()
  const ref = useMemo(() => {
    const q = new URLSearchParams(search)
    return q.get("paper") ?? (q.has("list") ? "" : workspaceId ? readLocal(workspaceId).at ?? undefined : undefined)
  }, [search, workspaceId])
  const hand = useHand(workspaceId, ref)
  return workspaceId ? <Reading key={`${workspaceId} ${ref}`} workspaceId={workspaceId} wanted={ref} hand={hand} /> : <Home hand={hand} />
}
