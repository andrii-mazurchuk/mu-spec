"""get_context: the relation view (R-Q1, Q13, Q16, Q18, Q21, D7).

MS-12: selectors, detail levels, the overview, the batch read."""

from __future__ import annotations

from test_server import _unsound, call, prompts, seed, store  # noqa: F401  (fixtures)


def ctx(store, prompts, qs=""):
    status, out = call(store, prompts, "GET", f"/projects/m/context{qs}")
    assert status == 200, out
    return out


# -- MS-12 ---------------------------------------------------------------------


def test_overview_no_selector(store, prompts):
    seed(store, prompts)
    out = ctx(store, prompts)
    assert out["overview"]["layers"] == {"intent": 1, "behaviour": 1,
                                         "architecture": 1, "spec": 1}
    assert out["overview"]["slices"] == {"listings": 3}
    assert out["overview"]["sound"] is True
    assert out["overview"]["stranded"] == 0
    assert out["overview"]["open_issues"] == 0
    assert "ids=" in out["hint"] and "slice=" in out["hint"]
    assert "target" not in out


def test_slice_layer_header_rows(store, prompts):
    seed(store, prompts)
    out = ctx(store, prompts, "?slice=listings&layer=S&detail=header")
    assert [r["id"] for r in out["target"]] == ["S-01"]
    row = out["target"][0]
    assert row["slice"] == "listings" and row["layer"] == "spec"
    assert "body" not in row and "interface" not in row
    layer_only = ctx(store, prompts, "?layer=B&detail=header")
    assert [r["id"] for r in layer_only["target"]] == ["B-01"]


def test_batch_empty_radius(store, prompts):
    seed(store, prompts)
    out = ctx(store, prompts, "?ids=I-01,S-01,X-9&relations=")
    assert [r["id"] for r in out["target"]] == ["I-01", "S-01"]
    assert all("body" in r for r in out["target"])  # target default: body
    assert out["relations"] == {}
    assert out["missing"] == ["X-9"]


def test_interface_detail(store, prompts):
    seed(store, prompts)
    (row,) = ctx(store, prompts, "?ids=S-01&detail=interface")["target"]
    assert "interface" in row and "body" not in row


def test_retired_in_batch_gives_live_head(store, prompts):
    mid = seed(store, prompts)
    _, out = call(store, prompts, "POST", "/projects/m/amendments",
                  {"in_response_to": mid, "slice": "listings", "entries": [
                      {"layer": "A", "title": "index v2", "derives_from": ["B-01"],
                       "supersedes": "A-01"}]})
    (head,) = out["created"]
    stub, live = ctx(store, prompts, "?ids=A-01&detail=header")["target"]
    assert stub == {"id": "A-01", "title": "Search runs through an index",
                    "superseded_by": head, "live_head": head, "stub": True}
    assert live["id"] == head and live["requested_as"] == "A-01"


def test_serves_unsound_graph(store, prompts):
    mid = seed(store, prompts)
    _unsound(store, prompts, mid)
    assert ctx(store, prompts)["overview"]["sound"] is False
    assert ctx(store, prompts, "?ids=A-01")["target"][0]["id"] == "A-01"


def test_bad_selector_values_are_400(store, prompts):
    seed(store, prompts)
    for qs in ("?detail=all&ids=S-01", "?layer=Q", "?slice=nope"):
        status, _ = call(store, prompts, "GET", f"/projects/m/context{qs}")
        assert status == 400, qs
