from __future__ import annotations

import json

import pytest

from mu_spec.graph import Entry, Graph
from mu_spec.identifiers import parse
from mu_spec.issues import (
    ADDITIVE,
    DEFERRED,
    ESCALATED,
    OPEN,
    REJECTED,
    RESOLVED,
    SEMANTIC,
    IssueError,
    IssueLog,
)
from mu_spec.reconcile import REACHES_BACK, ROUND_CAP, rerun_scope, route
from mu_spec.storage import Manifest, Slice


def _log(tmp_path) -> IssueLog:
    return IssueLog(tmp_path / "issues.jsonl")


def _body(**kw) -> dict:
    return {
        "project": "m",
        "target": "S-01",
        "kind": ADDITIVE,
        "claim": "the index has no way to report its size",
        **kw,
    }


def _clock():
    return 1234.5


# -- the log -----------------------------------------------------------------


def test_an_issue_is_filed_against_an_entry(tmp_path):
    issue = _log(tmp_path).raise_issue(_body(), "listings", _clock)
    assert (issue.id, issue.target, issue.target_slice) == (
        "iss-0001",
        "S-01",
        "listings",
    )
    assert issue.status == OPEN


def test_issues_are_numbered_in_order(tmp_path):
    log = _log(tmp_path)
    log.raise_issue(_body(), "listings", _clock)
    second = log.raise_issue(_body(), "listings", _clock)
    assert second.id == "iss-0002"


def test_an_issue_survives_the_session_that_raised_it(tmp_path):
    """A queue against files, not an inbox between processes. The agent that
    raised it is gone by the time anyone reads it."""
    _log(tmp_path).raise_issue(_body(raised_by="payouts"), "listings", _clock)
    reloaded = IssueLog(tmp_path / "issues.jsonl").list(project="m")
    assert [i.raised_by for i in reloaded] == ["payouts"]


@pytest.mark.parametrize(
    "bad",
    [
        {"target": ""},
        {"target": None},
        {"kind": "sort-of-important"},
        {"claim": ""},
        {"project": ""},
    ],
)
def test_a_malformed_issue_is_refused(tmp_path, bad):
    with pytest.raises(IssueError):
        _log(tmp_path).raise_issue(_body(**bad), "listings", _clock)


def test_the_header_is_what_the_router_reads(tmp_path):
    """Target, requester, kind, one-line claim. Never the assumption, never
    the target's body -- that is what keeps the router's context flat."""
    issue = _log(tmp_path).raise_issue(
        _body(raised_by="payouts", assumption="assumed it returns a count"),
        "listings",
        _clock,
    )
    assert set(issue.header()) == {
        "id",
        "target",
        "target_slice",
        "raised_by",
        "kind",
        "claim",
        "round",
    }
    assert "assumption" not in issue.header()


def test_the_assumption_is_kept_even_though_the_router_ignores_it(tmp_path):
    """It is the judgement call the raiser is obliged to flag. A reviewer
    sees the request and what was assumed in its absence together."""
    issue = _log(tmp_path).raise_issue(
        _body(assumption="assumed it returns a count"), "listings", _clock
    )
    assert issue.assumption == "assumed it returns a count"


def test_closing_an_issue_records_what_it_produced(tmp_path):
    log = _log(tmp_path)
    log.raise_issue(_body(), "listings", _clock)
    closed = log.close("iss-0001", RESOLVED, "added a size method", ["S-09"])
    assert closed.status == RESOLVED
    assert closed.resolution["produced"] == ["S-09"]


def test_one_id_in_two_spellings_is_recorded_once(tmp_path):
    """10-24 migration: an amendment recorded S-06, the close passed S·06,
    and the issue kept both. One identifier, one entry -- canonical spelling."""
    log = _log(tmp_path)
    log.raise_issue(_body(), "listings", _clock)
    log.record_produced("iss-0001", ["S-06"])
    log.record_produced("iss-0001", ["S·06", "S-07"])
    closed = log.close("iss-0001", RESOLVED, "restated", ["S·06", "S-07"])
    assert closed.resolution["produced"] == ["S-06", "S-07"]


def test_closing_twice_is_refused(tmp_path):
    log = _log(tmp_path)
    log.raise_issue(_body(), "listings", _clock)
    log.close("iss-0001", RESOLVED)
    with pytest.raises(IssueError):
        log.close("iss-0001", RESOLVED)


def test_listing_filters_by_status_and_target_slice(tmp_path):
    log = _log(tmp_path)
    log.raise_issue(_body(), "listings", _clock)
    log.raise_issue(_body(target="S-02"), "payouts", _clock)
    log.close("iss-0001", RESOLVED)
    assert [i.id for i in log.list(status=OPEN)] == ["iss-0002"]
    assert [i.id for i in log.list(target_slice="listings")] == ["iss-0001"]


# -- re-run scope ------------------------------------------------------------


def _graph() -> Graph:
    return Graph(
        [
            Entry(id=parse("S-01"), title="index"),
            Entry(id=parse("S-02"), title="ledger", depends_on=(parse("S-01"),)),
            Entry(id=parse("S-03"), title="report", depends_on=(parse("S-02"),)),
            Entry(id=parse("S-04"), title="unrelated"),
        ]
    )


def test_rerun_scope_does_not_cascade_transitively():
    """Direct dependents only. S-03 consumed S-02's meaning, not S-01's, and
    whether S-02's meaning actually moves is not known until S-02 is
    repaired -- assuming it does would re-run half the project on every
    correction."""
    assert rerun_scope(_graph(), ["S-01"]) == ("S-02",)


def test_rerun_scope_of_something_nothing_uses_is_empty():
    assert rerun_scope(_graph(), ["S-04"]) == ()


def test_an_unparseable_target_has_no_scope_but_is_not_an_error():
    """Still a real request for a human; it just has nothing computable."""
    assert rerun_scope(_graph(), ["not-an-id"]) == ()


# -- routing -----------------------------------------------------------------


def _manifest() -> Manifest:
    return Manifest(
        project="m",
        slices={
            "listings": Slice(name="listings", members={parse("S-01")}),
            "payouts": Slice(
                name="payouts", members={parse("S-02"), parse("S-03")}
            ),
            "aside": Slice(name="aside", members={parse("S-04")}),
        },
    )


def test_issues_against_one_slice_become_one_batch(tmp_path):
    log = _log(tmp_path)
    log.raise_issue(_body(claim="one"), "listings", _clock)
    log.raise_issue(_body(claim="two"), "listings", _clock)
    batches, escalations = route(_manifest(), _graph(), log.list())
    assert len(batches) == 1
    assert [i.claim for i in batches[0].issues] == ["one", "two"]
    assert escalations == []


def test_a_hundred_issues_across_six_slices_is_six_batches(tmp_path):
    log = _log(tmp_path)
    for n in range(50):
        log.raise_issue(_body(claim=f"c{n}"), "listings", _clock)
        log.raise_issue(_body(target="S-02", claim=f"c{n}"), "payouts", _clock)
    batches, _ = route(_manifest(), _graph(), log.list())
    assert [b.slice for b in batches] == ["listings", "payouts"]
    assert [len(b.issues) for b in batches] == [50, 50]


def test_batches_come_back_in_dependency_order(tmp_path):
    """payouts depends on listings, so listings is repaired first."""
    log = _log(tmp_path)
    log.raise_issue(_body(target="S-02"), "payouts", _clock)
    log.raise_issue(_body(target="S-01"), "listings", _clock)
    batches, _ = route(_manifest(), _graph(), log.list())
    assert [(b.slice, b.wave) for b in batches] == [("listings", 0), ("payouts", 1)]


def test_a_semantic_issue_carries_its_rerun_scope(tmp_path):
    log = _log(tmp_path)
    log.raise_issue(_body(kind=SEMANTIC), "listings", _clock)
    batches, _ = route(_manifest(), _graph(), log.list())
    assert batches[0].rerun == ("S-02",)


def test_an_additive_issue_invalidates_nothing(tmp_path):
    """A new entry changes no existing meaning, so nothing re-runs. This is
    why the two kinds are worth telling apart at all."""
    log = _log(tmp_path)
    log.raise_issue(_body(kind=ADDITIVE), "listings", _clock)
    batches, _ = route(_manifest(), _graph(), log.list())
    assert batches[0].rerun == ()


def test_an_issue_past_the_round_cap_is_escalated(tmp_path):
    log = _log(tmp_path)
    log.raise_issue(_body(round=3), "listings", _clock)
    batches, escalations = route(_manifest(), _graph(), log.list())
    assert batches == []
    assert (escalations[0].issue, escalations[0].reason) == ("iss-0001", ROUND_CAP)


def test_the_second_round_still_routes(tmp_path):
    log = _log(tmp_path)
    log.raise_issue(_body(round=2), "listings", _clock)
    batches, escalations = route(_manifest(), _graph(), log.list())
    assert len(batches) == 1
    assert escalations == []


def test_a_semantic_issue_reaching_back_into_a_finished_wave_is_escalated(tmp_path):
    """payouts is wave 1 and says a wave-0 entry means something else. That
    wave is complete, so everything derived from it since is suspect -- a
    conflict, not a cascade."""
    log = _log(tmp_path)
    log.raise_issue(
        _body(kind=SEMANTIC, raised_by="payouts"), "listings", _clock
    )
    batches, escalations = route(_manifest(), _graph(), log.list())
    assert batches == []
    assert escalations[0].reason == REACHES_BACK
    assert "wave 1" in escalations[0].detail


def test_an_additive_issue_reaching_back_is_an_ordinary_repair(tmp_path):
    """It invalidates nothing, so nothing behind it moves and there is
    nothing for a human to rule on."""
    log = _log(tmp_path)
    log.raise_issue(
        _body(kind=ADDITIVE, raised_by="payouts"), "listings", _clock
    )
    batches, escalations = route(_manifest(), _graph(), log.list())
    assert [b.slice for b in batches] == ["listings"]
    assert escalations == []


def test_a_semantic_issue_reaching_forward_is_an_ordinary_repair(tmp_path):
    """listings is wave 0 raising against payouts in wave 1, which has not
    been derived yet. Nothing is invalidated because nothing was built."""
    log = _log(tmp_path)
    log.raise_issue(
        _body(target="S-02", kind=SEMANTIC, raised_by="listings"),
        "payouts",
        _clock,
    )
    batches, escalations = route(_manifest(), _graph(), log.list())
    assert [b.slice for b in batches] == ["payouts"]
    assert escalations == []


def test_an_issue_within_one_slice_never_reaches_back(tmp_path):
    log = _log(tmp_path)
    log.raise_issue(
        _body(kind=SEMANTIC, raised_by="listings"), "listings", _clock
    )
    _, escalations = route(_manifest(), _graph(), log.list())
    assert escalations == []


def test_routing_an_empty_queue_produces_nothing(tmp_path):
    assert route(_manifest(), _graph(), []) == ([], [])


def _iss(n, target, kind="additive", at=0.0):
    from mu_spec.issues import Issue

    return Issue(id=f"iss-{n:04d}", project="m", target=target, target_slice=None,
                 raised_by=None, kind=kind, claim="c", round=1, at=at)


def test_intent_batch():
    """Intent is never sliced, so its issues used to escalate as `unowned`
    (and before that, made a phantom batch named ""). IM-Q5: they get their
    own `intent` batch, first in order. `unowned` is left for an
    unparseable target or a sliceable entry that has no slice."""
    from mu_spec.reconcile import UNOWNED

    graph = Graph([Entry(id=parse("I-01"), title="intent"),
                   Entry(id=parse("S-01"), title="index"),
                   Entry(id=parse("S-09"), title="loose")])
    manifest = Manifest(project="m", slices={
        "listings": Slice(name="listings", members={parse("S-01")})})
    issues = [_iss(1, "S-01"), _iss(2, "I-01"), _iss(3, "S-09"), _iss(4, "not an id")]
    batches, escalations = route(manifest, graph, issues)
    assert [(b.slice, [i.id for i in b.issues]) for b in batches] == [
        ("intent", ["iss-0002"]), ("listings", ["iss-0001"])]
    assert {e.issue: e.reason for e in escalations} == {
        "iss-0003": UNOWNED, "iss-0004": UNOWNED}


def test_batch_span_and_additive_only():
    log_ = [_iss(1, "S-01", at=5.0), _iss(2, "S-01", at=2.0),
            _iss(3, "S-02", "semantic", at=9.0), _iss(4, "S-03", at=1.0)]
    batches, _ = route(_manifest(), _graph(), log_)
    out = {b.slice: b.to_json() for b in batches}
    assert out["listings"]["raised_at"] == {"first": 2.0, "last": 5.0}
    assert out["listings"]["additive_only"] is True
    assert out["payouts"]["additive_only"] is False
    assert out["payouts"]["raised_at"] == {"first": 1.0, "last": 9.0}


def test_an_issue_naming_a_slice_that_does_not_exist_escalates():
    """A batch is dispatched against its slice. One naming a slice absent
    from the manifest has nothing to dispatch to."""
    from mu_spec.graph import Entry, Graph
    from mu_spec.identifiers import parse
    from mu_spec.issues import Issue
    from mu_spec.reconcile import UNOWNED, route
    from mu_spec.storage import Manifest

    graph = Graph([Entry(id=parse("B-01"), title="b")])
    issue = Issue(
        id="iss-0001", project="m", target="B-01", target_slice="gone",
        raised_by=None, kind="additive", claim="something", round=1,
    )
    batches, escalations = route(Manifest(project="m", slices={}), graph, [issue])
    assert batches == []
    assert [e.reason for e in escalations] == [UNOWNED]


def test_the_owning_slice_is_projected_not_trusted_from_the_issue():
    """An issue raised before slicing recorded target_slice: None. After
    ratification its target belongs to a slice, but the stored field still
    said None -- so two issues against the SAME entry routed differently,
    one batched and one escalated as unowned. Membership lives in the
    manifest; a copy on the issue is a second statement of the same fact,
    and it goes stale the moment slicing runs.
    """
    from mu_spec.graph import Entry, Graph
    from mu_spec.identifiers import parse
    from mu_spec.issues import Issue
    from mu_spec.reconcile import route
    from mu_spec.storage import Manifest, Slice

    graph = Graph([Entry(id=parse("B-19"), title="b")])
    manifest = Manifest(
        project="m",
        slices={"accounts": Slice(name="accounts", members={parse("B-19")})},
    )
    stale = Issue(
        id="iss-0009", project="m", target="B-19", target_slice=None,
        raised_by=None, kind="additive", claim="raised before slicing", round=1,
    )
    fresh = Issue(
        id="iss-0011", project="m", target="B-19", target_slice="accounts",
        raised_by=None, kind="additive", claim="raised after", round=1,
    )
    batches, escalations = route(manifest, graph, [stale, fresh])
    assert escalations == []
    assert len(batches) == 1
    assert batches[0].slice == "accounts"
    assert {i.id for i in batches[0].issues} == {"iss-0009", "iss-0011"}


def test_an_issue_against_a_test_routes_to_its_spec_entrys_slice():
    """A test takes no slice: its column is the column of the spec entry it
    derives from. The router looked only at manifest membership, so every
    issue raised against a test -- the scenario a test unit is literally
    handed -- escalated as unowned, and a fix the pipeline could have
    dispatched waited on a human. DARK iss-0154 against T-94 was the first.
    It must route even once the test is superseded, because that is
    exactly what fixing it does.
    """
    from mu_spec.issues import Issue

    graph = Graph(
        [
            Entry(id=parse("S-02"), title="ledger"),
            Entry(id=parse("T-01"), title="old", derives_from=(parse("S-02"),)),
            Entry(
                id=parse("T-02"), title="new", derives_from=(parse("S-02"),),
                supersedes=parse("T-01"),
            ),
        ]
    )
    issue = Issue(
        id="iss-0001", project="m", target="T-01", target_slice=None,
        raised_by=None, kind="semantic", claim="names no example", round=1,
    )
    batches, escalations = route(_manifest(), graph, [issue])
    assert escalations == []
    assert [b.slice for b in batches] == ["payouts"]


# -- transitions -------------------------------------------------------------


@pytest.mark.parametrize(
    "path",
    [
        [RESOLVED],
        [REJECTED],
        [ESCALATED],
        [ESCALATED, RESOLVED],
        [ESCALATED, REJECTED],
    ],
)
def test_every_allowed_transition(tmp_path, path):
    log = _log(tmp_path)
    log.raise_issue(_body(), "listings", _clock)
    for status in path:
        log.close("iss-0001", status, "because", at=float(len(status)), by="x")
    assert log.get("iss-0001").status == path[-1]


@pytest.mark.parametrize(
    "path",
    [
        [RESOLVED, RESOLVED],
        [RESOLVED, REJECTED],
        [RESOLVED, ESCALATED],
        [REJECTED, RESOLVED],
        [REJECTED, REJECTED],
        [REJECTED, ESCALATED],
        [ESCALATED, ESCALATED],
        [OPEN],
        ["closed"],
    ],
)
def test_every_other_transition_is_refused(tmp_path, path):
    log = _log(tmp_path)
    log.raise_issue(_body(), "listings", _clock)
    for status in path[:-1]:
        log.close("iss-0001", status, "because")
    with pytest.raises(IssueError):
        log.close("iss-0001", path[-1], "because")


@pytest.mark.parametrize("note", ["", "   "])
def test_rejecting_needs_a_reason(tmp_path, note):
    log = _log(tmp_path)
    log.raise_issue(_body(), "listings", _clock)
    with pytest.raises(IssueError, match="reason"):
        log.close("iss-0001", REJECTED, note)
    assert log.get("iss-0001").status == OPEN


def test_each_transition_appends_a_line_with_at_and_by(tmp_path):
    log = _log(tmp_path)
    log.raise_issue(_body(), "listings", _clock)
    log.close("iss-0001", ESCALATED, "needs a human", at=1.0, by="router")
    log.close("iss-0001", RESOLVED, "ruled: fix it", ["S-09"], at=2.0, by="andrey")
    lines = [
        json.loads(l)
        for l in (tmp_path / "issues.jsonl").read_text().splitlines()
    ]
    assert [l["status"] for l in lines] == [OPEN, ESCALATED, RESOLVED]
    assert [(l["resolution"]["at"], l["resolution"]["by"]) for l in lines[1:]] == [
        (1.0, "router"),
        (2.0, "andrey"),
    ]


# -- MS-53: target_live / successor --------------------------------------------


def _served(tmp_path):
    from test_server import call, seed

    from mu_spec.storage import ProjectStore

    store = ProjectStore(tmp_path / "projects")
    prompts = tmp_path / "prompts"
    prompts.mkdir()
    (prompts / "default.md").write_text("x", encoding="utf-8")
    return store, prompts, seed(store, prompts), call


def test_issue_on_retired_target_shows_successor(tmp_path):
    """Report-only (IM-Q2 B): an issue whose target was superseded says so
    and names the lineage's live head; nothing is closed for it."""
    store, prompts, mid, call = _served(tmp_path)
    for target in ("B-01", "S-01"):
        call(store, prompts, "POST", "/projects/m/issues",
             {"target": target, "kind": "semantic", "claim": "x"})
    _, out = call(store, prompts, "POST", "/projects/m/amendments", {
        "in_response_to": "iss-0001",
        "entries": [{"layer": "B", "title": "search by keyword, ranked",
                     "derives_from": ["I-01"], "supersedes": "B-01"}]})
    assert out.get("created"), out
    new_b = out["created"][0]

    _, listed = call(store, prompts, "GET", "/projects/m/issues")
    rows = {i["target"]: i for i in listed["issues"]}
    assert (rows["B-01"]["target_live"], rows["B-01"]["successor"]) == (False, new_b)
    assert (rows["S-01"]["target_live"], rows["S-01"]["successor"]) == (True, None)
    assert rows["B-01"]["status"] == "open"

    _, rec = call(store, prompts, "GET", "/projects/m/reconcile")
    heads = {h["target"]: h for b in rec["batches"] for h in b["issues"]}
    assert heads["S-01"]["target_live"] is True
    assert "successor" in heads["S-01"]


# -- MS-55: retarget_issue -----------------------------------------------------


def _supersede_b01(store, prompts, call):
    call(store, prompts, "POST", "/projects/m/issues",
         {"target": "B-01", "kind": "semantic", "claim": "ranking"})
    _, out = call(store, prompts, "POST", "/projects/m/amendments", {
        "in_response_to": "iss-0001",
        "entries": [{"layer": "B", "title": "search by keyword, ranked",
                     "derives_from": ["I-01"], "supersedes": "B-01"}]})
    return out["created"][0]


def test_retarget_moves_to_live_head(tmp_path):
    """D13: no target param -- it moves only to the live head of the old
    target's lineage. The old target stays in the issue's history."""
    from mu_spec import lifecycle as lc
    from mu_spec.lifecycle import Lifecycle

    store, prompts, _, call = _served(tmp_path)
    _supersede_b01(store, prompts, call)
    call(store, prompts, "POST", "/projects/m/issues",
         {"target": "B-01", "kind": "additive", "claim": "also"})
    _, listed = call(store, prompts, "GET", "/projects/m/issues")
    head = {i["id"]: i for i in listed["issues"]}["iss-0002"]["successor"]

    status, out = call(store, prompts, "POST", "/projects/m/issues/iss-0002/retarget", {})
    assert status == 200, out
    assert (out["target"], out["target_live"], out["retargeted_from"]) == (head, True, "B-01")
    lines = [json.loads(l) for l in (store.issues_path()).read_text(encoding="utf-8").split("\n") if l]
    assert [l["target"] for l in lines if l["id"] == "iss-0002"] == ["B-01", head]
    (event,) = Lifecycle(store.events_path()).list(kind=lc.ISSUE_RETARGETED)
    assert event.refs == ("iss-0002", "B-01", head)


def test_retarget_live_target_refused(tmp_path):
    store, prompts, _, call = _served(tmp_path)
    call(store, prompts, "POST", "/projects/m/issues",
         {"target": "S-01", "kind": "additive", "claim": "x"})
    status, out = call(store, prompts, "POST", "/projects/m/issues/iss-0001/retarget", {})
    assert status == 400
    assert "live" in out["error"]


# -- MS-56: stale-target close by lineage --------------------------------------


def test_close_stale_target_with_lineage_produced(tmp_path):
    """D14, §4 item 14 default: report `lineage_ok`, never refuse."""
    store, prompts, _, call = _served(tmp_path)
    new_b = _supersede_b01(store, prompts, call)
    for claim in ("a", "b"):
        call(store, prompts, "POST", "/projects/m/issues",
             {"target": "B-01", "kind": "additive", "claim": claim})
    status, ok = call(store, prompts, "POST", "/projects/m/issues/iss-0002/close",
                      {"status": "resolved", "produced": [new_b]})
    assert (status, ok["lineage_ok"]) == (200, True)
    status, off = call(store, prompts, "POST", "/projects/m/issues/iss-0003/close",
                       {"status": "resolved", "produced": ["S-01"]})
    assert (status, off["lineage_ok"]) == (200, False)
    call(store, prompts, "POST", "/projects/m/issues",
         {"target": "S-01", "kind": "additive", "claim": "live"})
    _, live = call(store, prompts, "POST", "/projects/m/issues/iss-0004/close",
                   {"status": "resolved", "produced": []})
    assert "lineage_ok" not in live


# -- MS-52: raised_while -------------------------------------------------------


def test_round_from_raised_while(tmp_path):
    """A repair that raises an issue names the issue it was repairing; the
    round is computed from that, never counted by the caller (D28)."""
    log = _log(tmp_path)
    log.raise_issue(_body(), "listings", _clock)
    second = log.raise_issue(_body(raised_while="iss-0001"), "listings", _clock)
    third = log.raise_issue(_body(raised_while="iss-0002"), "listings", _clock)
    assert (second.round, third.round) == (2, 3)


def test_client_round_ignored_with_raised_while(tmp_path):
    log = _log(tmp_path)
    log.raise_issue(_body(), "listings", _clock)
    issue = log.raise_issue(_body(raised_while="iss-0001", round=7), "listings", _clock)
    assert issue.round == 2
    assert log.raise_issue(_body(round=2), "listings", _clock).round == 2


def test_raised_while_an_unknown_issue_is_refused(tmp_path):
    log = _log(tmp_path)
    with pytest.raises(IssueError, match="iss-0009"):
        log.raise_issue(_body(raised_while="iss-0009"), "listings", _clock)


# -- MS-51: deferred -----------------------------------------------------------


@pytest.mark.parametrize("then", [OPEN, RESOLVED, REJECTED])
def test_defer_and_reopen(tmp_path, then):
    """Deferred parks an issue out of the queue; it can come back (a reopen
    is close_issue(status=open)) or end. Open -> open stays refused."""
    log = _log(tmp_path)
    log.raise_issue(_body(), "listings", _clock)
    log.close("iss-0001", DEFERRED, "after the beta")
    assert log.get("iss-0001").status == DEFERRED
    log.close("iss-0001", then, "because")
    assert log.get("iss-0001").status == then
    if then == OPEN:
        with pytest.raises(IssueError):
            log.close("iss-0001", OPEN, "again")


def test_route_skips_deferred(tmp_path):
    log = _log(tmp_path)
    log.raise_issue(_body(claim="now"), "listings", _clock)
    log.raise_issue(_body(claim="later"), "listings", _clock)
    log.close("iss-0002", DEFERRED, "after the beta")
    batches, escalations = route(_manifest(), _graph(), log.list())
    assert [i.claim for b in batches for i in b.issues] == ["now"]
    assert escalations == []


def test_deferred_counted(tmp_path):
    """Deferring must never make an issue invisible (D18)."""
    from test_server import call, seed

    from mu_spec.storage import ProjectStore

    store = ProjectStore(tmp_path / "projects")
    prompts = tmp_path / "prompts"
    prompts.mkdir()
    (prompts / "default.md").write_text("x", encoding="utf-8")
    seed(store, prompts)
    for claim in ("a", "b", "c"):
        call(store, prompts, "POST", "/projects/m/issues",
             {"target": "S-01", "kind": "additive", "claim": claim})
    status, out = call(store, prompts, "POST", "/projects/m/issues/iss-0002/close",
                       {"status": "deferred"})
    assert status == 200, out
    _, listed = call(store, prompts, "GET", "/projects/m/issues?status=open")
    assert listed["deferred"] == 1
    _, rec = call(store, prompts, "GET", "/projects/m/reconcile")
    assert rec["deferred"] == 1
    assert sum(len(b["issues"]) for b in rec["batches"]) == 2
