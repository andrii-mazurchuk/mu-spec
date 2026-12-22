import type { Behaviour, Edge, Mark, Node, Rule } from "@/lib/view"
import { useId } from "react"
import { cn } from "@/lib/utils"
import { Cites } from "@/components/ui/spec"

// The tier-2 block catalogue (typed blocks the agent fills, our components draw) plus the tier-3 frame and the
// computed coverage table (02-spec S06–S14). Every authored block cites entries outside its reading text.

/** One authored explanation block with its heading; an empty slot reads "not explained" and nothing is refused. */
function Block({ title, cites, citeHref, children, empty }: { title: string; cites?: string[]; citeHref: (id: string) => string; children?: React.ReactNode; empty?: boolean }) {
  return (
    <section className="flex flex-col gap-2 rounded-sm border p-3">
      <h2 className="m-0 text-base font-semibold">{title}</h2>
      {empty ? <p className="m-0 text-muted-foreground">not explained</p> : children}
      {!empty && cites && cites.length > 0 && <p className="m-0"><Cites ids={cites} href={citeHref} /></p>}
    </section>
  )
}

/** Prose, as many paragraphs as the subject needs; stored text, never markup. */
function Prose({ paragraphs }: { paragraphs: string[] }) {
  return <>{paragraphs.map((p, i) => <p key={i} className="m-0">{p}</p>)}</>
}

// Differences read like a GitHub diff (Andrey 2026-12-13): removed on a red ground, added on a green ground, the text
// itself in the normal colour. Lines carry a − / + gutter; inline words carry the ground and a hidden word for readers,
// so a difference never rests on colour alone (C23).
const GROUND = { removed: "bg-status-down/15", added: "bg-status-ok/15" } as const

/** A hidden word for screen readers, as generated content (read aloud, never laid out); the − / + gutter or the inline
 *  ground says it to the eye. */
function MarkTag({ mark }: { mark: Mark }) {
  return <span data-mark={`${mark}: `} className="before:absolute before:-m-px before:h-px before:w-px before:overflow-hidden before:whitespace-nowrap before:[clip-path:inset(50%)] before:content-[attr(data-mark)]" />
}

/** One whole line of a diff, GitHub style: a − or + gutter and a tinted ground across the full width. */
function DiffLine({ mark, children }: { mark: "removed" | "added"; children: React.ReactNode }) {
  return (
    <span className={cn("flex gap-2 rounded-sm py-0.5 pr-2", GROUND[mark])}>
      <span aria-hidden className={cn("w-5 shrink-0 text-center font-mono", mark === "removed" ? "text-status-down" : "text-status-ok")}>{mark === "removed" ? "−" : "+"}</span>
      <span className="min-w-0"><MarkTag mark={mark} />{mark === "removed" ? <del className="no-underline">{children}</del> : <ins className="no-underline">{children}</ins>}</span>
    </span>
  )
}

/** Removed then added, as whole lines; with no earlier text, only the added line. `inline` keeps it inside a sentence
 *  or a diagram node: tinted words instead of lines. */
function Diff({ was, now, inline }: { was?: string; now: string; inline?: boolean }) {
  if (inline) return <>{was !== undefined && <><Word mark="removed">{was}</Word>{" "}</>}<Word mark="added">{now}</Word></>
  return <span className="flex flex-col gap-0.5">{was !== undefined && <DiffLine mark="removed">{was}</DiffLine>}<DiffLine mark="added">{now}</DiffLine></span>
}

function Word({ mark, children }: { mark: "removed" | "added"; children: React.ReactNode }) {
  return <>{<MarkTag mark={mark} />}{mark === "removed"
    ? <del className={cn("rounded-sm px-0.5 decoration-status-down", GROUND.removed)}>{children}</del>
    : <ins className={cn("rounded-sm px-0.5 underline decoration-status-ok", GROUND.added)}>{children}</ins>}</>
}

/** One label, or its difference when the version view marks it (inline: labels sit in nodes and on edges). */
function Labelled({ label, mark, was }: { label: string; mark?: Mark; was?: string }) {
  if (!mark) return <>{label}</>
  if (mark === "changed") return <Diff was={was} now={label} inline />
  return <Word mark={mark}>{label}</Word>
}

/** Declared nodes and labelled edges, drawn left to right by our own code (no diagram language, nothing to parse). */
function FlowDiagram({ nodes, edges, label }: { nodes: Node[]; edges: Edge[]; label: string }) {
  return (
    <figure aria-label={label} className="m-0 flex flex-wrap items-center gap-2">
      {nodes.map((n, i) => {
        const node = <span className={cn("min-w-28 rounded-md border px-2 py-1 text-sm", n.mark === "added" ? cn("border-status-ok", GROUND.added) : n.mark === "removed" ? cn("border-dashed border-status-down", GROUND.removed) : n.mark === "changed" && "border-status-warn")}><Labelled {...n} />{n.mark === "changed" && <span className="ml-1 text-xs text-muted-foreground">· changed</span>}</span>
        const edge = i > 0 && <span className="text-xs whitespace-nowrap text-muted-foreground">→ <Labelled {...edges[i - 1]} /> →</span>
        // an edge stays on the line of the node it leads to, so a wrap never leaves it pointing at nothing
        return <span key={i} className="inline-flex items-center gap-2">{edge}{node}</span>
      })}
    </figure>
  )
}

/** Named rules, gates or edge cases, each with what it says and the entries behind it. */
function RuleTable({ rules, citeHref, caption }: { rules: Rule[]; citeHref: (id: string) => string; caption: string }) {
  return (
    <table aria-label={caption} className="w-full border-collapse text-sm">
      <thead><tr className="border-b text-left text-xs text-muted-foreground"><th className="py-1 pr-3 font-normal">Case</th><th className="py-1 pr-3 font-normal">Handling</th><th className="py-1 font-normal max-md:hidden">Cites</th></tr></thead>
      <tbody>{rules.map(r => (
        <tr key={r.name} className={cn("border-b align-top", (r.mark === "added" || r.mark === "removed") && GROUND[r.mark])}>
          <td className="py-1 pr-3 font-medium whitespace-nowrap">{(r.mark === "added" || r.mark === "removed") && <><span aria-hidden className={cn("mr-2 inline-block w-3 text-center font-mono", r.mark === "added" ? "text-status-ok" : "text-status-down")}>{r.mark === "added" ? "+" : "−"}</span><MarkTag mark={r.mark} /></>}{r.name}</td>
          <td className="py-1 pr-3">{r.mark === "changed" ? <Diff was={r.was} now={r.says} /> : r.says}<div className="md:hidden"><Cites ids={r.cites} href={citeHref} /></div></td><td className="py-1 max-md:hidden"><Cites ids={r.cites} href={citeHref} /></td></tr>))}</tbody>
    </table>
  )
}

/** A model-written interactive piece, always labelled an illustration, never the spec; runs only inside a locked frame. */
function Illustration({ srcDoc, controls, status }: { srcDoc?: string; controls?: string; status?: "starting" | "failed" | "missing" }) {
  return (
    <section className="flex flex-col gap-2 rounded-sm border p-3" aria-label="Illustration">
      <span className="self-start rounded-sm border px-2 text-xs">Illustration · model-written, not the spec</span>
      <div className="rounded-sm border border-dashed p-3">
        {status === "starting" ? <p className="m-0 text-muted-foreground">Starting the illustration…</p>
          : status === "failed" ? <p role="alert" className="m-0">The illustration failed to start. The explanation above is complete without it.</p>
          : status === "missing" ? <p className="m-0 text-muted-foreground">No illustration: it was refused at submit (over size). The explanation reads in full.</p>
          : <iframe title="Illustration" sandbox="allow-scripts" srcDoc={srcDoc ?? ""} className="block h-48 w-full border-0" />}
        {controls && !status && <p className="m-0 mt-2 text-xs text-muted-foreground">{controls}</p>}
      </div>
    </section>
  )
}

/** Every behaviour with its tests; untested ones first, as their own counted group. Computed, never model-written. */
function CoverageTable({ behaviours, total, sliceHref, citeHref }: { behaviours: Behaviour[]; total: number; sliceHref: (name: string) => string; citeHref: (id: string) => string }) {
  const untested = behaviours.filter(b => b.tests === 0), tested = behaviours.filter(b => b.tests !== 0)
  const HEAD = <thead><tr className="border-b text-left"><th className="w-24 py-1 pr-3">Behaviour</th><th className="py-1 pr-3">Says</th><th className="w-40 py-1 pr-3">Slice</th><th className="w-16 py-1">Tests</th></tr></thead>
  return (
    <div className="flex flex-col gap-3">
      <h3 className="m-0 text-sm font-semibold">Untested · {untested.length}</h3>
      <div tabIndex={0} role="region" aria-label="Behaviours table, scrolls sideways" className="overflow-x-auto overscroll-contain rounded-sm outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"><table className="w-full min-w-[36rem] border-collapse text-sm">{HEAD}<tbody>{untested.map(b => (
        <tr key={b.id} className="border-b align-top"><td className="py-1 pr-3 whitespace-nowrap"><a href={citeHref(b.id)} className="font-mono">{b.id}</a></td><td className="py-1 pr-3">{b.says}</td><td className="py-1 pr-3 whitespace-nowrap">{b.slice && <a href={sliceHref(b.slice)}>{b.slice}</a>}</td><td className="py-1 tabular-nums">0</td></tr>))}</tbody></table></div>
      <h3 className="m-0 text-sm font-semibold">Tested · {total - untested.length}</h3>
      <div tabIndex={0} role="region" aria-label="Behaviours table, scrolls sideways" className="overflow-x-auto overscroll-contain rounded-sm outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"><table className="w-full min-w-[36rem] border-collapse text-sm">
        {HEAD}
        <tbody>{tested.map(b => (
          <tr key={b.id} className="border-b align-top"><td className="py-1 pr-3 whitespace-nowrap"><a href={citeHref(b.id)} className="font-mono">{b.id}</a></td><td className="py-1 pr-3">{b.says}</td>
            <td className="py-1 pr-3 whitespace-nowrap">{b.slice && <a href={sliceHref(b.slice)}>{b.slice}</a>}</td><td className="py-1 tabular-nums">{b.tests ?? "–"}</td></tr>))}</tbody>
      </table></div>
      <p className="m-0 text-xs text-muted-foreground">{tested.length < total - untested.length && <>Showing {tested.length} of {total - untested.length} tested. </>}A dash in Tests: the count per behaviour waits on a mu-spec read.</p>
    </div>
  )
}

// mu-spec's slice colours, sorted names, teal last (J07), as the outline's dots.
const DOT = ["bg-slice-2", "bg-slice-3", "bg-slice-4", "bg-slice-5", "bg-slice-6", "bg-slice-7", "bg-slice-8", "bg-slice-9", "bg-slice-10", "bg-slice-1"]
// B → A → S deepen one brand ramp; the deepest step flips its letter to the brand's ink in dark for contrast.
const LAYER: Record<string, string> = { B: "bg-primary/20", A: "bg-primary/40", S: "bg-primary/70 dark:text-primary-foreground", "": "bg-primary/30" }
/** One bar per slice, in reading order, its length the slice's entries and its parts the entries per layer (B, A, S).
 *  Computed by mu-spec; without the layer split each bar is one part. Every figure is also written as text. */
function SliceBars({ slices, layers, href }: { slices: { id: string; name: string; entries: number }[]; layers?: Record<string, [number, number, number]>; href: (id: string) => string }) {
  const max = Math.max(...slices.map(s => s.entries), 1)
  return (
    <div className="flex flex-col gap-1.5" role="list">
      {slices.map((s, i) => {
        const parts = layers?.[s.id]
        return (
          <div key={s.id} role="listitem" className="grid grid-cols-[12rem_minmax(0,1fr)_2.5rem] items-center gap-2 text-sm max-md:grid-cols-[minmax(0,1fr)_2rem]"
            aria-label={`${s.name}: ${s.entries} entries${parts ? `, behaviour ${parts[0]}, architecture ${parts[1]}, spec ${parts[2]}` : ""}`}>
            <a href={href(s.id)} className="flex min-w-0 items-center gap-2 max-md:col-span-2"><span aria-hidden className={cn("inline-block size-2.5 shrink-0 rounded-full", DOT[[...slices].map(x => x.name).sort().indexOf(s.name) % DOT.length])} /><span className="min-w-0 whitespace-nowrap">{i + 1} {s.name}</span></a>
            {/* A rounded pill; the layers are steps of one brand ramp (B light → S deep) with a hairline gap at each
                join, so they read apart without a rainbow (Andrey 2026-12-13). */}
            <span className="flex h-5 min-w-5 gap-0.5 overflow-hidden rounded-full" style={{ width: `${(s.entries / max) * 100}%` }}>
              {(parts ? (["B", "A", "S"] as const).map((l, j) => [l, parts[j]] as const) : [["", s.entries] as const]).filter(([, v]) => v > 0).map(([l, v]) => (
                <span key={l} className={cn("min-w-0 overflow-hidden text-center text-xs leading-5 text-foreground", LAYER[l])} style={{ flex: v }}><span className="max-md:hidden">{v / s.entries >= 0.15 ? l : ""}</span></span>))}
            </span>
            <span className="text-right tabular-nums">{s.entries}</span>
          </div>)
      })}
      {layers && <p className="m-0 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
        {(["B", "A", "S"] as const).map(l => <span key={l} className="inline-flex items-center gap-1"><span aria-hidden className={cn("inline-block h-2.5 w-4 rounded-full", LAYER[l])} />{{ B: "behaviour", A: "architecture", S: "spec" }[l]}</span>)}
        <span>· layer split: SAMPLE until mu-spec's per-slice layer read exists</span></p>}
    </div>
  )
}

type View = "previous" | "current" | "differences"
/** Which two versions a page shows, and the switch between previous, current and the differences (S16). The view is in the address. */
/** `disabled`: there is no earlier generation, so only the current version can be shown. `error`: the picked earlier
 *  generation could not be read; the picker is marked invalid and says why. The active segment's fill changes on
 *  --duration-fast (colour only, so reduced motion keeps it). */
function VersionSwitch({ view, href, previous, current, generations, onPick, currentHref, disabled, error }: {
  view: View; href: (v: View) => string; previous: string; current: string; generations?: string[]; onPick?: (g: string) => void; currentHref: string
  disabled?: boolean; error?: string
}) {
  const uid = useId()
  const seg = "px-3 py-1 capitalize no-underline transition-colors duration-(--duration-fast) ease-(--ease-out) motion-reduce:transition-none"
  return (
    <div className="flex flex-wrap items-baseline gap-x-4 gap-y-2 rounded-lg border bg-card p-4 text-sm">
      <span role="group" aria-label="Version shown" className="inline-flex overflow-hidden rounded-md border border-input">
        {(["previous", "current", "differences"] as const).map(v => disabled && v !== "current"
          ? <span key={v} role="link" aria-disabled="true" aria-describedby={`${uid}-none`} className={cn(seg, "cursor-not-allowed text-muted-foreground")}>{v}</span>
          : <a key={v} href={href(v)} aria-current={v === (disabled ? "current" : view) ? "true" : undefined} className={cn(seg, "text-foreground hover:bg-accent outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:ring-inset", v === (disabled ? "current" : view) && "bg-primary/15 font-semibold outline outline-1 -outline-offset-1 outline-primary hover:bg-primary/15")}>{v}</a>)}
      </span>
      {!disabled && <label className="inline-flex items-baseline gap-1">previous:
        <select value={previous} disabled={disabled} onChange={e => onPick?.(e.target.value)} aria-invalid={error ? true : undefined} aria-describedby={error ? `${uid}-error` : undefined}
          className="rounded-md border border-input bg-transparent px-2 py-1 outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50 disabled:cursor-not-allowed disabled:opacity-50 aria-invalid:border-destructive">
          {(generations ?? [previous]).map(g => <option key={g} value={g}>generation {g}</option>)}
        </select>
      </label>}
      {disabled && <span id={`${uid}-none`} className="text-muted-foreground">no earlier generation to compare with</span>}
      {error && <span id={`${uid}-error`} role="alert" className="basis-full text-destructive">{error}</span>}
      <span>current: generation {current}</span>
      <a href={currentHref}>Open the current page</a>
    </div>
  )
}

/** A section with no difference between the two versions, folded to one line (C24). */
function Unchanged({ title }: { title: string }) {
  return <p className="m-0 border-t py-1.5 text-sm">{title} · unchanged</p>
}

export { Block, Prose, FlowDiagram, RuleTable, Illustration, CoverageTable, MarkTag, Diff, DiffLine, VersionSwitch, Unchanged, SliceBars }
export type { View }
