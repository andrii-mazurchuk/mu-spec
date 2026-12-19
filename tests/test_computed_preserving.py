"""MS-30: mu-spec computes whether a supersession preserves (C-Q2, C-Q6;
open-questions item 4, Andrey 12-19). The author's flag is recorded as a
claim and never decides."""

from __future__ import annotations

import json

from mu_spec.identifiers import parse
from test_server import call, prompts, seed, store  # noqa: F401  (fixtures)

OLD = "Imports:\n\nold prose.\n\n```py\ndef pay(x: int) -> str: ...\n```"


def amend(store, prompts, mid, *entries):
    status, out = call(store, prompts, "POST", "/projects/m/amendments",
                       {"in_response_to": mid, "slice": "listings", "entries": list(entries)})
    return status, out


def _base(store, prompts):
    mid = seed(store, prompts)
    _, out = amend(store, prompts, mid, {"layer": "S", "title": "pay", "derives_from": ["A-01"],
                                         "body": OLD})
    (pay,) = out["created"]
    _, out = amend(store, prompts, mid, {"layer": "S", "title": "user", "derives_from": ["A-01"],
                                         "depends_on": [pay],
                                         "body": "Imports: pay\n\n```py\nY = 1\n```"})
    (user,) = out["created"]
    return mid, pay, user


def test_identical_interface_preserves(store, prompts):
    mid, pay, user = _base(store, prompts)
    status, out = amend(store, prompts, mid, {
        "layer": "S", "title": "pay", "derives_from": ["A-01"], "supersedes": pay,
        "body": "Imports:\n\nNEW prose, same contract.\n\n```py\ndef pay(x: int) -> str: ...\n```"})
    assert status == 200, out
    (new,) = out["created"]
    assert out["preserving"] == [{"id": new, "claimed": False, "computed": True}]
    assert out["dependents_stranded"] == []
    assert store.load_graph("m").get(parse(user)).depends_on == (parse(new),)


def test_claim_without_identity_strands(store, prompts):
    mid, pay, user = _base(store, prompts)
    _, out = amend(store, prompts, mid, {
        "layer": "S", "title": "pay", "derives_from": ["A-01"], "supersedes": pay,
        "preserves_interface": True,
        "body": "Imports:\n\nprose.\n\n```py\ndef pay(x: int, cur: str) -> str: ...\n```"})
    (new,) = out["created"]
    assert out["preserving"] == [{"id": new, "claimed": True, "computed": False}]
    assert out["dependents_stranded"] == [user]
    stored = next(e for e in store.load_all("m") if str(e.id) == new)
    assert stored.preserves_interface is False and stored.claimed_preserving is True


def test_empty_interface_never_preserves_but_identical_body_does(store, prompts):
    mid = seed(store, prompts)
    _, out = amend(store, prompts, mid, {"layer": "A", "title": "a", "derives_from": ["B-01"],
                                         "body": "Decision: x."})
    (a,) = out["created"]
    # A (no interface): only a word-for-word identical body preserves.
    _, same = amend(store, prompts, mid, {"layer": "A", "title": "a", "derives_from": ["B-01"],
                                          "supersedes": a, "body": "Decision: x."})
    assert same["preserving"][0]["computed"] is True
    (a2,) = same["created"]
    _, diff = amend(store, prompts, mid, {"layer": "A", "title": "a", "derives_from": ["B-01"],
                                          "supersedes": a2, "body": "Decision: y."})
    assert diff["preserving"][0]["computed"] is False


def test_old_preserving_entry_still_carries(store, prompts):
    """A stored entry keeps its stored flag: edges into what it retired keep
    reading as edges into it."""
    mid, pay, user = _base(store, prompts)
    _, out = amend(store, prompts, mid, {
        "layer": "S", "title": "pay", "derives_from": ["A-01"], "supersedes": pay,
        "body": "Imports:\n\nx.\n\n```py\ndef pay(x: int, c: str) -> str: ...\n```"})
    (new,) = out["created"]
    # Hand-edit the stored record into an old-style author claim.
    path = next(p for p in (store._root / "m").rglob("*.jsonl")
                if f'"id": "{new}"' in p.read_text(encoding="utf-8"))
    lines = path.read_text(encoding="utf-8").splitlines()
    out_lines = []
    for line in lines:
        rec = json.loads(line)
        if rec["id"] == new:
            rec["preserves_interface"] = True
            rec.pop("rules", None)
            rec.pop("claimed_preserving", None)
        out_lines.append(json.dumps(rec))
    path.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    assert store.load_graph("m").get(parse(user)).depends_on == (parse(new),)
