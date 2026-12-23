import { useEffect, useSyncExternalStore } from "react"
import { clock, loadView, ReadError, type VersionData, type View } from "@/lib/view"
import { getStore, onStore, useStore } from "@/lib/api"

// The one store every spec-view page reads. In the product it holds mu-spec's answer for the project in the address
// (?project=; on the port, mu-spec's own store supplies the project); in the review harness, review.tsx installs a
// provider that answers from fixtures for the ?state= under review.

export type Loaded = {
  view: View | null
  /** "loading" before the first answer; "error" / "offline" when the overview read failed (offline: unreachable) */
  status: "loading" | "ok" | "error" | "offline"
  /** when the page last asked, and when it last got an answer: "09:10", "08:55" */
  checked: string
  lastGood?: string
  error?: string
  /** the project asked for, known before any answer arrives */
  project?: string
  reload: () => void
  /** review harness only (never set in the product): the slice a page opens by default, the illustration's simulated
   *  frame state, and the version page's fixture comparison */
  review?: { focus?: string; illustration?: "starting" | "failed" | "missing"; version?: VersionData }
}

type Provider = (page: string) => Loaded
let provider: Provider | null = null
/** review.tsx only: answer every page from fixtures instead of mu-spec. */
export const provideView = (p: Provider) => { provider = p }

let current: Omit<Loaded, "reload" | "project"> & { project: string | null } = { project: null, view: null, status: "loading", checked: clock() }
const subs = new Set<() => void>()
const set = (next: Partial<typeof current>) => { current = { ...current, ...next }; subs.forEach(f => f()) }

async function load(project: string) {
  set({ project, checked: clock(), ...(current.project !== project && { view: null, status: "loading" as const }) })
  try {
    const view = await loadView(project)
    if (current.project === project) set({ view, status: "ok", lastGood: clock(), error: undefined })
  } catch (e) {
    if (current.project !== project) return
    const err = e as ReadError
    set({ status: err.status === 0 ? "offline" : "error", error: err.message })
  }
}

// The shell's poll (every 10 s) and its refresh button re-read the spec view too, so the shell's "updated" stamp is
// true here. Only while a spec page is mounted, at most one load in flight, and only on an answer or a failure the
// shell has not already passed on.
let mounted = 0, inFlight = false, seen = ""
onStore(() => {
  const s = getStore(), mark = `${s.updated}|${s.error}`
  if (!mounted || provider || inFlight || mark === seen || !s.project || s.project !== current.project) return
  seen = mark
  inFlight = true
  void load(s.project).finally(() => { inFlight = false })
})

/** The data and the load state for one page. `page` names the page (review fixtures differ per page). The project is
 *  mu-spec's own current one (lib/api: the shell's project picker), so the spec view follows a project switch. */
export function useView(page: string): Loaded {
  const snap = useSyncExternalStore(f => { subs.add(f); return () => subs.delete(f) }, () => current)
  const shell = useStore(), project = shell.project
  useEffect(() => { if (!provider && project && project !== current.project) void load(project) }, [project])
  useEffect(() => { mounted++; return () => { mounted-- } }, [])
  useEffect(() => { requestAnimationFrame(() => document.documentElement.setAttribute("data-ready", "")) }, [])
  if (provider) return provider(page)
  if (!project && !current.project) {
    const status = shell.offline ? "offline" : shell.projects && !shell.projects.length ? "error" : "loading"
    return { view: null, status, checked: snap.checked, error: status === "error" ? "No projects yet." : shell.error ?? undefined, project: project ?? undefined, reload: () => {} }
  }
  return { ...snap, project: project ?? snap.project ?? undefined, reload: () => { if (current.project) void load(current.project) } }
}
