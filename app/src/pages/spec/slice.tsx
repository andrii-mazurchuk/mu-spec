import { PageFrame } from "./frame"
import { GenerationLine, SliceNav } from "@/components/ui/spec"
import { Block, Prose, FlowDiagram, RuleTable } from "@/components/ui/spec-blocks"
import { StateBlock } from "@/components/ui/state-block"
import { useView } from "@/lib/view-store"
import { HREF, NOTHING, OVERVIEW, SLICES_AT, loadNote } from "./main"
import { TopicView } from "./topic"

// SCR-slice, wireframe A (one subpage per slice), chosen by Andrey 2026-11-24. Opens the slice in ?slice=, else the
// first in reading order. A slot the generation did not write reads "not explained"; a slice never generated reads
// "not generated yet" in every authored block while its computed facts (entries, tests) stay.
export default function Slice({ name }: { name?: string } = {}) {
  const l = useView("slice")
  const v = l.view ?? NOTHING
  const asked = name ?? new URLSearchParams(location.hash.split("?")[1] ?? "").get("slice")
  const i = Math.max(0, v.slices.findIndex(s => s.name === (asked ?? l.review?.focus ?? v.slices[0]?.name)))
  const s = v.slices[i], d = s && v.sliceDetail[s.name]
  const prev = v.slices[i - 1], next = v.slices[i + 1]
  const gen = !!v.generated && !!d, loading = l.status === "loading" || !l.view, failed = l.status === "error"
  const pagesFailed = v.failed.some(p => p.includes("/view/pages")), uncovered = !!v.generated && !d && !pagesFailed
  // v3.1: a slice whose page is in the topic shape IS its topic page; the old slice page stays for legacy slices
  if (s && v.topicPages[s.name]) return <TopicView id={s.name} />
  if (!s) return <PageFrame title="No slices" note={loadNote(l, "This slice")}><div data-block="where" className="rounded-sm border p-3"><p className="m-0">{loading ? "Reading the slices…" : "mu-spec reports no slices for this project."}</p></div></PageFrame>
  const body = (title: string, has: boolean, cites: string[] | undefined, content: React.ReactNode, first = false) =>
    loading ? <Block title={title} citeHref={HREF.cite}><StateBlock state="loading" message="" /></Block>
      : failed ? <Block title={title} citeHref={HREF.cite}><p className="m-0 text-muted-foreground">could not be read: see the note above</p></Block>
      : pagesFailed ? <Block title={title} citeHref={HREF.cite}><p className="m-0 text-muted-foreground">could not be read: see the note above</p></Block>
      : uncovered ? <Block title={title} citeHref={HREF.cite}><p className="m-0 text-muted-foreground">not explained by any generation yet</p></Block>
      : !gen ? <Block title={title} citeHref={HREF.cite}><p className="m-0 text-muted-foreground">not generated yet</p></Block>
      : <Block title={title} cites={cites} citeHref={HREF.cite} empty={!has}>{first && d.stale && <StateBlock state="stale" message={d.stale} />}{content}</Block>
  return (
    <PageFrame title={`${i + 1} · ${s.name}`} crumbs={[OVERVIEW, SLICES_AT, { label: `${i + 1} ${s.name}` }]} meta={<>{s.entries} entries{gen && <> · <a href={HREF.version(s.name)}>versions: compare with the previous generation</a></>}</>} generation={<GenerationLine at={l.view ? v.generated?.at ?? null : undefined} covered={v.generated?.covered} open={v.generated?.open} uncovered={uncovered ? v.generated!.n : undefined} />}
      note={failed ? <StateBlock state="error" message={`The explanations for this slice could not be read: ${l.error ?? "mu-spec refused"} at ${l.checked}.`} lastGood={l.lastGood} onRetry={l.reload} /> : pagesFailed ? <StateBlock state="partial" message="The explanations could not be read: mu-spec refused the pages read. The counts on this page are current." onRetry={l.reload} /> : loadNote(l, "This slice") ?? (s.page === "legacy" ? <p data-block="legacy" className="m-0 border-l-2 border-border py-1 pl-3 text-sm">This slice's page is in the earlier shape; the next generation rewrites it as a topic page.</p> : undefined)}>
      <div data-block="where" className="rounded-sm border p-3">
        <SliceNav position={i + 1} total={v.slices.length}
          prev={prev && { href: HREF.slice(prev.name), label: `${i} ${prev.name}` }} next={next && { href: HREF.slice(next.name), label: `${i + 2} ${next.name}`, stale: next.stale }}
          topics={gen ? v.topics.filter(t => t.touches.includes(s.name)).map(t => ({ href: HREF.topic(t.id), label: t.title })) : []}
          links={[{ href: HREF.matrix, label: "Behaviour → test matrix" }, { href: HREF.main, label: "Overview" }]} />
      </div>
      <div data-block="responsibility">{body("Responsibility", true, d?.respCites, d && <Prose paragraphs={d.responsibility} />, true)}</div>
      <div data-block="dataflow">{body("Data flow", !!d?.dataFlow, d?.dataFlow?.cites, d?.dataFlow && <FlowDiagram label="Data flow" nodes={d.dataFlow.nodes} edges={d.dataFlow.edges} />)}</div>
      <div data-block="infoflow">{body("Information flow", !!d?.infoFlow, d?.infoFlow?.cites, d?.infoFlow && <FlowDiagram label="Information flow" nodes={d.infoFlow.nodes} edges={d.infoFlow.edges} />)}</div>
      <div data-block="gates">{body("Gates", !!d?.gates, undefined, d?.gates && <RuleTable caption="Gates" rules={d.gates} citeHref={HREF.cite} />)}</div>
      <div data-block="rules">{body("Rules, values and edge cases", true, undefined, d && <><p className="m-0 text-xs text-muted-foreground">Tests covering this slice: {s.tests ?? "pending (a new mu-spec read)"}</p><RuleTable caption="Rules, values and edge cases" rules={d.rules} citeHref={HREF.cite} /></>)}</div>
    </PageFrame>
  )
}
