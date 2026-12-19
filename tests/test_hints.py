"""MS-23: report-only body hints on the amendment reply (E-Q11, E-Q16, D27;
entry-size grilling Q6/Q11/Q12, 12-18). A hint never refuses and never
touches `sound` or `complete`."""

from __future__ import annotations

from test_server import call, prompts, seed, store  # noqa: F401  (fixtures)

FENCE = "```py\nX = 1\n```"


def amend(store, prompts, mid, *entries, slice_name="listings"):
    body = {"in_response_to": mid, "entries": list(entries)}
    if entries[0]["layer"] != "T":
        body["slice"] = slice_name
    status, out = call(store, prompts, "POST", "/projects/m/amendments", body)
    assert status == 200 and out["admitted"], out
    return out


def kinds(out, ident=None):
    return {h["kind"] for h in out["hints"] if ident is None or h["id"] == ident}


def test_t_file_line_hinted_not_refused(store, prompts):
    mid = seed(store, prompts)
    out = amend(store, prompts, mid, {"layer": "T", "title": "t", "derives_from": ["S-01"],
                                      "body": "File: tests/test_x.py\nArrange: a\nAssert: b"})
    assert "file_line" in kinds(out)
    _, gates = call(store, prompts, "GET", "/projects/m/gates")
    assert all(f["kind"] != "file_line" for f in gates["findings"])


def test_history_note_hinted(store, prompts):
    mid = seed(store, prompts)
    out = amend(store, prompts, mid, {"layer": "B", "title": "b", "derives_from": ["I-01"],
                                      "body": "Promise: x.\n\n*(Corrected after iss-0012.)*"})
    assert "provenance" in kinds(out)


def test_definition_count_and_module_path(store, prompts):
    mid = seed(store, prompts)
    out = amend(store, prompts, mid, {"layer": "S", "title": "two", "derives_from": ["A-01"],
                                      "body": f"Module search/two.py.\n\n{FENCE}\n\n{FENCE}"})
    (sid,) = out["created"]
    assert {"definitions", "module_path"} <= kinds(out, sid)
    one = amend(store, prompts, mid, {"layer": "S", "title": "one", "derives_from": ["A-01"],
                                      "body": f"Plain contract.\n\n{FENCE}"})
    assert kinds(one, one["created"][0]) == set()


def test_structural_id_and_restated_parent(store, prompts):
    mid = seed(store, prompts)
    out = amend(store, prompts, mid, {"layer": "S", "title": "s", "derives_from": ["A-01"],
                                      "body": f"Forced by: A-01 says so.\n\n{FENCE}"})
    assert {"structural_id", "restated_parent"} <= kinds(out)


def test_read_size_hint_names_a_reduced_read(store, prompts, monkeypatch):
    """Q11: the amendment computes the default author read of every entry
    it touches and reports any that would be reduced."""
    from mu_spec import service

    mid = seed(store, prompts)
    monkeypatch.setattr(service, "CONTEXT_CEILING", 1_000)
    out = amend(store, prompts, mid, {"layer": "S", "title": "s", "derives_from": ["A-01"],
                                      "body": "x" * 1500 + "\n\n" + FENCE})
    sizes = [h for h in out["hints"] if h["kind"] == "read_size"]
    assert sizes and all("reduced" in h["detail"] for h in sizes)


def test_hints_never_touch_the_verdict(store, prompts):
    mid = seed(store, prompts)
    out = amend(store, prompts, mid, {"layer": "T", "title": "t", "derives_from": ["S-01"],
                                      "body": "File: x.py\n*(Supersedes T-09.)*"})
    assert out["hints"]
    _, gates = call(store, prompts, "GET", "/projects/m/gates")
    assert gates["sound"] is True
