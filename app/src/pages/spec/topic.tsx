import { useState } from "react"
import { PageFrame } from "./frame"
import { GenerationLine, Panel } from "@/components/ui/spec"
import { Block, Prose, FlowDiagram, RuleTable, Illustration } from "@/components/ui/spec-blocks"
import { StateBlock } from "@/components/ui/state-block"
import { Visual, type Part } from "@/components/ui/visual"
import { Glossary, LeadQuestion, NoVisualNote, PartPanel, QuestionSection, SliceFacts, TopicIntro, TopicLinks, coverageLine, termsIn } from "@/components/ui/topic"
import { FreePage } from "@/components/ui/free-page"
import { useView } from "@/lib/view-store"
import { backlinksOf, type TopicBody, type View } from "@/lib/view"
import { HREF, NOTHING, OVERVIEW, TOPICS_AT, loadNote } from "./main"
import Slice from "./slice"

// SCR-topic. Every slice is a topic (v3.1), and custom topics sit under a slice. A page in the v4 shape is the
// topic-pages question ladder (lead question, question sections answered by kit visuals, links); a page still in an
// earlier shape renders as it was, with a line saying the next generation replaces it.
export default function Topic() {
  return <TopicView id={new URLSearchParams(location.hash.split("?")[1] ?? "").get("page") ?? undefined} />
}

export function TopicView({ id }: { id?: string }) {
  const l = useView("topic")
  const v = l.view ?? NOTHING, loading = l.status === "loading" || !l.view
  const t = v.topicPages[id ?? ""] ?? (id ? undefined : Object.values(v.topicPages)[0])
  const meta = v.topics.find(x => x.id === (t?.id ?? id))
  const slice = meta?.kind === "slice" ? v.slices.find(s => s.name === meta.id) : undefined
  const title = meta?.title ?? t?.title ?? "Topic"
  const parent = meta?.kind === "custom" && meta.slice ? v.topics.find(x => x.id === meta.slice) : undefined
  const crumbs = [OVERVIEW, TOPICS_AT, ...(parent ? [{ label: parent.title, href: HREF.topic(parent.id) }] : []), { label: title }]
  const generation = <GenerationLine at={l.view ? v.generated?.at ?? null : undefined} covered={v.generated?.covered} open={v.generated?.open} />
  // a slice topic whose page is still in the old slice shape opens as the slice page (legacy)
  if (!t && meta?.kind === "slice" && v.sliceDetail[meta.id]) return <Slice name={meta.id} />
  if (!t && !meta && !loading && v.failed.some(p => p.includes("/view/pages")))
    return <PageFrame title="Topic" crumbs={[OVERVIEW, TOPICS_AT, { label: "Topic" }]} generation={generation} note={<StateBlock state="partial" message="The topic pages could not be read: mu-spec refused the pages read." onRetry={l.reload} />}><Panel title="Topic" block="explanation"><p className="m-0 text-muted-foreground">could not be read</p></Panel></PageFrame>
  if (!t && !meta && !loading)
    return <PageFrame title="No topic pages yet" crumbs={[OVERVIEW, TOPICS_AT, { label: "No topic pages yet" }]} generation={generation} note={<StateBlock state="empty" message="No topic pages yet." />}><Panel title="No topic pages yet" block="explanation"><p className="m-0">Every slice becomes a topic at its first generation, and custom topics are added on request; none exists yet.</p></Panel></PageFrame>
  const kindLine = meta?.kind === "slice" ? <>slice topic{slice && <> · <SliceFacts entries={slice.entries} reached={slice.reached} tests={slice.tests} /></>}{meta.coverage && <> · {coverageLine(meta.coverage)}</>}</>
    : meta?.kind === "custom" ? <>custom topic{parent ? <> under <a href={HREF.topic(parent.id)}>{parent.title}</a></> : " · project-wide"}</> : <>topic page</>
  const frame = l.review?.illustration ?? (l.status === "error" ? "failed" : undefined)
  return (
    <PageFrame title={title} crumbs={crumbs} meta={<>{kindLine}{t && <> · <a href={HREF.version(`topic:${t.id}`)}>versions</a></>}</>} generation={generation} note={loadNote(l, "This page")}>
      {loading ? <div data-block="lead"><Block title="Topic" citeHref={HREF.cite}><StateBlock state="loading" message="" /></Block></div>
        : !t ? <><LeadQuestion citeHref={HREF.cite} /><Links v={v} id={meta!.id} /></>
        : t.html ? <>{t.stale && <StateBlock state="stale" message={t.stale} />}<FreePage html={t.html} title={title} /></>
        : t.v4 ? <Ladder v={v} id={t.id} body={t.v4} stale={t.stale} />
        : <>
          <p className="m-0 border-l-2 border-border py-1 pl-3 text-sm">This page is in the earlier shape; the next generation rewrites it as a topic page.</p>
          <div data-block="explanation" className="flex flex-col gap-4">
            {t.blocks.map((b, i) => (
              <Block key={i} title={b.title} cites={b.type === "rules" ? undefined : b.cites} citeHref={HREF.cite}>
                {i === 0 && t.stale && <StateBlock state="stale" message={t.stale} />}
                {b.type === "text" ? <Prose paragraphs={b.body} /> : b.type === "diagram" ? <FlowDiagram label={b.title} nodes={b.nodes} edges={b.edges} /> : <RuleTable caption={b.title} rules={b.rows} citeHref={HREF.cite} />}
              </Block>))}
          </div>
          {(t.illustration || frame) && <div data-block="illustration"><Illustration controls={t.illustration?.controls} srcDoc={t.illustration?.srcdoc} status={frame} /></div>}
        </>}
    </PageFrame>
  )
}

/** The v4 question ladder: lead, each section's visual first, an opened part under its visual, then links. */
function Ladder({ v, id, body, stale }: { v: View; id: string; body: TopicBody; stale?: string }) {
  const [part, setPart] = useState<{ i: number; p: Part } | null>(null)
  const topicTitle = (t: string) => v.topics.find(x => x.id === t)?.title
  // the project's words this page uses, so a newcomer has their meaning before the first section (12-26 comprehension test)
  const words = termsIn(v.glossary?.terms ?? [], [...(body.intro?.body ?? []), body.lead.question, body.lead.answer, ...body.sections.flatMap(s => [s.question, s.caption ?? "", s.details ?? ""])].join(" \n "))
  return (
    <div className="flex flex-col gap-8">
      {body.intro && <TopicIntro body={body.intro.body} cites={body.intro.cites} citeHref={HREF.cite}
        visual={body.intro.visual && <Visual spec={body.intro.visual} onPart={p => setPart({ i: -1, p })} />} />}
      {part?.i === -1 && <PartPanel part={part.p} citeHref={HREF.cite} />}
      <div className="flex flex-col gap-2">
        {stale && body.sections.every(s => !s.stale) && <StateBlock state="stale" message={stale} />}
        <LeadQuestion {...body.lead} citeHref={HREF.cite} />
        {words.length > 0 && <div className="rounded-lg border p-3"><Glossary title="Words on this page" terms={words} citeHref={HREF.cite} /></div>}
      </div>
      {body.sections.map((s, i) => (
        <QuestionSection key={i} id={`q${i + 1}`} block={i === 0 ? "question" : undefined} question={s.question} cites={s.cites} citeHref={HREF.cite} caption={s.caption} details={s.details}
          note={s.stale && <StateBlock state="stale" message={s.stale} />}
          visual={s.visual ? <Visual spec={s.visual} fallback={s.fallback} block={i === 0 ? "visual" : undefined} onPart={p => setPart({ i, p })} /> : <NoVisualNote reason={s.noVisual ?? "the agent gave no reason"} />}
          part={part?.i === i && <PartPanel part={part.p} citeHref={HREF.cite} linkLabel={part.p.href ? `its own topic: ${topicTitle(part.p.href.split("=")[1]) ?? "open"}` : undefined} />}
          deeper={s.deeper ? { label: `${topicTitle(s.deeper) ?? s.deeper} (deeper)`, href: HREF.topic(s.deeper) } : undefined} />))}
      <Links v={v} id={id} links={body.links} />
    </div>
  )
}

/** S04 for any topic: authored forward links (a target no longer listed is removed), computed backlinks, children. */
function Links({ v, id, links = [] }: { v: View; id: string; links?: TopicBody["links"] }) {
  const meta = v.topics.find(x => x.id === id)
  return <TopicLinks
    forward={links.map(l => { const t = !v.topicPages[id]?.v4?.removed?.includes(l.target) && v.topics.find(x => x.id === l.target); return t ? { title: t.title, href: HREF.topic(t.id), why: l.why } : { title: l.target, why: l.why, removed: true } })}
    back={backlinksOf(v.topicPages, id).map(b => ({ title: v.topics.find(x => x.id === b.from)?.title ?? b.title, href: HREF.topic(b.from), why: b.why }))}
    childTopics={meta?.kind === "slice" ? v.topics.filter(x => x.kind === "custom" && x.slice === id).map(x => ({ title: x.title, href: HREF.topic(x.id) })) : undefined} />
}
