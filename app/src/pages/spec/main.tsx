import { PageFrame } from "./frame"
import { useState } from "react"
import { Panel, GenerationLine, PageHub, TopicList, StatusStrip, IntentPresentation, IntentList, ChangeList, SliceIndex } from "@/components/ui/spec"
import { StateBlock } from "@/components/ui/state-block"
import { Glossary } from "@/components/ui/topic"
import { useView, type Loaded } from "@/lib/view-store"
import { plural, runLine, writeView, type Slice, type View } from "@/lib/view"

export const HREF = {
  main: "#/overview", changes: "#/changes", slices: "#/slices", topics: "#/topics", view: (v: string) => `#/${v}`, slice: (name: string) => `#/slice?slice=${encodeURIComponent(name)}`, topic: (id: string) => `#/topic?page=${encodeURIComponent(id)}`, matrix: "#/matrix",
  // a change whose area is "project" is the overview's: its link opens the overview, its comparison the intent
  sliceByName: (name: string) => name === "project" ? "#/overview" : `#/slice?slice=${encodeURIComponent(name)}`,
  // an entry opens in mu-spec's Read view, filtered to it in its own layer (the layer is the id's prefix)
  cite: (id: string) => `#/read?q=${encodeURIComponent(id)}&layer=${encodeURIComponent(id[0])}`,
  version: (page: string) => `#/version?page=${encodeURIComponent(page)}`, compareByName: (name: string) => `#/version?page=${encodeURIComponent(name === "project" ? "intent" : name)}`,
  readIntent: "#/read?layer=I",
}
export const OVERVIEW = { label: "Overview", href: HREF.main }, SLICES_AT = { label: "All slices", href: HREF.slices }, TOPICS_AT = { label: "All topics", href: HREF.topics }

/** A view with nothing in it: what a page draws around its skeletons before mu-spec's first answer. */
export const NOTHING: View = {
  project: "", generated: null, firstAt: null, readMark: null, layerTotals: [], intentEntries: [], intent: null, glossary: null, slices: [], generations: [], unread: [], topics: [],
  sliceDetail: {}, topicPages: {}, behaviours: [], behaviourTotal: 0, pendingRegenerate: null, inProgress: null, failed: [],
  status: { sound: false, complete: false, clean: false, findings: 0, split: 0, cosmetic: 0, other: "", unserved: 0, unassignedTests: 0, waiting: 0, staleSubpages: 0 },
}
/** The page-wide notes every page shares: unreachable (offline) keeps what was read; an error before any answer says so. */
export function loadNote(l: Loaded, what: string) {
  if (l.status === "offline") return <StateBlock state="offline" message={l.view && l.lastGood ? `mu-spec not reachable since ${l.checked}. ${what} is as it was read at ${l.lastGood}; nothing on it is refreshed.` : `mu-spec not reachable since ${l.checked}; nothing has been read yet.`} />
  return undefined
}

// SCR-main, wireframe A as revised 2026-11-29 (Andrey): mu-spec's outline untouched; the overview is the hub (status, pages,
// intent, topics as a grid, slices; regenerate in the header beside Generated, Andrey 2026-12-13); what changed in the right-hand panel, its list moving inside it.
// What the page shows follows the data: never generated (no generation yet: intent verbatim), first generation (one
// generation: everything is new), stale marks where cites were superseded, everything read (one summary line).
export default function Main() {
  const l = useView("main")
  const v = l.view ?? NOTHING, waiting = !l.view, none = waiting && l.status !== "loading"
  const NONE = <p className="m-0 text-muted-foreground">nothing read yet</p>
  const [read, setRead] = useState(false), [said, setSaid] = useState("")
  const empty = !waiting && !v.generated, loading = l.status === "loading", first = !!v.generated && v.generations.length <= 1
  const gens = read || empty || first ? [] : v.unread
  const unread = gens.reduce((n, g) => n + g.changes.length, 0)
  const entries = v.slices.reduce((n, s) => n + s.entries, 0)
  const staleSlice = v.slices.find(s => s.stale)
  const own = v.topics.filter(t => t.kind !== "slice") // slice topics open from the slices; the topics panel lists the rest
  const markRead = async () => {
    if (l.review) return setRead(true)
    const r = await writeView.markRead(v.project, v.generated!.n)
    if (r.ok) { setRead(true); l.reload() } else setSaid(r.message)
  }
  const regenerate = l.review || waiting ? undefined : async () => { const r = await writeView.regenerate(v.project); if (r.ok) l.reload(); else setSaid(r.message) }
  return (
    <PageFrame title={`Overview · ${v.project || l.project || "…"}`} meta="What the project is, what changed since you last read, and where to read on." rail={<div data-block="changes" className="flex min-h-0 flex-1 flex-col gap-2">
      <h2 className="m-0 text-base font-semibold">What changed{!(first || empty || loading || waiting || !gens.length) && <span className="ml-2 text-xs font-normal text-muted-foreground">{unread} unread{v.readMark && ` · since ${v.readMark}`}</span>}</h2>
      {empty ? <p className="m-0 text-muted-foreground">not generated yet</p> : none ? NONE : loading || waiting ? <StateBlock state="loading" message="" />
        : <ChangeList generations={gens} slices={v.slices} sliceHref={HREF.sliceByName} citeHref={HREF.cite} compareHref={HREF.compareByName} allHref={HREF.changes}
            firstGeneration={first} readAt={read ? "just now" : v.readMark ?? undefined} onMarkRead={markRead} compact limit={Infinity} listClassName="min-h-0 flex-1 overflow-y-auto" />}
      {said && <p role="alert" className="m-0 text-sm">{said}</p>}
    </div>} generation={<GenerationLine at={l.view ? v.generated?.at ?? null : undefined} covered={v.generated?.covered} open={v.generated?.open} regenerate={{ pending: !!v.pendingRegenerate, onRegenerate: regenerate, off: waiting ? (none ? "nothing read yet" : "reading…") : v.inProgress ? runLine(v.inProgress) : undefined }} />}
      note={loadNote(l, "This page")}>
      <Panel title="Status of the corpus" block="status">
        {l.status === "error" ? <StateBlock state="error" message={`The overview could not be read: ${l.error ?? "mu-spec refused"} at ${l.checked}.`} lastGood={l.lastGood} onRetry={l.reload} />
          : waiting ? <StateBlock state={none ? "offline" : "loading"} message={none ? "Nothing read yet: the status shows once mu-spec answers." : ""} />
          : <StatusStrip status={v.status} unread={unread} firstGeneration={first} loading={waiting} changesHref={HREF.changes} staleHref={staleSlice && HREF.slice(staleSlice.name)} layers={waiting ? undefined : v.layerTotals} />}
      </Panel>
      <Panel title="Pages" block="hub">
        <PageHub entries={([
          { group: "Changes", label: "All changes", href: HREF.changes, note: empty ? "none yet: never generated" : first ? "first generation: everything is new" : unread ? `${unread} unread in ${plural(gens.length, "generation")}` : "all read" },
          { group: "Slices", label: "All slices", href: HREF.slices, note: `${plural(v.slices.length, "slice")}, ${plural(entries, "entry", "entries")}${empty ? "" : ` · ${v.slices.filter(s => s.stale).length} stale`} · distribution and layers` },
          { group: "Topics", label: "All topics", href: HREF.topics, note: empty ? "none yet: never generated" : plural(v.topics.length, "topic page") },
          { group: "Coverage", label: "Behaviour → test matrix", href: HREF.matrix, note: v.behaviourTotal ? `${v.behaviourTotal} behaviours · ${v.behaviours.filter(b => b.tests === 0).length} untested` : "behaviours and their tests" },
          { group: "Read", label: "Read", href: HREF.view("read"), note: "the corpus word for word" },
          { group: "Modules", label: "Modules", href: HREF.view("modules"), note: "the codebase's modules" },
        ]).map(e => waiting ? { ...e, note: "—" } : e)} />
      </Panel>
      <Panel title="Intent" sub={empty ? `${v.intentEntries.length} intent entries, verbatim` : v.intent ? `written from ${v.intent.from}` : undefined} block="intent">
        {none ? NONE : waiting ? <StateBlock state="loading" message="" />
          : empty || !v.intent ? <><p className="m-0 text-muted-foreground">not generated yet: the intent layer word for word, until the first generation writes the presentation</p><IntentList entries={v.intentEntries} href={HREF.cite} /></>
          : <IntentPresentation text={v.intent} citeHref={HREF.cite} readHref={HREF.readIntent} versionsHref={first ? undefined : HREF.version("intent")} stale={v.intentStale} />}
      </Panel>
      {v.glossary && v.glossary.terms.length > 0 && <Panel title="Words used here" sub={`${v.glossary.terms.length} · in the order the story meets them`} block="glossary">
        {v.glossary.stale && <StateBlock state="stale" message={v.glossary.stale} />}
        <Glossary terms={v.glossary.terms} citeHref={HREF.cite} />
      </Panel>}
      <Panel title="Topics" sub={waiting ? undefined : `${own.length} · quick access`} block="topics">
        {none ? NONE : loading || waiting ? <StateBlock state="loading" message="" /> : empty ? <p className="m-0 text-muted-foreground">not generated yet</p>
          : !own.length ? <TopicList topics={[]} href={HREF.topic} sliceHref={HREF.sliceByName} />
          : <><PageHub entries={own.map(t => ({ group: t.kind === "custom" ? `Topic · under ${t.slice ?? "the project"}` : t.illustration ? "Topic · illustration" : "Topic", label: t.title, href: HREF.topic(t.id), note: t.line }))} /><p className="m-0 text-xs"><a href={HREF.topics}>All topics →</a></p></>}
      </Panel>
      <Panel title="Slices" sub={waiting ? undefined : `${v.slices.length}, in the order data flows`} block="slices">
        {none ? NONE : loading || waiting ? <StateBlock state="loading" message="" /> : <SliceIndex slices={v.slices} href={HREF.slice} generated={!empty} sumHref={HREF.slices} />}
      </Panel>
    </PageFrame>
  )
}
