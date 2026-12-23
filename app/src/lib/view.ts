// The spec view's data: mu-spec's view endpoints (docs/SPEC_VIEW_CONTRACT.md v2 in the mu-spec repo) adapted to what the
// pages draw. Every request is RELATIVE (no leading slash): framed by the node's proxy, it lands inside the unit's prefix.
// mu-spec computes every number; the generation's sessions write the slots; the page only computes version differences.

import { write } from "@/lib/api"

// ---------- what the pages draw ----------
export type Mark = "added" | "removed" | "changed"
export type Node = { label: string; mark?: Mark; was?: string }
export type Edge = { label: string; mark?: Mark; was?: string }
export type Rule = { name: string; says: string; cites: string[]; mark?: Mark; was?: string }
export type Diagram = { nodes: Node[]; edges: Edge[]; cites: string[] }
export type Slots = { dataFlow: boolean; infoFlow: boolean; gates: boolean }
/** One slice: `id` is its name (the address of its subpage); `layers` is [B, A, S]. */
export type Slice = { id: string; name: string; entries: number; summary: string; slots: Slots; stale?: string; layers?: [number, number, number]; tests?: number }
export type Change = { slice: string; text: string; scope: string; cites: string[] }
export type Generation = { n: number; at: string; note: string; read?: string; changes: Change[] }
export type Behaviour = { id: string; says: string; slice?: string; tests: number | null }
export type Status = { sound: boolean; complete: boolean; clean: boolean; findings: number; split: number; cosmetic: number; other: string; unserved: number; unassignedTests: number; waiting: number; staleSubpages: number }
export type IntentText = { headline: string; body: string[]; cites: string[]; from: string }
export type Topic = { id: string; title: string; illustration: boolean; line: string; touches: string[]; stale?: string }
export type Block =
  | { type: "text"; title: string; body: string[]; cites: string[] }
  | { type: "diagram"; title: string; nodes: Node[]; edges: Edge[]; cites: string[] }
  | { type: "rules"; title: string; rows: Rule[] }
export type TopicPage = { id: string; title: string; blocks: Block[]; illustration?: { srcdoc: string; controls: string }; stale?: string }
export type SliceDetail = { responsibility: string[]; respCites: string[]; dataFlow?: Diagram; infoFlow?: Diagram; gates?: Rule[]; rules: Rule[]; stale?: string }

/** Everything the eight pages draw, for one project, as of one load. */
export type View = {
  project: string
  /** the latest generation; `open` while its run is still filling (v3 `complete: false`) */
  generated: { n: number; at: string; covered: string; open?: boolean } | null
  firstAt: string | null
  readMark: string | null
  status: Status
  layerTotals: [string, number][]
  intentEntries: [string, string][]
  intent: IntentText | null
  intentStale?: string
  slices: Slice[]
  generations: Generation[]
  unread: Generation[]
  topics: Topic[]
  sliceDetail: Record<string, SliceDetail>
  topicPages: Record<string, TopicPage>
  behaviours: Behaviour[]
  behaviourTotal: number
  pendingRegenerate: string | null
  /** a generation run that is open: its number and how many of its pages are written */
  inProgress: { n: number; done: number; total: number; slots_done?: boolean; pages_done?: number; pages_total?: number } | null
  /** reads that failed while the overview answered: the pages they feed say so (partial) */
  failed: string[]
}

// ---------- what mu-spec answers (contract v2) ----------
type CStale = { cite: string; now: string; area: string }
type CDiagram = { nodes: { label: string }[]; edges: { label: string }[]; cites: string[] }
type CRule = { name: string; says: string; cites: string[] }
type CSlice = { responsibility: { body: string[]; cites: string[] }; data_flow?: CDiagram; info_flow?: CDiagram; gates?: CRule[]; rules: CRule[] }
type CBlock = { type: "text"; title: string; body: string[]; cites: string[] } | ({ type: "diagram"; title: string } & CDiagram) | { type: "rules"; title: string; rows: CRule[] }
type CTopic = { blocks: CBlock[]; illustration?: { srcdoc: string; controls: string } }
export type CSlot<T = unknown> = { n: number; value: T; stale: CStale[] }
export type COverview = {
  status: { sound: boolean; complete: boolean; clean: boolean; findings: number; cosmetic: number; by_kind: Record<string, number>; unserved: number; unassigned_tests: number; waiting: number; stale_pages: number }
  layers: Record<string, number>
  intent_entries: { id: string; title: string }[]
  slices: { name: string; entries: number; layers: { B: number; A: number; S: number }; reached: string | null; tests: number; line: string | null; explained: { data_flow: boolean; info_flow: boolean; gates: boolean } | null; stale: CStale[] }[]
  intent: { headline: string; body: string[]; cites: string[]; stale: CStale[] } | null
  topics: { id: string; title: string; line: string; illustration: boolean; touches: string[]; stale: CStale[] }[]
  generation: { n: number; at: number; covered: string[]; topics_covered?: string[]; complete?: boolean } | null
  /** v3: the open run, while one is: generation n, k of m pages written */
  in_progress?: { n: number; done: number; total: number; slots_done?: boolean; pages_done?: number; pages_total?: number } | null
  unread: { generations: number; changes: number }
  read_mark: { n: number; at: number | null }
  pending: { regenerate: string | null }
}
export type CGeneration = { n: number; at: number; covered: string[]; topics_covered?: string[]; complete?: boolean; run?: string; in_response_to: string | null; changes: { area: string; text: string; cites: string[]; scope: { layers: string[]; entries: number; areas: string[] } }[]; read_at: number | null }
export type CCoverage = { behaviours: { id: string; title: string; slice: string | null; tests: number }[]; untested: number; total: number; unassigned_tests: number }

// ---------- formatting ----------
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
const two = (n: number) => String(n).padStart(2, "0")
/** "24 Nov 07:40" (local time), as every page writes a moment. */
export const at = (t: number) => { const d = new Date(t * 1000); return `${d.getDate()} ${MONTHS[d.getMonth()]} ${two(d.getHours())}:${two(d.getMinutes())}` }
export const day = (t: number) => { const d = new Date(t * 1000); return `${d.getDate()} ${MONTHS[d.getMonth()]}` }
export const clock = (d = new Date()) => `${two(d.getHours())}:${two(d.getMinutes())}`
/** An open run, as the overview says it: "generation 3 in progress · slots done · 1 of 7 pages" (Andrey: k of m pages).
 *  Without the slots/pages split it counts items, so a slots item is never called a page. */
export const runLine = (r: { n: number; done: number; total: number; slots_done?: boolean; pages_done?: number; pages_total?: number }) =>
  `generation ${r.n} in progress · ${r.pages_total === undefined ? `${r.done} of ${plural(r.total, "item")}` : `slots ${r.slots_done ? "done" : "pending"}${r.pages_total ? ` · ${r.pages_done ?? 0} of ${plural(r.pages_total, "page")}` : ""}`}`

/** Why a slot is stale, in one line: "cites B-18, superseded since: run-record changed" (+ how many more). */
export const staleReason = (s: CStale[]) => s.length ? `cites ${s[0].cite}, superseded since: ${s[0].area} changed${s.length > 1 ? ` (and ${s.length - 1} more)` : ""}` : undefined
/** "1 slice", "2 slices", "0 topic pages": a count and its noun, agreed. */
export const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`
/** A generation as every page names it: its time and its number, so two in the same minute stay apart. */
export const genLabel = (g: { n: number; at: string }) => `${g.at} (#${g.n})`

// The illustration frame's own policy, first in every srcdoc (contract v2, tier 3): no network, no frames, no forms;
// only the frame's inline script and style run. A later policy in the model's code can only narrow it, never widen it.
export const FRAME_CSP = `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:">`
export const framed = (srcdoc: string) => FRAME_CSP + srcdoc
/** "B, S · 4 entries · experiment-definition, run-record"; one area reads "… only" when it is the change's own. */
export const scope = (s: CGeneration["changes"][number]["scope"], area: string) =>
  `${s.layers.join(", ")} · ${s.entries} ${s.entries === 1 ? "entry" : "entries"} · ${s.areas.length === 1 && s.areas[0] === area ? `${area} only` : s.areas.join(", ")}`
/** What a generation covered: "1 slice, 1 topic". Topics come from v3's topics_covered, else from "topic:" names. */
const covered = (names: string[], topics?: string[]) => { const t = topics?.length ?? names.filter(n => n.startsWith("topic:")).length, s = names.filter(n => !n.startsWith("topic:")).length; return !s && !t ? "the overview only" : `${plural(s, "slice")}${t ? `, ${plural(t, "topic")}` : ""}` }

// ---------- adapters (pure; tested in view.test.ts) ----------
const diagram = (d?: CDiagram): Diagram | undefined => d && { nodes: d.nodes.map(n => ({ label: n.label })), edges: d.edges.map(e => ({ label: e.label })), cites: d.cites }
export const sliceDetail = (s: CSlot<CSlice>): SliceDetail => ({
  responsibility: s.value.responsibility.body, respCites: s.value.responsibility.cites,
  dataFlow: diagram(s.value.data_flow), infoFlow: diagram(s.value.info_flow), gates: s.value.gates, rules: s.value.rules, stale: staleReason(s.stale),
})
export const topicPage = (id: string, title: string, s: CSlot<CTopic>): TopicPage => ({
  id, title, stale: staleReason(s.stale), illustration: s.value.illustration,
  blocks: s.value.blocks.map(b => b.type === "diagram" ? { type: "diagram", title: b.title, ...diagram(b)! } : b),
})
export const generation = (g: CGeneration): Generation => ({
  n: g.n, at: at(g.at), read: g.read_at ? at(g.read_at) : undefined,
  note: `${g.read_at ? `read ${at(g.read_at)}` : "unread"} · covered ${covered(g.covered, g.topics_covered)}`,
  changes: g.changes.map(c => ({ slice: c.area, text: c.text, cites: c.cites, scope: scope(c.scope, c.area) })),
})

export function adapt(project: string, o: COverview, pages: Record<string, CSlot<any>>, gens: CGeneration[], cov: CCoverage | null, failed: string[] = []): View {
  const kinds = Object.entries(o.status.by_kind).sort((a, b) => b[1] - a[1])
  const split = o.status.by_kind.split_ownership ?? 0
  const slices: Slice[] = o.slices.map(s => ({
    id: s.name, name: s.name, entries: s.entries, summary: s.line ?? "", stale: staleReason(s.stale), tests: s.tests,
    slots: { dataFlow: !!s.explained?.data_flow, infoFlow: !!s.explained?.info_flow, gates: !!s.explained?.gates },
    layers: [s.layers.B, s.layers.A, s.layers.S],
  }))
  const generations = gens.map(generation)
  const sliceDetailOf: Record<string, SliceDetail> = {}, topicPages: Record<string, TopicPage> = {}
  for (const [k, slot] of Object.entries(pages)) {
    if (k.startsWith("slice:")) sliceDetailOf[k.slice(6)] = sliceDetail(slot)
    if (k.startsWith("topic:")) { const id = k.slice(6); topicPages[id] = topicPage(id, o.topics.find(t => t.id === id)?.title ?? id, slot) }
  }
  const first = gens.length ? gens[gens.length - 1] : null
  return {
    project,
    generated: o.generation && { n: o.generation.n, at: at(o.generation.at), covered: covered(o.generation.covered, o.generation.topics_covered), open: o.generation.complete === false },
    inProgress: o.in_progress ?? null,
    firstAt: first && at(first.at),
    readMark: o.read_mark.at ? day(o.read_mark.at) : null,
    status: {
      sound: o.status.sound, complete: o.status.complete, clean: o.status.clean, findings: o.status.findings, split, cosmetic: o.status.cosmetic,
      other: kinds.filter(([k]) => k !== "split_ownership").map(([k, n]) => `${k} ${n}`).join(" · "),
      unserved: o.status.unserved, unassignedTests: o.status.unassigned_tests, waiting: o.status.waiting, staleSubpages: o.status.stale_pages,
    },
    layerTotals: ["I", "B", "A", "S", "T"].map(l => [l, o.layers[l] ?? 0] as [string, number]),
    intentEntries: o.intent_entries.map(e => [e.id, e.title]),
    intent: o.intent && { headline: o.intent.headline, body: o.intent.body, cites: o.intent.cites, from: `${o.layers.I ?? 0} intent and ${o.layers.B ?? 0} behaviour entries` },
    intentStale: o.intent ? staleReason(o.intent.stale) : undefined,
    slices,
    generations,
    unread: generations.filter(g => !g.read && g.changes.length),
    topics: o.topics.map(t => ({ id: t.id, title: t.title, line: t.line, illustration: t.illustration, touches: t.touches, stale: staleReason(t.stale) })),
    sliceDetail: sliceDetailOf,
    topicPages,
    behaviours: cov ? cov.behaviours.map(b => ({ id: b.id, says: b.title, slice: b.slice ?? undefined, tests: b.tests })) : [],
    behaviourTotal: cov?.total ?? 0,
    pendingRegenerate: o.pending.regenerate,
    failed,
  }
}

// ---------- version differences (computed by the page from two stored versions, never by the model) ----------
export type Para = { text: string; was?: string; mark?: Mark }
export type Section =
  | { kind: "prose"; title: string; paras: Para[]; cites: string[]; changed: boolean }
  | { kind: "diagram"; title: string; nodes: Node[]; edges: Edge[]; cites: string[]; changed: boolean; note: string }
  | { kind: "rules"; title: string; rows: Rule[]; changed: boolean; note: string }

function byIndex<T extends { label: string }>(was: T[], now: T[]): (T & { mark?: Mark; was?: string })[] {
  const out: (T & { mark?: Mark; was?: string })[] = now.map((x, i) => i >= was.length ? { ...x, mark: "added" as const } : was[i].label === x.label ? { ...x } : { ...x, mark: "changed" as const, was: was[i].label })
  for (let i = now.length; i < was.length; i++) out.push({ ...was[i], mark: "removed" })
  return out
}
export function diffParas(was: string[] | undefined, now: string[]): Para[] {
  if (!was) return now.map(text => ({ text, mark: "added" }))
  const out: Para[] = now.map((text, i) => i >= was.length ? { text, mark: "added" } : was[i] === text ? { text } : { text, was: was[i], mark: "changed" })
  for (let i = now.length; i < was.length; i++) out.push({ text: was[i], mark: "removed" })
  return out
}
export function diffRows(was: Rule[] | undefined, now: Rule[]): Rule[] {
  const old = new Map((was ?? []).map(r => [r.name, r]))
  const out: Rule[] = now.map(r => { const o = old.get(r.name); return !was || !o ? { ...r, mark: "added" } : o.says === r.says ? { ...r } : { ...r, mark: "changed", was: o.says } })
  for (const r of was ?? []) if (!now.some(x => x.name === r.name)) out.push({ ...r, mark: "removed" })
  return out
}
const count = (xs: { mark?: Mark }[], what: string) => {
  const n = (m: Mark) => xs.filter(x => x.mark === m).length
  return (["changed", "added", "removed"] as const).filter(m => n(m)).map(m => `${n(m)} ${what}${n(m) === 1 ? "" : "s"} ${m}`).join(", ")
}
function diagramSection(title: string, was: Diagram | undefined, now: Diagram | undefined): Section | null {
  if (!now && !was) return null
  const d = now ?? was!
  const nodes = now ? (was ? byIndex(was.nodes, now.nodes) : now.nodes.map(n => ({ ...n, mark: "added" as const }))) : was!.nodes.map(n => ({ ...n, mark: "removed" as const }))
  const edges = now ? (was ? byIndex(was.edges, now.edges) : now.edges) : was!.edges
  const note = !was ? "new in this version" : !now ? "removed in this version" : [count(nodes, "node"), count(edges, "edge")].filter(Boolean).join(", ")
  return { kind: "diagram", title, nodes, edges, cites: d.cites, changed: !!note, note }
}
function rulesSection(title: string, was: Rule[] | undefined, now: Rule[] | undefined): Section | null {
  if (!now && !was) return null
  const rows = diffRows(was, now ?? [])
  const note = count(rows, "row")
  return { kind: "rules", title, rows, changed: !!note, note }
}
/** A slice page's sections, compared: what the version page draws in "differences". */
export function diffSlice(was: SliceDetail | undefined, now: SliceDetail): Section[] {
  const paras = diffParas(was?.responsibility, now.responsibility)
  return [
    { kind: "prose", title: "Responsibility", paras, cites: now.respCites, changed: paras.some(p => p.mark) },
    diagramSection("Data flow", was?.dataFlow, now.dataFlow),
    diagramSection("Information flow", was?.infoFlow, now.infoFlow),
    rulesSection("Gates", was?.gates, now.gates),
    rulesSection("Rules, values and edge cases", was?.rules, now.rules),
  ].filter((s): s is Section => !!s)
}
/** The overview's intent, compared. */
export function diffIntent(was: IntentText | null | undefined, now: IntentText): Section[] {
  const paras = diffParas(was ? [was.headline, ...was.body] : undefined, [now.headline, ...now.body])
  return [{ kind: "prose", title: "Intent", paras, cites: now.cites, changed: paras.some(p => p.mark) }]
}
/** A topic page, compared block by block (by position). */
export function diffTopic(was: TopicPage | undefined, now: TopicPage): Section[] {
  return now.blocks.map((b, i) => {
    const o = was?.blocks[i]
    if (b.type === "text") { const paras = diffParas(o?.type === "text" ? o.body : undefined, b.body); return { kind: "prose", title: b.title, paras, cites: b.cites, changed: paras.some(p => p.mark) } as Section }
    if (b.type === "diagram") return diagramSection(b.title, o?.type === "diagram" ? o : undefined, b)!
    return rulesSection(b.title, o?.type === "rules" ? o.rows : undefined, b.rows)!
  })
}

/** What the version page draws: the page compared, its two generations, the sections with their differences. */
export type Gen = { n: number; at: string }
export type VersionData = { page: string; previous: Gen | null; current: Gen; generations: Gen[]; sections: Section[]; stale?: string }

// ---------- reads and writes ----------
export class ReadError extends Error {
  constructor(readonly path: string, readonly status: number) { super(status ? `${path} answered ${status}` : `${path}: mu-spec could not be reached`) }
}
async function get<T>(path: string): Promise<T> {
  let r: Response
  try { r = await fetch(path, { headers: { accept: "application/json" } }) } catch { throw new ReadError(path, 0) }
  if (!r.ok) throw new ReadError(path, r.status)
  return r.json() as Promise<T>
}
const enc = encodeURIComponent
const base = (p: string) => `projects/${enc(p)}/view`

/** One load for every page: the overview is required; pages, generations and coverage degrade and are named in `failed`. */
export async function loadView(project: string): Promise<View> {
  const failed: string[] = []
  const soft = <T,>(path: string, fallback: T) => get<T>(path).catch((e: ReadError) => { if (e.status === 0) throw e; failed.push(path); return fallback })
  const [o, pages, gens, cov] = await Promise.all([
    get<COverview>(`${base(project)}/overview`),
    soft<{ slots: Record<string, CSlot<any>> }>(`${base(project)}/pages`, { slots: {} }),
    soft<{ generations: CGeneration[] }>(`${base(project)}/generations`, { generations: [] }),
    soft<CCoverage | null>(`${base(project)}/coverage`, null),
  ])
  return adapt(project, o, pages.slots, gens.generations, cov, failed)
}
/** Every slot as generation `n` left it (the version page's "previous"). */
export async function loadPagesAsOf(project: string, n: number): Promise<{ sliceDetail: Record<string, SliceDetail>; topicPages: Record<string, TopicPage>; intent: IntentText | null }> {
  const r = await get<{ slots: Record<string, CSlot<any>> }>(`${base(project)}/pages?as_of=${n}`)
  const out = { sliceDetail: {} as Record<string, SliceDetail>, topicPages: {} as Record<string, TopicPage>, intent: null as IntentText | null }
  for (const [k, slot] of Object.entries(r.slots)) {
    if (k.startsWith("slice:")) out.sliceDetail[k.slice(6)] = sliceDetail(slot)
    if (k.startsWith("topic:")) out.topicPages[k.slice(6)] = topicPage(k.slice(6), k.slice(6), slot)
    if (k === "intent") out.intent = { ...(slot.value as IntentText), from: "" }
  }
  return out
}

/** The view's two writes, through the page's one POST helper (lib/api `write`), whose paths mu-spec's /actions declares:
 *  the node's proxy refuses an undeclared path (405). */
export const writeView = {
  regenerate: (p: string) => write.viewRegenerate(p),
  markRead: (p: string, n: number) => write.viewRead(p, n),
}
