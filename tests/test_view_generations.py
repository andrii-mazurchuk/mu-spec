"""The spec view's runs (docs/SPEC_VIEW_CONTRACT.md v3, Andrey 12-23):
Regenerate plans a run of work items computed from the graph, sessions claim
items and submit only their own slots, and the three cases -- first run on a
full corpus, incremental after changes, an unfinished corpus -- each plan
exactly the work they need."""

from __future__ import annotations

from test_server import body_for, call, prompts, register_slice, seed, store  # noqa: F401

INTENT = {"headline": "A marketplace where buyers find sellers",
          "body": ["Buyers search listings and find a seller."], "cites": ["I-01", "B-01"]}
INDEX = {"order": ["listings"], "lines": {"listings": {"text": "Finds sellers.", "cites": ["B-01"]}}}
SLICE = {"responsibility": {"body": ["Search runs through one index."], "cites": ["A-01"]},
         "data_flow": {"nodes": [{"label": "query"}, {"label": "index"}],
                       "edges": [{"label": "looked up"}], "cites": ["S-01"]},
         "rules": [{"name": "Empty query", "says": "Returns nothing", "cites": ["S-01"]}]}
TOPICS = [{"id": "t1", "title": "Search", "line": "How a search runs.", "cites": ["B-01"]}]
TOPIC = {"blocks": [{"type": "text", "title": "What it shows",
                     "body": ["A query hits one index."], "cites": ["S-01"]}],
         "illustration": {"srcdoc": "<p>hi</p>", "controls": "none"}}


def regenerate(store, prompts):
    status, out = call(store, prompts, "POST", "/projects/m/view/requests", {"kind": "regenerate"})
    assert status == 201, out
    return out


def claim(store, prompts, kind):
    status, out = call(store, prompts, "POST", "/view/work/claim", {"kind": kind, "session": "s"})
    assert status == 200, out
    return out


def submit(store, prompts, run, item, slots):
    return call(store, prompts, "POST", "/projects/m/view/generations",
                {"run": run, "item": item, "slots": slots})


def full_first_run(store, prompts):
    run = regenerate(store, prompts)
    got = claim(store, prompts, "slots")
    assert submit(store, prompts, run["id"], "slots",
                  {"intent": INTENT, "slice_index": INDEX, "topics": TOPICS})[0] == 201
    for _ in range(2):  # the slice page, then the topic the slots named
        page = claim(store, prompts, "page")
        slot = SLICE if page["kind"] == "slice" else TOPIC
        status, out = submit(store, prompts, run["id"], page["item"], {page["item"]: slot})
        assert status == 201, out
    return run, got


def amend_b(store, prompts, mid):
    status, out = call(store, prompts, "POST", "/projects/m/amendments", {
        "slice": "listings", "in_response_to": mid,
        "entries": [{"layer": "B", "supersedes": "B-01", "title": "A buyer searches listings",
                     "derives_from": ["I-01"], "preserves_interface": True,
                     "body": body_for("B", "A buyer searches listings")}]})
    assert status == 200, out


# -- case 2: the first run on a full corpus ----------------------------------------


def test_the_first_run_plans_slots_and_every_slice_with_entries(store, prompts):
    seed(store, prompts)
    register_slice(store, "empty-one")
    run = regenerate(store, prompts)
    assert run["n"] == 1 and run["status"] == "open"
    assert [i["id"] for i in run["items"]] == ["slots", "slice:listings"]  # no item for empty-one
    _, again = call(store, prompts, "POST", "/projects/m/view/requests", {"kind": "regenerate"})
    assert again["id"] == run["id"] and again["replayed"] is True
    _, ov = call(store, prompts, "GET", "/projects/m/view/overview")
    assert ov["pending"] == {"regenerate": run["id"]}
    assert ov["in_progress"] == {"n": 1, "done": 0, "total": 2, "slots_done": False,
                                 "pages_done": 0, "pages_total": 1}


def test_a_full_first_run_completes_and_the_topic_item_is_added_by_mu_spec(store, prompts):
    seed(store, prompts)
    run, got = full_first_run(store, prompts)
    assert got["scope"]["first"] is True and got["scope"]["changed"] is None
    assert got["scope"]["read"] == {"I": ["I-01"], "B": ["B-01"]}
    _, runs = call(store, prompts, "GET", "/projects/m/view/requests")
    done = runs["runs"][0]
    assert done["status"] == "complete" and done["total"] == 3  # slots, slice, topic t1
    _, ov = call(store, prompts, "GET", "/projects/m/view/overview")
    assert ov["pending"]["regenerate"] is None and ov["in_progress"] is None
    assert ov["generation"]["n"] == 1 and ov["generation"]["covered"] == ["listings"]
    assert ov["generation"]["topics_covered"] == ["t1"]
    assert ov["slices"][0]["explained"] == {"data_flow": True, "info_flow": False, "gates": False}
    assert ov["topics"][0]["illustration"] is True and ov["topics"][0]["touches"] == ["listings"]


def test_a_page_session_reads_exactly_its_scope(store, prompts):
    mid = seed(store, prompts)
    call(store, prompts, "POST", "/projects/m/amendments", {
        "in_response_to": mid, "entries": [{"layer": "T", "title": "a search finds a seller",
                                            "body": body_for("T", "a search finds a seller"),
                                            "derives_from": ["S-01"]}]})
    run = regenerate(store, prompts)
    page = claim(store, prompts, "page")
    assert page["item"] == "slice:listings"
    assert page["scope"]["read"] == {"B": ["B-01"], "A": ["A-01"], "S": ["S-01"], "T": ["T-01"]}
    status, out = submit(store, prompts, run["id"], "slice:listings", {"intent": INTENT})
    assert status == 400 and "may write only" in out["error"]


def test_claims_are_exclusive_and_a_dead_claim_is_taken_over(store, prompts):
    seed(store, prompts)
    regenerate(store, prompts)
    first = claim(store, prompts, "slots")
    assert first["item"] == "slots"
    assert claim(store, prompts, "slots") == {"item": None}
    from mu_spec import view
    from mu_spec.lifecycle import Lifecycle
    late = view.claim(store, {"kind": "slots"}, Lifecycle(store.events_path()),
                      now_fn=lambda: 1234.5 + view.CLAIM_SECONDS + 1)
    assert late["item"] == "slots"


def test_unit_wide_open_work_lists_items_with_stable_keys(store, prompts):
    seed(store, prompts)
    run = regenerate(store, prompts)
    _, work = call(store, prompts, "GET", "/view/work")
    assert [w["key"] for w in work["items"]] == [f"m/{run['id']}/slots",
                                                 f"m/{run['id']}/slice:listings"]
    assert [w["kind"] for w in work["items"]] == ["slots", "page"]


# -- case 1: an existing view, and the corpus changed since --------------------------


def test_nothing_changed_plans_only_the_slots(store, prompts):
    seed(store, prompts)
    full_first_run(store, prompts)
    run = regenerate(store, prompts)
    assert [i["id"] for i in run["items"]] == ["slots"]


def test_a_change_plans_the_slice_and_topic_it_touches_and_scopes_it(store, prompts):
    mid = seed(store, prompts)
    full_first_run(store, prompts)
    amend_b(store, prompts, mid)
    run = regenerate(store, prompts)
    assert [i["id"] for i in run["items"]] == ["slots", "slice:listings", "topic:t1"]
    got = claim(store, prompts, "slots")
    assert got["scope"]["first"] is False
    assert got["scope"]["changed"] == [{"id": "B-01", "now": "B-02", "area": "listings"},
                                       {"id": "B-02", "now": "B-02", "area": "listings"}]
    assert got["scope"]["stale"] == [{"cite": "B-01", "now": "B-02", "area": "listings"}]
    status, out = submit(store, prompts, run["id"], "slots", {
        "intent": {**INTENT, "cites": ["I-01", "B-02"]},
        "changes": [{"area": "listings", "text": "Search is now the buyer's own act.",
                     "cites": ["B-02"]}]})
    assert status == 201, out
    _, gens = call(store, prompts, "GET", "/projects/m/view/generations")
    newest = gens["generations"][0]
    assert newest["n"] == 2 and newest["complete"] is False
    assert newest["changes"][0]["scope"] == {"layers": ["B"], "entries": 1, "areas": ["listings"]}
    _, older = call(store, prompts, "GET", "/projects/m/view/pages?as_of=1")
    assert older["slots"]["intent"]["value"]["cites"] == ["I-01", "B-01"]


# -- case 3: an unfinished corpus ---------------------------------------------------


def test_no_intent_means_nothing_to_explain(store, prompts):
    from test_server import post
    _, msg = post(store, prompts, "initiate", "empty", project="m")
    call(store, prompts, "POST", "/projects", {"project": "m", "in_response_to": msg["message_id"]})
    status, out = call(store, prompts, "POST", "/projects/m/view/requests", {"kind": "regenerate"})
    assert status == 400 and "nothing to explain yet" in out["error"]


def test_intent_only_plans_just_the_slots(store, prompts):
    from test_server import post
    _, msg = post(store, prompts, "initiate", "early", project="m")
    call(store, prompts, "POST", "/projects", {"project": "m", "in_response_to": msg["message_id"]})
    call(store, prompts, "POST", "/projects/m/amendments", {
        "in_response_to": msg["message_id"], "entries": [{"layer": "I", "title": "Buyers find sellers"}]})
    run = regenerate(store, prompts)
    assert [i["id"] for i in run["items"]] == ["slots"]
    got = claim(store, prompts, "slots")
    assert got["scope"]["read"] == {"I": ["I-01"]} and got["scope"]["slices"] == []


# -- checks that stay from v2 ---------------------------------------------------------


def test_checks_refuse_definitional_breaks(store, prompts):
    seed(store, prompts)
    run = regenerate(store, prompts)
    cases = [
        ({"nonsense": {}}, "may write only"),
        ({"intent": {**INTENT, "cites": []}}, "at least one cite"),
        ({"intent": {**INTENT, "cites": ["B-99"]}}, "does not exist"),
        ({"intent": {**INTENT, "headline": "h" * 121}}, "over the cap"),
        ({"intent": {**INTENT, "body": ["See S-01 for how."]}}, "reading text"),
        ({"intent": {**INTENT, "extra": 1}}, "unknown field"),
        ({"changes": [{"area": "project", "text": "x", "cites": ["I-01"]}]}, "everything is new"),
    ]
    for slots, why in cases:
        status, out = submit(store, prompts, run["id"], "slots", slots)
        assert status == 400 and why in out["error"], (slots, out)
    status, out = submit(store, prompts, run["id"], "slice:listings",
                         {"slice:listings": {**SLICE, "data_flow": {**SLICE["data_flow"], "edges": []}}})
    assert status == 400 and "chain" in out["error"]
    _, gens = call(store, prompts, "GET", "/projects/m/view/generations")
    assert gens["generations"] == []


def test_read_mark_moves_forward_only(store, prompts):
    seed(store, prompts)
    full_first_run(store, prompts)
    status, mark = call(store, prompts, "POST", "/projects/m/view/read", {"n": 1})
    assert status == 200 and mark["read_mark"]["n"] == 1
    _, gens = call(store, prompts, "GET", "/projects/m/view/generations")
    assert gens["generations"][0]["read_at"] is not None
    status, _ = call(store, prompts, "POST", "/projects/m/view/read", {"n": 9})
    assert status == 400


def test_a_fork_does_not_copy_the_view(store, prompts):
    seed(store, prompts)
    full_first_run(store, prompts)
    from test_server import post
    _, msg = post(store, prompts, "initiate", "a run", project="m-run")
    call(store, prompts, "POST", "/projects/m/fork", {"name": "m-run", "in_response_to": msg["message_id"]})
    _, ov = call(store, prompts, "GET", "/projects/m-run/view/overview")
    assert ov["generation"] is None and ov["intent"] is None
