"""Regenerate one topic page (Andrey 12-26, PU 4652c7e4): `only` names the
pages, `comment` is the reader's request the page session must address. A
targeted run never moves the baseline the next sweep measures changes from."""

from __future__ import annotations

from test_server import call, prompts, seed, store  # noqa: F401
from test_view_generations import PAGE, amend_b, claim, define, drain, regenerate, submit


def ask(store, prompts, **body):
    return call(store, prompts, "POST", "/projects/m/view/requests", {"kind": "regenerate", **body})


def test_only_plans_exactly_the_named_page_and_carries_the_comment(store, prompts):
    seed(store, prompts)
    define(store, prompts)
    drain(store, prompts, regenerate(store, prompts))
    status, run = ask(store, prompts, only=["slice:listings"], comment="Use the glossary's terms.")
    assert status == 201, run
    assert [i["id"] for i in run["items"]] == ["slice:listings"]
    assert run["only"] == ["slice:listings"]
    got = claim(store, prompts, "page")
    assert got["item"] == "slice:listings"
    assert got["scope"]["comment"] == "Use the glossary's terms."
    assert submit(store, prompts, run["id"], "slice:listings", {"slice:listings": PAGE})[0] == 201


def test_a_custom_topic_can_be_targeted_and_a_comment_is_optional(store, prompts):
    seed(store, prompts)
    define(store, prompts)
    drain(store, prompts, regenerate(store, prompts))
    status, run = ask(store, prompts, only=["topic:search-index"])
    assert status == 201, run
    assert [i["id"] for i in run["items"]] == ["topic:search-index"]
    assert claim(store, prompts, "page")["scope"]["comment"] is None


def test_unknown_pages_slots_and_bad_shapes_are_refused(store, prompts):
    seed(store, prompts)
    for body in ({"only": ["slice:nope"]}, {"only": ["topic:nope"]}, {"only": ["slots"]},
                 {"only": []}, {"only": "slice:listings"},
                 {"only": ["slice:listings"], "comment": 5},
                 {"only": ["slice:listings"], "full": True},
                 {"comment": "no target"}):
        status, out = ask(store, prompts, **body)
        assert status == 400, (body, out)


def test_a_targeted_ask_while_a_run_is_open_is_refused_never_replayed(store, prompts):
    seed(store, prompts)
    open_run = regenerate(store, prompts)
    status, out = ask(store, prompts, only=["slice:listings"], comment="Fix the intro.")
    assert status == 400, out
    assert open_run["id"] in out["error"]


def test_a_targeted_run_does_not_hide_other_changes_from_the_next_sweep(store, prompts):
    mid = seed(store, prompts)
    define(store, prompts)  # about A-01
    drain(store, prompts, regenerate(store, prompts))
    amend_b(store, prompts, mid)  # touches slice:listings, not topic:search-index
    status, run = ask(store, prompts, only=["topic:search-index"])
    assert status == 201, run
    it = claim(store, prompts, "page")
    assert it["scope"]["changed"] is not None
    submit(store, prompts, run["id"], it["item"], {it["item"]: PAGE})
    sweep = regenerate(store, prompts)
    assert [i["id"] for i in sweep["items"]] == ["slots", "slice:listings"]
    assert {c["id"] for c in claim(store, prompts, "slots")["scope"]["changed"]} == {"B-01", "B-02"}
