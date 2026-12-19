"""An amendment answers with what it changed in the gates, not the whole report.

The whole report is every finding in the project, about 25k tokens on a large
one; across the spec sessions it came to 13.6M characters for 1,341
amendments (Andrey, 11-14). `full: true` still returns it.
"""

from __future__ import annotations

from test_server import call, seed, prompts, store  # noqa: F401  (fixtures)


def amend(store, prompts, mid, **extra):
    return call(store, prompts, "POST", "/projects/m/amendments", {
        "slice": "listings", "in_response_to": mid,
        "entries": [{"layer": "B", "title": "a buyer can filter", "derives_from": ["I-01"]}],
        **extra,
    })


def test_the_default_reply_carries_the_change_not_the_report(store, prompts):
    mid = seed(store, prompts)
    _, out = amend(store, prompts, mid)
    assert "gates" not in out
    delta = out["gates_delta"]
    assert delta["sound"] is True
    # The new behaviour has nothing deriving from it yet: that is the change.
    assert [(f["kind"], f["id"]) for f in delta["added"]] == [("unserved", "B-02")]
    assert delta["resolved"] == []


def test_full_returns_the_whole_report(store, prompts):
    mid = seed(store, prompts)
    _, out = amend(store, prompts, mid, full=True)
    assert "gates_delta" not in out
    assert {"sound", "complete", "findings", "slice_findings", "cosmetic"} <= set(out["gates"])


def test_a_dry_run_is_terse_too(store, prompts):
    mid = seed(store, prompts)
    _, out = amend(store, prompts, mid, dry_run=True)
    assert out["dry_run"] is True and "gates_delta" in out and "gates" not in out


def test_full_is_not_part_of_the_idempotent_write(store, prompts):
    mid = seed(store, prompts)
    first = amend(store, prompts, mid, idempotency_key="k1")
    again = amend(store, prompts, mid, idempotency_key="k1", full=True)
    assert again[0] != 409
    assert again[1]["created"] == first[1]["created"]


def test_write_reply_short_when_full_false(store, prompts):
    """D16: a write answers with what the caller acts on. The echo stays the
    default until MS-83 flips it."""
    seed(store, prompts)
    raise_ = {"target": "S-01", "kind": "additive", "claim": "x"}
    _, echoed = call(store, prompts, "POST", "/projects/m/issues", raise_)
    assert "claim" in echoed
    _, short = call(store, prompts, "POST", "/projects/m/issues", {**raise_, "full": False})
    held = short.pop("holds")  # MS-59: an additive issue holds nothing
    assert held["work_units"] == []
    assert short == {"id": "iss-0002", "status": "open", "round": 1}

    _, closed = call(store, prompts, "POST", "/projects/m/issues/iss-0002/close",
                     {"status": "resolved", "full": False})
    assert closed == {"id": "iss-0002", "status": "resolved", "round": 1}

    status, audit = call(store, prompts, "POST", "/projects/m/audits", {
        "scope": ["S-01"], "layer": "S", "questions": [], "outcome": "pass",
        "issues": [], "full": False})
    assert status == 201, audit
    assert set(audit) == {"id", "status"} and audit["status"] == "pass"
