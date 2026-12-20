"""MS-93: a fork as the project stood at a moment (`as_of`), so a replay of an
old run starts from the corpus that run saw (PU 6bf4c498, T1).

Entries whose creating event (derivation, reaffirm) is later than `as_of` are
left out; a supersession made later disappears with its successor, so the old
entry is live again, and a module re-pointed to that successor points back.
Numbering is never rolled back: an id allocated later is never handed out again."""

from __future__ import annotations

import json

import pytest

from mu_spec.server import handle
from mu_spec.storage import ProjectStore
from test_server import body_for, post, seed


@pytest.fixture()
def store(tmp_path):
    return ProjectStore(tmp_path / "projects")


@pytest.fixture()
def prompts(tmp_path):
    d = tmp_path / "prompts"
    d.mkdir()
    (d / "default.md").write_text("# mu-spec\n", encoding="utf-8")
    return d


def at(store, prompts, when, method, path, body=None):
    status, _, raw = handle(method, path, store, prompts, body, now_fn=lambda: when)
    return status, json.loads(raw)


def _history(store, prompts):
    """seed at t=1234.5 (I-01, B-01, A-01, S-01), a module on S-01; then at
    t=5000: S-01 superseded by S-02 (the module re-points), and a new B-02."""
    mid = seed(store, prompts)
    at(store, prompts, 1234.5, "POST", "/projects/m/modules",
       {"path": "search/index.py", "implements": ["S-01"]})
    for layer, entry in (
        ("S", {"layer": "S", "title": "Use a better index", "derives_from": ["A-01"],
               "body": body_for("S", "Use a better index"), "supersedes": "S-01"}),
        ("B", {"layer": "B", "title": "A buyer saves a search", "derives_from": ["I-01"],
               "body": "body"}),
    ):
        status, out = at(store, prompts, 5000.0, "POST", "/projects/m/amendments",
                         {"in_response_to": mid, "slice": "listings", "entries": [entry]})
        assert status == 200 and out["admitted"], out
    assert sorted(str(i) for i in store.load_manifest("m").modules["search/index.py"]) == ["S-02"]
    return mid


def fork(store, prompts, as_of, name="m-then"):
    _, msg = post(store, prompts, "initiate", "a replay", project=name)
    return at(store, prompts, 9000.0, "POST", "/projects/m/fork",
              {"name": name, "in_response_to": msg["message_id"], "as_of": as_of})


def live(store, project):
    graph = store.load_graph(project)
    return sorted(str(e.id) for e in graph.entries())


def test_a_fork_as_of_a_moment_holds_what_existed_then(store, prompts):
    _history(store, prompts)
    assert live(store, "m") == ["A-01", "B-01", "B-02", "I-01", "S-02"]
    status, out = fork(store, prompts, 3000)
    assert status == 201, out
    assert live(store, "m-then") == ["A-01", "B-01", "I-01", "S-01"]
    assert out["as_of"]["dropped"] == 2


def test_a_later_supersession_is_undone_and_its_module_points_back(store, prompts):
    _history(store, prompts)
    fork(store, prompts, 3000)
    modules = store.load_manifest("m-then").modules
    assert sorted(str(i) for i in modules["search/index.py"]) == ["S-01"]


def test_numbering_is_never_rolled_back(store, prompts):
    _history(store, prompts)
    fork(store, prompts, 3000)
    assert store.allocate("m-then", "S").number == 3, "S-02 was handed out once already"


def test_as_of_takes_an_iso_time_and_after_everything_changes_nothing(store, prompts):
    _history(store, prompts)
    status, out = fork(store, prompts, "1970-01-01T01:23:20Z")  # epoch 5000: the later writes included
    assert status == 201 and out["as_of"]["dropped"] == 0
    assert live(store, "m-then") == live(store, "m")


@pytest.mark.parametrize("bad", ["yesterday", -1, True, {"at": 1}])
def test_a_malformed_as_of_is_a_400(store, prompts, bad):
    _history(store, prompts)
    status, _ = fork(store, prompts, bad)
    assert status == 400
    assert "m-then" not in store.list_projects()
