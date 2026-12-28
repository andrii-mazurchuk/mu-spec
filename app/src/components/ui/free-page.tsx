import { useMemo } from "react"
import { useTheme } from "@/components/ui/visual"
import { freeSrcdoc } from "@/lib/free"

// A free page (v6, Andrey 2026-12-28): one self-contained HTML file an agent wrote for a slice or topic with the adopted
// prompt (topic-pages prototype/free-test/PROMPT.md, run 6). It is agent-written, so it runs in the tier-3 sandbox:
// sandbox="allow-scripts" only, the frame CSP first. The page uses only the host's colour variables; they are appended
// AFTER its own CSS, so the reader's theme always wins. The frame is a viewport-high box that scrolls inside itself, so
// the page's own map, jumps and sticky bars work exactly as the agent built them.
export function FreePage({ html, title }: { html: string; title: string }) {
  const theme = useTheme()
  const doc = useMemo(() => freeSrcdoc(html, theme), [html, theme])
  return (
    <div data-block="freepage" className="w-full max-w-[1000px]">
      <iframe title={title} sandbox="allow-scripts" srcDoc={doc} className="block h-[calc(100dvh-160px)] min-h-[480px] w-full border border-border bg-card" />
    </div>
  )
}
