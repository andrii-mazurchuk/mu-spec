"""Reads are reused until a file changes, and a write is always seen next read.

One dashboard refresh is 16 parallel requests; each rebuilt the same graph and
reparsed the same logs, 9.4s for DARK through the node (11-22).
"""

from __future__ import annotations

from mu_spec import service
from test_server import call, legacy, post, seed, prompts, store  # noqa: F401  (fixtures)


def test_an_unchanged_project_hands_back_the_same_graph(store, prompts):
    seed(store, prompts)
    assert store.load_graph("m") is store.load_graph("m")


def test_an_amendment_is_seen_on_the_next_read(store, prompts):
    mid = seed(store, prompts)
    before = store.load_graph("m")
    call(store, prompts, "POST", "/projects/m/amendments", {
        "slice": "listings", "in_response_to": mid,
        "entries": [{"layer": "B", "title": "another", "derives_from": ["I-01"]}]})
    after = store.load_graph("m")
    assert after is not before
    assert "B-02" in {str(e.id) for e in after.entries()}
    _, spine = call(store, prompts, "GET", "/projects/m/spine")
    assert "B-02" in str(spine)


def test_gates_follow_the_manifest_not_just_the_graph(store, prompts):
    seed(store, prompts)
    call(store, prompts, "GET", "/projects/m/gates")  # warm the cache
    call(store, prompts, "POST", "/projects/m/modules", {"path": "a.py", "implements": ["S-01"]})
    call(store, prompts, "POST", "/projects/m/modules", {"path": "b.py", "implements": ["S-99"]})
    graph, manifest = store.load_graph("m"), store.load_manifest("m")
    assert service._gate_report(graph, manifest) == service._compute_gate_report(graph, manifest)


def test_the_shared_logs_see_every_write(store, prompts):
    seed(store, prompts)
    for n in range(3):
        call(store, prompts, "POST", "/projects/m/issues",
             {"target": "S-01", "kind": "additive", "claim": f"finding {n}"})
        _, listed = call(store, prompts, "GET", "/projects/m/issues")
        assert len(listed["issues"]) == n + 1
    legacy(store, prompts, "comment", "a note", targets=["S-01"])
    _, inbox = call(store, prompts, "GET", "/inbox?project=m")
    assert "a note" in str(inbox)
    _, events = call(store, prompts, "GET", "/projects/m/events?kind=issue_raised")
    assert len(events["events"]) == 3


def test_a_cached_report_is_not_shared_mutable(store, prompts):
    seed(store, prompts)
    graph, manifest = store.load_graph("m"), store.load_manifest("m")
    first = service._gate_report(graph, manifest)
    first["sound"] = "edited by a caller"
    assert service._gate_report(graph, manifest)["sound"] is True
