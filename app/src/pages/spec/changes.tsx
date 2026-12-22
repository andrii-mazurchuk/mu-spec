import { PageFrame } from "./frame"
import { GenerationLine, GenerationHistory } from "@/components/ui/spec"
import { StateBlock } from "@/components/ui/state-block"
import { useView } from "@/lib/view-store"
import { HREF, NOTHING, OVERVIEW, loadNote } from "./main"

// SCR-changes, wireframe A (2026-11-25): every generation newest first; unread ones open, read ones folded to their
// heading; every line opens its page compared with the previous version. The first generation closes the list.
export default function Changes() {
  const l = useView("changes")
  const v = l.view ?? NOTHING
  const later = v.generations.filter(g => g.at !== v.firstAt)
  const changes = v.unread.reduce((n, g) => n + g.changes.length, 0)
  return (
    <PageFrame title="All changes" crumbs={[OVERVIEW, { label: "All changes" }]} meta={v.generations.length <= 1 ? `${v.generations.length} generation` : `${v.generations.length} generations · ${v.unread.length} unread, ${changes} changes`}
      generation={<GenerationLine at={v.generated?.at ?? null} covered={v.generated?.covered} />}
      note={l.status === "error" ? <StateBlock state="error" message={`The change history could not be read: ${l.error ?? "mu-spec refused"} at ${l.checked}.`} lastGood={l.lastGood} onRetry={l.reload} /> : loadNote(l, "This list")}>
      <GenerationHistory generations={later} loading={l.status === "loading" || !l.view} first={v.firstAt ?? undefined} slices={v.slices} sliceHref={HREF.sliceByName} citeHref={HREF.cite} compareHref={HREF.compareByName} />
    </PageFrame>
  )
}
