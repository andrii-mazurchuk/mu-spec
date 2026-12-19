"""MS-33: patch entries -- `{supersedes, edits: [{old, new}]}` with no body
(C-Q7, D5). Exact match on the old body, a hard error on zero or several
matches, normal gates, the full body stored. Layer, title and edges are
inherited; a retired parent is re-pointed to its live head (item 7)."""

from __future__ import annotations

from test_server import call, prompts, seed, store  # noqa: F401  (fixtures)

OLD = "Promise: a buyer finds a seller in two seconds.\n\nAll regions."


def amend(store, prompts, mid, *entries, **top):
    return call(store, prompts, "POST", "/projects/m/amendments",
                {"in_response_to": mid, "entries": list(entries), **top})


def _b(store, prompts):
    mid = seed(store, prompts)
    _, out = amend(store, prompts, mid, {"layer": "B", "title": "fast search",
                                         "derives_from": ["I-01"], "body": OLD}, slice="listings")
    return mid, out["created"][0]


def test_patch_applies_exact(store, prompts):
    mid, b = _b(store, prompts)
    status, out = amend(store, prompts, mid, {"supersedes": b, "edits": [
        {"old": "two seconds", "new": "one second"}]})
    assert status == 200, out
    (new,) = out["created"]
    _, entry = call(store, prompts, "GET", f"/projects/m/entries/{new}")
    assert entry["body"] == OLD.replace("two seconds", "one second")
    assert entry["title"] == "fast search" and entry["derives_from"] == ["I-01"]
    assert entry["layer"] == "behaviour"


def test_patch_zero_match_refused(store, prompts):
    mid, b = _b(store, prompts)
    status, out = amend(store, prompts, mid, {"supersedes": b, "edits": [
        {"old": "two seconds", "new": "x"}, {"old": "three seconds", "new": "y"}]})
    assert status == 400
    assert "edits[1]" in out["error"] and "0 times" in out["error"]


def test_patch_multi_match_refused(store, prompts):
    mid, b = _b(store, prompts)
    status, out = amend(store, prompts, mid, {"supersedes": b, "edits": [{"old": "s", "new": "z"}]})
    assert status == 400 and "edits[0]" in out["error"] and "times" in out["error"]


def test_patch_stores_full_body(store, prompts):
    mid, b = _b(store, prompts)
    _, out = amend(store, prompts, mid, {"supersedes": b, "edits": [{"old": "All regions.", "new": "EU only."}]})
    (new,) = out["created"]
    stored = next(e for e in store.load_all("m") if str(e.id) == new)
    assert stored.body == OLD.replace("All regions.", "EU only.")


def test_patch_repoints_retired_parent_to_live_head(store, prompts):
    mid, b = _b(store, prompts)
    _, out = amend(store, prompts, mid, {"layer": "I", "title": "buyers find sellers, v2",
                                         "supersedes": "I-01", "body": "v2"})
    (i2,) = out["created"]
    status, out = amend(store, prompts, mid, {"supersedes": b, "edits": [{"old": "All regions.", "new": "EU."}]})
    assert status == 200, out
    _, entry = call(store, prompts, "GET", f"/projects/m/entries/{out['created'][0]}")
    assert entry["derives_from"] == [i2]


def test_patch_needs_supersedes_and_no_body(store, prompts):
    mid, b = _b(store, prompts)
    status, out = amend(store, prompts, mid, {"layer": "B", "title": "t", "derives_from": ["I-01"],
                                              "edits": [{"old": "a", "new": "b"}]})
    assert status == 400 and "supersedes" in out["error"]
    status, out = amend(store, prompts, mid, {"supersedes": b, "body": "x",
                                              "edits": [{"old": "All", "new": "b"}]})
    assert status == 400 and "body" in out["error"]
