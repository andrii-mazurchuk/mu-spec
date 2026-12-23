import { PageFrame } from "./frame"
import { GenerationLine, Panel } from "@/components/ui/spec"
import { Block, Prose, FlowDiagram, RuleTable, Illustration } from "@/components/ui/spec-blocks"
import { StateBlock } from "@/components/ui/state-block"
import { useView } from "@/lib/view-store"
import { HREF, NOTHING, OVERVIEW, TOPICS_AT, loadNote } from "./main"

// SCR-topic, wireframe A: the blocks the agent composed (text, diagram, rules), in its order, then a labelled, locked
// illustration (tier 3) when the page has one.
export default function Topic() {
  const l = useView("topic")
  const v = l.view ?? NOTHING, loading = l.status === "loading" || !l.view
  const asked = new URLSearchParams(location.hash.split("?")[1] ?? "").get("page")
  const t = v.topicPages[asked ?? ""] ?? Object.values(v.topicPages)[0]
  if (!t && !loading && v.failed.some(p => p.includes("/view/pages")))
    return <PageFrame title="Topic" crumbs={[OVERVIEW, TOPICS_AT, { label: "Topic" }]} generation={<GenerationLine at={l.view ? v.generated?.at ?? null : undefined} covered={v.generated?.covered} open={v.generated?.open} />} note={<StateBlock state="partial" message="The topic pages could not be read: mu-spec refused the pages read." onRetry={l.reload} />}><Panel title="Topic" block="explanation"><p className="m-0 text-muted-foreground">could not be read</p></Panel></PageFrame>
  if (!t && !loading)
    return <PageFrame title="No topic pages yet" crumbs={[OVERVIEW, TOPICS_AT, { label: "No topic pages yet" }]} generation={<GenerationLine at={l.view ? v.generated?.at ?? null : undefined} covered={v.generated?.covered} open={v.generated?.open} />} note={<StateBlock state="empty" message="No topic pages yet." />}><Panel title="No topic pages yet" block="explanation"><p className="m-0">Topic pages are agreed between you and the agent for this project; none exists yet. The status page lists none.</p></Panel></PageFrame>
  const frame = l.review?.illustration ?? (l.status === "error" ? "failed" : undefined)
  return (
    <PageFrame title={t?.title ?? "Topic"} crumbs={[OVERVIEW, TOPICS_AT, { label: t?.title ?? "Topic" }]} meta={t && <>topic page · <a href={HREF.version(`topic:${t.id}`)}>versions: compare with the previous generation</a></>} generation={<GenerationLine at={l.view ? v.generated?.at ?? null : undefined} covered={v.generated?.covered} open={v.generated?.open} />}
      note={loadNote(l, "This page")}>
      <div data-block="explanation" className="flex flex-col gap-4">
        {loading || !t ? <Block title="Topic" citeHref={HREF.cite}><StateBlock state="loading" message="" /></Block>
          : t.blocks.map((b, i) => (
            <Block key={i} title={b.title} cites={b.type === "rules" ? undefined : b.cites} citeHref={HREF.cite}>
              {i === 0 && t.stale && <StateBlock state="stale" message={t.stale} />}
              {b.type === "text" ? <Prose paragraphs={b.body} /> : b.type === "diagram" ? <FlowDiagram label={b.title} nodes={b.nodes} edges={b.edges} /> : <RuleTable caption={b.title} rules={b.rows} citeHref={HREF.cite} />}
            </Block>))}
      </div>
      {(t?.illustration || frame) && <div data-block="illustration">
        <Illustration controls={t?.illustration?.controls} srcDoc={t?.illustration?.srcdoc} status={loading ? "starting" : frame} />
      </div>}
    </PageFrame>
  )
}
