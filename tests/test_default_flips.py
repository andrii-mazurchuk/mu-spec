"""MS-83: the defaults that flip, and each old behaviour reached by an explicit param.

Flipped (Andrey 12-19 ruling, spec session 12-20: the local driver reads none of
these without a param): list_issues status=open, list_requests status=pending,
list_events limit 200, get_emission tail + holds without the record history,
list_projects rows. Kept (the driver reads them): write replies stay full,
check_gates stays the whole report, get_entry on a retired id keeps its body.
"""

from __future__ import annotations

from mu_spec.lifecycle import Lifecycle

from test_server import call, post, seed, prompts, store  # noqa: F401  (fixtures)


def _issues(store, prompts):
    seed(store, prompts)
    ids = []
    for claim in ("one", "two"):
        _, out = call(store, prompts, "POST", "/projects/m/issues",
                      {"target": "B-01", "kind": "additive", "claim": claim})
        ids.append(out["id"])
    call(store, prompts, "POST", f"/projects/m/issues/{ids[0]}/close", {"status": "resolved"})
    return ids


def test_list_issues_defaults_to_open(store, prompts):
    opened = _issues(store, prompts)[1]
    _, out = call(store, prompts, "GET", "/projects/m/issues")
    assert [i["status"] for i in out["issues"]] == ["open"]
    assert out["issues"][0]["id"] == opened


def test_list_issues_status_all_is_the_old_default(store, prompts):
    _issues(store, prompts)
    _, out = call(store, prompts, "GET", "/projects/m/issues?status=all")
    assert sorted(i["status"] for i in out["issues"]) == ["open", "resolved"]


def test_list_requests_defaults_to_pending(store, prompts):
    seed(store, prompts)
    _, gone = post(store, prompts, "feature", "turned down")
    call(store, prompts, "POST", f"/inbox/{gone['message_id']}/resolve",
         {"status": "rejected", "note": "not now"})
    _, out = call(store, prompts, "GET", "/inbox")
    assert {m["status"] for m in out["messages"]} == {"pending"}
    _, every = call(store, prompts, "GET", "/inbox?status=all")
    assert {m["status"] for m in every["messages"]} > {"pending"}


def test_list_events_defaults_to_the_last_200(store, prompts):
    seed(store, prompts)
    events = Lifecycle(store.events_path())
    for n in range(250):
        events.record("audit", "m", lambda: float(n), n=n)
    _, out = call(store, prompts, "GET", "/projects/m/events")
    assert len(out["events"]) == 200 and out["more"] is True
    _, every = call(store, prompts, "GET", "/projects/m/events?limit=all")
    assert len(every["events"]) > 250 and "more" not in every


def _page_all(store, prompts, first: str) -> list[int]:
    """spec-driver's loop (spec session, 12-20): follow `next_since` until a
    page is empty or it stops moving; never read `more`."""
    seen, since = [], first
    while True:
        _, page = call(store, prompts, "GET", f"/projects/m/events?since={since}")
        if not page["events"] or str(page["next_since"]) == since:
            return seen
        seen += [e["seq"] for e in page["events"]]
        since = str(page["next_since"])


def test_paging_on_next_since_still_reads_every_event(store, prompts):
    """The 200 default must not cost a pager anything. A blank `since=` is
    from the start, as it was before the flip -- never the tail, which would
    hand back a cursor past everything older."""
    seed(store, prompts)
    events = Lifecycle(store.events_path())
    for n in range(450):
        events.record("audit", "m", lambda: float(n), n=n)
    _, every = call(store, prompts, "GET", "/projects/m/events?limit=all")
    want = [e["seq"] for e in every["events"]]
    assert len(want) > 450
    assert _page_all(store, prompts, "0") == want
    assert _page_all(store, prompts, "") == want


def test_get_emission_defaults_to_tail_and_holds(store, prompts):
    seed(store, prompts)
    _, out = call(store, prompts, "GET", "/projects/m/emit")
    assert out["journal"] == [] and out["holds"] == []
    assert "emissions" not in out
    _, every = call(store, prompts, "GET", "/projects/m/emit?all=true")
    assert every["emissions"] == [] and "journal" not in every


def test_list_projects_defaults_to_rows(store, prompts):
    seed(store, prompts)
    _, out = call(store, prompts, "GET", "/projects")
    assert out["projects"] == ["m"] and "m" in out["rows"]
    _, names = call(store, prompts, "GET", "/projects?rows=false")
    assert names == {"projects": ["m"]}


def test_kept_defaults_are_unchanged(store, prompts):
    """1, 3, 4: the local driver reads these without a param (spec, 12-20)."""
    seed(store, prompts)
    _, issue = call(store, prompts, "POST", "/projects/m/issues",
                    {"target": "B-01", "kind": "additive", "claim": "full echo"})
    assert "claim" in issue and "target" in issue  # 1: the full reply
    _, gates = call(store, prompts, "GET", "/projects/m/gates")
    assert "findings" in gates  # 3: the whole report
