"""Two ways a request could break append-only, reported by the spec session
from reading the code (11-28)."""

from __future__ import annotations

import pytest

from mu_spec import service
from mu_spec.graph import Entry
from mu_spec.identifiers import parse
from mu_spec.service import ServiceError
from mu_spec.storage import ProjectStore

from test_server import call, prompts, seed, store  # noqa: F401


def _sliced(tmp_path):
    s = ProjectStore(tmp_path / "p")
    s.create_project("m")
    s.append("m", [Entry(id=parse(f"B-0{i}"), title=f"b{i}") for i in (1, 2)])
    service.propose(s, "m", {"proposal": {"x": ["B-01", "B-02"]}})
    service.ratify(s, "m", {})
    return s


def test_ratifying_over_an_existing_slice_is_refused(tmp_path):
    """Re-ratifying moved membership without moving entries, so a later split
    held an entry twice (the project stopped loading) or dropped it from disk."""
    s = _sliced(tmp_path)
    with pytest.raises(ServiceError, match="already"):
        service.propose(s, "m", {"proposal": {"x": ["B-01"], "z": ["B-02"]}})
        service.ratify(s, "m", {})
    assert {str(i) for i in s.load_manifest("m").slices["x"].members} == {"B-01", "B-02"}


def test_ratifying_an_entry_another_slice_owns_is_refused(tmp_path):
    s = _sliced(tmp_path)
    s.append("m", [Entry(id=parse("B-03"), title="b3")])
    with pytest.raises(ServiceError, match="exactly one slice"):
        service.propose(s, "m", {"proposal": {"y": ["B-02", "B-03"]}})
        service.ratify(s, "m", {})


def test_a_new_slice_for_unowned_entries_still_ratifies(tmp_path):
    s = _sliced(tmp_path)
    s.append("m", [Entry(id=parse("B-03"), title="b3")])
    service.propose(s, "m", {"proposal": {"y": ["B-03"]}})
    assert service.ratify(s, "m", {})["ratified"] is True


def test_a_lone_surrogate_is_refused_at_the_door_and_nothing_is_lost(store, prompts):
    seed(store, prompts)
    before = sorted(str(e.id) for e in store.load_all("m"))
    status, body = call(store, prompts, "POST", "/projects/m/amendments", {
        "in_response_to": "msg-0001", "slice": "listings",
        "entries": [{"layer": "S", "derives_from": ["A-01"], "title": "\ud800"}],
    })
    assert status == 400 and "lone surrogate" in body["error"]
    assert sorted(str(e.id) for e in store.load_all("m")) == before
