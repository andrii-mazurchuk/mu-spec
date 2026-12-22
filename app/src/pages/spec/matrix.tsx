import { PageFrame } from "./frame"
import { Panel } from "@/components/ui/spec"
import { CoverageTable } from "@/components/ui/spec-blocks"
import { StateBlock } from "@/components/ui/state-block"
import { useView } from "@/lib/view-store"
import { HREF, NOTHING, OVERVIEW, loadNote } from "./main"

// SCR-matrix, wireframe A: untested behaviours first; fully computed by mu-spec, so nothing here goes stale.
export default function Matrix() {
  const l = useView("matrix")
  const v = l.view ?? NOTHING
  const refused = v.failed.some(p => p.endsWith("/coverage"))
  return (
    <PageFrame title="Behaviour → test matrix" crumbs={[OVERVIEW, { label: "Behaviour → test matrix" }]} meta="computed on load"
      note={loadNote(l, "The matrix")}>
      <Panel title="Coverage" sub={`${v.behaviourTotal} behaviours · ${v.status.unassignedTests} unassigned tests`} block="coverage">
        {l.status === "loading" || (!l.view && l.status !== "error") ? <StateBlock state="loading" message="" />
          : l.status === "error" || refused ? <StateBlock state="error" message={`Coverage could not be read: ${refused ? "mu-spec refused the coverage read" : l.error ?? "mu-spec refused"} at ${l.checked}.`} lastGood={l.lastGood} onRetry={l.reload} />
          : <CoverageTable behaviours={v.behaviours} total={v.behaviourTotal} sliceHref={HREF.sliceByName} citeHref={HREF.cite} />}
      </Panel>
    </PageFrame>
  )
}
