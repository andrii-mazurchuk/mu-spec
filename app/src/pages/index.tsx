import type { ComponentType } from "react"
import { screens } from "./screens"
import Overview from "./spec/main"
import Changes from "./spec/changes"
import Version from "./spec/version"
import Slices from "./spec/slices"
import Slice from "./spec/slice"
import Topics from "./spec/topics"
import Topic from "./spec/topic"
import Matrix from "./spec/matrix"

// The seven views, keyed by spec screen id without the "SCR-" prefix: "spine" → #/spine. Pages import only approved
// components from "@/components/ui/*", read the unit through "@/lib/api", take their state from useScreenState()
// (the real reads), and keep the chosen wireframe's data-block names on their blocks.
// Then the spec view's eight pages (pages/spec, read through lib/view-store), reached from Overview in the outline.
// Overview comes first: an empty or unknown route opens it (the approved PRD: the project's default view).
export const pages: Record<string, ComponentType> = {
  overview: Overview,
  ...screens,
  changes: Changes, version: Version, slices: Slices, slice: Slice, topics: Topics, topic: Topic, matrix: Matrix,
}
