import { PageFrame } from "./frame"
import { Panel, GenerationLine, SliceIndex } from "@/components/ui/spec"
import { SliceBars } from "@/components/ui/spec-blocks"
import { StateBlock } from "@/components/ui/state-block"
import { useView } from "@/lib/view-store"
import { HREF, NOTHING, OVERVIEW, loadNote } from "./main"

const REACHED = (l: [number, number, number]) => (l[2] ? "spec" : l[1] ? "architecture" : "behaviour")

// SCR-slices, wireframe A (Andrey 2026-11-29): every slice in one place: how the entries spread, the layer each slice has
// reached, and the table. Everything here is computed by mu-spec; only the one-liners are authored.
export default function Slices() {
  const l = useView("slices")
  const v = l.view ?? NOTHING, loading = l.status === "loading" || !l.view
  const layers = v.slices.length && v.slices.every(s => s.layers) ? Object.fromEntries(v.slices.map(s => [s.name, s.layers!])) : undefined
  const sorted = v.slices.map(s => s.entries).sort((a, b) => a - b), total = sorted.reduce((n, x) => n + x, 0)
  const big = v.slices.reduce((a, s) => (s.entries > a.entries ? s : a), v.slices[0]), small = v.slices.reduce((a, s) => (s.entries < a.entries ? s : a), v.slices[0])
  const at = (r: string) => layers ? v.slices.filter(s => REACHED(s.layers!) === r) : []
  const atArch = at("architecture")
  return (
    <PageFrame title="All slices" meta={`${v.slices.length} slices · ${total} entries · computed on load`} crumbs={[OVERVIEW, { label: "All slices" }]}
      generation={<GenerationLine at={l.view ? v.generated?.at ?? null : undefined} covered={v.generated?.covered} open={v.generated?.open} />}
      note={l.status === "error" ? <StateBlock state="error" message={`Slices could not be read: ${l.error ?? "mu-spec refused"} at ${l.checked}.`} lastGood={l.lastGood} onRetry={l.reload} /> : loadNote(l, "This page")}>
      {!loading && !v.slices.length ? <Panel title="No slices yet" block="distribution"><p className="m-0">mu-spec reports no slices for this project: distribution and layers read no slices yet.</p></Panel> : <>
        <Panel title="Distribution" sub={big && total ? `largest ${big.entries} (${big.name}, ${Math.round(big.entries / total * 100)} %) · smallest ${small.entries} (${small.name}) · median ${sorted[Math.floor(sorted.length / 2)]}` : undefined} block="distribution">
          {loading ? <StateBlock state="loading" message="" /> : <SliceBars slices={v.slices} layers={layers} href={HREF.slice} />}
        </Panel>
        <Panel title="Layers reached" sub={layers ? `${at("spec").length} at spec · ${atArch.length} at architecture · ${at("behaviour").length} at behaviour only` : undefined} block="layers">
          {layers ? <p className="m-0">{atArch.length ? <>Still at architecture: {atArch.map((s, i) => <span key={s.id}>{i > 0 && " · "}<a href={HREF.slice(s.name)} className="whitespace-nowrap">{v.slices.indexOf(s) + 1} {s.name}</a></span>)}</> : "No slice is still at architecture."}</p>
            : <p className="m-0 text-muted-foreground">Layer split pending: mu-spec does not report entries per layer per slice yet. Totals above are current.</p>}
        </Panel>
        <Panel title="Slices" block="slicetable"><SliceIndex slices={v.slices} href={HREF.slice} layers={layers ?? {}} /></Panel>
      </>}
    </PageFrame>
  )
}
