"""MS-71: mu-spec's own view of GitHub, refreshed on POST /trigger (the gateway
pokes it every 10 minutes), stored with `checked_at`, and kept as it was when
GitHub cannot be reached. /stats and get_holds read it; neither calls GitHub."""

from __future__ import annotations

import json

from mu_spec.github import GitHubError
from mu_spec.server import handle
from test_stats import _project_in


class Listing:
    """A tracker that only lists open issues."""

    def __init__(self, issues=(), fail=False):
        self.issues, self.fail, self.calls = list(issues), fail, 0

    def open_issues(self, repo):
        self.calls += 1
        if self.fail:
            raise GitHubError("GitHub answered 502", status=502)
        return self.issues


def _ours(number, key, project="m"):
    block = json.dumps({"key": key, "project": project})
    return {"id": 1000 + number, "number": number, "labels": ["mu-spec:S-01"],
            "body": f"x\n\n```json\n{block}\n```"}


def _trigger(store, client, at, **body):
    return handle("POST", "/trigger", store, store.root(), body or None,
                  now_fn=lambda: at, emit_client=client)


def _row(store, at):
    _, _, raw = handle("GET", "/stats", store, store.root(), now_fn=lambda: at)
    return json.loads(raw)["metrics"]["projects"]["m"]


def test_trigger_refreshes_cache(tmp_path):
    store = _project_in(tmp_path, "t")
    gh = Listing([_ours(1, "S-01"), _ours(2, "S-02"), _ours(3, "S-01", project="other")])
    status, _, raw = _trigger(store, gh, at=1000.0)
    assert status == 200, raw
    assert json.loads(raw)["refreshed"] == ["m"]
    row = _row(store, 1001.0)
    assert (row["open_work_units"], row["checked_at"]) == (2, 1000.0)


def test_unreachable_keeps_last(tmp_path, monkeypatch):
    monkeypatch.delenv("MU_SPEC_GITHUB_TOKEN", raising=False)  # never a real client
    store = _project_in(tmp_path, "u")
    _trigger(store, Listing([_ours(1, "S-01")]), at=1000.0)
    _, _, raw = _trigger(store, Listing(fail=True), at=2000.0)
    assert json.loads(raw)["kept"] == ["m"]
    row = _row(store, 2001.0)
    assert (row["open_work_units"], row["checked_at"]) == (1, 1000.0)
    # No token and no client at all: also kept, never an error.
    status, _, _ = _trigger(store, None, at=3000.0, force=True)
    assert status == 200 and _row(store, 3001.0)["checked_at"] == 1000.0


def test_refresh_at_most_every_10_min(tmp_path):
    store = _project_in(tmp_path, "r")
    gh = Listing([_ours(1, "S-01")])
    _trigger(store, gh, at=1000.0)
    _trigger(store, gh, at=1000.0 + 599)
    assert gh.calls == 1
    _trigger(store, gh, at=1000.0 + 601)
    assert gh.calls == 2
    _trigger(store, gh, at=1000.0 + 602, force=True)
    assert gh.calls == 3
