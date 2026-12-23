# Spec view: the slot contract (v3.1, 2026-12-23)

mu-spec's half of the generated spec view. Built against the approved UI
(claude-frontend-87, `projects/mu-spec-view`: `app/src/fixtures/spec.ts` shapes,
`02-spec/spec.md` caps, PRD rulings) and the session design Andrey ratified on
PU map e0de4bb9. Requirements: `docs/SPEC_VIEW.txt` v3. v2 folds in the UI
session's component-by-component check (12-22).

**The boundary.** mu-spec stores, checks, computes and serves. It never calls a
model. Generation runs on pu: `view.slots` (Haiku) writes the guarded slots,
`view.pages` (Opus/Sonnet) writes topic pages. Both write ONLY through the
endpoints below.

**Three tiers.**
1. Computed by mu-spec on every load. The model never writes a number.
2. Typed JSON slots, shape-checked at submit.
3. A rare sandboxed illustration (stored as text, never rendered as markup by mu-spec).

All paths are under `/projects/{p}/view`. Times are epoch seconds.

---

## 1. Computed reads

### `GET /view/overview`
ONE call for the whole Overview, because of the node proxy's per-call limit.
```json
{
  "status": {"sound": true, "complete": false, "clean": false,
             "findings": 559, "cosmetic": 183, "by_kind": {"split_ownership": 550},
             "unserved": 0, "unassigned_tests": 7, "waiting": 2, "stale_pages": 1},
  "layers": {"I": 12, "B": 45, "A": 56, "S": 76, "T": 545},
  "intent_entries": [{"id": "I-01", "title": "..."}],
  "slices": [{"name": "swarm-algorithms", "entries": 47,
              "layers": {"B": 12, "A": 15, "S": 20}, "reached": "S", "tests": 131,
              "line": "... or null", "explained": {"data_flow": true, "info_flow": true, "gates": false},
              "stale": [{"cite": "B-18", "now": "B-31", "area": "run-record"}]}],
  "intent": {"headline": "...", "body": ["..."], "cites": ["I-01"], "stale": []},
  "topics": [{"id": "t1", "title": "...", "line": "...", "illustration": true,
              "touches": ["swarm-algorithms"], "stale": []}],
  "generation": {"n": 3, "at": 1797791236.7, "covered": ["swarm-algorithms"]},
  "unread": {"generations": 2, "changes": 5},
  "read_mark": {"n": 1, "at": 1797700000.0},
  "pending": {"regenerate": "vr-4"}
}
```
- `slices`: in reading order (authored `slice_index.order`), with slices missing from it appended in manifest order.
- `line`, `explained` and `stale` come from the latest slots. `explained` and `touches` are computed. They are null or empty before the first generation.
- `intent`: null before the first generation. The page then lists `intent_entries` verbatim.
- `waiting` = pending requests + escalated issues for this project.
- `reached` = the deepest of B/A/S with ≥1 live entry, else null.
- `tests` = live T entries deriving from the slice's S.
- `stale_pages` = slots with ≥1 stale cite.
- v3: `generation` also carries `topics_covered` and `complete`. `in_progress` is `{n, done, total}` while a run is open, else null. `pending.regenerate` is the open run id.
- `read_mark`: `{n: 0, at: null}` until first set.

### `GET /view/coverage`
```json
{"behaviours": [{"id": "B-20", "title": "...", "slice": "swarm-algorithms", "tests": 4}],
 "untested": 2, "total": 45, "unassigned_tests": 7}
```
- `tests` = live T entries reachable down B → A → S → T.
- Untested behaviours come first; the rest are in id order.

## 2. Runs: Regenerate is one planned run (v3, Andrey 12-23)
- `POST /view/requests {kind: "regenerate"}` sweeps the corpus against the last run's change-log position and records run `vr-N` = generation N with its work items:
  - `slots`, always: intent, changes, slice_index, topics. Session `view.slots`, Haiku.
  - `slice:<name>`, per slice with entries that has no page, has entries changed since the last run, or whose page cites a retired entry. Session `view.pages`.
  - `topic:<id>`, per stored topic whose cites changed or went stale. Session `view.pages`.
  - Pages nothing touched get no item.
- **The three cases:**
  1. Incremental: items only where changes or stale cites land.
  2. First run: slots + every slice with entries; topic items follow from the slots submission.
  3. Unfinished corpus: built from what exists. A slice with no entries gets no item. No I entries is a 400: "nothing to explain yet".
- While a run is open, Regenerate returns it (`replayed: true`). Reply: `{id, n, at, log_seq, status, items: [{id, kind, target, status}], done, total}`.
- `GET /view/requests[?status=open|complete]`: the runs.
- `GET /view/work` (unit-wide, for the pu watch): open items `{key: project/run/item, project, run, item, kind: slots|page, status}`.
- `POST /view/work/claim {kind: slots|page, session}` (unit-wide): takes the oldest claimable item of that kind and returns it with its scope; `{item: null}` when none. A claim older than an hour is taken over.
- `GET /projects/{p}/view/scope?run=&item=`: exactly what the item's session reads:
  - `read`: ids by layer. For slots, the I and B layers. For a slice, its entries plus the T under its S. For a topic, its cites one hop out (parents, dependencies).
  - `changed`: ids in scope created or retired since the previous run, each with `now` and `area`; null on the first run.
  - `stale`, and `page` (the stored slot). For slots, also `slices` and `first`.


## 2b. Topics (v3.1, Andrey 12-23)
- **Every slice IS its own topic.** Its page is the `slice:<name>` slot, written in the TOPIC shape `{blocks, illustration?}`, one item per slice. Pages stored in the v3 slice shape (responsibility/data_flow/…) still serve; new writes must use the topic shape.
- **Custom topics only on request:** `POST /projects/{p}/view/topics {id, title, line, slice?, entries}` (tool define_view_topic), and `{id, retire: true}` to retire one.
  - `entries` is the topic's scope: a change to any of those entries (or to what its page cites) plans `topic:<id>`, and no other topic.
  - `slice` places it under a slice; omitted means project-wide.
- **The slots session no longer writes `topics`.** A `topics` slot stored before 12-23 keeps serving its topics as kind `generated` until retired.
- `overview.topics` = one per slice with entries `{id: <slice>, page: "slice:<slice>", kind: "slice", …}`, then the custom and generated ones `{id, page: "topic:<id>", kind, title, line, slice, illustration, touches, stale}`.
- `overview.slices[].page` is `topic` | `legacy` | null. `explained` is only for legacy pages.
- No slices means no slice topics: only the overview is filled.

## 3. Authored slots: `POST /view/generations {run, item, slots}`
- A `slots` item may write only intent, changes and slice_index (not `topics`, since v3.1). A slice or topic item may write only its own `slice:<name>` / `topic:<id>` slot.
- Naming a topic with no page adds a `topic:<id>` item to the run.
- The item closes, and the run completes when every item is done.
- A generation = a run. Its submissions are grouped under `n`.
- Reply: `{n, item, slots, added_items, run_status, done, total}`.

### The slot catalogue

| slot | shape | caps (chars) |
|---|---|---|
| `intent` | `{headline, body: [para], cites}` | headline 120; body total 1200 |
| `changes` | `[{area, text, cites}]` | text 160 each; 1400 total. Absent on the first generation |
| `slice_index` | `{order: [slice], lines: {slice: {text, cites}}}` | text 240 each |
| `slice:{name}` | `{responsibility: {body: [para], cites}, data_flow?, info_flow?, gates?: [rule], rules: [rule]}` | responsibility 1600, each diagram 400, gates 600, rules 2400 |
| `topics` | `[{id, title, line, cites}]` | title 80, line 160 |
| `topic:{id}` | `{blocks: [block], illustration?: {srcdoc, controls}}` | blocks 4000 total; controls 200; srcdoc 60000 |

Sub-shapes:
- `diagram` = `{nodes: [{label}], edges: [{label}], cites}`. A CHAIN: `len(edges) == len(nodes) - 1`, and edge i sits between node i and node i+1.
- `rule` = `{name, says, cites}`. A case is a rule row: name = the case, says = the handling.
- `block` = `{type, title, ...}`, with `title` ≤ 80. Its type is one of:
  - `text {body: [para], cites}`
  - `diagram {nodes, edges, cites}`
  - `rules {rows: [rule]}`

Diagram and topic caps count the label and text characters.

The illustration renders at a FIXED 192 px height, in an iframe with `sandbox=allow-scripts` and a first-in-frame CSP of `default-src 'none'`. The craft skill must say so.

**Checks at submit**, definitional only:
1. Unknown slot, `slice:` of a nonexistent slice, a `topic:` id not in `topics` (submitted now or stored), or an unknown field.
2. A required field missing, or a wrong type.
3. Every text-bearing item needs ≥1 cite.
4. A cite that doesn't exist, or is retired, is refused: cite the live head.
5. Over a cap.
6. An entry identifier inside reading text.
7. `changes[].area` must be a slice name or `"project"`.
8. A diagram that isn't a chain.

**Computed, never submitted:**
- the change scope;
- `explained`;
- a topic's `illustration` and `touches`;
- all version differences (the page computes them from two stored versions).

## 4. Reading authored slots
- `GET /view/pages?as_of=N`: every slot as of generation N (default latest), each as `{n, value, stale: [{cite, now, area}]}`. A cite counts as stale if it was superseded after slot generation `n` wrote it, i.e. it is retired now. `now` = its live successor; `area` = that successor's slice, or `"project"`.
- `GET /view/generations`: newest first, `[{n, at, covered, in_response_to, changes, read_at}]`.
  - `changes[]` = the stored line plus `scope: {layers, entries, areas}`, computed from its cites.
  - `read_at` = when the read mark first reached `n`, else null.
- `POST /view/read {n}` sets the read mark. It only moves forward, and it is append-only.

## 5. Storage (behind storage.py)
- `projects/{p}/view/generations.jsonl`, `requests.jsonl` and `read.jsonl`, all append-only.
- Never loaded on a graph read. Not copied by a fork.

## 6. First build (Andrey: the slots + ONE topic page)
§1, §2 (regenerate only), §3, §4, §5.
