"""A storage write replaces the whole file or nothing. Reads take no lock, so
a write that truncated first let a read parse half a line (11-26)."""

from __future__ import annotations

import pytest

from mu_spec import storage
from mu_spec.graph import Entry
from mu_spec.identifiers import parse
from mu_spec.storage import ProjectStore


def _store(tmp_path):
    store = ProjectStore(tmp_path)
    store.create_project("p")
    store.append("p", [Entry(id=parse("I-1"), body="first")])
    return store


def test_a_write_that_dies_before_the_swap_leaves_the_old_file_whole(tmp_path, monkeypatch):
    store = _store(tmp_path)
    intent = tmp_path / "p" / storage.INTENT_FILE
    before = intent.read_text(encoding="utf-8")

    def die(src, dst):
        raise OSError("killed mid-write")
    monkeypatch.setattr(storage.os, "replace", die)
    with pytest.raises(OSError):
        store.append("p", [Entry(id=parse("I-2"), body="second")])

    assert intent.read_text(encoding="utf-8") == before


def test_a_successful_write_leaves_no_temp_file(tmp_path):
    store = _store(tmp_path)
    store.append("p", [Entry(id=parse("I-2"), body="second")])
    assert not list((tmp_path / "p").rglob("*.tmp"))
    assert parse("I-2") in store.load_graph("p")
