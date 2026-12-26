import { useEffect, useMemo, useRef, useState } from "react"
import kit from "@/lib/kit.js?raw"
import { framed, type KitSpec } from "@/lib/view"

export type { KitSpec }
/** An opened part of a visual, as the frame reports it (validated: the frame runs agent-written content). */
export type Part = { id: string; label: string; note?: string; entries: string[]; href?: string }

// Tier-3 sandbox: framed() puts the frame's CSP (view.ts FRAME_CSP) first in every srcdoc; sandbox="allow-scripts" only.
const W = 1000, H = 440, MIN = 0.6 // below MIN (a phone) the frame keeps MIN and scrolls sideways instead of shrinking
export const srcdocOf = (spec: KitSpec, dark = true) =>
  framed(`<!doctype html><html data-theme="${dark ? "dark" : "light"}"><head><meta charset="utf-8"></head><body><script type="application/json" id="sim">${JSON.stringify(spec).replace(/</g, "\\u003c")}</script><script>${kit}</script></body></html>`)

/** The page's theme (the node puts .dark on <html>); the frame is redrawn in it, so a diagram never sits dark on a light page. */
function useDark() {
  const get = () => document.documentElement.classList.contains("dark")
  const [dark, setDark] = useState(get)
  useEffect(() => {
    const mo = new MutationObserver(() => setDark(get()))
    mo.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] })
    return () => mo.disconnect()
  }, [])
  return dark
}

const TOPIC_HREF = /^#\/topic\?page=[a-z0-9-]{1,60}$/
const text = (v: unknown, max: number) => (typeof v === "string" && v.trim() && v.length <= max ? v : undefined)
/** Only well-formed parts pass; an href must be a topic route, never anything the frame chose. */
export function toPart(d: unknown): Part | null {
  if (!d || typeof d !== "object") return null
  const o = d as Record<string, unknown>
  const id = text(o.id, 24), label = text(o.label, 120)
  if (!id || !label) return null
  const entries = Array.isArray(o.entries) ? o.entries.filter((x): x is string => !!text(x, 24)).slice(0, 8) : []
  return { id, label, note: text(o.note, 200), entries, href: typeof o.href === "string" && TOPIC_HREF.test(o.href) ? o.href : undefined }
}

/** Every part a spec can open, by id: nodes and actors, and edges and messages (labelled by their label, or from → to). */
export function partsOf(spec?: KitSpec): Part[] {
  const list = (k: string) => (Array.isArray(spec?.[k]) ? (spec[k] as Record<string, unknown>[]) : [])
  const named = [...list("nodes"), ...list("actors"), ...list("entities")]
  const label = (id: unknown) => named.find(n => n.id === id)?.label
  return [...named, ...list("edges"), ...list("messages")].map(o => toPart({ ...o, label: o.label ?? `${label(o.from)} → ${label(o.to)}` })).filter((x): x is Part => !!x)
}

// The frame is 1000 wide and as tall as the kit says its content is (static diagrams and sequences 160-440, everything
// else 440); it scales down to its container. Loading and failed keep the full 440 box.
const box = "w-full max-w-[1000px] max-h-[440px] aspect-[1000/440] border border-border"

function Frame({ spec, onMessage }: { spec: KitSpec; onMessage: (data: unknown) => void }) {
  const [h, setH] = useState(H)
  const frame = useRef<HTMLIFrameElement>(null), wrap = useRef<HTMLDivElement>(null), cb = useRef(onMessage)
  cb.current = onMessage
  const [fit, setFit] = useState(1)
  const scale = Math.min(1, Math.max(MIN, fit)), scrolls = fit < MIN
  const dark = useDark()
  const doc = useMemo(() => srcdocOf(spec, dark), [spec, dark])
  useEffect(() => {
    const el = wrap.current!, ro = new ResizeObserver(() => setFit(el.clientWidth / W))
    ro.observe(el)
    const on = (e: MessageEvent) => {
      if (!e.source || e.source !== frame.current?.contentWindow) return
      const d = e.data as { type?: unknown; height?: unknown } | null
      if (d?.type === "size" && typeof d.height === "number" && d.height >= 160 && d.height <= H) setH(Math.round(d.height))
      else cb.current(e.data)
    }
    addEventListener("message", on)
    return () => { ro.disconnect(); removeEventListener("message", on) }
  }, [])
  return (
    <div ref={wrap} className="w-full max-w-[1000px]">
      {scrolls && <p className="mb-1 text-xs text-muted-foreground">Scroll sideways to see the whole diagram →</p>}
      <div tabIndex={scrolls ? 0 : undefined} role={scrolls ? "region" : undefined} aria-label={scrolls ? `${spec.title} (scrolls sideways)` : undefined}
        className={scrolls ? "overflow-x-auto overscroll-x-contain" : undefined}>
        <div className="overflow-hidden border border-border" style={{ width: scrolls ? W * scale : undefined, height: h * scale }}>
          <iframe ref={frame} title={spec.title} sandbox="allow-scripts" srcDoc={doc} width={W} height={h}
            className="block origin-top-left border-0" style={{ transform: `scale(${scale})` }} />
        </div>
      </div>
    </div>
  )
}

/** A section's visual: the kit spec in the locked frame. Loading and failed keep the frame's box; when the kit refuses the
 *  spec ("simulation unavailable") and a fallback is given, the fallback (the static diagram) is drawn with a note. */
export function Visual({ spec, fallback, loading, failed, block, onPart }: {
  spec?: KitSpec
  fallback?: KitSpec
  loading?: string
  failed?: boolean
  block?: string
  onPart?: (part: Part) => void
}) {
  const [refused, setRefused] = useState<string | null>(null)
  useEffect(() => setRefused(null), [spec])
  const on = (d: unknown) => {
    const m = d as { type?: unknown; why?: unknown } | null
    if (m?.type === "unavailable" && fallback) setRefused(text(m.why, 400) ?? "the kit could not confirm it")
    else if (m?.type === "part") { const p = toPart(d); if (p) onPart?.(p) }
  }
  // loading with a known spec = the kit is starting: the real frame under an overlay, so nothing changes size when it lands
  if (loading && spec) return (
    <div data-block={block} aria-busy="true" className="relative mb-2">
      <Frame key="spec" spec={spec} onMessage={on} />
      <p role="status" className="absolute inset-0 m-0 grid place-items-center bg-background/80 text-muted-foreground">{loading}</p>
    </div>
  )
  if (loading) return (
    <div data-block={block} aria-busy="true" className="mb-2">
      <div className={`${box} grid place-items-center`}><p role="status" className="text-muted-foreground">{loading}</p></div>
    </div>
  )
  if (failed || !spec) return (
    <div data-block="visualfailed" className="mb-2">
      <div className={`${box} grid place-items-center p-4`}>
        <p className="max-w-prose text-center">This diagram could not be drawn: its block failed to read. The caption below still holds; the next Regenerate redraws it.</p>
      </div>
    </div>
  )
  return (
    <div data-block={block} className="mb-2">
      {refused !== null && fallback
        ? <><p role="status" className="mb-1.5 border-l-2 border-status-warn py-1 pl-3 text-sm">simulation unavailable · {refused}. The static diagram is shown instead.</p><Frame key="fallback" spec={fallback} onMessage={on} /></>
        : <Frame key="spec" spec={spec} onMessage={on} />}
    </div>
  )
}
