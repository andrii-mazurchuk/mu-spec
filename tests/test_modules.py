from __future__ import annotations

import pytest

from mu_spec.graph import Entry
from mu_spec.identifiers import parse
from mu_spec.storage import ProjectStore


def _project(tmp_path) -> ProjectStore:
    """Two slices at spec level: listings owns S-01 and S-02, payouts owns
    S-03, which depends on S-01."""
    store = ProjectStore(tmp_path)
    store.create_project("m")
    store.append(
        "m",
        [
            Entry(id=parse("S-01"), title="index"),
            Entry(id=parse("S-02"), title="filters"),
        ],
        slice_name="listings",
    )
    store.append(
        "m",
        [Entry(id=parse("S-03"), title="ledger", depends_on=(parse("S-01"),))],
        slice_name="payouts",
    )
    for _ in range(3):
        store.allocate("m", "S")
    return store


# -- the backlink ------------------------------------------------------------


def test_a_module_declares_the_spec_entries_it_implements(tmp_path):
    """Without this the bottom layer floats free of the structure and the
    whole scheme is decorative."""
    store = _project(tmp_path)
    store.set_module("m", "search/index.py", ["S-01"])
    assert store.load_manifest("m").modules == {"search/index.py": {parse("S-01")}}


def test_backlinks_persist(tmp_path):
    store = _project(tmp_path)
    store.set_module("m", "search/index.py", ["S-01"])
    reloaded = ProjectStore(tmp_path).load_manifest("m")
    assert reloaded.implementers(parse("S-01")) == ("search/index.py",)


def test_one_module_may_implement_several_entries(tmp_path):
    store = _project(tmp_path)
    store.set_module("m", "search/index.py", ["S-01", "S-02"])
    manifest = store.load_manifest("m")
    assert manifest.implementers(parse("S-02")) == ("search/index.py",)


def test_several_modules_may_implement_one_entry(tmp_path):
    store = _project(tmp_path)
    store.set_module("m", "search/index.py", ["S-01"])
    store.set_module("m", "search/query.py", ["S-01"])
    assert store.load_manifest("m").implementers(parse("S-01")) == (
        "search/index.py",
        "search/query.py",
    )


def test_setting_a_module_replaces_its_declaration(tmp_path):
    """Not merged. A module that stops implementing something must be able to
    say so, or the write set keeps handing out files nobody needs."""
    store = _project(tmp_path)
    store.set_module("m", "search/index.py", ["S-01", "S-02"])
    store.set_module("m", "search/index.py", ["S-01"])
    assert store.load_manifest("m").implementers(parse("S-02")) == ()


def test_declaring_no_entries_drops_the_module(tmp_path):
    store = _project(tmp_path)
    store.set_module("m", "search/index.py", ["S-01"])
    store.set_module("m", "search/index.py", [])
    assert store.load_manifest("m").modules == {}


def test_a_backlink_to_a_nonexistent_entry_is_refused(tmp_path):
    store = _project(tmp_path)
    with pytest.raises(ValueError):
        store.set_module("m", "search/index.py", ["S-99"])


def test_a_backlink_to_a_layer_above_spec_is_refused(tmp_path):
    """Code implements spec. A module claiming to implement an architecture
    entry has skipped the layer that says how."""
    store = _project(tmp_path)
    with pytest.raises(ValueError):
        store.set_module("m", "search/index.py", ["I-01"])


def test_a_malformed_backlink_is_refused(tmp_path):
    store = _project(tmp_path)
    with pytest.raises(ValueError):
        store.set_module("m", "search/index.py", ["nonsense"])


# -- MS-57: batch declare + closes_issue guard ----------------------------------


@pytest.fixture()
def served(tmp_path):
    from test_server import _two_columns, call

    store = ProjectStore(tmp_path / "projects")
    prompts = tmp_path / "prompts"
    prompts.mkdir()
    (prompts / "default.md").write_text("x", encoding="utf-8")
    _two_columns(store, prompts)
    return lambda method, path, body=None: call(store, prompts, method, path, body)


def test_declare_batch_atomic(served):
    """D11: 390 single calls in 8 runs. One call, one manifest write, and
    one bad row refuses the whole batch -- nothing half-declared."""
    status, out = served("POST", "/projects/m/modules", {"modules": [
        {"path": "search/index.py", "implements": ["S-01"]},
        {"path": "payouts/run.py", "implements": ["S-02"]}]})
    assert status == 200, out
    assert [(m["path"], m["implements"]) for m in out["modules"]] == [
        ("search/index.py", ["S-01"]), ("payouts/run.py", ["S-02"])]

    status, out = served("POST", "/projects/m/modules", {"modules": [
        {"path": "search/index.py", "implements": []},
        {"path": "bad.py", "implements": ["S-99"]}]})
    assert status == 400
    _, listed = served("GET", "/projects/m/modules")
    assert {r["path"] for r in listed["modules"]} == {"search/index.py", "payouts/run.py"}


def test_closes_issue_target_in_implements(served):
    served("POST", "/projects/m/issues", {"target": "S-01", "kind": "additive", "claim": "no file"})
    status, out = served("POST", "/projects/m/modules", {
        "modules": [{"path": "search/index.py", "implements": ["S-01"]}],
        "closes_issue": ["iss-0001"]})
    assert status == 200, out
    assert out["closed"] == ["iss-0001"]
    _, listed = served("GET", "/projects/m/issues?status=all")
    (issue,) = listed["issues"]
    assert issue["status"] == "resolved"
    assert "search/index.py" in issue["resolution"]["note"]


def test_closes_issue_target_outside_refused(served):
    served("POST", "/projects/m/issues", {"target": "S-02", "kind": "additive", "claim": "x"})
    status, out = served("POST", "/projects/m/modules", {
        "path": "search/index.py", "implements": ["S-01"], "closes_issue": ["iss-0001"]})
    assert status == 400
    assert "S-02" in out["error"]
    _, listed = served("GET", "/projects/m/modules")
    assert listed["modules"] == []
    _, issues = served("GET", "/projects/m/issues?status=all")
    assert issues["issues"][0]["status"] == "open"
