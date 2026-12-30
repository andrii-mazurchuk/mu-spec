# Spec view: the slot contract (v4, 2026-12-26; v3.1 still served)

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
- A `slots` item may write only intent, changes, slice_index and glossary (not `topics`, since v3.1). A slice or topic item may write only its own `slice:<name>` / `topic:<id>` slot.
- Naming a topic with no page adds a `topic:<id>` item to the run.
- The item closes, and the run completes when every item is done.
- A generation = a run. Its submissions are grouped under `n`.
- Reply: `{n, item, slots, added_items, run_status, done, total}`.

### The slot catalogue

| slot | shape | caps (chars) |
|---|---|---|
| `intent` | `{headline, body: [para], cites}` | headline 120; body total 2400 (was 1200; 12-26, room for a newcomer story) |
| `glossary` | `[{term, means, cites}]`: the project's core terms in plain words (12-26) | term 40, means 240; 1-16 terms; 3200 total; a term defined twice (any case) is refused |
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

## 3b. Topic pages v4 (Andrey 12-26)

A `slice:<name>` or `topic:<id>` slot whose value has `sections` is a v4 page. Anything else is checked as v3 (above), which stays accepted, and stored v3 pages keep serving. The page design comes from the frontend's topic-pages project (`FOR-MU-SPEC.md`, `PRD.md`); the visual is the kit's spec, verbatim from `docs/KIT.md`.

```
page    = {lead, sections: [section], links?: [link]}          // no illustration in v4
lead    = {question, answer, cites}
section = {question, caption, cites, details?,
           visual?: <kit spec>, fallback?: <static kit diagram>,
           noVisual?: {reason}, deeper?: <custom topic id>}
link    = {target: <topic id>, why}
```

**Caps.** These are Andrey's provisional caps (12-26: "test your caps first").

| field | rule |
|---|---|
| `lead.question` | ≤ 240 chars, one sentence, ends in `?` |
| `lead.answer` | ≤ 240 chars, one sentence |
| `section.question` | ≤ 120 chars, one sentence, ends in `?` |
| `caption` | ≤ 360 chars and ≤ 3 sentences |
| `details` | optional; ≤ 1500 chars (folded on the page) |
| `noVisual.reason`, `link.why` | ≤ 160 |
| sections | 1–8; at most 1 in 5 without a visual |
| links | ≤ 12; a live slice topic or custom topic, never the page itself |
| one visual or fallback | ≤ 24000 chars of JSON |

**Checks at submit** (definitional only; `mu_spec/kit_spec.py` for the visual):
1. Every v3 rule that still applies: unknown fields, types, live cites, no entry ids in reading text.
2. Exactly one of `visual` and `noVisual`. A `fallback` only beside a visual. A `fallback` is a static diagram (mode `diagram`, no scenarios). Every `sim` visual needs one.
3. `deeper` names another custom topic, defined first with `define_view_topic`.
4. **The visual's shape and caps, as KIT.md states them:**
   - mode `diagram` | `sequence` | `sim`; title ≤ 60;
   - ids unique and named `^[A-Za-z_][A-Za-z0-9_]{0,23}$`;
   - every edge, message, group, state, counter, step and assert resolves;
   - palette names only;
   - nodes 2–14 and edges ≤ 22; actors 2–8 and messages 1–24; entities 1–40, metrics 1–3 and params ≤ 4;
   - states and counters only with scenarios; a sequence has no scenarios; a sim has 2–5 scenarios, `run` 0.5–9;
   - steps `at` increasing, last ≤ 9000; `assert` non-empty;
   - brackets nest or stay apart, never cross;
   - every entity of a kind has the same vars, including x and y; rules assign only declared vars.
5. **Note and entries** are required on every node and actor (Andrey 12-26), optional on edges and messages. Sim entities carry neither: the kit draws them as arrows no reader can open (frontend 12-26). Every entry, and every scenario `entry`, is a live id (a retired one names its live head).
6. `href` is `#/topic?page=<id>` naming a live topic.

**Left to the kit** (it refuses on load and the page shows "simulation unavailable", or the static fallback):
- expressions and the names inside them;
- layout capacity;
- invariants, and whether asserts hold at run time.

**Reads.** All of these are additive: on a v3 page they are empty or null.
- `GET /view/pages`: each page slot adds:
  - `section_stale: [[{cite, now, area}]]`, one list per section. A section's cites, part entries and scenario entries are checked.
  - `removed_links: [id]`: links, `deeper` or hrefs to a topic that is no longer live. A page with any is stale and replanned.
  - `backlinks: [{from, why}]`: every page pointing here by link (with its why), `deeper` or node href (why null).
- `GET /view/overview`:
  - `slices[]` and `topics[]` add `shape` (3, 4, or null when not generated);
  - `topics[]` adds `question` (the lead question), `backlinks` (count of distinct linking pages) and `removed_links`;
  - `status.same_visual_kinds` lists groups of pages whose sections use the same sequence of visual kinds (C17). Reported, never refused.
- `GET /view/overview` also carries `glossary: {terms, stale} | null`.
- `scope` (from a page claim) adds `glossary` (the stored terms, so every page uses them the same way), and:
  - `topics: [{id, kind, title, question}]`: what the page may link to;
  - `visual_kinds: {page: [kind]}`: what the other pages already use.

**Full regenerate** (12-26): `POST /view/requests {kind: "regenerate", full: true}` plans every slice and topic page, changed or not, e.g. after the page prompts changed.

**One page redone** (Andrey 12-26, PU 4652c7e4): `POST /view/requests {kind: "regenerate", only: ["slice:<name>" | "topic:<id>", ...], comment?}`. For a page that came out wrong, asked by a person or an agent.
- The run plans exactly the named pages: no slots, nothing else. A name that is no page (a slice without entries, an unknown topic, `slots`) is a 400; so are `full` with `only`, and `comment` without `only`.
- `comment` (a string): what is wrong or what to change. A page claim's `scope.comment` carries it, and `null` for any other run.
- While another run is open, a targeted ask is refused, never replayed: a replay would drop the comment.
- A targeted run never moves the baseline: the next sweep still measures changes from the last untargeted run.

**Topic ids** (define_view_topic): an id is a link target, so a retired id is never reused, and a custom id never equals a slice name.

## 3c. Topic page v5 (Andrey 12-26)

The changes are additive. Every v4 page stays valid.

- **`intro`** (optional): `{body: [para], visual?: <kit spec>, cites}`.
  - 1–5 paragraphs, ≤ 1200 chars in total.
  - The problem first, then what the slice does about it.
  - `visual`: any kit kind except `sim`, typically a `scene`. It's checked like every visual.
  - The UI order is: title (the slice's name or the topic's title) → intro → lead question → sections.
- **Sections:** 1–12 (was 1–8).
- **Kit mode `scene`:** an isometric illustration. The kit owns the projection; the agent places things on a grid.
  - `grid {w 1–8, d 1–6}`.
  - `platforms` ≤ 4: `{id, label ≤24, x, y, w, d, thickness thin|low, hue, note, entries}`. Platforms lie inside the grid and never overlap.
  - `blocks` 1–16: `{id, label ≤18, on?, x, y, shape box|slab|stack, size s|m|l, hue, state?, note, entries, href?, hidden?}`. A block sits inside the grid, and inside its platform when `on` is set; one block per cell.
  - `links` ≤ 12: `{id, from, to, label ≤14, note?, entries?}`, joining blocks.
  - `states` and `counters`: only with scenarios, as in dynamic diagrams.
  - `scenarios` 0–5: `{id, label, entry, expect, steps, assert}`. A step is `{at, add?, remove?, set?, move?, pulse?, send?, count?, say?}`; `at` increases and the last is ≤ 9000. `move` targets lie inside the grid.
  - `assert` is non-empty: `{states?, present?, absent?, counters?}`.
  - A still scene (no scenarios) may serve as a fallback.
  - Left to the kit: projection, room for labels, occlusion, and runtime asserts.
- **Coverage, reported and never a gate:**
  - `overview.topics[]` for a slice topic gains `coverage: {behaviour: {cited, total}, architecture: {cited, total}, missing: [ids]}`. These are the slice's live B and A entries that its page cites (any cite, part entry or scenario entry, at the live head).
  - A slice page's `scope` gains `uncovered: [ids]`.

## 3d. Topic page v6, "free pages" (Andrey 12-28)

A `slice:<name>` or `topic:<id>` slot whose value is `{html, plan?}` is a v6 page. Every v3, v4 and v5 page stays valid beside it.

- **`html`:** one self-contained HTML page, written by an agent from the adopted run-6 prompt (frontend `topic-pages/prototype/free-test/PROMPT.md`).
  - Inline CSS and JS only, no network.
  - Colours come only from the host's CSS variables.
  - A non-empty string, ≤ 300,000 chars.
- **`plan`** (optional): the agent's plan.md, ≤ 50,000 chars. It is stored beside the page so a reader can judge the reasoning; the UI does not show it yet.
- **Nothing else is checked:** there is no kit and no block catalogue.
- **What a v6 page cites** is every entry id its HTML names. Those ids drive `stale` and `coverage` exactly as cites do for v4. Coverage is reported, never refused.
- **An example is not a stale cite** (12-29). Free prose names ids as examples ("S-9 becomes S-09"). An id the HTML names whose successor already existed when the page was written is skipped by `stale`. Each generation now stores `high`, the highest id number per layer at write time, and "already existed" means the successor's number ≤ `high`. A generation stored without `high` reads as before: every retired id it names is stale.
- **Overview:** `shape: 6`, and the slice's `page: "topic"`.
- **UI** (frontend 4a30c423): the page runs in the tier-3 sandbox (`sandbox="allow-scripts"`, the frame CSP first). The reader's theme colours are appended after the page's own CSS, so the host wins. The frame is viewport-high and scrolls inside itself.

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
