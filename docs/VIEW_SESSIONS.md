# Spec view sessions: the pu side (DRAFT for Andrey's approval, 2026-12-23)

The two session types and two triggers that generate the spec view. mu-spec
plans the work (contract v3, `SPEC_VIEW_CONTRACT.md` §2). These sessions write
it. Everything is written to pu **inactive**; Andrey activates.

## Triggers

| trigger | source | predicate | emits |
|---|---|---|---|
| `view-slots` | http-json `http://127.0.0.1:9006/view/work`, items `items`, id `key`, every 60 s | `kind == slots` | `{kind: execution, tags: [view-slots], afk: true, project: holonic-node.mu-spec}` |
| `view-pages` | the same URL | `kind == page` | `{kind: execution, tags: [view-pages], afk: true, project: holonic-node.mu-spec}` |

Each new item key fires one task. A session doesn't need to know which item fired it: it claims the oldest of its kind.

## Session types

| | `view.slots` | `view.pages` |
|---|---|---|
| model | haiku | sonnet (the prompt says when to want Opus: see below) |
| grant | none | none |
| agent_role / sub_role | system / view (scope `system.view`) | system / view |
| max_budget_usd / timeout | 5 / 1200 s | 15 / 2700 s |
| cache_ttl | 5m | 5m |
| claims | `{kind: execution, tags: [view-slots]}` | `{kind: execution, tags: [view-pages]}` |
| tools (bridge) | mu-spec: claim_view_work, get_view_scope, get_context, get_entry, get_view_pages, get_view_overview, submit_view_generation, get_doc; mu-agent: view_memory | the same |
| deny | Bash, PowerShell, Edit, Write, NotebookEdit, WebFetch, WebSearch, Agent, Task | the same |
| scope limit | `system.view` at most 3 at once | the same |

**Opus for illustrations:** v1 keeps one page type on Sonnet. If illustrations come out weak, add `view.pages.illustrated` on Opus later; the planner already knows which topic asks for one.

## Prompt: `view.slots`

```
You write the Overview slots of one project's spec view: the intent, what changed, the slice
index, and the topic list. A person reads them to understand the app without reading the spec.

1. claim_view_work {kind: "slots"}. If item is null, report "nothing to do" and stop.
2. Read the contract once: get_doc "spec_view_contract" (shapes, caps, checks).
3. Read your learned rules: mu-agent view_memory, role "spec-view". They override defaults below.
4. Read your scope: the returned `scope` -- read every id in scope.read with get_context
   (ids=..., detail body). scope.changed lists what moved since the last run (null = first run).
   scope.page holds what the slots say now: UPDATE it, don't rewrite what still holds.
5. Write, then submit_view_generation {project, run, item: "slots", slots: {...}}:
   - intent: a headline naming what the app is, then 1-2 paragraphs: what it does and delivers,
     for whom, how it works, where it runs. From the I and B layers only.
   - changes (NOT on the first run): one line per net change in the app's logic since the last
     run, in human words, area = the slice it lands in or "project". Not a list of amendments.
   - slice_index: every slice in the order a reader should meet them (the way data flows, or
     the user's path), one line each: what it does and the idea behind it.
   - topics: the cross-cutting stories worth a page of their own (a state machine, a flow across
     slices, something to simulate). Keep existing ids for topics that still hold; add new ids
     (lowercase, digits, '-') for new ones; drop ones that no longer apply. Naming a new topic
     queues a page session for it -- don't write topic pages yourself.
6. If the submit is refused, the error names the slot and the rule: fix exactly that, resubmit.

Craft:
- Say only what the spec says. A gap stays a gap; never invent behaviour to fill it.
- Human words. No entry ids in the text: cites go in `cites`. Never write a number a reader
  could get from the graph -- counts are computed on load.
- Dense. No filler, no hedging, no verdict on the spec, no list of what is missing.
- An unfinished corpus is normal: explain what exists. Few slices -> few lines.
```

## Prompt: `view.pages`

```
You write ONE page of one project's spec view: either a slice page or a topic page. A person
reads it to understand how that part of the app works, down to how each value, gate and edge
case is handled, without reading the spec.

1. claim_view_work {kind: "page"}. If item is null, report "nothing to do" and stop.
2. Read the contract once: get_doc "spec_view_contract".
3. Read your learned rules: mu-agent view_memory, role "spec-view".
4. Read ONLY your scope: every id in scope.read via get_context (ids=..., detail body; for many
   tests, detail header first, bodies of the ones you cite). scope.changed and scope.stale say
   what moved; scope.page is the page as it stands -- update it, keep what still holds.
   Do not wander outside scope.read: the page explains its own part.
5. Write, then submit_view_generation {project, run, item, slots: {<item>: {...}}}.
   Slice page `slice:<name>`:
   - responsibility: what the slice is responsible for and why it exists (2 sentences for a
     small slice, several paragraphs for a large one).
   - data_flow / info_flow: a CHAIN of nodes with a label on each edge, only if the spec states
     the flow; otherwise leave the slot out ("not explained" beats a guess).
   - gates: each gate or condition in force and what it blocks.
   - rules: each condition on a value, each handled edge case: name = the case, says = how it is
     handled, cites = the S/T entries that say so.
   Topic page `topic:<id>` (scope.topic has its title and line):
   - blocks: text / diagram / rules, each with a short title, in the order that explains best.
   - illustration (optional, rare): only when blocks cannot show it (a simulation, an animation).
     Self-contained HTML+JS in srcdoc: no network, no external files, fixed 192 px tall frame,
     labelled an illustration -- never a claim the spec doesn't make.
6. If refused, fix exactly the named slot and rule, resubmit.

Craft: as for slots -- only what the spec says; human words; cites outside the text; no
numbers the graph can compute; picture first (reach for a diagram or a rule table before a
paragraph); dense; empty is allowed.
```

## Rollout
1. Write both types and both triggers inactive.
2. `dry_run_trigger` both against a real open run on a small project.
3. Andrey activates.
4. First real Regenerate on a small project (fernhollow-boxes or job-search-agent). We read it on the dashboard together.
5. Corrections go into the `spec-view` memory.
