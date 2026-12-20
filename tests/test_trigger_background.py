"""The gateway pokes POST /trigger with a 2-second timeout and counts anything
slower as a failed fire (gateway, 12-20). So the reply comes first and the
GitHub refresh runs after it, on the server's background runner."""

from __future__ import annotations

import json

from mu_spec.server import handle
from test_github_cache import Listing, _ours
from test_stats import _project_in


def test_trigger_answers_before_github_is_asked(tmp_path):
    store = _project_in(tmp_path, "b")
    gh = Listing([_ours(1, "S-01")])
    queued = []
    status, _, raw = handle("POST", "/trigger", store, store.root(), None,
                            now_fn=lambda: 1000.0, emit_client=gh, warm=queued.append)
    assert status == 202 and json.loads(raw) == {"started": True}
    assert gh.calls == 0, "GitHub was asked inside the request"
    [refresh] = queued
    refresh()
    assert gh.calls == 1


def test_a_poke_while_a_refresh_runs_starts_no_second_one(tmp_path):
    store = _project_in(tmp_path, "c")
    gh = Listing([_ours(1, "S-01")])
    queued = []
    poke = lambda: handle("POST", "/trigger", store, store.root(), None,  # noqa: E731
                          now_fn=lambda: 1000.0, emit_client=gh, warm=queued.append)
    poke()
    status, _, raw = poke()
    assert status == 202 and json.loads(raw) == {"started": False, "running": True}
    assert len(queued) == 1
    queued[0]()
    poke()
    assert len(queued) == 2, "a finished refresh frees the next poke"
