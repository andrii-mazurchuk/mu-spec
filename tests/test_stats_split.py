"""/stats is counts only, so it answers fast at any store size.

The node's proxy gives up at 5s, and the first /stats after a container
recreate took longer: it ran every gate and a wave schedule on every project.
Those aggregates live at /stats/structure now (Andrey, 2026-11-10).
"""

from __future__ import annotations

from mu_spec import service
from mu_spec.inbox import Inbox
from test_server import call, post, prompts, seed, store  # noqa: F401  (fixtures)
from mu_spec.server import handle

MOVED = {"projects_sound", "projects_complete", "max_wave_depth", "chain_projects"}


def test_stats_keeps_the_rows_and_drops_the_structure(store, prompts):
    seed(store, prompts)
    _, out = call(store, prompts, "GET", "/stats")
    metrics = out["metrics"]
    assert not MOVED & set(metrics)
    assert list(metrics["projects"]) == ["m"]  # MS-70: one row per project
    for key in ("state_bytes", "open_issues", "git_sha", "store_root"):
        assert key in metrics


def test_stats_runs_no_gate_and_no_schedule_inline(store, prompts, monkeypatch):
    """The 11-10 fix holds: a cold /stats hands the gate run to `warm` (a
    background thread in the server) and says `checking` meanwhile."""
    seed(store, prompts)
    service._BY_GRAPH.clear()  # cold: the seed's amendments warmed it

    def boom(*_a, **_k):
        raise AssertionError("/stats must not run this inline")

    monkeypatch.setattr(service, "_gate_report", boom)
    monkeypatch.setattr(service, "schedule", boom)
    queued = []
    status, _, raw = handle("GET", "/stats", store, prompts, None, now_fn=lambda: 1.0,
                            warm=queued.append)
    assert status == 200 and len(queued) == 1
    row = __import__("json").loads(raw)["metrics"]["projects"]["m"]
    assert row["sound"] is None and row["state"] in ("checking", "drafting")


def test_stats_reads_the_inbox_once_however_many_projects(store, prompts):
    seed(store, prompts)
    _, msg = post(store, prompts, "initiate", "another", project="n")
    call(store, prompts, "POST", "/projects", {"project": "n", "in_response_to": msg["message_id"]})
    reads = []

    class Counting(Inbox):
        def _read(self):
            reads.append(1)
            return super()._read()

    handle("GET", "/stats", store, prompts, None, now_fn=lambda: 1.0,
           inbox=Counting(store.inbox_path()))
    assert len(reads) <= 1  # MS-70: the rows need no inbox at all


def test_a_layer_review_reads_the_inbox_once(store, prompts):
    """It read the whole shared inbox once per entry to find that entry's
    comments: 5.4s for one layer of a large project, and proxy timeouts on
    fernhollow-boxes under parallel calls (11-15)."""
    mid = seed(store, prompts)
    call(store, prompts, "POST", "/projects/m/amendments", {
        "slice": "listings", "in_response_to": mid,
        "entries": [{"layer": "B", "title": "a second", "derives_from": ["I-01"]}]})
    reads = []

    class Counting(Inbox):
        def _read(self):
            reads.append(1)
            return super()._read()

    status, _, _ = handle("GET", "/projects/m/review?layer=B", store, prompts, None,
                          now_fn=lambda: 1.0, inbox=Counting(store.inbox_path()))
    assert status == 200
    assert len(reads) == 1


def test_structure_carries_what_left_stats(store, prompts):
    seed(store, prompts)
    status, out = call(store, prompts, "GET", "/stats/structure")
    assert status == 200
    assert set(out) == {"unit", "computed_at", "metrics"}
    assert set(out["metrics"]) == MOVED | {"projects"}
    assert out["metrics"]["projects"] == 1
    assert out["metrics"]["projects_sound"] == 1
