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
    for qs in ("?detail=all&ids=S-01", "?layer=Q", "?slice=nope",
               "?ids=S-01&relations=cousins", "?ids=S-01&detail=parents:all"):
        status, _ = call(store, prompts, "GET", f"/projects/m/context{qs}")
        assert status == 400, qs


# -- MS-13: relations, default detail, ceiling ---------------------------------


def _amend(store, prompts, mid, *entries):
    body = {"in_response_to": mid, "entries": list(entries)}
    if entries[0]["layer"] != "T":  # a test takes its spec's column
        body["slice"] = "listings"
    status, out = call(store, prompts, "POST", "/projects/m/amendments", body)
    assert status == 200, out
    return out["created"]


def _column(store, prompts):
    """seed's I-01 > B-01 > A-01 > S-01, plus S-02 importing S-01 and a
    sibling S-03, and T-01 judging S-01."""
    mid = seed(store, prompts)
    (s2,) = _amend(store, prompts, mid, {"layer": "S", "title": "uses S-01",
                                         "derives_from": ["A-01"], "depends_on": ["S-01"]})
    (s3,) = _amend(store, prompts, mid, {"layer": "S", "title": "a sibling",
                                         "derives_from": ["A-01"]})
    (t1,) = _amend(store, prompts, mid, {"layer": "T", "title": "judges S-01",
                                         "derives_from": ["S-01"]})
    return s2, s3, t1


def _levels(rows):
    def level(r):
        if "body" in r:
            return "body"
        if "interface" in r:
            return "interface"
        if "signature" in r:
            return "signature"
        return "header" if "derives_from" in r else "title"
    return {r["id"]: level(r) for r in rows}


def test_default_detail_map(store, prompts):
    s2, s3, t1 = _column(store, prompts)
    out = ctx(store, prompts, "?ids=S-01")
    rel = out["relations"]
    assert _levels(out["target"]) == {"S-01": "body"}
    assert _levels(rel["parents"]) == {"A-01": "body"}
    assert _levels(rel["ancestors"]) == {"I-01": "title", "B-01": "title"}
    # Andrey 12-18 (option b): S neighbours at signature, not whole fences.
    assert _levels(rel["importers"]) == {s2: "signature"}
    assert _levels(rel["tests"]) == {t1: "header"}
    assert rel["children"] == [] and rel["dependencies"] == []


def test_siblings_header_by_default(store, prompts):
    s2, s3, _ = _column(store, prompts)
    sib = ctx(store, prompts, "?ids=S-01")["relations"]["siblings"]
    # s2 already came back as an importer; an entry appears once.
    assert _levels(sib) == {s3: "header"}


def test_detail_override(store, prompts):
    s2, _, _ = _column(store, prompts)
    out = ctx(store, prompts, "?ids=S-01&detail=header,importers:body,ancestors:header"
                              "&relations=importers,ancestors")
    assert _levels(out["target"]) == {"S-01": "header"}
    assert _levels(out["relations"]["importers"]) == {s2: "body"}
    assert set(_levels(out["relations"]["ancestors"]).values()) == {"header"}
    assert set(out["relations"]) == {"importers", "ancestors"}


def test_retired_parent_reads_as_its_live_head(store, prompts):
    mid = seed(store, prompts)
    (a2,) = _amend(store, prompts, mid, {"layer": "A", "title": "index v2",
                                         "derives_from": ["B-01"], "supersedes": "A-01"})
    (parent,) = ctx(store, prompts, "?ids=S-01&relations=parents")["relations"]["parents"]
    assert parent["id"] == a2 and parent["edge_points_at"] == "A-01"


def test_ceiling_refusal_names_selector(store, prompts, monkeypatch):
    from mu_spec import service

    _column(store, prompts)
    monkeypatch.setattr(service, "CONTEXT_CEILING", 300)
    status, out = call(store, prompts, "GET", "/projects/m/context?ids=S-01")
    assert status == 400
    assert "ceiling" in out["error"] and "detail=" in out["error"]
    assert "parents" in out["error"]  # the per-relation counts


def test_every_default_reply_under_ceiling_on_fixture(store, prompts):
    """A large synthetic column: 4 A, 40 S with ~1.5k bodies and import
    chains, 80 T. Every single-id default read must fit under the ceiling."""
    from mu_spec import service

    mid = seed(store, prompts)
    prose = "The contract holds under load and names every case. " * 30
    a_ids = _amend(store, prompts, mid, *[
        {"layer": "A", "title": f"decision {n}", "derives_from": ["B-01"], "body": prose}
        for n in range(4)])
    s_ids: list[str] = []
    for n in range(40):
        deps = s_ids[-3:]
        (sid,) = _amend(store, prompts, mid, {
            "layer": "S", "title": f"contract {n}", "derives_from": [a_ids[n % 4]],
            "depends_on": deps, "body": prose + "\n```python\nX = 1\n```"})
        s_ids.append(sid)
    _amend(store, prompts, mid, *[
        {"layer": "T", "title": f"judges {s}", "derives_from": [s], "body": prose[:400]}
        for s in s_ids for _ in range(2)])
    for entry in store.load_graph("m").entries():
        out = service.get_context(store, None, "m", {"ids": str(entry.id)})
        assert len(service.json.dumps(out)) <= service.CONTEXT_CEILING, entry.id
