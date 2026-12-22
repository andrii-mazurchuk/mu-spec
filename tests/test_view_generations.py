"""The spec view's authored store (docs/SPEC_VIEW_CONTRACT.md §2-4): requests,
shape-checked generations, pages as of N, stale marks, the read mark."""

from __future__ import annotations

from test_server import body_for, call, prompts, seed, store  # noqa: F401  (fixtures)

INTENT = {"headline": "A marketplace where buyers find sellers",
          "body": ["Buyers search listings and find a seller."], "cites": ["I-01", "B-01"]}
SLICE = {"responsibility": {"body": ["Search runs through one index."], "cites": ["A-01"]},
         "data_flow": {"nodes": [{"label": "query"}, {"label": "index"}],
                       "edges": [{"label": "looked up"}], "cites": ["S-01"]},
         "rules": [{"name": "Empty query", "says": "Returns nothing", "cites": ["S-01"]}]}


def request(store, prompts):
    status, out = call(store, prompts, "POST", "/projects/m/view/requests", {"kind": "regenerate"})
    assert status == 201, out
    return out["id"]


def submit(store, prompts, slots, rid=None, covered=("listings",)):
    rid = rid or request(store, prompts)
    return call(store, prompts, "POST", "/projects/m/view/generations",
                {"in_response_to": rid, "covered": list(covered), "slots": slots})


def test_a_second_regenerate_returns_the_pending_one(store, prompts):
    seed(store, prompts)
    first = request(store, prompts)
    _, again = call(store, prompts, "POST", "/projects/m/view/requests", {"kind": "regenerate"})
    assert again["id"] == first and again["replayed"] is True
    _, ov = call(store, prompts, "GET", "/projects/m/view/overview")
    assert ov["pending"] == {"regenerate": first}
    _, listed = call(store, prompts, "GET", "/projects/m/view/requests?status=pending")
    assert [r["id"] for r in listed["requests"]] == [first]


def test_a_generation_is_stored_and_resolves_its_request(store, prompts):
    seed(store, prompts)
    status, out = submit(store, prompts, {"intent": INTENT, "slice:listings": SLICE,
                                          "slice_index": {"order": ["listings"], "lines": {
                                              "listings": {"text": "Finds sellers.", "cites": ["B-01"]}}}})
    assert status == 201, out
    assert out["n"] == 1 and out["resolved"].startswith("vr-")
    _, ov = call(store, prompts, "GET", "/projects/m/view/overview")
    assert ov["pending"] == {"regenerate": None}
    assert ov["intent"]["headline"] == INTENT["headline"] and ov["intent"]["stale"] == []
    s = ov["slices"][0]
    assert s["line"] == "Finds sellers."
    assert s["explained"] == {"data_flow": True, "info_flow": False, "gates": False}
    assert ov["generation"]["n"] == 1 and ov["unread"]["generations"] == 1


def test_only_moved_slots_are_sent_and_pages_resolve_per_slot(store, prompts):
    seed(store, prompts)
    submit(store, prompts, {"intent": INTENT, "slice:listings": SLICE})
    new_intent = {**INTENT, "headline": "Buyers find sellers fast"}
    submit(store, prompts, {"intent": new_intent,
                            "changes": [{"area": "project", "text": "The headline is sharper.",
                                         "cites": ["I-01"]}]})
    _, now = call(store, prompts, "GET", "/projects/m/view/pages")
    assert now["as_of"] == 2
    assert now["slots"]["intent"]["value"]["headline"] == "Buyers find sellers fast"
    assert now["slots"]["slice:listings"]["n"] == 1
    _, then = call(store, prompts, "GET", "/projects/m/view/pages?as_of=1")
    assert then["slots"]["intent"]["value"]["headline"] == INTENT["headline"]
    assert "changes" not in then["slots"]


def test_the_first_generation_has_no_changes(store, prompts):
    seed(store, prompts)
    status, out = submit(store, prompts, {"changes": [
        {"area": "project", "text": "x", "cites": ["I-01"]}]})
    assert status == 400 and "everything is new" in out["error"]


def test_checks_refuse_definitional_breaks(store, prompts):
    seed(store, prompts)
    cases = [
        ({"nonsense": {}}, "unknown slot"),
        ({"slice:nowhere": SLICE}, "not a slice"),
        ({"intent": {**INTENT, "cites": []}}, "at least one cite"),
        ({"intent": {**INTENT, "cites": ["B-99"]}}, "does not exist"),
        ({"intent": {**INTENT, "headline": "h" * 121}}, "over the cap"),
        ({"intent": {**INTENT, "body": ["See S-01 for how."]}}, "reading text"),
        ({"intent": {**INTENT, "extra": 1}}, "unknown field"),
        ({"slice:listings": {**SLICE, "data_flow": {**SLICE["data_flow"], "edges": []}}}, "chain"),
        ({"topic:t1": {"blocks": []}}, "not in 'topics'"),
    ]
    for slots, why in cases:
        rid = request(store, prompts)
        status, out = submit(store, prompts, slots, rid=rid)
        assert status == 400 and why in out["error"], (slots, out)
    _, gens = call(store, prompts, "GET", "/projects/m/view/generations")
    assert gens["generations"] == []


def test_a_retired_cite_is_refused_and_a_stored_one_goes_stale(store, prompts):
    mid = seed(store, prompts)
    submit(store, prompts, {"intent": INTENT})
    status, _ = call(store, prompts, "POST", "/projects/m/amendments", {
        "slice": "listings", "in_response_to": mid,
        "entries": [{"layer": "B", "supersedes": "B-01", "title": "A buyer searches listings",
                     "derives_from": ["I-01"], "preserves_interface": True,
                     "body": body_for("B", "A buyer searches listings")}]})
    assert status == 200
    _, ov = call(store, prompts, "GET", "/projects/m/view/overview")
    assert ov["intent"]["stale"] == [{"cite": "B-01", "now": "B-02", "area": "listings"}]
    assert ov["status"]["stale_pages"] == 1
    status, out = submit(store, prompts, {"intent": INTENT})
    assert status == 400 and "retired" in out["error"] and "B-02" in out["error"]


def test_topics_carry_computed_illustration_and_touches(store, prompts):
    seed(store, prompts)
    status, out = submit(store, prompts, {
        "topics": [{"id": "t1", "title": "Search", "line": "How a search runs.", "cites": ["B-01"]}],
        "topic:t1": {"blocks": [{"type": "text", "title": "What it shows",
                                 "body": ["A query hits one index."], "cites": ["S-01"]}],
                     "illustration": {"srcdoc": "<p>hi</p>", "controls": "none"}}})
    assert status == 201, out
    _, ov = call(store, prompts, "GET", "/projects/m/view/overview")
    assert ov["topics"] == [{"id": "t1", "title": "Search", "line": "How a search runs.",
                             "illustration": True, "touches": ["listings"], "stale": []}]


def test_generations_list_scope_and_read_times(store, prompts):
    seed(store, prompts)
    submit(store, prompts, {"intent": INTENT})
    submit(store, prompts, {"changes": [{"area": "listings", "text": "Search got an index.",
                                         "cites": ["A-01", "S-01"]}]})
    _, out = call(store, prompts, "GET", "/projects/m/view/generations")
    newest = out["generations"][0]
    assert newest["n"] == 2 and newest["read_at"] is None
    assert newest["changes"][0]["scope"] == {"layers": ["A", "S"], "entries": 2,
                                             "areas": ["listings"]}
    status, mark = call(store, prompts, "POST", "/projects/m/view/read", {"n": 2})
    assert status == 200 and mark["read_mark"]["n"] == 2
    _, out = call(store, prompts, "GET", "/projects/m/view/generations")
    assert all(g["read_at"] is not None for g in out["generations"])
    _, again = call(store, prompts, "POST", "/projects/m/view/read", {"n": 1})
    assert again["read_mark"]["n"] == 2  # only moves forward
    status, _ = call(store, prompts, "POST", "/projects/m/view/read", {"n": 9})
    assert status == 400


def test_a_fork_does_not_copy_the_view(store, prompts):
    seed(store, prompts)
    submit(store, prompts, {"intent": INTENT})
    from test_server import post
    _, msg = post(store, prompts, "initiate", "a run", project="m-run")
    call(store, prompts, "POST", "/projects/m/fork", {"name": "m-run", "in_response_to": msg["message_id"]})
    _, ov = call(store, prompts, "GET", "/projects/m-run/view/overview")
    assert ov["generation"] is None and ov["intent"] is None
