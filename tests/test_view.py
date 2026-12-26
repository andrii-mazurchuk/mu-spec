"""The spec view's computed reads (docs/SPEC_VIEW_CONTRACT.md §1): tier 1,
computed on every load, never written by a model."""

from __future__ import annotations

from test_server import body_for, call, prompts, seed, store  # noqa: F401  (fixtures)


def with_test(store, prompts):
    mid = seed(store, prompts)
    status, out = call(store, prompts, "POST", "/projects/m/amendments", {
        "in_response_to": mid,
        "entries": [{"layer": "T", "title": "a search finds a seller",
                     "body": body_for("T", "a search finds a seller"),
                     "derives_from": ["S-01"]}]})
    assert status == 200, out
    return mid


def test_overview_counts_layers_and_slices(store, prompts):
    with_test(store, prompts)
    status, out = call(store, prompts, "GET", "/projects/m/view/overview")
    assert status == 200, out
    assert out["layers"] == {"I": 1, "B": 1, "A": 1, "S": 1, "T": 1}
    assert out["slices"] == [{"name": "listings", "entries": 3,
                              "layers": {"B": 1, "A": 1, "S": 1},
                              "reached": "S", "tests": 1,
                              "line": None, "page": None, "shape": None, "explained": None,
                              "stale": []}]
    assert out["intent"] is None
    # Every slice with entries is its own topic (Andrey 12-23).
    assert [t["id"] for t in out["topics"]] == ["listings"]
    assert out["topics"][0]["kind"] == "slice" and out["topics"][0]["page"] == "slice:listings"
    assert out["intent_entries"] == [{"id": "I-01", "title": "Buyers can find sellers"}]
    assert out["read_mark"] == {"n": 0, "at": None}
    assert out["pending"] == {"regenerate": None}
    st = out["status"]
    assert st["sound"] is True and st["unassigned_tests"] == 1
    assert {"findings", "cosmetic", "by_kind", "unserved", "waiting", "stale_pages"} <= set(st)
    assert out["generation"] is None
    assert out["unread"] == {"generations": 0, "changes": 0}


def test_overview_counts_only_live_entries(store, prompts):
    mid = with_test(store, prompts)
    call(store, prompts, "POST", "/projects/m/amendments", {
        "slice": "listings", "in_response_to": mid,
        "entries": [{"layer": "B", "supersedes": "B-01", "title": "A buyer searches listings",
                     "derives_from": ["I-01"], "preserves_interface": True,
                     "body": body_for("B", "A buyer searches listings")}]})
    _, out = call(store, prompts, "GET", "/projects/m/view/overview")
    assert out["layers"]["B"] == 1
    assert out["slices"][0]["layers"]["B"] == 1


def test_overview_reached_is_the_deepest_layer_with_entries(store, prompts):
    seed(store, prompts)
    from test_server import register_slice
    register_slice(store, "empty-one")
    _, out = call(store, prompts, "GET", "/projects/m/view/overview")
    empty = next(s for s in out["slices"] if s["name"] == "empty-one")
    assert empty == {"name": "empty-one", "entries": 0, "layers": {"B": 0, "A": 0, "S": 0},
                     "reached": None, "tests": 0, "line": None, "page": None, "shape": None,
                     "explained": None, "stale": []}
    assert "empty-one" not in [t["id"] for t in out["topics"]]  # no entries, no topic


def test_coverage_lists_behaviours_untested_first(store, prompts):
    with_test(store, prompts)
    _, out = call(store, prompts, "GET", "/projects/m/view/coverage")
    assert out["total"] == 1 and out["untested"] == 0
    assert out["behaviours"] == [{"id": "B-01", "title": "A buyer can search listings",
                                  "slice": "listings", "tests": 1}]


def test_coverage_counts_an_untested_behaviour(store, prompts):
    seed(store, prompts)
    _, out = call(store, prompts, "GET", "/projects/m/view/coverage")
    assert out["untested"] == 1 and out["behaviours"][0]["tests"] == 0


def test_view_reads_are_404_on_an_unknown_project(store, prompts):
    status, _ = call(store, prompts, "GET", "/projects/nope/view/overview")
    assert status == 404
