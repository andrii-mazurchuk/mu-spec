"""/stats says which build is answering and which store it reads.

Several mu-spec instances ran at once -- the node container, a dev checkout,
stray servers on 9006/9007/9016 -- holding different projects, and sessions
verified against, wrote into, or ruled from the wrong one (cross-12).
Separately, pushed fixes sat undeployed unseen because the container carries
no git metadata, and the deployed version had to be inferred by grepping
(m1201-6, cross-10). Both answers now come from the process itself.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from mu_spec.server import GIT_SHA_ENV, git_sha, handle
from mu_spec.storage import ProjectStore

SHA = "0123456789abcdef0123456789abcdef01234567"
REPO = Path(__file__).resolve().parent.parent


def _stats(tmp_path, **kw):
    store = ProjectStore(tmp_path / "projects")
    _, _, raw = handle("GET", "/stats", store, tmp_path, now_fn=lambda: 1.0, **kw)
    return store, json.loads(raw)["metrics"]


def test_stats_names_the_store_root(tmp_path):
    store, metrics = _stats(tmp_path, sha_fn=lambda: SHA)
    assert metrics["store_root"] == str(store.root().resolve())


def test_stats_names_the_deployed_sha(tmp_path):
    _, metrics = _stats(tmp_path, sha_fn=lambda: SHA)
    assert metrics["git_sha"] == SHA


def test_no_checkout_is_a_null_sha_not_an_error(tmp_path, monkeypatch):
    monkeypatch.delenv(GIT_SHA_ENV, raising=False)
    assert git_sha(tmp_path) is None
    _, metrics = _stats(tmp_path, sha_fn=lambda: git_sha(tmp_path))
    assert metrics["git_sha"] is None


def test_a_malformed_git_dir_is_a_null_sha(tmp_path, monkeypatch):
    monkeypatch.delenv(GIT_SHA_ENV, raising=False)
    (tmp_path / ".git").write_text("not a gitdir line", encoding="utf-8")
    assert git_sha(tmp_path) is None


def _repo(root: Path, head: str) -> Path:
    git = root / ".git"
    (git / "refs" / "heads").mkdir(parents=True)
    (git / "HEAD").write_text(head + "\n", encoding="utf-8")
    return git


def test_the_sha_is_read_through_a_branch_ref(tmp_path, monkeypatch):
    monkeypatch.delenv(GIT_SHA_ENV, raising=False)
    git = _repo(tmp_path, "ref: refs/heads/main")
    (git / "refs" / "heads" / "main").write_text(SHA + "\n", encoding="utf-8")
    assert git_sha(tmp_path) == SHA


def test_the_sha_is_read_from_packed_refs(tmp_path, monkeypatch):
    monkeypatch.delenv(GIT_SHA_ENV, raising=False)
    git = _repo(tmp_path, "ref: refs/heads/main")
    (git / "packed-refs").write_text(
        f"# pack-refs with: peeled\n{SHA} refs/heads/main\n", encoding="utf-8"
    )
    assert git_sha(tmp_path) == SHA


def test_a_detached_head_is_its_own_sha(tmp_path, monkeypatch):
    monkeypatch.delenv(GIT_SHA_ENV, raising=False)
    _repo(tmp_path, SHA)
    assert git_sha(tmp_path) == SHA


def test_an_injected_sha_wins_where_there_is_no_checkout(tmp_path, monkeypatch):
    """The container has no .git, so the deploy says which build it is."""
    monkeypatch.setenv(GIT_SHA_ENV, SHA)
    assert git_sha(tmp_path) == SHA


def test_the_sha_is_read_from_the_name_the_node_injects():
    """The node gives every unit its deployed pin under one system-wide name."""
    assert GIT_SHA_ENV == "HOLONIC_GIT_SHA"


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_the_sha_of_this_checkout_is_what_git_says(monkeypatch):
    """Driven against the real checkout -- a worktree when run from one."""
    monkeypatch.delenv(GIT_SHA_ENV, raising=False)
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True
    )
    if head.returncode != 0:
        pytest.skip("not a git checkout")
    assert git_sha(REPO) == head.stdout.strip()


# -- MS-70: per-project states ---------------------------------------------------


def _project_in(tmp_path, name):
    from test_server import _implemented

    prompts = tmp_path / "prompts"
    prompts.mkdir(exist_ok=True)
    (prompts / "default.md").write_text("x", encoding="utf-8")
    store = ProjectStore(tmp_path / name)
    _implemented(store, prompts)  # project "m": sound, every S has a module
    store.set_repo("m", "o/r")
    return store


def _ship(store, at, settled):
    issue = {"id": 1, "number": 1}
    if settled:
        issue["settled"] = {"number": 1, "fingerprint": "f", "state_reason": "completed"}
    store.emissions_path("m").write_text(json.dumps({
        "seq": 1, "at": at, "cut_seq": 1, "repo": "o/r", "wired": [],
        "issues": {"S-01": issue}}) + "\n", encoding="utf-8")


def _state(store):
    _, _, raw = handle("GET", "/stats", store, store.root(), now_fn=lambda: 1e10)
    return json.loads(raw)["metrics"]["projects"]["m"]


def test_project_states_four_way(tmp_path):
    """ST: drafting -> ready -> implementing -> implemented, computed from the
    store alone. "All closed" is the proxy for "code matches spec", not proof."""
    ready = _project_in(tmp_path, "ready")
    assert _state(ready)["state"] == "ready"  # finished, never shipped

    drafting = _project_in(tmp_path, "drafting")
    handle("POST", "/projects/m/issues", drafting, drafting.root(),
           {"target": "S-01", "kind": "additive", "claim": "x"}, now_fn=lambda: 5.0)
    row = _state(drafting)
    assert row["state"] == "drafting" and row["open_issues"] == 1
    assert row["oldest_open_age"] == 1e10 - 5.0

    implementing = _project_in(tmp_path, "implementing")
    _ship(implementing, at=1e10, settled=False)
    row = _state(implementing)
    assert (row["state"], row["open_work_units"]) == ("implementing", 1)

    implemented = _project_in(tmp_path, "implemented")
    _ship(implemented, at=1e10, settled=True)
    assert _state(implemented)["state"] == "implemented"

    changed = _project_in(tmp_path, "changed")
    _ship(changed, at=1.0, settled=True)  # shipped long before the graph's last write
    assert _state(changed)["state"] == "ready"


def test_stats_rows_and_dropped_fields(tmp_path):
    """Item 11 (Andrey 12-19): the old aggregate fields are dropped now."""
    store = _project_in(tmp_path, "s")
    _, _, raw = handle("GET", "/stats", store, store.root(), now_fn=lambda: 1e10)
    metrics = json.loads(raw)["metrics"]
    row = metrics["projects"]["m"]
    assert set(row) == {"state", "open_issues", "oldest_open_age", "open_work_units",
                        "checked_at", "last_write", "sound", "bytes", "live_chars"}
    assert row["sound"] is True and row["bytes"] > 0 and row["live_chars"] > 0
    assert metrics["state_bytes"] >= row["bytes"]
    for gone in ("entries", "entries_by_layer", "slices", "modules", "unimplemented_spec",
                 "semantic_issues", "change_locality_mean", "corrections_by_layer"):
        assert gone not in metrics


def test_stats_never_calls_github(tmp_path, monkeypatch):
    from mu_spec import github

    store = _project_in(tmp_path, "g")
    _ship(store, at=1e10, settled=False)

    def boom(*_a, **_k):
        raise AssertionError("/stats must never reach GitHub")

    monkeypatch.setattr(github.GitHub, "_request", boom)
    monkeypatch.setattr(github.GitHub, "__init__", boom)
    assert _state(store)["state"] == "implementing"


# -- MS-72: tool-call counters ---------------------------------------------------


def test_counters_per_tool(tmp_path):
    """R-Q10/ST: per tool, in RAM -- calls, reply bytes, p90 latency -- so
    whoever reads /stats sees which reads are heavy without a log query."""
    from mu_spec.server import Counters

    store = _project_in(tmp_path, "c")
    counters = Counters()
    for _ in range(3):
        handle("GET", "/projects/m/entries/S-01", store, store.root(), counters=counters)
    handle("GET", "/projects/m/spine", store, store.root(), counters=counters)
    _, _, raw = handle("GET", "/stats", store, store.root(), counters=counters)
    calls = json.loads(raw)["metrics"]["tool_calls"]
    assert calls["get_entry"]["calls"] == 3 and calls["get_spine"]["calls"] == 1
    assert calls["get_entry"]["reply_bytes"] > 0 and calls["get_entry"]["p90_ms"] >= 0
    assert json.loads(raw)["metrics"]["log_dropped"] == 0


def test_in_flight_counts_running_presses(tmp_path):
    """Item 17 (Andrey 12-19), gateway standard 5c83fab: deploy.sh refuses
    while metrics.in_flight > 0, so a deploy never kills a Ship mid-press."""
    from mu_spec.emit import Runs

    store = _project_in(tmp_path, "f")
    held = []
    runs = Runs(spawn=held.append)  # started, never finished: in flight
    _, _, raw = handle("GET", "/stats", store, store.root(), runs=runs)
    assert json.loads(raw)["metrics"]["in_flight"] == 0
    runs.start("m", lambda report: {})
    _, _, raw = handle("GET", "/stats", store, store.root(), runs=runs)
    assert json.loads(raw)["metrics"]["in_flight"] == 1
    held.pop()()  # the press finishes
    _, _, raw = handle("GET", "/stats", store, store.root(), runs=runs)
    assert json.loads(raw)["metrics"]["in_flight"] == 0


def test_list_projects_rows(tmp_path):
    """D23 (MS-74): list_projects can return the /stats row per project.
    Opt-in until MS-83 (item 1: the live driver may read the names list)."""
    store = _project_in(tmp_path, "l")
    _, _, plain = handle("GET", "/projects", store, store.root())
    assert json.loads(plain) == {"projects": ["m"]}
    _, _, raw = handle("GET", "/projects?rows=true", store, store.root(), now_fn=lambda: 1e10)
    out = json.loads(raw)
    assert out["projects"] == ["m"]
    assert out["rows"]["m"]["state"] == "ready" and "live_chars" in out["rows"]["m"]


def test_read_accepts_actor_and_caller(tmp_path):
    """D26: every read takes `caller` or `actor` -- recorded, never checked."""
    store = _project_in(tmp_path, "a")
    plain = handle("GET", "/projects/m/entries/S-01", store, store.root())
    for q in ("caller=spec-author", "actor=x", "caller=a&actor=b"):
        tagged = handle("GET", f"/projects/m/entries/S-01?{q}", store, store.root())
        assert tagged == plain, q
