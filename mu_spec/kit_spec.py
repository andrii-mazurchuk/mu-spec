"""One topic-page visual (a kit spec, docs/KIT.md), checked at write.

Shape, caps and referential integrity only: ids unique and resolvable, the
limits KIT.md states, notes and entries on the parts a reader learns from,
entries that are live in the graph, hrefs that name a real topic. What the
kit alone can decide -- expressions, layout capacity, invariants, whether a
scenario's asserts hold -- stays in the kit, which refuses on load and the
page falls back (Andrey 12-26, the frontend's split).

Pure: the graph and the topics come in as two callables, so this module
never touches a store.
"""

from __future__ import annotations

import re
from typing import Any, Callable

PALETTE = frozenset({"teal", "ok", "warn", "down", "muted", *(f"slice-{i}" for i in range(1, 11))})
NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,23}$")
HREF = re.compile(r"^#/topic\?page=([a-z0-9-]{1,60})$")
MODES = ("diagram", "sequence", "sim", "scene")  # scene: v5 (Andrey 12-26)


class KitSpecError(ValueError):
    """The message names the path and the rule, so the writer can fix exactly that."""


class _K:
    def __init__(self, entry_ok: Callable[[str], "str | None"], topic_ok: Callable[[str], bool]):
        self.entry_ok, self.topic_ok = entry_ok, topic_ok

    def fail(self, w, why):
        raise KitSpecError(f"{w}: {why}")

    def obj(self, w, v, required=(), optional=()):
        if not isinstance(v, dict):
            self.fail(w, "must be an object")
        missing = [k for k in required if k not in v]
        if missing:
            self.fail(w, f"missing {missing}")
        extra = sorted(set(v) - set(required) - set(optional))
        if extra:
            self.fail(w, f"unknown field(s) {extra}")
        return v

    def lst(self, w, v, lo, hi):
        if not isinstance(v, list) or not lo <= len(v) <= hi:
            span = f"{lo}-{hi}" if lo else f"≤ {hi}"
            self.fail(w, f"must be a list of {span} items")
        return v

    def text(self, w, v, cap, empty=False):
        if not isinstance(v, str) or (not empty and not v.strip()):
            self.fail(w, "must be non-empty text")
        if len(v) > cap:
            self.fail(w, f"{len(v)} chars, over the cap of {cap}")

    def num(self, w, v, lo=None, hi=None):
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            self.fail(w, "must be a number")
        if (lo is not None and v < lo) or (hi is not None and v > hi):
            self.fail(w, f"{v} is outside {lo}-{hi}")

    def name(self, w, v):
        if not isinstance(v, str) or not NAME.match(v):
            self.fail(w, f"{v!r} is not a name (1-24 letters, digits, '_', not starting with a digit)")

    def hue(self, w, v):
        if v not in PALETTE:
            self.fail(w, f"{v!r} is not a palette name ({', '.join(sorted(PALETTE))})")

    def ids(self, w, items, seen: set) -> list[str]:
        out = []
        for i, it in enumerate(items):
            self.name(f"{w}[{i}].id", it.get("id"))
            if it["id"] in seen:
                self.fail(f"{w}[{i}].id", f"duplicate id {it['id']!r}")
            seen.add(it["id"])
            out.append(it["id"])
        return out

    def entries(self, w, v, required: bool):
        if v is None and not required:
            return
        if not isinstance(v, list) or len(v) > 8 or (required and not v):
            self.fail(w, "needs at least one entry, at most 8" if required else "at most 8 entries")
        for e in v:
            if not isinstance(e, str):
                self.fail(w, f"{e!r} is not an entry id")
            why = self.entry_ok(e)
            if why:
                self.fail(w, why)

    def entry(self, w, v):
        self.text(w, v, 24)
        why = self.entry_ok(v)
        if why:
            self.fail(w, why)

    def fields(self, w, v) -> set:
        if v is None:
            return set()
        if not isinstance(v, dict) or len(v) > 3:
            self.fail(w, "up to 3 rows {name: value}")
        for k, val in v.items():
            self.text(f"{w}.{k}", k, 14)
            self.value(f"{w}.{k}", val)
        return set(v)

    def value(self, w, v):
        if isinstance(v, str):
            self.text(w, v, 24, empty=True)
        elif isinstance(v, bool) or not isinstance(v, (int, float)):
            self.fail(w, "a value is text ≤ 24 or a number")

    def href(self, w, v):
        m = HREF.match(v) if isinstance(v, str) else None
        if not m:
            self.fail(w, "href must be '#/topic?page=<id>' (lowercase letters, digits, '-')")
        if not self.topic_ok(m.group(1)):
            self.fail(w, f"no topic {m.group(1)!r}")

    def scenario_head(self, w, sc):
        self.text(f"{w}.label", sc["label"], 40)
        self.entry(f"{w}.entry", sc["entry"])
        self.text(f"{w}.expect", sc["expect"], 120)


def check(spec: Any, where: str, entry_ok: Callable[[str], "str | None"],
          topic_ok: Callable[[str], bool], static_only: bool = False) -> None:
    """Refuse `spec` with a KitSpecError naming the path and the rule.
    `static_only`: a section's fallback, which the kit always draws."""
    k = _K(entry_ok, topic_ok)
    mode = spec.get("mode") if isinstance(spec, dict) else None
    if mode not in MODES:
        k.fail(where, f"'mode' must be one of {', '.join(MODES)}")
    if static_only and (mode not in ("diagram", "scene") or spec.get("scenarios")):
        k.fail(where, "a fallback must be static: a diagram or a scene with no scenarios")
    k.text(f"{where}.title", spec.get("title"), 60)
    {"diagram": _diagram, "sequence": _sequence, "sim": _sim, "scene": _scene}[mode](k, where, spec)


def _scene(k: _K, w: str, s: dict):
    """An isometric illustration (the frontend's kit mode, 12-26): platforms and
    blocks on a small grid, links between blocks, optional scenarios. The kit owns
    every coordinate it projects; here only cells, ids and caps are checked."""
    k.obj(w, s, ("mode", "title", "grid", "blocks"),
          ("platforms", "links", "states", "counters", "scenarios"))
    g = k.obj(f"{w}.grid", s["grid"], ("w", "d"))
    if not (isinstance(g["w"], int) and 1 <= g["w"] <= 8 and isinstance(g["d"], int) and 1 <= g["d"] <= 6):
        k.fail(f"{w}.grid", "grid is {w: 1-8, d: 1-6} cells")
    gw, gd = g["w"], g["d"]

    def cell(where, x, y):
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in (x, y)) \
                or not (0 <= x < gw and 0 <= y < gd):
            k.fail(where, f"cell ({x}, {y}) is not inside the grid {gw}x{gd}")

    scenarios = k.lst(f"{w}.scenarios", s.get("scenarios", []), 0, 5)
    if not scenarios:
        for key in ("states", "counters"):
            if key in s:
                k.fail(f"{w}.{key}", "only with scenarios")
    states = s.get("states", {})
    if not isinstance(states, dict):
        k.fail(f"{w}.states", "must be an object {key: text | {text, tone}}")
    for key, val in states.items():
        k.name(f"{w}.states.{key}", key)
        if isinstance(val, dict):
            k.obj(f"{w}.states.{key}", val, ("text",), ("tone",))
            k.text(f"{w}.states.{key}.text", val["text"], 28)
            if "tone" in val:
                k.hue(f"{w}.states.{key}.tone", val["tone"])
        else:
            k.text(f"{w}.states.{key}", val, 28)

    seen: set = set()
    platforms = k.lst(f"{w}.platforms", s.get("platforms", []), 0, 4)
    boxes = {}
    for i, p in enumerate(platforms):
        pw = f"{w}.platforms[{i}]"
        k.obj(pw, p, ("id", "label", "x", "y", "w", "d", "thickness", "hue", "note", "entries"))
        k.text(f"{pw}.label", p["label"], 24)
        cell(pw, p["x"], p["y"])
        if not (isinstance(p["w"], int) and isinstance(p["d"], int) and p["w"] >= 1 and p["d"] >= 1
                and p["x"] + p["w"] <= gw and p["y"] + p["d"] <= gd):
            k.fail(pw, "the platform must lie inside the grid")
        if p["thickness"] not in ("thin", "low"):
            k.fail(f"{pw}.thickness", "thickness is 'thin' or 'low'")
        k.hue(f"{pw}.hue", p["hue"])
        k.text(f"{pw}.note", p["note"], 200)
        k.entries(f"{pw}.entries", p["entries"], required=True)
        box = (p["x"], p["y"], p["x"] + p["w"], p["y"] + p["d"])
        for other, ob in boxes.items():
            if box[0] < ob[2] and ob[0] < box[2] and box[1] < ob[3] and ob[1] < box[3]:
                k.fail(pw, f"platforms never overlap ({other!r})")
        boxes[p.get("id")] = box
    platform_ids = set(k.ids(f"{w}.platforms", platforms, seen))

    blocks = k.lst(f"{w}.blocks", s["blocks"], 1, 16)
    taken: dict = {}
    for i, b in enumerate(blocks):
        bw = f"{w}.blocks[{i}]"
        k.obj(bw, b, ("id", "label", "x", "y", "hue", "note", "entries"),
              ("on", "state", "href", "hidden", "shape", "size"))  # shape box, size m by default
        k.text(f"{bw}.label", b["label"], 18)
        cell(bw, b["x"], b["y"])
        if "on" in b:
            if b["on"] not in platform_ids:
                k.fail(f"{bw}.on", f"no platform {b['on']!r}")
            x0, y0, x1, y1 = boxes[b["on"]]
            if not (x0 <= b["x"] < x1 and y0 <= b["y"] < y1):
                k.fail(bw, f"the block must sit inside its platform {b['on']!r}")
        if (b["x"], b["y"]) in taken:
            k.fail(bw, f"one block per cell ({taken[(b['x'], b['y'])]!r} is there)")
        taken[(b["x"], b["y"])] = b.get("id")
        if b.get("shape", "box") not in ("box", "slab", "stack"):
            k.fail(f"{bw}.shape", "shape is 'box', 'slab' or 'stack'")
        if b.get("size", "m") not in ("s", "m", "l"):
            k.fail(f"{bw}.size", "size is 's', 'm' or 'l'")
        k.hue(f"{bw}.hue", b["hue"])
        k.text(f"{bw}.note", b["note"], 200)
        k.entries(f"{bw}.entries", b["entries"], required=True)
        if "state" in b and b["state"] not in states:
            k.fail(f"{bw}.state", f"no state {b['state']!r} in 'states'")
        if "href" in b:
            k.href(f"{bw}.href", b["href"])
        if "hidden" in b and not isinstance(b["hidden"], bool):
            k.fail(f"{bw}.hidden", "must be true or false")
    block_ids = set(k.ids(f"{w}.blocks", blocks, seen))

    links = k.lst(f"{w}.links", s.get("links", []), 0, 12)
    for i, ln in enumerate(links):
        lw = f"{w}.links[{i}]"
        k.obj(lw, ln, ("id", "from", "to"), ("label", "note", "entries"))
        for end in ("from", "to"):
            if ln[end] not in block_ids:
                k.fail(f"{lw}.{end}", f"no block {ln[end]!r}")
        if "label" in ln:
            k.text(f"{lw}.label", ln["label"], 24)  # hard cap 24, keep <= 14 by advice
        if "note" in ln:
            k.text(f"{lw}.note", ln["note"], 200)
        k.entries(f"{lw}.entries", ln.get("entries"), required=False)
    link_ids = set(k.ids(f"{w}.links", links, seen))

    counters = k.lst(f"{w}.counters", s.get("counters", []), 0, 3)
    for i, c in enumerate(counters):
        k.obj(f"{w}.counters[{i}]", c, ("id", "label", "value"), ("of",))
        k.text(f"{w}.counters[{i}].label", c["label"], 18)
        k.num(f"{w}.counters[{i}].value", c["value"])
    counter_ids = set(k.ids(f"{w}.counters", counters, set()))

    def ids_in(where, v, pool, what):
        if not isinstance(v, list):
            k.fail(where, f"must be a list of {what} ids")
        for x in v:
            if x not in pool:
                k.fail(where, f"no {what} {x!r}")

    for i, sc in enumerate(scenarios):
        sw = f"{w}.scenarios[{i}]"
        k.obj(sw, sc, ("id", "label", "entry", "expect", "steps", "assert"))
        k.scenario_head(sw, sc)
        last = -1
        for j, st in enumerate(k.lst(f"{sw}.steps", sc["steps"], 1, 200)):
            pw = f"{sw}.steps[{j}]"
            k.obj(pw, st, ("at",), ("add", "remove", "set", "move", "pulse", "send", "count", "say"))
            k.num(f"{pw}.at", st["at"], 0)
            if st["at"] <= last:
                k.fail(f"{pw}.at", "'at' must be increasing")
            if st["at"] > 9000:
                k.fail(f"{pw}.at", "the last step is at ≤ 9000 ms")
            last = st["at"]
            for key in ("add", "remove"):
                if key in st:
                    ids_in(f"{pw}.{key}", st[key], block_ids, "block")
            if "pulse" in st:
                ids_in(f"{pw}.pulse", st["pulse"], block_ids | platform_ids | link_ids, "part")
            for blk, stt in (st.get("set") or {}).items():
                if blk not in block_ids:
                    k.fail(f"{pw}.set", f"no block {blk!r}")
                if stt not in states:
                    k.fail(f"{pw}.set", f"no state {stt!r} in 'states'")
            for blk, pos in (st.get("move") or {}).items():
                if blk not in block_ids:
                    k.fail(f"{pw}.move", f"no block {blk!r}")
                if not (isinstance(pos, list) and len(pos) == 2):
                    k.fail(f"{pw}.move", "a move target is [x, y]")
                cell(f"{pw}.move.{blk}", pos[0], pos[1])
            if "send" in st:
                send = st["send"]
                link = send.get("link") if isinstance(send, dict) else send
                if link not in link_ids:
                    k.fail(f"{pw}.send", f"no link {link!r}")
            for cid in (st.get("count") or {}):
                if cid not in counter_ids:
                    k.fail(f"{pw}.count", f"no counter {cid!r}")
            if "say" in st:
                k.text(f"{pw}.say", st["say"], 160)
        a = k.obj(f"{sw}.assert", sc["assert"], (), ("states", "present", "absent", "counters"))
        if not any(a.values()):
            k.fail(f"{sw}.assert", "assert is required and non-empty")
        for blk, stt in (a.get("states") or {}).items():
            if blk not in block_ids or stt not in states:
                k.fail(f"{sw}.assert.states", f"no block {blk!r} or state {stt!r}")
        for key in ("present", "absent"):
            if key in a:
                ids_in(f"{sw}.assert.{key}", a[key], block_ids, "block")
        for cid in (a.get("counters") or {}):
            if cid not in counter_ids:
                k.fail(f"{sw}.assert.counters", f"no counter {cid!r}")
    k.ids(f"{w}.scenarios", scenarios, set())


def _diagram(k: _K, w: str, s: dict):
    k.obj(w, s, ("mode", "title", "direction", "nodes", "edges"),
          ("groups", "states", "counters", "scenarios"))
    if s["direction"] not in ("right", "down"):
        k.fail(f"{w}.direction", "must be 'right' or 'down'")
    seen: set = set()
    groups = k.lst(f"{w}.groups", s.get("groups", []), 0, 14)
    for i, g in enumerate(groups):
        k.obj(f"{w}.groups[{i}]", g, ("id", "label", "hue"))
        k.text(f"{w}.groups[{i}].label", g["label"], 30)
        k.hue(f"{w}.groups[{i}].hue", g["hue"])
    group_ids = set(k.ids(f"{w}.groups", groups, set()))
    scenarios = k.lst(f"{w}.scenarios", s.get("scenarios", []), 0, 5)
    if not scenarios:
        for key in ("states", "counters"):
            if key in s:
                k.fail(f"{w}.{key}", "only with scenarios")
    states = s.get("states", {})
    if not isinstance(states, dict):
        k.fail(f"{w}.states", "must be an object {key: text | {text, tone}}")
    for key, val in states.items():
        k.name(f"{w}.states.{key}", key)
        if isinstance(val, dict):
            k.obj(f"{w}.states.{key}", val, ("text",), ("tone",))
            k.text(f"{w}.states.{key}.text", val["text"], 28)
            if "tone" in val:
                k.hue(f"{w}.states.{key}.tone", val["tone"])
        else:
            k.text(f"{w}.states.{key}", val, 28)

    nodes = k.lst(f"{w}.nodes", s["nodes"], 2, 14)
    rows: dict[str, set] = {}
    for i, n in enumerate(nodes):
        nw = f"{w}.nodes[{i}]"
        k.obj(nw, n, ("id", "label", "note", "entries"),
              ("group", "href", "state", "fields", "start", "terminal"))
        k.text(f"{nw}.label", n["label"], 22)
        k.text(f"{nw}.note", n["note"], 200)
        k.entries(f"{nw}.entries", n["entries"], required=True)
        if "group" in n and n["group"] not in group_ids:
            k.fail(f"{nw}.group", f"no group {n['group']!r}")
        if "href" in n:
            k.href(f"{nw}.href", n["href"])
        if "state" in n and n["state"] not in states:
            k.fail(f"{nw}.state", f"no state {n['state']!r} in 'states'")
        for flag in ("start", "terminal"):
            if flag in n and not isinstance(n[flag], bool):
                k.fail(f"{nw}.{flag}", "must be true or false")
        rows[n.get("id")] = k.fields(f"{nw}.fields", n.get("fields"))
    node_ids = set(k.ids(f"{w}.nodes", nodes, seen))

    edges = k.lst(f"{w}.edges", s["edges"], 0, 22)
    for i, e in enumerate(edges):
        ew = f"{w}.edges[{i}]"
        k.obj(ew, e, ("id", "from", "to"), ("label", "note", "entries", "back"))
        for end in ("from", "to"):
            if e[end] not in node_ids:
                k.fail(f"{ew}.{end}", f"no node {e[end]!r}")
        if e["from"] == e["to"]:
            k.fail(ew, "an edge joins two different nodes")
        if "label" in e:
            k.text(f"{ew}.label", e["label"], 24)
        if "note" in e:
            k.text(f"{ew}.note", e["note"], 200)
        k.entries(f"{ew}.entries", e.get("entries"), required=False)
    edge_ids = set(k.ids(f"{w}.edges", edges, seen))

    counters = k.lst(f"{w}.counters", s.get("counters", []), 0, 3)
    for i, c in enumerate(counters):
        k.obj(f"{w}.counters[{i}]", c, ("id", "label", "value"), ("of",))
        k.text(f"{w}.counters[{i}].label", c["label"], 18)
        k.num(f"{w}.counters[{i}].value", c["value"])
        if "of" in c:
            k.num(f"{w}.counters[{i}].of", c["of"])
    counter_ids = set(k.ids(f"{w}.counters", counters, set()))

    stated = {n["id"] for n in nodes if "state" in n}
    sc_seen: set = set()
    for i, sc in enumerate(scenarios):
        sw = f"{w}.scenarios[{i}]"
        k.obj(sw, sc, ("id", "label", "entry", "expect", "steps", "assert"), ("start",))
        k.scenario_head(sw, sc)

        def states_map(where, m):
            if not isinstance(m, dict):
                k.fail(where, "must be an object {node: state}")
            for node, st in m.items():
                if node not in node_ids:
                    k.fail(where, f"no node {node!r}")
                if node not in stated:
                    k.fail(where, f"node {node!r} needs a start 'state' to be set or asserted")
                if st not in states:
                    k.fail(where, f"no state {st!r} in 'states'")

        def fields_map(where, m):
            if not isinstance(m, dict):
                k.fail(where, "must be an object {node: {row: value}}")
            for node, rowv in m.items():
                if node not in node_ids or not isinstance(rowv, dict):
                    k.fail(where, f"no node {node!r} with rows")
                for row, val in rowv.items():
                    if row not in rows.get(node, set()):
                        k.fail(where, f"row {row!r} is not declared in node {node!r}'s fields")
                    k.value(f"{where}.{node}.{row}", val)

        def counters_map(where, m):
            if not isinstance(m, dict):
                k.fail(where, "must be an object {counter: value}")
            for cid, val in m.items():
                if cid not in counter_ids:
                    k.fail(where, f"no counter {cid!r}")
                for x in (val if isinstance(val, list) else [val]):
                    k.num(where, x)

        if "start" in sc:
            st = k.obj(f"{sw}.start", sc["start"], (), ("states", "fields", "counters"))
            states_map(f"{sw}.start.states", st.get("states", {}))
            fields_map(f"{sw}.start.fields", st.get("fields", {}))
            counters_map(f"{sw}.start.counters", st.get("counters", {}))
        steps = k.lst(f"{sw}.steps", sc["steps"], 1, 200)
        last = -1
        for j, step in enumerate(steps):
            pw = f"{sw}.steps[{j}]"
            k.obj(pw, step, ("at",), ("send", "set", "fields", "count", "highlight", "say"))
            k.num(f"{pw}.at", step["at"], 0)
            if step["at"] <= last:
                k.fail(f"{pw}.at", "'at' must be increasing")
            if step["at"] > 9000:
                k.fail(f"{pw}.at", "the last step is at ≤ 9000 ms")
            last = step["at"]
            if "send" in step:
                send = step["send"]
                edge = send.get("edge") if isinstance(send, dict) else send
                if isinstance(send, dict):
                    k.obj(f"{pw}.send", send, ("edge",), ("label",))
                    if "label" in send:
                        k.text(f"{pw}.send.label", send["label"], 24)
                if edge not in edge_ids:
                    k.fail(f"{pw}.send", f"no edge {edge!r}")
            states_map(f"{pw}.set", step.get("set", {}))
            fields_map(f"{pw}.fields", step.get("fields", {}))
            counters_map(f"{pw}.count", step.get("count", {}))
            for h in step.get("highlight", []):
                if h not in node_ids | edge_ids:
                    k.fail(f"{pw}.highlight", f"no node or edge {h!r}")
            if "say" in step:
                k.text(f"{pw}.say", step["say"], 160)
        a = k.obj(f"{sw}.assert", sc["assert"], (), ("states", "fields", "counters"))
        if not any(a.values()):
            k.fail(f"{sw}.assert", "assert is required and non-empty")
        states_map(f"{sw}.assert.states", a.get("states", {}))
        fields_map(f"{sw}.assert.fields", a.get("fields", {}))
        counters_map(f"{sw}.assert.counters", a.get("counters", {}))
    k.ids(f"{w}.scenarios", scenarios, sc_seen)


def _sequence(k: _K, w: str, s: dict):
    k.obj(w, s, ("mode", "title", "actors", "messages"), ("groups",))
    seen: set = set()
    actors = k.lst(f"{w}.actors", s["actors"], 2, 8)
    for i, a in enumerate(actors):
        aw = f"{w}.actors[{i}]"
        k.obj(aw, a, ("id", "label", "note", "entries"), ("state", "fields"))
        k.text(f"{aw}.label", a["label"], 22)
        k.text(f"{aw}.note", a["note"], 200)
        k.entries(f"{aw}.entries", a["entries"], required=True)
        if "state" in a:
            k.text(f"{aw}.state", a["state"], 28)
        k.fields(f"{aw}.fields", a.get("fields"))
    actor_ids = set(k.ids(f"{w}.actors", actors, seen))
    messages = k.lst(f"{w}.messages", s["messages"], 1, 24)
    for i, m in enumerate(messages):
        mw = f"{w}.messages[{i}]"
        k.obj(mw, m, ("id", "from", "to", "label"), ("note", "entries"))
        for end in ("from", "to"):
            if m[end] not in actor_ids:
                k.fail(f"{mw}.{end}", f"no actor {m[end]!r}")
        k.text(f"{mw}.label", m["label"], 32)
        if "note" in m:
            k.text(f"{mw}.note", m["note"], 200)
        k.entries(f"{mw}.entries", m.get("entries"), required=False)
    order = {mid: i for i, mid in enumerate(k.ids(f"{w}.messages", messages, seen))}
    spans = []
    groups = k.lst(f"{w}.groups", s.get("groups", []), 0, 24)
    for i, g in enumerate(groups):
        gw = f"{w}.groups[{i}]"
        k.obj(gw, g, ("id", "label", "first", "last", "hue"))
        k.text(f"{gw}.label", g["label"], 30)
        k.hue(f"{gw}.hue", g["hue"])
        for end in ("first", "last"):
            if g[end] not in order:
                k.fail(f"{gw}.{end}", f"no message {g[end]!r}")
        a, b = order[g["first"]], order[g["last"]]
        if a > b:
            k.fail(gw, "'first' must come before 'last' in message order")
        for (c, d, other) in spans:
            if a < c <= b < d or c < a <= d < b:
                k.fail(gw, f"brackets nest or stay apart, never cross ({other!r})")
        spans.append((a, b, g["id"]))
    k.ids(f"{w}.groups", groups, set())


def _sim(k: _K, w: str, s: dict):
    k.obj(w, s, ("mode", "title", "field", "entities", "metrics", "scenarios"),
          ("dt", "seed", "params", "kinds", "rules", "channels", "ghosts", "log", "invariants"))
    f = k.obj(f"{w}.field", s["field"], ("w", "h"), ("unit",))
    k.num(f"{w}.field.w", f["w"], 0)
    k.num(f"{w}.field.h", f["h"], 0)
    if "unit" in f:
        k.text(f"{w}.field.unit", f["unit"], 8)
    if "dt" in s:
        k.num(f"{w}.dt", s["dt"], 0.005, 0.1)
    if "seed" in s and (isinstance(s["seed"], bool) or not isinstance(s["seed"], int)):
        k.fail(f"{w}.seed", "must be an integer")
    seen: set = set()
    params = k.lst(f"{w}.params", s.get("params", []), 0, 4)
    for i, p in enumerate(params):
        pw = f"{w}.params[{i}]"
        k.obj(pw, p, ("id", "label", "min", "max", "step", "value"), ("unit",))
        k.text(f"{pw}.label", p["label"], 24)
        for key in ("min", "max", "step", "value"):
            k.num(f"{pw}.{key}", p[key])
        if not p["min"] < p["max"]:
            k.fail(pw, "min < max")
        if not p["step"] > 0:
            k.fail(pw, "step > 0")
        if "unit" in p:
            k.text(f"{pw}.unit", p["unit"], 6)
    param_ids = set(k.ids(f"{w}.params", params, seen))
    entities = k.lst(f"{w}.entities", s["entities"], 1, 40)
    kind_vars: dict[str, set] = {}
    for i, e in enumerate(entities):
        ew = f"{w}.entities[{i}]"
        # No note/entries on entities: KIT.md has none, and the kit draws them
        # as moving arrows a reader cannot open (frontend 12-26).
        k.obj(ew, e, ("id", "label", "kind", "vars"), ("hue",))
        k.text(f"{ew}.label", e["label"], 12)
        k.name(f"{ew}.kind", e["kind"])
        if not isinstance(e["vars"], dict) or not {"x", "y"} <= set(e["vars"]):
            k.fail(f"{ew}.vars", "numbers, including x and y")
        for var, val in e["vars"].items():
            k.name(f"{ew}.vars.{var}", var)
            k.num(f"{ew}.vars.{var}", val)
        if kind_vars.setdefault(e["kind"], set(e["vars"])) != set(e["vars"]):
            k.fail(f"{ew}.vars", f"every entity of kind {e['kind']!r} has the same vars")
        if "hue" in e:
            k.hue(f"{ew}.hue", e["hue"])
    entity_ids = set(k.ids(f"{w}.entities", entities, seen))
    kinds = s.get("kinds", {})
    if not isinstance(kinds, dict):
        k.fail(f"{w}.kinds", "must be an object {kind: label}")
    for kind, label in kinds.items():
        k.text(f"{w}.kinds.{kind}", label, 20)
    rules = s.get("rules", {})
    if not isinstance(rules, dict):
        k.fail(f"{w}.rules", "must be an object {kind: {var: expression}}")
    for kind, assigns in rules.items():
        if kind not in kind_vars:
            k.fail(f"{w}.rules", f"no entity kind {kind!r}")
        if not isinstance(assigns, dict):
            k.fail(f"{w}.rules.{kind}", "must be an object {var: expression}")
        for var, expr in assigns.items():
            if var not in kind_vars[kind]:
                k.fail(f"{w}.rules.{kind}", f"var {var!r} is not declared on kind {kind!r}")
            _expr(k, f"{w}.rules.{kind}.{var}", expr)
    for i, c in enumerate(k.lst(f"{w}.channels", s.get("channels", []), 0, 40)):
        cw = f"{w}.channels[{i}]"
        k.obj(cw, c, ("id", "label", "from", "to", "every"),
              ("delay", "loss", "carry", "checks", "accept", "hue"))
        k.text(f"{cw}.label", c["label"], 24)
        for end in ("from", "to"):
            if c[end] not in entity_ids and c[end] not in kind_vars:
                k.fail(f"{cw}.{end}", f"no entity or kind {c[end]!r}")
        for key in ("every", "delay", "loss"):
            if key in c:
                _expr(k, f"{cw}.{key}", c[key])
        if "hue" in c:
            k.hue(f"{cw}.hue", c["hue"])
    k.ids(f"{w}.channels", s.get("channels", []), seen)
    for i, g in enumerate(k.lst(f"{w}.ghosts", s.get("ghosts", []), 0, 40)):
        if isinstance(g, dict) and "label" in g:
            k.text(f"{w}.ghosts[{i}].label", g["label"], 40)
    metrics = k.lst(f"{w}.metrics", s["metrics"], 1, 3)
    for i, m in enumerate(metrics):
        mw = f"{w}.metrics[{i}]"
        k.obj(mw, m, ("id", "label", "expr"), ("unit", "hue", "limit", "max", "chart"))
        k.text(f"{mw}.label", m["label"], 24)
        _expr(k, f"{mw}.expr", m["expr"])
        if "unit" in m:
            k.text(f"{mw}.unit", m["unit"], 6)
        if "hue" in m:
            k.hue(f"{mw}.hue", m["hue"])
    k.ids(f"{w}.metrics", metrics, seen)
    for i, line in enumerate(k.lst(f"{w}.log", s.get("log", []), 0, 40)):
        k.obj(f"{w}.log[{i}]", line, ("when", "say"), ("each",))
        k.text(f"{w}.log[{i}].say", line["say"], 140)
    for i, inv in enumerate(k.lst(f"{w}.invariants", s.get("invariants", []), 0, 40)):
        k.obj(f"{w}.invariants[{i}]", inv, ("expr", "say"))
        k.text(f"{w}.invariants[{i}].say", inv["say"], 140)
    scenarios = k.lst(f"{w}.scenarios", s["scenarios"], 2, 5)
    for i, sc in enumerate(scenarios):
        sw = f"{w}.scenarios[{i}]"
        k.obj(sw, sc, ("id", "label", "entry", "expect", "run", "assert"), ("set",))
        k.scenario_head(sw, sc)
        k.num(f"{sw}.run", sc["run"], 0.5, 9)
        for pid, val in (sc.get("set") or {}).items():
            if pid not in param_ids:
                k.fail(f"{sw}.set", f"no param {pid!r}")
            k.num(f"{sw}.set.{pid}", val)
        checks = sc["assert"]
        if not isinstance(checks, list) or not checks:
            k.fail(f"{sw}.assert", "assert is required: at least one check")
        for j, a in enumerate(checks):
            if isinstance(a, dict):
                k.obj(f"{sw}.assert[{j}]", a, ("expr",), ("say",))
                if "say" in a:
                    k.text(f"{sw}.assert[{j}].say", a["say"], 140)
            else:
                _expr(k, f"{sw}.assert[{j}]", a)
    k.ids(f"{w}.scenarios", scenarios, set())


def _expr(k: _K, w: str, v):
    """An expression is text or a plain number; parsing it is the kit's."""
    if isinstance(v, bool) or not isinstance(v, (str, int, float)) or (isinstance(v, str) and not v.strip()):
        k.fail(w, "an expression is text or a number")
