"""Option A of the T-layer decision (Andrey 12-27, PU e1cef87b): a project
may require every new T to name its harness (`Harness:`), the switch is a
person's (an /actions route, never a tool), the entry rules say so, and an
amendment that changes an S interface reports the tests that still name what
changed. An undeclared harness was the one T feature that predicted faults."""

from __future__ import annotations

from test_server import body_for, call, prompts, seed, store  # noqa: F401

from mu_spec import body as bodies
from mu_spec.server import _actions, _tools


def add_t(store, prompts, mid, body, parent="S-01", **extra):
    return call(store, prompts, "POST", "/projects/m/amendments", {
        "in_response_to": mid,
        "entries": [{"layer": "T", "title": "a scenario", "purpose": "p", "body": body,
                     "derives_from": [parent], **extra}]})


def switch(store, prompts, on=True):
    return call(store, prompts, "POST", "/projects/m/test-rules", {"harness": on, "note": "PU e1cef87b"})


def test_off_by_default_a_t_without_a_harness_line_is_accepted(store, prompts):
    mid = seed(store, prompts)
    assert call(store, prompts, "GET", "/projects/m/test-rules")[1]["test_rules"]["harness"] is False
    status, out = add_t(store, prompts, mid, "observe the index")
    assert status == 200, out


def test_switched_on_a_new_t_must_name_its_harness(store, prompts):
    mid = seed(store, prompts)
    status, out = switch(store, prompts)
    assert status == 200 and out["test_rules"]["harness"] is True, out
    assert out["test_rules"]["note"] == "PU e1cef87b"
    status, out = add_t(store, prompts, mid, "observe the index")
    assert status == 400 and "Harness:" in out["error"], out
    assert add_t(store, prompts, mid, "Harness: none\nobserve the index")[0] == 200
    assert add_t(store, prompts, mid, "Arrange a store.\nHarness: tiny_store (S-01's builder)\n")[0] == 200


def test_a_rewritten_t_must_comply_but_old_t_stay_valid(store, prompts):
    mid = seed(store, prompts)
    assert add_t(store, prompts, mid, "observe the index")[0] == 200  # T-01, before the switch
    switch(store, prompts)
    gates = call(store, prompts, "GET", "/projects/m/gates")[1]
    assert not [f for f in gates["findings"] if f["id"] == "T-01" and f["kind"] == "missing_section"]
    status, out = add_t(store, prompts, mid, "observe it again", supersedes="T-01")
    assert status == 400 and "Harness:" in out["error"], out
    assert add_t(store, prompts, mid, "Harness: none\nobserve it again", supersedes="T-01")[0] == 200


def test_switching_it_off_again_is_allowed_and_recorded(store, prompts):
    seed(store, prompts)
    switch(store, prompts)
    status, out = switch(store, prompts, on=False)
    assert status == 200 and out["test_rules"]["harness"] is False
    assert call(store, prompts, "POST", "/projects/m/test-rules", {"harness": "yes"})[0] == 400


def test_the_switch_is_a_persons_action_and_reading_it_is_a_tool():
    tools = {t["name"] for t in _tools()}
    actions = {a["name"] for a in _actions()}
    assert "set_test_rules" in actions and "set_test_rules" not in tools
    assert "get_test_rules" in tools


def test_the_entry_rules_name_the_harness_line_and_test_cost():
    text = bodies.rules_text()
    assert "Harness:" in text
    assert "free port" in text


def supersede_s(store, prompts, mid, old, name):
    return call(store, prompts, "POST", "/projects/m/amendments", {
        "in_response_to": mid, "slice": "listings",
        "entries": [{"layer": "S", "title": "the index", "supersedes": old, "derives_from": ["A-01"],
                     "body": f"body for the index\n\n```py\n{name} = 1\n```"}]})


def test_changing_an_s_interface_reports_other_tests_that_still_name_it(store, prompts):
    mid = seed(store, prompts)
    assert supersede_s(store, prompts, mid, "S-01", "MAX_HITS")[0] == 200  # S-02 declares MAX_HITS
    status, out = call(store, prompts, "POST", "/projects/m/amendments", {
        "in_response_to": mid, "slice": "listings",
        "entries": [{"layer": "S", "title": "ranking", "derives_from": ["A-01"],
                     "body": "body for ranking\n\n```py\nRANK = 2\n```"}]})
    assert status == 200, out  # S-03
    # T-01 names S-02's MAX_HITS without deriving from S-02; T-02 names nothing of it.
    assert add_t(store, prompts, mid, "rank results; MAX_HITS must still be 1", parent="S-03")[0] == 200
    assert add_t(store, prompts, mid, "rank results only", parent="S-03")[0] == 200
    status, out = supersede_s(store, prompts, mid, "S-02", "TOP_HITS")
    assert status == 200, out
    assert out["tests_naming_changed"] == ["T-01"]
    status, out = supersede_s(store, prompts, mid, "S-04", "TOP_HITS")  # same interface: nothing named
    assert status == 200 and out["tests_naming_changed"] == [], out
