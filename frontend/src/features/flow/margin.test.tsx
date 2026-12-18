import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react"
import { afterEach, beforeEach, expect, test, vi } from "vitest"
import { AppRouter } from "../../router"
import FlowPage from "./FlowPage"
import { flowApi } from "./api"
import { tired, use } from "./local"

const card = (quote: string, relation = "done_same") => ({ title: "T", cite: "Müller 等 2021", url: `https://x/${quote.length}`, doi: "10.1/x", identified: true, seen: "part", this_paper: false, relation, quote, diff: "" })
const check = { skipped: false, topic: "", whole: [], all_spans_done: false, failures: [], spans: [
  { text: "定位能看出抑郁，", status: "done", papers: [card("AUC = 0.82 in students")] }, { text: "换人就不行", status: "not_found_quick", papers: [] }] }
const note = { id: "n1", step_id: "s1", text: "定位能看出抑郁，换人就不行", anchor: { block: 0, start: 0, end: 0, quote: "" }, guessed: false, lost: false, history: [], reworded_step: null, check, against: null, before: null, probes: [], paused: false }
const thread = (over = {}) => ({ notes: [{ ...note, ...over }], answers: [], written: 1, last_step: "s1" })
const thing = (over = {}) => ({ workspace_id: "w1", topic: null, papers: [], searches: [], paper: { ref: "first", id: "p1", title: "Phones", cite: "Saeb 等 2015", byline: "", url: null, scope: "full", missing_reason: null, has_pdf: false, blocks: [{ kind: "p", text: "One sentence." }] }, thread: thread(over) })
const probe = { id: "q1", text: note.text, question: "学生里 0.82，你说的是学生吗？", seen: { cite: "", url: "", quote: "AUC = 0.82 in students" }, answer: null, answer_step: null }
const box = () => screen.getByLabelText<HTMLTextAreaElement>("跟 Cui 说")
const click = async (name: string) => { await act(async () => { fireEvent.click(screen.getByRole("button", { name })) }) }
const open = async () => { render(<AppRouter><FlowPage workspaceId="w1" /></AppRouter>); await act(async () => {}) }

beforeEach(() => {
  Element.prototype.scrollIntoView = vi.fn()
  vi.spyOn(flowApi, "home").mockResolvedValue({ things: [] })
  vi.spyOn(flowApi, "thing").mockResolvedValue(thing() as never)
  vi.spyOn(flowApi, "probe").mockResolvedValue({ did: "probe", step_id: null, item_id: "q1", thread: thread({ probes: [probe] }) } as never)
  vi.spyOn(flowApi, "say").mockResolvedValue({ did: "reply", step_id: "s2", item_id: "q1", thread: thread({ probes: [{ ...probe, answer: "是" }] }) } as never)
})
afterEach(() => { cleanup(); vi.restoreAllMocks(); localStorage?.clear?.(); sessionStorage.clear() })

test("Cui asks only when asked, about a quote under the sentence; the answer goes to that question and stays", async () => {
  await open()
  expect(screen.getByText("AUC = 0.82 in students")).toBeVisible()
  expect(flowApi.probe).not.toHaveBeenCalled()
  await click("问我一个问题")
  expect(vi.mocked(flowApi.probe).mock.calls[0].slice(1, 3)).toEqual(["n1", ["AUC = 0.82 in students"]])
  expect(screen.getByText(/你说的是学生吗/)).toBeVisible()
  expect(screen.queryByRole("button", { name: "问我一个问题" })).toBeNull() // one at a time
  fireEvent.change(box(), { target: { value: " 是 " } })
  await act(async () => { fireEvent.keyDown(box(), { key: "Enter" }) })
  expect(vi.mocked(flowApi.say).mock.calls[0][1]).toMatchObject({ text: " 是 ", polishing: "n1", probe_id: "q1", quotes: ["AUC = 0.82 in students"] })
  expect(screen.getByText("是", { selector: ".fl-mine" })).toBeVisible()
  expect(screen.getByRole("button", { name: "问我一个问题" })).toBeVisible()
})

test("a question left from before shows, and typing does not answer it until the user says so", async () => {
  vi.mocked(flowApi.thing).mockResolvedValue(thing({ probes: [probe] }) as never)
  vi.mocked(flowApi.say).mockResolvedValue({ did: "note", step_id: "s3", item_id: "n2", thread: thread({ probes: [probe] }) } as never)
  await open()
  expect(screen.getByText(/你说的是学生吗/)).toBeVisible()
  fireEvent.change(box(), { target: { value: "另一句话" } })
  await act(async () => { fireEvent.keyDown(box(), { key: "Enter" }) })
  expect(vi.mocked(flowApi.say).mock.calls[0][1]).toMatchObject({ probe_id: null, polishing: null })
  await click("回答")
  fireEvent.change(box(), { target: { value: "是" } })
  await act(async () => { fireEvent.keyDown(box(), { key: "Enter" }) })
  expect(vi.mocked(flowApi.say).mock.calls[1][1]).toMatchObject({ probe_id: "q1", polishing: "n1" })
})

test("a failed search for the opposite says so, and never that none was found; a near paper is not shown as the opposite", async () => {
  const against = { contrary: "换人也行", papers: [], failures: [{ stage: "search", query: "q", reason: "ReadTimeout" }] }
  vi.spyOn(flowApi, "oppose").mockRejectedValueOnce(new Error("x")).mockResolvedValueOnce({ did: "oppose", step_id: null, item_id: "n1", thread: thread({ against }) } as never)
    .mockResolvedValueOnce({ did: "oppose", step_id: null, item_id: "n1", thread: thread({ against: { ...against, failures: [], papers: [{ ...card("phones at home", "done_opposite"), diff: "量的是用手机" }] } }) } as never)
  await open()
  await click("有人反对吗")
  expect(screen.getByText(/没查成：/)).toBeVisible()
  await click("再试一次")
  expect(screen.getByText(/没查成（ReadTimeout），不能当作没有/)).toBeVisible()
  expect(screen.queryByText(/没找到反对的/)).toBeNull()
  await act(async () => { fireEvent.click(within(screen.getByLabelText("有人反对吗")).getByRole("button", { name: "再查一次" })) })
  expect(screen.getByText("相近的有人做过，结果和你说的不一样：Müller 等 2021")).toBeVisible()
  expect(screen.getByText("差在：量的是用手机")).toBeVisible()
})

test("a grey command stops being offered after the user has run it three times; 「X 是什么」 counts as one", () => {
  for (const w of ["AUC", "PHQ-9"]) use(`${w} 是什么`)
  expect(tired("RMSE 是什么")).toBe(false)
  use("RMSE 是什么")
  expect([tired("CI 是什么"), tired("有人反对吗")]).toEqual([true, false])
})
