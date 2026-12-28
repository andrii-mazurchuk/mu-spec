import { expect, test } from "bun:test"
import { termsIn } from "../components/ui/topic"
import { freeSrcdoc } from "./free"
import { adapt, backlinksOf, diffSlice, framed, plural, runLine, scope, type COverview, type CGeneration } from "./view"

const T = new Date(2026, 10, 24, 7, 40).getTime() / 1000
const overview: COverview = {
  status: { sound: true, complete: false, clean: false, findings: 559, cosmetic: 183, by_kind: { split_ownership: 550, unknown_member: 3 }, unserved: 0, unassigned_tests: 7, waiting: 2, stale_pages: 1 },
  layers: { I: 12, B: 45, A: 56, S: 76, T: 545 },
  intent_entries: [{ id: "I-01", title: "Answer the topic empirically" }],
  slices: [
    { name: "swarm-algorithms", entries: 47, layers: { B: 12, A: 15, S: 20 }, reached: "S", tests: 131, line: "The three controllers.", explained: { data_flow: true, info_flow: true, gates: false }, stale: [{ cite: "A-127", now: "A-201", area: "swarm-algorithms" }] },
    { name: "run-record", entries: 31, layers: { B: 6, A: 9, S: 16 }, reached: "S", tests: 40, line: null, explained: null, stale: [] },
  ],
  intent: { headline: "A drone swarm", body: ["It flies."], cites: ["I-01"], stale: [] },
  topics: [{ id: "t1", title: "Drone simulation", line: "Five drones.", illustration: true, touches: ["swarm-algorithms"], stale: [] }],
  generation: { n: 2, at: T, covered: ["swarm-algorithms"], topics_covered: ["t1"], complete: true },
  unread: { generations: 1, changes: 1 },
  read_mark: { n: 1, at: T },
  pending: { regenerate: "vr-4" },
  in_progress: { n: 3, done: 2, total: 5 },
}
const gens: CGeneration[] = [
  { n: 2, at: T, covered: ["swarm-algorithms"], in_response_to: "vr-3", read_at: null, changes: [{ area: "swarm-algorithms", text: "A late estimate is rejected.", cites: ["A-127"], scope: { layers: ["B"], entries: 3, areas: ["swarm-algorithms"] } }] },
  { n: 1, at: T - 3600, covered: ["swarm-algorithms"], in_response_to: null, read_at: T, changes: [] },
]
const slot = { n: 2, stale: [], value: { responsibility: { body: ["Old."], cites: ["B-06"] }, info_flow: { nodes: [{ label: "a" }, { label: "b" }], edges: [{ label: "x" }], cites: ["B-19"] }, rules: [{ name: "Admission", says: "drop", cites: ["B-20"] }] } }

test("adapt: the overview, generations and slots become what the pages draw", () => {
  const v = adapt("dark", overview, { "slice:swarm-algorithms": slot }, gens, null)
  expect(v.generated).toEqual({ n: 2, at: "24 Nov 07:40", covered: "1 slice, 1 topic", open: false })
  expect(v.status.split).toBe(550)
  expect(v.status.other).toBe("unknown_member 3")
  expect(v.slices[0]).toMatchObject({ id: "swarm-algorithms", layers: [12, 15, 20], slots: { dataFlow: true, infoFlow: true, gates: false }, stale: "cites A-127, superseded since: swarm-algorithms changed" })
  expect(v.slices[1].summary).toBe("")
  expect(v.unread.map(g => g.n)).toEqual([2])
  expect(v.generations[0].changes[0].scope).toBe("B · 3 entries · swarm-algorithms only")
  expect(v.firstAt).toBe(v.generations[1].at)
  expect(v.sliceDetail["swarm-algorithms"].infoFlow?.nodes.length).toBe(2)
  expect(v.pendingRegenerate).toBe("vr-4")
  expect(v.layerTotals[4]).toEqual(["T", 545])
})

test("scope names every area unless the change stays in its own", () => {
  expect(scope({ layers: ["B", "S"], entries: 1, areas: ["a", "b"] }, "a")).toBe("B, S · 1 entry · a, b")
})

test("diffSlice marks changed, added and removed parts; unchanged sections are not changed", () => {
  const was = { responsibility: ["Old."], respCites: [], infoFlow: { nodes: [{ label: "a" }, { label: "b" }], edges: [{ label: "x" }], cites: [] }, rules: [{ name: "Admission", says: "drop", cites: [] }, { name: "Gone", says: "g", cites: [] }] }
  const now = { responsibility: ["New.", "Added."], respCites: [], infoFlow: { nodes: [{ label: "a" }, { label: "c" }], edges: [{ label: "x" }], cites: [] }, rules: [{ name: "Admission", says: "reject", cites: [] }, { name: "Window", says: "w", cites: [] }] }
  const s = diffSlice(was, now)
  const prose = s.find(x => x.title === "Responsibility")!, flow = s.find(x => x.title === "Information flow")!, rules = s.find(x => x.title === "Rules, values and edge cases")!
  expect(prose.kind === "prose" && prose.paras.map(p => p.mark)).toEqual(["changed", "added"])
  expect(flow.kind === "diagram" && [flow.nodes[1].mark, flow.nodes[1].was, flow.note]).toEqual(["changed", "b", "1 node changed"])
  expect(rules.kind === "rules" && rules.rows.map(r => r.mark)).toEqual(["changed", "added", "removed"])
  expect(diffSlice(now, now).every(x => !x.changed)).toBe(true)
})

test("every illustration frame starts with the no-network policy, whatever the model wrote", () => {
  const doc = framed('<meta http-equiv="Content-Security-Policy" content="default-src *"><script>fetch("https://x")</script>')
  expect(doc.indexOf("Content-Security-Policy")).toBeLessThan(doc.indexOf("default-src *"))
  expect(doc.startsWith(`<meta http-equiv="Content-Security-Policy" content="default-src 'none';`)).toBe(true)
})

test("plural agrees", () => {
  expect([plural(0, "generation"), plural(1, "generation"), plural(2, "topic page")]).toEqual(["0 generations", "1 generation", "2 topic pages"])
})

test("v3: an open run reaches the page; topics_covered counts topics", () => {
  const v = adapt("dark", overview, {}, [], null)
  expect(v.inProgress).toEqual({ n: 3, done: 2, total: 5 })
  expect(v.generated?.covered).toBe("1 slice, 1 topic")
})

test("an open run never calls a slots item a page", () => {
  expect(runLine({ n: 3, done: 2, total: 8, slots_done: true, pages_done: 1, pages_total: 7 })).toBe("generation 3 in progress · slots done · 1 of 7 pages")
  expect(runLine({ n: 4, done: 0, total: 1, slots_done: false, pages_done: 0, pages_total: 0 })).toBe("generation 4 in progress · slots pending")
  expect(runLine({ n: 5, done: 2, total: 8 })).toBe("generation 5 in progress · 2 of 8 items")
  expect(adapt("dark", { ...overview, generation: { ...overview.generation!, complete: false } }, {}, [], null).generated?.open).toBe(true)
})

test("a run that wrote no pages says it covered the overview only", () => {
  expect(adapt("dark", { ...overview, generation: { ...overview.generation!, covered: [], topics_covered: [] } }, {}, [], null).generated?.covered).toBe("the overview only")
})

test("v4: a slice slot in the topic shape becomes its topic page; section stale and backlinks come from mu-spec", () => {
  const page = { lead: { question: "Why?", answer: "Because.", cites: ["B-1"] }, sections: [
    { question: "How?", caption: "So.", cites: ["B-2"], details: "", visual: { mode: "diagram", title: "A map" } },
    { question: "Which?", caption: "These.", cites: ["S-4"], details: "", noVisual: { reason: "two numbers" } }], links: [{ target: "gone", why: "was related" }] }
  const legacy = { responsibility: { body: ["Old."], cites: ["B-9"] }, rules: [] }
  const v = adapt("p", overview, {
    "slice:swarm-algorithms": { n: 2, value: page, stale: [], section_stale: [[{ cite: "B-2", now: "B-3", area: "swarm-algorithms" }], []], removed_links: ["gone"], backlinks: [{ from: "t1", why: null }] },
    "slice:run-record": { n: 2, value: legacy, stale: [] },
  }, [], null)
  const t = v.topicPages["swarm-algorithms"]
  expect(t.v4!.sections[0].stale).toContain("B-2")
  expect(t.v4!.sections[1].stale).toBeUndefined()
  expect(t.v4!.sections[1].noVisual).toBe("two numbers")
  expect(t.v4!.removed).toEqual(["gone"])
  expect(v.sliceDetail["run-record"].responsibility).toEqual(["Old."])
  expect(v.topicPages["run-record"]).toBeUndefined()
  expect(backlinksOf(v.topicPages, "swarm-algorithms")[0].from).toBe("t1")
})

test("glossary: a page lists the terms its text uses, whole words in any case, in glossary order", () => {
  const terms = [{ term: "leader", means: "", cites: [] }, { term: "admission window", means: "", cites: [] }, { term: "run", means: "", cites: [] }]
  expect(termsIn(terms, "The Admission Window decides; the leader leads.").map(t => t.term)).toEqual(["leader", "admission window"])
  expect(termsIn(terms, "a rerun is not a running start")).toEqual([])
})

test("v6: a slot holding {html} is a free page; its srcdoc puts the CSP first and only plain colours after the page", () => {
  const v = adapt("p", overview, { "slice:swarm-algorithms": { n: 3, value: { html: "<h1>Swarm</h1>" }, stale: [] } }, [], null)
  expect(v.topicPages["swarm-algorithms"].html).toBe("<h1>Swarm</h1>")
  const doc = freeSrcdoc("<h1>x</h1>", { dark: true, tokens: { bg: "#0c1016", fg: "red}body{display:none", teal: "oklch(0.7 0.1 200)" } })
  expect(doc.startsWith("<meta http-equiv=\"Content-Security-Policy\"")).toBe(true)
  expect(doc).toContain("--bg:#0c1016"); expect(doc).toContain("--teal:oklch(0.7 0.1 200)"); expect(doc).not.toContain("display:none")
  expect(doc.indexOf("<h1>x</h1>")).toBeLessThan(doc.indexOf(":root{"))
})
