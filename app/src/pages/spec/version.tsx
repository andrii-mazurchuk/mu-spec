import { PageFrame } from "./frame"
import { useEffect, useRef, useState } from "react"
import { GenerationLine, Panel, Cites } from "@/components/ui/spec"
import { Block, Diff, DiffLine, FlowDiagram, RuleTable, VersionSwitch, Unchanged, type View as Shown } from "@/components/ui/spec-blocks"
import { StateBlock } from "@/components/ui/state-block"
import { useView } from "@/lib/view-store"
import { diffIntent, diffSlice, diffTopic, genLabel, loadPagesAsOf, type Gen, type Mark, type Section, type VersionData, type View } from "@/lib/view"
import { cn } from "@/lib/utils"
import { HREF, NOTHING, OVERVIEW, SLICES_AT, TOPICS_AT, loadNote } from "./main"

const query = (k: string) => new URLSearchParams(location.hash.split("?")[1] ?? "").get(k)
const BLOCK: Record<string, string> = { Responsibility: "responsibility", "Data flow": "dataflow", "Information flow": "infoflow", Gates: "gates", "Rules, values and edge cases": "rules", Intent: "intent" }
const blockOf = (title: string) => BLOCK[title] ?? title.toLowerCase().replace(/[^a-z0-9]+/g, "-")
/** One side of a comparison: what "previous" or "current" reads, without marks. */
function side<T extends { mark?: Mark; was?: string }>(xs: T[], which: "previous" | "current", key: "label" | "says" | "text"): T[] {
  return xs.filter(x => (which === "previous" ? x.mark !== "added" : x.mark !== "removed")).map(x => ({ ...x, [key]: which === "previous" && x.was ? x.was : (x as Record<string, unknown>)[key], mark: undefined, was: undefined }))
}
/** The sections of one page (slice name, "intent" or "topic:<id>") in a view, compared against an earlier one. */
function sectionsOf(page: string, now: Pick<View, "intent" | "sliceDetail" | "topicPages">, was?: Pick<View, "intent" | "sliceDetail" | "topicPages">): Section[] {
  if (page === "intent") return now.intent ? diffIntent(was ? was.intent : now.intent, now.intent) : []
  if (page.startsWith("topic:")) { const id = page.slice(6), t = now.topicPages[id]; return t ? diffTopic(was ? was.topicPages[id] : t, t) : [] }
  const d = now.sliceDetail[page]
  return d ? diffSlice(was ? was.sliceDetail[page] : d, d) : []
}

/** The comparison mu-spec's stored versions give for one page, or null while the earlier version loads. */
function useComparison(v: View, page: string, prev: Gen | null, off: boolean): { data: VersionData | null; failed?: string } {
  const [got, setGot] = useState<{ key: string; data?: VersionData; failed?: string } | null>(null)
  const key = `${v.project}|${page}|${prev?.n}|${v.generated?.n}`
  useEffect(() => {
    if (off || !v.generated || !v.project) return
    const current = { n: v.generated.n, at: v.generated.at }, earlier = v.generations.filter(g => g.n < current.n).map(g => ({ n: g.n, at: g.at }))
    if (!prev) { setGot({ key, data: { page, previous: null, current, generations: [], sections: sectionsOf(page, v) } }); return }
    loadPagesAsOf(v.project, prev.n).then(
      was => setGot({ key, data: { page, previous: prev, current, generations: earlier, sections: sectionsOf(page, v, was) } }),
      e => setGot({ key, failed: String((e as Error).message) }))
  }, [key, off])
  return got?.key === key ? { data: got.data ?? null, failed: got.failed } : { data: null }
}

// SCR-version, wireframe A (one reading with a switch), chosen by Andrey 2026-11-25: previous / current / differences in
// place; differences computed from the two stored versions, every removed or added passage labelled; unchanged sections fold.
export default function Version() {
  const l = useView("version")
  const v = l.view ?? NOTHING
  const view = (query("view") as Shown) ?? "differences"
  const arrived = useRef(view), switched = view !== arrived.current
  const page = query("page") ?? l.review?.version?.page ?? v.slices[0]?.name ?? "intent"
  const earlier = v.generated ? v.generations.filter(g => g.n < v.generated!.n) : []
  const [picked, setPicked] = useState<number | null>(null)
  const prev = earlier.find(g => g.n === picked) ?? earlier[0] ?? null
  const live = useComparison(v, page, prev && { n: prev.n, at: prev.at }, !!l.review)
  const d = l.review?.version ?? live.data
  const never = !!l.view && !v.generated && !l.review
  const loading = l.status === "loading" || (!d && !never && !live.failed)
  const failed = l.status === "error" ? `generation ${d?.previous ? genLabel(d.previous) : "earlier"}` : live.failed
  const diff = view === "differences" && !loading
  const label = page === "intent" ? "Intent" : page.startsWith("topic:") ? v.topicPages[page.slice(6)]?.title ?? page : `${v.slices.findIndex(s => s.name === page) + 1} ${page}`
  const up = page === "intent" ? [OVERVIEW] : page.startsWith("topic:") ? [OVERVIEW, TOPICS_AT, { label, href: HREF.topic(page.slice(6)) }] : [OVERVIEW, SLICES_AT, { label, href: HREF.slice(page) }]
  const href = (x: Shown) => `#/version?page=${encodeURIComponent(page)}&view=${x}`
  const pageHref = page === "intent" ? HREF.main : page.startsWith("topic:") ? HREF.topic(page.slice(6)) : HREF.slice(page)
  const crumbs = [...up, { label: never ? "Versions" : d?.previous ? `Versions: ${genLabel(d.previous)} → ${genLabel(d.current)}` : `Versions: ${d ? genLabel(d.current) : "…"} (first)` }]
  const title = label.replace(/^(\d+) /, "$1 · ")
  const frame = { title, meta: "versions", crumbs, generation: <GenerationLine at={l.view ? v.generated?.at ?? null : undefined} covered={v.generated?.covered} open={v.generated?.open} /> }
  if (never)
    return <PageFrame {...frame} note={<StateBlock state="empty" message="Not generated yet: there is no version of this page to show or compare." />}>
      <div data-block="versionbar"><p className="m-0 text-muted-foreground">Versions appear once a generation has written this page.</p></div>
    </PageFrame>
  if (d && !d.previous)
    return (
      <PageFrame {...frame} note={<StateBlock state="empty" message="No earlier version: this page was first explained in the latest generation, so there is nothing to compare with. The current page is shown." />}>
        <div data-block="versionbar"><VersionSwitch view="current" href={href} previous={genLabel(d.current)} current={genLabel(d.current)} currentHref={pageHref} disabled /></div>
        {d.sections.map(s => <div key={s.title} data-block={blockOf(s.title)}><SectionView s={s} view="current" /></div>)}
      </PageFrame>)
  // the change lines of the generation shown that touch this page; a "project" line belongs to the intent
  const area = page === "intent" ? "project" : page
  const why = (d && v.generations.find(g => g.n === d.current.n)?.changes.filter(c => c.slice === area)) ?? []
  const changed = d?.sections.filter(s => s.changed) ?? [], same = d?.sections.filter(s => !s.changed) ?? []
  return (
    <PageFrame {...frame}
      note={failed ? <StateBlock state="error" message={`The earlier version (${failed}) could not be read: ${l.error ?? "mu-spec refused"} at ${l.checked}.`} lastGood={l.lastGood} onRetry={l.reload} /> : loadNote(l, "Both versions")}>
      <div data-block="versionbar"><VersionSwitch view={view} href={href} previous={d?.previous ? genLabel(d.previous) : "…"} onPick={g => setPicked(d?.generations.find(x => genLabel(x) === g)?.n ?? null)}
        current={d ? genLabel(d.current) : "…"} generations={d?.generations.map(genLabel)} currentHref={pageHref} /></div>
      {/* J05: switching previous / current / differences fades the new reading in on --duration-fast; arriving on the page does not (none when reduced). */}
      <div key={view} className={cn("flex flex-col gap-4", switched && "animate-in fade-in duration-(--duration-fast) ease-(--ease-out) motion-reduce:animate-none")}>
        <Panel title="Why it changed" block="why">
          {why.length ? why.map(c => <div key={c.text} className="flex flex-col gap-1"><p className="m-0">{c.text}</p><p className="m-0"><span className="text-xs text-muted-foreground">cites </span><Cites ids={c.cites} href={HREF.cite} /></p></div>)
            : <p className="m-0 text-muted-foreground">no change line of this generation names this page</p>}
          <p className="m-0 text-xs"><a href={HREF.changes}>Every change of generation {d ? genLabel(d.current) : ""}, in all changes →</a></p>
        </Panel>
        {!d ? <div data-block="responsibility"><Block title="Comparing" citeHref={HREF.cite}><StateBlock state="loading" message="" /></Block></div>
          : changed.map((s, i) => <div key={s.title} data-block={blockOf(s.title)}>
              {/* while the earlier version loads, the current page reads in full; the differences arrive after */}
              <SectionView s={s} view={diff ? "differences" : view === "previous" && !loading ? "previous" : "current"} stale={i === changed.length - 1 ? d.stale : undefined} />
            </div>)}
        {same.length > 0 && <div data-block="unchanged">{same.map(s => <Unchanged key={s.title} title={s.title} />)}</div>}
      </div>
    </PageFrame>
  )
}

/** One section of the page compared: GitHub-style in "differences", plain in "previous" or "current"; a side the section
 *  did not exist in reads "not explained". */
function SectionView({ s, view, stale }: { s: Section; view: Shown; stale?: string }) {
  const diff = view === "differences", which = view === "previous" ? "previous" : "current"
  const note = stale && <StateBlock state="stale" message={stale} />
  if (s.kind === "prose") {
    const paras = side(s.paras, which, "text")
    return <Block title={diff && s.changed ? `${s.title} · changed` : s.title} cites={s.cites} citeHref={HREF.cite} empty={!diff && !paras.length}>{note}
      {diff ? s.paras.map((p, i) => <p key={i} className={p.mark ? "m-0" : "m-0 pl-7"}>{p.mark === "changed" ? <Diff was={p.was} now={p.text} /> : p.mark ? <DiffLine mark={p.mark}>{p.text}</DiffLine> : p.text}</p>)
        : paras.map((p, i) => <p key={i} className="m-0">{p.text}</p>)}
    </Block>
  }
  if (s.kind === "diagram") {
    const absent = (which === "previous" && s.note === "new in this version") || (which === "current" && s.note === "removed in this version")
    return <Block title={diff && s.note ? `${s.title} · ${s.note}` : s.title} cites={s.cites} citeHref={HREF.cite} empty={!diff && absent}>{note}
      {diff && s.note === "new in this version" && <DiffLine mark="added">not in the previous version: {s.title.toLowerCase()} was not explained before</DiffLine>}
      <FlowDiagram label={s.title} nodes={diff ? s.nodes : side(s.nodes, which, "label")} edges={diff ? s.edges : side(s.edges, which, "label")} />
    </Block>
  }
  const rows = diff ? s.rows : side(s.rows, which, "says")
  return <Block title={diff && s.note ? `${s.title} · ${s.note}` : s.title} citeHref={HREF.cite} empty={!rows.length}>{note}
    <RuleTable caption={s.title} rules={rows} citeHref={HREF.cite} />
  </Block>
}
