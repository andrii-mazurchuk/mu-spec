# mu-spec — insights

What is worth a periodic analytical judgment about mu-spec, and how to read
its `/stats` honestly. Written for the Analytical Unit's own review session.
See `default.md` / `reference.md` for what this unit does and `wayfinding`
for how an effort is charted against it; this is about what is worth
*watching*.

## What this unit holds

mu-spec owns the derivation graph of a project: a layered specification,
plus the edges proving what derives from what. Its metrics are structural
facts about that graph and about where each project stands. None of them is
a health metric in the ordinary sense, and reading them as though they were
is how a wrong judgment gets written about this unit.

## An empty `projects` map means idle by design, not broken

`projects: {}` means no project has been initiated here. This unit does
nothing on a schedule and nothing on its own initiative — it responds to
requests. Do not escalate an empty graph. Note it once and move on.

## The per-project row (since 2026-12)

`/stats` carries one row per project under `projects`, keyed by name:

- **`state`** — `drafting` (open issues, an unsound graph, or a spec entry no
  module implements) → `ready` (finished, and never shipped or changed since
  the last Ship) → `implementing` (shipped, work-unit issues still open) →
  `implemented` (shipped, all closed, nothing changed since). `checking` means
  the soundness check has not run since the last restart; read the next poll.
  "All closed" is the computable proxy for "code matches spec", not proof.
- **`open_issues`**, **`oldest_open_age`** (seconds) — issues raised against
  the graph and not yet closed, and how long the oldest has waited. An old
  open issue on a project that is otherwise `ready` is the finding.
- **`open_work_units`**, **`checked_at`** — issues of the shipped cut still
  open; `checked_at` is when GitHub was last read for it (null: from mu-spec's
  own record, not GitHub).
- **`sound`**, **`last_write`**, **`bytes`**, **`live_chars`** — soundness,
  when the project was last written, its size on disk, and the size of its
  live entry bodies.

The unit-level fields are `state_bytes`, `open_issues` (all projects),
`store_root` and `git_sha`.

**What is worth saying:** a project stuck in `drafting` across several cycles
with its `oldest_open_age` growing; a project `implementing` whose
`open_work_units` does not fall; a project that went back from `implemented`
to `ready` (its spec changed after the work merged). Name the project.

**These are not in `/stats`.** `projects_sound`, `projects_complete`,
`max_wave_depth` and `chain_projects` take every gate and a wave schedule on
every project. Read them from `GET /stats/structure`, which has the same
envelope. Where corrections enter and how contained changes are come from
`get_insights` per project, not from `/stats` (the old aggregate fields were
dropped 2026-12).

## Cadence honesty

This unit changes on the scale of weeks, not days. If it is reviewed on a
short cadence, most cycles will genuinely have nothing new, and saying so
plainly is the correct output. Do not treat an unchanged graph as a gap in
your own analysis to be filled with commentary.

## What you cannot see

- **Entry content.** You get sizes and states, never what any entry says.
- **Who changed what.** No authorship here; the lifecycle log has it.
- **Whether the specification is any good.** Soundness here is a structural
  property of the graph, not a judgment about whether the thing specified is
  worth building.

Note also that this unit reports `computed_at` as a Unix epoch float while
the other units report an ISO-8601 string. Convert before comparing; do not
report it raw.
