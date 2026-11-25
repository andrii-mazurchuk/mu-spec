"""U+2028, U+2029 and U+0085 are line breaks to `str.splitlines` but plain
characters to JSON, and `ensure_ascii=False` writes them raw. One in a body
split its line in two on the next read, and the project stopped opening
(11-25, project mu-spec on the node: "line 112: Unterminated string")."""

from __future__ import annotations

import pytest

from mu_spec import lifecycle as lc
from mu_spec.graph import Entry
from mu_spec.identifiers import parse
from mu_spec.lifecycle import Lifecycle
from mu_spec.storage import ProjectStore, parse_entries, render_entries

SEPARATORS = [" ", " ", "\x85"]


@pytest.mark.parametrize("ch", SEPARATORS)
def test_an_entry_body_with_a_unicode_line_separator_round_trips(ch):
    entry = Entry(id=parse("S-1"), title=f"t{ch}t", body=f"a{ch}b")
    [back] = parse_entries(render_entries([entry]))
    assert (back.title, back.body) == (entry.title, entry.body)


def test_a_stored_entry_with_a_separator_still_loads(tmp_path):
    store = ProjectStore(tmp_path)
    store.create_project("p")
    store.append("p", [Entry(id=parse("I-1"), body="x y")])
    assert store.load_graph("p").get(parse("I-1")).body == "x y"


def test_a_file_already_written_with_a_raw_separator_reads(tmp_path):
    """The repair for a store written before the fix is the fix itself."""
    text = '{"id": "I-1", "body": "x y"}\n{"id": "I-2"}\n'
    assert [e.id for e in parse_entries(text)] == [parse("I-1"), parse("I-2")]


def test_an_event_with_a_separator_in_its_facts_lists(tmp_path):
    log = Lifecycle(tmp_path / "l.jsonl")
    log.record(lc.MUTATION, "m", lambda: 1.0, body="a b")
    assert [e.facts["body"] for e in Lifecycle(tmp_path / "l.jsonl").list()] == ["a b"]
