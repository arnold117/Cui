import { resolveStorage } from "../research-universe/dialogueDraft"

/** On top of the paper: the outline. */
export type Screen = "outline"
/** What only this browser needs to remember. For a thing: the unfinished line and which paper was in front (`at`, "" = the list).
 *  For each paper of it: the line on its way, the reading place, folded answers, the screen on top of it. */
export interface Local { draft: string; at: string | null; unsent: string; block: number; delta: number; collapsed: string[]; screen: Screen | null }
const EMPTY: Local = { draft: "", at: null, unsent: "", block: 0, delta: 0, collapsed: [], screen: null }

export function readLocal(key: string): Local {
  try { return { ...EMPTY, ...JSON.parse(resolveStorage()?.getItem(`cui-flow:${key}`) ?? "{}") } } catch { return { ...EMPTY } }
}
export function saveLocal(key: string, change: Partial<Local>) {
  try { resolveStorage()?.setItem(`cui-flow:${key}`, JSON.stringify({ ...readLocal(key), ...change })) } catch { /* full or refused: the page still works, only the place is lost */ }
}

/** Grey commands the user has run, across all things: after three they stop being offered. */
const USED = "cui-flow:used"
const used = (): Record<string, number> => { try { return JSON.parse(resolveStorage()?.getItem(USED) ?? "{}") } catch { return {} } }
const kind = (command: string) => command.replace(/^.+ (是什么)$/, "$1") // 「X 是什么」 counts as one command whatever X is
export const tired = (command: string) => (used()[kind(command)] ?? 0) >= 3
export function use(command: string) {
  const all = used()
  try { resolveStorage()?.setItem(USED, JSON.stringify({ ...all, [kind(command)]: (all[kind(command)] ?? 0) + 1 })) } catch { /* only the hint keeps showing */ }
}

/** A thing from when it held one paper kept everything under its own name; that paper is called "first". */
export const spotKey = (workspace: string, ref: string | undefined) => (ref === undefined || ref === "first" ? workspace : `${workspace}/${ref}`)
export const pathTo = (workspace: string, ref: string) => `/flow/${workspace}${ref ? `?paper=${encodeURIComponent(ref)}` : "?list"}`
/** Back to where the user was in that thing. */
export const lastRef = (t: { workspace_id: string; paper: { ref: string } | null }) => readLocal(t.workspace_id).at ?? t.paper?.ref ?? ""
