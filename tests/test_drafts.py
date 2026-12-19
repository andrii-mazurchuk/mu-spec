"""MS-34: drafts (C-Q8, D5). A dry run hands back a single-use draft id;
committing by it re-runs every gate against the graph as it is now. The
clock is injected; drafts live in one in-memory registry per process."""

from __future__ import annotations

import json

import pytest

from mu_spec.server import handle
from mu_spec.service import Drafts
from test_server import post, prompts, seed, store  # noqa: F401  (fixtures)

B = {"layer": "B", "title": "a buyer filters by region", "derives_from": ["I-01"]}


@pytest.fixture()
def env(store, prompts):
    clock = {"t": 1000.0}
    drafts = Drafts()

    def call(method, path, body=None):
        status, ctype, raw = handle(method, path, store, prompts, body,
                                    now_fn=lambda: clock["t"], drafts=drafts)
        return status, json.loads(raw)

    mid = seed(store, prompts)
    return call, clock, mid


def _draft(call, mid):
    status, out = call("POST", "/projects/m/amendments",
                       {"in_response_to": mid, "slice": "listings", "dry_run": True, "entries": [B]})
    assert status == 200 and out["dry_run"] is True
    return out


def test_dry_run_returns_draft(env):
    call, _, mid = env
    out = _draft(call, mid)
    assert isinstance(out["draft"], str) and out["draft"]


def test_commit_by_draft_regates(env, store):
    call, _, mid = env
    first = _draft(call, mid)
    second = _draft(call, mid)
    # Commit the first; the second's preview allocated the same id, so its
    # commit is re-allocated against the graph as it is now.
    s1, c1 = call("POST", "/projects/m/amendments", {"draft": first["draft"]})
    s2, c2 = call("POST", "/projects/m/amendments", {"draft": second["draft"], "actor": "me"})
    assert (s1, s2) == (200, 200) and c1["admitted"] and c2["admitted"]
    assert c1["created"] != c2["created"]
    # Anything beyond the allowed few is refused rather than merged in.
    third = _draft(call, mid)
    status, out = call("POST", "/projects/m/amendments", {"draft": third["draft"], "entries": [B]})
    assert status == 400 and "draft" in out["error"]


def test_used_draft_names_created_ids(env):
    call, _, mid = env
    out = _draft(call, mid)
    _, done = call("POST", "/projects/m/amendments", {"draft": out["draft"]})
    status, again = call("POST", "/projects/m/amendments", {"draft": out["draft"]})
    assert status == 409
    assert again["created"] == done["created"]


def test_expired_draft_410(env):
    call, clock, mid = env
    out = _draft(call, mid)
    clock["t"] += Drafts.TTL + 1
    status, gone = call("POST", "/projects/m/amendments", {"draft": out["draft"]})
    assert status == 410 and "send the body" in gone["error"]
    status, _ = call("POST", "/projects/m/amendments", {"draft": "nope"})
    assert status == 410


def test_a_draft_is_bound_to_its_project(env, store, prompts):
    call, _, mid = env
    out = _draft(call, mid)
    status, _ = call("POST", "/projects/other/amendments", {"draft": out["draft"]})
    assert status == 410


def test_a_refused_commit_leaves_the_draft_usable(env, store):
    """Re-gated against the graph as it is now: if the graph moved under
    it, the commit is refused and the draft is not spent."""
    call, _, mid = env
    out = _draft(call, mid)
    # Retire I-01 so the draft's B now derives from a retired entry.
    call("POST", "/projects/m/amendments", {"in_response_to": mid, "entries": [
        {"layer": "I", "title": "buyers, v2", "supersedes": "I-01", "body": "v2"}]})
    status, refused = call("POST", "/projects/m/amendments", {"draft": out["draft"]})
    assert status == 409 and refused["admitted"] is False
    status, again = call("POST", "/projects/m/amendments", {"draft": out["draft"]})
    assert status == 409 and again.get("admitted") is False  # still usable, still refused
