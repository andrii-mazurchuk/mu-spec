"""The kit-spec check (topic pages v4): shape, caps and referential integrity
of one visual, mirroring the limits in docs/KIT.md. What the kit decides at
run time -- expressions, layout capacity, invariants, asserts -- is not
checked here (Andrey 12-26, the frontend's split)."""

from __future__ import annotations

import copy

import pytest

from mu_spec.kit_spec import KitSpecError, check

LIVE = {"S-01", "S-02", "B-01", "A-01"}


def entry_ok(ident):
    return None if ident in LIVE else f"{ident} is not a live entry"


def topic_ok(tid):
    return tid in {"listings", "search-index"}


def ok(spec, **kw):
    check(spec, "v", entry_ok, topic_ok, **kw)


def bad(spec, needle, **kw):
    with pytest.raises(KitSpecError) as exc:
        check(spec, "v", entry_ok, topic_ok, **kw)
    assert needle in str(exc.value), str(exc.value)


STATIC = {
    "mode": "diagram", "title": "Document review states", "direction": "right",
    "nodes": [
        {"id": "draft", "label": "Draft", "start": True, "note": "Being written.", "entries": ["S-01"]},
        {"id": "review", "label": "In review", "note": "Locked for edits.", "entries": ["S-01", "S-02"]},
        {"id": "published", "label": "Published", "terminal": True, "note": "Visible to all.",
         "entries": ["S-02"], "href": "#/topic?page=listings"},
    ],
    "edges": [
        {"id": "submit", "from": "draft", "to": "review", "label": "submit"},
        {"id": "edit", "from": "review", "to": "draft", "label": "edit", "back": True, "note": "Reopens."},
        {"id": "pub", "from": "review", "to": "published", "label": "publish"},
    ],
}

DYNAMIC = {
    "mode": "diagram", "title": "An order through payment", "direction": "right",
    "groups": [{"id": "store", "label": "Store", "hue": "slice-6"}],
    "states": {"idle": "waiting", "paid": {"text": "paid", "tone": "ok"},
               "declined": {"text": "declined", "tone": "down"}},
    "nodes": [
        {"id": "cart", "label": "Checkout", "group": "store", "state": "idle",
         "note": "Confirms the basket.", "entries": ["S-01"]},
        {"id": "order", "label": "Order", "group": "store", "state": "idle", "fields": {"attempts": 0},
         "note": "One purchase.", "entries": ["S-02"]},
    ],
    "edges": [{"id": "place", "from": "cart", "to": "order", "label": "places"}],
    "counters": [{"id": "orders", "label": "orders paid", "value": 0, "of": 1}],
    "scenarios": [
        {"id": "ok", "label": "Card approved", "entry": "S-01", "expect": "the order is paid",
         "steps": [{"at": 0, "send": "place", "set": {"order": "paid"}, "fields": {"order": {"attempts": 1}},
                    "count": {"orders": 1}, "say": "Placed."},
                   {"at": 900, "send": {"edge": "place", "label": "again"}, "highlight": ["cart", "place"]}],
         "assert": {"states": {"order": "paid"}, "counters": {"orders": 1}}},
    ],
}

SEQUENCE = {
    "mode": "sequence", "title": "Sign-in with a code",
    "actors": [
        {"id": "app", "label": "App", "note": "The sign-in screen.", "entries": ["S-01"]},
        {"id": "auth", "label": "Auth server", "note": "Checks codes.", "entries": ["S-02"]},
    ],
    "messages": [
        {"id": "req", "from": "app", "to": "auth", "label": "request code"},
        {"id": "gen", "from": "auth", "to": "auth", "label": "make code", "note": "Single-use."},
        {"id": "ok", "from": "auth", "to": "app", "label": "session token", "entries": ["S-02"]},
    ],
    "groups": [{"id": "retry", "label": "retry", "first": "req", "last": "gen", "hue": "slice-3"}],
}

SIM = {
    "mode": "sim", "title": "A bounded buffer", "field": {"w": 100, "h": 40, "unit": "m"},
    "dt": 0.02, "seed": 3,
    "params": [{"id": "rate", "label": "Arrival rate", "min": 1, "max": 10, "step": 1, "value": 3, "unit": "/s"}],
    "kinds": {"producer": "producer", "buffer": "buffer"},
    "entities": [
        {"id": "prod", "label": "Producer", "kind": "producer", "vars": {"x": 12, "y": 20}},
        {"id": "buf", "label": "Buffer", "kind": "buffer", "vars": {"x": 50, "y": 20, "q": 0}},
    ],
    "rules": {"buffer": {"q": "max(0, q - 1)"}},
    "channels": [{"id": "jobs", "label": "jobs", "from": "prod", "to": "buf", "every": "1 / rate",
                  "delay": "0.3", "loss": "0", "accept": {"q": "q + 1"}}],
    "metrics": [{"id": "queue", "label": "queue length", "expr": "buf.q", "unit": "jobs", "limit": 8}],
    "log": [{"when": "buf.q >= 8", "say": "The buffer is full."}],
    "invariants": [{"expr": "buf.q >= 0", "say": "the queue went below zero"}],
    "scenarios": [
        {"id": "light", "label": "Light load", "entry": "S-01", "expect": "nothing is dropped",
         "set": {"rate": 3}, "run": 6, "assert": [{"expr": "queue.max < 8", "say": "never full"}]},
        {"id": "heavy", "label": "Heavy load", "entry": "S-02", "expect": "the buffer fills",
         "set": {"rate": 9}, "run": 6, "assert": ["queue.max >= 8"]},
    ],
}


def mut(spec, fn):
    out = copy.deepcopy(spec)
    fn(out)
    return out


def test_the_kit_examples_pass():
    for spec in (STATIC, DYNAMIC, SEQUENCE, SIM):
        ok(spec)


def test_static_only_refuses_anything_that_moves_or_is_not_a_diagram():
    ok(STATIC, static_only=True)
    bad(DYNAMIC, "must be static", static_only=True)
    bad(SEQUENCE, "must be static", static_only=True)


@pytest.mark.parametrize("fn, needle", [
    (lambda s: s.update(mode="chart"), "'mode'"),
    (lambda s: s.update(title="x" * 61), "title"),
    (lambda s: s.update(direction="left"), "direction"),
    (lambda s: s.update(colour="red"), "unknown field"),
    (lambda s: s["nodes"].__setitem__(slice(1, None), []), "2-14"),
    (lambda s: s["nodes"][0].pop("note"), "missing ['note']"),
    (lambda s: s["nodes"][0].update(entries=[]), "at least one entry"),
    (lambda s: s["nodes"][0].update(entries=["S-99"]), "S-99 is not a live entry"),
    (lambda s: s["nodes"][0].update(label="x" * 23), "label"),
    (lambda s: s["nodes"][0].update(id="9bad"), "name"),
    (lambda s: s["nodes"][1].update(id="draft"), "duplicate id 'draft'"),
    (lambda s: s["nodes"][2].update(href="https://evil"), "href"),
    (lambda s: s["nodes"][2].update(href="#/topic?page=nowhere"), "no topic 'nowhere'"),
    (lambda s: s["nodes"][0].update(group="ghost"), "group 'ghost'"),
    (lambda s: s["nodes"][0].update(fields={"a": 1, "b": 2, "c": 3, "d": 4}), "3 rows"),
    (lambda s: s["edges"][0].update(to="nowhere"), "'nowhere'"),
    (lambda s: s["edges"][0].update(to="draft"), "two different nodes"),
    (lambda s: s["edges"][0].update(entries=["B-77"]), "B-77"),
    (lambda s: s.update(states={"idle": "waiting"}), "only with scenarios"),
    (lambda s: s.update(groups=[{"id": "g", "label": "G", "hue": "pink"}]), "palette"),
])
def test_diagram_refusals(fn, needle):
    bad(mut(STATIC, fn), needle)


@pytest.mark.parametrize("fn, needle", [
    (lambda s: s["scenarios"][0]["steps"][1].update(at=0), "increasing"),
    (lambda s: s["scenarios"][0]["steps"][1].update(at=9001), "9000"),
    (lambda s: s["scenarios"][0]["steps"][0].update(send="nope"), "edge 'nope'"),
    (lambda s: s["scenarios"][0]["steps"][0].update(set={"order": "lost"}), "state 'lost'"),
    (lambda s: s["scenarios"][0]["steps"][0].update(fields={"order": {"tries": 1}}), "row 'tries'"),
    (lambda s: s["scenarios"][0]["steps"][0].update(count={"nope": 1}), "counter 'nope'"),
    (lambda s: s["scenarios"][0]["steps"][1].update(highlight=["ghost"]), "'ghost'"),
    (lambda s: s["scenarios"][0].__setitem__("assert", {}), "assert"),
    (lambda s: s["scenarios"][0].update(entry="S-99"), "S-99"),
    (lambda s: s["scenarios"][0].update(expect=""), "expect"),
    (lambda s: s["nodes"][1].pop("state"), "needs a start 'state'"),
    (lambda s: s.update(counters=[{"id": f"c{i}", "label": "c", "value": 0} for i in range(4)]), "≤ 3"),
])
def test_dynamic_diagram_refusals(fn, needle):
    bad(mut(DYNAMIC, fn), needle)


@pytest.mark.parametrize("fn, needle", [
    (lambda s: s.update(scenarios=[]), "unknown field"),
    (lambda s: s["actors"].__setitem__(slice(1, None), []), "2-8"),
    (lambda s: s["actors"][0].pop("entries"), "missing ['entries']"),
    (lambda s: s["messages"][0].update(to="ghost"), "'ghost'"),
    (lambda s: s["messages"][0].update(label="x" * 33), "label"),
    (lambda s: s["groups"][0].update(first="ok", last="req"), "order"),
    (lambda s: s["groups"].append({"id": "b", "label": "b", "first": "gen", "last": "ok",
                                   "hue": "slice-1"}), "cross"),
])
def test_sequence_refusals(fn, needle):
    bad(mut(SEQUENCE, fn), needle)


def test_nested_brackets_are_fine():
    ok(mut(SEQUENCE, lambda s: s["groups"].append(
        {"id": "outer", "label": "outer", "first": "req", "last": "ok", "hue": "slice-1"})))


SCENE = {
    "mode": "scene", "title": "A node and its units", "grid": {"w": 6, "d": 4},
    "platforms": [{"id": "gw", "label": "Gateway", "x": 0, "y": 0, "w": 6, "d": 3, "thickness": "thin",
                   "hue": "slice-1", "note": "The base every unit sits on.", "entries": ["S-01"]}],
    "blocks": [
        {"id": "u1", "label": "pu", "on": "gw", "x": 1, "y": 1, "shape": "box", "size": "m",
         "hue": "slice-2", "state": "up", "note": "A unit.", "entries": ["S-02"]},
        {"id": "u2", "label": "mu-spec", "on": "gw", "x": 3, "y": 1, "shape": "stack", "size": "l",
         "hue": "slice-3", "state": "up", "note": "Another unit.", "entries": ["S-02"], "hidden": True},
        {"id": "op", "label": "Operator", "x": 5, "y": 3, "shape": "slab", "size": "s",
         "hue": "teal", "note": "Starts the node.", "entries": ["B-01"]},
    ],
    "links": [{"id": "l1", "from": "op", "to": "u1", "label": "starts"}],
    "states": {"up": {"text": "running", "tone": "ok"}, "down": {"text": "crashed", "tone": "down"}},
    "counters": [{"id": "restarts", "label": "restarts", "value": 0}],
    "scenarios": [{"id": "crash", "label": "A unit crashes", "entry": "S-01", "expect": "it is restarted",
                   "steps": [{"at": 0, "add": ["u2"], "say": "A unit joins."},
                             {"at": 900, "set": {"u1": "down"}, "pulse": ["u1"]},
                             {"at": 1800, "set": {"u1": "up"}, "count": {"restarts": 1},
                              "send": "l1", "move": {"op": [4, 3]}}],
                   "assert": {"states": {"u1": "up"}, "present": ["u2"], "counters": {"restarts": 1}}}],
}


def test_a_scene_passes():
    ok(SCENE)
    still = mut(SCENE, lambda s: [s.pop(k) for k in ("scenarios", "states", "counters")]
                and [b.pop("state", None) for b in s["blocks"]])
    ok(still)


@pytest.mark.parametrize("fn, needle", [
    (lambda s: s.update(grid={"w": 9, "d": 4}), "grid"),
    (lambda s: s["blocks"][0].update(on="nowhere"), "platform 'nowhere'"),
    (lambda s: s["blocks"][0].update(x=6), "inside the grid"),
    (lambda s: s["blocks"][2].update(x=1, y=1, on="gw"), "one block per cell"),
    (lambda s: s["blocks"][0].update(y=3), "inside its platform"),
    (lambda s: s["blocks"][0].update(shape="sphere"), "shape"),
    (lambda s: s["blocks"][0].update(size="xl"), "size"),
    (lambda s: s["blocks"][0].pop("note"), "missing ['note']"),
    (lambda s: s["blocks"][0].update(label="x" * 19), "label"),
    (lambda s: s["platforms"].append({**s["platforms"][0], "id": "gw2"}), "overlap"),
    (lambda s: s["platforms"][0].update(thickness="thick"), "thickness"),
    (lambda s: s["links"][0].update(to="ghost"), "'ghost'"),
    (lambda s: s["scenarios"][0]["steps"][0].update(add=["ghost"]), "'ghost'"),
    (lambda s: s["scenarios"][0]["steps"][2].update(move={"op": [9, 9]}), "inside the grid"),
    (lambda s: s["scenarios"][0]["steps"][1].update(set={"u1": "lost"}), "state 'lost'"),
    (lambda s: s["scenarios"][0].update(**{"assert": {}}), "assert"),
    (lambda s: s["scenarios"][0]["assert"].update(absent=["ghost"]), "'ghost'"),
])
def test_scene_refusals(fn, needle):
    bad(mut(SCENE, fn), needle)


def test_a_scene_may_be_a_fallback_only_when_still():
    still = mut(SCENE, lambda s: [s.pop(k) for k in ("scenarios", "states", "counters")]
                and [b.pop("state", None) for b in s["blocks"]])
    ok(still, static_only=True)
    bad(SCENE, "static", static_only=True)


@pytest.mark.parametrize("fn, needle", [
    (lambda s: s["scenarios"].pop(), "2-5"),
    (lambda s: s["scenarios"][0].update(run=12), "run"),
    (lambda s: s["scenarios"][0].__setitem__("assert", []), "assert"),
    (lambda s: s["scenarios"][0].update(set={"speed": 1}), "param 'speed'"),
    (lambda s: s.update(dt=1), "dt"),
    (lambda s: s["params"][0].update(min=10, max=1), "min < max"),
    (lambda s: s["entities"][0]["vars"].pop("x"), "x and y"),
    (lambda s: s["entities"].append({"id": "p2", "label": "P2", "kind": "producer",
                                     "vars": {"x": 1, "y": 1, "extra": 0}}), "same vars"),
    (lambda s: s["entities"][0].update(note="n"), "unknown field"),
    (lambda s: s["rules"].update(ghost={"q": "1"}), "kind 'ghost'"),
    (lambda s: s["rules"]["buffer"].update(z="1"), "var 'z'"),
    (lambda s: s["channels"][0].update(to="nowhere"), "'nowhere'"),
    (lambda s: s.update(metrics=[]), "1-3"),
])
def test_simulation_refusals(fn, needle):
    bad(mut(SIM, fn), needle)
