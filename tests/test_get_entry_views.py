"""MS-11: get_entry views (R-Q15), the retired stub (R-Q3), and the rendered,
outdated and stranded_by fields (E-Q12, R-Q9)."""

from __future__ import annotations

from mu_spec.body import interface_text
from mu_spec.identifiers import parse
from mu_spec.service import _header
from test_server import call, prompts, seed, store  # noqa: F401  (fixtures)

FENCE = "```ts\nexport const LIMIT = 600;\n```"
S_BODY = f"Imports: S-01 X\n\nProse.\n\n{FENCE}"  # seed's S-01 defines X


def amend(store, prompts, mid, entry):
    status, out = call(store, prompts, "POST", "/projects/m/amendments",
                       {"in_response_to": mid, "entries": [entry], "slice": "listings"})
    assert status == 200, out
    return out


def get(store, prompts, path):
    return call(store, prompts, "GET", f"/projects/m/entries/{path}")


def test_default_unchanged(store, prompts):
    seed(store, prompts)
    status, view = get(store, prompts, "S-01")
    assert status == 200
    old = {"id", "layer", "title", "derives_from", "depends_on", "body",
           "superseded_by", "children"}
    assert old <= set(view)
    assert view["rendered"] == {"imports": [], "modules": []}
    assert view["outdated"] is None and view["stranded_by"] is None


def test_view_header_matches_header_shape(store, prompts):
    seed(store, prompts)
    _, view = get(store, prompts, "S-01?view=header")
    graph, manifest = store.load_graph("m"), store.load_manifest("m")
    expected = _header(graph.get(parse("S-01")), graph, manifest)
    assert {k: view[k] for k in expected} == expected
    assert "body" not in view and "children" not in view
    assert expected["layer"] == "spec"  # the same layer naming as every reply


def test_view_interface_uses_interface_text(store, prompts):
    mid = seed(store, prompts)
    out = amend(store, prompts, mid, {"layer": "S", "title": "limits",
                                      "derives_from": ["A-01"], "depends_on": ["S-01"],
                                      "body": S_BODY})
    (sid,) = out["created"]
    _, view = get(store, prompts, f"{sid}?view=interface")
    assert view["interface"] == interface_text(S_BODY, "S")
    assert "body" not in view


def test_retired_stub_when_history_false(store, prompts):
    mid = seed(store, prompts)
    out = amend(store, prompts, mid, {"layer": "A", "title": "index v2",
                                      "derives_from": ["B-01"], "supersedes": "A-01"})
    (aid,) = out["created"]
    _, stub = get(store, prompts, "A-01?history=false")
    assert stub == {"id": "A-01", "title": "Search runs through an index",
                    "superseded_by": aid, "live_head": aid, "stub": True}
    # history defaults to true until MS-83: the old body is still served.
    _, full = get(store, prompts, "A-01")
    assert "body" in full and full["superseded_by"] == aid
    # The spec under the retired entry now says why it is out of date.
    _, s = get(store, prompts, "S-01")
    assert s["stranded_by"] == {"A-01": aid}


def test_bad_view_is_a_400(store, prompts):
    seed(store, prompts)
    status, _ = get(store, prompts, "S-01?view=everything")
    assert status == 400
