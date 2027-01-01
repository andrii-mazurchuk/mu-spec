"""Retiring a test entry (PU 7d744849, 12-28). Under the acceptance switch a
stranded S-grain test cannot be restated on its spec entry, so it needs a way
out of the live graph with no successor: a tombstone that supersedes it and is
never live itself. Tests only, acceptance projects only; the reaffirm route
may not carry such a test onto the new spec entry either."""

from __future__ import annotations

from test_server import call, prompts, seed, store  # noqa: F401

from mu_spec.gates import live_successor
from mu_spec.identifiers import parse
from test_acceptance_t import TESTS, rules, s_body


def amend(store, prompts, mid, entries, slice_name=None):
    payload = {"in_response_to": mid, "entries": entries}
    if slice_name:
        payload["slice"] = slice_name
    return call(store, prompts, "POST", "/projects/m/amendments", payload)


def stranded_project(store, prompts):
    """T-01 on S-01, written before the switch; then S-01 is rewritten with a
    new interface under acceptance, which strands T-01."""
    mid = seed(store, prompts)
    assert amend(store, prompts, mid, [{"layer": "T", "title": "t", "purpose": "p",
                                        "body": "call search", "derives_from": ["S-01"]}])[0] == 200
    rules(store, prompts, acceptance=True)
    status, out = amend(store, prompts, mid, [{"layer": "S", "title": "the index", "supersedes": "S-01",
                                               "derives_from": ["A-01"], "body": s_body("Y")}], "listings")
    assert status == 200, out
    return mid


def kinds(store, prompts):
    return {(f["kind"], f["id"]) for f in call(store, prompts, "GET", "/projects/m/gates")[1]["findings"]}


def test_a_stranded_test_is_retired_and_the_graph_is_sound_again(store, prompts):
    mid = stranded_project(store, prompts)
    assert ("stranded", "T-01") in kinds(store, prompts)
    status, out = amend(store, prompts, mid, [{"layer": "T", "retire": True, "supersedes": "T-01",
                                               "body": "acceptance T on B-01 replace it"}])
    assert status == 200, out
    gates = call(store, prompts, "GET", "/projects/m/gates")[1]
    assert gates["sound"] is True, gates
    assert not {k for k in kinds(store, prompts) if k[1] in ("T-01", "T-02")}
    spine = call(store, prompts, "GET", "/projects/m/spine?layer=T")[1]["spine"]
    assert spine == [], "neither the old test nor its tombstone is live"
    graph = store.load_graph("m")
    assert graph.superseded_by(parse("T-01")) == parse("T-02")
    assert live_successor(graph, parse("T-01")) not in graph, "a dead end: no live successor"
    tomb = call(store, prompts, "GET", "/projects/m/entries/T-02")[1]
    assert tomb.get("retired") is True and "replace it" in tomb["body"]


def test_retiring_is_refused_off_the_switch_and_for_anything_but_a_test(store, prompts):
    mid = seed(store, prompts)
    amend(store, prompts, mid, [{"layer": "T", "title": "t", "purpose": "p", "body": "x",
                                 "derives_from": ["S-01"]}])
    status, out = amend(store, prompts, mid, [{"layer": "T", "retire": True, "supersedes": "T-01"}])
    assert status == 400 and "acceptance" in out["error"], out
    rules(store, prompts, acceptance=True)
    status, out = amend(store, prompts, mid, [{"layer": "S", "retire": True, "supersedes": "S-01"}],
                        "listings")
    assert status == 400 and "test-only" in out["error"], out
    status, out = amend(store, prompts, mid, [{"layer": "T", "retire": True, "supersedes": "S-01"}])
    assert status == 400, out
    status, out = amend(store, prompts, mid, [{"layer": "T", "retire": True, "supersedes": "T-01",
                                               "derives_from": ["B-01"]}])
    assert status == 400 and "no edges" in out["error"], out


def test_reaffirm_will_not_carry_a_test_onto_a_spec_entry_under_acceptance(store, prompts):
    stranded_project(store, prompts)
    status, out = call(store, prompts, "POST", "/projects/m/reaffirm", {"entries": ["T-01"]})
    assert status == 400 and "retire it" in out["error"], out


def test_a_retired_test_drops_out_of_its_modules(store, prompts):
    """spec 12-28: the retirement re-pointed modules to the tombstones, so
    dead files looked owned. A retired test leaves its module; a module left
    implementing nothing is no longer declared."""
    mid = seed(store, prompts)
    for _ in range(2):
        amend(store, prompts, mid, [{"layer": "T", "title": "t", "purpose": "p", "body": "x",
                                     "derives_from": ["S-01"]}])
    for path, ids in (("search/index.py", ["S-01"]), ("tests/test_a.py", ["T-01"]),
                      ("tests/test_b.py", ["T-01", "T-02"])):
        assert call(store, prompts, "POST", "/projects/m/modules", {"path": path, "implements": ids})[0] == 200
    rules(store, prompts, acceptance=True)
    status, out = amend(store, prompts, mid, [{"layer": "T", "retire": True, "supersedes": "T-01"}])
    assert status == 200, out
    modules = store.load_manifest("m").modules
    assert "tests/test_a.py" not in modules
    assert {str(i) for i in modules["tests/test_b.py"]} == {"T-02"}


CHECKS = "Imports: X\nInterface: none\nWhat the index is checked for.\n\n" + TESTS


def checks_project(store, prompts):
    """Under acceptance, a test-only S (`Interface: none`, no code fence) in
    'listings': the 'checks' S the 12-31 migration repairs wrote. It is S-02."""
    mid = seed(store, prompts)
    rules(store, prompts, acceptance=True)
    status, out = amend(store, prompts, mid, [{"layer": "S", "title": "index checks",
                                               "derives_from": ["A-01"], "depends_on": ["S-01"],
                                               "body": CHECKS}], "listings")
    assert status == 200, out
    return mid


def test_a_test_only_spec_entry_is_retired_once_its_cases_are_folded(store, prompts):
    """Andrey 01-01 (option i, PU 5820b245): a 'checks' S folds into its
    owning S's Tests and leaves the graph with no successor, like a test."""
    mid = checks_project(store, prompts)
    status, out = amend(store, prompts, mid, [{"layer": "S", "retire": True, "supersedes": "S-02",
                                               "body": "folded into S-01's Tests"}], "listings")
    assert status == 200, out
    graph = store.load_graph("m")
    assert parse("S-02") not in graph and graph.superseded_by(parse("S-02")) is not None
    assert call(store, prompts, "GET", "/projects/m/gates")[1]["sound"] is True


def test_a_spec_entry_with_code_or_anything_leaning_on_it_is_not_retired(store, prompts):
    mid = checks_project(store, prompts)
    # a real spec entry (code fence): superseded by a successor, never retired
    status, out = amend(store, prompts, mid, [{"layer": "S", "retire": True, "supersedes": "S-01"}],
                        "listings")
    assert status == 400 and "test-only" in out["error"], out
    # a test-only S that something depends on, or that a module implements
    status, out = amend(store, prompts, mid, [{"layer": "S", "title": "user", "derives_from": ["A-01"],
                                               "depends_on": ["S-01", "S-02"], "body": CHECKS}],
                        "listings")
    assert status == 200, out
    status, out = amend(store, prompts, mid, [{"layer": "S", "retire": True, "supersedes": "S-02"}],
                        "listings")
    assert status == 400 and "S-03" in out["error"], out


def test_a_test_only_spec_entry_a_module_implements_is_not_retired(store, prompts):
    mid = checks_project(store, prompts)
    assert call(store, prompts, "POST", "/projects/m/modules",
                {"path": "tests/checks.py", "implements": ["S-02"]})[0] == 200
    status, out = amend(store, prompts, mid, [{"layer": "S", "retire": True, "supersedes": "S-02"}],
                        "listings")
    assert status == 400 and "tests/checks.py" in out["error"], out


def test_the_tombstone_survives_a_reload(store, prompts):
    mid = stranded_project(store, prompts)
    amend(store, prompts, mid, [{"layer": "T", "retire": True, "supersedes": "T-01"}])
    entries = store.load_all("m")
    tomb = next(e for e in entries if str(e.id) == "T-02")
    assert tomb.retired is True and tomb.title.startswith("Retired:")
