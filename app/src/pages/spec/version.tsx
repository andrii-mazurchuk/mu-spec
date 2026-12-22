import { PageFrame } from "./frame"
import { useEffect, useRef, useState } from "react"
import { GenerationLine, Panel, Cites } from "@/components/ui/spec"
import { Block, Diff, DiffLine, FlowDiagram, RuleTable, VersionSwitch, Unchanged, type View as Shown } from "@/components/ui/spec-blocks"
import { StateBlock } from "@/components/ui/state-block"
import { useView } from "@/lib/view-store"
import { diffIntent, diffSlice, diffTopic, loadPagesAsOf, type Mark, type Section, type VersionData, type View } from "@/lib/view"
import { cn } from "@/lib/utils"
import { HREF, NOTHING, OVERVIEW, SLICES_AT, TOPICS_AT, loadNote } from "./main"

const query = (k: string) => new URLSearchParams(location.hash.split("?")[1] ?? "").get(k)
const BLOCK: Record<string, string> = { Responsibility: "responsibility", "Data flow": "dataflow", "Information flow": "infoflow", Gates: "gates", "Rules, values and edge cases": "rules", Intent: "intent" }
const blockOf = (title: string) => BLOCK[title] ?? title.toLowerCase().replace(/[^a-z0-9]+/g, "-")
/** One side of a comparison: what "previous" or "current" reads, without marks. */
function side<T extends { mark?: Mark; was?: string }>(xs: T[], which: "previous" | "current", key: "label" | "says" | "text"): T[] {
  return xs.filter(x => (which === "previous" ? x.mark !== "added" : x.mark !== "removed")).map(x => ({ ...x, [key]: which === "previous" && x.was ? x.was : (x as Record<string, unknown>)[key], mark: undefined, was: undefined }))
}

/** The comparison mu-spec's stored versions give for one page (slice name, "intent" or "topic:<id>"), or null while it loads. */
function useComparison(v: View, page: string, prevN: number | null): { data: VersionData | null; failed?: string } {
  const [got, setGot] = useState<{ key: string; data?: VersionData; failed?: string } | null>(null)
  const key = `${v.project}|${page}|${prevN}|${v.generated?.n}`
  useEffect(() => {
    if (!v.generated || !v.project) return
    const current = v.generated.at, gens = v.generations.filter(g => g.n < v.generated!.n)
    const now = (): Section[] => page === "intent" ? (v.intent ? diffIntent(v.intent, v.intent) : []) : page.startsWith("topic:") ? (v.topicPages[page.slice(6)] ? diffTopic(v.topicPages[page.slice(6)], v.topicPages[page.slice(6)]) : []) : (v.sliceDetail[page] ? diffSlice(v.sliceDetail[page], v.sliceDetail[page]) : [])
    if (prevN === null) { setGot({ key, data: { page, previous: null, current, generations: [], sections: now() } }); return }
    loadPagesAsOf(v.project, prevN).then(was => {
      const sections = page === "intent" ? (v.intent ? diffIntent(was.intent, v.intent) : [])
        : page.startsWith("topic:") ? (v.topicPages[page.slice(6)] ? diffTopic(was.topicPages[page.slice(6)], v.topicPages[page.slice(6)]) : [])
        : v.sliceDetail[page] ? diffSlice(was.sliceDetail[page], v.sliceDetail[page]) : []
      setGot({ key, data: { page, previous: v.generations.find(g => g.n === prevN)?.at ?? String(prevN), current, generations: gens.map(g => g.at), sections } })
    }, e => setGot({ key, failed: String((e as Error).message) }))
  }, [key])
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
  const before = v.generated ? v.generations.filter(g => g.n < v.generated!.n) : []
  const [prevN, setPrevN] = useState<number | null>(null)
  const pick = prevN ?? before[0]?.n ?? null
  const live = useComparison(v, page, l.review ? null : pick)
  const d = l.review?.version ?? live.data
  const loading = l.status === "loading" || !d
  const failed = l.status === "error" ? `generation ${d?.previous ?? "earlier"}` : live.failed
  const diff = view === "differences" && !loading
  const label = page === "intent" ? "Intent" : page.startsWith("topic:") ? v.topicPages[page.slice(6)]?.title ?? page : `${v.slices.findIndex(s => s.name === page) + 1} ${page}`
  const up = page === "intent" ? [OVERVIEW] : page.startsWith("topic:") ? [OVERVIEW, TOPICS_AT, { label, href: HREF.topic(page.slice(6)) }] : [OVERVIEW, SLICES_AT, { label, href: HREF.slice(page) }]
  const href = (x: Shown) => `#/version?page=${encodeURIComponent(page)}&view=${x}`
  const pageHref = page === "intent" ? HREF.main : page.startsWith("topic:") ? HREF.topic(page.slice(6)) : HREF.slice(page)
  const crumbs = [...up, { label: d?.previous ? `Versions: ${d.previous} → ${d.current}` : `Versions: ${d?.current ?? "…"} (first)` }]
  const title = label.replace(/^(\d+) /, "$1 · ")
  const frame = { title, meta: "versions", crumbs, generation: <GenerationLine at={v.generated?.at ?? null} covered={v.generated?.covered} /> }
  if (d && !d.previous)
    return (
      <PageFrame {...frame} note={<StateBlock state="empty" message="No earlier version: this page was first explained in the latest generation, so there is nothing to compare with. The current page is shown." />}>
        <div data-block="versionbar"><VersionSwitch view="current" href={href} previous={d.current} current={d.current} currentHref={pageHref} disabled /></div>
        {d.sections.map(s => <div key={s.title} data-block={blockOf(s.title)}><SectionView s={s} view="current" /></div>)}
      </PageFrame>)
  const why = v.unread.concat(v.generations).find(g => g.at === d?.current)?.changes.filter(c => c.slice === page) ?? []
  const changed = d?.sections.filter(s => s.changed) ?? [], same = d?.sections.filter(s => !s.changed) ?? []
  return (
    <PageFrame {...frame}
      note={failed ? <StateBlock state="error" message={`The earlier version (${failed}) could not be read: ${l.error ?? "mu-spec refused"} at ${l.checked}.`} lastGood={l.lastGood} onRetry={l.reload} /> : loadNote(l, "Both versions")}>
      <div data-block="versionbar"><VersionSwitch view={view} href={href} previous={d?.previous ?? "…"} onPick={g => setPrevN(v.generations.find(x => x.at === g)?.n ?? null)} current={d?.current ?? "…"} generations={d?.generations} currentHref={pageHref} /></div>
      {/* J05: switching previous / current / differences fades the new reading in on --duration-fast; arriving on the page does not (none when reduced). */}
      <div key={view} className={cn("flex flex-col gap-4", switched && "animate-in fade-in duration-(--duration-fast) ease-(--ease-out) motion-reduce:animate-none")}>
        <Panel title="Why it changed" block="why">
          {why.length ? why.map(c => <div key={c.text} className="flex flex-col gap-1"><p className="m-0">{c.text}</p><p className="m-0"><span className="text-xs text-muted-foreground">cites </span><Cites ids={c.cites} href={HREF.cite} /></p></div>)
            : <p className="m-0 text-muted-foreground">no change line of this generation names this page</p>}
          <p className="m-0 text-xs"><a href={HREF.changes}>Every change of generation {d?.current ?? ""}, in all changes →</a></p>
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

/** One section of the page compared: GitHub-style in "differences", plain in "previous" or "current". */
function SectionView({ s, view, stale }: { s: Section; view: Shown; stale?: string }) {
  const diff = view === "differences", which = view === "previous" ? "previous" : "current"
  const note = stale && <StateBlock state="stale" message={stale} />
  if (s.kind === "prose")
    return <Block title={diff && s.changed ? `${s.title} · changed` : s.title} cites={s.cites} citeHref={HREF.cite}>{note}
      {diff ? s.paras.map((p, i) => <p key={i} className={p.mark ? "m-0" : "m-0 pl-7"}>{p.mark === "changed" ? <Diff was={p.was} now={p.text} /> : p.mark ? <DiffLine mark={p.mark}>{p.text}</DiffLine> : p.text}</p>)
        : side(s.paras, which, "text").map((p, i) => <p key={i} className="m-0">{p.text}</p>)}
    </Block>
  if (s.kind === "diagram")
    return <Block title={diff && s.note ? `${s.title} · ${s.note}` : s.title} cites={s.cites} citeHref={HREF.cite}>{note}
      {diff && s.note === "new in this version" && <DiffLine mark="added">not in the previous version: {s.title.toLowerCase()} was not explained before</DiffLine>}
      <FlowDiagram label={s.title} nodes={diff ? s.nodes : side(s.nodes, which, "label")} edges={diff ? s.edges : side(s.edges, which, "label")} />
    </Block>
  return <Block title={diff && s.note ? `${s.title} · ${s.note}` : s.title} citeHref={HREF.cite}>{note}
    <RuleTable caption={s.title} rules={diff ? s.rows : side(s.rows, which, "says")} citeHref={HREF.cite} />
  </Block>
}
