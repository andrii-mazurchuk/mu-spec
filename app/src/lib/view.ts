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
export type Slice = { id: string; name: string; entries: number; summary: string; slots: Slots; stale?: string; layers?: [number, number, number]; tests?: number
  /** v3.1: which shape its page has. "topic" = a topic page (v4 or the v3.1 blocks), "legacy" = the old slice shape. */
  page?: "topic" | "legacy" | null; reached?: string | null }
export type Change = { slice: string; text: string; scope: string; cites: string[] }
export type Generation = { n: number; at: string; note: string; read?: string; changes: Change[] }
export type Behaviour = { id: string; says: string; slice?: string; tests: number | null }
export type Status = { sound: boolean; complete: boolean; clean: boolean; findings: number; split: number; cosmetic: number; other: string; unserved: number; unassignedTests: number; waiting: number; staleSubpages: number }
/** The project's own words, in the order the story meets them (overview slot `glossary`, 12-26). */
export type Term = { term: string; means: string; cites: string[] }
export type IntentText = { headline: string; body: string[]; cites: string[]; from: string }
/** v3.1: every slice is a topic (kind "slice", id = the slice's name); custom topics sit under a slice or project-wide. */
/** v5: how much of its slice a topic page cites (report only, never a warning). */
export type Coverage = { behaviour: { cited: number; total: number }; architecture: { cited: number; total: number }; missing?: string[] }
export type Topic = { id: string; title: string; illustration: boolean; line: string; touches: string[]; stale?: string; kind?: "slice" | "custom" | "generated"; slice?: string | null; question?: string; coverage?: Coverage }
/** A kit spec (topic-pages KIT.md): agent-written JSON the kit draws, runs and checks inside the locked frame. */
export type KitSpec = { mode: string; title: string; [key: string]: unknown }
/** v4: one sub-question, answered by its visual first; `stale` when one of its cites was superseded. */
export type TopicSection = { question: string; visual?: KitSpec; fallback?: KitSpec; caption?: string; cites: string[]; details?: string; deeper?: string; noVisual?: string; stale?: string }
/** v4: the page teaches one lead question through question sections; links are authored, backlinks computed (backlinksOf). */
/** v5: the page header (title, then these paragraphs and visual, then the lead question as the bridge). */
export type TopicIntro = { body: string[]; visual?: KitSpec; cites: string[] }
export type TopicBody = { intro?: TopicIntro; lead: { question: string; answer: string; cites: string[] }; sections: TopicSection[]; links: { target: string; why: string }[]; removed?: string[]; backlinks?: { from: string; why: string | null }[] }
export type Block =
  | { type: "text"; title: string; body: string[]; cites: string[] }
  | { type: "diagram"; title: string; nodes: Node[]; edges: Edge[]; cites: string[] }
  | { type: "rules"; title: string; rows: Rule[] }
export type TopicPage = { id: string; title: string; blocks: Block[]; illustration?: { srcdoc: string; controls: string }; stale?: string; v4?: TopicBody
  /** v6 (Andrey 12-28): a free page, one self-contained HTML file written with the adopted run-6 prompt */
  html?: string }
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
  glossary: { terms: Term[]; stale?: string } | null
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
/** v4 topic slot (SPEC_VIEW_CONTRACT §3b, 2026-12-26): lead, question sections with kit visuals, authored links. */
type CTopicV4 = { intro?: { body: string[]; visual?: KitSpec; cites: string[] }; lead: { question: string; answer: string; cites: string[] }; sections: { question: string; visual?: KitSpec; fallback?: KitSpec; caption?: string; cites: string[]; details?: string; deeper?: string; noVisual?: { reason: string } }[]; links?: { target: string; why: string }[] }
/** v4 reads mu-spec adds to a page slot (§3b): stale per section, links to topics no longer live, backlinks. */
type CV4Reads = { section_stale?: CStale[][]; removed_links?: string[]; backlinks?: { from: string; why: string | null }[] }
export type CSlot<T = unknown> = { n: number; value: T; stale: CStale[] } & CV4Reads
export type COverview = {
  status: { sound: boolean; complete: boolean; clean: boolean; findings: number; cosmetic: number; by_kind: Record<string, number>; unserved: number; unassigned_tests: number; waiting: number; stale_pages: number }
  layers: Record<string, number>
  intent_entries: { id: string; title: string }[]
  slices: { name: string; entries: number; layers: { B: number; A: number; S: number }; reached: string | null; tests: number; line: string | null; explained: { data_flow: boolean; info_flow: boolean; gates: boolean } | null; stale: CStale[]; page?: "topic" | "legacy" | null }[]
  intent: { headline: string; body: string[]; cites: string[]; stale: CStale[] } | null
  glossary?: { terms: Term[]; stale: CStale[] } | null
  topics: { id: string; title: string; line: string; illustration: boolean; touches: string[]; stale: CStale[]; page?: string; kind?: "slice" | "custom" | "generated"; slice?: string | null; question?: string; coverage?: Coverage }[]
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
const isV4 = (v: unknown): v is CTopicV4 => !!v && typeof v === "object" && Array.isArray((v as CTopicV4).sections)
export const topicPage = (id: string, title: string, s: CSlot<CTopic | CTopicV4 | { html: string }>): TopicPage => {
  const v = s.value
  if (v && typeof v === "object" && typeof (v as { html?: unknown }).html === "string") return { id, title, stale: staleReason(s.stale), blocks: [], html: (v as { html: string }).html }
  if (isV4(v)) return {
    id, title, stale: staleReason(s.stale), blocks: [],
    v4: {
      intro: v.intro, lead: v.lead, links: v.links ?? [], removed: s.removed_links, backlinks: s.backlinks,
      // a section is stale when mu-spec says so (its cites, part and scenario entries: section_stale), else when one of its cites was superseded (C10)
      sections: v.sections.map((x, i) => ({ question: x.question, visual: x.visual, fallback: x.fallback, caption: x.caption, cites: x.cites, details: x.details, deeper: x.deeper, noVisual: x.noVisual?.reason,
        stale: staleReason(s.section_stale?.[i] ?? s.stale.filter(t => x.cites.includes(t.cite))) })),
    },
  }
  const b3 = v as CTopic
  return { id, title, stale: staleReason(s.stale), illustration: b3.illustration, blocks: b3.blocks.map(b => b.type === "diagram" ? { type: "diagram", title: b.title, ...diagram(b)! } : b) }
}
/** A slice slot in the old slice shape (v3) or in the topic shape (v3.1 blocks, v4). */
const isSliceShape = (v: unknown) => !!v && typeof v === "object" && "responsibility" in (v as object)
/** Backlinks, computed from every loaded page's authored links (S04): who links to `id`, and why. */
export const backlinksOf = (pages: Record<string, TopicPage>, id: string): { from: string; title: string; why: string }[] =>
  // mu-spec serves them (§3b: links, deeper and node hrefs); computed here only when it has not
  pages[id]?.v4?.backlinks ? pages[id].v4!.backlinks!.map(b => ({ from: b.from, title: pages[b.from]?.title ?? b.from, why: b.why ?? "links here from one of its diagrams" })) :
  Object.values(pages).flatMap(p => p.id === id || !p.v4 ? [] : [
    ...p.v4.links.filter(l => l.target === id).map(l => ({ from: p.id, title: p.title, why: l.why })),
    // a visual's deeper link counts too (C11): the deeper topic lists the page it came from
    ...p.v4.sections.filter(x => x.deeper === id && !p.v4!.links.some(l => l.target === id)).slice(0, 1).map(x => ({ from: p.id, title: p.title, why: `goes deeper from "${x.question}"` })),
  ])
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
    layers: [s.layers.B, s.layers.A, s.layers.S], page: s.page, reached: s.reached,
  }))
  const generations = gens.map(generation)
  const sliceDetailOf: Record<string, SliceDetail> = {}, topicPages: Record<string, TopicPage> = {}
  for (const [k, slot] of Object.entries(pages)) {
    const id = k.slice(6), title = o.topics.find(t => t.id === id)?.title ?? id
    if (k.startsWith("slice:")) { if (isSliceShape(slot.value)) sliceDetailOf[id] = sliceDetail(slot); else topicPages[id] = topicPage(id, title, slot) }
    if (k.startsWith("topic:")) topicPages[id] = topicPage(id, title, slot)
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
    glossary: o.glossary ? { terms: o.glossary.terms, stale: staleReason(o.glossary.stale ?? []) } : null,
    slices,
    generations,
    unread: generations.filter(g => !g.read && g.changes.length),
    topics: o.topics.map(t => ({ id: t.id, title: t.title, line: t.line, illustration: t.illustration, touches: t.touches ?? [], stale: staleReason(t.stale ?? []), kind: t.kind, slice: t.slice, question: t.question, coverage: t.coverage })),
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
  if (now.v4) {
    // v4: the lead, then each section by position: its caption and explanation compared as text; a changed visual is named
    const w = was?.v4, lead = diffParas(w && [w.lead.question, w.lead.answer], [now.v4.lead.question, now.v4.lead.answer])
    return [{ kind: "prose", title: "Lead question", paras: lead, cites: now.v4.lead.cites, changed: lead.some(p => p.mark) } as Section,
      ...now.v4.sections.map((x, i) => {
        const o = w?.sections[i], paras = diffParas(o && [o.question, o.caption ?? "", o.details ?? ""].filter(Boolean), [x.question, x.caption ?? "", x.details ?? ""].filter(Boolean))
        const visual = !!w && JSON.stringify(o?.visual) !== JSON.stringify(x.visual)
        return { kind: "prose", title: `Section ${i + 1}${visual ? " · its visual changed" : ""}`, paras, cites: x.cites, changed: visual || paras.some(p => p.mark) } as Section
      })]
  }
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
    if (k.startsWith("slice:")) { if (isSliceShape(slot.value)) out.sliceDetail[k.slice(6)] = sliceDetail(slot); else out.topicPages[k.slice(6)] = topicPage(k.slice(6), k.slice(6), slot) }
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
