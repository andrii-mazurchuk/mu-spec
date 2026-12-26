# Topic-page kit v1.3: what you write

You write ONE JSON object. The kit draws it, runs it and checks it, always in one look: the last section, **The standard elements**, shows every element and the keys that draw it. You never write code, coordinates (except a
simulation's world positions), styles or colours.

## Pick the kind first

| kind | spec | use it when |
|---|---|---|
| **static diagram** | `"mode": "diagram"`, no `scenarios` | **The default.** Parts and how they connect: a flow, a state machine, a system map. Nearly every question is answered by this plus good notes. |
| **dynamic diagram** | `"mode": "diagram"` with `scenarios` | Rarely. The same picture, but the question is about *what happens in order* in a few distinct situations (approved vs declined) and seeing the states change is the answer. On a simple diagram animation adds little: prefer static. |
| **sequence** | `"mode": "sequence"` | Several actors exchanging messages where the *order* of messages is the point (sign-in, handshake, retry). Never animated: no scenarios. |
| **simulation** | `"mode": "sim"` | Behaviour that changes *continuously* under numbers the reader can change (delay, loss, rate), with a live chart. Only then. |
| **scene** | `"mode": "scene"` | A pseudo-3D picture that makes the **problem** tangible before any mechanism: what sits on what, what stands apart, what joins or leaves. Typically the page intro's visual. Scenarios optional. |

**Explain every part.** The reader learns from the notes more than from the picture: give **every node, actor and
message a `note`** (≤ 200 characters: what it does and what it represents in this system) and the `entries` it comes
from. Hovering, clicking or tabbing to a part opens its note. A part without a note is a part the reader cannot learn.

**The axis rule.** A diagram has ONE timeline axis and keeps it: `"direction": "right"` (time flows left to right) or
`"down"` (top to bottom); a sequence is always down. The kit keeps the main chain on one line along that axis: groups
that follow each other share one lane, and only groups that run *in parallel* stack beside each other. Model consecutive
stages as consecutive groups (or ungrouped nodes); never invent parallel groups for stages that happen one after another.
The kit prints the axes it drew beside the title (e.g. "reads: main → · branch ↓ · returns dashed"); return edges
are dashed.

**The kit refuses to show anything it cannot confirm.** On load it validates the whole spec (unknown ids, unknown names
in expressions, out-of-range values, too much to fit without overlap). While running it checks every invariant, and at
the end of each scenario every assert. Any failure shows **"simulation unavailable"** with the reason instead of a
picture. A refused spec is better than a wrong one, but aim to pass: follow the limits below exactly.

## Shared by all kinds

| key | rule |
|---|---|
| `mode` | `"diagram"`, `"sequence"`, `"sim"` or `"scene"` |
| `title` | what the visual shows, as a short noun phrase ("Page lifecycle", "Who talks to whom at sign-in"), ≤ 60 characters. The page already prints the section's question above the frame: never repeat it. |
| `scenarios` | sim: 2–5; diagram: 0–5 (none = static); sequence: none (time diagrams never move). Each: `id` (short name), `label` ≤ 40, `entry` ≤ 24 (the entry id it demonstrates, e.g. `"P-2"`), `expect` ≤ 120 (the outcome in words a reader checks) |

When a scenario passes, the readout ends with `Outcome: <expect>`. Write `expect` as the claim the entry makes.

**Palette** (the only colours; use the names): `teal` (= "now", the default), `ok`, `warn`, `down`, `muted`,
`slice-1` … `slice-10` (soft hues for groups and kinds).

**Names** (`id`s, vars, kinds): 1–24 characters, letters, digits and `_`, starting with a letter or `_`.

**Size.** Static diagrams and sequences take the height their content needs (the page sizes the frame); dynamic
diagrams and simulations take the full 1000 × 440 frame.

---

## Diagram (`"mode": "diagram"`)

Static example (a state machine: start marker, terminal state, a back edge):

```json
{
  "mode": "diagram",
  "title": "Document review states",
  "direction": "right",
  "nodes": [
    {"id": "draft", "label": "Draft", "start": true, "note": "Being written. Only the author can see it.", "entries": ["D-1"]},
    {"id": "review", "label": "In review", "note": "Locked for edits while reviewers read it; each reviewer approves or asks for changes.", "entries": ["D-2", "D-3"]},
    {"id": "changes", "label": "Changes requested", "note": "At least one reviewer asked for changes. The author edits, which reopens the draft.", "entries": ["D-4"]},
    {"id": "approved", "label": "Approved", "note": "Every reviewer approved. It can be published as is.", "entries": ["D-5"]},
    {"id": "published", "label": "Published", "terminal": true, "note": "Visible to everyone. A published document never changes; a new version starts a new draft.", "entries": ["D-6"], "href": "#/topic?page=publishing"}
  ],
  "edges": [
    {"id": "submit", "from": "draft", "to": "review", "label": "submit"},
    {"id": "ask", "from": "review", "to": "changes", "label": "changes asked"},
    {"id": "edit", "from": "changes", "to": "draft", "label": "edit", "back": true, "note": "Editing reopens the draft; reviewers see it again on the next submit."},
    {"id": "ok", "from": "review", "to": "approved", "label": "all approve"},
    {"id": "pub", "from": "approved", "to": "published", "label": "publish"}
  ]
}
```

Dynamic example (the same keys plus `states`, `counters` and `scenarios`):

```json
{
  "mode": "diagram",
  "title": "An order through payment",
  "direction": "right",
  "groups": [
    {"id": "store", "label": "Store", "hue": "slice-6"},
    {"id": "pay", "label": "Payments", "hue": "slice-4"}
  ],
  "states": {
    "idle": "waiting",
    "placed": {"text": "placed", "tone": "teal"},
    "checking": {"text": "checking", "tone": "teal"},
    "paid": {"text": "paid", "tone": "ok"},
    "declined": {"text": "declined", "tone": "down"},
    "reserved": {"text": "reserved", "tone": "warn"},
    "released": {"text": "released", "tone": "muted"},
    "shipping": {"text": "shipping", "tone": "ok"}
  },
  "nodes": [
    {"id": "cart", "label": "Checkout", "group": "store", "state": "idle", "note": "The page where the customer confirms the basket and pays.", "entries": ["P-1"]},
    {"id": "order", "label": "Order", "group": "store", "state": "idle", "fields": {"attempts": 0}, "note": "The record of one purchase; it moves from placed to paid or declined.", "entries": ["P-1", "P-2"]},
    {"id": "stock", "label": "Stock", "group": "store", "state": "idle", "note": "Holds items for an order so they are not sold twice while payment is checked.", "entries": ["P-3"]},
    {"id": "fraud", "label": "Fraud check", "group": "pay", "state": "idle", "note": "Scores the order; a high score stops it before the card is charged.", "entries": ["P-4"]},
    {"id": "issuer", "label": "Card issuer", "group": "pay", "state": "idle", "note": "The bank behind the card. It approves or declines the charge.", "entries": ["P-2"]}
  ],
  "edges": [
    {"id": "place", "from": "cart", "to": "order", "label": "places"},
    {"id": "hold", "from": "order", "to": "stock", "label": "reserves"},
    {"id": "screen", "from": "order", "to": "fraud", "label": "screens"},
    {"id": "charge", "from": "fraud", "to": "issuer", "label": "charges"},
    {"id": "result", "from": "issuer", "to": "order", "label": "result", "note": "Approved or declined, with the bank reason code."}
  ],
  "counters": [
    {"id": "orders", "label": "orders paid", "value": 0, "of": 1}
  ],
  "scenarios": [
    {"id": "ok", "label": "Card approved", "entry": "P-1", "expect": "the order is paid and its stock goes to shipping",
      "steps": [
        {"at": 0, "send": "place", "set": {"order": "placed"}, "fields": {"order": {"attempts": 1}}, "say": "The customer places the order."},
        {"at": 900, "send": "hold", "set": {"stock": "reserved"}, "say": "The items are reserved."},
        {"at": 1800, "send": "screen", "set": {"fraud": "checking"}, "say": "The order is screened for fraud."},
        {"at": 2700, "send": "charge", "set": {"fraud": "idle", "issuer": "checking"}, "say": "It passes; the card is charged."},
        {"at": 3600, "send": {"edge": "result", "label": "approved"}, "set": {"issuer": "idle", "order": "paid", "stock": "shipping"}, "count": {"orders": 1}, "say": "The issuer approves: the order is paid."}
      ],
      "assert": {"states": {"order": "paid", "stock": "shipping"}, "counters": {"orders": 1}} },
    {"id": "no", "label": "Card declined", "entry": "P-2", "expect": "the order is declined and its stock is released",
      "steps": [
        {"at": 0, "send": "place", "set": {"order": "placed"}, "fields": {"order": {"attempts": 1}}, "say": "The customer places the order."},
        {"at": 900, "send": "hold", "set": {"stock": "reserved"}, "say": "The items are reserved."},
        {"at": 1800, "send": "screen", "set": {"fraud": "checking"}, "say": "The order is screened for fraud."},
        {"at": 2700, "send": "charge", "set": {"fraud": "idle", "issuer": "checking"}, "say": "It passes; the card is charged."},
        {"at": 3600, "send": {"edge": "result", "label": "declined"}, "set": {"issuer": "idle", "order": "declined"}, "say": "The issuer declines."},
        {"at": 4400, "highlight": ["hold"], "set": {"stock": "released"}, "say": "The reservation is released."}
      ],
      "assert": {"states": {"order": "declined", "stock": "released"}, "counters": {"orders": 0}} }
  ]
}
```

| key | rule |
|---|---|
| `direction` | `"right"` or `"down"`: the timeline axis (see the axis rule). Decide it first. |
| `groups` | optional. `id`, `label` ≤ 30, `hue` (palette name). A tinted ground with the title around its nodes. Consecutive groups share a lane; overlapping ones stack. |
| `nodes` | 2–14. `id`, `label` ≤ 22, **`note`** ≤ 200 (expected on every node), `entries` (≤ 8 ids), optional `group`, `href` (link to the node's own topic: `"#/topic?page=<id>"`, lowercase letters, digits and `-`; anything else is refused), `state` (start state, needed if any scenario sets or asserts one), `fields` (up to 3 rows `{"name ≤ 14": value ≤ 24 chars or number}`; keep names ≤ 8 and values short words: the value column is narrow; every row a scenario changes must be declared here), `start: true` (a start marker points at it), `terminal: true` (double outline: an end state). |
| `edges` | ≤ 22, always drawn. `id`, `from`, `to` (two different nodes), optional `label` ≤ 24 (keep ≤ 14), `note`, `entries`, `back: true` (a return edge: see layout). Edges meeting one side of a node get separate ports. |
| `states` | only with scenarios: every state a node can show: `"key": "text"` or `"key": {"text", "tone"}`; text ≤ 28; `tone` = palette name for the dot (default `muted`). |
| `counters` | only with scenarios, ≤ 3, beside the readout: `id`, `label` ≤ 18, `value`, optional `of` ("k of m" and a bar). |

**Text** wraps to 2 lines (labels, states, field values) and the node grows; the font shrinks before anything is
cut. Every state or value a scenario can set is measured up front, so nothing grows while playing.

**Scenario** (dynamic only): optional `start` `{states, fields, counters}` applied first; `steps` (≥ 1) and `assert`.

- A **step**: `at` (ms from the start, increasing, last ≤ 9000), and any of:
  `send` (an edge id, or `{"edge", "label"}` to tag the moving dot) — a dot travels along that edge;
  `set` `{node: state}`; `fields` `{node: {row: value}}`; `count` `{counter: value}` or `{counter: [value, of]}`;
  `highlight` `[node or edge ids]`; `say` (≤ 160, a line in "What just happened").
  Everything a step touches is outlined in teal until the next step.
- **`assert`** (required, non-empty): `{"states": {node: state}, "fields": {node: {row: value}}, "counters": {id: value}}`,
  checked 1.1 s after the last step. Assert the outcome the entry claims.

**Layout** (the kit's, never yours): a node's layer (its step along the axis) is the longest chain of edges leading
to it from a node nothing points to. A loop's return edge is found automatically; mark it `"back": true` if the kit
picks the wrong one. Back edges detour around the nodes, below (right) or beside (down) them. **State machines**:
states are nodes, transitions are edges, the first state gets `start: true`, end states `terminal: true`, and
transitions back to an earlier state are back edges. Capacity, checked on load (the kit first tries wider nodes and
tighter spacing):

- `right`: at most **5 layers** (longest chain ≤ 4 edges); each column stacks within ~370 px (a one-line node is
  40 px, +14 per wrapped or extra line, +26 per group header).
- `down`: at most **4 layers**, about 6 nodes side by side.
- If it does not fit, the reason names the fix. Merge steps into one node, or move detail into the note, a field or a
  state, rather than adding layers.

---

## Sequence (`"mode": "sequence"`)

```json
{
  "mode": "sequence",
  "title": "Sign-in with a one-time code",
  "actors": [
    {"id": "user", "label": "User", "note": "The person signing in, holding the phone that receives the code."},
    {"id": "app", "label": "App", "note": "The sign-in screen. It never sees the code's secret, only asks the auth server to check what the user typed.", "entries": ["A-1", "A-3"]},
    {"id": "auth", "label": "Auth server", "note": "Creates a short-lived code, checks it, and issues the session.", "entries": ["A-2", "A-4"]},
    {"id": "sms", "label": "SMS gateway", "note": "Delivers the code to the user's phone. It may be slow; the code lives 5 minutes."}
  ],
  "messages": [
    {"id": "ask", "from": "user", "to": "app", "label": "phone number"},
    {"id": "req", "from": "app", "to": "auth", "label": "request code"},
    {"id": "gen", "from": "auth", "to": "auth", "label": "make code (5 min)", "note": "The code is random, single-use and expires after 5 minutes."},
    {"id": "send", "from": "auth", "to": "sms", "label": "send code"},
    {"id": "deliver", "from": "sms", "to": "user", "label": "SMS"},
    {"id": "type", "from": "user", "to": "app", "label": "types code"},
    {"id": "check", "from": "app", "to": "auth", "label": "verify code"},
    {"id": "no", "from": "auth", "to": "app", "label": "wrong (2 tries left)", "note": "After 3 wrong tries the code is burned and a new one must be requested."},
    {"id": "retype", "from": "user", "to": "app", "label": "types again"},
    {"id": "recheck", "from": "app", "to": "auth", "label": "verify code"},
    {"id": "ok", "from": "auth", "to": "app", "label": "session token"}
  ],
  "groups": [
    {"id": "retry", "label": "retry, at most 3 tries", "first": "type", "last": "recheck", "hue": "slice-3"}
  ]
}
```

| key | rule |
|---|---|
| `actors` | 2–8 columns with lifelines, in the order given. `id`, `label` ≤ 22, **`note`** (expected), `entries`, optional `state` and `fields` (as nodes, shown under the label). |
| `messages` | 1–24 arrows, drawn top to bottom **in the order given** (time goes down). `id`, `from`, `to` (the same actor = a message to itself), `label` ≤ 32, `note`, `entries`. |
| `groups` | optional brackets over a span of messages: `id`, `label` ≤ 30 (e.g. "retry, at most 3 tries"), `first` and `last` (message ids, in order), `hue`. Groups nest or stay apart, never cross. |

Capacity: about 12 messages with a group or two, fewer with many groups; the reason names the fix (split the sequence).

---

## Scene (`"mode": "scene"`)

A small isometric world: **blocks** stand on a grid of cells, optionally on **platforms** (slabs), joined by
**links** (arcs). You give cells; the kit draws depth, order and labels. Use a scene to show the problem a slice
solves, before any flow: the gateway as a thin plank with the units standing on it, a unit far from the others, a
queue piling up. A scene is not a flow chart: if the point is the order of steps, draw a diagram or a sequence.

```json
{
  "mode": "scene",
  "title": "Units on the gateway",
  "grid": {"w": 6, "d": 4},
  "platforms": [
    {"id": "gw", "label": "Gateway", "x": 0, "y": 0, "w": 6, "d": 2, "thickness": "thin", "hue": "slice-6",
     "note": "The one process every unit sits behind: it routes requests and serves each unit's page.", "entries": ["S-01"]}
  ],
  "blocks": [
    {"id": "pu", "label": "pu", "on": "gw", "x": 1, "y": 0, "shape": "box", "size": "m", "hue": "slice-2", "note": "Runs agent sessions from a queue.", "entries": ["S-31"]},
    {"id": "spec", "label": "mu-spec", "on": "gw", "x": 3, "y": 0, "shape": "stack", "size": "l", "hue": "slice-1", "note": "Holds the spec; its stack is the layers it stores.", "entries": ["S-12"]},
    {"id": "you", "label": "You", "x": 2, "y": 3, "size": "s", "hue": "slice-5", "note": "The reader, outside the node.", "entries": ["S-02"]}
  ],
  "links": [
    {"id": "l1", "from": "pu", "to": "spec", "label": "claims work"},
    {"id": "l2", "from": "you", "to": "spec", "label": "reads"}
  ]
}
```

| key | rule |
|---|---|
| `grid` | `{w: 1–8, d: 1–6}` cells. x runs to the right-back, y to the left-front. Keep it small: 6 × 4 is plenty. |
| `platforms` | ≤ 4 slabs: `id`, `label` ≤ 24, `x`, `y`, `w`, `d` (cells, inside the grid), `thickness` `"thin"` or `"low"`, `hue`, **`note`** and **`entries`** (required). Platforms never overlap. |
| `blocks` | 1–16: `id`, `label` ≤ 18, `x`, `y` (a cell; one block per cell), optional `on` (a platform id; the cell must be on it), `shape` `"box"` (default), `"slab"` (flat) or `"stack"` (three layers: something layered or piled), `size` `"s"`, `"m"` (default) or `"l"` (height), `hue`, `state`, `hidden: true` (starts absent; a scenario adds it), `href`, **`note`** and **`entries`** (required). |
| `links` | ≤ 12 arcs between two different blocks: `id`, `from`, `to`, `label` ≤ 24 (keep ≤ 14; a label with no room is left off, its text stays in the link's note), `note`, `entries`. |
| `states`, `counters` | only with scenarios, as in a dynamic diagram. A block's state shows as a dot and word above its label. |
| `scenarios` | 0–5 (none = a still scene). Each: `id`, `label`, `entry`, `expect`, `steps`, `assert`. |

A **step**: `at` (ms, increasing, last ≤ 9000) and any of `add` `[block ids]`, `remove` `[block ids]`,
`move` `{block: [x, y]}` (the block slides there; it rises onto a platform if the cell is on one), `set`
`{block: state}`, `pulse` `[ids]` (outlined in teal), `send` (a link id, or `{"link", "label"}`: a dot travels the
arc), `count` `{counter: value}`, `say` (≤ 160). The **assert** (required, non-empty): `{"states", "present": [ids],
"absent": [ids], "counters"}`.

Nothing moves outside a scenario. A still scene takes the height its content needs; a scene with scenarios takes the
full 1000 × 440 frame. A still scene may be a simulation's static fallback.

---

## Simulation ("mode": "sim")

A world of **entities** (each a set of numeric vars, with `x`, `y` drawn on a field), **rules** that update the vars
every tick, **channels** that carry messages between entities with delay and loss, **metrics** on a live chart,
**params** the reader moves with sliders, and **scenarios** that set the params, run, and check.

Full example (a producer feeding a bounded buffer that a consumer drains). The x/y units are world units; y grows downward.

```json
{
  "mode": "sim",
  "title": "A bounded buffer under load",
  "field": { "w": 100, "h": 40, "unit": "m" },
  "dt": 0.02,
  "seed": 3,
  "params": [
    { "id": "rate", "label": "Arrival rate", "min": 1, "max": 10, "step": 1, "value": 3, "unit": "/s" },
    { "id": "service", "label": "Service time", "min": 50, "max": 800, "step": 50, "value": 200, "unit": "ms" },
    { "id": "loss", "label": "Link loss", "min": 0, "max": 30, "step": 5, "value": 0, "unit": "%" }
  ],
  "kinds": { "producer": "producer", "buffer": "buffer", "consumer": "consumer" },
  "entities": [
    { "id": "prod", "label": "Producer", "kind": "producer", "vars": { "x": 12, "y": 20 } },
    { "id": "buf", "label": "Buffer", "kind": "buffer", "vars": { "x": 50, "y": 20, "q": 0, "cap": 8, "left": 0, "start": 0 } },
    { "id": "cons", "label": "Consumer", "kind": "consumer", "vars": { "x": 86, "y": 20, "served": 0 } }
  ],
  "rules": {
    "buffer": {
      "start": "left <= 0 and q > 0",
      "q": "q - start",
      "left": "if(start, service / 1000, max(0, left - dt))"
    },
    "consumer": { "served": "served + buf.start" }
  },
  "channels": [
    { "id": "jobs", "label": "jobs", "from": "prod", "to": "buf", "hue": "teal",
      "every": "1 / rate",
      "delay": "0.3 * (0.8 + 0.4 * random())",
      "loss": "loss / 100",
      "carry": { "made": "t" },
      "checks": { "dropped": "q < cap" },
      "accept": { "q": "q + 1" } }
  ],
  "metrics": [
    { "id": "queue", "label": "queue length", "unit": "jobs", "expr": "buf.q", "hue": "teal", "limit": 8, "max": 10 },
    { "id": "served", "label": "jobs served", "expr": "cons.served", "hue": "ok", "chart": false }
  ],
  "log": [
    { "when": "buf.q >= buf.cap", "say": "The buffer is full ({buf.q} jobs)." },
    { "when": "jobs.dropped > 0", "say": "A job reached a full buffer and was dropped ({jobs.dropped} so far)." },
    { "when": "jobs.lost > 0", "say": "A job was lost on the link before reaching the buffer." }
  ],
  "invariants": [
    { "expr": "buf.q >= 0 and buf.q <= buf.cap", "say": "the queue went below zero or above its capacity" },
    { "expr": "jobs.accepted == cons.served + buf.q", "say": "a job was accepted but neither queued nor served" }
  ],
  "scenarios": [
    { "id": "light", "label": "Light load", "entry": "Q-1", "expect": "the consumer keeps up and no job is dropped",
      "set": { "rate": 3, "service": 200 }, "run": 6,
      "assert": [ { "expr": "jobs.dropped == 0", "say": "no job was dropped" }, { "expr": "queue.max < 8", "say": "the buffer never filled" } ] },
    { "id": "overload", "label": "Arrivals outpace service", "entry": "Q-2", "expect": "the buffer fills and further jobs are dropped",
      "set": { "rate": 8, "service": 300 }, "run": 6,
      "assert": [ { "expr": "queue.max == 8", "say": "the buffer filled" }, { "expr": "jobs.dropped > 0", "say": "jobs were dropped" } ] },
    { "id": "lossy", "label": "A lossy link", "entry": "Q-3", "expect": "lost jobs never reach the buffer, so they are not counted as drops",
      "set": { "rate": 4, "service": 150, "loss": 20 }, "run": 6,
      "assert": [ { "expr": "jobs.lost > 0", "say": "jobs were lost on the link" }, { "expr": "jobs.dropped == 0", "say": "none was dropped at the buffer" } ] }
  ]
}
```

### Keys

| key | rule |
|---|---|
| `field` | `{w, h, unit}`: the world size; unit ≤ 8. Drawn up to 420 × 300 px with a grid. Entities must stay inside: **clamp `x` and `y`** in your rules, or the run is refused. |
| `dt` | seconds per tick, 0.005–0.1 (default 0.02). `seed`: optional integer for `random()` (default 1). Runs are deterministic. |
| `params` | ≤ 4 sliders: `id`, `label` ≤ 24, `min` < `max`, `step` > 0, `value` (default), optional `unit` ≤ 6. |
| `entities` | 1–40: `id`, `label` ≤ 12 (keep ≤ 8: labels move with the entity), `kind`, `vars` (numbers, must include `x`, `y`; every entity of one kind has the same var names), optional `hue`. Kinds get distinct hues automatically. |
| `kinds` | optional legend words: `{kind: label ≤ 20}`. |
| `rules` | `{kind: {var: expression}}`. Each tick, for each entity in declaration order, the assignments run in the order written; later ones see earlier results. Only declared vars can be assigned. |
| `channels` | `id`, `label` ≤ 24, `from` and `to` (an entity id or a kind; each side one kind), `every` (seconds between sends, per sender), `delay` (seconds, ≥ 0), `loss` (probability 0–1), `carry` `{field: expression in the sender's scope}`, `checks` `{reason: condition}`, `accept` `{receiver var: expression}`, optional `hue`. `every`/`delay`/`loss` are expressions in the sender's scope, evaluated per message (so `random()` gives jitter). |
| `ghosts` | optional: per entity of `kind`, a dashed ring at (`x`, `y`) joined to the entity, explained by `label` ≤ 40 in the legend. Use it to show what an entity believes (e.g. where an entity thinks another one is). |
| `metrics` | 1–3: `id`, `label` ≤ 24, `expr` (global scope), optional `unit` ≤ 6, `hue`, `limit` (dashed line), `max` (fixed chart top), `chart: false` (only in the stats lines). The chart shows the last 10 s. |
| `log` | lines for "What just happened": `when` (condition), `say` ≤ 140. Said when `when` turns true (at most once a second per rule and entity). With `each: kind`, evaluated per entity of that kind (its vars are in scope). `{expression}` in `say` inserts a value; `{label}` inserts the entity's label. |
| `invariants` | conditions checked after **every** tick: `expr`, `say` ≤ 140 (what breaking it would mean). One false → unavailable. |
| `scenarios` | (plus the shared keys) `set` `{param: value}` (params not named take their default), `run` 0.5–9 seconds, `assert` ≥ 1 checks: `"expr"` or `{expr, say}`, checked when the run ends. Write `say` as the claim ("no job was dropped"). |

### How a message works

Every `every` seconds each sender sends one message to each receiver (never to itself); `carry` snapshots the
sender's values. With probability `loss` it is lost (counted in `<channel>.lost`, drawn as a dot that vanishes
halfway). Otherwise it arrives after `delay`; then the receiver evaluates `checks` in order: the first condition
that is **false** rejects the message and adds 1 to `<channel>.<reason>` (red ring). If all hold it is accepted
(`<channel>.accepted`, ring in the channel hue) and the `accept` assignments run in order. Counters always present:
`sent`, `accepted`, `lost`, plus one per check reason.

### One tick, in order

1. `t` advances by `dt`. 2. Messages due now are delivered (checks, accept). 3. Senders due now send (carry reads
vars as they were *before* this tick's rules, so give initial vars their true starting values). 4. Rules run per
entity. 5. Entities outside the field → unavailable. 6. Metrics are sampled. 7. Log lines. 8. Invariants.

### Expressions

Strings (or plain numbers). Numbers, `+ - * / %`, parentheses, comparisons `< <= > >= == !=` (give 1 or 0; `==`
tolerates 1e-9), `and`, `or`, `not` (also `&& || !`), `true`, `false`.
Functions: `min(a,b)`, `max(a,b)`, `abs`, `sqrt`, `sin`, `cos`, `floor`, `round`, `hypot(a,b)`, `clamp(v,lo,hi)`,
`if(cond, a, b)` (only the chosen branch runs), `random()` (seeded, 0 ≤ r < 1).
Over all entities of a kind: `sum(kind, expr)`, `avg(kind, expr)`, `maxof(kind, expr)`, `minof(kind, expr)`,
`count(kind, cond)`, where `expr` is evaluated with that entity's vars in scope.

Names an expression can use:

| where | names |
|---|---|
| everywhere | `t` (seconds since the run started), `dt`, param ids, `<entity>.<var>` (e.g. `buf.q`), `<channel>.<counter>` (e.g. `jobs.dropped`) |
| rules, ghosts, `log` with `each`, `carry`/`every`/`delay`/`loss` (sender), `checks`/`accept` (receiver) | the entity's own vars by bare name (`q`, `cap`) |
| `checks`, `accept` | `msg.<carried field>`, `msg.age` (seconds since sent), `msg.sent` (send time) |
| metrics | not other metrics |
| asserts, invariants, `log` | metric ids (current value), `<metric>.max` / `<metric>.min` (since the run started) |

Unknown names, wrong argument counts or anything unparsable are reported on load. A rule giving a non-number
(e.g. divide by zero) stops the run as unavailable.

### What the reader gets

Field (entities as heading arrows with labels, trails of the last 1.5 s, messages in flight, ghosts), stats lines
(time, legend, channel counters, metric values with peaks), the live chart, sliders, scenario buttons, replay / reset /
pause / speed (1×, 2×, 0.5×), and the log. On load it runs freely with default params; moving a slider while a scenario
runs or after it ends switches to free exploring (nothing is checked then). A scenario resets the world, sets its
params, runs `run` seconds, checks its asserts and pauses on the result.

### What the language cannot express

No loops, arrays, strings or user functions; no creating or removing entities while running; no per-message state
beyond `carry`; one sender kind and one receiver kind per channel; fixed topology (no collisions, no spatial queries
beyond `<entity>.<var>` and the kind aggregates). If the topic needs these, use a diagram or a sequence.

---

<!-- elements:start (generated by kit/elements.ts from elements.json; edit the JSON, not this) -->
## The standard elements

Every element below is drawn by the kit, always in this one look; you only write the keys, never a colour, shape or
coordinate. Everything else is your own judgment: which kind answers which question, what the parts are, how many
visuals a page needs, when a dynamic diagram or a simulation earns its place, and how its rules and scenarios behave.

| element | how it looks and when to use it | the keys that draw it |
|---|---|---|
| **Diagram: Node** | A part of the system: a rounded box, label in 600 weight. Every node carries a note (what it does, what it represents) and its entries; hovering, focusing or clicking it opens the note. | `{"id": "queue", "label": "Job queue", "note": "Holds jobs until a worker is free.", "entries": ["Q-1"]}` |
| **Diagram: Node with fields** | Up to 3 short name / value rows under the label, for the facts that define the part (a limit, a count, a mode). Names ≤ 8 characters, values short words. | `{"id": "pool", "label": "Worker pool", "fields": {"size": 4, "mode": "fifo"}, "note": "…", "entries": ["Q-3"]}` |
| **Diagram: Node with its own topic** | A node that has its own topic page carries href; its part panel links there. Only topic routes are accepted. | `{"id": "auth", "label": "Auth", "href": "#/topic?page=auth", "note": "…", "entries": ["A-2"]}` |
| **Diagram: Start and end states** | In a state machine the first state gets a start marker (a filled dot and arrow); end states get a double outline. | `{"id": "draft", "label": "Draft", "start": true, "note": "…", "entries": ["D-1"]} · {"id": "done", "label": "Published", "terminal": true, "note": "…", "entries": ["D-6"]}` |
| **Diagram: Edge and branch** | A solid line with an arrowhead, label on a chip mid-segment (≤ 14 characters). Edges leaving or entering one side of a node get separate ports, so a branch fans out instead of overlapping. | `{"id": "ok", "from": "check", "to": "store", "label": "passes"}` |
| **Diagram: Return edge** | An edge back to an earlier step is dashed and detours in its own lane below (right) or beside (down) the nodes. The kit finds it; mark back: true only if it picks the wrong one. | `{"id": "retry", "from": "refused", "to": "draft", "label": "fix, resubmit"} (add "back": true only if the kit picks the wrong return edge)` |
| **Diagram: Groups on one lane** | Related parts sit on one tinted ground (a slice hue) with its title. Groups that follow each other share one lane along the axis. | `"groups": [{"id": "web", "label": "Web tier", "hue": "slice-6"}] · node: "group": "web"` |
| **Diagram: Parallel lanes** | Only groups that run at the same time stack beside each other, one lane each. Never invent parallel groups for stages that happen one after another. | `two groups whose nodes are reached from the same node` |
| **Diagram: System map** | Units and services in tiers (groups), connected by what they send. Edge labels name the thing that moves ("submits page", "reads rules"). Keep the main request path on one line; put a unit that only serves others in the next tier. | `groups for tiers, nodes for units, edges labelled with what moves` |
| **Diagram: Top-to-bottom axis** | direction: down when the main chain reads as layers (request at the top, storage at the bottom). The axis line beside the title says what was drawn. | `"direction": "down"` |
| **Sequence: Actors, lifelines, messages** | Actors are columns with a dashed lifeline; time runs down. A message is an arrow with its label on a chip, in the order given. | `"actors": [{"id": "app", "label": "App", "note": "…", "entries": ["A-2"]}] · "messages": [{"id": "req", "from": "app", "to": "auth", "label": "request code", "note": "…"}]` |
| **Sequence: Message to itself** | An actor's own step is a loop back to its own lifeline, labelled like any message. | `{"id": "gen", "from": "auth", "to": "auth", "label": "make code (5 min)"}` |
| **Sequence: Bracket over messages** | A tinted bracket over a span of messages names a repeat or condition ("once per page", "retry, at most 3"). Brackets nest or stay apart, never cross. | `"groups": [{"id": "each", "label": "once per page", "first": "m1", "last": "m3", "hue": "slice-2"}]` |
| **Dynamic diagram: States, scenarios, readout** | A dynamic diagram (rare: only when seeing states change is the answer). Each node shows a state: a dot in its tone plus the word. The scenario buttons sit beside the diagram, each with its entry and expected outcome; a teal dot travels the edge being sent; "What just happened" logs each step and ends with the checked outcome. | `"states": {"idle": "waiting", "paid": {"text": "paid", "tone": "ok"}} · "scenarios": [{"id", "label", "entry", "expect", "steps", "assert"}]` |
| **Simulation: Simulation** | Only for behaviour that changes continuously under numbers the reader can change. The field has a grid and entities drawn as heading arrows (one hue per kind); messages are dots in flight that end in a ring in the channel hue when accepted. Sliders, scenario buttons and controls sit on the left; the live chart (dashed limit) and the log sit on the right; stats lines run under the field. A rejected message ends in a red ring, a lost one fades out (with a loss key), and ghosts mark what an entity believes (see KIT.md Simulation). | `field, params, entities, rules, channels, metrics, log, invariants, scenarios (see the Simulation section)` |
| **Scene: Scene: blocks on platforms** | A pseudo-3D picture of the problem before any mechanism: blocks stand on an isometric grid, optionally on a platform (a slab), joined by arcs. The kit owns all geometry; you give cells. Use it to make a slice's problem tangible (what sits on what, what is far from what). | `"grid": {"w": 6, "d": 4} · "platforms": [{"id": "gw", "label": "Gateway", "x": 0, "y": 0, "w": 6, "d": 2, "thickness": "thin", "note": "…", "entries": ["…"]}] · "blocks": [{"id": "pu", "label": "pu", "on": "gw", "x": 1, "y": 0, "shape": "box", "size": "m", "note": "…", "entries": ["…"]}] · "links": [{"id": "l1", "from": "pu", "to": "spec", "label": "claims"}]` |
| **Scene: Scene with scenarios** | The same scene, played: steps add or remove blocks (a block can start hidden), move them to another cell, set their state badge, pulse them, and send a dot along a link. The assert checks states, which blocks are present or absent, and counters. | `"hidden": true on a block · steps: {"at", "add": [ids], "remove": [ids], "move": {"id": [x, y]}, "set": {"id": state}, "pulse": [ids], "send": "link", "count", "say"} · assert: {"states", "present", "absent", "counters"}` |
| **Frame: Refusal** | Anything the kit cannot confirm is never drawn: the frame says "unavailable" with the reason, and the page shows the section's static fallback if it has one. | `(no keys: the kit's answer to a spec it cannot confirm)` |
<!-- elements:end -->
