import type { ReactNode } from "react"
import { Crumbs, type Crumb } from "@/components/ui/spec"
import { useScreenState } from "@/lib/screen-state"
import { Frame } from "../screens"

// The spec view's pages inside mu-spec's own shell (Andrey 2026-11-29): the shell's top bar and left outline as every
// view has them, Overview lit in the outline; the page's title, crumbs and generation line in the content column; its
// `rail` (what changed) in the shell's right helper panel. [data-spec-view] scopes the page's link and type styles
// (index.css), so the seven views keep theirs.
export function PageFrame({ title, meta, generation, note, crumbs, rail, children }: {
  title: string; meta?: ReactNode; generation?: ReactNode; note?: ReactNode; crumbs?: Crumb[]; rail?: ReactNode; children: ReactNode
}) {
  // the shell's stamp follows the shell's own reads; a spec page names its own failed read in the page
  const state = useScreenState()
  const helper = rail && (
    <aside data-spec-view data-block="helper" className="flex min-w-0 flex-col gap-2 rounded-lg border border-border bg-card p-4 text-card-foreground sm:sticky sm:top-4 sm:max-h-[calc(100dvh-2rem)] sm:w-[300px] sm:flex-none sm:overflow-y-auto sm:overscroll-contain">{rail}</aside>
  )
  return (
    <Frame view="overview" title={title} state={state} idea={meta ?? ""} helper={helper}>
      <div data-spec-view className="flex min-w-0 flex-col gap-4">
        {(crumbs || generation) && <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
          {crumbs && <Crumbs trail={crumbs} />}
          {generation && <span data-block="generation" className="ml-auto">{generation}</span>}
        </div>}
        {note && <div data-block="statenote">{note}</div>}
        {children}
      </div>
    </Frame>
  )
}
