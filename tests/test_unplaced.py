"""Andrey 2026-12-24: an entry that landed in no slice is REPORTED (`unplaced`),
never refused -- new functionality may yet bring new slices -- and
`place_entries` puts it into an existing slice without renumbering anything."""

from __future__ import annotations

from mu_spec import service
from mu_spec.graph import Entry, Graph
from mu_spec.identifiers import parse
from mu_spec.slice_gates import UNPLACED, unplaced
from mu_spec.storage import Manifest, Slice

from test_server import call, comply, prompts, register_slice, seed, store  # noqa: F401


def _e(ident, derives="", depends_on=""):
    return Entry(
        id=parse(ident),
        derives_from=tuple(parse(d) for d in derives.split()),
        depends_on=tuple(parse(d) for d in depends_on.split()),
        title=ident,
        body="",
    )


def _graph():
    return Graph([_e("I-01"), _e("B-01", "I-01"), _e("B-02", "I-01"),
                  _e("A-01", "B-01"), _e("S-01", "A-01"), _e("T-01", "S-01")])


def _manifest(**slices):
    return Manifest(project="m", slices={
        n: Slice(name=n, members={parse(i) for i in ids.split()}) for n, ids in slices.items()})


# -- the finding --------------------------------------------------------------


def test_a_b_in_no_slice_is_reported_once_the_project_has_slices():
    found = unplaced(_manifest(a="B-01 A-01 S-01"), _graph())
    assert [(f.kind, str(f.id)) for f in found] == [(UNPLACED, "B-02")]
    assert "place_entries" in found[0].detail


def test_nothing_is_unplaced_before_any_slice_exists():
    assert unplaced(_manifest(), _graph()) == []


def test_intent_and_test_entries_are_never_unplaced():
    found = unplaced(_manifest(a="B-01 B-02 A-01 S-01"), _graph())
    assert found == []  # I-01 and T-01 sit in no slice by design


def test_unplaced_reports_through_the_gate_report_and_never_blocks():
    report = service._gate_report(_graph(), _manifest(a="B-01 A-01 S-01"))
    assert [f["id"] for f in report["findings"] if f["kind"] == UNPLACED] == ["B-02"]
    assert report["sound"] is True
    assert UNPLACED not in service._BLOCKING


# -- place_entries ------------------------------------------------------------


def _unplaced_b(store, prompts, mid):
    """A new behaviour written with no slice named lands in no slice."""
    _, payload = call(store, prompts, "POST", "/projects/m/amendments", {
        "in_response_to": mid,
        "entries": [{"layer": "B", "title": "A seller can delist", "body": "b",
                     "derives_from": ["I-01"]}]})
    return payload["created"][0]


def test_place_puts_an_unplaced_entry_into_an_existing_slice(store, prompts):
    mid = seed(store, prompts)
    b2 = _unplaced_b(store, prompts, mid)
    _, gates = call(store, prompts, "GET", "/projects/m/gates")
    assert any(f["kind"] == UNPLACED and f["id"] == b2 for f in gates["findings"])

    status, payload = call(store, prompts, "POST", "/projects/m/slices/listings/place",
                           {"entries": [b2], "note": "landed unsliced"})
    assert status == 200, payload
    assert payload["placed"] is True
    assert store.load_manifest("m").slice_of(parse(b2)) == "listings"
    # Nothing renumbered or superseded: the id is the one it was born with.
    assert parse(b2) in store.load_graph("m")
    _, gates = call(store, prompts, "GET", "/projects/m/gates")
    assert not any(f["kind"] == UNPLACED for f in gates["findings"])


def test_place_refuses_an_owned_entry(store, prompts):
    seed(store, prompts)
    register_slice(store, "other")
    status, payload = call(store, prompts, "POST", "/projects/m/slices/other/place",
                           {"entries": ["B-01"]})
    assert status == 400 and "listings" in payload["error"]


def test_place_refuses_intent_and_test_entries(store, prompts):
    seed(store, prompts)
    status, payload = call(store, prompts, "POST", "/projects/m/slices/listings/place",
                           {"entries": ["I-01"]})
    assert status == 400


def test_place_refuses_an_unknown_slice_and_an_unknown_entry(store, prompts):
    mid = seed(store, prompts)
    b2 = _unplaced_b(store, prompts, mid)
    status, _ = call(store, prompts, "POST", "/projects/m/slices/nope/place", {"entries": [b2]})
    assert status == 400
    status, _ = call(store, prompts, "POST", "/projects/m/slices/listings/place",
                     {"entries": ["B-99"]})
    assert status == 400


def test_place_refuses_a_retired_entry(store, prompts):
    mid = seed(store, prompts)
    b2 = _unplaced_b(store, prompts, mid)
    call(store, prompts, "POST", "/projects/m/amendments", {
        "in_response_to": mid,
        "entries": [{"layer": "B", "title": "A seller can delist a listing", "body": "b",
                     "derives_from": ["I-01"], "supersedes": b2}]})
    assert parse(b2) not in store.load_graph("m")
    status, _ = call(store, prompts, "POST", "/projects/m/slices/listings/place",
                     {"entries": [b2]})
    assert status == 400


def test_place_refuses_a_placement_that_would_close_a_slice_cycle(store, prompts):
    mid = seed(store, prompts)  # B-01 in listings
    register_slice(store, "payouts")
    _, p = call(store, prompts, "POST", "/projects/m/amendments", {
        "slice": "payouts", "in_response_to": mid,
        "entries": [comply({"layer": "B", "title": "Payouts follow search", "body": "b",
                            "derives_from": ["I-01"], "depends_on": ["B-01"]})]})
    b_pay = p["created"][0]  # payouts -> listings
    _, p = call(store, prompts, "POST", "/projects/m/amendments", {
        "in_response_to": mid,
        "entries": [{"layer": "B", "title": "Search shows payouts", "body": "b",
                     "derives_from": ["I-01"], "depends_on": [b_pay]}]})
    loose = p["created"][0]
    status, payload = call(store, prompts, "POST", "/projects/m/slices/listings/place",
                           {"entries": [loose]})  # listings -> payouts: a cycle
    assert status == 409 and payload["placed"] is False
    assert payload["slice_findings"]
    assert store.load_manifest("m").slice_of(parse(loose)) is None


def test_place_entries_is_a_declared_tool(store, prompts):
    _, payload = call(store, prompts, "GET", "/tools")
    tool = next(t for t in payload["tools"] if t["name"] == "place_entries")
    assert tool["method"] == "POST" and tool["path"] == "/projects/{project}/slices/{slice}/place"
