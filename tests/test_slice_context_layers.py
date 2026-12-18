"""get_slice_context: one read for an author or auditor of a slice at a layer.

fernhollow-boxes made 4,557 get_entry calls, 62% of them re-reads (Andrey,
11-15). The context now covers any sliced layer, the depends_on neighbours'
interface lines, the slice's open issues, and a size cap that says what it cut.
"""

from __future__ import annotations

from mu_spec import body as body_mod
from test_server import call, seed, prompts, store  # noqa: F401  (fixtures)

S_BODY = """Rates for a day.

Imports: S-01 (load)
Errors: RateMissing

```python
def rate(day: date) -> Decimal: ...
class Cache:
    size: int
LIMIT = 3
```
"""

# S_BODY as an MS-21 amendment must write it: Imports on the first line, and
# empty -- S-01 is in another slice, and an edge to it would close a cycle with
# the importer below.
CACHE_BODY = """Imports:
Errors: RateMissing

Rates for a day.

```python
def rate(day: date) -> Decimal: ...
class Cache:
    size: int
LIMIT = 3
```
"""


def amend(store, prompts, mid, layer, title, parent, **extra):
    return call(store, prompts, "POST", "/projects/m/amendments", {
        "slice": "listings", "in_response_to": mid,
        "entries": [{"layer": layer, "title": title, "derives_from": [parent], **extra}]})


def ctx(store, prompts, query):
    return call(store, prompts, "GET", f"/projects/m/slice-context?slice=listings&{query}")


def test_interface_lines_are_imports_errors_and_top_level_signatures():
    assert body_mod.interface(S_BODY) == [
        "Imports: S-01 (load)", "Errors: RateMissing",
        "def rate(day: date) -> Decimal: ...", "class Cache:", "LIMIT = 3"]


def test_the_default_layer_is_spec_and_keeps_its_shape(store, prompts):
    seed(store, prompts)
    status, out = ctx(store, prompts, "")
    assert status == 200 and out["layer"] == "spec"
    assert [e["id"] for e in out["entries"]] == ["S-01"]
    assert {"justification", "read_set", "scenarios", "untested",
            "neighbours", "open_issues", "truncated"} <= set(out)


def test_a_behaviour_context_carries_parents_in_full(store, prompts):
    seed(store, prompts)
    _, out = ctx(store, prompts, "layer=B")
    assert [e["id"] for e in out["entries"]] == ["B-01"]
    assert out["justification"]["B-01"][0]["id"] == "I-01"
    assert "body" in out["justification"]["B-01"][0]


def test_neighbours_carry_their_interface_not_their_body(store, prompts):
    from test_server import register_slice

    mid = seed(store, prompts)
    register_slice(store, "core")
    call(store, prompts, "POST", "/projects/m/amendments", {
        "slice": "core", "in_response_to": mid,
        "entries": [{"layer": "S", "title": "the cache", "derives_from": ["A-01"],
                     "body": CACHE_BODY}]})
    amend(store, prompts, mid, "S", "uses the cache", "A-01", depends_on=["S-02"],
          body="Imports: S-02 rate\n\n```python\nX = 1\n```\n")
    _, out = ctx(store, prompts, "")
    near = {n["id"]: n for n in out["neighbours"]}
    assert set(near) == {"S-02"}
    assert near["S-02"]["slice"] == "core"
    assert near["S-02"]["interface"] == body_mod.interface(CACHE_BODY)
    assert "body" not in near["S-02"]


def test_open_issues_on_the_slice_are_included(store, prompts):
    seed(store, prompts)
    call(store, prompts, "POST", "/projects/m/issues",
         {"target": "S-01", "kind": "additive", "claim": "a missing case"})
    _, out = ctx(store, prompts, "")
    assert [i["claim"] for i in out["open_issues"]] == ["a missing case"]


def test_over_the_cap_ancestor_bodies_go_first_and_are_named(store, prompts):
    mid = seed(store, prompts)
    amend(store, prompts, mid, "B", "a long one", "I-01", body="x" * 2400)  # under the B hard cap
    amend(store, prompts, mid, "A", "under the long one", "B-02")
    _, whole = ctx(store, prompts, "layer=A&max_chars=0")
    _, capped = ctx(store, prompts, "layer=A&max_chars=800")
    assert whole["truncated"] == []
    assert capped["truncated"]
    assert [e["id"] for e in capped["entries"]] == [e["id"] for e in whole["entries"]]


def test_intent_is_not_sliced_so_it_is_refused(store, prompts):
    seed(store, prompts)
    status, out = ctx(store, prompts, "layer=I")
    assert status == 400 and "layer" in out["error"]
