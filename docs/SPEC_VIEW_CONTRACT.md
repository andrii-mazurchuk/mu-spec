# Spec view: the slot contract (DRAFT v1, 2026-12-22)

mu-spec's half of the generated spec view. Built against the approved UI
(claude-frontend-87, `projects/mu-spec-view`: `app/src/fixtures/spec.ts` shapes,
`02-spec/spec.md` caps, PRD rulings) and the session design Andrey ratified on
PU map e0de4bb9. Requirements: `docs/SPEC_VIEW.txt` v3.

**The boundary.** mu-spec stores, checks, computes and serves. It never calls a
model. Generation runs on pu: `view.slots` (Haiku) writes the guarded slots,
`view.pages` (Opus/Sonnet) writes topic pages. Both write ONLY through the
endpoints below.

**Three tiers.**
1. Computed by mu-spec on every load. The model never writes a number.
2. Typed JSON slots, shape-checked at submit.
3. A rare sandboxed illustration (stored as text, never rendered as markup by mu-spec).

All paths are under `/projects/{p}/view`.

---

## 1. Computed reads (tier 1)

### `GET /view/overview`
One call for the Overview: the status, the Pages counts and the slice index's computed half.
```json
{
  "status": {"sound": true, "complete": false, "clean": false,
             "findings": 559, "cosmetic": 183, "by_kind": {"split_ownership": 550, "...": 2},
             "unserved": 0, "unassigned_tests": 7, "waiting": 2, "stale_pages": 1},
  "layers": {"I": 12, "B": 45, "A": 56, "S": 76, "T": 545},
  "slices": [{"name": "swarm-algorithms", "entries": 47,
              "layers": {"B": 12, "A": 15, "S": 20}, "reached": "S", "tests": 131}],
  "generation": {"n": 3, "at": 1797791236.7, "covered": ["swarm-algorithms", "run-record"]} ,
  "unread": {"generations": 2, "changes": 5},
  "read_mark": 1
}
```
- `waiting` = pending requests + escalated issues: what waits on Andrey.
- `reached` = the deepest layer with ≥1 entry, from B, A, S.
- `tests` = T entries deriving from the slice's S.
- `generation` is null before the first generation.
- `slices` are in manifest order. Reading order is authored (§3, `slice_index`).

### `GET /view/coverage`
The behaviour → test matrix.
```json
{"behaviours": [{"id": "B-20", "title": "...", "slice": "swarm-algorithms", "tests": 4}],
 "untested": 2, "total": 45, "unassigned_tests": 7}
```
- `tests` = T entries reachable down B → A → S → T.
- Untested behaviours come first.

## 2. Requests: how pu learns there is work

The page only RECORDS work. A pu watch reads the pending queue.
- `POST /view/requests {kind: "regenerate"}` (the Regenerate button)
- `POST /view/requests {kind: "comment", page, section?, text}` (a later UI pass)
- `GET /view/requests?status=pending` (the pu watch)

Each request gets an id `vr-N`. A generation cites the request it answers (`in_response_to`), and that resolves it.

## 3. Authored slots (tier 2): `POST /view/generations`

One submission = one generation. It carries ONLY the slots that moved. A slot not submitted keeps its last version, so "the page as of generation N" is, per slot, the latest submission at or before N.
```json
{"in_response_to": "vr-4", "covered": ["swarm-algorithms"],
 "slots": {"intent": {...}, "changes": [...], "slice:swarm-algorithms": {...}}}
```
Reply: `{"n": 4, "slots": ["intent", ...], "resolved": "vr-4"}`.

A refusal is a 400 naming the slot and the rule. Nothing is stored; the generation is all or nothing.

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
- `diagram` = `{nodes: [{id, label}], edges: [{from, to, label}], cites}`
- `rule` = `{name, says, cites}`
- `block` = one of:
  - `{type: "text", body: [para], cites}`
  - `{type: "diagram", ...diagram}`
  - `{type: "rules", rows: [rule]}`
  - `{type: "cases", rows: [{given, then, cites}]}`

  The block catalogue is to be confirmed by the UI.

**Checks at submit**, definitional only, never metrics:
1. A slot name not in the catalogue, `slice:` of a slice that doesn't exist, or a field not in the shape.
2. A required field missing.
3. Every text-bearing item needs ≥1 cite.
4. A cited id that doesn't exist in the graph is refused. One that is retired is refused too: cite the live head.
5. Over a cap.
6. An entry identifier (`S-12` …) inside reading text is refused, because cites live outside the text.
7. In `changes`, `area` must be a slice name or `"project"`.

**Computed, never submitted:**
- the change line's scope (layers + entry count + areas, from its cites);
- which slice slots are explained;
- the topic's slices touched (from its cites);
- all differences between versions (`mark`, `was`): the page computes them from two stored versions.

## 4. Reading authored slots

- `GET /view/pages?as_of=N`: every slot as of generation N (default: latest), each with:
  - `n`, the generation that wrote it;
  - `stale: [{cite, now, area}]`: a cite superseded after that generation, its live successor, and that successor's slice.
- `GET /view/generations`: newest first, `[{n, at, covered, in_response_to, changes, read}]`. Here `changes` are the stored lines plus their computed scope, and `read` = `n ≤ read_mark`.
- `POST /view/read {n}` sets the read mark, which only moves forward. It is append-only, so the history of marks is kept.

## 5. Storage (behind storage.py)
- `projects/{p}/view/generations.jsonl`: append-only, one line per generation.
- `projects/{p}/view/requests.jsonl`
- `projects/{p}/view/read.jsonl`

These are never loaded on a normal graph read. A fork does not copy `view/`.

## 6. First build (Andrey: the slots + ONE topic page)
- §1, §2 (regenerate only), §3, §4, §5.
- Comment requests wait for the thread UI pass.

## Open, for claude-frontend-87
1. **Diagrams:** the fixtures' edges have no `from`/`to` (a linear chain). Is a graph (`from`/`to` by node id) what the components draw, or chain only?
2. **The block catalogue for topic pages:** confirm or replace §3's four types.
3. **The change line's scope:** computed by mu-spec from cites (the PRD's no-model-numbers rule), not authored. Agree?
4. **`illustration.srcdoc` cap:** 60k is a guess.
5. **Reading order:** stored once in `slice_index.order`, and a slice missing from it is appended in manifest order. OK?
