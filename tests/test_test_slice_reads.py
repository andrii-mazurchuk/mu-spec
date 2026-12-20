"""MS-91: a test entry's slice is the slice of the contract it judges, on every
read that selects or labels by slice. Test entries are in no slice's
membership, so the raw manifest lookup made `get_context?slice=X&layer=T` empty
on every real corpus (arcanum: 300 tests, none returned), dropped stranded
tests from `check_gates?scope=X`, and labelled every test row slice-less."""

from __future__ import annotations

from test_server import call, prompts, seed, store  # noqa: F401  (fixtures)


def _with_test(store, prompts):
    mid = seed(store, prompts)
    status, out = call(store, prompts, "POST", "/projects/m/amendments", {
        "in_response_to": mid,
        "entries": [{"layer": "T", "title": "the index finds a listing", "purpose": "the find path",
                     "body": "observe: a stored listing is found", "derives_from": ["S-01"]}]})
    assert status == 200 and out["admitted"], out
    return mid


def _get(store, prompts, path):
    status, out = call(store, prompts, "GET", path)
    assert status == 200, out
    return out


def test_a_slice_layer_read_returns_the_slices_tests(store, prompts):
    _with_test(store, prompts)
    out = _get(store, prompts, "/projects/m/context?slice=listings&layer=T&detail=header")
    assert [r["id"] for r in out["target"]] == ["T-01"]
    assert out["target"][0]["slice"] == "listings"


def test_a_test_row_names_its_slice(store, prompts):
    _with_test(store, prompts)
    out = _get(store, prompts, "/projects/m/context?ids=T-01&detail=header")
    assert out["target"][0]["slice"] == "listings"


def test_the_overview_counts_tests_in_their_slice(store, prompts):
    _with_test(store, prompts)
    out = _get(store, prompts, "/projects/m/context")
    assert out["overview"]["slices"] == {"listings": 4}


def test_a_scoped_gate_report_keeps_the_slices_stranded_test(store, prompts):
    mid = _with_test(store, prompts)
    call(store, prompts, "POST", "/projects/m/amendments", {
        "in_response_to": mid, "slice": "listings",
        "entries": [{"layer": "S", "title": "Use a different index", "derives_from": ["A-01"],
                     "body": "a new contract\n\n```py\nY = 2\n```", "supersedes": "S-01"}]})
    report = _get(store, prompts, "/projects/m/gates?scope=listings&kinds=stranded")
    assert "T-01" in [f["id"] for f in report["findings"] if f["kind"] == "stranded"]
