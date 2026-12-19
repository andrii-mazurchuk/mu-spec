"""MS-59 (IM-Q2b, D10, D30): what a semantic issue holds.

The cone of its target -- descendants plus transitive dependents -- and the
shipped work units carrying any of it, with GitHub state from the MS-71
cache. A developer agent suspends those issues itself (with its own label);
mu-spec only computes the list and never calls GitHub for it."""

from __future__ import annotations

import json

from mu_spec.server import handle
from test_stats import _project_in


def _shipped(store):
    """S-01 (#1) and S-03 (#3) out; the cache says #1 is open, #3 closed."""
    store.emissions_path("m").write_text(json.dumps({
        "seq": 1, "at": 1.0, "cut_seq": 1, "repo": "o/r", "wired": [],
        "issues": {"S-01": {"id": 1001, "number": 1}, "S-03": {"id": 1003, "number": 3},
                   "S-02": {"id": 1002, "number": 2}}}) + "\n", encoding="utf-8")
    store.save_github_cache("m", {"repo": "o/r", "checked_at": 500.0,
                                  "open": {"S-01": [{"number": 1, "labels": []}]}})


def _call(store, method, path, body=None):
    status, _, raw = handle(method, path, store, store.root(), body, now_fn=lambda: 9.0)
    return status, json.loads(raw)


def test_semantic_raise_has_holds(tmp_path):
    store = _project_in(tmp_path, "s")
    _shipped(store)
    status, out = _call(store, "POST", "/projects/m/issues",
                        {"target": "S-01", "kind": "semantic", "claim": "means else"})
    assert status == 201, out
    holds = out["holds"]
    assert holds["rule"].startswith("semantic")
    assert holds["cone"]["S"] >= 2  # S-01 itself and S-03, which depends on it
    rows = {u["key"]: u for u in holds["work_units"]}
    assert rows["S-01"] == {"key": "S-01", "github": 1, "state": "open", "checked_at": 500.0}
    assert rows["S-03"]["state"] == "closed"
    assert "S-02" not in rows  # outside the cone


def test_additive_holds_nothing(tmp_path):
    store = _project_in(tmp_path, "a")
    _shipped(store)
    _, out = _call(store, "POST", "/projects/m/issues",
                   {"target": "S-01", "kind": "additive", "claim": "needs more"})
    assert out["holds"]["work_units"] == [] and out["holds"]["rule"].startswith("additive")


def test_get_holds_by_entry(tmp_path):
    store = _project_in(tmp_path, "e")
    _shipped(store)
    status, by_entry = _call(store, "GET", "/projects/m/holds?entry=S-01")
    assert status == 200
    assert {u["key"] for u in by_entry["work_units"]} == {"S-01", "S-03"}
    _call(store, "POST", "/projects/m/issues",
          {"target": "S-01", "kind": "semantic", "claim": "x"})
    _, by_issue = _call(store, "GET", "/projects/m/holds?issue=iss-0001")
    assert by_issue["work_units"] == by_entry["work_units"]
    status, _ = _call(store, "GET", "/projects/m/holds")
    assert status == 400


def test_holds_uses_cache_never_github(tmp_path, monkeypatch):
    from mu_spec import github

    def boom(*_a, **_k):
        raise AssertionError("holds must never reach GitHub")

    monkeypatch.setattr(github.GitHub, "__init__", boom)
    monkeypatch.setattr(github.GitHub, "_request", boom)
    store = _project_in(tmp_path, "c")
    _shipped(store)
    store.save_github_cache("m", {})  # never refreshed: state unknown, not a call
    _, out = _call(store, "GET", "/projects/m/holds?entry=S-01")
    assert {u["state"] for u in out["work_units"]} == {"unknown"}
    assert {u["checked_at"] for u in out["work_units"]} == {None}
