"""Topic pages v6, "free pages" (Andrey 12-28, via frontend 4a30c423): an
agent writes one self-contained HTML page, plus its plan. Shape and size are
checked; what the page cites is read off its HTML and reported as coverage,
never refused. v3 and v4 pages keep serving."""

from __future__ import annotations

from test_server import call, prompts, seed, store  # noqa: F401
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
