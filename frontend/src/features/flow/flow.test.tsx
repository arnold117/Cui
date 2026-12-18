import { act, cleanup, fireEvent, render, screen } from "@testing-library/react"
import { afterEach, beforeEach, expect, test, vi } from "vitest"
import { AppRouter } from "../../router"
import { NOT_YOURS, NOTHING_YET, PAUSE_MS } from "./Bar"
import FlowPage, { IDLE_MS } from "./FlowPage"
import { flowApi, type Thing } from "./api"

const TEXT = "Of these participants, 28 had sufficient sensor data."
const thing = {
  workspace_id: "w1", topic: null, papers: [{ ref: "first", title: "Phones", cite: "Saeb 等 2015", byline: "JMIR" }], searches: [],
  paper: { ref: "first", id: "p1", title: "Phones", cite: "Saeb 等 2015", byline: "JMIR", url: null, scope: "full", missing_reason: null, has_pdf: false, blocks: [{ kind: "p", text: TEXT }] },
  thread: { notes: [], answers: [], last_step: null },
} as unknown as Thing
const answer = { id: "a1", step_id: "s1", question: "sensor 是什么", anchor: { block: 0, start: 0, end: 0, quote: "" }, term: "sensor", definition: null, quote_status: "absent", explanation: "传感器", usage: null, uses: [] }

const box = () => screen.getByLabelText<HTMLTextAreaElement>("跟 Cui 说")
const enter = () => act(async () => { fireEvent.keyDown(box(), { key: "Enter" }) })
const open = async () => { const r = render(<AppRouter><FlowPage workspaceId="w1" /></AppRouter>); await act(async () => {}); box().focus(); return r }

beforeEach(() => {
  vi.useFakeTimers()
  Element.prototype.scrollIntoView = vi.fn()
  vi.spyOn(flowApi, "home").mockResolvedValue({ things: [] })
  vi.spyOn(flowApi, "thing").mockResolvedValue(thing)
  vi.spyOn(flowApi, "say").mockResolvedValue({ did: "answer", step_id: "s1", item_id: "a1", thread: { notes: [], answers: [answer], last_step: "s1" } } as never)
  vi.spyOn(flowApi, "check").mockReturnValue(new Promise(() => {}))
  vi.spyOn(flowApi, "view").mockResolvedValue({ view: "人太少", quote: { block: 0, start: 0, end: TEXT.length, quote: TEXT } } as never)
})
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.useRealTimers(); localStorage?.clear?.(); sessionStorage.clear() })

test("after 20 idle seconds Cui's view shows in grey; Enter, Tab and click never make it the user's words", async () => {
  await open()
  fireEvent.change(box(), { target: { value: "sensor 是什么" } })
  await enter()
  expect(box().placeholder).toBe("看完这段，你怎么想？")
  await enter()
  expect(screen.getByText(NOTHING_YET)).toBeVisible()
  await act(async () => { vi.advanceTimersByTime(IDLE_MS - 1000) })
  expect(flowApi.view).not.toHaveBeenCalled()
  await act(async () => { vi.advanceTimersByTime(1000) })
  expect(box().placeholder).toBe("我的看法：人太少")

  await enter()
  expect(screen.getByText(NOT_YOURS)).toBeVisible()
  fireEvent.keyDown(box(), { key: "Tab" }); fireEvent.click(box())
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "说" })) })
  expect(box().value).toBe("")
  expect(box().placeholder).toBe("我的看法：人太少") // did not advance
  expect(flowApi.say).toHaveBeenCalledTimes(1) // only the question
})

test("typed text goes out exactly as typed, and comes back if saving fails", async () => {
  await open()
  vi.mocked(flowApi.say).mockRejectedValue(new Error("连不上"))
  const mine = "  28 人，\n86.5% 说得太满 "
  fireEvent.change(box(), { target: { value: mine } })
  await enter()
  expect(vi.mocked(flowApi.say).mock.calls[0][1]).toMatchObject({ text: mine })
  expect(box().value).toBe(mine)
  const first = vi.mocked(flowApi.say).mock.calls[0][1].command_id
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "再试一次" })) })
  expect(vi.mocked(flowApi.say).mock.calls[1][1].command_id).toBe(first) // the server can tell it is the same line
})

test("a half-written line survives leaving the page", async () => {
  const { unmount } = await open()
  fireEvent.change(box(), { target: { value: "说到一半" } })
  unmount()
  await open()
  expect(box().value).toBe("说到一半")
})

const LINE = " 睡眠那边，换一批人会不会也变 "
const put = { id: "n9", text: LINE, anchor: null, guessed: false, lost: false, history: [], reworded_step: null, at: "2026-12-17T00:00:00Z", against: null, before: null, probes: [], paused: false, check: null }
const none = { topic: "", spans: [{ text: LINE.trim(), status: "not_found_quick", papers: [] }], whole: [], all_spans_done: false, failures: [], skipped: false }

test("a line put into another thing is said out loud, comes back whole, and its result waits for a pause", async () => {
  await open()
  let finish = (_: unknown) => {}
  vi.mocked(flowApi.say).mockResolvedValue({ did: "elsewhere", step_id: "s7", item_id: null, other: { workspace_id: "w2", name: "睡眠", note_id: "n9" }, back: null, thread: { notes: [], answers: [], last_step: "s7" } } as never)
  vi.mocked(flowApi.check).mockReturnValue(new Promise((ok) => { finish = ok }))
  vi.spyOn(flowApi, "undo").mockResolvedValue({ did: "undo", step_id: "s8", item_id: null, other: null, back: LINE, thread: { notes: [], answers: [], last_step: null } } as never)
  fireEvent.change(box(), { target: { value: LINE } })
  await enter()
  expect(screen.getByText("这句放到「睡眠」那件下面了，你接着读。")).toBeVisible()
  expect(vi.mocked(flowApi.check).mock.calls[0].slice(0, 2)).toEqual(["w2", "n9"])

  fireEvent.change(box(), { target: { value: "接着写" } })
  await act(async () => { finish({ thread: { notes: [{ ...put, check: none }], answers: [], last_step: null } }) })
  await act(async () => { vi.advanceTimersByTime(PAUSE_MS - 500) })
  fireEvent.change(box(), { target: { value: "接着写下去" } })
  await act(async () => { vi.advanceTimersByTime(PAUSE_MS - 500) })
  expect(screen.queryByRole("button", { name: "去看看" })).toBeNull() // still typing
  await act(async () => { vi.advanceTimersByTime(600) })
  expect(screen.getByRole("button", { name: "去看看" })).toBeVisible()

  fireEvent.change(box(), { target: { value: "" } })
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "撤回" })) })
  expect(box().value).toBe(LINE)
})

const search = (over: object) => ({ id: "f1", topic: "睡眠", papers: [], queries: ["睡眠与成绩"], failures: [], pending: false, short: true, ...over })
const listing = (over: object) => ({ ...thing, topic: "睡眠", paper: null, papers: [], searches: [search(over)] }) as never

test("a failed search, nothing found and not done yet are three different things", async () => {
  const find = vi.spyOn(flowApi, "find").mockResolvedValue({ searches: [search({ failures: [{ stage: "search", query: "q", reason: "ReadTimeout" }] })] } as never)
  vi.mocked(flowApi.thing).mockResolvedValue(listing({ pending: true, short: false }))
  const { unmount } = await open()
  expect(find.mock.calls[0]).toEqual(["w1", "f1", false])
  expect(screen.getByText(/没找成（ReadTimeout）/)).toHaveTextContent("不能当作没有论文")
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "再试一次" })) })
  expect(find.mock.calls[1]).toEqual(["w1", "f1", true])
  unmount()
  vi.mocked(flowApi.thing).mockResolvedValue(listing({}))
  await open()
  expect(screen.getByText(/没有找到讲这个/)).toHaveTextContent("搜的是「睡眠与成绩」")
})
