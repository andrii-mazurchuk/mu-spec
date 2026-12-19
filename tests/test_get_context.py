"""get_context: the relation view (R-Q1, Q13, Q16, Q18, Q21, D7).

MS-12: selectors, detail levels, the overview, the batch read."""

from __future__ import annotations

from mu_spec.identifiers import parse
from test_server import _unsound, call, comply, prompts, seed, store  # noqa: F401  (fixtures)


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
    body = {"in_response_to": mid, "entries": [comply(e) for e in entries]}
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
    """The default is the author read (entry-size grilling Q8/Q9, 12-18)."""
    s2, s3, t1 = _column(store, prompts)
    out = ctx(store, prompts, "?ids=S-01")
    rel = out["relations"]
    assert set(rel) == {"parents", "dependencies", "importers", "tests", "children"}
    assert _levels(out["target"]) == {"S-01": "body"}
    assert _levels(rel["parents"]) == {"A-01": "body"}
    assert _levels(rel["importers"]) == {s2: "header"}
    assert _levels(rel["tests"]) == {t1: "header"}
    assert rel["children"] == [] and rel["dependencies"] == []
    # An A's children (its S entries) come at header.
    assert set(_levels(ctx(store, prompts, "?ids=A-01")["relations"]["children"]).values()) == {"header"}


def test_siblings_and_ancestors_opt_in(store, prompts):
    s2, s3, _ = _column(store, prompts)
    out = ctx(store, prompts, "?ids=S-01&relations=importers,siblings,ancestors")
    # s2 already came back as an importer; an entry appears once.
    assert _levels(out["relations"]["siblings"]) == {s3: "header"}
    assert _levels(out["relations"]["ancestors"]) == {"I-01": "title", "B-01": "title"}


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


def test_over_ceiling_steps_down_never_refuses(store, prompts, monkeypatch):
    """Andrey 12-18: a refusal is a failure. What does not fit steps down
    and `reduced` says how far."""
    from mu_spec import service

    s2, _, t1 = _column(store, prompts)
    monkeypatch.setattr(service, "CONTEXT_CEILING", 1_300)
    out = ctx(store, prompts, "?ids=S-01")
    assert len(service.json.dumps(out)) <= 1_300
    assert out["target"][0]["id"] == "S-01"
    red = out["reduced"]
    assert set(red) <= set(service.CONTEXT_RELATIONS) | {"target"}
    for name, step in red.items():
        assert service.CONTEXT_STEPS.index(step["given"]) > service.CONTEXT_STEPS.index(step["asked"])
        if step["given"] == "count":
            assert out["relations"][name] == [] and step["count"] >= 1


def test_target_over_ceiling_steps_down_with_get_entry_hint(store, prompts, monkeypatch):
    from mu_spec import service

    mid = seed(store, prompts)
    (big,) = _amend(store, prompts, mid, {"layer": "S", "title": "huge", "derives_from": ["A-01"],
                                          "body": "x" * 4900 + "\n```py\nY = 2\n```"})
    monkeypatch.setattr(service, "CONTEXT_CEILING", 3_000)
    out = ctx(store, prompts, f"?ids={big}&relations=")
    assert out["reduced"]["target"]["asked"] == "body"
    assert out["reduced"]["target"]["given"] == "interface"
    assert "get_entry" in out["reduced"]["target"]["hint"]
    assert out["target"][0]["interface"] == "```py\nY = 2\n```"


def test_no_reduced_block_when_it_fits(store, prompts):
    _column(store, prompts)
    assert "reduced" not in ctx(store, prompts, "?ids=S-01")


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


def test_worst_case_under_new_caps_fits_without_refusal(store, prompts):
    """Everything at the HARD caps (S and A body 5k, titles 160; MS-20) and
    a fan-in no rule bounds: 200 importers of one S, all in one slice. Every
    default read, and a raised one, fits under the ceiling."""
    from mu_spec import service

    mid = seed(store, prompts)
    title = "t" * 160
    (a2,) = _amend(store, prompts, mid, {"layer": "A", "title": title,
                                         "derives_from": ["B-01"], "body": "a" * 5_000})
    (hub,) = _amend(store, prompts, mid, {"layer": "S", "title": title, "derives_from": [a2],
                                          "body": "s" * 4_950 + "\n```py\nHUB = 1\n```"})
    fans = _amend(store, prompts, mid, *[
        {"layer": "S", "title": title, "derives_from": [a2], "depends_on": [hub],
         "body": "f" * 4_950 + f"\n```py\nF{n} = 1\n```"} for n in range(200)])
    for ident in [hub, fans[0], a2, "B-01", "I-01"]:
        for qs in ({"ids": ident}, {"ids": ident, "detail": "body,importers:body,siblings:body"}):
            out = service.get_context(store, None, "m", qs)
            assert len(service.json.dumps(out)) <= service.CONTEXT_CEILING, (ident, qs)
    assert service.get_context(store, None, "m", {"ids": hub})["reduced"]["importers"]["count"] == 200


def test_importer_row_says_what_it_uses(store, prompts):
    """MS-22, grilling Q9: an importer row is a header plus the target's
    names that importer imports."""
    mid = seed(store, prompts)
    (prod,) = _amend(store, prompts, mid, {"layer": "S", "title": "producer", "derives_from": ["A-01"],
                                           "body": "```py\nclass Index: ...\nLIMIT = 1\n```"})
    (user,) = _amend(store, prompts, mid, {"layer": "S", "title": "user", "derives_from": ["A-01"],
                                           "depends_on": [prod],
                                           "body": "Imports: Index\n\n```py\nY = 1\n```"})
    (row,) = ctx(store, prompts, f"?ids={prod}&relations=importers")["relations"]["importers"]
    assert row["id"] == user and row["uses"] == ["Index"]


def test_diff_direct_hop_only(store, prompts):
    """MS-39 (C-Q3, D1): a stranded target carries what changed in the
    retired entry it hangs from -- the direct hop to its successor -- as
    word hunks; an entry merely outdated below it gets only the marker."""
    mid = seed(store, prompts)
    (t1,) = _amend(store, prompts, mid, {"layer": "T", "title": "judges S-01", "derives_from": ["S-01"]})
    old_a = store.load_graph("m").get(parse("A-01")).body
    (a2,) = _amend(store, prompts, mid, {"layer": "A", "title": "index", "derives_from": ["B-01"],
                                         "supersedes": "A-01", "body": old_a + " Now sharded."})
    (row,) = ctx(store, prompts, "?ids=S-01&detail=header&relations=")["target"]
    (hop,) = row["upstream_changed"]
    assert hop["old_id"] == "A-01" and hop["new_id"] == a2
    assert hop["hunks"] == [{"old": "", "new": "Now sharded."}]
    # T-01 hangs from S-01, which is live: T-01 is outdated, not stranded.
    deep = ctx(store, prompts, f"?ids={t1}&detail=header&relations=")["target"][0]
    assert "upstream_changed" not in deep
    assert deep["outdated"] == "root S-01, via S-01"


# -- MS-14: optional relations and marks ---------------------------------------


def test_tests_rows_say_what_they_judge_and_whether_implemented(store, prompts):
    """`scenarios` (R-Q14) is the tests relation with two fields, not a
    second copy of it."""
    _, _, t1 = _column(store, prompts)
    (row,) = ctx(store, prompts, "?ids=S-01&relations=tests")["relations"]["tests"]
    assert row["id"] == t1 and row["judges"] == "S-01" and row["implemented"] is False


def test_untested_relation(store, prompts):
    s2, s3, _ = _column(store, prompts)
    out = ctx(store, prompts, f"?ids=S-01,{s2},{s3}&relations=untested")
    assert [r["id"] for r in out["relations"]["untested"]] == [s2, s3]


def test_open_issues_relation(store, prompts):
    _column(store, prompts)
    call(store, prompts, "POST", "/projects/m/issues",
         {"target": "S-01", "kind": "additive", "claim": "c", "raised_by": "x"})
    call(store, prompts, "POST", "/projects/m/issues",
         {"target": "B-01", "kind": "additive", "claim": "elsewhere", "raised_by": "x"})
    rows = ctx(store, prompts, "?ids=S-01&relations=open_issues")["relations"]["open_issues"]
    assert [(r["id"], r["target"]) for r in rows] == [("iss-0001", "S-01")]
    assert "open_issues" not in ctx(store, prompts, "?ids=S-01")["relations"]  # opt-in


def test_serves_and_comments_match_review_layer(store, prompts):
    """D21: review_layer's read is parents at title (serves) plus comments."""
    from test_server import legacy

    seed(store, prompts)
    legacy(store, prompts, "comment", "why an index?", targets=["A-01"])
    out = ctx(store, prompts, "?ids=A-01&relations=parents,comments&detail=header,parents:title")
    _, review = call(store, prompts, "GET", "/projects/m/review?layer=A")
    (row,) = review["entries"]
    assert [p["id"] for p in out["relations"]["parents"]] == [
        d["id"] for d in row["derives_from_titles"]]
    assert [p["title"] for p in out["relations"]["parents"]] == [
        d["title"] for d in row["derives_from_titles"]]
    assert out["relations"]["comments"] == row["comments"]


def test_outdated_marker_line(store, prompts):
    mid = seed(store, prompts)
    (s2,) = _amend(store, prompts, mid, {"layer": "S", "title": "uses S-01",
                                         "derives_from": ["A-01"], "depends_on": ["S-01"]})
    (a2,) = _amend(store, prompts, mid, {"layer": "A", "title": "index v2",
                                         "derives_from": ["B-01"], "supersedes": "A-01"})
    out = ctx(store, prompts, f"?ids=S-01,{s2}&detail=header&relations=")
    marks = {r["id"]: (r.get("stranded_by"), r.get("outdated")) for r in out["target"]}
    # Both derive from the retired A-01, so both are stranded; neither is
    # merely outdated.
    assert marks["S-01"] == ({"A-01": a2}, None)
    # A fresh S under the live head, importing a stranded one, is outdated.
    (s3,) = _amend(store, prompts, mid, {"layer": "S", "title": "late",
                                         "derives_from": [a2], "depends_on": ["S-01"]})
    (row,) = ctx(store, prompts, f"?ids={s3}&detail=header&relations=")["target"]
    assert row["outdated"] == "root S-01, via S-01"
    assert "stranded_by" not in row
    plain = ctx(store, prompts, "?ids=B-01&detail=header&relations=")["target"][0]
    assert "outdated" not in plain and "stranded_by" not in plain
