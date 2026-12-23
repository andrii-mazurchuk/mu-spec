import { PageFrame } from "./frame"
import { Panel, GenerationLine, TopicList } from "@/components/ui/spec"
import { StateBlock } from "@/components/ui/state-block"
import { useView } from "@/lib/view-store"
import { plural } from "@/lib/view"
import { HREF, NOTHING, OVERVIEW, loadNote } from "./main"

// SCR-topics, wireframe A (Andrey 2026-11-29): every topic page agreed for the project, each opening it.
export default function Topics() {
  const l = useView("topics")
  const v = l.view ?? NOTHING
  return (
    <PageFrame title="All topics" meta={plural(v.topics.length, "topic page")} crumbs={[OVERVIEW, { label: "All topics" }]}
      generation={<GenerationLine at={l.view ? v.generated?.at ?? null : undefined} covered={v.generated?.covered} open={v.generated?.open} />}
      note={l.status === "error" ? <StateBlock state="error" message={`Topics could not be read: ${l.error ?? "mu-spec refused"} at ${l.checked}.`} lastGood={l.lastGood} onRetry={l.reload} /> : loadNote(l, "This list")}>
      <Panel title="Topics" block="topiclist">
        {l.status === "loading" || !l.view ? <StateBlock state="loading" message="" /> : <TopicList topics={v.topics} href={HREF.topic} sliceHref={HREF.sliceByName} />}
      </Panel>
    </PageFrame>
  )
}
