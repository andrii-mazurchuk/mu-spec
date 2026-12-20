"""MS-92: a carved fork -- one slice's corpus cut down to the layers a cheap
test run starts from, so the pipeline re-derives the rest (PU 6bf4c498, T2).

`carve: {slice, through}` keeps every layer above `through` whole, that slice's
entries at `through`, and nothing below; only that slice stays on the manifest
(so the waves name it alone) and no module carries over. A carve whose result
would be unsound -- an edge into what was dropped -- is refused and creates
nothing."""

from __future__ import annotations

import pytest

from mu_spec.storage import ProjectStore
from test_server import call, post, register_slice, seed


@pytest.fixture()
def store(tmp_path):
    return ProjectStore(tmp_path / "projects")


@pytest.fixture()
def prompts(tmp_path):
    d = tmp_path / "prompts"
    d.mkdir()
    (d / "default.md").write_text("# mu-spec\n", encoding="utf-8")
    return d


def _two_slices(store, prompts):
    """listings: I-01, B-01, A-01, S-01 (+ T-01). billing: B-02, A-02 (A-02 depends on A-01)."""
    mid = seed(store, prompts)
    call(store, prompts, "POST", "/projects/m/amendments", {
        "in_response_to": mid, "entries": [{"layer": "T", "title": "found", "purpose": "p",
                                            "body": "observe", "derives_from": ["S-01"]}]})
    call(store, prompts, "POST", "/projects/m/modules", {"path": "search/index.py", "implements": ["S-01"]})
    register_slice(store, "billing")
    for layer, title, parent, deps in (("B", "A buyer pays", "I-01", []),
                                       ("A", "Payments use the index", "B-02", ["A-01"])):
        status, out = call(store, prompts, "POST", "/projects/m/amendments", {
            "in_response_to": mid, "slice": "billing",
            "entries": [{"layer": layer, "title": title, "body": f"body for {title}",
                         "derives_from": [parent], "depends_on": deps}]})
        assert status == 200 and out["admitted"], out
    return mid


def carve(store, prompts, slice_, through="A", name="m-carve"):
    _, msg = post(store, prompts, "initiate", "a carve", project=name)
    return call(store, prompts, "POST", "/projects/m/fork",
                {"name": name, "in_response_to": msg["message_id"],
                 "carve": {"slice": slice_, "through": through}})


def ids(store, project):
    return sorted(str(e.id) for e in store.load_all(project))


def test_a_carve_keeps_upper_layers_whole_and_one_slices_cut_layer(store, prompts):
    _two_slices(store, prompts)
    before = ids(store, "m")
    status, out = carve(store, prompts, "listings")
    assert status == 201, out
    assert ids(store, "m-carve") == ["A-01", "B-01", "B-02", "I-01"]
    manifest = store.load_manifest("m-carve")
    assert sorted(manifest.slices) == ["listings"] and manifest.modules == {}
    assert out["carve"] == {"slice": "listings", "through": "A", "dropped": 3}
    assert ids(store, "m") == before, "the source is never touched"
    _, gates = call(store, prompts, "GET", "/projects/m-carve/gates?summary=true")
    assert gates["sound"] is True
    _, waves = call(store, prompts, "GET", "/projects/m-carve/waves")
    assert [w["slices"] for w in waves["waves"]] == [["listings"]]


def test_a_carve_through_behaviour_keeps_no_architecture(store, prompts):
    _two_slices(store, prompts)
    status, _ = carve(store, prompts, "listings", through="B")
    assert status == 201
    assert ids(store, "m-carve") == ["B-01", "I-01"]


def test_a_carve_with_an_edge_into_a_dropped_slice_is_refused_and_creates_nothing(store, prompts):
    _two_slices(store, prompts)
    status, out = carve(store, prompts, "billing")
    assert status == 409, out
    assert "A-01" in str(out)
    assert "m-carve" not in store.list_projects()


@pytest.mark.parametrize("bad", [{"slice": "nowhere"}, {"slice": "listings", "through": "S"},
                                 {"slice": "listings", "through": "I"}, "listings"])
def test_a_malformed_carve_is_a_400(store, prompts, bad):
    _two_slices(store, prompts)
    _, msg = post(store, prompts, "initiate", "a carve", project="m-carve")
    status, _ = call(store, prompts, "POST", "/projects/m/fork",
                     {"name": "m-carve", "in_response_to": msg["message_id"], "carve": bad})
    assert status == 400
    assert "m-carve" not in store.list_projects()
