"""`closes_issue` on the last amendment of a fix closes the issue it cites.

fernhollow-boxes needed 531 manual close_issue calls (Andrey, 11-15). The flag
is explicit, never implied by the first amendment, because a fix propagates
downward in further amendments citing the same issue.
"""

from __future__ import annotations

from test_server import call, post, seed, prompts, store  # noqa: F401  (fixtures)


def raise_issue(store, prompts, target="B-01"):
    _, out = call(store, prompts, "POST", "/projects/m/issues",
                  {"target": target, "kind": "additive", "claim": "missing a case"})
    return out["id"]


def fix(store, prompts, iid, **extra):
    return call(store, prompts, "POST", "/projects/m/amendments", {
        "slice": "listings", "in_response_to": iid,
        "entries": [{"layer": "B", "title": "the case, fixed", "supersedes": "B-01",
                     "preserves_interface": True, "derives_from": ["I-01"]}],
        **extra})


def issue_status(store, prompts, iid):
    _, out = call(store, prompts, "GET", "/projects/m/issues?status=all")
    return next(i for i in out["issues"] if i["id"] == iid)


def test_without_the_flag_the_issue_stays_open_for_propagation(store, prompts):
    seed(store, prompts)
    iid = raise_issue(store, prompts)
    status, out = fix(store, prompts, iid)
    assert status == 200 and out["closed_issue"] is None
    assert issue_status(store, prompts, iid)["status"] == "open"


def test_the_flag_closes_it_resolved_with_what_it_produced(store, prompts):
    seed(store, prompts)
    iid = raise_issue(store, prompts)
    status, out = fix(store, prompts, iid, closes_issue=True)
    assert status == 200 and out["closed_issue"] == iid
    closed = issue_status(store, prompts, iid)
    assert closed["status"] == "resolved"
    assert closed["resolution"]["produced"] == out["created"]


def test_a_dry_run_names_the_issue_and_closes_nothing(store, prompts):
    seed(store, prompts)
    iid = raise_issue(store, prompts)
    _, out = fix(store, prompts, iid, closes_issue=True, dry_run=True)
    assert out["closed_issue"] == iid
    assert issue_status(store, prompts, iid)["status"] == "open"


def test_the_flag_needs_an_issue_citation(store, prompts):
    mid = seed(store, prompts)
    status, out = fix(store, prompts, mid, closes_issue=True)
    assert status == 400 and "closes_issue" in out["error"]


# -- MS-36: a list, checked (D12) ----------------------------------------------


def test_closes_issue_list_closes_each(store, prompts):
    """The cited issue and another open issue on the entry it retires."""
    seed(store, prompts)
    cited = raise_issue(store, prompts)
    other = raise_issue(store, prompts)
    status, out = fix(store, prompts, cited, closes_issue=[cited, other])
    assert status == 200, out
    assert out["closed_issues"] == [cited, other]
    for iid in (cited, other):
        closed = issue_status(store, prompts, iid)
        assert closed["status"] == "resolved" and closed["resolution"]["produced"] == out["created"]


def test_closes_issue_unrelated_target_refused(store, prompts):
    seed(store, prompts)
    cited = raise_issue(store, prompts)
    elsewhere = raise_issue(store, prompts, target="A-01")
    status, out = fix(store, prompts, cited, closes_issue=[elsewhere])
    assert status == 400
    assert elsewhere in out["error"] and "A-01" in out["error"]
    assert issue_status(store, prompts, cited)["status"] == "open"  # nothing written
    status, out = fix(store, prompts, cited, closes_issue=["iss-9999"])
    assert status == 400 and "iss-9999" in out["error"]
