import { useEffect, useSyncExternalStore } from "react"
import { clock, loadView, ReadError, type VersionData, type View } from "@/lib/view"
import { useStore } from "@/lib/api"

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
  reload: () => void
  /** review harness only (never set in the product): the slice a page opens by default, the illustration's simulated
   *  frame state, and the version page's fixture comparison */
  review?: { focus?: string; illustration?: "starting" | "failed" | "missing"; version?: VersionData }
}

type Provider = (page: string) => Loaded
let provider: Provider | null = null
/** review.tsx only: answer every page from fixtures instead of mu-spec. */
export const provideView = (p: Provider) => { provider = p }

let current: Omit<Loaded, "reload"> & { project: string | null } = { project: null, view: null, status: "loading", checked: clock() }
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

/** The data and the load state for one page. `page` names the page (review fixtures differ per page). The project is
 *  mu-spec's own current one (lib/api: the shell's project picker), so the spec view follows a project switch. */
export function useView(page: string): Loaded {
  const snap = useSyncExternalStore(f => { subs.add(f); return () => subs.delete(f) }, () => current)
  const shell = useStore(), project = shell.project
  useEffect(() => { if (!provider && project && project !== current.project) void load(project) }, [project])
  useEffect(() => { requestAnimationFrame(() => document.documentElement.setAttribute("data-ready", "")) }, [])
  if (provider) return provider(page)
  if (!project && !current.project) {
    const status = shell.offline ? "offline" : shell.projects && !shell.projects.length ? "error" : "loading"
    return { view: null, status, checked: snap.checked, error: status === "error" ? "No projects yet." : shell.error ?? undefined, reload: () => {} }
  }
  return { ...snap, reload: () => { if (current.project) void load(current.project) } }
}
