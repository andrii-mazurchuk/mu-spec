import { useState, type ReactNode } from "react"
import type { Part } from "@/components/ui/visual"

// The v4 topic page's parts (topic-pages brief S01–S05, approved there 2026-12-24 and carried over when it closed
// 2026-12-26), in the spec view's look: panels on a 1px rule, cites in the mono face, stale in status-warn.

type Href = (id: string) => string
const Cites = ({ ids, href }: { ids: string[]; href: Href }) => !ids.length ? null : (
  <p className="m-0 text-xs text-muted-foreground">cites {ids.map((id, i) => <span key={id}>{i > 0 && " · "}<a href={href(id)} className="font-mono whitespace-nowrap">{id}</a></span>)}</p>
)

/** S01: the one question the page teaches, first, with its one-sentence answer. No question = not generated yet. */
export function LeadQuestion({ question, answer, cites, citeHref }: { question?: string; answer?: string; cites?: string[]; citeHref: Href }) {
  return (
    <section data-block="lead" className="flex flex-col gap-2 rounded-lg border bg-card p-4 text-card-foreground">
      <p className="m-0 text-xl font-semibold text-balance">{question ?? "Not generated yet"}</p>
      <p className="m-0 max-w-[760px]">{question ? answer : "This topic is defined, but no page has been written for it yet. The next Regenerate writes it."}</p>
      {question && cites && <Cites ids={cites} href={citeHref} />}
    </section>
  )
}

/** S02: one sub-question, its visual first, then a 1–3 sentence caption, cites, an optional deeper topic and the full
 *  explanation folded. `note` (stale) sits under the heading; `part` (the opened part) under the visual. */
export function QuestionSection({ id, block, question, note, visual, part, caption, cites, citeHref, deeper, details }: {
  id: string; block?: string; question: string; note?: ReactNode; visual: ReactNode; part?: ReactNode; caption?: string; cites: string[]; citeHref: Href
  deeper?: { label: string; href: string }; details?: string
}) {
  const [open, setOpen] = useState(false) // closed details render no text, so nothing hidden is measured or read
  return (
    <section id={id} data-block={block} className="flex scroll-mt-4 flex-col gap-2">
      <h2 className="m-0 text-lg font-semibold text-balance">{question}</h2>
      {note}
      {visual}
      {part}
      {caption && <p className="m-0 max-w-[760px]">{caption}</p>}
      <Cites ids={cites} href={citeHref} />
      {deeper && <a href={deeper.href} className="self-start rounded-md border border-border px-2 py-0.5 text-sm no-underline hover:border-primary">{deeper.label} →</a>}
      {details && (
        <details onToggle={e => setOpen(e.currentTarget.open)} className="max-w-[760px] border-t border-border py-1.5">
          <summary className="cursor-pointer text-sm font-semibold">The full explanation</summary>
          {open && <p className="mt-1.5 mb-0">{details}</p>}
        </details>
      )}
    </section>
  )
}

/** The opened part of a visual (C04): its purpose, its entries, and a link to its own topic or slice. */
export function PartPanel({ part, citeHref, linkLabel }: { part: Part; citeHref: Href; linkLabel?: string }) {
  return (
    <div data-block="partpanel" aria-live="polite" className="max-w-[560px] rounded-md border border-primary/60 bg-card px-3 py-2 text-sm">
      <b>{part.label}</b>{part.note && <> · {part.note}</>}
      {part.entries.length > 0 && <div className="text-xs text-muted-foreground">entries {part.entries.map((id, i) => <span key={id}>{i > 0 && " · "}<a href={citeHref(id)} className="font-mono">{id}</a></span>)}</div>}
      {part.href && <a href={part.href} className="text-xs">{linkLabel ?? "its own topic"} →</a>}
    </div>
  )
}

export type LinkItem = { title: string; href?: string; why: string; removed?: boolean }
/** S04: forward links (authored, each with why; a retired target shows as removed), backlinks (computed, their why
 *  quoted from the linking page), and on a slice topic the custom topics under it. */
export function TopicLinks({ forward, back, childTopics }: { forward: LinkItem[]; back: LinkItem[]; childTopics?: { title: string; href: string }[] }) {
  const item = (l: LinkItem, quote: boolean) => (
    <li key={l.title + l.why} className="mb-1.5 break-words">
      {l.removed ? <>{l.title} <i>(removed)</i></> : l.href ? <a href={l.href}>{l.title}</a> : l.title}
      <span className="block text-xs text-muted-foreground">{quote ? `"${l.why}"` : l.why}</span>
    </li>
  )
  const list = (title: string, items: LinkItem[], quote: boolean, none: string) => (
    <div><h3 className="m-0 mb-1.5 text-sm font-semibold">{title}</h3>{items.length ? <ul className="m-0 list-disc ps-5">{items.map(l => item(l, quote))}</ul> : <p className="m-0 text-sm text-muted-foreground">{none}</p>}</div>
  )
  return (
    <section data-block="links" className="flex flex-col gap-4 rounded-lg border bg-card p-4 text-card-foreground">
      {childTopics && childTopics.length > 0 && (
        <div data-block="children"><h3 className="m-0 mb-1.5 text-sm font-semibold">Topics under this slice</h3>
          <ul className="m-0 list-disc ps-5">{childTopics.map(c => <li key={c.href} className="mb-1"><a href={c.href}>{c.title}</a></li>)}</ul></div>
      )}
      <div className="grid gap-4 md:grid-cols-2">
        {list("Leads to", forward, false, "No forward links yet.")}
        {list("Linked from", back, true, "Nothing links here yet.")}
      </div>
    </section>
  )
}

/** S05: on a slice topic only, the slice's computed size and progress in one quiet line (numbers from mu-spec). */
export function SliceFacts({ entries, reached, tests }: { entries: number; reached?: string | null; tests?: number }) {
  const n = (v: number) => v.toLocaleString("en-US")
  return (
    <span data-block="slicefacts" className="tabular-nums">
      {n(entries)} {entries === 1 ? "entry" : "entries"}{reached && <> · reached {reached}</>}{tests !== undefined && <> · {n(tests)} {tests === 1 ? "test" : "tests"}</>}
    </span>
  )
}

/** C15: the one section in five allowed without a visual says why, in the reader's words. */
export const NoVisualNote = ({ reason }: { reason: string }) => <p data-block="novisual" className="m-0 text-sm text-muted-foreground">no visual: "{reason}"</p>

/** The project's own words: each term with what it means here (overview: all of them; a topic page: the ones it uses). */
export function Glossary({ terms, citeHref, title }: { terms: { term: string; means: string; cites: string[] }[]; citeHref: Href; title?: string }) {
  return (
    <div className="flex flex-col gap-2">
      {title && <h2 className="m-0 text-sm font-semibold">{title}</h2>}
      <dl className="m-0 grid gap-x-4 gap-y-2 sm:grid-cols-[minmax(0,12rem)_minmax(0,1fr)]">
        {terms.map(t => <div key={t.term} className="contents">
          <dt className="font-semibold break-words">{t.term}</dt>
          <dd className="m-0 max-w-[760px]">{t.means} {t.cites.length > 0 && <span className="text-xs text-muted-foreground">({t.cites.map((id, i) => <span key={id}>{i > 0 && " · "}<a href={citeHref(id)} className="font-mono">{id}</a></span>)})</span>}</dd>
        </div>)}
      </dl>
    </div>
  )
}

/** The glossary terms a page's own text uses (whole word, any case), in glossary order. */
export const termsIn = <T extends { term: string }>(terms: T[], text: string) => {
  const low = text.toLowerCase()
  return terms.filter(t => { const w = t.term.toLowerCase().replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); return new RegExp(`(^|[^a-z0-9])${w}($|[^a-z0-9])`).test(low) })
}

/** v5 header: a few paragraphs that set up the problem, then its visual (typically a scene), before the lead question. */
export function TopicIntro({ body, visual, cites, citeHref }: { body: string[]; visual?: ReactNode; cites: string[]; citeHref: Href }) {
  return (
    <section data-block="intro" className="flex flex-col gap-3">
      {body.map((p, i) => <p key={i} className="m-0 max-w-[760px]">{p}</p>)}
      {visual}
      <Cites ids={cites} href={citeHref} />
    </section>
  )
}

/** v5 coverage, one quiet line: how much of its slice the page explains (report only). */
export const coverageLine = (c: { behaviour: { cited: number; total: number }; architecture: { cited: number; total: number } }) =>
  `explains ${c.behaviour.cited} of ${c.behaviour.total} behaviours · ${c.architecture.cited} of ${c.architecture.total} architecture entries`
