import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react"
import { afterEach, beforeEach, expect, test, vi } from "vitest"
import { AppRouter } from "../../router"
import { outlineText } from "./Board"
import FlowPage from "./FlowPage"
import { flowApi, type Board } from "./api"
import { readLocal, spotKey } from "./local"

const card = (over = {}) => ({ title: "Phones", cite: "Müller 等 2021", url: "https://x/1", doi: "10.1/x", identified: true, seen: "part", this_paper: false, relation: "done_same", quote: "q", diff: "", ...over })
const opposite = card({ title: "No link found", cite: "Saeb 等 2016", doi: null, url: "https://x/2", relation: "done_opposite" })
const nameless = card({ title: "Some web page", cite: "Some web page", doi: null, url: "https://x/3", identified: false })
const check = { skipped: false, topic: "", whole: [], all_spans_done: false, failures: [], spans: [{ text: "x", status: "done", papers: [card(), opposite, nameless] }] }
const beside = { ref: "first", title: "Phone sensors", cite: "Okano 等 2019", byline: "", url: "https://doi.org/10.1/o" }
const s = (id: string, text: string, over = {}) => ({ id, step_id: id, text, anchor: null, guessed: false, history: [], reworded_step: null, check: null, against: null, before: null, probes: [], paused: false, written: new Date().toISOString(), paper: null, ...over })
const board = (over = {}) => ({ sentences: [s("a", " 人太少 ", { check, paper: beside, anchor: { block: 0, start: 0, end: 4, quote: "Only 28 adults." } }), s("b", "换人就不准"), s("c", "真啰嗦")],
  links: [], guesses: [{ a: "a", b: "b" }], guess_due: false, rows: { background: ["a"], question: [], open: ["b"], plan: [] }, left: ["c"], sort_due: false, last_step: "a", ...over }) as unknown as Board
const thread = { notes: [], answers: [], written: 3, last_step: "a" }
const said = (did: string) => ({ did, step_id: "s9", item_id: null, thread, back: null, other: null }) as never
const box = () => screen.getByLabelText<HTMLTextAreaElement>("跟 Cui 说")
const type = async (text: string) => { fireEvent.change(box(), { target: { value: text } }); await act(async () => { fireEvent.keyDown(box(), { key: "Enter" }) }) }
const open = async (did: string) => {
  render(<AppRouter><FlowPage workspaceId="w1" /></AppRouter>); await act(async () => {})
  vi.mocked(flowApi.say).mockResolvedValueOnce(said(did)); await type(did); await act(async () => {})
}

beforeEach(() => {
  Element.prototype.scrollIntoView = vi.fn()
  vi.spyOn(flowApi, "home").mockResolvedValue({ things: [] })
  vi.spyOn(flowApi, "thing").mockResolvedValue({ workspace_id: "w1", topic: null, papers: [], searches: [], thread, paper: { ...beside, id: "p1", scope: "full", missing_reason: null, has_pdf: false, blocks: [{ kind: "p", text: "Only 28 adults." }] } } as never)
  vi.spyOn(flowApi, "say").mockResolvedValue(said("link"))
  vi.spyOn(flowApi, "board").mockResolvedValue(board())
  vi.spyOn(flowApi, "look").mockResolvedValue(board())
  vi.spyOn(flowApi, "check").mockResolvedValue(said("check"))
  vi.spyOn(flowApi, "dismiss").mockResolvedValue(board({ guesses: [] }))
})
afterEach(() => { cleanup(); vi.restoreAllMocks(); localStorage?.clear?.(); sessionStorage.clear() })

test("the copied outline holds the user's sentences, real sources and the papers that differ, and no more", () => {
  const text = outlineText(board(), "手机和抑郁")
  expect(text).toContain("# 开题提纲：手机和抑郁")
  expect(text).toContain("1. 人太少\n   - 写在这篇旁边：Okano 等 2019，《Phone sensors》，https://doi.org/10.1/o\n   - 挂着的原文：“Only 28 adults.”")
  expect(text).toContain("有人做过：Müller 等 2021，《Phones》，https://doi.org/10.1/x")
  expect(text).toContain("结果不一样的：Saeb 等 2016，《No link found》，https://x/2")
  expect(text).toContain("有人做过：一篇没认出作者的论文：https://x/3")
  expect(text).not.toContain("Some web page")
  expect(text).not.toContain("真啰嗦") // not placed: the message says so
  expect(text).toContain("## 我要做的\n\n（还空着）")
})

test("one guess at a time sits in the outline; the user's words go on its line; 「不是一回事」 dismisses it; the outline button closes it", async () => {
  render(<AppRouter><FlowPage workspaceId="w1" /></AppRouter>); await act(async () => {})
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "提纲" })) })
  const guess = screen.getByRole("group", { name: "我猜的一条线" })
  expect(within(guess).getByText("这两句是一回事吗？")).toBeVisible()
  fireEvent.click(within(guess).getByRole("button", { name: "写线上的字" }))
  await type(" 人太少，准确率才虚高 ")
  expect(vi.mocked(flowApi.say).mock.calls.at(-1)![1]).toMatchObject({ text: " 人太少，准确率才虚高 ", screen: "outline", pair: ["a", "b"] })
  fireEvent.click(within(screen.getByRole("group", { name: "我猜的一条线" })).getByRole("button", { name: "写线上的字" }))
  await type("不是一回事")
  expect(flowApi.dismiss).toHaveBeenCalledWith("w1", "a", "b")
  expect(screen.queryByText("这两句是一回事吗？")).toBeNull()
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "提纲" })) })
  expect(screen.queryByLabelText("开题提纲")).toBeNull()
})

test("the outline shows what is missing and who differs; what is typed goes to the empty last row; a refused copy is laid out", async () => {
  await open("outline")
  expect(within(screen.getByLabelText("背景")).getByText("Saeb 等 2016")).toBeVisible()
  expect(screen.getByText(/你想弄清什么，还没写成一句/)).toBeVisible()
  expect(within(screen.getByLabelText("还没放进去的")).getByText("真啰嗦")).toBeVisible()
  vi.mocked(flowApi.say).mockResolvedValueOnce(said("note"))
  await type("我想再测一遍")
  expect(vi.mocked(flowApi.say).mock.calls.at(-1)![1]).toMatchObject({ text: "我想再测一遍", screen: "outline", row: "plan", pair: [] })
  expect(screen.getByText("记下了，我去查有没有人做过。今天就这些。")).toBeVisible()
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText: () => Promise.reject(new Error("no")) } })
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "复制成文字" })) })
  expect(screen.getByLabelText<HTMLTextAreaElement>(/浏览器不让我复制/).value).toBe(outlineText(board(), null))
})

test("「今天到这」 counts what is stored for today, never words a red half as nobody did it, and leads home", async () => {
  const red = { ...check, spans: [{ text: "换人就", status: "done", papers: [card()] }, { text: "不准", status: "not_found_quick", papers: [] }] }
  vi.mocked(flowApi.board).mockResolvedValue(board({ sentences: [s("a", "人太少", { check }), s("b", "换人就不准", { check: red }), s("c", "真啰嗦"), s("d", "去年的话", { written: "2020-01-01T00:00:00Z" })] }))
  render(<AppRouter><FlowPage workspaceId="w1" /></AppRouter>); await act(async () => {})
  await type("今天到这")
  expect(flowApi.say).not.toHaveBeenCalled()
  const end = screen.getByLabelText("今天到这")
  expect(within(end).getByText("今天在这件事里写了 3 句，2 句有人做过，1 处还红着，值得回来再看，1 句还没查完或没查成。")).toBeVisible()
  expect(within(end).getByText("「不准」快速查过，没看到，还不能下结论")).toBeVisible()
  expect(end.textContent).not.toMatch(/没人做过|没有人做过/)
  expect(within(end).queryByText("去年的话")).toBeNull()
  await act(async () => { fireEvent.click(within(end).getByRole("button", { name: "回首页" })) })
  expect(window.location.pathname).toBe("/flow")
})

test("home leads with the last day's red halves, and one click goes back to that passage", async () => {
  vi.mocked(flowApi.home).mockResolvedValue({ things: [], red: [{ workspace_id: "w2", ref: "doi:10.1/o", cite: "Okano 等 2019", block: 4, text: "人太少，换人就不准", halves: ["换人就不准"] }] })
  render(<AppRouter><FlowPage /></AppRouter>); await act(async () => {})
  const red = within(screen.getByLabelText("上次留红的"))
  expect(red.getByText("换人就不准")).toHaveClass("fl-open")
  expect(red.getByText(/写在 Okano 等 2019 旁边。画线的部分快速查过，没看到，还不能下结论/)).toBeVisible()
  await act(async () => { fireEvent.click(red.getByRole("button")) })
  expect(window.location.pathname + window.location.search).toBe("/flow/w2?paper=doi%3A10.1%2Fo")
  expect(readLocal(spotKey("w2", "doi:10.1/o")).block).toBe(4)
})
