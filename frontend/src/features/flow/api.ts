import type { components } from "../research-universe/api.gen"
import { request } from "../research-universe/api"

type S = components["schemas"]
export type Block = S["Block"]
export type Place = Required<S["Place"]>
export type Anchor = Place & { quote: string }
export type Check = Omit<Required<S["FlowCheck"]>, "spans"> & { spans: S["FlowCheckSpan"][] }
type Checked = { check: Check | null }
export type Note = Omit<S["Note"], "anchor" | "check" | "before"> & Checked & { anchor: Anchor | null; before: (Omit<S["Before"], "check"> & Checked) | null }
export type Answer = Omit<S["Answer"], "anchor" | "quote" | "usage_quote"> & { anchor: Anchor; quote: Anchor | null; usage_quote: Anchor | null }
export type Thread = { notes: Note[]; answers: Answer[]; written: number; last_step: string | null }
export type Found = S["FoundPaper"]
export type Search = S["Search"]
export type Thing = Omit<S["Thing"], "thread" | "paper"> & { thread: Thread; paper: S["Paper"] | null }
export type Said = Omit<S["Said"], "thread"> & { thread: Thread }
export type InHand = Omit<S["InHand"], "check" | "paper" | "note"> & Checked & { paper: S["PaperName"] | null; note: S["LastNote"] | null }
export type Opened = S["Opened"]
export type Red = S["Red"]
export type Row = NonNullable<S["PlaceCommand"]["row"]>
export type Sentence = Note & { written: string; paper: S["Beside"] | null }
export type Board = Omit<S["Board"], "sentences" | "rows"> & { sentences: Sentence[]; rows: Record<Row, string[]> }
export type SayBody = Omit<S["SayCommand"], "selection" | "pair"> & { selection: Place | null; pair: string[] }

export const newId = () => globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(16).slice(2)}`

async function call<T>(path: string, body?: object | File): Promise<T> {
  try {
    return await request<T>(`/flow${path}`, body && {
      method: "POST",
      headers: { "content-type": body instanceof File ? "application/pdf" : "application/json" },
      body: body instanceof File ? body : JSON.stringify(body),
    })
  } catch (e) {
    if ((e as { status?: number }).status) throw e
    throw new Error("连不上 Cui 的后台，看看它是不是没开。")
  }
}

/** `ref`: the paper in front; "" = none, undefined = the last one opened. */
const at = (id: string, what: string, ref: string | undefined) => `/workspaces/${id}${what}${ref === undefined ? "" : `?paper=${encodeURIComponent(ref)}`}`

export const flowApi = {
  home: () => call<{ things: InHand[]; red?: Red[] }>("/home"),
  thing: (id: string, ref?: string) => call<Thing>(at(id, "", ref)),
  open: (text: string, workspace_id?: string, as?: "find") => call<Opened>("/papers", { command_id: newId(), text, as, ...(workspace_id ? { workspace_id } : {}) }),
  upload: (file: File, workspace_id?: string, paper?: string) => call<Opened>(`/papers/pdf?${new URLSearchParams({ command_id: newId(), name: file.name.slice(0, 300), ...(workspace_id ? { workspace_id, paper: paper ?? "" } : {}) })}`, file),
  say: (id: string, body: SayBody, ref?: string) => call<Said>(at(id, "/say", ref), body),
  find: (id: string, search_id: string, again: boolean) => call<{ searches: Search[] }>(`/workspaces/${id}/find`, { search_id, again }),
  view: (id: string, place: Place, ref?: string) => call<{ view: string; quote: Anchor }>(at(id, "/view", ref), { block: place.block, start: place.start, end: place.end }),
  move: (id: string, note_id: string, place: Place, ref?: string) => call<Said>(at(id, "/move", ref), { command_id: newId(), note_id, place }),
  check: (id: string, note_id: string, again: boolean, ref?: string) => call<Said>(at(id, "/check", ref), { note_id, again }),
  oppose: (id: string, note_id: string, again: boolean, ref?: string) => call<Said>(at(id, "/oppose", ref), { note_id, again }),
  probe: (id: string, note_id: string, quotes: string[], again: boolean, ref?: string) => call<Said>(at(id, "/probe", ref), { command_id: newId(), note_id, quotes, again }),
  probeView: (id: string, probe_id: string, ref?: string) => call<S["ProbeView"]>(at(id, "/probe-view", ref), { probe_id }),
  board: (id: string) => call<Board>(`/workspaces/${id}/board`),
  look: (id: string, what: "pairs" | "rows") => call<Board>(`/workspaces/${id}/board/look`, { what }),
  dismiss: (id: string, a: string, b: string) => call<Board>(`/workspaces/${id}/board/dismiss`, { command_id: newId(), a, b }),
  place: (id: string, note_id: string, row: Row | null, before: string | null) => call<Board>(`/workspaces/${id}/board/place`, { command_id: newId(), note_id, row, before }),
  undo: (id: string, step_id: string, undone: boolean, ref?: string) => call<Said>(at(id, "/undo", ref), { command_id: newId(), step_id, undone }),
}
export const pdfUrl = (paperId: string) => `/api/v2/flow/papers/${paperId}/pdf`
