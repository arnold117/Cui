import { cleanup, render, screen } from "@testing-library/react"
import { afterEach, expect, test, vi } from "vitest"
import type { Check } from "./api"
import { CheckView, verdict } from "./Check"

afterEach(cleanup)
const span = (status: string, text = "半句", papers: object[] = []) => ({ status, text, papers })
const check = (over: object): Check => ({ skipped: false, topic: "", spans: [], whole: [], all_spans_done: false, failures: [], ...over }) as Check

test("a quick look never says nobody did it, and a failed search never looks like nothing found", () => {
  expect(verdict(check({ spans: [span("not_found_quick")] }))).toBe("快速查了一遍，没看到，还不能下结论")
  expect(verdict(check({ spans: [span("done"), span("search_failed")] }))).toBe("没查全，还不能下结论")
  expect(verdict(check({ spans: [span("done", "a", [{ this_paper: false, relation: "done_same" }]), span("near")] }))).toBe("有一部分有人做过")
  expect(verdict(check({ spans: [span("done"), span("done")], all_spans_done: true }))).toBe("每一半都有人做过，但没看到一篇同时做的")
  expect(verdict(check({ spans: [span("done", "a", [{ this_paper: true, relation: "done_same" }]), span("near")] }))).toBe("有一部分，你在读的这篇里就有")
  expect(verdict(check({ whole: [{ opposite: true }] }))).toBe("整句有人做过，结果和你说的不一样")
})

test("every 有人做过 shows the sentence it rests on and the way to it; failures are listed", () => {
  const card = { title: "Phones", cite: "Müller 等 2021", url: "https://x/1", doi: "10.1/x", identified: true, seen: "part", this_paper: false, relation: "done_same", quote: "accuracies only slightly higher than chance", diff: "" }
  render(<CheckView check={check({ spans: [span("done", "半句", [card])], failures: [{ stage: "search", query: "q", reason: "ReadTimeout" }] })} onAgain={vi.fn()} onRead={vi.fn()} />)
  expect(screen.getByText(card.quote)).toBeVisible()
  expect(screen.getByRole("link", { name: "打开原文" })).toHaveAttribute("href", card.url)
  expect(screen.getByText(/有 1 次没查成（ReadTimeout）/)).toBeVisible()
})
