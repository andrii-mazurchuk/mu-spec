"""The mention gates parse each body once (12-05). They re-parsed every body
on each of an amendment's three gate passes -- 2,932 parses for one T on
project mu-spec -- and pushed submit_amendment past the node's 5 s proxy."""

from __future__ import annotations

from mu_spec import gates
from mu_spec.graph import Entry, Graph
from mu_spec.identifiers import parse


def test_a_body_is_parsed_once_across_gate_passes(monkeypatch):
    g = Graph([Entry(id=parse("I-01"), body="names S-01"),
               Entry(id=parse("B-01"), derives_from=(parse("I-01"),), body="and S-02")])
    gates.mentions.cache_clear()
    calls = []
    real = gates.parse_body
    monkeypatch.setattr(gates, "parse_body", lambda *a: calls.append(a) or real(*a))
    for _ in range(3):
        gates.unlinked_mentions(g)
        gates.retired_mentions(g)
    assert len(calls) == 2
    assert [f.kind for f in gates.unlinked_mentions(g)] == [gates.UNLINKED_MENTION] * 2
