"""MS-37: a cascade cites the retired parent (D3). `in_response_to` may be
an entry id when that id is retired and every staged entry restates a
direct dependent it stranded -- or, new, builds on its live successor
(item 7). Recorded as request_type "cascade"; no inbox or issue touched."""

from __future__ import annotations

from mu_spec import lifecycle as lc
from mu_spec.lifecycle import Lifecycle
from test_server import call, comply, prompts, seed, store  # noqa: F401  (fixtures)


def amend(store, prompts, cite, *entries, **top):
    return call(store, prompts, "POST", "/projects/m/amendments",
                {"in_response_to": cite, "entries": [comply(e) for e in entries], **top})


def _retire_a(store, prompts):
    """A-01 replaced by A-02 with a new body: S-01 (under A-01) is stranded."""
    mid = seed(store, prompts)
    _, out = amend(store, prompts, mid, {"layer": "A", "title": "index v2", "derives_from": ["B-01"],
                                         "supersedes": "A-01", "body": "Decision: v2."},
                   slice="listings")
    return mid, out["created"][0]


def test_cite_retired_parent_accepted_for_stranded(store, prompts):
    mid, a2 = _retire_a(store, prompts)
    status, out = amend(store, prompts, "A-01", {"layer": "S", "title": "Use the stdlib index module",
                                                 "derives_from": [a2], "supersedes": "S-01"})
    assert status == 200 and out["admitted"], out
    assert out["in_response_to"] == "A-01"
    (event,) = Lifecycle(store.events_path()).list(kind=lc.DERIVATION)[-1:]
    assert event.facts["request_type"] == "cascade" and event.facts["in_response_to"] == "A-01"
    _, msg = call(store, prompts, "GET", f"/inbox/{mid}")
    assert out["created"][0] not in str(msg)  # no inbox `produced` written


def test_new_entry_on_the_successor_may_cite_the_retired_parent(store, prompts):
    _, a2 = _retire_a(store, prompts)
    status, out = amend(store, prompts, "A-01", {"layer": "S", "title": "a new contract",
                                                 "derives_from": [a2]}, slice="listings")
    assert status == 200 and out["admitted"], out


def test_cite_retired_parent_refused_for_unrelated(store, prompts):
    _retire_a(store, prompts)
    # B-01 is not a dependent of A-01, and a new S on live B-01 is not built
    # on A-01's successor.
    status, out = amend(store, prompts, "A-01", {"layer": "B", "title": "x", "derives_from": ["I-01"],
                                                 "supersedes": "B-01"})
    assert status == 400 and "A-01" in out["error"]


def test_cite_live_entry_refused(store, prompts):
    seed(store, prompts)
    status, out = amend(store, prompts, "A-01", {"layer": "S", "title": "x", "derives_from": ["A-01"],
                                                 "supersedes": "S-01"})
    assert status == 400 and "live" in out["error"]
    status, out = amend(store, prompts, "A-99", {"layer": "S", "title": "x", "derives_from": ["A-01"]})
    assert status == 400 and "A-99" in out["error"]
