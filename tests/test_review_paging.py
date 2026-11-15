"""review_layer pages under a size cap, so a reply fits a client's limit.

fernhollow-boxes saw replies of 113,700 and 142,893 characters refused by the
caller's token cap (Andrey, 11-15). Part of each was the project's whole gate
report, so the gates narrow to the entries returned.
"""

from __future__ import annotations

import json

from test_server import call, seed, prompts, store  # noqa: F401  (fixtures)


def add_behaviours(store, prompts, mid, n):
    for k in range(n):
        call(store, prompts, "POST", "/projects/m/amendments", {
            "slice": "listings", "in_response_to": mid,
            "entries": [{"layer": "B", "title": f"behaviour {k}",
                         "body": "x" * 400, "derives_from": ["I-01"]}]})


def read_all(store, prompts, path):
    rows, after, pages = [], "", 0
    while True:
        _, out = call(store, prompts, "GET", path + (f"&after={after}" if after else ""))
        rows += out["entries"]
        pages += 1
        if not out["next_after"]:
            return rows, pages, out
        after = out["next_after"]


def test_a_capped_review_pages_through_every_entry_once(store, prompts):
    mid = seed(store, prompts)
    add_behaviours(store, prompts, mid, 6)
    _, whole = call(store, prompts, "GET", "/projects/m/review?layer=B&max_chars=0")
    rows, pages, _ = read_all(store, prompts, "/projects/m/review?layer=B&max_chars=1500")
    assert pages > 1
    assert [r["id"] for r in rows] == [r["id"] for r in whole["entries"]]
    assert len(rows) == 7


def test_each_page_stays_under_its_cap_unless_one_entry_is_bigger(store, prompts):
    mid = seed(store, prompts)
    add_behaviours(store, prompts, mid, 6)
    _, out = call(store, prompts, "GET", "/projects/m/review?layer=B&max_chars=1500")
    assert len(out["entries"]) >= 1
    assert len(json.dumps(out)) <= 1500 or len(out["entries"]) == 1


def test_the_default_is_capped(store, prompts):
    mid = seed(store, prompts)
    _, out = call(store, prompts, "GET", "/projects/m/review?layer=B")
    assert out["max_chars"] > 0 and "next_after" in out


def test_gates_cover_only_the_entries_returned(store, prompts):
    mid = seed(store, prompts)
    add_behaviours(store, prompts, mid, 6)
    _, out = call(store, prompts, "GET", "/projects/m/review?layer=B&max_chars=1500")
    page = {r["id"] for r in out["entries"]}
    assert {f["id"] for f in out["gates"]["findings"]} <= page
    assert "sound" in out["gates"]


def test_a_bad_cursor_or_cap_is_400(store, prompts):
    seed(store, prompts)
    assert call(store, prompts, "GET", "/projects/m/review?layer=B&max_chars=x")[0] == 400
    assert call(store, prompts, "GET", "/projects/m/review?layer=B&after=banana")[0] == 400
