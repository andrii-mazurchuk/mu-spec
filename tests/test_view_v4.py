"""Topic pages v4 (docs/SPEC_VIEW_CONTRACT.md §3b): a page is a lead question
and sections, each a sub-question answered by a kit visual, with authored
links and computed backlinks. Accepted beside v3, which keeps serving
(the back-compat rule). Caps are Andrey's provisional ones (12-26)."""

from __future__ import annotations

import copy

from test_server import body_for, call, prompts, seed, store  # noqa: F401
from test_view_generations import INDEX, INTENT, TOPIC, claim, define, regenerate, submit

VISUAL = {"mode": "diagram", "title": "How a search runs", "direction": "right",
          "nodes": [{"id": "query", "label": "Query", "note": "What the buyer typed.", "entries": ["B-01"]},
                    {"id": "index", "label": "Index", "note": "Finds listings fast.", "entries": ["S-01"],
                     "href": "#/topic?page=search-index"}],
          "edges": [{"id": "look", "from": "query", "to": "index", "label": "looked up"}]}
SEQ = {"mode": "sequence", "title": "One search, in order",
       "actors": [{"id": "buyer", "label": "Buyer", "note": "Asks.", "entries": ["B-01"]},
                  {"id": "index", "label": "Index", "note": "Answers.", "entries": ["S-01"]}],
       "messages": [{"id": "ask", "from": "buyer", "to": "index", "label": "query"}]}
SECTION = {"question": "What happens when a buyer searches?", "visual": VISUAL,
           "caption": "The query goes to the index. The index answers with listings.",
           "cites": ["A-01"], "details": "The index is built from the stdlib module."}
PAGE = {"lead": {"question": "How does search find sellers?",
                 "answer": "Every query is answered from one index.", "cites": ["B-01"]},
        "sections": [SECTION],
        "links": [{"target": "search-index", "why": "How the index itself is kept."}]}


def page(**changes):
    out = copy.deepcopy(PAGE)
    out.update(changes)
    return out


def section(**changes):
    out = copy.deepcopy(SECTION)
    out.update(changes)
    for k in [k for k, v in changes.items() if v is None]:
        del out[k]
    return out


def start(store, prompts):
    mid = seed(store, prompts)
    define(store, prompts)
    run = regenerate(store, prompts)
    run["mid"] = mid
    claim(store, prompts, "slots")
    assert submit(store, prompts, run["id"], "slots", {"intent": INTENT, "slice_index": INDEX})[0] == 201
    return run


def write(store, prompts, run, item, value):
    return submit(store, prompts, run["id"], item, {item: value})


def test_a_v4_slice_topic_is_accepted_and_read_with_its_shape_and_question(store, prompts):
    run = start(store, prompts)
    status, out = write(store, prompts, run, "slice:listings", PAGE)
    assert status == 201, out
    _, ov = call(store, prompts, "GET", "/projects/m/view/overview")
    t = next(t for t in ov["topics"] if t["id"] == "listings")
    assert t["shape"] == 4 and t["question"] == "How does search find sellers?"
    assert next(s for s in ov["slices"] if s["name"] == "listings")["shape"] == 4
    _, pg = call(store, prompts, "GET", "/projects/m/view/pages")
    slot = pg["slots"]["slice:listings"]
    assert slot["value"] == PAGE  # stored text is never rewritten
    assert slot["section_stale"] == [[]] and slot["removed_links"] == []


def test_backlinks_are_computed_from_links_deeper_and_hrefs(store, prompts):
    run = start(store, prompts)
    assert write(store, prompts, run, "slice:listings", PAGE)[0] == 201
    status, out = write(store, prompts, run, "topic:search-index", page(
        lead={"question": "How is the index kept?", "answer": "It is rebuilt on change.",
              "cites": ["S-01"]},
        sections=[section(visual=SEQ, deeper=None)], links=[]))
    assert status == 201, out
    _, pg = call(store, prompts, "GET", "/projects/m/view/pages")
    back = pg["slots"]["topic:search-index"]["backlinks"]
    assert {"from": "listings", "why": "How the index itself is kept."} in back
    assert any(b["from"] == "listings" and b["why"] is None for b in back)  # the node href
    _, ov = call(store, prompts, "GET", "/projects/m/view/overview")
    assert next(t for t in ov["topics"] if t["id"] == "search-index")["backlinks"] == 1


def refused(store, prompts, value, needle):
    run = start(store, prompts)
    status, out = write(store, prompts, run, "slice:listings", value)
    assert status == 400 and needle in out["error"], out


def test_lead_rules(store, prompts):
    refused(store, prompts, page(lead={"question": "How search works", "answer": "One index.",
                                       "cites": ["B-01"]}), "end in '?'")


def test_lead_answer_is_one_sentence(store, prompts):
    refused(store, prompts, page(lead={"question": "How?", "answer": "One index. Always.",
                                       "cites": ["B-01"]}), "one sentence")


def test_section_question_cap(store, prompts):
    refused(store, prompts, page(sections=[section(question="W" * 120 + "?")]), "121 chars")


def test_caption_is_at_most_three_sentences(store, prompts):
    refused(store, prompts, page(sections=[section(caption="One. Two. Three. Four.")]),
            "3 sentences")


def test_caption_char_cap(store, prompts):
    refused(store, prompts, page(sections=[section(caption="x" * 361)]), "over the cap of 360")


def test_details_are_optional(store, prompts):
    run = start(store, prompts)
    status, out = write(store, prompts, run, "slice:listings", page(sections=[section(details=None)]))
    assert status == 201, out


def test_details_cap(store, prompts):
    refused(store, prompts, page(sections=[section(details="x" * 1501)]), "over the cap of 1500")


def test_a_section_has_a_visual_or_a_reason(store, prompts):
    refused(store, prompts, page(sections=[section(visual=None)]), "exactly one of")


def test_at_most_one_section_in_five_has_no_visual(store, prompts):
    refused(store, prompts, page(sections=[section(), section(visual=None, noVisual={"reason": "a rule"})]),
            "1 in 5")


def test_a_simulation_needs_a_static_fallback(store, prompts):
    from test_kit_spec import SIM
    sim = copy.deepcopy(SIM)
    for sc, i in zip(sim["scenarios"], ("S-01", "A-01")):
        sc["entry"] = i
    refused(store, prompts, page(sections=[section(visual=sim)]), "static fallback")


def test_the_fallback_is_static(store, prompts):
    refused(store, prompts, page(sections=[section(fallback=SEQ)]), "must be static")


def test_a_kit_refusal_names_the_section_path(store, prompts):
    bad = copy.deepcopy(VISUAL)
    bad["nodes"][0]["entries"] = ["S-99"]
    refused(store, prompts, page(sections=[section(visual=bad)]),
            "slots.slice:listings.sections[0].visual.nodes[0].entries")


def test_deeper_names_a_custom_topic(store, prompts):
    refused(store, prompts, page(sections=[section(deeper="nowhere")]), "deeper")


def test_links_name_live_topics_with_a_short_why(store, prompts):
    refused(store, prompts, page(links=[{"target": "nowhere", "why": "x"}]), "no topic")


def test_link_why_cap(store, prompts):
    refused(store, prompts, page(links=[{"target": "search-index", "why": "x" * 161}]), "160")


def test_v4_pages_carry_no_free_illustration(store, prompts):
    refused(store, prompts, page(illustration={"srcdoc": "<p>x</p>", "controls": "none"}),
            "unknown field")


def test_a_superseded_entry_marks_its_section_stale(store, prompts):
    run = start(store, prompts)
    assert write(store, prompts, run, "slice:listings", PAGE)[0] == 201
    status, out = call(store, prompts, "POST", "/projects/m/amendments", {
        "slice": "listings", "in_response_to": run["mid"],
        "entries": [{"layer": "S", "supersedes": "S-01", "title": "Use the stdlib index module",
                     "derives_from": ["A-01"], "body": body_for("S", "Use the stdlib index module v2")}]})
    assert status == 200, out
    _, pg = call(store, prompts, "GET", "/projects/m/view/pages")
    stale = pg["slots"]["slice:listings"]["section_stale"][0]
    assert stale and stale[0]["cite"] == "S-01" and stale[0]["now"] != "S-01"


def test_a_link_to_a_retired_topic_shows_removed_and_replans_the_page(store, prompts):
    run = start(store, prompts)
    assert write(store, prompts, run, "slice:listings", PAGE)[0] == 201
    status, _ = call(store, prompts, "POST", "/projects/m/view/topics", {"id": "search-index", "retire": True})
    assert status == 201
    _, pg = call(store, prompts, "GET", "/projects/m/view/pages")
    assert pg["slots"]["slice:listings"]["removed_links"] == ["search-index"]
    while (it := claim(store, prompts, "page"))["item"]:
        write(store, prompts, run, it["item"], page(links=[], sections=[section()]))
    rerun = regenerate(store, prompts)
    assert "slice:listings" in [i["id"] for i in rerun["items"]]


def test_a_retired_topic_id_is_never_reused_nor_a_slice_name(store, prompts):
    seed(store, prompts)
    define(store, prompts)
    call(store, prompts, "POST", "/projects/m/view/topics", {"id": "search-index", "retire": True})
    status, out = call(store, prompts, "POST", "/projects/m/view/topics", TOPIC)
    assert status == 400 and "retired" in out["error"]
    status, out = call(store, prompts, "POST", "/projects/m/view/topics", {**TOPIC, "id": "listings"})
    assert status == 400 and "slice" in out["error"]


def test_a_page_session_sees_link_targets_and_the_visual_kinds_in_use(store, prompts):
    run = start(store, prompts)
    assert write(store, prompts, run, "slice:listings", PAGE)[0] == 201
    it = claim(store, prompts, "page")
    assert it["item"] == "topic:search-index"
    sc = it["scope"]
    assert {"id": "listings", "kind": "slice", "title": "listings",
            "question": "How does search find sellers?"} in sc["topics"]
    assert sc["visual_kinds"] == {"listings": ["diagram"]}


def test_two_pages_with_the_same_visual_kinds_are_reported_never_refused(store, prompts):
    run = start(store, prompts)
    assert write(store, prompts, run, "slice:listings", PAGE)[0] == 201
    status, _ = write(store, prompts, run, "topic:search-index", page(links=[]))
    assert status == 201
    _, ov = call(store, prompts, "GET", "/projects/m/view/overview")
    assert ov["status"]["same_visual_kinds"] == [["listings", "search-index"]]


# -- the glossary (Andrey 12-26: pages a newcomer can understand) ------------------

GLOSSARY = [{"term": "slice", "means": "One area of the product, like search, that owns its part of the spec.",
             "cites": ["B-01"]},
            {"term": "work unit", "means": "One piece of work small enough to become one issue.",
             "cites": ["S-01"]}]


def test_the_slots_item_writes_a_glossary_and_pages_see_it(store, prompts):
    seed(store, prompts)
    define(store, prompts)
    run = regenerate(store, prompts)
    claim(store, prompts, "slots")
    status, out = submit(store, prompts, run["id"], "slots",
                         {"intent": INTENT, "slice_index": INDEX, "glossary": GLOSSARY})
    assert status == 201, out
    _, ov = call(store, prompts, "GET", "/projects/m/view/overview")
    assert [g["term"] for g in ov["glossary"]["terms"]] == ["slice", "work unit"]
    assert ov["glossary"]["stale"] == []
    it = claim(store, prompts, "page")
    assert [g["term"] for g in it["scope"]["glossary"]] == ["slice", "work unit"]


def glossary_refused(store, prompts, value, needle):
    seed(store, prompts)
    run = regenerate(store, prompts)
    claim(store, prompts, "slots")
    status, out = submit(store, prompts, run["id"], "slots", {"intent": INTENT, "glossary": value})
    assert status == 400 and needle in out["error"], out


def test_glossary_terms_are_unique(store, prompts):
    glossary_refused(store, prompts, GLOSSARY + [{**GLOSSARY[0], "term": "Slice"}], "twice")


def test_glossary_means_cap(store, prompts):
    glossary_refused(store, prompts, [{**GLOSSARY[0], "means": "x " * 200}], "over the cap")


def test_glossary_needs_cites(store, prompts):
    glossary_refused(store, prompts, [{**GLOSSARY[0], "cites": []}], "cite")


def test_the_intent_body_has_room_for_a_newcomer_story(store, prompts):
    seed(store, prompts)
    run = regenerate(store, prompts)
    claim(store, prompts, "slots")
    story = {**INTENT, "body": ["A sentence about the product. " * 20, "Another paragraph. " * 40]}
    status, out = submit(store, prompts, run["id"], "slots", {"intent": story})
    assert status == 201, out


def test_a_full_regenerate_plans_every_page_even_when_nothing_changed(store, prompts):
    seed(store, prompts)
    define(store, prompts)
    run = regenerate(store, prompts)
    claim(store, prompts, "slots")
    submit(store, prompts, run["id"], "slots", {"intent": INTENT, "slice_index": INDEX})
    while (it := claim(store, prompts, "page"))["item"]:
        submit(store, prompts, run["id"], it["item"], {it["item"]: page(links=[])})
    assert [i["id"] for i in regenerate(store, prompts)["items"]] == ["slots"]
    status, out = call(store, prompts, "POST", "/projects/m/view/requests",
                       {"kind": "regenerate", "full": True})
    assert status in (200, 201), out
    assert out.get("replayed") is True  # the slots-only run above is still open
    claim(store, prompts, "slots")
    submit(store, prompts, out["id"], "slots", {"intent": INTENT})
    status, full = call(store, prompts, "POST", "/projects/m/view/requests",
                        {"kind": "regenerate", "full": True})
    assert [i["id"] for i in full["items"]] == ["slots", "slice:listings", "topic:search-index"]


# -- page v5 (Andrey 12-26): a problem-first intro, longer pages, coverage reported --


INTRO = {"body": ["A marketplace has many sellers and buyers cannot see them all.",
                  "Search gives every buyer one place to find the right seller."],
         "visual": VISUAL, "cites": ["B-01"]}


def test_a_page_may_open_with_an_intro_and_its_picture(store, prompts):
    run = start(store, prompts)
    status, out = write(store, prompts, run, "slice:listings", page(intro=INTRO))
    assert status == 201, out
    _, pg = call(store, prompts, "GET", "/projects/m/view/pages")
    assert pg["slots"]["slice:listings"]["value"]["intro"]["body"][0].startswith("A marketplace")


def test_the_intro_body_is_capped(store, prompts):
    refused(store, prompts, page(intro={**INTRO, "body": ["x " * 700]}), "over the cap of 1200")


def test_the_intro_visual_is_checked_like_any_visual(store, prompts):
    bad = copy.deepcopy(VISUAL)
    bad["nodes"][0]["entries"] = ["S-99"]
    refused(store, prompts, page(intro={**INTRO, "visual": bad}), "intro.visual.nodes[0].entries")


def test_a_page_may_have_up_to_twelve_sections(store, prompts):
    run = start(store, prompts)
    status, out = write(store, prompts, run, "slice:listings", page(sections=[section()] * 12))
    assert status == 201, out


def test_thirteen_sections_are_refused(store, prompts):
    refused(store, prompts, page(sections=[section()] * 13), "1-12")


def test_coverage_reports_the_slice_entries_a_page_explains(store, prompts):
    run = start(store, prompts)
    # cites B-01 (lead) and A-01 (section); S-01 only in the visual
    assert write(store, prompts, run, "slice:listings", PAGE)[0] == 201
    _, ov = call(store, prompts, "GET", "/projects/m/view/overview")
    cov = next(t for t in ov["topics"] if t["id"] == "listings")["coverage"]
    assert cov == {"behaviour": {"cited": 1, "total": 1}, "architecture": {"cited": 1, "total": 1},
                   "missing": []}


def test_a_page_session_sees_what_its_page_does_not_yet_explain(store, prompts):
    run = start(store, prompts)
    only_s = copy.deepcopy(VISUAL)
    for n in only_s["nodes"]:
        n["entries"] = ["S-01"]
    lean = page(lead={"question": "How does search work?", "answer": "Through one index.",
                      "cites": ["S-01"]}, sections=[section(cites=["S-01"], visual=only_s)])
    assert write(store, prompts, run, "slice:listings", lean)[0] == 201
    _, ov = call(store, prompts, "GET", "/projects/m/view/overview")
    cov = next(t for t in ov["topics"] if t["id"] == "listings")["coverage"]
    assert cov["missing"] == ["B-01", "A-01"]
    rerun = regenerate(store, prompts)
    del rerun
    _, sc = call(store, prompts, "GET", "/projects/m/view/scope?run=vr-1&item=slice:listings")
    assert sc["uncovered"] == ["B-01", "A-01"]


def test_no_glossary_reads_as_null(store, prompts):
    seed(store, prompts)
    _, ov = call(store, prompts, "GET", "/projects/m/view/overview")
    assert ov["glossary"] is None
