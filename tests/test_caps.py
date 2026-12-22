"""MS-20: soft and hard caps on new amendments (E-Q1/Q5; values from the
entry-size grilling Q5/Q10, 12-18). Old entries are grandfathered."""

from __future__ import annotations

import json

from mu_spec.body import CAPS, PURPOSE_CAPS, TITLE_CAPS
from test_server import call, prompts, seed, store  # noqa: F401  (fixtures)

# MS-21: a new S needs a fence; the char counts below include it.
FENCE = "\n```py\nX = 1\n```"


def amend(store, prompts, mid, entry, slice_name="listings"):
    body = {"in_response_to": mid, "entries": [entry]}
    if entry["layer"] != "T":
        body["slice"] = slice_name
    return call(store, prompts, "POST", "/projects/m/amendments", body)


def test_cap_values_are_the_decided_ones():
    assert CAPS == {"I": (1000, 2500), "B": (1000, 2500), "A": (2000, 5000),
                    "S": (2000, 5000), "T": (1000, 2500)}
    assert TITLE_CAPS == (80, 160) and PURPOSE_CAPS == (200, 500)


def test_hard_cap_refuses_new(store, prompts):
    mid = seed(store, prompts)
    status, out = amend(store, prompts, mid, {"layer": "S", "title": "big",
                                              "derives_from": ["A-01"], "body": "x" * 5001})
    assert status == 400
    assert "split" in out["error"] and "1 over" in out["error"]
    status, out = amend(store, prompts, mid, {"layer": "B", "title": "t" * 161,
                                              "derives_from": ["I-01"]})
    assert status == 400 and "title" in out["error"]


def test_soft_cap_reported_not_refused(store, prompts):
    mid = seed(store, prompts)
    status, out = amend(store, prompts, mid, {"layer": "S", "title": "t" * 90,
                                              "derives_from": ["A-01"],
                                              "body": "x" * (2500 - len(FENCE)) + FENCE})
    assert status == 200 and out["admitted"]
    (sid,) = out["created"]
    assert {(c["id"], c["field"]) for c in out["caps"]} == {(sid, "body"), (sid, "title")}
    body_cap = next(c for c in out["caps"] if c["field"] == "body")
    assert body_cap == {"id": sid, "field": "body", "chars": 2500, "soft": 2000, "hard": 5000}


def test_within_caps_reports_nothing(store, prompts):
    mid = seed(store, prompts)
    _, out = amend(store, prompts, mid, {"layer": "S", "title": "small",
                                         "derives_from": ["A-01"], "body": "x" * 100 + FENCE})
    assert out["caps"] == []


def test_old_over_cap_entry_still_gates_sound(store, prompts):
    """An entry written before the caps loads, serves and gates as before."""
    seed(store, prompts)
    path = next(p for p in (store._root / "m").rglob("*.jsonl")
                if '"id": "S-01"' in p.read_text(encoding="utf-8"))
    lines = path.read_text(encoding="utf-8").splitlines()
    rec = json.loads(next(l for l in lines if '"id": "S-01"' in l))
    rec["body"] = "y" * 30_000
    rec["title"] = "z" * 400
    rec.pop("rules", None)  # an epoch-1 record
    path.write_text("\n".join(json.dumps(rec) if '"id": "S-01"' in l else l
                              for l in lines) + "\n", encoding="utf-8")
    status, gates = call(store, prompts, "GET", "/projects/m/gates")
    assert status == 200 and gates["sound"] is True
    status, entry = call(store, prompts, "GET", "/projects/m/entries/S-01")
    assert status == 200 and len(entry["body"]) == 30_000


def _old_over_cap(store, prompts):
    """S-01 rewritten as a pre-caps (epoch-1) record, over every hard cap."""
    mid = seed(store, prompts)
    path = next(p for p in (store._root / "m").rglob("*.jsonl")
                if '"id": "S-01"' in p.read_text(encoding="utf-8"))
    lines = path.read_text(encoding="utf-8").splitlines()
    rec = json.loads(next(l for l in lines if '"id": "S-01"' in l))
    rec["body"] = "y" * 30_000 + "\nTWO_OWNERS ends here."
    rec["title"] = "z" * 400
    rec.pop("rules", None)
    path.write_text("\n".join(json.dumps(rec) if '"id": "S-01"' in l else l
                              for l in lines) + "\n", encoding="utf-8")
    return mid


def patch(store, prompts, mid, edits, **extra):
    return call(store, prompts, "POST", "/projects/m/amendments", {
        "in_response_to": mid, "slice": "listings",
        "entries": [{"supersedes": "S-01", "edits": edits, **extra}]})


def test_grandfathered_patch_that_does_not_grow_is_admitted_and_keeps_its_epoch(store, prompts):
    """MS-96 (Andrey 12-22, S-523): an edits-only patch of a pre-caps entry is
    held to its own old size, not the caps, and keeps the old epoch."""
    mid = _old_over_cap(store, prompts)
    status, out = patch(store, prompts, mid, [{"old": "ends here.", "new": "ends here"}])
    assert status == 200, out
    (new,) = out["created"]
    entry = next(e for e in store.load_all("m") if str(e.id) == new)
    assert entry.rules == 1 and len(entry.title) == 400
    assert entry.body.endswith("ends here")
    _, gates = call(store, prompts, "GET", "/projects/m/gates")
    assert gates["sound"] is True


def test_grandfathered_patch_may_not_grow(store, prompts):
    mid = _old_over_cap(store, prompts)
    status, out = patch(store, prompts, mid, [{"old": "ends here.", "new": "ends here, and more."}])
    assert status == 400 and "grow" in out["error"]
    status, out = patch(store, prompts, mid, [{"old": "ends", "new": "stops"}], title="w" * 401)
    assert status == 400 and "grow" in out["error"]


def test_a_full_restate_of_a_pre_caps_entry_still_meets_the_caps(store, prompts):
    mid = _old_over_cap(store, prompts)
    status, out = call(store, prompts, "POST", "/projects/m/amendments", {
        "in_response_to": mid, "slice": "listings",
        "entries": [{"layer": "S", "supersedes": "S-01", "derives_from": ["A-01"],
                     "title": "z" * 400, "body": "y" * 30_000}]})
    assert status == 400 and "hard cap" in out["error"]
