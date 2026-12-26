import { useId, useState } from "react"
import { cn } from "@/lib/utils"
import { Button } from "@/components/ui/button"
import type { Generation, Slice, Slots } from "@/lib/view"
import { genLabel, plural } from "@/lib/view"

// Main-page parts of the generated spec view (02-spec S01–S05, S11). Computed figures come in as props from mu-spec's
// reads; authored text comes in as props from the stored generation. Stored text is rendered as text, never markup.

/** Entry ids an authored line rests on, kept apart from the reading text; each opens its entry. */
function Cites({ ids, href }: { ids: string[]; href: (id: string) => string }) {
  return <span className="text-xs text-muted-foreground">{ids.map((id, i) => <span key={id}>{i > 0 && " · "}<a href={href(id)} className="font-mono whitespace-nowrap">{id}</a></span>)}</span>
}

/** Marks something whose cited entries were superseded since it was generated; never blocks reading. */
function StaleMark({ reason }: { reason?: string }) {
  return <span className="ml-1 inline-flex items-center gap-1 rounded-sm border border-status-warn px-1 text-xs" title={reason}><span aria-hidden className="size-1.5 rounded-full bg-status-warn" />stale{reason && <span data-why={`: ${reason}`} className="before:absolute before:-m-px before:h-px before:w-px before:overflow-hidden before:whitespace-nowrap before:[clip-path:inset(50%)] before:content-[attr(data-why)]" />}</span>
}

/** When the authored parts were generated, what that covered, and regenerate (not connected until generation is decided). */
/** When the authored parts were generated, and on the overview the way to regenerate (J08). Regenerate only records a
 *  request in mu-spec's queue; a session on pu picks it up. Without `onRegenerate` it is not connected (disabled). */
function GenerationLine({ at, covered, uncovered, open, regenerate }: { at?: string | null; covered?: string; uncovered?: number; open?: boolean; regenerate?: { pending?: boolean; onRegenerate?: () => void; off?: string } }) {
  const why = regenerate?.off ? regenerate.off : !regenerate?.onRegenerate ? "not connected yet" : regenerate.pending ? "requested · waiting for a session" : ""
  return (
    <span className="text-sm">
      {at === undefined ? null : at ? <>{open ? "Generating since" : "Generated"} {at}{uncovered ? ` · not covered by generation ${uncovered}` : covered && ` · covered ${open ? "so far " : ""}${covered}`}</> : "Never generated"}
      {regenerate && <><Button data-block="regenerate" variant="outline" size="sm" disabled={!!why} onClick={regenerate.onRegenerate} aria-describedby={why ? "regenerate-why" : undefined}
        title={why ? `Regenerate: ${why}` : "Ask for a new generation"} className="ml-3 border-primary font-semibold">Regenerate</Button>
        {why && <span id="regenerate-why" className="ml-1 text-xs text-muted-foreground">{why}</span>}</>}
    </span>
  )
}

// The slice's Spine colour, as mu-spec's outline: sorted names, teal (slice-1) last, so a slice reads the same in both (J07).
const DOT = ["bg-slice-2", "bg-slice-3", "bg-slice-4", "bg-slice-5", "bg-slice-6", "bg-slice-7", "bg-slice-8", "bg-slice-9", "bg-slice-10", "bg-slice-1"]
function SliceDot({ name, all }: { name: string; all: Slice[] }) {
  const sorted = all.map(s => s.name).sort()
  return <span aria-hidden className={cn("inline-block size-2.5 shrink-0 rounded-full", DOT[sorted.indexOf(name) % DOT.length])} />
}

/** Every count the same way: grouped thousands (1,234), tabular figures set by the caller. */
const fmt = (n: number) => n.toLocaleString("en-US")

type Status = { sound: boolean; complete: boolean; clean: boolean; findings: number; split: number; cosmetic: number; other: string; unserved: number; unassignedTests: number; waiting: number; staleSubpages: number }
/** The corpus's health in one reading: an overall line, then one cell per check. Every figure computed by mu-spec. */
function StatusStrip({ status, unread, firstGeneration, loading, changesHref, staleHref, layers }: { status: Status; unread: number; firstGeneration?: boolean; loading?: boolean; changesHref?: string; staleHref?: string; layers?: [string, number][] }) {
  // Andrey 2026-12-13: gates on one line, name + mark only; 1–2 word labels; big numbers filling each cell; no repeats.
  const to = (href: string | undefined, x: React.ReactNode) => (href ? <a href={href}>{x}</a> : x)
  const dot = (tone: "ok" | "down" | "warn") => <span aria-hidden className={cn("mr-1.5 inline-block size-2.5 rounded-full", tone === "ok" ? "bg-status-ok" : tone === "down" ? "bg-status-down" : "bg-status-warn")} />
  const gates = ([["sound", "unsound", status.sound], ["complete", "not complete", status.complete], ["clean", "not clean", status.clean]] as const)
  const entries = layers?.reduce((n, [, c]) => n + c, 0)
  const cells: [string, number | undefined, React.ReactNode?, string?][] = [
    ["Findings", status.findings, undefined, `${fmt(status.split)} split ownership · other: ${status.other}`],
    ["Cosmetic", status.cosmetic], ["Unserved", status.unserved], ["Unassigned tests", status.unassignedTests],
    ["Waiting", status.waiting, <a href="#/queues" className="text-xs font-normal">open</a>],
    ...(layers ? [["Entries", entries, <span className="text-xs font-normal text-muted-foreground">{layers.map(([l, c]) => `${l} ${fmt(c)}`).join(" · ")}</span>] as [string, number | undefined, React.ReactNode]] : []),
  ]
  return (
    <div className="flex flex-col gap-3">
      <p aria-label="Gates" className="m-0 flex flex-wrap items-center gap-x-5 gap-y-1 font-semibold">
        {gates.map(([ok, bad, pass]) => <span key={ok} className="inline-flex items-center whitespace-nowrap">{dot(pass ? "ok" : "down")}{pass ? ok : bad}</span>)}
        {!loading && status.staleSubpages > 0 && <span className="inline-flex items-center font-normal">{dot("warn")}{to(staleHref, `${status.staleSubpages} stale`)}</span>}
        {!loading && !firstGeneration && unread > 0 && <span className="inline-flex items-center font-normal">{dot("warn")}{to(changesHref, `${fmt(unread)} unread`)}</span>}
        {firstGeneration && <span className="font-normal text-muted-foreground">first generation</span>}
      </p>
      <dl aria-busy={loading || undefined} className="m-0 grid grid-cols-5 gap-3 max-lg:grid-cols-3 max-md:grid-cols-2">
        {cells.map(([k, n, extra, title]) => (
          <div key={k} title={title} data-block={k === "Entries" ? "entries" : undefined} className={`${k === "Entries" ? "col-span-full " : ""}flex flex-col gap-1 border-l-2 border-border py-1 pl-3`}>
            <dt className="text-xs text-muted-foreground">{k}</dt>
            <dd className="m-0 flex flex-wrap items-baseline gap-x-2 text-2xl font-semibold tabular-nums">
              {loading || n === undefined ? <span className="rounded-sm bg-muted"><span className="invisible">000</span></span> : fmt(n)}{!loading && extra}
            </dd>
          </div>))}
      </dl>
    </div>
  )
}

type IntentText = { headline: string; body: string[]; cites: string[]; from: string }
/** What the app is and delivers: a headline and one or two paragraphs the agent writes from the I and B layers, entries
 *  cited outside the text, the literal layer one link away in Read (Andrey 2026-11-25). Stored text, never markup. */
function IntentPresentation({ text, citeHref, readHref, versionsHref, stale }: { text: IntentText; citeHref: (id: string) => string; readHref: string; versionsHref?: string; stale?: string }) {
  return (
    <div className="flex flex-col gap-2">
      {stale && <p className="m-0"><StaleMark reason={stale} /> {stale}</p>}
      <h3 className="m-0 text-lg font-semibold text-balance">{text.headline}</h3>
      {text.body.map((p, i) => <p key={i} className="m-0 max-w-[760px]">{p}</p>)}
      <p className="m-0"><span className="text-xs text-muted-foreground">cites </span><Cites ids={text.cites} href={citeHref} /></p>
      <p className="m-0 text-xs"><a href={readHref}>The intent layer word for word, in Read →</a>{versionsHref && <> · <a href={versionsHref}>compare with the previous version</a></>}</p>
    </div>
  )
}

/** What the app is for, in the project's own words, verbatim (the I layer): shown until a generation writes the presentation. */
function IntentList({ entries, href }: { entries: [string, string][]; href: (id: string) => string }) {
  return <ol className="m-0 flex list-decimal flex-col gap-1 pl-6">{entries.map(([id, text]) => <li key={id}>{text} <Cites ids={[id]} href={href} /></li>)}</ol>
}

type RowHrefs = { sliceHref: (name: string) => string; citeHref: (id: string) => string; compareHref: (name: string) => string }
function ChangeRows({ changes, slices, sliceHref, citeHref, compareHref, compact }: { changes: Generation["changes"]; slices: Slice[]; compact?: boolean } & RowHrefs) {
  const stale = (name: string) => slices.find(s => s.name === name)?.stale
  if (compact) return <>{changes.map((c, i) => (
    <div key={i} className="border-b py-1.5 text-sm">
      <a href={sliceHref(c.slice)}>{c.slice}</a>{stale(c.slice) && <StaleMark reason={stale(c.slice)} />}: {c.text}
      <div className="text-xs text-muted-foreground">{c.scope} · <a href={compareHref(c.slice)}>compare</a> · <span className="whitespace-nowrap">cites</span> <Cites ids={c.cites} href={citeHref} /></div>
    </div>))}</>
  return <>{changes.map((c, i) => (
    <div key={i} className="grid grid-cols-[minmax(0,1fr)_14rem] gap-3 border-b py-2 max-md:grid-cols-1">
      <div><a href={sliceHref(c.slice)}>{c.slice}</a>{stale(c.slice) && <StaleMark reason={stale(c.slice)} />}: {c.text}
        <div className="text-xs text-muted-foreground">{c.scope} · <a href={compareHref(c.slice)}>compare with the previous version</a></div></div>
      <div className="border-l pl-2 max-md:border-l-0 max-md:pl-0"><span className="text-xs text-muted-foreground">cites </span><Cites ids={c.cites} href={citeHref} /></div>
    </div>))}</>
}

/** Unread changes, stacked per generation until marked read, the newest `limit` shown and the rest counted with the way to
 *  them, so nothing sits out of sight; one summary line once all are read; nothing on a first generation. */
function ChangeList({ generations, slices, sliceHref, citeHref, compareHref, allHref, firstGeneration, readAt, onMarkRead, limit = 6, compact, listClassName }: {
  generations: Generation[]; slices: Slice[]; allHref: string; firstGeneration?: boolean; readAt?: string; onMarkRead?: () => void; limit?: number; compact?: boolean; listClassName?: string
} & RowHrefs) {
  if (firstGeneration)
    return <p className="m-0"><b>First generation · everything is new.</b> There is no earlier generation to compare with; every explanation on this page and its subpages is new. From the next generation on, changes are listed here until you mark them read.</p>
  if (!generations.length)
    return <p role="status" className="m-0">All changes read{readAt && ` · marked read ${readAt}`}. They stay listed in <a href={allHref} className="whitespace-nowrap">all changes</a>.</p>
  const count = generations.reduce((n, g) => n + g.changes.length, 0)
  let left = limit
  const shown = generations.map(g => { const c = g.changes.slice(0, Math.max(left, 0)); left -= c.length; return { ...g, shown: c } })
  const hidden = count - Math.min(count, limit)
  return (
    <div className="flex min-h-0 flex-col">
      <p className="m-0 text-xs text-muted-foreground">
        {plural(generations.length, "generation")}, {plural(count, "change")}: {generations.map(g => `${genLabel(g)}: ${g.changes.length}`).join(" · ")}
        {hidden > 0 && <> · showing the newest {limit}; <a href={allHref}>{hidden} more in all changes</a></>}
      </p>
      <div data-block="changelist" className={listClassName}>{shown.map(g => (
        <section key={g.n} aria-label={`Generation ${genLabel(g)}`} className="border-t py-2">
          <h3 className="m-0 text-sm font-semibold">Generation {genLabel(g)} · {plural(g.changes.length, "change")} · {g.note}</h3>
          {g.shown.length ? <ChangeRows changes={g.shown} slices={slices} sliceHref={sliceHref} citeHref={citeHref} compareHref={compareHref} compact={compact} />
            : <p className="m-0 text-xs"><a href={allHref}>its {plural(g.changes.length, "change")} {g.changes.length === 1 ? "is" : "are"} in all changes</a></p>}
          {g.shown.length > 0 && g.shown.length < g.changes.length && <p className="m-0 pt-1 text-xs"><a href={allHref}>{g.changes.length - g.shown.length} more from this generation in all changes</a></p>}
        </section>))}</div>
      <p className="m-0 mt-2 flex flex-wrap items-baseline gap-3 text-sm">
        <Button variant="outline" size="sm" onClick={onMarkRead}>Mark as read</Button>
        <a href={allHref}>All changes, every generation →</a>
      </p>
    </div>
  )
}

/** A read generation folded to its heading; its lines render only when opened (nothing laid out out of sight). */
function Folded({ count, children }: { count: number; children: React.ReactNode }) {
  const [open, setOpen] = useState(false), id = useId()
  // J05: the one motion of this page: the caret turns and the opened lines fade in on --duration-fast (none when reduced).
  return <>
    <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} aria-controls={id} className="inline-flex min-h-6 items-center gap-1 self-start rounded-sm text-xs underline outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50">
      <span aria-hidden className={cn("inline-block no-underline transition-transform duration-(--duration-fast) ease-(--ease-out) motion-reduce:transition-none", open && "rotate-90")}>▸</span>
      {open ? "hide" : "show"} its {plural(count, "change")}</button>
    {open && <div id={id} className="flex flex-col animate-in fade-in duration-(--duration-fast) ease-(--ease-out) motion-reduce:animate-none">{children}</div>}
  </>
}

/** Every generation, newest first; unread ones open, read ones folded to their heading line (C20, C21). */
function GenerationHistory({ generations, first, slices, sliceHref, citeHref, compareHref, loading }: {
  generations: Generation[]; first?: string; slices: Slice[]; loading?: boolean
} & RowHrefs) {
  const rows = (g: Generation) => <ChangeRows changes={g.changes} slices={slices} sliceHref={sliceHref} citeHref={citeHref} compareHref={compareHref} />
  return (
    <div className="flex flex-col gap-4">
      {generations.map((g, i) => (
        <section key={g.n} data-block={`gen-${i}`} className="flex flex-col gap-1 rounded-lg border bg-card p-4">
          <h2 className="m-0 text-base font-semibold">Generation {genLabel(g)}<span className="ml-2 text-xs font-normal text-muted-foreground">{g.changes.length ? `${plural(g.changes.length, "change")} · ` : ""}{g.note}</span></h2>
          {loading ? <div role="status" aria-busy="true" aria-label="loading changes" className="flex flex-col gap-1.5">{g.changes.map((_, j) => <span key={j} className="flex flex-col gap-1 border-b py-1"><span className="block h-4 w-3/4 rounded-sm bg-muted" /><span className="block h-3 w-1/3 rounded-sm bg-muted" /></span>)}</div>
            : !g.changes.length ? <p className="m-0 text-muted-foreground">changes not explained: the change lines for this generation were refused at submit</p>
            : g.read ? <Folded count={g.changes.length}>{rows(g)}</Folded>
            : rows(g)}
        </section>))}
      {first && <section data-block="firstgen" className="flex flex-col gap-1 rounded-lg border bg-card p-4">
        <h2 className="m-0 text-base font-semibold">Generation {first}<span className="ml-2 text-xs font-normal text-muted-foreground">first generation</span></h2>
        <p className="m-0">{generations.length ? "Everything was new: no changes to list." : "Everything is new: there is no earlier generation, so there are no changes to list."}</p>
      </section>}
    </div>
  )
}

const slotText = (s: Slots) => {
  const missing = ([["data flow", s.dataFlow], ["information flow", s.infoFlow], ["gates", s.gates]] as const).filter(([, v]) => !v).map(([n]) => n)
  return missing.length ? `not explained: ${missing.join(", ")}` : "all 3 explained"
}
/** Every slice in reading order with its one- or two-sentence summary and which slots are explained. */
const REACHED = (l: [number, number, number]) => (l[2] ? "spec" : l[1] ? "architecture" : "behaviour")
/** Every slice in reading order with its one- or two-sentence summary, which slots are explained, and a sum of entries.
 *  With `layers` (the all-slices page): each slice's B · A · S entries, the furthest layer reached, and tests. */
function SliceIndex({ slices, href, generated = true, layers, sumHref }: { slices: Slice[]; href: (id: string) => string; generated?: boolean; layers?: Record<string, [number, number, number]>; sumHref?: string }) {
  const total = slices.reduce((n, s) => n + s.entries, 0)
  const sum = (i: 0 | 1 | 2) => slices.reduce((n, s) => n + (layers?.[s.id]?.[i] ?? 0), 0)
  return (
    <div tabIndex={0} role="region" aria-label="Slices table, scrolls sideways" className="overflow-x-auto overscroll-contain rounded-sm outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"><table className="w-full min-w-[40rem] border-collapse text-sm">
      <thead><tr className="border-b text-left"><th className="py-1 pr-2 text-right">#</th><th className="py-1 pr-2">Slice</th>{layers && <><th className="py-1 pr-2">Reached</th><th className="py-1 pr-2 text-right">B · A · S</th></>}<th className="py-1 pr-2">Slots</th><th className="py-1 text-right">Entries</th>{layers && <th className="py-1 pl-2">Tests</th>}</tr></thead>
      <tbody>{slices.map((s, i) => (
        <tr key={s.id} className="border-b align-top">
          <td className="py-2 pr-2 text-right tabular-nums">{i + 1}</td>
          <td className="py-2 pr-2"><SliceDot name={s.name} all={slices} /> <a href={href(s.id)}>{s.name}</a>{s.stale && <StaleMark reason={s.stale} />}<div className="text-xs text-muted-foreground">{generated ? s.summary : "not generated yet"}</div></td>
          {layers && <><td className="py-2 pr-2">{layers[s.id] ? REACHED(layers[s.id]) : "–"}</td><td className="py-2 pr-2 text-right whitespace-nowrap tabular-nums">{layers[s.id]?.join(" · ") ?? "–"}</td></>}
          <td className="py-2 pr-2 text-xs">{generated ? slotText(s.slots) : "—"}</td>
          <td className="py-2 text-right tabular-nums">{s.entries}</td>
          {layers && <td className="py-2 pl-2 text-right tabular-nums">{s.tests ?? <span className="text-xs text-muted-foreground">–</span>}</td>}
        </tr>))}</tbody>
      {(generated || !sumHref) && <tfoot><tr data-block={sumHref ? "sliceSum" : undefined} className="align-top">
        <td /><td className="py-2 pr-2"><b>All {slices.length} slices</b>{sumHref && <span className="text-xs text-muted-foreground"> · <a href={sumHref}>distribution and layers →</a></span>}</td>
        {layers && <><td /><td className="py-2 pr-2 text-right whitespace-nowrap tabular-nums">{sum(0)} · {sum(1)} · {sum(2)}</td></>}
        <td /><td className="py-2 text-right font-semibold tabular-nums">{total}</td>{layers && <td />}
      </tr></tfoot>}
    </table></div>
  )
}

/** Previous and next slice in reading order, and the way back; the next slice is the slice page's primary action. */
function SliceNav({ prev, next, position, total, topics = [], links }: { prev?: { href: string; label: string }; next?: { href: string; label: string; stale?: string }; position: number; total: number; topics?: { href: string; label: string }[]; links: { href: string; label: string }[] }) {
  const group = (label: string, xs: { href: string; label: string }[]) => xs.length > 0 && <span><span className="text-muted-foreground">{label}: </span>{xs.map((l, i) => <span key={l.href}>{i > 0 && " · "}<a href={l.href}>{l.label}</a></span>)}</span>
  return (
    <nav aria-label="Slices" className="flex flex-wrap items-baseline gap-x-3 gap-y-1 text-sm">
      {prev && <a href={prev.href}>← {prev.label}</a>}
      <b className="tabular-nums">{position} of {total}</b>
      {next && <span><a href={next.href}>Next: {next.label} →</a>{next.stale && <StaleMark reason={next.stale} />}</span>}
      {group("topics", topics)}{group("see also", links)}
    </nav>
  )
}

type HubEntry = { group: string; label: string; href: string; note: string }
/** The overview as the hub (Andrey 2026-11-29): one entry per page, never two pages in one, each a whole link. */
function PageHub({ entries }: { entries: HubEntry[] }) {
  return (
    <ul className="m-0 grid list-none grid-cols-3 gap-3 p-0 max-md:grid-cols-2">
      {entries.map(x => (
        <li key={x.group}><a href={x.href} className="flex h-full flex-col gap-1 rounded-md border bg-background p-3 text-foreground no-underline hover:border-primary focus-visible:border-primary outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50">
          <span className="text-xs text-muted-foreground">{x.group}</span>
          <span className="text-sm font-semibold underline underline-offset-4">{x.label}</span>
          <span className="text-xs text-muted-foreground">{x.note}</span>
        </a></li>))}
    </ul>
  )
}

/** Every topic page: title, what it explains, the slices it touches, illustration or not (S20 on the overview, S24 on all topics). */
function TopicList({ topics, href, sliceHref, compact }: { topics: { id: string; title: string; illustration: boolean; line: string; touches: string[]; stale?: string; kind?: string; slice?: string | null; coverage?: { behaviour: { cited: number; total: number } } }[]; href: (id: string) => string; sliceHref: (name: string) => string; compact?: boolean }) {
  if (!topics.length) return <p className="m-0 text-muted-foreground">No topic pages yet. Topic pages are agreed between you and the agent for this project; none exists.</p>
  return (
    <ul className="m-0 flex list-none flex-col p-0">
      {topics.map(t => (
        <li key={t.id} className="border-b py-2">
          <a href={href(t.id)}>{t.title}</a>{t.stale && <StaleMark reason={t.stale} />}<span className="text-xs text-muted-foreground"> · {t.kind === "slice" ? (t.coverage ? `slice topic · explains ${t.coverage.behaviour.cited} of ${t.coverage.behaviour.total} behaviours` : "slice topic") : t.kind === "custom" ? (t.slice ? `custom, under ${t.slice}` : "custom, project-wide") : t.kind === "generated" ? "earlier generated topic" : t.illustration ? "illustration" : "blocks only"}</span>
          <div className="text-sm">{t.line}</div>
          {!compact && t.touches.length > 0 && <div className="text-xs text-muted-foreground">touches {t.touches.map((n, i) => <span key={n}>{i > 0 && ", "}<a href={sliceHref(n)} className="whitespace-nowrap">{n}</a></span>)}</div>}
        </li>))}
    </ul>
  )
}

type Crumb = { label: string; href?: string }
/** Where this page sits, as links back up from inside the page (Andrey 2026-11-29: navigate from everywhere to everywhere). */
function Crumbs({ trail }: { trail: Crumb[] }) {
  return (
    <nav aria-label="Where you are" data-block="crumbs" className="text-sm">
      {trail.map((c, i) => <span key={i}>{i > 0 && " › "}{c.href ? <a href={c.href}>{c.label}</a> : <b aria-current={i === trail.length - 1 ? "page" : undefined}>{c.label}</b>}</span>)}
    </nav>
  )
}

/** A titled section of a page, framed. */
function Panel({ title, sub, block, children }: { title: string; sub?: string; block: string; children: React.ReactNode }) {
  return (
    <section data-block={block} className="flex scroll-mt-4 flex-col gap-3 rounded-lg border bg-card p-4 text-card-foreground">
      <h2 className="m-0 text-base font-semibold">{title}{sub && <span className="ml-2 text-xs font-normal text-muted-foreground">{sub}</span>}</h2>
      {children}
    </section>
  )
}

export { PageHub, TopicList, Crumbs, Cites, StaleMark, GenerationLine, StatusStrip, IntentPresentation, IntentList, ChangeList, GenerationHistory, SliceIndex, SliceNav, Panel, slotText }
export type { IntentText, Crumb, HubEntry }
