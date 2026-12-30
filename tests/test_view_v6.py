"""Topic pages v6, "free pages" (Andrey 12-28, via frontend 4a30c423): an
agent writes one self-contained HTML page, plus its plan. Shape and size are
checked; what the page cites is read off its HTML and reported as coverage,
never refused. v3 and v4 pages keep serving."""

from __future__ import annotations

from mu_spec.identifiers import parse
from mu_spec.view import GENERATIONS
from test_server import body_for, call, prompts, seed, store  # noqa: F401
from test_view_v4 import PAGE, start, write

HTML = ("<!doctype html><html><head><style>body{color:var(--fg)}</style></head><body>"
        "<h1>Listings</h1><p>A buyer can search (B-01), through one index (A-01).</p></body></html>")


def test_a_v6_page_is_stored_as_written_and_read_as_a_topic_with_coverage(store, prompts):
    run = start(store, prompts)
    status, out = write(store, prompts, run, "slice:listings", {"html": HTML, "plan": "1. map 2. flow"})
    assert status == 201, out
    _, ov = call(store, prompts, "GET", "/projects/m/view/overview")
    t = next(t for t in ov["topics"] if t["id"] == "listings")
    assert t["shape"] == 6
    assert t["coverage"]["behaviour"] == {"cited": 1, "total": 1}
    assert t["coverage"]["architecture"] == {"cited": 1, "total": 1}
    s = next(s for s in ov["slices"] if s["name"] == "listings")
    assert s["page"] == "topic" and s["explained"] is None
    _, pg = call(store, prompts, "GET", "/projects/m/view/pages")
    assert pg["slots"]["slice:listings"]["value"] == {"html": HTML, "plan": "1. map 2. flow"}


def test_a_v6_page_is_refused_only_for_shape_and_size(store, prompts):
    run = start(store, prompts)
    for bad in ({"html": ""}, {"html": 3}, {"html": "x" * 300_001},
                {"html": HTML, "plan": "p" * 50_001}, {"html": HTML, "extra": 1}):
        status, out = write(store, prompts, run, "slice:listings", bad)
        assert status == 400, (bad if len(str(bad)) < 200 else "big", out)
    status, out = write(store, prompts, run, "slice:listings", {"html": "<p>no cites at all</p>"})
    assert status == 201, out  # coverage is reported, never a refusal


def test_v4_pages_still_serve_beside_v6(store, prompts):
    run = start(store, prompts)
    assert write(store, prompts, run, "slice:listings", PAGE)[0] == 201


def _supersede(store, prompts, run, old, title) -> str:
    """Replace `old` with a new S entry; returns the successor's id."""
    status, out = call(store, prompts, "POST", "/projects/m/amendments", {
        "slice": "listings", "in_response_to": run["mid"],
        "entries": [{"layer": "S", "supersedes": old, "title": title,
                     "derives_from": ["A-01"], "body": body_for("S", title)}]})
    assert status == 200, out
    return store.load_graph("m").superseded_by(parse(old)).__str__()


def _stale_of(store, prompts, slot="slice:listings"):
    _, pg = call(store, prompts, "GET", "/projects/m/view/pages")
    return sorted(s["cite"] for s in pg["slots"][slot]["stale"])


def test_an_id_already_retired_when_the_page_was_written_is_an_example_not_a_stale_cite(store, prompts):
    """12-29, vr-7 store-and-tools: 'S-9 becomes S-09', 'the last entry is
    S-40' are examples in the prose. An id retired before the page was written
    cannot be a cite that went stale; one retired after it can."""
    run = start(store, prompts)
    live = _supersede(store, prompts, run, "S-01", "Use the stdlib index module v2")
    html = HTML.replace("</p>", f" Ids sort as text: S-01 is an old example. The index is {live}.</p>")
    assert write(store, prompts, run, "slice:listings", {"html": html})[0] == 201
    assert _stale_of(store, prompts) == []
    _supersede(store, prompts, run, live, "Use the stdlib index module v3")
    assert _stale_of(store, prompts) == [live]


def test_a_v6_generation_stored_before_the_mark_keeps_every_retired_id_stale(store, prompts):
    """Backward compatible: a generation written without its high-water mark
    reads exactly as before -- every retired id its page names is stale."""
    run = start(store, prompts)
    _supersede(store, prompts, run, "S-01", "Use the stdlib index module v2")
    store.append_view("m", GENERATIONS, {"n": run["n"], "at": 0.0, "run": run["id"],
                                         "item": "slice:listings",
                                         "slots": {"slice:listings": {"html": HTML + "<p>S-01</p>"}}})
    assert _stale_of(store, prompts) == ["S-01"]
