"""B+C, the mu-spec half (Andrey 12-27, PU e4755074, map 2ee31dfb): under a
project's `test_rules.acceptance` switch, a T derives from one B (an
acceptance test on the public surface), a new S carries a numbered `Tests:`
clause (forge turns it into tests at build time), no new T derives from an S,
`untested` asks of B instead of S, the slice context serves the B column's
scenarios, and the unit graph puts an acceptance unit before the code under
its B and before the harness it names. Off -- the default -- nothing changes."""

from __future__ import annotations

from test_server import call, prompts, seed, store  # noqa: F401

from mu_spec import body as bodies
from mu_spec.identifiers import derives_legally, parse
from mu_spec.server import _actions, _tools

TESTS = "Tests:\n1. an empty index answers no hits\n2. a match is returned once\n"


def rules(store, prompts, **switches):
    return call(store, prompts, "POST", "/projects/m/test-rules", {**switches, "note": "PU e4755074"})


def add(store, prompts, mid, layer, parent, body, slice_name="listings", **extra):
    payload = {"in_response_to": mid, "entries": [
        {"layer": layer, "title": f"a {layer} entry", "purpose": "p", "body": body,
         "derives_from": [parent], **extra}]}
    if layer not in ("I", "T"):
        payload["slice"] = slice_name
    return call(store, prompts, "POST", "/projects/m/amendments", payload)


def s_body(name="X", tests=TESTS, extra=""):
    return f"{extra}body\n\n```py\n{name} = 1\n```\n\n{tests}"


def kinds(store, prompts):
    return {(f["kind"], f["id"]) for f in call(store, prompts, "GET", "/projects/m/gates")[1]["findings"]}


# --- the layer rule -----------------------------------------------------------

def test_a_test_may_derive_from_a_behaviour_and_nothing_else_changes():
    assert derives_legally(parse("T-01"), parse("B-01"))
    assert derives_legally(parse("T-01"), parse("S-01"))
    assert not derives_legally(parse("T-01"), parse("A-01"))
    assert not derives_legally(parse("T-01"), parse("I-01"))
    assert not derives_legally(parse("S-01"), parse("B-01"))
    assert not derives_legally(parse("B-01"), parse("T-01"))


def test_off_by_default_a_test_on_a_behaviour_is_refused_naming_the_switch(store, prompts):
    mid = seed(store, prompts)
    got = call(store, prompts, "GET", "/projects/m/test-rules")[1]["test_rules"]
    assert got.get("acceptance") is False and got.get("harness") is False
    status, out = add(store, prompts, mid, "T", "B-01", "Harness: none\ncall search")
    assert status == 400 and "acceptance" in out["error"], out
    assert add(store, prompts, mid, "T", "S-01", "call search")[0] == 200  # today's T still fine


def test_switched_on_a_test_derives_from_a_behaviour_never_from_a_spec(store, prompts):
    mid = seed(store, prompts)
    status, out = rules(store, prompts, acceptance=True)
    assert status == 200 and out["test_rules"]["acceptance"] is True, out
    assert add(store, prompts, mid, "T", "B-01", "Harness: none\nsearch from the CLI")[0] == 200
    status, out = add(store, prompts, mid, "T", "S-01", "call the index")
    assert status == 400 and "Tests:" in out["error"], out


def test_setting_one_switch_keeps_the_other(store, prompts):
    seed(store, prompts)
    rules(store, prompts, harness=True)
    out = rules(store, prompts, acceptance=True)[1]["test_rules"]
    assert out["harness"] is True and out["acceptance"] is True
    out = rules(store, prompts, harness=False)[1]["test_rules"]
    assert out["harness"] is False and out["acceptance"] is True
    assert rules(store, prompts)[0] == 400                        # neither given
    assert rules(store, prompts, acceptance="yes")[0] == 400


def test_turning_it_off_never_orphans_what_it_let_in(store, prompts):
    mid = seed(store, prompts)
    rules(store, prompts, acceptance=True)
    add(store, prompts, mid, "T", "B-01", "Harness: none\nsearch")
    rules(store, prompts, acceptance=False)
    assert not {k for k in kinds(store, prompts) if k[1] == "T-01"}


# --- the Tests clause -----------------------------------------------------------

def test_has_tests_clause_wants_numbered_items():
    assert bodies.has_tests_clause(s_body())
    assert bodies.has_tests_clause("Tests:\n1) one\n")
    assert not bodies.has_tests_clause(s_body(tests="Tests:\n- a bullet\n"))
    assert not bodies.has_tests_clause(s_body(tests="Tests: inline only"))
    assert not bodies.has_tests_clause(s_body(tests=""))


def test_switched_on_a_new_or_rewritten_spec_needs_a_numbered_tests_clause(store, prompts):
    mid = seed(store, prompts)          # S-01 predates the switch: it stays valid
    rules(store, prompts, acceptance=True)
    assert not {k for k in kinds(store, prompts) if k[1] == "S-01"}
    status, out = add(store, prompts, mid, "S", "A-01", s_body(tests="Tests:\n- bullets\n"))
    assert status == 400 and "Tests:" in out["error"], out
    assert add(store, prompts, mid, "S", "A-01", s_body("Y"))[0] == 200
    status, out = add(store, prompts, mid, "S", "A-01", s_body(tests=""), supersedes="S-01")
    assert status == 400 and "Tests:" in out["error"], out


# --- reports ---------------------------------------------------------------------

def test_untested_asks_of_behaviours_under_the_switch(store, prompts):
    mid = seed(store, prompts)
    assert ("untested", "S-01") in kinds(store, prompts)
    rules(store, prompts, acceptance=True)
    got = kinds(store, prompts)
    assert ("untested", "B-01") in got and ("untested", "S-01") not in got
    add(store, prompts, mid, "T", "B-01", "Harness: none\nsearch")
    assert ("untested", "B-01") not in kinds(store, prompts)
    assert call(store, prompts, "GET", "/projects/m/modules")[1]["untested"] == []


def test_an_acceptance_test_does_not_serve_its_behaviour(store, prompts):
    mid = seed(store, prompts)
    rules(store, prompts, acceptance=True)
    add(store, prompts, mid, "B", "I-01", "a second promise")   # B-02, nothing under it
    add(store, prompts, mid, "T", "B-02", "Harness: none\ncheck it")
    assert ("unserved", "B-02") in kinds(store, prompts)


def test_the_slice_context_serves_the_behaviour_column_to_an_acceptance_author(store, prompts):
    mid = seed(store, prompts)
    rules(store, prompts, acceptance=True)
    out = call(store, prompts, "GET", "/projects/m/slice-context?slice=listings&layer=B")[1]
    assert out["untested"] == ["B-01"], out
    add(store, prompts, mid, "T", "B-01", "Harness: none\nsearch")
    out = call(store, prompts, "GET", "/projects/m/slice-context?slice=listings&layer=B")[1]
    assert out["untested"] == [] and [v["id"] for v in out["scenarios"]] == ["T-01"]


# --- ordering -------------------------------------------------------------------

def _harness_project(store, prompts):
    """B-01 > A-01 > S-01 (the index) and S-02 (the CLI harness, depending on
    S-01 and declaring `Harness cli:`), one acceptance T naming it."""
    mid = seed(store, prompts)
    rules(store, prompts, acceptance=True)
    status, out = add(store, prompts, mid, "S", "A-01",
                      s_body("run_cli", extra="Imports: X\n\nHarness cli:\n- Run kind: subprocess\n\n"),
                      depends_on=["S-01"])
    assert status == 200, out
    assert add(store, prompts, mid, "T", "B-01", "Harness: cli\nsearch from the CLI")[0] == 200
    for path, ids in (("search/index.py", ["S-01"]), ("search/cli.py", ["S-02"]),
                      ("tests/test_search_acceptance.py", ["T-01"])):
        status, out = call(store, prompts, "POST", "/projects/m/modules", {"path": path, "implements": ids})
        assert status == 200, out
    return mid


def test_an_acceptance_unit_comes_before_the_code_under_its_behaviour_and_its_harness(store, prompts):
    _harness_project(store, prompts)
    live = call(store, prompts, "GET", "/projects/m/units")[1]["live"]
    keys = {u["key"] for u in live["units"]}
    assert "B-01-T" in keys, keys
    assert "B-01-T" in live["edges"]["S-01"]
    assert "B-01-T" in live["edges"]["S-02"]
    assert live["edges"]["B-01-T"] == []      # written first: it waits on nothing
    assert not live["unschedulable"]


def test_harness_names_read_from_both_sides():
    assert bodies.harness_declared("Imports: X\n\nHarness cli:\n- Run kind: subprocess\n") == ["cli"]
    assert bodies.harness_declared("Harness: none\n") == []
    assert bodies.harness_named("Arrange.\nHarness: cli (S-02)\n") == "cli"
    assert bodies.harness_named("Harness: none\n") == "none"
    assert bodies.harness_named("no line") is None


# --- the acceptance author's context ----------------------------------------------

def test_acceptance_context_is_the_promise_its_dependencies_and_the_harness_closure(store, prompts):
    _harness_project(store, prompts)
    status, out = call(store, prompts, "GET", "/projects/m/acceptance-context?id=B-01&harness=cli")
    assert status == 200, out
    assert out["behaviour"]["id"] == "B-01" and out["behaviour"]["body"]
    assert [e["id"] for e in out["harness"]] == ["S-02"]
    assert [e["id"] for e in out["harness_reads"]] == ["S-01"]
    assert out["scenarios"] == ["T-01"] and out["unresolved"] == []
    _, out = call(store, prompts, "GET", "/projects/m/acceptance-context?id=B-01&harness=nope")
    assert out["harness"] == [] and out["unresolved"] == ["nope"]
    assert call(store, prompts, "GET", "/projects/m/acceptance-context?id=S-01")[0] == 400


def test_the_tool_and_the_rules_text_say_so():
    tools = {t["name"]: t for t in _tools()}
    assert "get_acceptance_context" in tools
    assert "set_test_rules" in {a["name"] for a in _actions()}
    text = bodies.rules_text()
    assert "acceptance" in text.lower() and "public surface" in text


def test_an_edits_patch_of_an_old_spec_entry_must_number_its_tests_too(store, prompts):
    """12-28: the exemption for patches let 19 rewritten S keep inline
    Tests, so forge's build had no items to write tests from."""
    mid = seed(store, prompts)                          # S-01: `X = 1`, no Tests clause
    rules(store, prompts, acceptance=True)
    patch = {"in_response_to": mid, "slice": "listings",
             "entries": [{"supersedes": "S-01", "edits": [{"old": "body for", "new": "the body of"}]}]}
    status, out = call(store, prompts, "POST", "/projects/m/amendments", patch)
    assert status == 400 and "Tests:" in out["error"], out
    patch["entries"][0]["edits"].append({"old": "X = 1\n```", "new": "X = 1\n```\n\n" + TESTS.strip()})
    status, out = call(store, prompts, "POST", "/projects/m/amendments", patch)
    assert status == 200, out


def test_an_old_spec_grain_test_is_never_patched_under_acceptance_only_retired(store, prompts):
    """Andrey 12-30 (full migration, PU 347cc937): the 12-28 patch exemption
    (cut 59, T-847) let S-grain tests live on under new ids (T-1044..1058).
    Under acceptance an old S-grain test is folded into its S's numbered
    Tests and retired, never patched. It still loads and serves as written."""
    mid = seed(store, prompts)
    assert add(store, prompts, mid, "T", "S-01", "judged by T-99 for the line")[0] == 200  # T-01
    rules(store, prompts, acceptance=True, harness=True)
    status, out = call(store, prompts, "POST", "/projects/m/amendments", {
        "in_response_to": mid,
        "entries": [{"supersedes": "T-01", "edits": [{"old": "T-99", "new": "S-01's numbered Tests"}]}]})
    assert status == 400, out
    assert "retire" in out["error"] and "Tests:" in out["error"]
    _, entry = call(store, prompts, "GET", "/projects/m/entries/T-01")
    assert "T-99" in entry["body"]  # grandfathered: unchanged and still served
    assert add(store, prompts, mid, "T", "S-01", "Harness: none\nnew one")[0] == 400  # no new T on S


def test_a_path_inside_a_string_literal_is_fixture_data():
    from mu_spec.slice_gates import _asserted
    fixture = "texts['S-8-T'] = ['', '', 'Reads tests/t.py and zz/none.py.']"
    assert not _asserted(fixture, "tests/t.py")
    assert _asserted("Arrange: S-01's harness writes tests/t.py first.", "tests/t.py")
    assert _asserted("Writes `tests/t.py`.", "tests/t.py")


def test_a_retired_behaviour_names_its_live_successor(store, prompts):
    """forge 12-27: B-01 of a real corpus was superseded, and the refusal
    said only 'not a live behaviour entry'."""
    mid = seed(store, prompts)
    status, out = call(store, prompts, "POST", "/projects/m/amendments", {
        "in_response_to": mid, "slice": "listings",
        "entries": [{"layer": "B", "title": "A buyer can search listings fast",
                     "body": "b", "derives_from": ["I-01"], "supersedes": "B-01"}]})
    assert status == 200, out
    status, out = call(store, prompts, "GET", "/projects/m/acceptance-context?id=B-01")
    assert status == 400 and "B-02" in out["error"], out


def test_no_module_map_declares_the_builds_generated_test_folder(store, prompts):
    seed(store, prompts)
    for path in ("tests/forge/S-01/test_x.py", "./tests/forge/a.py"):
        status, out = call(store, prompts, "POST", "/projects/m/modules",
                           {"path": path, "implements": ["S-01"]})
        assert status == 400 and "tests/forge/" in out["error"], out
    assert call(store, prompts, "POST", "/projects/m/modules",
                {"path": "tests/test_forge_like.py", "implements": ["S-01"]})[0] == 200
