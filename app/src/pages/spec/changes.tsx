import { PageFrame } from "./frame"
import { GenerationLine, GenerationHistory } from "@/components/ui/spec"
import { StateBlock } from "@/components/ui/state-block"
import { useView } from "@/lib/view-store"
import { genLabel, plural } from "@/lib/view"
import { HREF, NOTHING, OVERVIEW, loadNote } from "./main"

// SCR-changes, wireframe A (2026-11-25): every generation newest first; unread ones open, read ones folded to their
// heading; every line opens its page compared with the previous version. The first generation closes the list.
export default function Changes() {
  const l = useView("changes")
  const v = l.view ?? NOTHING
  const first = v.generations[v.generations.length - 1]
  const later = v.generations.filter(g => g !== first)
  const changes = v.unread.reduce((n, g) => n + g.changes.length, 0)
  const refused = v.failed.some(p => p.includes("/view/generations"))
  const never = !!l.view && !v.generated
  return (
    <PageFrame title="All changes" crumbs={[OVERVIEW, { label: "All changes" }]} meta={v.generations.length <= 1 ? plural(v.generations.length, "generation") : `${plural(v.generations.length, "generation")} · ${v.unread.length} unread, ${plural(changes, "change")}`}
      generation={<GenerationLine at={l.view ? v.generated?.at ?? null : undefined} covered={v.generated?.covered} open={v.generated?.open} />}
      note={l.status === "error" ? <StateBlock state="error" message={`The change history could not be read: ${l.error ?? "mu-spec refused"} at ${l.checked}.`} lastGood={l.lastGood} onRetry={l.reload} />
        : refused ? <StateBlock state="partial" message="The change history could not be read: mu-spec refused the generations read." onRetry={l.reload} /> : loadNote(l, "This list")}>
      {never ? <section data-block="firstgen" className="rounded-lg border bg-card p-4"><p className="m-0">Not generated yet: no generation has been written for this project, so there are no changes to list.</p></section>
        : <GenerationHistory generations={later} loading={l.status === "loading" || !l.view} first={first && genLabel(first)} slices={v.slices} sliceHref={HREF.sliceByName} citeHref={HREF.cite} compareHref={HREF.compareByName} />}
    </PageFrame>
  )
}
